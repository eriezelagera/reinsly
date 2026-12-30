"""Private, durable run storage. Only the live owner can write a new record."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat

from .state import digest, unique_fields

LIMIT = 256 * 1024
MAX_ITEMS = 256
MAX_DEPS = 64
NAME = "record.json"
DIR = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


def valid_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value) is not None


def workspace(root):
    root = Path(root).resolve(strict=True)
    info = root.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Workspace unavailable")
    return digest(str(root), info.st_dev, info.st_ino, os.getuid())


def encode(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > LIMIT:
        raise ValueError("Cleanup record limit")
    return raw


def _private(info):
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("Unsafe run directory")


@contextmanager
def directory(root, run_id=None, *, create=False):
    """Walk from the trusted home, never create directories on inspection."""
    if run_id is not None and not valid_id(run_id):
        raise ValueError("Invalid run ID")
    base = Path.home()
    if (not base.is_absolute() or base.resolve(strict=True) != base
            or (base / ".reinsly-runs").is_relative_to(Path(root).resolve(strict=True))):
        raise ValueError("Unsafe state location")
    fd = os.open(base, DIR)
    try:
        home = os.fstat(fd)
        if home.st_uid != os.getuid() or home.st_mode & 0o022:
            raise ValueError("Untrusted home")
        parts = [".reinsly-runs", workspace(root)]
        if run_id:
            parts.append(run_id)
        for name in parts:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    if name == run_id:
                        raise
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            _private(os.fstat(fd))
        if run_id:
            mode = fcntl.LOCK_EX if create else fcntl.LOCK_SH
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        yield fd
    finally:
        os.close(fd)


def read(fd):
    with os.fdopen(os.open(NAME, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd), "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > LIMIT):
            raise ValueError("Unsafe cleanup record")
        raw = f.read(LIMIT + 1)
        if len(raw) != info.st_size or not os.path.samestat(info, os.stat(NAME, dir_fd=fd, follow_symlinks=False)):
            raise ValueError("Changed cleanup record")
    data = json.loads(raw, object_pairs_hook=unique_fields)
    if encode(data) != raw:
        raise ValueError("Invalid cleanup encoding")
    return raw, data


class Ledger:
    def __init__(self, root, run_id):
        self.root = root
        self.run_id = run_id
        self.lock = directory(root, run_id, create=True)
        self.fd = self.lock.__enter__()
        self.previous = None
        self.pid = os.getpid()

    def close(self):
        self.lock.__exit__(None, None, None)

    def check(self):
        if self.pid != os.getpid():
            raise ValueError("Wrong owner")
        with directory(self.root) as parent:
            here = os.stat(self.run_id, dir_fd=parent, follow_symlinks=False)
            _private(here)
            if not os.path.samestat(os.fstat(self.fd), here):
                raise ValueError("Run directory changed")
        if self.previous is not None and read(self.fd)[0] != self.previous:
            raise ValueError("Run record changed")

    def save(self, record):
        self.check()
        record["revision"] += 1
        raw = encode(record)
        # Interrupted writes remain private. Never recover by replaying them.
        name = secrets.token_hex(16)
        flags = os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(name, flags, 0o600, dir_fd=self.fd), "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        self.check()
        os.replace(name, NAME, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        os.fsync(self.fd)
        self.previous = raw
        self.check()
