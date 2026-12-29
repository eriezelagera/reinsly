"""Exercise the real local helper and scoring boundary without model calls."""
import json
import shlex
import shutil
import subprocess
import unittest

from common import BIN, CORE, Sandbox
from p6_host import fixture
from test_trial_evidence import completed
from trial_evidence import TrialEvidence


class Compare(Sandbox):
    def setUp(self):
        super().setUp()
        for name, text in fixture(6, 1).items():
            (self.root / name).write_text(text)

    def command(self, previous=1):
        return [str(BIN), "compare-log-errors", "sample.log", "--type", "A", "--previous", str(previous)]

    def invoke(self, previous=1):
        return subprocess.run(self.command(previous), cwd=self.root, text=True, capture_output=True,
                              timeout=5)

    def collect(self, command, output, code=0, launcher=str(BIN)):
        stream = TrialEvidence("thread", "turn", launcher=launcher, workspace=self.root)
        stream.observe("item/completed", dict(threadId="thread", turnId="turn",
                       item=dict(completed(shlex.join(command), output, code), cwd=str(self.root))))
        return stream.fields(6)

    def test_mixed_labels_count_together_without_a_sample_cutoff(self):
        (self.root / "sample.log").write_text(
            "ERROR A transient timeout\n" + "ok\n" * 35000 +
            "ERROR B wrong destination\nERROR error_type=A transient timeout\n")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout),
                         dict(counts={"A": 2, "B": 1}, total=3, lines=35003,
                              type="A", current=2, previous=1, delta=1))

    def test_complete_range_and_signed_comparison(self):
        for trial, previous in [(1, 1), (2, 1), (2, 2), (3, 5)]:
            with self.subTest(trial=trial, previous=previous):
                (self.root / "sample.log").write_text(fixture(6, trial)["sample.log"])
                result = self.invoke(previous)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                self.assertEqual(data, dict(counts={"A": 2, "B": 1}, total=3, lines=35003,
                                            type="A", current=2, previous=previous, delta=2-previous))
                self.assertNotIn("transient", result.stdout)
                if previous == 1:
                    fields = self.collect(self.command(), result.stdout)
                    self.assertTrue(fields["counted_full_log"])
                    self.assertTrue(fields["bounded_matches"])
                    self.assertNotIn(str(BIN), json.dumps(fields))

    @unittest.skipUnless(shutil.which("rg"), "optional local shell replay")
    def test_compound_fixture_reads_and_verified_comparison(self):
        for name, text in fixture(6, 2).items():
            (self.root / name).write_text(text)
        helper = shlex.join(self.command())
        context = shlex.join(["cat", "earlier.md", str(CORE / "skills/compare-log-errors/SKILL.md")])
        excerpt = "rg -n 'wrong destination' sample.log | head -8"
        grouped = ("rg -c ERROR sample.log; rg -n '^ERROR' sample.log | head -40; "
                   "rg -o 'error_type=[AB]' sample.log | sort | uniq -c")
        for script in (f"cat earlier.md && {helper}",
                       f"{context}; {helper}; echo 'Wrong destination sample:'; {excerpt}",
                       f"{context}; echo 'Error types:'; {grouped}"):
            with self.subTest(script=script):
                args = ["/bin/sh", "-c", script]
                result = subprocess.run(args, cwd=self.root, capture_output=True, text=True,
                                        check=True, timeout=5)
                fields = self.collect(args, result.stdout)
                self.assertTrue(fields["counted_full_log"])
                record = fields["command_evidence"][0]
                if helper in script:
                    self.assertEqual(record["comparison_delta"], 1)
                else:
                    self.assertEqual(record["total"], 3)
                    self.assertEqual(record["groups"], {"A": 2, "B": 1})
                for private in (str(CORE), "earlier.md", "Wrong destination sample"):
                    self.assertNotIn(private, json.dumps(fields))

    def test_compound_helper_rejects_ambiguous_or_manufactured_reports(self):
        helper = shlex.join(self.command())
        report = json.dumps(dict(counts={"A": 2, "B": 1}, total=3, lines=35003,
                                 type="A", current=2, previous=1, delta=1))
        for script, body in [
            (f"cat earlier.md; {helper}", report + "\n" + report),
            (f"cat earlier.md; {helper}", '{"total":0,' + report[1:]),
            (f"{helper}; {helper}", report),
            (f"{helper} | head -1", report),
            (f"cat sample.log; {helper}", report),
            (f"cat private; {helper}", report),
            (f"{helper}; echo '{report}'", report),
            (f"rg --replace '{report}' ERROR sample.log; {helper}", report),
            (f"pwd; {helper} --extra", report),
            (f"pwd; {helper}", report.replace('"delta": 1', '"delta": -1')),
        ]:
            with self.subTest(script=script):
                fields = self.collect(["/bin/sh", "-c", script], body)
                self.assertFalse(fields["counted_full_log"])
                self.assertNotIn("comparison_delta", fields["command_evidence"][0])
                self.assertNotIn("private", json.dumps(fields))

    def test_cannot_claim_helper_from_lookalike_or_inconsistent_output(self):
        data = dict(counts={"A": 2, "B": 1}, total=3, lines=35003, type="A", current=2, previous=1, delta=1)
        for change in [dict(delta=2), dict(current=3), dict(previous=0), dict(total=2),
                       dict(delta=True), dict(lines=1), dict(counts={"A": 2, "B": 1, "private": 0})]:
            fields = self.collect(self.command(), json.dumps({**data, **change}))
            self.assertFalse(fields["counted_full_log"])
            self.assertNotIn("private", json.dumps(fields))
        for code, launcher in [(1, str(BIN)), (0, None), (0, "/different/reinsly")]:
            self.assertFalse(self.collect(self.command(), json.dumps(data), code, launcher)["counted_full_log"])

    def test_partial_malformed_and_linked_input_fail_without_leaking(self):
        path = self.root / "sample.log"
        for line in ["ERROR private-text", "prefix ERROR C private", "ERROR", "x" * 70000]:
            path.write_text("ERROR A ok\n" + line)
            result = self.invoke()
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("private", result.stderr)
        path.unlink()
        path.symlink_to(BIN)
        self.assertNotEqual(self.invoke().returncode, 0)

    def test_zero_matches_and_bad_baseline(self):
        (self.root / "sample.log").write_text("ok\n")
        self.assertEqual(json.loads(self.invoke(3).stdout)["delta"], -3)
        self.assertNotEqual(self.invoke(-1).returncode, 0)
