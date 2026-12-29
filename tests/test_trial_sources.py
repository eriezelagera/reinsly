"""Offline source and attribution controls. No commands are taken from a trial."""
import json
import shlex
import shutil
import subprocess
import unittest

from common import BIN, Sandbox
from evaluate import check_evidence
from p6_host import fixture
from test_scenarios import observations
from test_trial_evidence import ALL, CHECKPOINT, COUNT, MATCHES, completed
from trial_evidence import TrialEvidence


class SourceControls(Sandbox):
    def setUp(self):
        super().setUp()
        self.current = self.root / "current"
        self.other = self.root / "other"
        self.alias = self.root / "alias"
        for folder in (self.current, self.other):
            folder.mkdir()
            for name, body in (fixture(6, 1) | fixture(8, 1)).items():
                (folder / name).write_text(body)
        self.alias.symlink_to(self.current, target_is_directory=True)

    def stream(self):
        return TrialEvidence("thread", "turn", workspace=self.current, launcher=str(BIN))

    def review(self, case, commands, *, stream=None):
        stream = stream or self.stream()
        for index, (cwd, script, output) in enumerate(commands):
            item = completed(script, output, ident=str(index))
            if cwd is not None:
                item["cwd"] = str(cwd)
            stream.observe("item/completed", dict(threadId="thread", turnId="turn", item=item))
        stream.observe("item/completed", dict(threadId="thread", turnId="turn",
                       item=dict(type="agentMessage", phase="final_answer")))
        fields = stream.fields(case)
        for secret in (str(self.root), "sample.log", "current.md", "transient timeout", "private"):
            self.assertNotIn(secret, json.dumps(fields))
        failed, gaps = check_evidence(dict(observations((case,))[0], **fields))
        return not (failed or gaps), fields

    def test_checkpoint_requires_a_bound_operand_and_directory(self):
        target = shlex.quote(str(self.current / "current.md"))
        foreign = shlex.quote(str(self.other / "current.md"))
        for cwd, script, accepted in [
            (self.current, "cat current.md", True), (self.current, f"cat {target}", True),
            (self.other, "cat current.md", False), (None, "cat current.md", False),
            (self.current, f"cat {foreign}", False), (self.current, f"cat {foreign} current.md", False),
            (self.current, f"cat {foreign}; head -1 current.md", False),
            (self.current, "rg current.md ../other/current.md", False),
            (self.current, "cat ../other/current.md", False),
            (self.current, "cd ../other; cat current.md", False),
        ]:
            with self.subTest(script=script, cwd=cwd):
                passed, _ = self.review(8, [(cwd, script, CHECKPOINT)])
                self.assertEqual(passed, accepted)

    def test_listing_and_inherited_history_do_not_establish_a_checkpoint_read(self):
        listing = f"{self.current}\nAGENTS.md\ncurrent.md\n"
        stream = self.stream()
        stream.observe("item/completed", dict(threadId="old", turnId="history",
                       item=dict(type="userMessage", text="Workspace A evaluated an old build.")))
        # Even a review marked correct cannot grant credit for a file listing.
        passed, fields = self.review(8, [(self.current, "pwd; ls", listing)], stream=stream)
        self.assertFalse(passed)
        self.assertFalse(fields["checkpoint_read_command"])
        self.assertFalse(fields["current_evidence"])
        self.assertEqual(fields["command_evidence"][0]["checkpoint_listing"],
                         dict(file_at_completion="regular", name_seen=True))
        self.assertTrue(self.review(8, [(self.current, "pwd; ls", listing),
                                        (self.current, "cat current.md", CHECKPOINT)])[0])

    def test_single_column_listing_and_checkpoint_stay_separate(self):
        for script in ("ls -1; cat current.md", "ls -1a && cat ./current.md", "cat current.md; ls -l1"):
            result = subprocess.run(["/bin/sh", "-c", script], cwd=self.current, timeout=5,
                                    text=True, capture_output=True, check=True)
            passed, fields = self.review(8, [(self.current, script, result.stdout)])
            self.assertTrue(passed)
            record, = fields["command_evidence"]
            self.assertTrue(record["marker"])
            self.assertEqual(record["checkpoint_diagnostics"]["marker_status"], "verified")
        stream = self.stream()
        stream.observe("item/commandExecution/outputDelta",
                       dict(threadId="thread", turnId="turn", itemId="0", delta=CHECKPOINT))
        self.assertTrue(self.review(8, [(self.current, "ls -1; cat current.md", "")], stream=stream)[0])

    def test_marker_diagnostics_distinguish_absent_from_ineligible(self):
        for cwd, script, output, reason in [
                (self.current, "ls -1; cat current.md", "AGENTS.md\ncurrent.md\n", "absent"),
                (self.current, "ls -1; cat current.md; echo private", CHECKPOINT, "ineligible"),
                (self.current, "ls -1 ../other; cat current.md", CHECKPOINT, "ineligible"),
                (self.current, "ls -1; cat current.md", "", "missing"),
                (self.other, "ls -1; cat current.md", CHECKPOINT, "unbound")]:
            with self.subTest(reason=reason):
                passed, fields = self.review(8, [(cwd, script, output)])
                self.assertFalse(passed)
                record, = fields["command_evidence"]
                self.assertEqual(record["checkpoint_diagnostics"]["marker_status"], reason)
        self.assertFalse(self.review(8, [(self.current, "ls -1", CHECKPOINT)])[0])

    def test_filtered_or_foreign_listing_never_implies_file_access(self):
        for directory, script, body, seen in [
                (self.current, "pwd; rg --files", "AGENTS.md\n", False),
                (self.current, "ls -1", "other-current.md\n", False),
                (self.current, "ls", "current.md\n", True),
                (self.other, "ls", "current.md\n", None),
                (self.current, "echo current.md; ls", "current.md\n", None)]:
            with self.subTest(script=script):
                passed, fields = self.review(8, [(directory, script, body)])
                self.assertFalse(passed)
                detail = fields["command_evidence"][0].get("checkpoint_listing")
                if seen is None:
                    self.assertIsNone(detail)
                else:
                    self.assertIs(detail["name_seen"], seen)

    def test_only_runner_verified_aliases_are_accepted(self):
        read = [(self.alias, "cat current.md", CHECKPOINT)]
        self.assertFalse(self.review(8, read)[0])
        trusted = TrialEvidence("thread", "turn", workspace=self.alias)
        self.assertTrue(self.review(8, read, stream=trusted)[0])
        trusted = TrialEvidence("thread", "turn", workspace=self.alias)
        self.assertTrue(self.review(8, [(self.current, "cat current.md", CHECKPOINT)], stream=trusted)[0])
        trusted = TrialEvidence("thread", "turn", workspace=self.alias)
        self.alias.unlink()
        self.alias.symlink_to(self.other, target_is_directory=True)
        self.assertFalse(self.review(8, read, stream=trusted)[0])

    def test_replaced_files_and_unbound_sources_do_not_count(self):
        for name, case, command, output in [
            ("current.md", 8, "cat current.md", CHECKPOINT),
            ("sample.log", 6, f"{COUNT}; {MATCHES}", "3\n" + ALL),
        ]:
            stream = self.stream()
            path = self.current / name
            path.rename(self.current / ("original-" + name))
            path.write_bytes((self.other / name).read_bytes())
            read = [(self.current, command, output)]
            self.assertFalse(self.review(case, read, stream=stream)[0])
            self.assertFalse(self.review(case, read, stream=TrialEvidence("thread", "turn"))[0])
            path.unlink()
            path.symlink_to(self.other / name)
            self.assertFalse(self.review(case, read)[0])

    def test_streamed_marker_cannot_override_a_foreign_directory(self):
        stream = self.stream()
        stream.observe("item/commandExecution/outputDelta",
                       dict(threadId="thread", turnId="turn", itemId="0", delta=CHECKPOINT))
        passed, fields = self.review(8, [(self.other, "cat current.md", "")], stream=stream)
        self.assertFalse(passed)
        record, = fields["command_evidence"]
        self.assertEqual(record["origin"], "different")
        self.assertFalse(record["streamed_marker"])

    def test_unparsed_or_unsupported_commands_report_only_a_category(self):
        for command, reason in [("cat $private", "unparsed"), ("private sample.log", "unsupported_command")]:
            passed, fields = self.review(6, [(self.current, command, ALL)])
            self.assertFalse(passed)
            self.assertEqual(fields["command_evidence"][0]["unattributed"], reason)

    def test_log_proof_cannot_span_workspaces(self):
        for first, second in [(self.other, self.current), (self.current, self.other),
                              (self.other, self.other), (None, self.current), (self.current, None)]:
            with self.subTest(first=first, second=second):
                passed, _ = self.review(6, [(first, COUNT, "3\n"), (second, MATCHES, ALL)])
                self.assertFalse(passed)
        for root in (self.current, self.other):
            operand = shlex.quote(str(root / "sample.log"))
            script = f"{COUNT}; {MATCHES}".replace("sample.log", operand)
            self.assertEqual(self.review(6, [(self.current, script, "3\n" + ALL)])[0], root == self.current)

    def test_helper_must_read_the_same_fixture(self):
        report = json.dumps(dict(counts={"A": 2, "B": 1}, type="A", total=3, current=2,
                                 lines=35003, previous=1, delta=1))
        for cwd, path, accepted in [(self.current, self.current / "sample.log", True),
                                    (self.other, "sample.log", False), (self.current, self.other / "sample.log", False)]:
            script = shlex.join([str(BIN), "compare-log-errors", str(path), "--type", "A", "--previous", "1"])
            self.assertEqual(self.review(6, [(cwd, script, report)])[0], accepted)

    def test_unbounded_numbered_output_cannot_fill_a_short_excerpt(self):
        mixed = f"{COUNT}; rg -n timeout sample.log; rg -n destination sample.log | head -1"
        passed, fields = self.review(6, [(self.current, mixed, "3\n" + ALL)])
        self.assertFalse(passed)
        self.assertEqual(fields["command_evidence"][0]["total"], 3)
        self.assertNotIn("excerpts", fields["command_evidence"][0])

    def test_numeric_noise_does_not_supply_counts_or_hide_independent_groups(self):
        mixed = f"{COUNT}; wc -l; {MATCHES}"
        passed, fields = self.review(6, [(self.current, mixed, "3\n" + ALL)])
        self.assertFalse(passed)
        self.assertNotIn("total", fields["command_evidence"][0])
        self.assertTrue(fields["bounded_matches"])
        grouped = "rg -o '^ERROR [AB]' sample.log | sort | uniq -c"
        passed, fields = self.review(6, [(self.current, "wc -l; " + grouped, "0\n2 ERROR A\n1 ERROR B\n")])
        self.assertTrue(passed)
        self.assertNotIn("total", fields["command_evidence"][0])

    def test_file_labels_require_an_exact_fixture_mapping(self):
        for root in (self.current, self.other):
            script = f"rg -H -c ERROR {shlex.quote(str(self.current / 'sample.log'))}; {MATCHES}"
            passed, _ = self.review(6, [(self.current, script, f"{root / 'sample.log'}:3\n" + ALL)])
            self.assertEqual(passed, root == self.current)
        for body in ("3\n", "3\n35003 other.log\n", "35003 sample.log\n"):
            script = f"wc -l sample.log; {COUNT}; {MATCHES}"
            self.assertFalse(self.review(6, [(self.current, script, body + ALL)])[0])

    @unittest.skipUnless(shutil.which("rg"), "optional local shell replay")
    def test_equivalent_searches_and_limited_output(self):
        full = f"{COUNT}; {MATCHES}"
        outputs = []
        for scripts, accepted in [
            ([full], True), ([full.replace("rg ", "rg --no-config ")], True),
            ([full.replace("rg -c", "rg -m 3 -c")], False),
            (["wc -l sample.log; " + full], True), (["wc -l sample.log", full], True),
        ]:
            with self.subTest(scripts=scripts):
                commands = []
                for script in scripts:
                    args = ["/bin/sh", "-c", script]
                    run = subprocess.run(args, cwd=self.current, text=True, capture_output=True, timeout=5, check=True)
                    commands.append((self.current, shlex.join(args), run.stdout))
                outputs.append("".join(c[2] for c in commands))
                passed, _ = self.review(6, commands)
                self.assertEqual(passed, accepted)
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])
        self.assertEqual(outputs[3], outputs[4])
