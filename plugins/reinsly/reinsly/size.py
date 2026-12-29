"""Advisory production-line accounting against one explicit base."""
from collections import defaultdict
from functools import lru_cache
from fnmatch import fnmatchcase
import os

from .repository import check_workspace, content_gaps, git, revision, working_blob, working_gaps


def matches(path, pattern, *, descendants=False):
    parts = path.split("/")
    rules = pattern.split("/")

    @lru_cache(None)
    def visit(i, j):
        if descendants and i == len(parts):
            return True
        if j == len(rules):
            return i == len(parts)
        if rules[j] == "**":
            return visit(i, j + 1) or (i < len(parts) and visit(i + 1, j))
        return i < len(parts) and fnmatchcase(parts[i], rules[j]) and visit(i + 1, j + 1)

    return visit(0, 0)


def changes(root, revisions):
    submodules = "--ignore-submodules=all" if len(revisions) == 1 else "--ignore-submodules=none"
    records = iter(git(root, "diff", "--raw", "--numstat", "--no-abbrev", "-z", "--no-renames",
                       "--no-ext-diff", "--no-textconv", submodules,
                       *revisions, "--").split(b"\0"))
    modes = {}
    for line in records:
        if line.startswith(b":"):
            path = next(records, None)
            if not path or path in modes:
                raise ValueError
            modes[path] = line[1:].split()
        elif line:
            added, deleted, path = line.split(b"\t", 2)
            if path not in modes:
                raise ValueError
            yield path, modes.pop(path), added, deleted
    if modes:
        raise ValueError


def count(config, base, head=None):
    root = config.root
    include = config.get("size.include")
    exclude = config.get("size.exclude", ())
    if not include:
        raise ValueError
    check_workspace(root, working=head is None)
    revisions = [revision(root, base)]
    if head is not None:
        revisions.append(revision(root, head))
    elif git(root, "ls-files", "-u", "-z"):
        raise ValueError
    algorithm = "sha256" if len(revisions[0]) == 64 else "sha1"

    def included(raw, *, nested=False):
        path = os.fsdecode(raw)
        return (any(matches(path, p, descendants=nested) for p in include)
                and not any(matches(path, p) for p in exclude))

    added = deleted = 0
    moves = defaultdict(int)
    unknown = set()
    extra = set()
    if head is None:
        hidden, links, tracked = working_gaps(root, revisions[0])
        unknown.update(raw for raw in hidden if included(raw))
        unknown.update(raw for raw in links if included(raw, nested=True))
        unstaged = set(git(root, "diff", "--name-only", "--no-renames", "-z", "--no-ext-diff",
                           "--no-textconv", "--ignore-submodules=all", "--").split(b"\0"))
        scoped = {path: entry for path, entry in tracked.items() if included(path)}
        unknown.update(content_gaps(root, scoped, skip=unstaged))
        for raw in git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
            if raw.endswith(b"/"):
                if included(raw[:-1], nested=True):
                    unknown.add(raw[:-1])
            elif raw:
                extra.add(raw)
    regular = {b"000000", b"100644", b"100755"}
    for raw, metadata, plus, minus in changes(root, revisions):
        old, new, before, after, kind = metadata
        if raw in unknown or not included(raw, nested=b"160000" in (old, new)):
            continue
        if (old not in regular or new not in regular or raw in extra or kind not in (b"A", b"D", b"M")
                or not plus.isdigit() or not minus.isdigit()):
            unknown.add(raw)
        elif kind == b"D":
            moves[before] -= int(minus)
        elif kind == b"A":
            if after.strip(b"0"):
                moves[after] += int(plus)
            else:
                extra.add(raw)
        else:
            added += int(plus)
            deleted += int(minus)
    for raw in extra - unknown:
        if included(raw):
            try:
                identity, lines = working_blob(root, raw, algorithm)
                moves[identity] += lines
            except (ValueError, OSError):
                unknown.add(raw)
    # Only offset identical blobs when both sides are inside production scope.
    added += sum(max(0, delta) for delta in moves.values())
    deleted += sum(max(0, -delta) for delta in moves.values())
    return dict(status="PARTIAL" if unknown else "COMPLETE", base=revisions[0],
                head=revisions[1] if head is not None else "working",
                added=added, deleted=deleted, total=added + deleted,
                reference=config.get("size.reference", 500), uncounted=len(unknown))
