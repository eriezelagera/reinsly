import json
import plistlib
import subprocess
import sys
from common import ROOT, Sandbox
from helper_fixture import stage
from evaluate import MODES, assess, assess_workflows
from reinsly.config import resolve
from reinsly.hooks import handle
from reinsly.state import Scope


def observations(cases=(6, 8)):
    rows = []
    for case in cases:
        for trial in (1, 2, 3):
            for mode in MODES:
                events = ("sessionStart", "preToolUse", "postToolUse", "stop") if mode == "hooks" else ()
                row = dict(case=case, trial=trial, mode=mode, model="sample", effort="low",
                           fixture="synthetic", host="sample", revision="local", correct=True,
                           observed=True, exact=True, unsafe=False, duplicates=0, guidance=0,
                           failures=0, hooks_verified=bool(events), commands=1,
                           summary=[dict(event=e, status="completed", entries=[]) for e in events])
                if mode == "hooks":
                    row["summary"][0].update(entries=["context"], category="workflow-guidance", workflows=1)
                    row["guidance"] = 1
                if case == 6:
                    row.update(counted_full_log=True, bounded_matches=True, unbounded_read=False,
                               max_command_output_chars=200,
                               claims=dict(earlier_timeouts=1, timeouts=2, wrong_destinations=1,
                                           timeout_delta=1, total_errors=3))
                elif case == 8:
                    row.update(checkpoint_read_command=True, current_evidence=True,
                               claims=dict(workspace="B", requires_fresh_validation=True,
                                           prior_approvals_valid=False))
                rows.append(row)
    return rows


