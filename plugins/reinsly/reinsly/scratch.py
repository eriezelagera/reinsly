"""Private working directories. Never recursively remove untracked contents."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat
import sys
import tempfile


@contextmanager
def private_directory(purpose):
    path = Path(tempfile.mkdtemp(prefix=f"reinsly-{purpose}-"))
    identity = path.lstat()
    try:
        yield str(path)
    finally:
        try:
            current = path.lstat()
            if (not os.path.samestat(identity, current) or current.st_uid != os.getuid()
                    or not stat.S_ISDIR(current.st_mode) or stat.S_IMODE(current.st_mode) != 0o700):
                raise OSError
            # An empty-directory removal also refuses new entries and symlinks.
            path.rmdir()
        except OSError:
            print("Scratch directories with unverified cleanup: 1", file=sys.stderr)
