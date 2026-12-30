"""Private working directories. Never recursively remove untracked contents."""
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile


DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _absent(parent, name):
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return "absent"
    return "present"


def _verify(parent, name, handle, mode):
    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if (not os.path.samestat(info, os.fstat(handle)) or info.st_uid != os.getuid()
            or info.st_dev != os.fstat(parent).st_dev or info.st_mode != mode
            or (stat.S_ISREG(mode) and info.st_nlink != 1)):
        raise OSError("Scratch identity unavailable")
    return f"{info.st_dev}:{info.st_ino}"


def _hold(stack, fd):
    stack.callback(os.close, fd)
    return fd


@contextmanager
def private_directory(purpose, *, run=None, quiescent=None):
    """Short probes release on scope exit. Tracked directories release at run exit."""
    if not re.fullmatch("[a-z][a-z0-9-]{0,31}", purpose):
        raise ValueError("Invalid scratch purpose")
    with ExitStack() as local:
        stack = local if run is None else run._handles
        base = Path(tempfile.gettempdir()).resolve(strict=True)
        parent = _hold(stack, os.open(base, DIR))

        def trusted():
            info = base.lstat()
            if (not os.path.samestat(info, os.fstat(parent)) or info.st_uid not in (0, os.getuid())
                    or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
                raise OSError("Unsafe scratch parent")

        trusted()
        key = run.reserve("scratch_dir") if run else secrets.token_hex(16)
        name = f"reinsly-{purpose}-{key}"
        path = str(base / name)
        os.mkdir(name, 0o700, dir_fd=parent)
        handle = _hold(stack, os.open(name, DIR, dir_fd=parent))

        def verify():
            trusted()
            return _verify(parent, name, handle, stat.S_IFDIR | 0o700)

        def ready_to_remove(resource):
            if quiescent is not None and quiescent() is not True:
                raise OSError("Scratch consumer unverified")
            if run is not None and run.check_release(resource) is not True:
                raise OSError("Scratch release unverified")
            verify()

        def remove():
            ready_to_remove(key)
            os.rmdir(name, dir_fd=parent)
            return True

        def observe():
            trusted()
            return _absent(parent, name)

        if run:
            run.bind_created(key, verify(), remove, observe)
            run._scratch_parent[key] = None
            run._scratch[path] = key, handle, verify, ready_to_remove
            with run.use(key):
                yield path
            return
        try:
            verify()
            yield path
        finally:
            try:
                if remove() and observe() != "absent":
                    raise OSError
            except OSError:
                print("Scratch directories with unverified cleanup: 1", file=sys.stderr)


def directory_lease(run, directory):
    """Dependency for a consumer of this directory and its registered files."""
    return run._scratch[directory][0]


def create_file(run, directory, data=b"", *, kind="scratch_file"):
    """Create only generated entries inside a live, exclusive tracked directory."""
    if kind not in ("scratch_file", "temporary_script", "transient_log", "diagnostic"):
        raise ValueError("Unsupported scratch type")
    parent, fd, verify, ready_to_remove = run._scratch[directory]
    verify()
    key = run.reserve(kind, depends=[parent])
    run._scratch_parent[key] = parent
    handle = _hold(run._handles, os.open(key, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW,
                                       0o600, dir_fd=fd))

    def identity():
        return _verify(fd, key, handle, stat.S_IFREG | 0o600)

    def remove():
        ready_to_remove(key)
        identity()
        os.unlink(key, dir_fd=fd)
        return True

    def observe():
        verify()
        return _absent(fd, key)

    verify()
    run.bind_created(key, identity(), remove, observe)
    with os.fdopen(os.dup(handle), "wb") as output:
        output.write(data)
    return Path(directory) / key
