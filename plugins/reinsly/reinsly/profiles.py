"""Load bounded local data only. Never follow project-provided links."""
import re
import tomllib
from pathlib import Path
from stat import S_ISREG

from . import PACKAGE


class ConfigError(ValueError):
    """Safe, user-facing diagnostic."""


def project_root(path: Path):
    path = path.resolve()
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def read(path):
    try:
        info = path.lstat()
        if not S_ISREG(info.st_mode) or info.st_size > 65536:
            raise ConfigError("Expected a regular TOML file up to 64 KiB")
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, RecursionError):
        raise ConfigError("Missing, unreadable or malformed TOML file") from None


def layers(root, personal):
    folder = root / ".reinsly"
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ConfigError("Invalid project configuration directory")
    file = folder / "config.toml"
    project = read(file) if file.exists() or file.is_symlink() else {"schema_version": 1}
    version = project.pop("schema_version", None)
    if type(version) is not int or version != 1:
        raise ConfigError("Expected schema_version = 1")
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
            path = shipped / (name + ".toml")
        elif re.fullmatch(r"local/[a-z0-9_-]{1,48}", name):
            directory = folder / "profiles"
            if directory.is_symlink():
                raise ConfigError("Profile directory cannot be a link")
            path = directory / (name[6:] + ".toml")
        else:
            raise ConfigError("Unknown profile. Use apple, strict or local/<name>")
        yield name, read(path)
    yield "project", project
