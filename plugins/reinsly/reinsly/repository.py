"""Read-only Git queries for explicit project checks, never hook discovery."""
import hashlib
import os
import re
import stat
import subprocess


def git(root, *args, limit=None):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        command = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
                   "-c", "submodule.recurse=false", "-c", "core.trustctime=true",
                   "-c", "core.checkStat=default", *args]
        if limit is not None:
            return _bounded(command, root, env, limit)
        return subprocess.check_output(command, cwd=root, env=env, timeout=15, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Git evidence unavailable") from None


def _bounded(command, root, env, limit):
    """Stop reading on overflow, even for an unterminated record."""
    import select
    import time
    output = bytearray()
    end = time.monotonic() + 15
    with subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            while len(output) <= limit:
                left = end - time.monotonic()
                if left <= 0 or not select.select([child.stdout], [], [], left)[0]:
                    raise ValueError("Git output timed out")
                chunk = os.read(child.stdout.fileno(), min(65536, limit + 1 - len(output)))
                if not chunk:
                    if child.wait(timeout=max(0, end - time.monotonic())):
                        raise ValueError("Git command failed")
                    return bytes(output)
                output.extend(chunk)
            raise ValueError("Git output exceeds review limit")
        finally:
            if child.poll() is None:
                child.kill()


def revision(root, ref):
    if not isinstance(ref, str) or not ref or ref.startswith("-") or not ref.isprintable():
        raise ValueError("Invalid revision")
    oid = git(root, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()
    if not re.fullmatch(rb"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
        raise ValueError("Invalid identity")
    return oid.decode("ascii")


def working_blob(root, raw, algorithm, *, mode=None):
    """Read bytes under a pinned directory. Only untracked text additions need line counts."""
    parts = raw.split(b"/")
    if {b"", b".", b".."}.intersection(parts):
        raise ValueError
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, directory)
    try:
        for name in parts[:-1]:
            child = os.open(name, directory, dir_fd=fd)
            os.close(fd)
            fd = child
        if mode == b"120000":
            target = os.readlink(parts[-1], dir_fd=fd)
            data = f"blob {len(target)}\0".encode() + target
            return hashlib.new(algorithm, data, usedforsecurity=False).hexdigest().encode(), 0
        if not stat.S_ISREG(os.stat(parts[-1], dir_fd=fd, follow_symlinks=False).st_mode):
            raise ValueError
        file = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
    finally:
        os.close(fd)
    with os.fdopen(file, "rb") as stream:
        info = os.fstat(file)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError
        identity = hashlib.new(algorithm, f"blob {info.st_size}\0".encode(), usedforsecurity=False)
        lines = length = 0
        last = b""
        while chunk := stream.read(65536):
            if mode is None:
                if b"\0" in chunk:
                    raise ValueError
                lines += chunk.count(b"\n")
            length += len(chunk)
            last = chunk[-1:]
            identity.update(chunk)
        after = os.fstat(file)
        if (length != info.st_size or after.st_mtime_ns != info.st_mtime_ns
                or after.st_ctime_ns != info.st_ctime_ns):
            raise ValueError
        return identity.hexdigest().encode(), lines + int(mode is None and last not in (b"", b"\n"))


def content_gaps(root, tracked, *, skip=()):
    """Check every apparently unchanged file against its index blob, including binary files."""
    for path, (mode, expected) in tracked.items():
        if path in skip:
            continue
        try:
            algorithm = "sha256" if len(expected) == 64 else "sha1"
            actual, _ = working_blob(root, path, algorithm, mode=mode)
            if actual == expected:
                continue
        except (OSError, ValueError):
            pass
        yield path


def working_gaps(root, base):
    """Identify hidden entries and opaque nested repositories without entering them."""
    hidden, links, tracked = set(), set(), {}
    for entry in git(root, "ls-files", "--cached", "--stage", "-v", "-z").split(b"\0"):
        if not entry:
            continue
        metadata, _, path = entry.partition(b"\t")
        tag, mode, oid, stage = metadata.split()
        if len(tag) != 1 or not path:
            raise ValueError("Invalid index record")
        if mode == b"160000":
            links.add(path)
        # -v lowercases assume-unchanged tags. S denotes skip-worktree.
        elif tag != b"H" or stage != b"0":
            hidden.add(path)
        else:
            tracked[path] = (mode, oid)
    # A staged removal or replacement may have erased the gitlink from the index.
    for entry in git(root, "ls-tree", "-r", "-z", base).split(b"\0"):
        if entry.startswith(b"160000 "):
            _, _, path = entry.partition(b"\t")
            if not path:
                raise ValueError("Invalid tree record")
            links.add(path)
    return hidden, links, tracked


def check_workspace(root, *, working=True, query=git):
    # core.worktree can redirect status and diff even when --show-prefix is empty.
    top = query(root, "rev-parse", "--show-toplevel").removesuffix(b"\n")
    if not os.path.isabs(top) or not os.path.samefile(root, top):
        raise ValueError("Expected checkout root")
    if not working:
        return
    # A repository-defined clean filter can execute even during a read-only diff.
    keys = query(root, "config", "--name-only", "--null", "--list").lower().split(b"\0")
    if any(key.startswith(b"filter.") and key.endswith((b".clean", b".process")) for key in keys):
        raise ValueError("Cannot safely inspect working tree filters")
