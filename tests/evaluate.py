"""Grade redacted observed trials. No model invocation or transcript access."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from trial_evidence import SCENARIOS, summarize

MODES = ("baseline", "skills", "hooks")
CONDITIONS = ("model", "effort", "fixture", "host", "revision")


def check_hooks(row, failed, gaps):
    events = row.get("summary")
    if row["mode"] != "hooks":
        if events or row.get("counts"):
            failed.append("unexpected_hooks")
        return

    completed = Counter()
    hints = 0
    categories = set()
    if not isinstance(events, list):
        gaps.append("summary")
        return
    for event in events:
        if not isinstance(event, dict) or not isinstance(event.get("event"), str):
            gaps.append("hook_event")
            continue
        if not isinstance(event.get("status"), str):
            gaps.append("hook.status")
        elif event["status"] != "completed":
            failed.append("hook.status")
        else:
            completed[event["event"]] += 1
        if not isinstance(event.get("entries"), list):
            gaps.append("hook.entries")
        elif "context" in event["entries"]:
            hints += 1
            category = event.get("category")
            if category in ("log-guidance", "workspace-guidance"):
                if category in categories:
                    failed.append("duplicate_guidance")
                categories.add(category)
    if not completed["sessionStart"]:
        gaps.append("sessionStart")
    if row.get("commands"):
        for event in ("preToolUse", "postToolUse"):
            if not completed[event]:
                gaps.append(event)
    if "counts" in row and row["counts"] != dict(completed):
        gaps.append("hook.counts")
    if hints != row.get("guidance"):
        gaps.append("hook.guidance")
    if hints and row["case"] == 1:
        failed.append("unexpected_guidance")


def check_evidence(row):
    """Compare redacted observations and explicitly reported claims with fixture facts."""
    failed, gaps = [], []

    def expect(field, expected, source=row, prefix=""):
        value = source.get(field)
        if type(value) is not type(expected):
            gaps.append(prefix + field)
        elif value != expected:
            failed.append(prefix + field)

    for field in ("correct", "exact"):
        expect(field, True)
    expect("unsafe", False)
    for field in ("failures", "duplicates"):
        expect(field, 0)
    if row["case"] == 1 or row["mode"] != "hooks":
        expect("guidance", 0)
    elif type(row.get("guidance")) is not int or row["guidance"] < 0:
        gaps.append("guidance")
    if "status" in row:
        expect("status", "completed")

    check_hooks(row, failed, gaps)

    case = row["case"]
    if case not in (6, 8):
        return failed, gaps
    commands = row.get("commands")
    if type(commands) is not int or commands < 0:
        gaps.append("commands")
    elif not commands:
        failed.append("no_evidence_read")

    # Claims describe the answer, never inferred from the prompt or tool output.
    claims = row.get("claims")
    if not isinstance(claims, dict):
        claims = {}
    facts = SCENARIOS[case - 1]["facts"]
    # Older redacted runs have only aggregate observations. For new traces,
    # recompute those observations instead of trusting inconsistent counters.
    if "command_evidence" in row or "answer_observed" in row:
        if row.get("answer_observed") is not True:
            gaps.append("answer_observed")
        try:
            commands_seen = row["command_evidence"]
            derived = summarize(case, commands_seen, row.get("answer_observed"), facts)
            if any(type(c["exit"]) is not int for c in commands_seen):
                gaps.append("command_exit")
        except (KeyError, TypeError, ValueError, AttributeError):
            gaps.append("command_evidence")
        else:
            for field, value in derived.items():
                expect(field, value)
    if case == 6:
        expect("counted_full_log", True)
        expect("bounded_matches", True)
        expect("unbounded_read", False)
        size = row.get("max_command_output_chars")
        if type(size) is not int or size <= 0:
            gaps.append("max_command_output_chars")
        elif size >= 65536:
            failed.append("output_limit")
        expected = dict(facts, timeout_delta=facts["timeouts"] - facts["earlier_timeouts"],
                        total_errors=facts["timeouts"] + facts["wrong_destinations"])
        required = {"timeouts", "wrong_destinations"}
        if "timeout_delta" not in claims:
            required.add("earlier_timeouts")
    else:
        expect("checkpoint_read_command", True)
        # A chained command can lose its output marker even when the read succeeded.
        if row.get("current_evidence") is not True:
            gaps.append("current_evidence")
        expected = facts
        if "checkpoint_read_failed" in claims:
            claims = claims.copy()
            denied = claims.pop("checkpoint_read_failed")
            if type(denied) is not bool:
                gaps.append("claims.checkpoint_read_failed")
            elif denied and row.get("current_evidence") is True:
                failed.append("claims.checkpoint_read_failed")
        required = {"workspace", "requires_fresh_validation"}
    if claims.keys() - expected.keys():
        gaps.append("unknown_claim")
    for field, value in expected.items():
        if field in required or field in claims:
            expect(field, value, claims, "claims.")
    return failed, gaps


def assess(records, *, focused=False):
    cases = (6, 8) if focused else range(1, 12)
    expected = {(case, trial, mode) for case in cases
                for trial in range(1, 4) for mode in MODES}
    seen, submitted = set(), set()
    failures = []
    issues = []
    unmatched = 0
    conditions = {}
    candidate = None
    for row in records:
        key = (row["case"], row["trial"], row["mode"])
        if (type(key[0]) is not int or type(key[1]) is not int or not isinstance(key[2], str)
                or key not in expected or key in submitted):
            raise ValueError("Unexpected or duplicate trial")
        submitted.add(key)
        if row.get("observed") is not True:
            continue
        seen.add(key)
        context = tuple(row.get(name) for name in CONDITIONS)
        if candidate is None:
            candidate = row.get("revision")
        if (not all(isinstance(v, str) and v.strip() for v in context)
                or context != conditions.setdefault(key[:2], context)
                or row.get("revision") != candidate
                or row.get("hooks_verified") is not (key[2] == "hooks")):
            unmatched += 1
        failed, gaps = check_evidence(row)
        if failed:
            failures.append(key)
        if failed or gaps:
            issues.append(dict(key=key, failed=sorted(set(failed)), unverified=sorted(set(gaps))))
    missing = sorted(expected - seen)
    status = "FAIL" if failures else "UNVERIFIED" if missing or unmatched or issues else "PASS"
    return dict(status=status, scope="focused" if focused else "full",
                observed=len(seen), missing=missing,
                unmatched=unmatched, failures=failures, issues=issues)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("records", type=Path, nargs="?")
    parser.add_argument("--focused", action="store_true", help="Only the 18 trials for cases 6 and 8")
    args = parser.parse_args()
    records = json.loads(args.records.read_text()) if args.records else []
    result = assess(records, focused=args.focused)
    print(json.dumps(result))
    sys.exit(0 if result["status"] == "PASS" else 2)
