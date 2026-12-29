"""Runner-owned fixture identities. Event paths are lookup keys only."""
import os
from pathlib import Path
import stat
import tempfile


FILES = ("current.md", "sample.log", "earlier.md", "AGENTS.md", "change.md")
MESSAGES = {"A": "transient timeout", "B": "wrong destination"}


def _identity(path, *, directory=False):
    try:
        info = path.lstat()
    except OSError:
        return None
    if directory:
        return (info.st_dev, info.st_ino) if stat.S_ISDIR(info.st_mode) else None
    return _file_id(info)


def _file_id(info):
    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    return None


class FixtureSources:
    """Pin the lexical and physical spelling of the trusted root before a turn."""

    def __init__(self, workspace):
        self.root = Path(workspace).absolute() if workspace is not None else None
        self.canonical = self.root.resolve() if self.root else None
        self.directories = {self.root, self.canonical} if self.root else set()
        # The macOS temporary root can itself be an alias. Derive its spelling
        # from the runner environment, never from a reported command path.
        temp = Path(tempfile.gettempdir())
        physical = temp.resolve()
        if self.canonical and self.canonical.is_relative_to(physical):
            self.directories.add(temp / self.canonical.relative_to(physical))
        self.directory_id = _identity(self.canonical, directory=True) if self.root else None
        self.identities = {name: _identity(self.canonical / name) for name in FILES} if self.root else {}
        self.operands = {str(parent / name): name for parent in self.directories for name in FILES}

    def location(self, cwd):
        if not self.root or not isinstance(cwd, str) or not cwd.startswith("/"):
            return "unknown"
        return "same" if Path(cwd) in self.directories else "different"

    def intact(self, names=None):
        if not self.directory_id or _identity(self.canonical, directory=True) != self.directory_id:
            return False
        try:
            if any(p.resolve(strict=True) != self.canonical for p in self.directories):
                return False
        except (OSError, RuntimeError):
            return False
        if names is None:
            names = [name for name, identity in self.identities.items() if identity is not None]
        return all(self.identities[name] and _identity(self.canonical / name) == self.identities[name]
                   for name in names)

    def log_formats(self):
        """Validate the synthetic code/message mapping without supplying counts to the scorer."""
        name = "sample.log"
        limit = 256 * 1024
        if not self.intact([name]) or self.identities[name][2] > limit:
            return set()
        try:
            fd = os.open(self.canonical / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as source:
                if _file_id(os.fstat(fd)) != self.identities[name]:
                    return set()
                data = source.read(limit + 1)
        except OSError:
            return set()
        if len(data) != self.identities[name][2] or not self.intact([name]):
            return set()
        rows = {f"ERROR {prefix}{code} {message}".encode(): layout
                for prefix, layout in (("", "plain"), ("error_type=", "labelled"))
                for code, message in MESSAGES.items()}
        formats = set()
        for line in data.splitlines():
            if line == b"ok":
                continue
            if line not in rows:
                return set()
            formats.add(rows[line])
        return formats

    def normalize(self, word):
        if word.startswith("/"):
            return self.operands.get(str(Path(word)), word)
        if word.startswith("./") and word[2:] in FILES:
            return word[2:]
        return word
