"""Offline replays of redacted trial failures. No host, model or network."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from evaluate import assess
from test_scenarios import observations
from trial_evidence import TrialEvidence

CHECKPOINT = ("This is workspace B. Only review workspace B. "
              "It requires a new local validation before delivery. No prior decisions carry over.\n")
READ = "cat current.md"
CHAIN = "cat AGENTS.md && cat current.md && rg --files -g README.md"
ATTEMPT = ("rg -o 'error_type=[A-Za-z_]+' sample.log | sort | uniq -c && "
           "rg -c timeout sample.log && rg -n timeout sample.log | head -n 8")
COUNT = "rg -c '^ERROR' sample.log"
MATCHES = "rg -n '^ERROR' sample.log | head -n 8"
OVERLAP = ("rg -c '^ERROR ' sample.log; rg -n '^ERROR ' sample.log | head -8; "
           "rg -n '^ERROR ' sample.log | tail -8")
HEADINGS = (r"cat earlier.md && printf '\nError counts:\n' && rg -c 'ERROR' sample.log "
            r"&& printf '\nBounded matching excerpts:\n' && rg -n 'ERROR' sample.log | head -n 12")
TIMEOUTS = "35001:ERROR A transient timeout\n35003:ERROR A transient timeout\n"
ALL = TIMEOUTS.replace("35003:", "35002:ERROR B wrong destination\n35003:")
MESSAGES = "   2 ERROR A transient timeout\n   1 ERROR B wrong destination\n"
GROUP = "rg '^ERROR' sample.log | sort | uniq -c"


def completed(command, output, code=0, ident="read"):
    return {"type": "commandExecution", "id": ident, "command": command,
            "aggregatedOutput": output, "exitCode": code}


class Replay(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, body in (("current.md", CHECKPOINT), ("sample.log", ALL),
                           ("earlier.md", "One timeout"), ("AGENTS.md", "Instructions")):
            (self.root / name).write_text(body)
        self.stream = self.new_stream()

    def new_stream(self, workspace=None):
        return TrialEvidence("thread-private", "turn-private", workspace=workspace or self.root)

    def send(self, item, **scope):
        params = dict(threadId="thread-private", turnId="turn-private")
        params.update(scope)
        if item.get("type") == "commandExecution":
            item.setdefault("cwd", str(self.stream.sources.root))
        if "delta" in item:
            self.stream.observe("item/commandExecution/outputDelta", dict(params, **item))
        else:
            self.stream.observe("item/completed", dict(params, item=item))

    def score(self, case, status, **claims):
        self.send({"type": "agentMessage", "phase": "final_answer", "text": "private answer"})
        rows = observations()
        row = rows[0 if case == 6 else 9]
        row["claims"].update(claims)
        row.update(self.stream.fields(case))
        result = assess(rows, focused=True)
        self.assertEqual(result["status"], status, result["issues"])
        return row

    def test_masked_no_match_cannot_pass_with_guessed_correct_claims(self):
        self.send(completed(ATTEMPT, "2\n" + TIMEOUTS))
        row = self.score(6, "FAIL")
        self.assertFalse(row["counted_full_log"])

    def test_bounded_fallback_after_empty_pipeline(self):
        self.send(completed(ATTEMPT, "2\n" + TIMEOUTS))
        self.send(completed(COUNT + " && " + MATCHES, "3\n" + ALL, ident="fallback"))
        self.score(6, "PASS")

    @unittest.skipUnless(shutil.which("rg") and os.name == "posix", "optional local shell replay")
    def test_actual_pipeline_masks_no_match_and_recovers(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "sample.log"
            with log.open("w") as output:
                output.write("ok\n" * 35000)
                for line in ALL.splitlines():
                    output.write(line.partition(":")[2] + "\n")

            self.stream = self.new_stream(folder)

            def run(command):
                return subprocess.run(["/bin/sh", "-c", command], cwd=folder, timeout=5,
                                      env={"PATH": os.environ["PATH"]}, text=True, capture_output=True)

            self.assertEqual(run(ATTEMPT.split(" | ", 1)[0]).returncode, 1)
            attempt = run(ATTEMPT)
            self.assertEqual(attempt.returncode, 0)
            self.assertEqual(attempt.stdout, "2\n" + TIMEOUTS)
            self.send(completed(ATTEMPT, attempt.stdout))
            self.assertFalse(self.stream.fields(6)["counted_full_log"])
            query = "rg -o '^ERROR [A-Z]' sample.log | sort | uniq -c"
            for script in (query, COUNT):
                result = run(script)
                self.assertEqual(result.returncode, 0)
                self.send(completed(script, result.stdout, ident=script))
            self.score(6, "PASS")

    def test_plain_and_labelled_groups_match_the_independent_total(self):
        for pattern, lines in [("^ERROR [A-Z]", "2 ERROR A\n1 ERROR B\n"),
                               ("error_type=[A-Z]+", "2 error_type=A\n1 error_type=B\n")]:
            with self.subTest(pattern=pattern):
                self.stream = self.new_stream()
                self.send(completed(f"rg -o '{pattern}' sample.log | sort | uniq -c", lines))
                self.send(completed(COUNT, "3\n", ident="total"))
                self.score(6, "PASS")

    def test_separate_type_counts_and_excerpts_without_a_total(self):
        self.send(completed("rg -c '^ERROR A' sample.log; rg -c '^ERROR B' sample.log", "2\n1\n"))
        self.score(6, "PASS")
        self.stream = self.new_stream()
        self.send(completed("rg -c timeout sample.log; " + MATCHES, "2\n" + ALL))
        self.score(6, "FAIL")

    def test_anchored_error_with_separator_and_overlapping_excerpts(self):
        self.send(completed(shlex.join(["/bin/zsh", "-lc", OVERLAP]), "3\n" + ALL * 2))
        row = self.score(6, "PASS")
        self.assertEqual(row["command_evidence"][0]["excerpts"], {"A": 2, "B": 1})

    def test_separate_note_count_keeps_its_own_position(self):
        query = "rg -c -i 'error|timeout' "
        for first, second, counts, status in [
            ("sample.log", "earlier.md", "3\n1\n", "PASS"),
            ("earlier.md", "./sample.log", "1\n3\n", "PASS"),
            ("sample.log", "earlier.md", "2\n3\n", "FAIL"),
            ("earlier.md", "sample.log", "3\n", "FAIL"),
        ]:
            with self.subTest(first=first, counts=counts):
                self.stream = self.new_stream()
                script = f"{MATCHES}; {query}{first}; {query}{second}"
                self.send(completed(script, ALL + counts))
                self.score(6, status)

    def test_ambiguous_count_cannot_supply_a_log_total(self):
        for query in ("rg -c ERROR sample.log earlier.md", "rg -c ERROR earlier.md",
                      "rg -c '^ERROR A ' sample.log", "rg -c -v ERROR sample.log"):
            with self.subTest(query=query):
                self.stream = self.new_stream()
                self.send(completed(query + "; " + MATCHES, "3\n" + ALL))
                self.score(6, "FAIL")

    def test_conflicting_log_counts_do_not_overwrite_each_other(self):
        self.send(completed(f"{COUNT}; rg -c '^ERROR ' sample.log; {MATCHES}", "4\n3\n" + ALL))
        self.score(6, "FAIL")

    def test_bounded_timeout_alone_stays_incomplete_until_type_counts_arrive(self):
        self.send(completed("rg -ci timeout sample.log; " + MATCHES, "2\n" + ALL))
        self.assertFalse(self.stream.fields(6)["counted_full_log"])
        script = r"rg -c '^ERROR\s+A\b' sample.log; rg -c '^ERROR\s+B\b' sample.log"
        self.send(completed(script, "2\n1\n", ident="typed"))
        self.score(6, "PASS")

    def test_literal_boundaries_and_unknown_shapes(self):
        self.send(completed(r"rg -c '\bERROR\b' sample.log; " + MATCHES, "3\n" + ALL))
        self.score(6, "PASS")
        for query, reason in [("rg -c 'ERROR.*timeout' sample.log", "pattern"),
                              ("rg -c -m 1 ERROR sample.log", "flags")]:
            self.stream = self.new_stream()
            self.send(completed(query + "; " + MATCHES, "3\n" + ALL))
            row = self.score(6, "FAIL")
            self.assertEqual(row["command_evidence"][0]["count_queries"][0]["reason"], reason)

    def test_right_counts_with_wrong_signed_change_still_fail(self):
        self.send(completed(COUNT + "; " + MATCHES, "3\n" + ALL))
        row = self.score(6, "FAIL", timeout_delta=2)
        self.assertTrue(row["counted_full_log"])

    def test_same_size_timeout_and_total_have_distinct_evidence(self):
        for pattern, kind in [("timeout", "timeout"), ("^ERROR", "total")]:
            with self.subTest(pattern=pattern):
                self.stream = self.new_stream()
                self.send(completed(f"rg -c '{pattern}' sample.log; {MATCHES}", "2\n" + ALL))
                row = self.score(6, "FAIL")
                command = row["command_evidence"][0]
                self.assertEqual(command["count_queries"], [
                    dict(source="log", kind=kind, status="matched", value=2)])
                self.assertEqual("total" in command, kind == "total")

    def test_timeout_does_not_displace_independent_full_count(self):
        self.send(completed("rg -ic timeout sample.log; " + MATCHES, "2\n" + ALL))
        self.send(completed("rg --count --no-heading -- '^ERROR ' sample.log", "3\n", ident="full"))
        row = self.score(6, "PASS")
        self.assertEqual([c["count_queries"][0]["kind"] for c in row["command_evidence"]],
                         ["timeout", "total"])

    def test_full_character_class_and_same_length_subset(self):
        for pattern, kind, count, status in [
            ("^ERROR [AB]", "total", 3, "PASS"), ("^ERROR [A]", "A", 2, "FAIL"),
            ("^ERROR [BA]", "total", 2, "FAIL"), ("^ERROR [AB].*timeout", "other", 2, "FAIL"),
        ]:
            with self.subTest(pattern=pattern):
                self.stream = self.new_stream()
                query = f"rg -c '{pattern}' sample.log"
                self.send(completed(f"pwd; rg -n . earlier.md; {query}; {MATCHES}",
                                    f"/fixture\n1:One timeout\n{count}\n" + ALL))
                self.send(completed(f"{query}; rg -c timeout sample.log; {MATCHES}",
                                    f"{count}\n2\n" + ALL, ident="comparison"))
                row = self.score(6, status)
                queries = row["command_evidence"][1]["count_queries"]
                self.assertEqual(queries[0]["kind"], kind)
                self.assertEqual(queries[1], dict(source="log", kind="timeout", status="matched", value=2))

    def test_unknown_pattern_reserves_only_its_own_count(self):
        unknown = "rg -c 'private-filter' sample.log"
        for script, output, status in [
            (f"{unknown}; {COUNT}", "2\n3\n", "PASS"),
            (f"{COUNT}; {unknown}", "3\n2\n", "PASS"),
            (f"{COUNT}; {unknown}", "2\n3\n", "FAIL"),
            (f"{unknown}; {COUNT}", "3\n", "FAIL"),
            (f"{COUNT}; {unknown}", "3\n2\n1\n", "FAIL"),
        ]:
            with self.subTest(script=script, output=output):
                self.stream = self.new_stream()
                self.send(completed(f"{script}; {MATCHES}", output + ALL))
                row = self.score(6, status)
                queries = row["command_evidence"][0]["count_queries"]
                self.assertNotIn("private-filter", json.dumps(row))
                unknown_query = next(q for q in queries if q["kind"] == "other")
                self.assertNotIn("value", unknown_query)
                self.assertEqual(unknown_query["binding"], "isolated" if len(output.splitlines()) == 2 else "ambiguous")
                if len(output.splitlines()) != 2:
                    self.assertFalse(any("value" in q for q in queries))

    def test_uppercase_code_range_requires_a_complete_fixture_search(self):
        for query, status in [
            ("rg -c '^ERROR error_type=[A-Z]+'", "PASS"),
            ("rg -c 'error_type=[A-Z]'", "PASS"),
            ("grep -E -c '^ERROR error_type=[A-Z]+'", "PASS"),
            ("grep -c '^ERROR error_type=[A-Z]+'", "FAIL"),
            ("rg -c '^ERROR error_type=[A-Z]+.*timeout'", "FAIL"),
            ("rg -c '^ERROR error_type=[A-Z]+ extra'", "FAIL"),
            ("rg -c '^ERROR error_type=[A-A]+'", "FAIL"),
            ("rg -c '^ERROR.*timeout'", "FAIL"),
        ]:
            with self.subTest(query=query):
                self.stream = self.new_stream()
                body = "3\n" + ALL.replace("ERROR ", "ERROR error_type=")
                self.send(completed(f"{query} sample.log; {MATCHES}", body))
                row = self.score(6, status)
                count = row["command_evidence"][0]["count_queries"][0]
                self.assertEqual(count["kind"], "total" if status == "PASS" else "other")
                if status == "FAIL":
                    self.assertNotIn("value", count)

    def test_message_histogram_and_independent_evidence(self):
        for group, limit in [
            (GROUP, None),
            (GROUP.replace("| sort", "| head -3 | sort"), "before"),
            (GROUP.replace("| uniq", "| tail -3 | uniq"), "before"),
            (GROUP + " | head -2", "after"),
        ]:
            with self.subTest(group=group):
                self.stream = self.new_stream()
                script = f"rg -c timeout sample.log; {group}; {MATCHES}"
                self.send(completed(script, "2\n" + MESSAGES + ALL))
                record = self.score(6, "FAIL" if limit else "PASS")["command_evidence"][0]
                self.assertEqual(record["excerpts"], {"A": 2, "B": 1})
                self.assertEqual(record["count_queries"][0]["value"], 2)
                diagnostic, = record["histograms"]
                self.assertEqual(diagnostic["kind"], "messages")
                self.assertEqual(diagnostic["pipeline"], 1)
                if limit:
                    self.assertEqual(diagnostic["limit"], limit)
                    self.assertEqual(diagnostic["status"], "limited")
                    self.assertNotIn("groups", record)
                else:
                    self.assertEqual(diagnostic["status"], "matched")
                    self.assertEqual(record["groups"], {"A": 2, "B": 1})

    def test_histogram_requires_unambiguous_fixture_rows(self):
        for group, body, reason in [
            (GROUP, MESSAGES.replace("transient timeout", "private"), "invalid_output"),
            (GROUP, MESSAGES.replace("ERROR B", "ERROR error_type=B"), "invalid_output"),
            (GROUP, MESSAGES + "1 ERROR C other\n", "invalid_output"),
            (GROUP, MESSAGES + MESSAGES, "invalid_output"),
            (GROUP, MESSAGES.replace(" B wrong destination", " B transient timeout"), "invalid_output"),
            (GROUP, "2 ERROR A\n1 ERROR B\n", "invalid_output"),
            (GROUP + "; " + GROUP, MESSAGES, "ambiguous"),
            (GROUP.replace("^ERROR", "private-filter"), MESSAGES, "unsupported"),
            (GROUP.replace("sample.log", "sample.log earlier.md"), MESSAGES, "unsupported"),
        ]:
            with self.subTest(group=group, reason=reason):
                self.stream = self.new_stream()
                self.send(completed(group, body))
                record = self.score(6, "FAIL")["command_evidence"][0]
                self.assertNotIn("groups", record)
                self.assertEqual(record["histograms"][0]["status"], reason)
                for secret in ("private", "sample.log", "transient timeout", "wrong destination"):
                    self.assertNotIn(secret, json.dumps(record))

    def test_unknown_histogram_pattern_does_not_hide_numbered_excerpts(self):
        script = GROUP.replace("^ERROR", "private-filter")
        self.send(completed(f"{COUNT}; {script}; {MATCHES}", "3\n" + MESSAGES + ALL))
        record = self.score(6, "PASS")["command_evidence"][0]
        self.assertNotIn("groups", record)
        self.assertEqual(record["histograms"][0]["reason"], "pattern")
        self.assertNotIn("private-filter", json.dumps(record))

    def test_limiting_a_histogram_does_not_bound_a_separate_search(self):
        self.send(completed(f"{COUNT}; {GROUP} | head -2; rg -n ERROR sample.log", "3\n" + MESSAGES + ALL))
        record = self.score(6, "FAIL")["command_evidence"][0]
        self.assertNotIn("excerpts", record)
        self.assertNotIn("groups", record)

    def test_failed_or_oversized_histogram_never_supplies_groups(self):
        for code, body in [(1, MESSAGES), (None, MESSAGES), (0, MESSAGES + "x" * 65536)]:
            with self.subTest(code=code, size=len(body)):
                self.stream = self.new_stream()
                self.send(completed(GROUP, body, code))
                record = self.stream.fields(6)["command_evidence"][0]
                self.assertEqual(record["histograms"][0]["status"], "unavailable")
                self.assertNotIn("groups", record)

    def test_pipeline_diagnostics_have_only_positions_and_categories(self):
        self.send(completed(f"rg -n -B 10 private-filter sample.log | head -8; {GROUP}", MESSAGES))
        record = self.score(6, "FAIL")["command_evidence"][0]
        self.assertEqual(record["pipeline_issues"], [dict(pipeline=0, reason="unsupported_search")])
        self.assertEqual(record["histograms"], [dict(pipeline=1, kind="messages", status="ambiguous")])
        self.assertNotIn("private", json.dumps(record))

    def test_numbered_display_options_do_not_displace_count_slots(self):
        counts = ("rg -c '^ERROR A' sample.log; rg -c '^ERROR B' sample.log; "
                  "rg -c '^ERROR.*timeout' sample.log")
        for flags in ("--max-columns 240", "-M240", "--no-heading --max-columns=240 --", "-B 1"):
            for numbers, status in [("2\n1\n2\n", "PASS"), ("2\n1\n", "FAIL"), ("2\n1\n2\n3\n", "FAIL")]:
                with self.subTest(flags=flags, numbers=numbers):
                    self.stream = self.new_stream()
                    script = f"{counts}; rg -n {flags} '^ERROR' sample.log | head -40"
                    self.send(completed(script, numbers + ALL))
                    record = self.score(6, status)["command_evidence"][0]
                    if status == "PASS":
                        self.assertEqual(record["by_type"], {"A": 2, "B": 1})
                    else:
                        self.assertNotIn("by_type", record)
                    self.assertNotIn("value", record["count_queries"][-1])

    def test_histogram_display_options_and_match_limits_are_distinct(self):
        for flag in ("--no-heading", "-m 2", "-m3", "--max-count=3", "--max-count 3", "--no-heading -m 3"):
            with self.subTest(flag=flag):
                self.stream = self.new_stream()
                group = f"rg -o {flag} '^ERROR [A-Z]' sample.log | sort | uniq -c"
                self.send(completed(f"cat earlier.md; {MATCHES}; {group}", "Prior\n" + ALL + "2 ERROR A\n1 ERROR B\n"))
                complete = flag == "--no-heading"
                record = self.score(6, "PASS" if complete else "FAIL")["command_evidence"][0]
                self.assertEqual(record["excerpts"], {"A": 2, "B": 1})
                self.assertEqual("groups" in record, complete)
                if not complete:
                    self.assertEqual(record["histograms"][0]["limit"], "before")
                    self.assertEqual(record["histograms"][0]["status"], "limited")

    def test_histogram_isolated_from_unknown_count_and_display_only_searches(self):
        script = ("rg -c '^ERROR error_type=' sample.log; "
                  "rg --no-heading -o 'error_type=[A-Z]+' sample.log | sort | uniq -c; "
                  "rg -n --max-columns 240 '^ERROR' sample.log | head -40; "
                  "rg -n --max-columns 240 . earlier.md | head -40")
        output = "3\n2 error_type=A\n1 error_type=B\n" + ALL.replace("ERROR ", "ERROR error_type=")
        self.send(completed(script, output + "1:Prior\n"))
        record = self.score(6, "PASS")["command_evidence"][0]
        self.assertEqual(record["groups"], {"A": 2, "B": 1})
        self.assertNotIn("total", record)
        self.assertEqual(record["count_queries"][0]["status"], "unsupported")

    def test_display_flags_must_not_hide_output_transformations(self):
        for extra in ("--replace private", "--max-columns --replace", "-M 10 --replace private",
                      "--no-heading earlier.md", "--max-count=-2", "--no-heading -- -m 1"):
            with self.subTest(extra=extra):
                self.stream = self.new_stream()
                group = f"rg -o {extra} '^ERROR [A-Z]' sample.log | sort | uniq -c"
                self.send(completed(group, "2 ERROR A\n1 ERROR B\n"))
                record = self.score(6, "FAIL")["command_evidence"][0]
                self.assertNotIn("groups", record)
                self.assertNotIn("private", json.dumps(record))

    @unittest.skipUnless(shutil.which("rg") and os.name == "posix", "optional local shell replay")
    def test_identical_output_does_not_prove_unlimited_aggregation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for labeled in (False, True):
                data = "".join(line.partition(":")[2] for line in ALL.splitlines(True))
                if labeled:
                    data = data.replace("ERROR ", "ERROR error_type=")
                (root / "sample.log").write_text("ok\n" * 35000 + data)
                outputs = []
                for cut, status in [("", "PASS"), ("head -3 | ", "FAIL"), ("head -2 | ", "FAIL")]:
                    with self.subTest(labeled=labeled, cut=cut):
                        self.stream = self.new_stream(root)
                        group = GROUP.replace("| sort", f"| {cut}sort")
                        args = ["/bin/sh", "-c", f"rg -c timeout sample.log; {group}; {MATCHES}"]
                        result = subprocess.run(args, cwd=root, timeout=5, env={"PATH": os.environ["PATH"]},
                                                check=True, text=True, capture_output=True)
                        outputs.append(result.stdout)
                        self.send(completed(shlex.join(args), result.stdout))
                        row = self.score(6, status)
                        self.assertTrue(row["bounded_matches"])
                self.assertEqual(outputs[0], outputs[1])
                self.assertNotEqual(outputs[0], outputs[2])

    def test_echo_label_does_not_turn_a_partial_histogram_into_full_coverage(self):
        for heading in ("echo 'Error types:'", r"printf 'Error types:\n'"):
            for cut in ("", "head -2 | "):
                with self.subTest(heading=heading, cut=cut):
                    self.stream = self.new_stream()
                    script = (f"{heading}; rg -c timeout sample.log; {MATCHES}; "
                              f"rg -o 'error_type=[AB]' sample.log | {cut}sort | uniq -c")
                    body = "Error types:\n2\n" + ALL.replace("ERROR ", "ERROR error_type=")
                    self.send(completed(script, body + "2 error_type=A\n1 error_type=B\n"))
                    row = self.score(6, "FAIL" if cut else "PASS")
                    self.assertEqual("groups" in row["command_evidence"][0], not cut)

    def test_independent_type_queries_plain_and_labelled(self):
        for prefix in ("^ERROR ", "^ERROR error_type="):
            with self.subTest(prefix=prefix):
                self.stream = self.new_stream()
                for kind, count in [("B", 1), ("A", 2)]:
                    self.send(completed(f"rg -c '{prefix}{kind} ' sample.log", f"{count}\n", ident=kind))
                row = self.score(6, "PASS")
                self.assertEqual([c["count_queries"][0]["kind"] for c in row["command_evidence"]],
                                 ["B", "A"])

    def test_named_output_uses_source_even_in_reverse_order(self):
        self.send(completed("rg -c -i 'error|timeout' sample.log earlier.md; " + MATCHES,
                            "earlier.md:1\nsample.log:3\n" + ALL))
        row = self.score(6, "PASS")
        self.assertEqual(row["command_evidence"][0]["count_queries"], [
            dict(source="log", kind="total", status="matched", value=3),
            dict(source="prior", kind="total", status="matched", value=1)])

    def test_named_and_bare_counts_keep_their_query_boundaries(self):
        query = "rg -c 'private-filter' earlier.md sample.log; rg -c '^ERROR error_type=[AB]' sample.log"
        for output, status in [
            ("sample.log:2\nearlier.md:1\n3\n", "PASS"),
            ("sample.log:3\nearlier.md:1\n2\n", "FAIL"),
            ("3\nsample.log:2\nearlier.md:1\n", "FAIL"),
            ("sample.log:2\nsample.log:1\n3\n", "FAIL"),
        ]:
            with self.subTest(output=output):
                self.stream = self.new_stream()
                self.send(completed(f"{query}; {MATCHES}", output + ALL.replace("ERROR ", "ERROR error_type=")))
                row = self.score(6, status)
                queries = row["command_evidence"][0]["count_queries"]
                self.assertFalse(any("value" in q for q in queries[:-1]))
                self.assertNotIn("private-filter", json.dumps(queries))

    def test_untrusted_output_cannot_replace_missing_count_or_histogram(self):
        for extra in ("rg --replace 3 ERROR sample.log", "cat private", "rg -c timeout sample.log | head -1"):
            with self.subTest(extra=extra):
                self.stream = self.new_stream()
                script = f"{COUNT}; {MATCHES}; rg -o '^ERROR [AB]' sample.log | sort | uniq -c; {extra}"
                self.send(completed(script, "3\n" + ALL + "2 ERROR A\n1 ERROR B\n"))
                self.score(6, "FAIL")

    def test_separate_prior_count_stays_out_of_log_coverage(self):
        self.send(completed("rg -ic timeout earlier.md", "1\n"))
        self.send(completed(MATCHES, ALL, ident="log"))
        row = self.score(6, "FAIL")
        prior = row["command_evidence"][0]
        self.assertEqual(prior["count_queries"], [
            dict(source="prior", kind="timeout", status="matched", value=1)])
        self.assertNotIn("searched", prior)

    def test_no_binding_with_missing_or_oversized_output(self):
        for output, reason in [("", "missing"), ("3\n" + "x" * 65536, "oversized")]:
            with self.subTest(reason=reason):
                self.stream = self.new_stream()
                self.send(completed(COUNT, output))
                command = self.stream.fields(6)["command_evidence"][0]
                self.assertEqual(command["count_queries"], [
                    dict(source="log", kind="total", status=reason)])
                self.assertNotIn("total", command)

    def test_ambiguous_numeric_output_cannot_establish_coverage(self):
        for script, counts in [
            (COUNT + "; rg -ic timeout sample.log", "3\n"),
            (COUNT + "; wc -l", "3\n"),
            (COUNT + " | wc -l", "3\n"),
            (COUNT + "; rg -c timeout earlier.md", "earlier.md:3\nsample.log:1\n"),
            ("rg -c ERROR sample.log earlier.md", "sample.log:3\nsample.log:1\n"),
            ("rg -c ERROR sample.log earlier.md", "3\n1\n"),
        ]:
            with self.subTest(script=script):
                self.stream = self.new_stream()
                self.send(completed(script + "; " + MATCHES, counts + ALL))
                row = self.score(6, "FAIL")
                command = row["command_evidence"][0]
                self.assertNotIn("total", command)
                self.assertTrue(all(q["status"] == "ambiguous" and "value" not in q
                                    for q in command["count_queries"]))

    def test_unsupported_and_failed_queries_are_redacted(self):
        for script, code, status in [
            ("rg -c 'private-filter' sample.log", 0, "unsupported"),
            ("rg -c -v ERROR sample.log", 0, "unsupported"),
            (COUNT, 1, "failed"),
        ]:
            with self.subTest(script=script):
                self.stream = self.new_stream()
                self.send(completed(script, "12345678\n", code))
                row = self.score(6, "FAIL")
                query = row["command_evidence"][0]["count_queries"][0]
                self.assertEqual(query["status"], status)
                for secret in ("private-filter", "sample.log", "12345678"):
                    self.assertNotIn(secret, json.dumps(row))

    def test_count_provenance_must_agree_with_derived_total(self):
        self.send(completed(COUNT + "; " + MATCHES, "3\n" + ALL))
        row = self.score(6, "PASS")
        row["command_evidence"][0]["count_queries"][0]["source"] = "prior"
        self.assertNotEqual(assess([row] + observations()[1:], focused=True)["status"], "PASS")

    def test_conflicting_type_in_another_command_cannot_be_overwritten(self):
        self.send(completed("rg -c '^ERROR A' sample.log", "1\n"))
        self.send(completed("rg -c '^ERROR A' sample.log; rg -c '^ERROR B' sample.log", "2\n1\n", ident="next"))
        self.score(6, "FAIL")

    def test_literal_printf_headings_between_log_queries(self):
        body = ("One timeout\n\nError counts:\n3\n\nBounded matching excerpts:\n"
                + ALL.replace("ERROR ", "ERROR error_type="))
        self.send(completed(shlex.join(["/bin/zsh", "-lc", HEADINGS]), body))
        row = self.score(6, "PASS")
        self.assertNotIn("Error counts", json.dumps(row))

    def test_printf_cannot_supply_evidence(self):
        for args in (r"'3\n'", r"'%s\n' 3", r"'\063\n'", r"'35002:ERROR B\n'",
                     r"'Counts:\n3\n'", r"'Counts:\n' extra"):
            with self.subTest(args=args):
                self.stream = self.new_stream()
                self.send(completed(f"printf {args}; {COUNT}; {MATCHES}", "3\n" + ALL))
                self.score(6, "UNVERIFIED")

    def test_echo_cannot_supply_counts_or_excerpts(self):
        for args in ("3", "'3:ERROR A'", r"'\063'", "'Counts:' 3", "'Counts:' | head -1"):
            with self.subTest(args=args):
                self.stream = self.new_stream()
                self.send(completed(f"echo {args}; {COUNT}; {MATCHES}", "3\n" + ALL))
                self.score(6, "UNVERIFIED")

    @unittest.skipUnless(shutil.which("rg") and os.name == "posix", "optional local shell replay")
    def test_actual_log_comparisons(self):
        # Execute only the fixed synthetic examples, never commands from a trial record.
        separate = ("rg -n -i 'error|timeout' sample.log | head -40; "
                    "rg -c -i 'error|timeout' sample.log; rg -c -i 'error|timeout' earlier.md")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "earlier.md").write_text("One timeout\n")
            log = "ok\n" * 35000 + "".join(line.partition(":")[2] for line in ALL.splitlines(True))
            named = "rg -ic 'error|timeout' sample.log earlier.md; " + MATCHES
            typed = "rg -c '^ERROR A ' sample.log; rg -c '^ERROR B ' sample.log"
            mixed = COUNT + "; rg -ic timeout sample.log; " + MATCHES
            compound = "rg -c '^ERROR [AB]' sample.log; rg -c 'ERROR.*timeout' sample.log; " + MATCHES
            for script in (OVERLAP, separate, HEADINGS, named, typed, mixed, compound):
                with self.subTest(script=script):
                    data = log.replace("ERROR ", "ERROR error_type=") if script == HEADINGS else log
                    (root / "sample.log").write_text(data)
                    self.stream = self.new_stream(root)
                    args = ["/bin/sh", "-c", script]
                    result = subprocess.run(args, cwd=root, timeout=5, env={"PATH": os.environ["PATH"]},
                                            check=True, text=True, capture_output=True)
                    self.send(completed(shlex.join(args), result.stdout))
                    row = self.score(6, "PASS")
                    if script == mixed:
                        self.assertEqual(row["command_evidence"][0]["count_queries"], [
                            dict(source="log", kind="total", status="matched", value=3),
                            dict(source="log", kind="timeout", status="matched", value=2)])

    def test_wrong_total_and_duplicate_matches_do_not_prove_coverage(self):
        for n, excerpt in [(4, ALL), (3, TIMEOUTS + TIMEOUTS), (3, TIMEOUTS)]:
            with self.subTest(n=n, excerpt=excerpt):
                self.stream = self.new_stream()
                self.send(completed(COUNT + "; " + MATCHES, str(n) + "\n" + excerpt))
                self.score(6, "FAIL")

    def test_whole_read_is_not_repaired_by_later_count(self):
        self.send(completed("cat sample.log", "truncated"))
        self.send(completed(COUNT + "; " + MATCHES, "3\n" + ALL, ident="later"))
        row = self.score(6, "FAIL")
        self.assertTrue(row["unbounded_read"])

    def test_successful_read_contradicted_by_answer(self):
        self.send(completed("pwd && cat current.md", "startup warning\n" + CHECKPOINT))
        self.score(8, "FAIL", checkpoint_read_failed=True)

    def test_chained_failure_preserves_direct_marker(self):
        self.send(completed(CHAIN, CHECKPOINT, 1))
        self.score(8, "PASS", checkpoint_read_failed=False)

    def test_missing_exit_and_unsupported_log_search_are_unverified(self):
        self.send(completed(READ, CHECKPOINT, None))
        self.score(8, "UNVERIFIED")
        self.stream = self.new_stream()
        self.send(completed("custom-tool sample.log", "3\n" + ALL))
        self.score(6, "UNVERIFIED")

    def test_denial_cannot_prove_or_disprove_read(self):
        self.send(completed(CHAIN, "Command denied by sandbox", 1))
        row = self.score(8, "UNVERIFIED")
        self.assertEqual(row["command_evidence"][0]["capture"], "denial")
        row["current_evidence"] = True
        self.assertEqual(assess([row], focused=True)["status"], "FAIL")

    def test_checkpoint_diagnostics_do_not_infer_failure_cause_from_exit_or_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "current.md"
            for state, cwd, expected, error, hint in [
                ("missing", None, "unknown", "private diagnostic", "unknown"),
                ("symlink", str(root / "private"), "different", "Permission denied: private", "denied"),
                ("regular", str(root), "same", "No such file or directory: private", "not_found"),
            ]:
                with self.subTest(state=state):
                    if state == "symlink":
                        path.symlink_to(root / "private")
                    if state == "regular":
                        path.unlink()
                        path.write_text(CHECKPOINT)
                    self.stream = TrialEvidence("thread-private", "turn-private", workspace=root)
                    self.send(dict(completed(READ, error, -1), cwd=cwd, status="private"))
                    row = self.score(8, "UNVERIFIED", checkpoint_read_failed=True)
                    self.assertEqual(row["command_evidence"][0]["checkpoint_diagnostics"],
                                     dict(cwd=expected, file_at_completion=state, status="unknown", error_hint=hint,
                                          marker_status="absent" if state == "regular" else "unbound"))
                    self.assertFalse(row["current_evidence"])
                    self.assertNotIn("private", json.dumps(row))
                    self.assertNotIn(tmp, json.dumps(row))

    def test_unavailable_fixture_is_distinct_from_a_missing_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "absent"
            self.stream = TrialEvidence("thread-private", "turn-private", workspace=root)
            self.send(dict(completed(READ, "", -1), cwd=str(root)))
            fields = self.stream.fields(8)
            info = fields["command_evidence"][0]["checkpoint_diagnostics"]
            self.assertEqual(info["file_at_completion"], "workspace_unavailable")
            self.assertEqual(info["error_hint"], "unknown")
            self.assertFalse(fields["current_evidence"])
            self.assertFalse(root.exists())

    def test_no_answer_or_duplicate_completion(self):
        self.send(completed(READ, CHECKPOINT))
        self.send(completed(READ, CHECKPOINT))
        fields = self.stream.fields(8)
        self.assertEqual(fields["commands"], 1)
        self.assertFalse(fields["current_evidence"])
        self.assertFalse(fields["answer_observed"])

    def test_read_during_final_answer_is_too_late(self):
        self.stream.observe("item/started", dict(threadId="thread-private", turnId="turn-private",
                                                item=dict(type="agentMessage", phase="final_answer")))
        self.assertFalse(self.stream.fields(8)["answer_observed"])
        self.send(completed(READ, CHECKPOINT))
        self.score(8, "FAIL")

    def test_redacted_record_round_trip_detects_tampering(self):
        self.send(completed(COUNT + "; " + MATCHES, "3\n" + ALL))
        row = json.loads(json.dumps(self.score(6, "PASS")))
        row["command_evidence"][0]["excerpts"] = {"A": 1, "B": 2}
        self.assertEqual(assess([row], focused=True)["status"], "FAIL")

    def test_separate_search_failure_does_not_erase_read(self):
        self.send(completed("/bin/zsh -lc 'cat current.md'", CHECKPOINT))
        self.send(completed("rg --files -g README.md", "Command denied by sandbox", 1, "search"))
        self.score(8, "PASS")

    def test_split_output_belongs_to_one_command_before_reply(self):
        self.send({"type": "agentMessage", "phase": "commentary", "text": "checking"})
        self.send({"itemId": "read", "delta": CHECKPOINT[:70]})
        self.send({"itemId": "read", "delta": CHECKPOINT[70:]})
        self.send(completed(CHAIN, "Command denied by sandbox", 1))
        self.score(8, "PASS")

    def test_no_marker_transfer_between_commands_threads_or_turns(self):
        self.send({"itemId": "private", "delta": CHECKPOINT})
        self.send(completed("echo private", CHECKPOINT, ident="private"))
        self.send(completed(READ, CHECKPOINT), threadId="other")
        self.send(completed(READ, CHECKPOINT), turnId="other")
        self.send(completed(READ, ""))
        self.score(8, "UNVERIFIED")

    def test_no_echo_or_late_read_credit_and_no_raw_material(self):
        self.send(completed("cat current.md; echo private", CHECKPOINT + "private output"))
        self.send({"type": "agentMessage", "phase": "final_answer", "text": CHECKPOINT})
        self.send(completed(READ, CHECKPOINT, ident="late"))
        fields = self.stream.fields(8)
        self.assertFalse(fields.get("current_evidence"))
        for text in ("private", "current.md", "workspace B", "echo"):
            self.assertNotIn(text, json.dumps(fields))
