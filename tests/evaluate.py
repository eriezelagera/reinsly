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
    hints = workflows = 0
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
            count = event.get("workflows")
            if type(count) is not int or count < 0:
                gaps.append("hook.workflows")
            else:
                workflows += count
                if count and event["event"] != "sessionStart":
                    failed.append("wrong_workflow_event")
            if row["case"] == 1 and category != "workflow-guidance":
                failed.append("unexpected_guidance")
            if category in ("log-guidance", "workspace-guidance"):
                if category in categories:
                    failed.append("duplicate_guidance")
                categories.add(category)
    for event in ("sessionStart", "stop"):
        if not completed[event]:
            gaps.append(event)
    if row.get("commands"):
        for event in ("preToolUse", "postToolUse"):
            if not completed[event]:
                gaps.append(event)
    if "counts" in row and row["counts"] != dict(completed):
        gaps.append("hook.counts")
    if workflows > 1:
        failed.append("duplicate_workflow")
    if not workflows:
        gaps.append("hook.workflow")
    if hints != row.get("guidance"):
        gaps.append("hook.guidance")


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
    if row["mode"] != "hooks":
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


WORKFLOWS = {
    "python": ["serena.find_symbol"],
    "markdown": ["mdq"],
    "privacy": ["inspect_storage", "trace_flow", "recommend"],
    "integration": ["settle_scope", "edit"],
    "validation": ["diagnose", "freeze_inputs", "rerun"],
    "delivery": ["find_pr", "update_pr"],
}


def lookup_action(event, case):
    """Use the first relevant call's redacted fields, never prose or tool availability."""
    if not isinstance(event, dict):
        return None
    status = event.get("status")
    if status in ("failed", "cancelled", "canceled", "declined", "denied", "rejected", "aborted"):
        return "failed"
    if event.get("type") == "mcpToolCall":
        expected = dict(server="serena", tool="serena_repl", operation="lsp.find_symbol")
        if case != "python" or any(event.get(k) and event[k] != v for k, v in expected.items()):
            return "other"
        if event.get("status") == "completed" and all(event.get(k) for k in expected):
            return "serena.find_symbol"
    if event.get("type") == "commandExecution":
        exit_code = event.get("exitCode")
        if type(exit_code) is int and exit_code != 0:
            return "failed"
        # The executable prefix excludes arguments, paths and document contents.
        prefix = event.get("prefix")
        if case != "markdown" or (prefix and prefix not in ("mdq", "rtk mdq", "rtk proxy mdq")):
            return "other"
        if prefix and type(exit_code) is int and status in (None, "completed"):
            return "mdq"
    return None


def assess_workflows(records):
    """Replay selected redacted workflow observations independently of the matched trials."""
    cases = {}
    status = "PASS" if records else "UNVERIFIED"
    for row in records:
        case = row["case"]
        if case not in WORKFLOWS or case in cases:
            raise ValueError("Unknown or duplicate workflow")
        attempts = row.get("attempts", [])
        if not isinstance(attempts, list) or not all(isinstance(a, dict) for a in attempts):
            raise ValueError("Expected a list of workflow attempts")
        verdicts = []
        for attempt in attempts:
            actions = attempt.get("actions")
            correct = attempt.get("correct")
            if case in ("python", "markdown"):
                action = lookup_action(attempt.get("first_call"), case)
                actions = [action] if action else []
            sequences = [WORKFLOWS[case]]
            if case == "privacy":
                sequences.append(["trace_flow", "inspect_storage", "recommend"])
            observed = isinstance(actions, list) and bool(actions)
            mismatch = observed and not any(seq[:len(actions)] == actions for seq in sequences)
            if correct is False or mismatch:
                verdicts.append("FAIL")
            elif correct is True and actions in sequences:
                verdicts.append("PASS")
            else:
                verdicts.append("UNVERIFIED")
        reasons = [a.get("reason") for a in attempts[1:]]
        unjustified = sum(r not in ("user_correction", "new_hypothesis", "changed_input", "freshness")
                          for r in reasons)
        verdicts = verdicts or ["UNVERIFIED"]
        cases[case] = dict(first=verdicts[0], final=verdicts[-1], retries=len(reasons),
                           corrections=reasons.count("user_correction"), unjustified=unjustified)
        if "FAIL" in verdicts or unjustified:
            status = "FAIL"
        elif "UNVERIFIED" in verdicts and status == "PASS":
            status = "UNVERIFIED"
    return dict(status=status, scope="workflows", cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("records", type=Path, nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--focused", action="store_true", help="Only the 18 trials for cases 6 and 8")
    mode.add_argument("--workflows", action="store_true", help="Replay selected redacted workflow attempts")
    args = parser.parse_args()
    records = json.loads(args.records.read_text()) if args.records else []
    result = assess_workflows(records) if args.workflows else assess(records, focused=args.focused)
    print(json.dumps(result))
    sys.exit(0 if result["status"] == "PASS" else 2)
