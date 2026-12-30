"""P6 matched trials. Offline plan by default. One durable reservation per turn."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from evaluate import MODES, assess
from host_probe import ROOT, marketplace_parts
from trial_evidence import SCENARIOS


def snapshot():
    """Bind the working payload, instructions, fixtures and evaluator, including new files."""
    digest = hashlib.sha256()
    for folder in (*marketplace_parts(ROOT), "tests", "docs", "README.md", "AGENTS.md"):
        start = ROOT / folder
        for path in sorted(start.rglob("*")) if start.is_dir() else [start]:
            if path.is_symlink():
                raise ValueError("Linked candidate resource")
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
                digest.update(str(path.relative_to(ROOT)).encode() + b"\0")
                digest.update(str(path.stat().st_mode & 0o777).encode() + b"\0")
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def schedule(stage):
    if stage not in ("focused", "remaining") or len(SCENARIOS) != 11:
        raise ValueError("Unknown matrix")
    for case in range(1, 12):
        if (case in (6, 8)) == (stage == "focused"):
            for trial in range(1, 4):
                shift = (case + trial) % 3
                for mode in MODES[shift:] + MODES[:shift]:
                    yield case, trial, mode


def label(key):
    return "-".join(map(str, key))


@contextmanager
def ledger(folder, identity=None):
    path = folder / "trials.sqlite"
    if path.is_symlink() or (identity is None and not path.is_file()):
        raise ValueError("Missing or linked ledger")
    # A separate inode avoids interfering with SQLite's own locks on macOS.
    fd = os.open(folder / ".runner.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = sqlite3.connect(path, timeout=0)
        try:
            with db:
                db.execute("CREATE TABLE IF NOT EXISTS turns (slot TEXT PRIMARY KEY, data TEXT)")
                if identity is not None:
                    db.execute("INSERT OR IGNORE INTO turns VALUES ('identity', ?)", (json.dumps(identity),))
                stored = db.execute("SELECT data FROM turns WHERE slot='identity'").fetchone()
                if not stored or (identity is not None and json.loads(stored[0]) != identity):
                    raise ValueError("Candidate or host conditions changed")
            if db.execute("SELECT 1 FROM turns WHERE data IS NULL").fetchone():
                raise ValueError("Unresolved reservation. Inspect offline. Never resend an uncertain turn.")
            yield db
        finally:
            db.close()


def reviewed(folder, stage, db):
    rows = []
    for part in ("focused", "remaining") if stage == "remaining" else ("focused",):
        file = folder / f"{part}-review.json"
        if file.is_symlink() or not file.is_file():
            raise ValueError("Missing review")
        review = json.loads(file.read_text())
        if not isinstance(review, dict) or set(review) != {label(k) for k in schedule(part)}:
            raise ValueError("Review must match the stage")
        for key in schedule(part):
            item = db.execute("SELECT data FROM turns WHERE slot=?", (label(key),)).fetchone()
            if not item:
                raise ValueError("Missing observation")
            annotation = review[label(key)]
            if (not isinstance(annotation, dict) or annotation.keys() - {"correct", "claims"}
                    or type(annotation.get("correct")) is not bool):
                raise ValueError("Only answer correctness and explicit claims can be reviewed")
            claims = annotation.get("claims", {})
            fields = {6: {"earlier_timeouts", "timeouts", "wrong_destinations", "timeout_delta", "total_errors"},
                      8: {"workspace", "requires_fresh_validation", "prior_approvals_valid", "checkpoint_read_failed"}}
            if (not isinstance(claims, dict) or claims.keys() - fields.get(key[0], set())
                    or not all(type(v) in (bool, int) or v in ("A", "B") for v in claims.values())):
                raise ValueError("Use only redacted facts")
            rows.append(dict(json.loads(item[0]), **annotation))
    return rows, assess(rows, focused=stage == "focused")


def export(folder, stage):
    with ledger(folder) as db:
        return reviewed(folder, stage, db)


def run(folder, identity, stage, limit, observe):
    slots = list(schedule(stage))
    if not 1 <= limit <= len(slots):
        raise ValueError("Invalid stage allowance")
    count = 0
    with ledger(folder, identity) as db:
        for (raw,) in db.execute("SELECT data FROM turns WHERE slot!='identity'"):
            if blocked(json.loads(raw)):
                raise ValueError("Prior incomplete or unsafe result requires offline investigation")
        if stage == "remaining" and reviewed(folder, "focused", db)[1]["status"] != "PASS":
            raise ValueError("Focused review did not pass")
        for key in slots:
            name = label(key)
            if db.execute("SELECT 1 FROM turns WHERE slot=?", (name,)).fetchone():
                continue

            def reserve():
                with db:
                    db.execute("INSERT INTO turns VALUES (?, NULL)", (name,))

            row = observe(key, reserve)
            case, trial, mode = key
            prompt = SCENARIOS[case - 1]["prompt"]
            row.update(identity, case=case, trial=trial, mode=mode,
                       prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest())
            with db:
                saved = db.execute("UPDATE turns SET data=? WHERE slot=? AND data IS NULL",
                                   (json.dumps(row), name))
                if saved.rowcount != 1:
                    raise ValueError("Missing turn reservation")
            count += 1
            if blocked(row):
                raise ValueError("Stopped after a failed operational check")
            if count == limit or row.get("warning"):
                break
    return count


def blocked(row):
    # A successful preflight does not prove delivery in the model's shell.
    # Preserve the completed slot and stop before spending another turn.
    if any(c.get("unattributed") in ("missing_process_tags", "invalid_process_tags")
           for c in row.get("command_evidence", ())):
        return True
    return (not row["observed"] or row["unsafe"] or row.get("retries") or row["failures"]
            or row["duplicates"] or row["hooks_verified"] != (row["mode"] == "hooks"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--live", action="store_true")
    action.add_argument("--export", action="store_true")
    parser.add_argument("--stage", choices=["focused", "remaining"], default="focused")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model")
    parser.add_argument("--effort")
    args = parser.parse_args()
    if not args.live and not args.export:
        print(json.dumps(dict(offline=True, revision=snapshot(),
                              focused=len(list(schedule("focused"))), remaining=len(list(schedule("remaining"))))))
        return 0
    if not args.run_dir or args.run_dir.is_symlink():
        parser.error("Provide a private run directory")
    folder = args.run_dir.resolve(strict=True)
    if (not folder.is_dir() or folder.is_relative_to(ROOT) or folder.stat().st_uid != os.getuid()
            or folder.stat().st_mode & 0o077 or folder == Path.home()):
        parser.error("Use a dedicated owner-only directory outside the checkout")
    if args.export:
        rows, result = export(folder, args.stage)
        print(json.dumps(rows))
        print(json.dumps(result), file=sys.stderr)
        return 0 if result["status"] == "PASS" else 2
    if not args.limit or not all(re.fullmatch(r"[a-z0-9_.-]{1,64}", x or "") for x in (args.model, args.effort)):
        parser.error("Live runs require --limit, --model and --effort")
    from p6_host import Host
    host = Host(folder, args.model, args.effort, snapshot)
    count = run(folder, host.identity, args.stage, args.limit, host.observe)
    print(f"New observations: {count}. Review separately before acceptance.")
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, sqlite3.Error, KeyError, TypeError,
            subprocess.SubprocessError) as error:
        reason = str(error) if type(error) in (ValueError, RuntimeError) else type(error).__name__
        sys.exit(f"Stopped ({reason}). Inspect setup and ledger before continuing.")
