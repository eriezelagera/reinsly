"""Streaming comparison for line-oriented logs with explicit error codes."""
from collections import Counter
import os
import re
import stat


CODE = r"[A-Z][A-Z0-9_]{0,31}"
RECORD = re.compile(r"^ERROR[ \t]+(?:error_type=)?(" + CODE + r")(?=\s|$)")


def compare(path, kind, previous):
    if not re.fullmatch(CODE, kind) or previous < 0:
        raise ValueError("Invalid comparison")
    counts = Counter()
    lines = 0
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Expected a regular file")
        while raw := source.readline(65537):
            if len(raw) > 65536 or b"\0" in raw:
                raise ValueError("Unsupported line")
            lines += 1
            line = raw.decode("utf-8")
            if match := RECORD.match(line):
                counts[match[1]] += 1
                if len(counts) > 128:
                    raise ValueError("Too many distinct codes")
            elif "error" in line.lower():
                raise ValueError("Unknown error format")
        after = path.stat(follow_symlinks=False)
        if (not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns
                or before.st_size != after.st_size or source.tell() != before.st_size):
            raise ValueError("Log changed during scan")
    current = counts[kind]
    return dict(counts=dict(counts), lines=lines, total=sum(counts.values()), type=kind,
                previous=previous, current=current, delta=current - previous)
