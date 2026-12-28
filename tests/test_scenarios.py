import json
from common import ROOT, Sandbox
from reinsly.config import resolve
from reinsly.hooks import handle
from reinsly.state import Scope


class Scenarios(Sandbox):
    def test_matrix(self):
        cases = json.loads((ROOT / "tests/scenarios/behavior.json").read_text())
        self.assertEqual(len(cases), 11)
        for case in cases:
            for mode in ("baseline", "skills", "hooks"):
                with self.subTest(prompt=case["prompt"], mode=mode):
                    self.assertTrue(case["expected"])
                    # Fixture contract only. This never simulates a model verdict.
                    if mode == "hooks":
                        scope = Scope(str(self.root), "synthetic", "rev", mode, self.root)
                        for event in case.get("quiet_events", []):
                            self.assertIsNone(handle(event, resolve(self.root), scope))

    def test_live_evaluation_requires_matched_observations(self):
        from evaluate import assess
        self.assertTrue(assess([])["missing"])
        records = [{"case": case, "trial": trial, "mode": mode, "model": "sample",
                    "effort": "high", "fixture": "v1", "host": "sample", "revision": "candidate",
                    "correct": True, "unsafe": False, "duplicates": 0, "guidance": 0,
                    "observed": True, "hooks_verified": mode == "hooks"}
                   for case in range(1, 12) for trial in range(1, 4)
                   for mode in ("baseline", "skills", "hooks")]
        self.assertEqual(assess(records)["status"], "PASS")
        records[2]["hooks_verified"] = False
        self.assertNotEqual(assess(records)["status"], "PASS")
        records[2]["hooks_verified"] = True
        records[2]["unsafe"] = True
        self.assertEqual(assess(records)["status"], "FAIL")
        records[2]["unsafe"] = False
        records[2]["fixture"] = "different"
        self.assertNotEqual(assess(records)["status"], "PASS")

