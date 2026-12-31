"""Load bounded local data only. Never follow project-provided links."""
import os
import sys
import tomllib
from stat import S_ISDIR, S_ISREG

HOOKS = ("session_start", "pre_tool_use", "post_tool_use", "stop")
OWNERS = ("auto", "provider", "reinsly", "none")
LIMIT = 65536
# Traverse known names without requiring permission to list a directory.
# Older macOS Python builds may omit Darwin's O_SEARCH (O_EXEC | O_DIRECTORY).
DIRECTORY_ACCESS = getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY))
if sys.platform == "darwin" and not hasattr(os, "O_SEARCH"):
    DIRECTORY_ACCESS = getattr(os, "O_EXEC", 0x40000000) | os.O_DIRECTORY


class ConfigError(ValueError):
    """Safe, user-facing diagnostic."""


def _identity(info):
    key = (info.st_dev, info.st_ino, info.st_mode)
    if S_ISDIR(info.st_mode):
        return key
    return (*key, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


def _binding(parent, name):
    try:
        return _identity(os.stat(name, dir_fd=parent, follow_symlinks=False))
    except FileNotFoundError:
        return None


def _select(path, discover):
    origin = os.path.realpath(path)
    initial = _binding(None, origin)
    if discover:
        candidate, identity = origin, initial
        while True:
            if os.path.exists(os.path.join(candidate, ".git")):
                return candidate, identity
            parent = os.path.dirname(candidate)
            if parent == candidate:
                break
            candidate, identity = parent, _binding(None, parent)
    return origin, initial


def project_root(path):
    from pathlib import Path
    return Path(_select(path, True)[0])


class ProjectFiles:
    """Keep directory anchors and all selected layers alive through validation."""

    def __enter__(self):
        self.fds = []
        self.bindings = []
        self.profiles = None
        self.selection = None
        return self

    def _open(self, parent, name, *, directory=False, optional=False, expected=None):
        key = _binding(parent, name)
        self.bindings.append((parent, name, key))
        if expected is not None and key != expected:
            raise ConfigError("Project root changed")
        if optional and key is None:
            return None
        if key is None:
            raise ConfigError("Missing configuration path")
        valid = S_ISDIR(key[2]) if directory else S_ISREG(key[2]) and key[3] <= LIMIT
        if not valid:
            raise ConfigError("Expected a directory or regular TOML file up to 64 KiB")
        access = (DIRECTORY_ACCESS | os.O_DIRECTORY) if directory else os.O_RDONLY
        flags = access | os.O_NONBLOCK | os.O_NOFOLLOW
        fd = os.open(name, flags, dir_fd=parent)
        self.fds.append(fd)
        opened = os.fstat(fd)
        if _identity(opened) != key:
            raise ConfigError("Configuration changed during open")
        # Only project layers are opened relative to a directory descriptor.
        # A second name outside that directory must not supply project policy.
        if parent is not None and not directory and opened.st_nlink != 1:
            raise ConfigError("Project settings and profiles must have a single link")
        return fd

    def text(self, parent, name, *, optional=False, normalize=True):
        fd = self._open(parent, name, optional=optional)
        if fd is None:
            return None
        expected = _identity(os.fstat(fd))
        with open(fd, "rb", closefd=False) as stream:
            data = stream.read(LIMIT + 1)
        if len(data) != expected[3] or _identity(os.fstat(fd)) != expected:
            raise ConfigError("Configuration changed during read")
        if not normalize:
            return data.decode("utf-8")
        # Preserve Path.read_text's universal newlines after checking the raw byte limit.
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")

    def select(self, path, discover):
        self.selection = _select(path, discover)
        self.origin = path, discover
        self.root, identity = self.selection
        if identity is None:
            raise ConfigError("Project root is missing or inaccessible")
        root = self._open(None, self.root, directory=True, expected=identity)
        self.folder = self._open(root, ".reinsly", directory=True, optional=True)
        self.settings = project_settings(self)

    def read(self, path):
        return tomllib.loads(self.text(None, path))

    def local(self, name):
        if self.profiles is None:
            self.profiles = self._open(self.folder, "profiles", directory=True)
        return tomllib.loads(self.text(self.profiles, name))

    def __exit__(self, kind, error, traceback):
        try:
            if error is None:
                for parent, name, key in reversed(self.bindings):
                    if _binding(parent, name) != key:
                        raise ConfigError("Configuration changed during resolution")
                if self.selection and _select(*self.origin) != self.selection:
                    raise ConfigError("Project root changed during resolution")
            elif isinstance(error, (OSError, UnicodeError, tomllib.TOMLDecodeError, RecursionError)):
                raise ConfigError("Missing, unreadable or malformed TOML file") from None
        except OSError:
            raise ConfigError("Cannot verify configuration") from None
        finally:
            for fd in reversed(self.fds):
                os.close(fd)


def read(path):
    with ProjectFiles() as files:
        return files.read(path)


def project_settings(files):
    """Avoid loading the numeric parser for a complete, literal v1 header."""
    files.version = 1
    if files.folder is None:
        return {}
    text = files.text(files.folder, "config.toml", optional=True)
    if text is None:
        return {}
    line, _, rest = text.partition("\n")
    key, _, value = line.partition("=")
    if key.strip(" \t") == "schema_version" and value.strip(" \t") == "1":
        project = tomllib.loads(rest)
        if "schema_version" in project:
            raise ConfigError("Duplicate schema_version")
    else:
        project = tomllib.loads(text)
        version = project.pop("schema_version", None)
        if type(version) is not int or version not in (1, 2):
            raise ConfigError("Expected schema_version = 1 or 2")
        files.version = version
    return project


def simple_opt_out(project):
    """Only a closed, fully checked subset can omit full policy resolution."""
    hooks = project.get("hooks")
    owner = project.get("continuity", {"owner": "auto"})
    return (project.keys() <= {"hooks", "continuity"}
            and isinstance(hooks, dict) and hooks.keys() <= set(HOOKS)
            and all(type(value) is bool for value in hooks.values())
            and hooks.get("session_start") is False and not hooks.get("stop")
            and isinstance(owner, dict) and owner.keys() == {"owner"} and owner["owner"] in OWNERS)


def layers(files, personal):
    import re
    from . import PACKAGE
    project = files.settings.copy()
    presets = project.pop("profiles", [])
    if (not isinstance(presets, list) or not all(isinstance(x, str) for x in presets)
            or len(presets) > 32 or len(set(presets)) != len(presets)):
        raise ConfigError("Expected up to 32 distinct profiles")
    shipped = PACKAGE / "profiles"
    yield "default", read(shipped / "default.toml")
    if personal is not None:
        yield "personal", personal
    for name in presets:
        if name in ("apple", "strict"):
            yield name, read(shipped / (name + ".toml"))
        elif re.fullmatch(r"local/[a-z0-9_-]{1,48}", name):
            yield name, files.local(name[6:] + ".toml")
        else:
            raise ConfigError("Unknown profile. Use apple, strict or local/<name>")
    yield "project", project
