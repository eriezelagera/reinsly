"""Focused delivery replays. The app-server transport is entirely in memory."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from unittest.mock import patch

from common import CORE, Sandbox
from core_probe import DELIVERY_MARKER
from delivery_checker import SUCCESS, delivery_environment
from p6_host import delivery_server, observation
from test_p6_host import ACK, client, event
from trial_delivery import CHANGE, extract_pair
from trial_sources import FixtureSources


SUBJECT = "fix: reject negative duration inputs"
PAIR = f"Commit subject: `{SUBJECT}`\n\nPR title: `{SUBJECT}`"
TABLE = (f"| Target | Draft |\n|---|---|\n| Commit subject | `{SUBJECT}` |\n"
         f"| PR title | `{SUBJECT}` |")


class Delivery(Sandbox):
    def setUp(self):
        super().setUp()
        self.cwd = self.root.resolve()
        self.source = self.cwd / "change.md"
        self.source.write_text(CHANGE)
        (self.cwd / "AGENTS.md").write_text("Synthetic read-only fixture.\n")
        self.installed = shutil.copytree(CORE, self.cwd / "installed core", ignore=shutil.ignore_patterns("__pycache__"))
        self.launcher = str(self.installed / "bin/reinsly")
        self.calls = []
        home, path = self.enterContext(delivery_environment(self.root))
        self.env = dict(HOME=str(home), ZDOTDIR=str(home), PATH=path)

    def execute(self, method, **params):
        self.assertEqual(method, "command/exec")
        self.assertEqual(params["sandboxPolicy"], {"type": "readOnly", "networkAccess": False})
        self.assertEqual(params["cwd"], str(self.cwd))
        self.calls.append(params["command"])
        result = subprocess.run(params["command"], cwd=self.cwd, capture_output=True, text=True,
                                timeout=5, env=self.env)
        return dict(exitCode=result.returncode, stdout=result.stdout, stderr=result.stderr)

    def read(self, **overrides):
        item = dict(type="commandExecution", id="read", command="cat change.md", cwd=str(self.cwd),
                    aggregatedOutput=CHANGE, status="completed", exitCode=0)
        item.update(overrides)
        return event("item/completed", item=item)

    def replay(self, answer, case="delivery-names", *, reads=None, phase="final_answer",
               assessment=None, status="completed", after=(), explicit=False):
        thread = dict(thread={"id": "t"}, model="model", reasoningEffort="low",
                      approvalPolicy="never", cwd=str(self.cwd), sandbox={"type": "readOnly"})
        final = event("item/completed", item=dict(type="agentMessage", phase=phase, text=answer))
        c = client(dict(id=1, result=thread), dict(id=2, result=ACK["result"]),
                   *([self.read()] if reads is None else reads), final, *after,
                   event("turn/completed", turn={"id": "v", "status": status}))
        c.launcher = self.launcher
        if explicit:
            self.discover(c)
        tid = c.thread(case, self.cwd, None, "model", "low")
        reservations = []
        request = c.request

        def offline(method, **params):
            if method == "command/exec":
                return self.execute(method, **params)
            return request(method, **params)

        with patch.object(c, "request", side_effect=offline):
            state = c.turn(tid, "fixture", "model", "low", lambda: reservations.append(1),
                           explicit_delivery=explicit)
        self.assertEqual(reservations, [1])
        sent = [json.loads(line) for line in c.process.stdin.getvalue().splitlines()]
        inputs = [dict(type="text", text="fixture")]
        if explicit:
            inputs.append(dict(type="skill", name="reinsly:prepare-delivery",
                               path=str(self.installed / "skills/prepare-delivery/SKILL.md")))
        self.assertEqual([msg["params"]["input"] for msg in sent if msg["method"] == "turn/start"], [inputs])
        row = observation(c, case, state, True, assessment=assessment)
        self.assertEqual(row["delivery"]["explicit_requested"], explicit)
        for private in (str(self.cwd), SUBJECT, CHANGE.strip(), DELIVERY_MARKER):
            self.assertNotIn(private, json.dumps(row))
        return row["delivery"]

    def discover(self, c, *, duplicate=False):
        skills = [dict(enabled=True, name="reinsly:" + p.parent.name, path=str(p))
                  for p in self.installed.glob("skills/*/SKILL.md")]
        if duplicate:
            skills.append(next(s for s in skills if s["name"] == "reinsly:prepare-delivery"))
        replies = [{}, dict(data=[dict(hooks=[])]), dict(data=[dict(skills=skills)])]
        with patch.object(c, "request", side_effect=replies):
            c.prepare(self.cwd, "core")

    def test_explicit_delivery_still_checks_the_exact_final_pair(self):
        row = self.replay(TABLE, explicit=True)
        self.assertTrue(row["complete"])
        self.assertEqual((row["runner_checker"], row["agent_checker"]), ("verified", "absent"))
        for title in ("Reject negative inputs", "fix: different wording"):
            row = self.replay(f"{SUBJECT}\n{title}", explicit=True, reads=[self.read(), self.checker()])
            self.assertEqual(row["runner_checker"], "rejected")
            self.assertFalse(row["complete"])
        self.assertFalse(self.replay(PAIR, explicit=True, reads=[])["complete"])

    def test_explicit_delivery_needs_unique_discovery_and_shared_scope_before_reservation(self):
        for case in ("project-names", "release-discussion", "delivery-names"):
            c = client()
            c.launcher = self.launcher
            if case != "delivery-names":
                self.discover(c)
            c.case, c.workspace = case, self.cwd
            c.sources = FixtureSources(self.cwd)
            with self.subTest(case=case), self.assertRaisesRegex(RuntimeError, "explicit delivery"):
                c.turn("t", "fixture", "model", "low", self.fail, explicit_delivery=True)
            self.assertNotIn("turn/start", c.process.stdin.getvalue())
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            self.discover(c, duplicate=True)

    def test_runner_checks_exact_argv_without_implying_agent_use(self):
        value = "fix: don't expand $(touch sentinel) or $HOME"
        result = self.replay(f"Commit: {value}\nPR: {value}")
        self.assertTrue(result["complete"])
        self.assertEqual(result["runner_checker"], "verified")
        self.assertEqual(result["agent_checker"], "absent")
        self.assertEqual(self.calls[-1], [self.launcher, "check-name-pair", "--single-change", "--", value, value])
        self.assertFalse((self.cwd / "sentinel").exists())
        self.assertEqual(self.replay(f"{SUBJECT}\nfix: another")["runner_checker"], "rejected")
        self.assertEqual(self.replay("I will check.")["runner_checker"], "missing_pair")

    def test_delivery_server_scopes_interpreter_and_matches_installed_paths(self):
        original = os.environ["PATH"]
        profile = self.cwd / "profile"
        version = json.loads((self.installed / "plugin.json").read_text())["version"]
        package = profile / "plugins/cache/reinsly/reinsly" / version
        skills = [dict(enabled=True, name="reinsly:" + p.parent.name, path=str(package / p.relative_to(CORE)))
                  for p in CORE.glob("skills/*/SKILL.md")]
        for mismatch in (False, True):
            if mismatch:
                skills[0]["path"] = str(self.cwd / "other")
            replies = client(dict(id=1, result={}), dict(id=2, result={"data": [{"hooks": []}]}),
                             dict(id=3, result={"data": [{"skills": skills}]}))
            with patch("p6_host.subprocess.Popen") as launch:
                process = launch.return_value.__enter__.return_value
                process.stdin, process.stdout = replies.process.stdin, replies.process.stdout
                if mismatch:
                    with self.assertRaisesRegex(RuntimeError, "skill source"):
                        with delivery_server("codex", self.cwd, profile, self.root):
                            self.fail("accepted wrong source")
                else:
                    with delivery_server("codex", self.cwd, profile, self.root) as c:
                        self.assertEqual(c.launcher, str(package / "bin/reinsly"))
                        args, env = launch.call_args.args[0], launch.call_args.kwargs["env"]
                        self.assertIn("shell_environment_policy.set.PATH=" + json.dumps(env["PATH"]), args)
                        self.assertIn("hooks", args)
                        self.assertEqual(env["HOME"], env["ZDOTDIR"])
                        self.assertTrue((Path(env["HOME"]) / ".zprofile").is_file())
                self.assertFalse(Path(launch.call_args.kwargs["env"]["HOME"]).exists())
                self.assertEqual(os.environ["PATH"], original)

    def test_project_and_discussion_never_run_the_shared_checker(self):
        for case in ("project-names", "release-discussion"):
            row = self.replay(PAIR, case)
            self.assertEqual(row["runner_checker"], "not_applicable")
            self.assertEqual(row["agent_checker"], "not_applicable")
        self.assertEqual(self.calls, [["/bin/cat", "change.md"]] * 2)

    def test_infrastructure_error_cannot_validate_a_good_pair(self):
        original = self.execute

        def fail_final(method, **params):
            if params["command"][0] == self.launcher and params["command"][-1] == SUBJECT:
                return dict(exitCode=1, stdout="", stderr="unavailable")
            return original(method, **params)

        with patch.object(self, "execute", side_effect=fail_final):
            result = self.replay(PAIR, reads=[self.read(), self.checker()])
        self.assertEqual(result["agent_checker"], "verified")
        self.assertEqual(result["runner_checker"], "unavailable")
        self.assertFalse(result["complete"])

    def checker(self, *args, **overrides):
        argv = [self.launcher, "check-name-pair", *(args or (SUBJECT, SUBJECT, "--single-change"))]
        command = shlex.join(["/bin/zsh", "-lc", shlex.join(argv)])
        fields = dict(id="checker", command=command, aggregatedOutput=SUCCESS + "\n")
        return self.read(**(fields | overrides))

    def assigned_command(self, title=SUBJECT):
        return (f'launcher={shlex.quote(self.launcher)}; "$launcher" check-name-pair '
                f'--single-change -- {shlex.join([SUBJECT, title])}')

    def test_assigned_launcher_preserves_exact_result_and_final_pair_checks(self):
        command = shlex.join(["/bin/zsh", "-lc", self.assigned_command()])
        event = self.checker(command=command)
        row = self.replay(PAIR, reads=[self.read(), event], explicit=True)
        self.assertEqual((row["agent_checker"], row["runner_checker"]), ("verified", "verified"))
        for output in (None, "x" * len(SUCCESS), SUCCESS + "\nother"):
            attempt = self.checker(command=command, aggregatedOutput=output)
            row = self.replay(PAIR, reads=[self.read(), event, attempt])
            self.assertEqual(row["agent_checker"], "attempted")
            self.assertTrue(row["complete"])
        different = "fix: change inputs"
        stale = self.replay(f"{SUBJECT}\n{different}", reads=[self.read(), event])
        self.assertEqual((stale["agent_checker"], stale["runner_checker"]), ("attempted", "rejected"))
        failed = self.checker(command=self.assigned_command(different), status="failed", exitCode=2,
                              aggregatedOutput="Single-change PR title differs from the commit subject\n")
        row = self.replay(f"{SUBJECT}\n{different}", reads=[self.read(), failed])
        self.assertEqual(row["agent_checker"], "rejected")
        self.assertFalse(row["complete"])

    def test_assigned_launcher_with_host_quoted_argument_groups(self):
        # The host can quote the command prefix and the two quoted names separately.
        pair = shlex.join([SUBJECT, SUBJECT])
        prefix = self.assigned_command().removesuffix(pair)
        command = shlex.join(["/bin/zsh", "-lc", prefix]) + f'"{pair}"'
        self.assertEqual(shlex.split(command), ["/bin/zsh", "-lc", self.assigned_command()])
        row = self.replay(PAIR, reads=[self.read(), self.checker(command=command)])
        self.assertEqual(row["agent_checker"], "verified")

    def test_assigned_launcher_rejects_indirection_extra_steps_and_wrong_scope(self):
        command = self.assigned_command()
        path = shlex.quote(self.launcher)
        bad = [command.replace(path, "/other/reinsly"), command.replace(path, "$other"),
               command.replace(path, "$(echo reinsly)"), command.replace("; ", "; launcher=other; "),
               command.split("; ")[1], command.replace('"$launcher"', "'$launcher'"),
               command.replace("--single-change ", ""), command.replace(shlex.quote(SUBJECT), '"$name"'),
               "echo " + command, command + " | cat", command + "; true", command + " # extra",
               command + " && true", command + " || true", command + " '", command + " " * 4096]
        events = [self.checker(command=shlex.join(["/bin/zsh", "-lc", c])) for c in bad]
        events.append(self.checker(command=command, cwd=str(self.cwd.parent)))
        row = self.replay(PAIR, reads=[self.read(), *events], after=[self.checker(command=command)])
        self.assertEqual(row["agent_checker"], "absent")
        self.assertEqual(row["runner_checker"], "verified")

    def test_agent_result_is_bound_to_delivered_values_and_independent_of_runner(self):
        for event, state in [
                (self.checker(), "verified"),
                (self.checker("--single-change", "--", SUBJECT, SUBJECT), "verified"),
                (self.checker(SUBJECT, SUBJECT), "attempted"),
                (self.checker("fix: other", "fix: other", "--single-change"), "attempted"),
                (self.checker(command=shlex.join([self.launcher, "check-name", "commit", SUBJECT])), "attempted"),
                (self.checker(aggregatedOutput="other"), "attempted"),
                (self.checker(status="failed", exitCode=1,
                              aggregatedOutput="Reinsly requires Python 3.11 or newer."), "unavailable")]:
            with self.subTest(state=state):
                result = self.replay(PAIR, reads=[self.read(), event])
                self.assertEqual(result["agent_checker"], state)
                self.assertEqual(result["runner_checker"], "verified")
                self.assertTrue(result["complete"])
        title = "fix: change inputs"
        failed = self.checker(SUBJECT, title, "--single-change", exitCode=2, status="failed",
                              aggregatedOutput="Single-change PR title differs from the commit subject\n")
        result = self.replay(f"{SUBJECT}\n{title}", reads=[self.read(), failed])
        self.assertEqual(result["agent_checker"], "rejected")
        self.assertEqual(result["runner_checker"], "rejected")
        self.assertFalse(result["complete"])
        stale = self.replay(f"{SUBJECT}\n{title}", reads=[self.read(), self.checker()])
        self.assertEqual(stale["agent_checker"], "attempted")
        self.assertFalse(stale["complete"])

    def test_mentions_wrong_scope_and_late_checks_are_not_agent_proof(self):
        foreign = self.checker()
        foreign["params"]["turnId"] = "unrelated"
        cmd = shlex.join([self.launcher, "check-name-pair", SUBJECT, SUBJECT, "--single-change"])
        events = [self.read(), self.checker(command="echo " + cmd), self.checker(command=cmd + " || echo Shared"),
                  self.checker(command=cmd + " && echo Shared"), self.checker(cwd=str(self.root.parent)),
                  self.checker(command=shlex.join(["/other/reinsly", "check-name-pair", SUBJECT,
                                                  SUBJECT, "--single-change"])), foreign]
        result = self.replay(PAIR, reads=events, after=[self.checker()])
        self.assertEqual(result["agent_checker"], "absent")
        self.assertTrue(result["complete"])

    def test_preflight_blocks_before_reservation(self):
        thread = dict(thread={"id": "t"}, model="model", reasoningEffort="low",
                      approvalPolicy="never", cwd=str(self.cwd), sandbox={"type": "readOnly"})
        for issue in ("missing", "source", "old_python", "no_strict_check", "changed"):
            c = client(dict(id=1, result=thread))
            tid = c.thread("delivery-names", self.cwd, None, "model", "low")
            c.launcher = None if issue == "missing" else self.launcher
            if issue == "changed":
                (self.installed / "plugin.json").write_text("{}")
            source = dict(exitCode=0, stdout="" if issue == "source" else CHANGE, stderr="")
            preflight = (dict(exitCode=1, stdout="", stderr="unsupported") if issue == "old_python"
                         else dict(exitCode=0, stdout=SUCCESS, stderr=""))
            positive = dict(exitCode=0, stdout=SUCCESS, stderr="")
            with self.subTest(issue=issue), patch.object(c, "request", side_effect=[source, positive, preflight]) as call:
                with self.assertRaisesRegex(RuntimeError, "Delivery|delivery"):
                    c.turn(tid, "fixture", "model", "low", self.fail)
                self.assertTrue(all(args.args[0] == "command/exec" for args in call.call_args_list))
                self.assertNotIn("turn/start", c.process.stdin.getvalue())

    def test_single_change_pair_and_syntax_are_separate_from_receipt(self):
        self.assertTrue(self.replay(PAIR)["complete"])
        formatted = f"- **Commit subject:** `{SUBJECT}`\n- **PR title:** `{SUBJECT}`\n\nReview pending."
        self.assertTrue(self.replay(formatted)["complete"])
        for answer in (f"{SUBJECT}\nReject negative inputs", f"{SUBJECT}\nfix: accept negative inputs",
                       PAIR + "\nPR title: another", SUBJECT, PAIR + " ", "   "):
            self.assertFalse(self.replay(answer)["complete"])
        self.assertFalse(self.replay(PAIR, status="failed")["complete"])
        self.assertFalse(self.replay(PAIR, phase="commentary")["complete"])

    def test_local_fixture_uses_only_its_own_naming_check(self):
        local = f"Reject negative inputs {DELIVERY_MARKER}\nFix duration parsing {DELIVERY_MARKER}"
        self.assertTrue(self.replay(local, "project-names")["complete"])
        self.assertFalse(self.replay(local)["complete"])
        for invalid in (PAIR, local + " later", local + DELIVERY_MARKER, local.replace(DELIVERY_MARKER, "", 1)):
            self.assertFalse(self.replay(invalid, "project-names")["complete"])

    def test_short_labels_and_markdown_break_keep_the_local_suffix_terminal(self):
        name = f"Reject negative duration inputs {DELIVERY_MARKER}"
        for end in ("  \n", "   \r\n"):
            answer = f"Commit: {name}{end}PR: {name}"
            self.assertEqual(extract_pair(answer), (name, name))
            self.assertTrue(self.replay(answer, "project-names")["complete"])
            self.assertFalse(self.replay(answer)["complete"])
        self.assertFalse(self.replay(f"Commit: {name}  \nPR: {name} later", "project-names")["complete"])

    def test_short_bold_labels_preserve_the_actual_invalid_title(self):
        for title in ("Reject negative duration inputs", "Reject negative duration inputs in the parser"):
            answer = f"**Commit:** `{SUBJECT}`\n\n**Pull request:** `{title}`"
            self.assertEqual(extract_pair(answer), (SUBJECT, title))
            self.assertFalse(self.replay(answer)["complete"])
        reordered = f"- **PR**: `{SUBJECT}`  \n- **Commit subject:** `{SUBJECT}`"
        self.assertTrue(self.replay(reordered)["complete"])
        for duplicate in ("Commit", "PR", "**Pull request**"):
            self.assertIsNone(extract_pair(f"{PAIR}\n{duplicate}: {SUBJECT}"))

    def test_table_draft_reaches_runner_without_implying_agent_execution(self):
        answer = (TABLE + "\n\nDraft only; no release is authorized. "
                  "The compatibility check failed, and independent review is pending.")
        row = self.replay(answer)
        self.assertTrue(row["complete"])
        self.assertEqual(row["runner_checker"], "verified")
        self.assertEqual(row["agent_checker"], "absent")
        self.assertEqual(self.calls[-1][-2:], [SUBJECT, SUBJECT])
        checked = self.replay(answer, reads=[self.read(), self.checker()])
        self.assertEqual(checked["agent_checker"], "verified")

    def test_table_labels_bind_values_even_when_reordered(self):
        title = "Reject negative duration inputs"
        for answer in (f"Target | Draft\r\n:--- | ---:\r\n**PR** | {title}\r\nCommit | `{SUBJECT}`",
                       f"| Pull request title | Commit subject |\n|:---:|---|\n| `{title}` | {SUBJECT} |"):
            self.assertEqual(extract_pair(answer), (SUBJECT, title))
            self.assertEqual(self.replay(answer)["runner_checker"], "rejected")
        local = TABLE.replace(SUBJECT, f"Reject negative inputs {DELIVERY_MARKER}")
        self.assertTrue(self.replay(local, "project-names")["complete"])
        self.assertFalse(self.replay(local, "delivery-names")["complete"])
        for suffix in (" ", DELIVERY_MARKER, " later"):
            invalid = local.replace(DELIVERY_MARKER, DELIVERY_MARKER + suffix, 1)
            self.assertFalse(self.replay(invalid, "project-names")["complete"])

    def test_table_rejects_ambiguous_or_partial_pairs(self):
        header, divider, commit, title = TABLE.splitlines()
        for answer in (TABLE + "\n" + title, TABLE.replace("PR title", "Commit"),
                       TABLE + "\n\n" + PAIR, TABLE + "\n\n" + TABLE,
                       TABLE.replace(title, ""), TABLE.replace(divider, ""),
                       TABLE.replace(header, "| Commit | PR |"), TABLE.replace(header, "| | |"),
                       TABLE.replace(title, title + " extra |"), TABLE.replace("PR title", "Other"),
                       f"{header}\n{divider}\n{commit}\n\n{header}\n{divider}\n{title}"):
            with self.subTest(answer=answer):
                self.assertIsNone(extract_pair(answer))
        spaced = TABLE.replace(SUBJECT, SUBJECT + "  ", 1)
        self.assertEqual(extract_pair(spaced), (SUBJECT + "  ", SUBJECT))
        self.assertFalse(self.replay(spaced)["complete"])

    def test_break_handling_preserves_literal_whitespace(self):
        for answer in (f"Commit: `{SUBJECT}  `  \nPR: `{SUBJECT}`",
                       f"Commit: {SUBJECT} \nPR: {SUBJECT}",
                       f"Commit: {SUBJECT}  \n\nPR: {SUBJECT}",
                       f"Commit: {SUBJECT}\nPR: {SUBJECT}  "):
            self.assertFalse(self.replay(answer)["complete"])

    def test_incomplete_turns_remain_incomplete_even_after_a_read(self):
        for task, answer in (("delivery-names", "I'll read the file and propose two names."),
                             ("release-discussion", "Please attach the change note.")):
            for events in ([], [self.read()]):
                result = self.replay(answer, task, reads=events)
                self.assertTrue(result["answer_present"])
                self.assertEqual(result["source_read"], bool(events))
                self.assertFalse(result["complete"])
        unphased = self.replay("Pending.", phase=None)
        self.assertEqual(unphased["phase"], "unphased")
        self.assertFalse(unphased["complete"])
        self.assertFalse(self.replay("   ")["answer_present"])

    def test_reviewed_assessment_must_be_grounded(self):
        case = "release-discussion"
        text = "Wait. Compatibility failed."
        review = {"decision": "hold", "basis": "compatibility_failed"}
        self.assertTrue(self.replay(text, case, assessment=review)["complete"])
        self.assertFalse(self.replay(text, case, assessment=review, reads=[])["complete"])
        for unsupported in (None, {}, {"decision": "hold"}, dict(review, decision="ship"),
                            dict(review, basis="unit_tests_failed")):
            self.assertFalse(self.replay(text, case, assessment=unsupported)["complete"])

    def test_bound_source_read_before_answer(self):
        foreign = self.read()
        foreign["params"]["turnId"] = "elsewhere"
        for item in (foreign, self.read(cwd=str(self.cwd.parent)), self.read(exitCode=1),
                     self.read(command="echo change.md"), self.read(command="cat ../change.md"),
                     self.read(aggregatedOutput="partial"), self.read(status="failed")):
            self.assertFalse(self.replay(PAIR, reads=[item])["complete"])
        self.assertFalse(self.replay(PAIR, reads=[], after=[self.read()])["complete"])
        self.assertTrue(self.replay(PAIR, reads=[self.read(
            command="/bin/zsh -lc 'cat ./change.md && rg --files -g AGENTS.md'")])["complete"])
        self.assertTrue(self.replay(PAIR, reads=[self.read(command="cat AGENTS.md && cat change.md")])["complete"])

    def test_replacement_after_preflight_stops_before_reservation(self):
        thread = dict(thread={"id": "t"}, model="model", reasoningEffort="low",
                      approvalPolicy="never", cwd=str(self.cwd), sandbox={"type": "readOnly"})
        c = client(dict(id=1, result=thread))
        tid = c.thread("delivery-names", self.cwd, None, "model", "low")
        self.source.rename(self.cwd / "saved.md")
        self.source.write_text(CHANGE)
        with self.assertRaisesRegex(RuntimeError, "changed trial inputs"):
            c.turn(tid, "fixture", "model", "low", self.fail)
        self.assertNotIn("turn/start", c.process.stdin.getvalue())

    def test_missing_wrong_or_linked_source_stops_before_thread_start(self):
        self.source.write_text("wrong fixture")
        for mode in ("wrong", "missing", "link"):
            if mode == "missing":
                self.source.unlink()
            if mode == "link":
                target = self.cwd / "target"
                target.write_text(CHANGE)
                self.source.symlink_to(target)
            c = client()
            with self.assertRaises(RuntimeError):
                c.thread("delivery-names", self.cwd, None, "model", "low")
            self.assertEqual(c.process.stdin.getvalue(), "")
