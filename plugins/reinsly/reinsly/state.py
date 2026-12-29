"""Best-effort local hints. No authority is derived from this cache."""
import fcntl
import json
import os
import re
import stat
import threading
import time
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

TTL = 86400
LIMIT = 65536
FIELDS = {"issued", "diagnosed", "verified", "workflow", "title"}


def unique_fields(pairs):
    """Reject ambiguous JSON objects in phase evidence and session deadlines."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate record field")
    return result


def digest(*values):
    import hashlib
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def cache_base():
    # Avoid importing tempfile and probing with a write on the common path.
    folder = os.environ.get("TMPDIR")
    if (folder and os.path.isabs(folder) and os.path.isdir(folder)
            and os.access(folder, os.W_OK | os.X_OK)):
        return Path(folder)
    import tempfile
    return Path(tempfile.gettempdir())


def cache_directory(base):
    return base / f"reinsly-{os.getuid()}"


@dataclass(frozen=True)
class Scope:
    workspace: str
    session: str
    revision: str
    policy: str
    base: Path

    @property
    def file(self):
        return cache_directory(self.base) / (digest(self.workspace, self.session) + ".json")

    @property
    def epoch(self):
        return digest(self.revision, self.policy)


def _safe(info, directory=False):
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    return (expected(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == (0o700 if directory else 0o600)
            and (directory or info.st_nlink == 1))


# A process normally shares one cache lock file. Let local writers sleep on
# a mutex instead of racing each other for the short cross-process deadline.
_local_writer = threading.Lock()


@contextmanager
def _locked(scope):
    if not _local_writer.acquire(timeout=0.5):
        raise BlockingIOError("Busy local writer")
    try:
        with _file_lock(scope):
            yield
    finally:
        _local_writer.release()


@contextmanager
def _file_lock(scope):
    if not (scope.session and scope.workspace):
        raise OSError("Missing scope")
    folder = scope.file.parent
    folder.mkdir(mode=0o700, exist_ok=True)
    if not _safe(folder.lstat(), True):
        raise OSError("Unsafe cache")
    fd = os.open(folder / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not _safe(os.fstat(fd)):
            raise OSError("Unsafe lock")
        end = time.monotonic() + 0.08
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise
                time.sleep(0.002)
        yield
    finally:
        os.close(fd)


def _valid(data):
    return (isinstance(data, dict) and data.keys() <= FIELDS
            and all(isinstance(values, list)
                    and all(isinstance(tag, str) and re.fullmatch(r"[a-z0-9_-]{1,64}", tag)
                            for tag in values) for values in data.values()))


def _read(file):
    try:
        info = file.lstat()
        if not _safe(info) or info.st_size > LIMIT:
            return {}
        record = json.loads(file.read_bytes())
        if (isinstance(record, dict) and type(record.get("time")) in (int, float)
                and _valid(record.get("data"))):
            return record
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def load_state(scope, now):
    try:
        if not scope.session or not scope.workspace or not _safe(scope.file.parent.lstat(), True):
            return {}
        item = _read(scope.file)
        if item.get("epoch") == scope.epoch and 0 <= now - item["time"] < TTL:
            return item["data"]
    except OSError:
        pass
    return {}


def update_state(scope, delta, now, *, remove=None, claim=False):
    if not _valid(delta):
        return False
    try:
        with _locked(scope):
            file = scope.file
            if file.is_symlink() or (file.exists() and not _safe(file.lstat())):
                return False
            record = _read(file)
            if record.get("epoch") == scope.epoch:
                now = max(now, record["time"])
            data = load_state(scope, now)
            if claim and any(set(values).intersection(data.get(field, []))
                             for field, values in delta.items()):
                return False
            for key, values in (remove or {}).items():
                data[key] = sorted(set(data.get(key, [])) - set(values))
            for key, values in delta.items():
                data[key] = sorted(set(data.get(key, [])) | set(values))
            encoded = json.dumps({"time": now, "epoch": scope.epoch, "data": data}).encode()
            if len(encoded) > LIMIT:
                return False
            atomic_write(file, encoded)
            return True
    except OSError:
        return False


def atomic_write(file, encoded):
    """Under the scope lock, clean only the temporary inode we created."""
    import tempfile
    temp = tempfile.NamedTemporaryFile(dir=file.parent, delete=False)
    identity = os.fstat(temp.fileno())
    try:
        with temp:
            temp.write(encoded)
        if not os.path.samestat(identity, os.lstat(temp.name)):
            raise OSError("Temporary identity changed")
        os.replace(temp.name, file)
    finally:
        with suppress(FileNotFoundError):
            if os.path.samestat(identity, os.lstat(temp.name)):
                os.unlink(temp.name)


def clear(scope):
    with suppress(OSError), _locked(scope):
        if _safe(scope.file.lstat()):
            scope.file.unlink()


def cleanup(scope, now):
    with suppress(OSError), _locked(scope):
        for file in scope.file.parent.glob("*.json"):
            if re.fullmatch(r"[a-f0-9]{64}\.json", file.name) and _safe(file.lstat()):
                record = _read(file)
                if not record or now - record["time"] >= TTL:
                    file.unlink()
