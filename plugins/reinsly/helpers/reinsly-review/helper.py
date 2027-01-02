"""Preview the staged text delta, or send that exact preview to an approved reviewer."""
import argparse
from functools import partial
import hashlib
import os
from pathlib import Path
import subprocess
import sys


DIFF = ("diff", "--cached", "--no-relative", "--no-ext-diff", "--no-textconv", "--no-color",
        "--no-renames", "--ignore-submodules=none", "--ita-invisible-in-index", "--raw", "-z", "--no-abbrev")


def snapshot(git):
    # Reading a split index can refresh the shared file's timestamp even without locks.
    metadata = git("rev-parse", "--absolute-git-dir").removesuffix(b"\n")
    with os.scandir(metadata) as entries:
        if any(entry.name.startswith(b"sharedindex.") for entry in entries):
            raise ValueError("Read-only preview requires a checkout without sharedindex files")
    base = git("rev-parse", "--verify", "HEAD^{commit}").strip().decode("ascii")
    return base, git(*DIFF, base, "--"), metadata


def packet(git, base, raw, metadata):
    fields = raw.split(b"\0")
    if fields[-1] or len(fields) % 2 != 1 or not all(fields[1::2]):
        raise ValueError("Incomplete staged inventory")
    records = fields[:-1:2]
    if not 1 <= len(records) <= 64:
        raise ValueError("Stage between 1 and 64 changed files")

    # Inspect both sides, including bytes outside the visible hunks.
    remaining = 2 * 1024 * 1024
    for record in records:
        old, new, before, after, status = record[1:].split()
        if not record.startswith(b":") or status not in (b"A", b"D", b"M"):
            raise ValueError("Unsupported or unresolved change")
        for mode, oid in ((old, before), (new, after)):
            if mode == b"000000":
                continue
            if mode not in (b"100644", b"100755"):
                raise ValueError("Review supports regular files only")
            size = int(git("cat-file", "-s", oid))
            remaining -= size
            if remaining < 0:
                raise ValueError("Changed files exceed 2 MiB across both versions")
            if "\0" in git("cat-file", "blob", oid, limit=size).decode("utf-8"):
                raise ValueError("Binary file in staged changes")

    # Generate the patch only after checking sizes. Bind it to that same inventory.
    # Even --cached can reuse stat-matching working files instead of loose blobs.
    # Run from the Git directory with no changed paths available for that shortcut.
    for path in fields[1::2]:
        try:
            os.lstat(os.path.join(metadata, path.split(b"/", 1)[0]))
        except FileNotFoundError:
            continue
        raise ValueError("Changed path overlaps Git metadata")
    combined = git("--git-dir=.", "--work-tree=.", *DIFF, "--full-index", "--binary", "--patch",
                   base, "--", cwd=metadata, limit=len(raw) + 1 + 120000)
    if not combined.startswith(raw + b"\0"):
        raise ValueError("Staged inventory changed")
    patch = combined[len(raw) + 1:]
    if (patch.count(b"\ndiff --git ") + int(patch.startswith(b"diff --git ")) != len(records)
            or b"\nGIT binary patch\n" in patch):
        raise ValueError("Incomplete or binary patch")
    if any(not c.isprintable() and c not in "\n\t" for c in patch.decode("utf-8")):
        raise ValueError("Unsafe control characters in patch")
    return f"Base {base}\nStaged delta SHA256 {hashlib.sha256(raw).hexdigest()}\n\n".encode() + patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dispatch", metavar="SHA256", help="digest of the authorized preview")
    parser.add_argument("reviewer", nargs=argparse.REMAINDER, help="absolute reviewer executable and arguments")
    args = parser.parse_args()
    if args.dispatch is None and args.reviewer:
        parser.error("Preview takes no reviewer")
    if args.dispatch is not None and (not args.reviewer or not Path(args.reviewer[0]).is_absolute()):
        parser.error("Dispatch requires an absolute reviewer executable")

    # The Git query layer clears inherited Git settings. Never silently change candidates.
    redirects = ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
    if any(key in os.environ for key in redirects):
        parser.error("Review requires the default checkout, object store and index")

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from reinsly.config import resolve
    from reinsly.repository import check_workspace, git

    def query(root, *args, cwd=None, limit=256 * 1024):
        return git(cwd or root, "--no-lazy-fetch", *args, limit=limit)

    try:
        root = Path.cwd()
        if not resolve(root, discover=True).allows("reinsly-review"):
            parser.error("Project disabled reinsly-review")
        check_workspace(root, query=query)
        run = partial(query, root)
        candidate = snapshot(run)
        data = packet(run, *candidate)
        digest = hashlib.sha256(data).hexdigest()
        if snapshot(run) != candidate:
            parser.error("Staged candidate changed")
        if args.dispatch is None:
            # Finish the preview before releasing its digest. Keep stdout itself open.
            with open(1, "wb", closefd=False) as preview:
                preview.write(data)
            print("SHA256", digest, file=sys.stderr)
            return 0
        if args.dispatch != digest:
            parser.error("Preview digest mismatch")
        # communicate(input=...) suppresses broken pipes. Require a full write and flush.
        with subprocess.Popen(args.reviewer, stdin=subprocess.PIPE) as reviewer:
            with reviewer.stdin as stream:
                stream.write(data)
        if snapshot(run) != candidate:
            parser.error("Candidate changed during review. Discard the result")
        return reviewer.returncode if reviewer.returncode >= 0 else 1
    except BrokenPipeError:
        parser.error("Incomplete transfer. Discard the result")
    except UnicodeError:
        parser.error("Review requires UTF-8 text")
    except ValueError as error:
        parser.error(str(error))
    except OSError:
        parser.error("Check project access and reviewer executable")


if __name__ == "__main__":
    sys.exit(main())
