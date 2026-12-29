"""Real local fixture processes. Never execute text from a recorded trial."""
import copy
import json
import os
import shlex
import shutil
import subprocess
import unittest

from common import CORE, Sandbox
from evaluate import check_evidence
from p6_host import Client, fixture
from p6_runner import blocked
from test_scenarios import observations
from test_trial_evidence import COUNT, MATCHES, completed
from trial_evidence import TrialEvidence
from trial_process import ProcessProbe, TAG
from trial_sources import FixtureSources


@unittest.skipUnless(os.name == "posix" and shutil.which("rg"), "local ripgrep required")
class ProcessTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.cwd = self.root / "current"
        self.cwd.mkdir()
        for name, body in fixture(6, 1).items():
            (self.cwd / name).write_text(body)
        self.probe = ProcessProbe(self.root, self.cwd)

    def run_shell(self, script, *, instrument=True):
        env = dict(PATH=self.probe.path if instrument else os.environ["PATH"], HOME=str(self.root))
        return subprocess.run(["/bin/sh", "-c", script], env=env, cwd=self.cwd, timeout=5,
                              capture_output=True, text=True)

    def review(self, script, output, *, probe=None, code=0):
        client = Client(None, probe=probe or self.probe)
        client.pending_thread = "t"
        client.sources = FixtureSources(self.cwd)
        client.bind("v")
        stream = client.collector
        item = dict(completed(script, output, code), cwd=str(self.cwd))
        for message in (item, dict(type="agentMessage", phase="final_answer")):
            stream.observe("item/completed", dict(threadId="t", turnId="v", item=message))
        fields = stream.fields(6)
        for secret in ("sample.log", "AGENTS.md", "ERROR", "private", str(self.root), "[p6:"):
            self.assertNotIn(secret, json.dumps(fields))
        failures, gaps = check_evidence(dict(observations((6,))[0], **fields))
        return not (failures or gaps), fields["command_evidence"][0]

    def test_context_numbered_and_count_are_independent(self):
        (self.cwd / "sample.log").write_text(fixture(6, 2)["sample.log"])
        script = f"head -n 10 AGENTS.md; {MATCHES}; {COUNT}"
        result = self.run_shell(script)
        plain = self.run_shell(script, instrument=False)
        self.assertEqual((result.stdout, result.returncode), (plain.stdout, plain.returncode))
        self.assertEqual(result.stderr.count("[p6:"), 2)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertTrue(passed)
        self.assertEqual([p["pipeline"] for p in record["processes"]], [1, 2])
        self.assertEqual(record["excerpts"], {"A": 2, "B": 1})
        self.assertEqual(record["total"], 3)

    def test_skill_searches_cover_plain_labelled_and_mixed_codes(self):
        skill = (CORE / "skills/compare-log-errors/SKILL.md").read_text()
        searches = ["rg -c '^ERROR ' sample.log",
                    "rg '^ERROR ' sample.log | cut -d ' ' -f2 | cut -d= -f2 | sort | uniq -c",
                    "rg -n --max-columns 240 '^ERROR ' sample.log | head -40"]
        for command in searches:
            self.assertIn(command.replace("sample.log", "application.log"), skill)
        plain, labelled = (fixture(6, i)["sample.log"] for i in (1, 2))
        for body in (plain, labelled, plain.replace("ERROR A", "ERROR error_type=A", 1)):
            (self.cwd / "sample.log").write_text(body)
            script = "; ".join(searches)
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr, code=result.returncode)
            self.assertTrue(passed)
            self.assertEqual(record["total"], 3)
            self.assertEqual(record["groups"], {"A": 2, "B": 1})
            self.assertEqual(record["excerpts"], {"A": 2, "B": 1})

    def test_plain_only_search_cannot_verify_labelled_codes(self):
        (self.cwd / "sample.log").write_text(fixture(6, 2)["sample.log"])
        script = "rg -o '^ERROR [A-Z]' sample.log | sort | uniq -c; rg -n '^ERROR [A-Z]' sample.log | head -8"
        result = self.run_shell(script)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertFalse(passed)
        self.assertEqual([p["hint"] for p in record["processes"]], ["no_matches"] * 2)

    def test_projected_histogram_needs_exact_producer_and_display(self):
        plain, labelled = (fixture(6, i)["sample.log"] for i in (1, 2))
        for body in (plain, labelled, plain.replace("ERROR A", "ERROR error_type=A", 1)):
            (self.cwd / "sample.log").write_text(body)
            for transform in ("cut -d ' ' -f 2", "cut -d' ' -f2 | cut -d= -f2"):
                with self.subTest(transform=transform, labelled=body.count("error_type=")):
                    script = (f"cat earlier.md; {COUNT}; rg '^ERROR' sample.log | {transform} | sort | uniq -c; "
                              "rg -n timeout sample.log | head -8")
                    result = self.run_shell(script)
                    self.assertEqual(result.stdout, self.run_shell(script, instrument=False).stdout)
                    output = result.stdout + result.stderr
                    passed, record = self.review(script, output, code=result.returncode)
                    self.assertTrue(passed)
                    self.assertEqual(record["groups"], {"A": 2, "B": 1})
                    self.assertEqual(record["excerpts"], {"A": 2})
                    self.assertFalse(self.review(script, output)[0])
                    self.assertFalse(self.review(script, result.stdout)[0])

    def test_label_removal_requires_its_own_proof(self):
        (self.cwd / "sample.log").write_text(fixture(6, 2)["sample.log"])
        script = "grep '^ERROR' sample.log | cut -d ' ' -f2 | sed 's/^error_type=//' | sort | uniq -c"
        result = self.run_shell(script)
        self.assertTrue(self.review(script, result.stdout + result.stderr)[0])
        result = self.run_shell(script)
        tag = TAG.search(result.stderr)
        self.assertTrue(tag[6] and tag[7])
        substituted = result.stderr.replace(tag[7], tag[6])
        self.assertFalse(self.review(script, result.stdout + substituted)[0])
        limited = script.replace("grep ", "grep -m 3 ")
        result = self.run_shell(limited)
        self.assertFalse(self.review(limited, result.stdout + result.stderr)[0])

    def test_projected_counts_reject_tampering_and_lossy_transforms(self):
        template = "rg '^ERROR' sample.log | {} | sort | uniq -c"
        cut = "cut -d ' ' -f2"
        for transform in ("cut -d ' ' -f3", cut + " | head -2", "sed 's/^ERROR //'", cut + " | tr B A"):
            script = template.format(transform)
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr)
            self.assertFalse(passed)
            self.assertIn("unsupported_stages", record)
        script = template.format(cut)
        for display in ("1 A\n2 B\n", "2 A\n", "1 A\n1 A\n1 B\n", "2 error_type=A\n1 B\n",
                        "99999 A\n1 B\n", "2 A\n1 B\n1 C\n", "2 A\n1 B\n0 A\n"):
            result = self.run_shell(script)
            passed, record = self.review(script, display + result.stderr)
            self.assertFalse(passed)
            self.assertNotIn("groups", record)

    def test_message_groups_bind_to_the_complete_search_process(self):
        for trial, pattern in [(1, "timeout|wrong destination"), (2, "wrong destination|transient timeout")]:
            (self.cwd / "sample.log").write_text(fixture(6, trial)["sample.log"])
            script = f"rg -o '{pattern}' sample.log | sort | uniq -c; {MATCHES}"
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr, code=result.returncode)
            self.assertTrue(passed)
            self.assertEqual(record["groups"], {"A": 2, "B": 1})
            self.assertEqual(record["processes"][0]["channel"], "histogram")
            self.assertNotIn("wrong destination", json.dumps(record))
            self.assertFalse(self.review(script, result.stdout)[0])
            self.assertFalse(self.review(script, result.stdout + result.stderr)[0])

    def test_message_groups_reject_ambiguous_incomplete_or_unbound_results(self):
        script = "rg -o 'timeout|wrong destination' sample.log | sort | uniq -c"
        for display in ("1 timeout\n2 wrong destination\n", "2 timeout\n", "2 timeout\n1 wrong destination\n1 extra\n",
                        "1 timeout\n1 timeout\n1 wrong destination\n", "2 transient timeout\n1 wrong destination\n"):
            result = self.run_shell(script)
            passed, record = self.review(script, display + result.stderr)
            self.assertFalse(passed)
            self.assertNotIn("groups", record)
        for command in (script.replace("-o", "-m 3 -o"), script.replace("sort", "head -3 | sort"),
                        script.replace("timeout|", "timeout|unused|"), script.replace("sample.log", "earlier.md")):
            result = self.run_shell(command)
            self.assertFalse(self.review(command, result.stdout + result.stderr)[0])
        # The text distribution still matches, but the code-to-message mapping no longer does.
        (self.cwd / "sample.log").write_text(fixture(6, 1)["sample.log"].replace("ERROR A", "ERROR B"))
        result = self.run_shell(script)
        self.assertFalse(self.review(script, result.stdout + result.stderr)[0])

    def test_label_prefix_count_needs_complete_labelled_source_and_bounded_examples(self):
        (self.cwd / "sample.log").write_text(fixture(6, 2)["sample.log"])
        for count in ("rg -c 'error_type=' sample.log", "grep -c '^ERROR error_type=' ./sample.log"):
            script = f"cat AGENTS.md; {count}; {MATCHES}"
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr, code=result.returncode)
            self.assertTrue(passed)
            self.assertEqual(record["total"], 3)
            self.assertEqual(record["count_queries"][0]["source"], "log")
            self.assertFalse(self.review(script, result.stdout)[0])
            result = self.run_shell(count)
            self.assertFalse(self.review(count, result.stdout + result.stderr)[0])
        script = f"rg -c 'error_type=' sample.log; {MATCHES}"
        result = self.run_shell(script)
        self.assertFalse(self.review(script, result.stdout.replace("3\n", "2\n", 1) + result.stderr)[0])
        for bad in ("rg -m 3 -c error_type= sample.log", "rg -c error_type= earlier.md",
                    "rg -c 'error_type=.' sample.log", "rg -c error_type= sample.log | head -1"):
            command = f"{bad}; {MATCHES}"
            result = self.run_shell(command)
            self.assertFalse(self.review(command, result.stdout + result.stderr)[0])
        mixed = fixture(6, 2)["sample.log"].replace("error_type=A", "A", 1)
        for body in (mixed, mixed + "other error_type=A\n"):
            (self.cwd / "sample.log").write_text(body)
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr)
            self.assertFalse(passed)
            self.assertNotIn("total", record)

    def test_verified_counts_do_not_excuse_an_incorrect_comparison(self):
        script = f"cat AGENTS.md; cat earlier.md; {COUNT}; {MATCHES}"
        result = self.run_shell(script)
        self.assertIn("one timeout", result.stdout)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertTrue(passed)
        claims = dict(timeouts=2, wrong_destinations=1, total_errors=3, timeout_delta=0)
        row = dict(observations((6,))[0], answer_observed=True, command_evidence=[record],
                   max_command_output_chars=record["chars"], claims=claims)
        self.assertEqual(check_evidence(row), (["claims.timeout_delta"], []))
        claims["timeout_delta"] = 1
        self.assertEqual(check_evidence(row), ([], []))

    def test_unsupported_search_beside_count_and_histogram(self):
        script = (r"cat earlier.md; rg ERROR sample.log | head -8; rg -c ERROR sample.log; "
                  r"rg -o 'ERROR \w+' sample.log | sort | uniq -c")
        result = self.run_shell(script)
        passed, record = self.review(script, result.stderr + result.stdout)
        self.assertTrue(passed)
        self.assertEqual(record["groups"], {"A": 2, "B": 1})
        self.assertEqual(record["total"], 3)
        limited = script.replace("| sort", "| head -3 | sort")
        result = self.run_shell(limited)
        self.assertFalse(self.review(limited, result.stdout + result.stderr)[0])

    def test_sibling_numbers_and_failed_producers_supply_no_proof(self):
        for extra in ("head -n 3 sample.log | wc -l", "rg --replace 3 ERROR sample.log | head -1"):
            with self.subTest(extra=extra):
                script = f"{extra}; rg -c '^ERROR ' earlier.md; {MATCHES}"
                result = self.run_shell(script)
                self.assertEqual(result.returncode, 0)
                self.assertFalse(self.review(script, result.stdout + result.stderr)[0])

    def test_missing_duplicate_foreign_and_modified_evidence(self):
        script = f"{COUNT}; {MATCHES}"
        r = self.run_shell(script)
        body = r.stdout + r.stderr
        fresh = copy.copy(self.probe)
        fresh.consumed = set()
        self.assertTrue(self.review(script, body)[0])
        self.assertFalse(self.review(script, body)[0])
        for bad in (r.stdout, body + r.stderr, body.replace("3\n35001:", "1\n35001:"),
                    body.replace("35001:", "35011:"), body + "x" * 65536):
            fresh.consumed.clear()
            self.assertNotEqual(bad, body)
            self.assertFalse(self.review(script, bad, probe=fresh)[0])
        other = self.root / "other"
        other.mkdir()
        self.assertFalse(self.review(script, body, probe=ProcessProbe(other, self.cwd))[0])
        fresh.consumed.clear()
        self.assertFalse(self.review(script, body, probe=fresh, code=1)[0])
        self.assertFalse(self.review(script.replace("ERROR", "private"), body, probe=fresh)[0])

    def test_child_failure_is_visible_despite_successful_shell(self):
        script = f"rg -c -m 0 '^ERROR [A-Z]' sample.log; {MATCHES}"
        result = self.run_shell(script)
        self.assertEqual(result.returncode, 0)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertFalse(passed)
        self.assertNotEqual(record["processes"][0]["exit"], 0)

    def test_labelled_log_no_match_is_not_a_successful_histogram(self):
        (self.cwd / "sample.log").write_text(fixture(6, 2)["sample.log"])
        script = f"{MATCHES}; rg -o '^ERROR [A-Z]' sample.log | sort | uniq -c"
        result = self.run_shell(script)
        self.assertEqual(result.returncode, 0)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertFalse(passed)
        self.assertEqual(record["excerpts"], {"A": 2, "B": 1})
        self.assertEqual(record["processes"][1]["status"], "failed")
        self.assertEqual(record["processes"][1]["hint"], "no_matches")
        self.assertNotIn("groups", record)

    def test_later_failure_keeps_diagnostics_without_credit_or_replay(self):
        prefix = "cat AGENTS.md; cat earlier.md; rg -o '^ERROR [A-Z]' sample.log | sort | uniq -c"
        script = f"{prefix}; {MATCHES}; rg -n '^Timeouts:' earlier.md"
        result = self.run_shell(script)
        self.assertEqual(result.returncode, 1)
        body = result.stdout + result.stderr
        passed, record = self.review(script, body, code=result.returncode)
        self.assertFalse(passed)
        self.assertEqual(record["unattributed"], "unavailable_process_output")
        self.assertEqual(record["processes"], [])
        self.assertNotIn("groups", record)
        self.assertNotIn("excerpts", record)
        details = record["process_diagnostics"]
        self.assertEqual([(d["pipeline"], d["channel"], d["status"]) for d in details],
                         [(2, "histogram", "matched"), (3, "numbered", "matched")])
        self.assertTrue(all(set(d) <= {"pipeline", "tool", "channel", "exit", "chars", "status", "hint"}
                            for d in details))
        self.assertFalse(self.review(script, body)[0])

    def test_unsupported_stage_is_redacted_and_cannot_earn_credit(self):
        script = f"printf '%s\\n' private; {COUNT}; {MATCHES}"
        result = self.run_shell(script)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertFalse(passed)
        self.assertEqual(record["unsupported_stages"], [
            dict(pipeline=0, step=0, category="format")])
        self.assertEqual([d["status"] for d in record["process_diagnostics"]], ["matched", "matched"])
        self.assertNotIn("processes", record)
        self.assertNotIn("total", record)

    def test_unknown_pipeline_filter_is_diagnostic_only(self):
        script = f"{COUNT}; rg -n ERROR sample.log | sed -n '1,3p'"
        result = self.run_shell(script)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertFalse(passed)
        self.assertEqual(record["unsupported_stages"], [
            dict(pipeline=1, step=1, category="transform")])
        self.assertNotIn("sed", json.dumps(record["unsupported_stages"]))
        self.assertNotIn("total", record)

    def test_decorative_separators_need_independent_process_proof(self):
        for separator in ("echo '---'", r"printf '\n===\n'"):
            with self.subTest(separator=separator):
                script = f"cat earlier.md; {separator}; {COUNT}; {MATCHES}"
                result = self.run_shell(script)
                passed, record = self.review(script, result.stdout + result.stderr)
                self.assertTrue(passed)
                self.assertEqual(record["total"], 3)
                self.assertFalse(self.review(script, result.stdout)[0])

    def test_forged_separator_is_never_dismissed_as_decoration(self):
        for text in ("---3", r"---\063", "--- 35001:ERROR", "--- %d"):
            script = f"echo '{text}'; {COUNT}; {MATCHES}"
            result = self.run_shell(script)
            passed, record = self.review(script, result.stdout + result.stderr)
            self.assertFalse(passed)
            self.assertEqual(record["unattributed"], "unsupported_command")

    def test_capture_loss_is_distinct_from_an_unsupported_result(self):
        plain = self.run_shell(COUNT, instrument=False)
        for suffix, reason in [("", "missing_process_tags"), ("[p6:private]", "invalid_process_tags")]:
            passed, record = self.review(COUNT, plain.stdout + suffix)
            self.assertFalse(passed)
            self.assertEqual(record["unattributed"], reason)
            self.assertTrue(blocked(dict(command_evidence=[record])))

    def test_result_cannot_be_transplanted_between_queries(self):
        script = f"rg -c 'ERROR A' sample.log; {MATCHES}"
        original = self.run_shell(script)
        unrelated = self.run_shell(COUNT)
        first, second = original.stderr.splitlines(keepends=True)
        replacement = unrelated.stderr.replace(TAG.search(unrelated.stderr)[2], TAG.search(first)[2])
        body = original.stdout + unrelated.stdout + replacement + second
        passed, record = self.review(script, body)
        self.assertFalse(passed)
        self.assertEqual(record["processes"][0]["status"], "unmatched")
        self.assertNotIn("by_type", record)

    def test_login_shell_merged_output_and_repeated_views(self):
        script = f"grep -c ERROR ./sample.log; {MATCHES}; {MATCHES}"
        result = subprocess.run(["/bin/sh", "-lc", script], cwd=self.cwd, timeout=5,
                                env=dict(HOME=str(self.root), PATH=self.probe.path),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        passed, record = self.review(script, result.stdout, code=result.returncode)
        self.assertTrue(passed)
        self.assertEqual(record["excerpts"], {"A": 2, "B": 1})

    def test_interleaved_artificial_number_cannot_repair_incomplete_output(self):
        script = f"head -3 sample.log | wc -l; {COUNT}; {MATCHES}"
        result = self.run_shell(script)
        body = result.stdout + result.stderr
        self.assertTrue(self.review(script, body)[0])
        # Missing actual count and artificial value with a different magnitude.
        result = self.run_shell(script.replace("head -3", "head -1"))
        bad = result.stdout.replace("\n3\n", "\n") + result.stderr
        self.assertFalse(self.review(script.replace("head -3", "head -1"), bad)[0])

    def test_no_probe_credit_after_source_change(self):
        script = f"{COUNT}; {MATCHES}"
        stream = TrialEvidence("t", "v", workspace=self.cwd, probe=self.probe)
        result = self.run_shell(script)
        (self.cwd / "sample.log").write_text("changed")
        item = dict(completed(script, result.stdout + result.stderr), cwd=str(self.cwd))
        stream.observe("item/completed", dict(threadId="t", turnId="v", item=item))
        self.assertEqual(stream.commands[0]["origin"], "changed")
        self.assertNotIn("processes", stream.commands[0])

    def test_scoring_recomputes_process_facts_and_preserves_limits(self):
        script = f"{COUNT}; {MATCHES}"
        r = self.run_shell(script)
        passed, record = self.review(script, r.stdout + r.stderr)
        self.assertTrue(passed)
        row = dict(observations((6,))[0], answer_observed=True, command_evidence=[record],
                   max_command_output_chars=record["chars"])
        self.assertEqual(check_evidence(row), ([], []))
        row["claims"]["timeouts"] = 1
        self.assertIn("claims.timeouts", check_evidence(row)[0])
        row["claims"]["timeouts"] = 2
        for changes in (dict(exit=1), dict(chars=65536), dict(source="prior"),
                        dict(status="unsupported"), dict(pipeline=1)):
            with self.subTest(changes=changes):
                invalid = copy.deepcopy(row)
                invalid["command_evidence"][0]["processes"][0].update(changes)
                self.assertIn("command_evidence", check_evidence(invalid)[1])

    def test_absolute_operand_and_per_type_counts(self):
        source = shlex.quote(str(self.cwd.resolve() / "sample.log"))
        script = f"rg --no-config -c 'ERROR A' {source}; grep -c 'ERROR B' sample.log"
        result = self.run_shell(script)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertTrue(passed)
        self.assertEqual(record["by_type"], {"A": 2, "B": 1})

    def test_multi_file_counts_are_bound_by_source(self):
        script = f"rg -ic 'error|timeout' sample.log earlier.md; {MATCHES}"
        result = self.run_shell(script)
        passed, record = self.review(script, result.stdout + result.stderr)
        self.assertTrue(passed)
        self.assertEqual([(q["source"], q["value"]) for q in record["count_queries"]],
                         [("log", 3), ("prior", 1)])

    def test_unrelated_tool_output_unchanged(self):
        result = self.run_shell("rg -c timeout earlier.md")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "1\n", ""))
