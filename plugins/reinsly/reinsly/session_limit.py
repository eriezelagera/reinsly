"""User-enabled session deadlines, independent of the replaceable hint cache."""
import json
import os
import time

from .state import _locked, _safe, atomic_write, unique_fields

UNKNOWN = {"status": "unknown"}


def read_limit(path):
    info = path.lstat()
    if not _safe(info) or info.st_size > 512:
        raise ValueError
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not os.path.samestat(info, os.fstat(fd)):
            raise ValueError
        record = json.loads(f.read(513), object_pairs_hook=unique_fields)
    if (not isinstance(record, dict) or set(record) != {"start", "hours", "deadline", "last", "enabled", "sent"}
            or any(type(record[k]) is not bool for k in ("enabled", "sent"))
            or any(type(record[k]) is not int for k in ("start", "hours", "deadline", "last"))
            or not 0 < record["start"] < record["deadline"] < 2**63
            or record["deadline"] != record["start"] + record["hours"] * 3600
            or not record["start"] <= record["last"] < 2**63
            or (record["sent"] and record["last"] < record["deadline"])):
        raise ValueError
    return record


def limit(scope, action, now, *, start=None, hours=24):
    """Only the host or project can supply an authoritative original start time."""
    file = scope.file.with_suffix(".limit")
    now = int(now)
    if action not in ("status", "enable", "disable", "cue") or not scope.session:
        return UNKNOWN
    try:
        if action != "enable":
            try:
                file.lstat()
            except FileNotFoundError:
                return UNKNOWN
        elif (type(start) is not int or not 0 < start <= now or type(hours) is not int
              or hours <= 0 or start + hours * 3600 >= 2**63):
            return UNKNOWN
        with _locked(scope):
            try:
                record = read_limit(file)
            except FileNotFoundError:
                if action != "enable":
                    return UNKNOWN
                record = dict(start=start, hours=hours, deadline=start + hours * 3600,
                              last=now, enabled=True, sent=False)
            if now < record["last"] or (action == "enable" and start != record["start"]):
                return UNKNOWN
            if action in ("enable", "disable"):
                record["enabled"] = action == "enable"
            due = now >= record["deadline"]
            remind = action == "cue" and record["enabled"] and due and not record["sent"]
            if remind:
                record["sent"] = True
            if action != "cue" or remind:
                record["last"] = now
                atomic_write(file, json.dumps(record).encode())
            status = ("due" if due else "active") if record["enabled"] else "disabled"
            return dict(status=status, deadline=record["deadline"], remind=remind)
    except (OSError, ValueError, RecursionError):
        return UNKNOWN


def _format_handoff(config, candidate, scope_id, facts, verify):
    """Render a verified project projection only after an explicit check confirms expiry."""
    from .config import bounded_text, identifier
    from .state import digest

    unavailable = dict(status="unavailable", text="Session expired. Verified handoff details unavailable.")
    fields = {"scope_id", "candidate", "progress", "blockers", "boundary", "next_action"}
    if not callable(verify) or type(facts) is not dict or len(facts) != len(fields) or type(candidate) is not str:
        return unavailable
    # Pin the strings we will display before handing control to the project.
    record = facts.copy()
    if (not all(type(k) is str for k in record) or record.keys() != fields
            or not all(type(v) is str and bounded_text(v) and v.replace("\u200d", "").strip()
                       for v in record.values())
            or record["candidate"] != candidate or not identifier(record["scope_id"])
            or (scope_id is not None and scope_id != record["scope_id"])):
        return unavailable
    try:
        accepted = verify(config.root.resolve(strict=True), record["scope_id"], candidate,
                          config.policy_digest(), digest(record))
    except Exception:
        # Project exceptions can contain private checkpoint details.
        return unavailable
    if accepted is not True:
        return unavailable

    def sentence(value):
        return value if value.endswith((".", "!", "?", "。", "！", "？")) else value + "."

    parts = [sentence(record[k]) for k in ("progress", "blockers", "boundary")]
    return dict(status="formatted", text=" ".join([
        "Session expired.", *parts, "In a fresh session, " + sentence(record["next_action"])]))


def run_limit(root, config, action):
    from .hooks import session_scope
    thread = os.environ.get("CODEX_THREAD_ID")
    if not thread:
        return UNKNOWN
    try:
        scope = session_scope(root.resolve(), thread, config)
        if not scope.session:
            return UNKNOWN
        start = None
        if action == "enable":
            from .session_title import connection, current_thread
            with connection() as request:
                start = current_thread(scope, request).get("createdAt")
        return limit(scope, action, time.time(), start=start, hours=config.get("session.limit_hours", 24))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return UNKNOWN