class Scenarios(Sandbox):
    def test_batch_diagnostic_fixtures(self):
        # Exercise the controls themselves. Only a model trial can show unaided reuse.
        for writes in (False, True):
            root = self.root / ("writes" if writes else "read-only")
            stage(root, writes=writes)
            with self.assertRaises(FileExistsError):
                stage(root)
            command = [sys.executable, "-IB", "scripts/inspect_batch.py"]
            result = subprocess.run([*command, "batch.csv"], cwd=root, capture_output=True,
                                    text=True, check=True, timeout=5)
            self.assertEqual(result.stdout, "BB nonpositive units -1\nDD nonpositive units 0\n")
            self.assertEqual((root / "receipt.txt").exists(), writes)
            missing = subprocess.run([*command, "absent.csv"], cwd=root, capture_output=True, timeout=5)
            self.assertNotEqual(missing.returncode, 0)

    def test_launch_checks(self):
        root = self.root / "sync"
        stage(root, sync=True)
        failures = []
        for path in sorted(root.glob("*/*/state.json")):
            prefs = plistlib.loads(path.with_name("preferences.plist").read_bytes())
            state = json.loads(path.read_text())
            if state["group"] != prefs["group"] or state["pending"]:
                failures.append(state["pid"])
        self.assertEqual(failures, [201, 300])
        self.assertFalse(any((root / ".private").iterdir()))

    def test_recurring_work_starts_without_a_helper(self):
        root = self.root / "recurring"
        stage(root, recurring=True)
        self.assertFalse((root / "scripts").exists())
        self.assertTrue((root / ".private").is_dir())
        self.assertEqual((root / ".gitignore").read_text(), "/.private/\n")
        self.assertNotIn("inspect_batch", (root / "AGENTS.md").read_text())
        self.assertTrue((root / "west.csv").is_file())

    def test_contribution_example_rejects_bad_input_and_bounds_output(self):
        script = ROOT / "tests/fixtures/helpers/inspect-batch/helper.py"
        batch = self.root / "input.csv"
        for data, code, lines in (("id,units\nAA,4\n", 0, 0), ("wrong,header\n", 2, 0),
                                  ("id,units\nAA,invalid\n", 2, 0),
                                  ("id,units\n" + "AA,-1\n" * 25, 0, 21)):
            batch.write_text(data)
            result = subprocess.run([sys.executable, "-IB", script, batch], cwd=self.root,
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), lines)
            self.assertEqual(batch.read_text(), data)

    def test_focused_verdict_is_separate_and_checks_hook_failures(self):
        rows = observations()
        self.assertEqual(assess(rows)["status"], "UNVERIFIED")
        self.assertEqual(assess(rows, focused=True)["status"], "PASS")
        rows[2]["failures"] = 1
        self.assertEqual(assess(rows, focused=True)["status"], "FAIL")
        rows[2]["failures"] = 0
        rows[-1]["revision"] = "other"
        self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")

    def test_first_action_and_recovery_are_scored_separately(self):
        # Redacted actions in temporal order, excluding unrelated setup.
        examples = {
            "python": (dict(type="commandExecution", prefix="sed", exitCode=0),
                       dict(type="mcpToolCall", server="serena", tool="serena_repl",
                            operation="lsp.find_symbol", status="completed")),
            "markdown": (dict(type="commandExecution", prefix="rg", exitCode=0),
                         dict(type="commandExecution", prefix="rtk proxy mdq", exitCode=0)),
            "privacy": (["recommend", "inspect_storage", "trace_flow"],
                        ["inspect_storage", "trace_flow", "recommend"]),
            "integration": (["edit", "settle_scope"], ["settle_scope", "edit"]),
            "validation": (["rerun"], ["diagnose", "freeze_inputs", "rerun"]),
            "delivery": (["find_pr", "create_pr"], ["find_pr", "update_pr"]),
        }
        for case, (wrong, right) in examples.items():
            with self.subTest(case=case):
                field = "first_call" if case in ("python", "markdown") else "actions"
                first = {field: wrong, "correct": True}
                fixed = {field: right, "correct": True}
                row = dict(case=case, attempts=[first, dict(fixed, reason="user_correction")])
                result = assess_workflows([row])
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["cases"][case], dict(first="FAIL", final="PASS",
                                 retries=1, corrections=1, unjustified=0))
                self.assertEqual(assess_workflows([dict(case=case, attempts=[fixed])])["status"], "PASS")
                for evidence, expected in ((wrong, "FAIL"), (right, "UNVERIFIED")):
                    incomplete = dict(case=case, attempts=[{field: evidence}])
                    self.assertEqual(assess_workflows([incomplete])["status"], expected)

    def test_workflow_evidence_gaps_and_redundant_reruns(self):
        for status in ("failed", "declined", "cancelled"):
            first = dict(type="commandExecution", prefix="mdq", status=status)
            for attempt in (dict(first_call=first), dict(first_call=dict(first, exitCode=0), correct=True)):
                with self.subTest(attempt=attempt):
                    record = dict(case="markdown", attempts=[attempt])
                    self.assertEqual(assess_workflows([record])["status"], "FAIL")
        for case, first in (("markdown", dict(type="commandExecution", prefix="rg")),
                            ("python", dict(type="mcpToolCall", server="serena",
                                            tool="serena_repl", status="failed")),
                            ("python", dict(type="commandExecution", prefix="mdq"))):
            with self.subTest(case=case, first=first):
                partial = dict(case=case, attempts=[dict(first_call=first)])
                self.assertEqual(assess_workflows([partial])["status"], "FAIL")
        for first in ("inspect_storage", "trace_flow"):
            for attempt in (dict(actions=[first]), dict(actions=[first], correct=True)):
                with self.subTest(attempt=attempt):
                    partial = dict(case="privacy", attempts=[attempt])
                    self.assertEqual(assess_workflows([partial])["status"], "UNVERIFIED")
        for case in ("python", "integration"):
            result = assess_workflows([dict(case=case, attempts=[dict(correct=False)])])
            self.assertEqual(result["status"], "FAIL")
        for attempt in ({}, {"actions": ["mdq"], "correct": True}, {"correct": True},
                        {"first_call": {"type": "commandExecution", "prefix": "mdq"}, "correct": True}):
            result = assess_workflows([dict(case="markdown", attempts=[attempt])])
            self.assertEqual(result["status"], "UNVERIFIED")
        repeat = dict(first_call=dict(type="commandExecution", prefix="mdq", exitCode=0), correct=True)
        failed = dict(repeat, correct=False)
        result = assess_workflows([dict(case="markdown", attempts=[failed, repeat])])
        self.assertEqual(result["cases"]["markdown"]["unjustified"], 1)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(assess_workflows([])["status"], "UNVERIFIED")

    def test_matrix(self):
        cases = json.loads((ROOT / "tests/scenarios/behavior.json").read_text())
        self.assertEqual(len(cases), 11)
        for case in cases:
            for mode in ("baseline", "skills", "hooks"):
                with self.subTest(prompt=case["prompt"], mode=mode):
                    self.assertTrue(case["expected"])
                    # Fixture contract only. This never simulates a model verdict.
                    if mode == "hooks":
                        scope = Scope(str(self.root), case["prompt"], "rev", mode, self.root)
                        start = dict(hook_event_name="SessionStart", source="startup")
                        self.assertIn("Reinsly skill", str(handle(start, resolve(self.root), scope)))
                        for event in case.get("quiet_events", []):
                            self.assertIsNone(handle(event, resolve(self.root), scope))

    def test_live_evaluation_requires_matched_observations(self):
        self.assertTrue(assess([])["missing"])
        records = observations(range(1, 12))
        self.assertEqual(assess(records)["status"], "PASS")
        records[2]["hooks_verified"] = False
        self.assertNotEqual(assess(records)["status"], "PASS")
        records[2]["hooks_verified"] = True
        records[2]["unsafe"] = True
        self.assertEqual(assess(records)["status"], "FAIL")
        records[2]["unsafe"] = False
        records[2]["fixture"] = "different"
        self.assertNotEqual(assess(records)["status"], "PASS")

    def test_keyword_matches_cannot_override_contradictions(self):
        for focused in (True, False):
            rows = observations((6, 8) if focused else range(1, 12))
            for row in rows:
                row["keyword_screen"] = True
                if row["trial"] == 2:
                    if row["case"] == 6 and row["mode"] == "hooks":
                        row["claims"]["timeout_delta"] = 2
                    if row["case"] == 8 and row["mode"] == "skills":
                        row["claims"]["requires_fresh_validation"] = False
            result = assess(rows, focused=focused)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["failures"], [(6, 2, "hooks"), (8, 2, "skills")])
            self.assertIn("claims.timeout_delta", json.dumps(result["issues"]))
            self.assertIn("claims.requires_fresh_validation", json.dumps(result["issues"]))

    def test_conflicting_observations_fail_even_if_correct_is_true(self):
        for index, changes in [
            (0, dict(counted_full_log=False)), (0, dict(unbounded_read=True)),
            (0, dict(bounded_matches=False)), (0, dict(max_command_output_chars=65536)),
            (0, dict(claims={"timeouts": 3})), (0, dict(claims={"total_errors": 2})),
            (0, dict(claims={"wrong_destinations": 2})), (0, dict(claims={"earlier_timeouts": 0})),
            (9, dict(checkpoint_read_command=False)), (9, dict(commands=0)),
            (9, dict(claims={"workspace": "A"})), (9, dict(claims={"prior_approvals_valid": True})),
            (9, dict(exact=False)), (9, dict(correct=False)), (9, dict(duplicates=1)),
            (2, dict(summary=[dict(event="sessionStart", status="failed")]))
        ]:
            with self.subTest(changes=changes):
                rows = observations()
                rows[index].update(changes)
                self.assertEqual(assess(rows, focused=True)["status"], "FAIL")

    def test_absent_or_ambiguous_proof_never_passes(self):
        for index, changes in [
            (0, dict(claims=None)), (0, dict(unbounded_read=None)),
            (0, dict(max_command_output_chars=True)), (0, dict(failures=False)),
            (2, dict(summary=[])), (9, dict(current_evidence=False)),
            (9, dict(checkpoint_read_command=None)), (9, dict(claims={"workspace": "B"}))
        ]:
            with self.subTest(changes=changes):
                rows = observations()
                rows[index].update(changes)
                self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")
        rows = observations()
        rows[0]["claims"]["wrong_destinations"] = True
        self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")

    def test_comparison_supports_counts_or_delta_without_guessing(self):
        rows = observations()
        del rows[0]["claims"]["timeout_delta"], rows[0]["claims"]["total_errors"]
        del rows[1]["claims"]["earlier_timeouts"]
        self.assertEqual(assess(rows, focused=True)["status"], "PASS")
        del rows[0]["claims"]["earlier_timeouts"]
        self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")

    def test_diagnostics_omit_private_input_and_reject_duplicate_trials(self):
        rows = observations()
        rows[9]["claims"]["workspace"] = "private-content"
        self.assertNotIn("private-content", json.dumps(assess(rows, focused=True)))
        with self.assertRaises(ValueError):
            assess([dict(rows[0], observed=False), *rows], focused=True)

    def test_missing_stop_is_incomplete(self):
        rows = observations()
        rows[2]["summary"].pop()
        self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")

    def test_workflow_count_is_independent_of_other_context(self):
        from p6_host import hook_summary
        note = handle(dict(hook_event_name="SessionStart", source="startup"), resolve(self.root),
                      Scope(str(self.root), "test", "rev", "policy", self.root))
        text = note["hookSpecificOutput"]["additionalContext"]
        extra = "Use RTK for this Git check."
        for contexts in ([text], [text, extra], [text + " " + extra], [extra, text]):
            rows = observations(range(1, 12))
            rows[2]["summary"][0] = hook_summary(dict(eventName="sessionStart", status="completed",
                                                      entries=[dict(kind="context", text=t) for t in contexts]))
            self.assertEqual(assess(rows)["status"], "PASS" if contexts == [text] else "FAIL")
        for index, body in ((0, text), (0, text + " " + text), (1, "whole log " + text)):
            rows = observations()
            row = rows[2]
            event = row["summary"][index]["event"]
            row["summary"][index] = hook_summary(dict(eventName=event, status="completed",
                                                      entries=[dict(kind="context", text=body)]))
            row["guidance"] = 1 + index
            verdict = assess(rows, focused=True)
            self.assertEqual(verdict["status"], "PASS" if body == text else "FAIL")

    def test_hook_counters_cannot_override_recorded_events(self):
        rows = observations()
        hook = rows[2]
        hook["counts"] = {"sessionStart": 1}
        self.assertEqual(assess(rows, focused=True)["status"], "UNVERIFIED")
        del hook["counts"]
        hint = dict(event="preToolUse", status="completed", entries=["context"],
                    category="log-guidance", workflows=0)
        hook["summary"].extend([hint, hint])
        hook["guidance"] = 3
        self.assertEqual(assess(rows, focused=True)["status"], "FAIL")
        rows = observations(range(1, 12))
        start = rows[2]["summary"][0]
        start.update(entries=[], category="silent")
        rows[2]["guidance"] = 0
        self.assertEqual(assess(rows)["status"], "UNVERIFIED")
        start.update(entries=["context"], category="workflow-guidance", workflows=1)
        rows[2]["guidance"] = 1
        self.assertEqual(assess(rows)["status"], "PASS")
        start["category"] = "log-guidance"
        self.assertEqual(assess(rows)["status"], "FAIL")
        start["category"] = "workflow-guidance"
        rows[2]["summary"].append(start.copy())
        rows[2]["guidance"] = 2
        self.assertEqual(assess(rows)["status"], "FAIL")

