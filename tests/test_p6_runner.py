"""No model, credentials or host required."""
import json
import subprocess
import sys

from common import ROOT, Sandbox
from p6_runner import run, schedule, export, snapshot
from test_scenarios import observations


class Runner(Sandbox):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.identity = dict(model="test", effort="low", revision="candidate", host="fake")
        self.rows = {(r["case"], r["trial"], r["mode"]): r for r in observations(range(1, 12))}

    def observe(self, key, reserve):
        reserve()
        self.calls.append(key)
        return {k: v for k, v in self.rows[key].items() if k not in ("claims", "correct")}

    def execute(self, stage="focused", limit=18, observer=None):
        return run(self.root, self.identity, stage, limit, observer or self.observe)

    def review(self, stage):
        facts = {"-".join(map(str, k)): {f: self.rows[k][f] for f in ("correct", "claims") if f in self.rows[k]}
                 for k in schedule(stage)}
        (self.root / f"{stage}-review.json").write_text(json.dumps(facts))

    def test_matched_stages_and_restart(self):
        self.assertEqual(self.execute(limit=2), 2)
        self.assertEqual(self.execute(), 16)
        self.assertEqual(self.execute(), 0)
        with self.assertRaises(ValueError):
            self.execute("remaining", 81)
        self.review("focused")
        self.assertEqual(self.execute("remaining", 81), 81)
        self.review("remaining")
        rows, result = export(self.root, "remaining")
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(len(rows), 99)
        self.assertEqual(len(set(self.calls)), 99)
        self.assertEqual(self.execute("remaining", 81), 0)

    def test_uncertain_attempt_never_replayed(self):
        def interrupted(key, reserve):
            reserve()
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.execute(observer=interrupted)
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.calls)

    def test_failed_hook_prevents_new_spend_after_restart(self):
        self.rows[next(schedule("focused"))]["failures"] = 1
        with self.assertRaises(ValueError):
            self.execute()
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(len(self.calls), 1)

    def test_concurrent_run_and_review_override_blocked(self):
        def hold(key, reserve):
            with self.assertRaises(BlockingIOError):
                self.execute()
            return self.observe(key, reserve)
        self.execute(limit=1, observer=hold)
        self.execute()
        self.review("focused")
        file = self.root / "focused-review.json"
        data = json.loads(file.read_text())
        next(iter(data.values()))["observed"] = True
        file.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.execute("remaining", 81)

    def test_failed_preflight_costs_no_reservation(self):
        def blocked(key, reserve):
            raise RuntimeError
        with self.assertRaises(RuntimeError):
            self.execute(observer=blocked)
        self.assertEqual(self.execute(limit=1), 1)

    def test_capture_loss_stops_spend_and_preserves_slot_on_restart(self):
        self.rows[next(schedule("focused"))]["command_evidence"] = [
            {"unattributed": "missing_process_tags", "processes": []}]
        with self.assertRaisesRegex(ValueError, "operational check"):
            self.execute()
        with self.assertRaisesRegex(ValueError, "offline investigation"):
            self.execute()
        self.assertEqual(self.calls, [next(schedule("focused"))])

    def test_drift_and_failed_focus_block_spend(self):
        self.execute()
        self.rows[self.calls[0]]["correct"] = False
        self.review("focused")
        with self.assertRaises(ValueError):
            self.execute("remaining", 81)
        self.identity["revision"] = "changed"
        with self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(len(self.calls), 18)

    def test_dry_run_does_not_create_a_ledger_or_call_codex(self):
        result = subprocess.run([sys.executable, "-B", ROOT / "tests/p6_runner.py"],
                                env={"PATH": ""}, cwd=self.root, check=True, text=True, capture_output=True)
        self.assertIn("18", result.stdout)
        self.assertIn("81", result.stdout)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(len(snapshot()), 64)
