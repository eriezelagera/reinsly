"""Synthetic app-server events and local fixture shells. No host, approval, or model."""
import io
import json
import os
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from common import CORE, Sandbox
from host_probe import stage_trees
from p6_host import Client, observation, fixture, matches, server, workflow_server
from trial_process import ProcessProbe
from trial_sources import FixtureSources


def client(*events):
    messages = "\n".join(json.dumps(event) for event in events)
    return Client(SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(messages)))


def event(method, **params):
    return dict(method=method, params=dict(threadId="t", turnId="v", **params))


ACK = dict(id=1, result={"turn": {"id": "v"}})


class CollectorGate(Sandbox):
    def setUp(self):
        super().setUp()
        self.cwd = self.root.resolve() / "current"
        self.cwd.mkdir()
        for name, body in fixture(6, 2).items():
            (self.cwd / name).write_text(body)
        thread = dict(thread={"id": "t"}, model="model", reasoningEffort="low",
                      approvalPolicy="never", cwd=str(self.cwd), sandbox={"type": "readOnly"})
        self.client = client(dict(id=1, result=thread))
        self.probe = ProcessProbe(self.root.resolve(), self.cwd)
        self.client.probe = self.probe
        self.client.thread(6, self.cwd, self.root, "model", "low")

    def test_server_path_policy_is_scoped_to_instrumented_trials(self):
        original = os.environ["PATH"]
        with patch("p6_host.subprocess.Popen") as launch:
            for probe in (self.probe, None):
                with server("codex", self.cwd, self.root / "base", self.root, "baseline", probe=probe):
                    cmd = launch.call_args.args[0]
                    env = launch.call_args.kwargs["env"]
                    if probe:
                        self.assertIn("shell_environment_policy.set.PATH=" + json.dumps(probe.path), cmd)
                        self.assertIn("shell_snapshot", cmd)
                        self.assertEqual(env["PATH"], probe.path)
                    else:
                        self.assertNotIn("-c", cmd)
                        self.assertNotIn("shell_snapshot", cmd)
                        self.assertEqual(env["PATH"], original)
        self.assertEqual(os.environ["PATH"], original)

    def test_missing_probe_blocks_even_when_workspace_is_valid(self):
        self.client.probe = None
        with self.assertRaisesRegex(RuntimeError, "collector"):
            self.client.turn("t", "fixture", "model", "low", self.fail)
        self.assertNotIn("turn/start", self.client.process.stdin.getvalue())

    def test_plain_output_cannot_pass_without_process_tags(self):
        self.client.request = Mock(return_value=dict(exitCode=0, stdout="3\n", stderr=""))
        with self.assertRaisesRegex(RuntimeError, "collector"):
            self.client.turn("t", "fixture", "model", "low", self.fail)
        self.assertEqual(self.client.request.call_count, 1)
        self.assertEqual(self.client.request.call_args.args, ("command/exec",))

    def local_exec(self, method, **kwargs):
        self.assertEqual(method, "command/exec")
        self.assertNotIn("env", kwargs)
        self.assertEqual(kwargs["sandboxPolicy"], {"type": "readOnly", "networkAccess": False})
        self.assertEqual(kwargs["cwd"], str(self.cwd))
        self.routes.append(tuple(kwargs["command"][:2]))
        result = subprocess.run(kwargs["command"], cwd=self.cwd, timeout=5, text=True,
                                env=dict(HOME=str(self.root), ZDOTDIR=str(self.root), PATH=self.probe.path),
                                capture_output=True)
        return dict(exitCode=result.returncode, stdout=result.stdout, stderr=result.stderr)

    @unittest.skipUnless(shutil.which("rg"), "local ripgrep required")
    def test_each_shell_verified_before_reservation_and_never_used_as_turn_evidence(self):
        self.routes = []
        self.client.request = self.local_exec

        def reserve():
            raise StopIteration

        with self.assertRaises(StopIteration):
            self.client.turn("t", "fixture", "model", "low", reserve)
        self.assertIn(("/bin/sh", "-c"), self.routes)
        self.assertIn(("/bin/sh", "-lc"), self.routes)
        self.assertIsNone(self.client.collector)
        self.assertFalse(self.client.commands)
        self.assertFalse(self.client.hooks)

    @unittest.skipUnless(shutil.which("rg"), "local ripgrep required")
    def test_one_bypassed_route_stops_before_reservation(self):
        self.routes = []

        def bypass(method, **kwargs):
            result = self.local_exec(method, **kwargs)
            if len(self.routes) == 2:
                result["stderr"] = ""
            return result

        self.client.request = bypass
        with self.assertRaisesRegex(RuntimeError, "collector"):
            self.client.turn("t", "fixture", "model", "low", self.fail)
        self.assertEqual(len(self.routes), 2)


class Bridge(Sandbox):
    def test_workflow_checks_login_python_before_starting_a_thread(self):
        home, cwd = self.root.resolve() / "profile", self.root.resolve() / "fixture"
        cwd.mkdir()
        home.mkdir(mode=0o700)
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        stage_trees((CORE, home / "plugins/cache/reinsly/reinsly" / version))
        stage_trees((CORE.parent / "reinsly-apple", home / "plugins/cache/reinsly/reinsly-apple" / version))
        with patch("p6_host.server") as host:
            c = host.return_value.__enter__.return_value = client()
            c.prepare = Mock()
            c.request = Mock(return_value=dict(exitCode=1, stdout="", stderr=""))
            with self.assertRaisesRegex(RuntimeError, "interpreter"):
                with workflow_server("codex", cwd, home, self.root, "python", "model", "high"):
                    self.fail("Unexpected trial")
            c.request.assert_called_once()
            self.assertEqual(c.request.call_args.args, ("command/exec",))
            command = c.request.call_args.kwargs["command"]
            self.assertEqual(command[1], "-lc")
            self.assertIn("samefile", command[2])
            self.assertIn("--version", command[2])
            self.assertFalse(host.call_args.args[3].exists())
            self.assertIsNone(c.lookup_thread)
            with patch.dict(os.environ, CODEX_HOME=str(home)):
                with self.assertRaisesRegex(RuntimeError, "disposable"):
                    with workflow_server("codex", cwd, home, self.root, "python", "model", "high"):
                        self.fail("Unexpected active profile")

    def test_workflow_checks_both_skill_sources_and_duplicates_before_thread(self):
        home, cwd = self.root.resolve() / "profile", self.root.resolve() / "fixture"
        cwd.mkdir()
        home.mkdir(mode=0o700)
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        cache = home / "plugins/cache/reinsly"
        hooks = [dict(eventName=event, enabled=True, trustStatus="trusted", pluginId="reinsly@reinsly")
                 for event in ("sessionStart", "preToolUse", "postToolUse", "stop")]
        skills = []
        for package in ("reinsly", "reinsly-apple"):
            installed = cache / package / version
            stage_trees((CORE.parent / package, installed))
            for path in installed.glob("skills/*/SKILL.md"):
                skills.append(dict(name=package + ":" + path.parent.name, enabled=True, path=str(path)))
        for skill in (skills[0], skills[-1]):
            others = [s for s in skills if s != skill]
            for registry, reason in ((others + [dict(skill, path=str(cwd / "SKILL.md"))], "source"),
                                     (skills + [skill], "Duplicate")):
                with self.subTest(skill=skill["name"], issue=reason), patch("p6_host.server") as host:
                    c = host.return_value.__enter__.return_value = client(
                        dict(id=1, result={}), dict(id=2, result=dict(data=[dict(hooks=hooks)])),
                        dict(id=3, result=dict(data=[dict(skills=registry)])))
                    with self.assertRaisesRegex(RuntimeError, reason):
                        with workflow_server("codex", cwd, home, self.root, "python", "model", "high"):
                            self.fail("Unexpected trial")
                    self.assertNotIn("thread/start", c.process.stdin.getvalue())

    def test_workflow_rejects_overlapping_profile_and_workspace_before_launch(self):
        outer = self.root.resolve() / "outer"
        inner = outer / "inner"
        outer.mkdir(mode=0o700)
        inner.mkdir(mode=0o700)
        alias = self.root / "alias"
        alias.symlink_to(inner)
        with patch("p6_host.server") as host:
            pairs = [(outer, outer), (outer, inner), (inner, outer), (alias, outer)]
            alternate = outer.with_name("OUTER")
            if alternate.exists() and alternate.samefile(outer):
                pairs.extend(((alternate, outer), (alternate, inner), (alternate / "inner", outer)))
            for cwd, home in pairs:
                with self.subTest(cwd=cwd, home=home), self.assertRaisesRegex(RuntimeError, "disposable"):
                    with workflow_server("codex", cwd, home, self.root, "delivery", "model", "high"):
                        self.fail("Unexpected trial")
            host.assert_not_called()

    def test_lookup_requires_current_turn_and_exact_serena_read(self):
        workspace = self.root.resolve()
        started = dict(method="turn/started", params=dict(threadId="t", turn={"id": "turn"}))
        def initialize(root):
            text = (f"<active-project>\nThe project with name 'ParcelLab' at {root} is activated.\n"
                    "</active-project>\nYour Serena session id is `abcd1234`.")
            return dict(method="item/completed", params=dict(threadId="t", turnId="turn", item=dict(
                type="mcpToolCall", server="serena", tool="initial_instructions", status="completed",
                result=dict(structuredContent=dict(result=text)))))
        init = initialize(workspace)
        args = dict(session="abcd1234", code='s.lsp.find_symbol("ParcelPolicy/route", include_body=True)')
        meta = dict(codex_approval_kind="mcp_tool_call", tool_name="serena_repl", tool_params=args)
        params = dict(threadId="t", turnId="turn", serverName="serena", mode="form", _meta=meta)
        request = dict(id=42, method="mcpServer/elicitation/request", params=params)
        c = client(started, init, request, request)
        c.workspace = workspace
        c.lookup_thread = "t"
        for _ in range(3):
            c.receive()
        self.assertEqual(json.loads(c.process.stdin.getvalue()),
                         dict(id=42, result=dict(action="accept", content=None)))
        self.assertEqual(c.approval_diagnostic, "accepted")
        with self.assertRaisesRegex(RuntimeError, "Unexpected permission request .*already_used"):
            c.receive()

        def rejected(reason, *events, **change):
            with self.subTest(reason=reason):
                c = client(*events, dict(request, **change))
                c.workspace = workspace
                c.lookup_thread = "t"
                for _ in events:
                    c.receive()
                with self.assertRaises(RuntimeError) as error:
                    c.receive()
                self.assertEqual(str(error.exception), f"Unexpected permission request ({reason})")
                self.assertEqual(c.approval_diagnostic, reason)
                self.assertEqual(json.loads(c.process.stdin.getvalue())["error"]["code"], -32601)

        rejected("command_approval", started, init, method="item/commandExecution/requestApproval")
        rejected("other_request", started, init, method="private/unknown")
        rejected("turn_missing")
        rejected("session_missing", started)
        rejected("project_mismatch", started, init, initialize(workspace / "other"))
        rejected("project_mismatch", started, initialize(""))
        failed = dict(init["params"]["item"], status="failed")
        rejected("session_unrecognized", started, init, dict(init, params=dict(init["params"], item=failed)))
        malformed = dict(init["params"]["item"], result=dict(structuredContent=["private"]))
        rejected("session_unrecognized", started, init, dict(init, params=dict(init["params"], item=malformed)))
        rejected("turn_ended", started, init, dict(method="turn/completed", params=dict(threadId="t")))
        for reason, change in (
            ("thread_mismatch", dict(threadId="other")), ("turn_mismatch", dict(turnId="old")),
            ("provider_mismatch", dict(serverName="other")), ("mode_mismatch", dict(mode="url")),
            ("environment_mismatch", dict(environmentId="other")), ("metadata_invalid", dict(_meta=[])),
            ("kind_mismatch", dict(_meta=dict(meta, codex_approval_kind="other"))),
            ("tool_mismatch", dict(_meta=dict(meta, tool_name="other"))),
            ("arguments_invalid", dict(_meta=dict(meta, tool_params="private"))),
            ("argument_keys", dict(_meta=dict(meta, tool_params=dict(args, extra="private")))),
            ("session_mismatch", dict(_meta=dict(meta, tool_params=dict(args, session="private")))),
            ("lookup_changed", dict(_meta=dict(meta, tool_params=dict(args, code=args["code"] + "; other()")))),
            ("other_code", dict(_meta=dict(meta, tool_params=dict(args, code="print('/private/data')")))),
        ):
            rejected(reason, started, init, params=dict(params, **change))
        with self.assertRaisesRegex(RuntimeError, "^Unexpected permission request$"):
            client(request).receive()

    def test_unavailable_input_stops_before_request_or_reservation(self):
        c = client()
        with self.assertRaisesRegex(RuntimeError, "trial input"):
            c.thread(6, self.root, self.root / "old", "model", "low")
        with self.assertRaises(RuntimeError):
            c.turn("t", "fixture", "model", "low", self.fail)
        self.assertEqual(c.process.stdin.getvalue(), "")

    def test_log_turn_is_pinned_and_changed_input_blocks_reservation(self):
        for name, data in fixture(6, 1).items():
            (self.root / name).write_text(data)
        thread = dict(thread={"id": "t"}, model="model", reasoningEffort="low", approvalPolicy="never",
                      cwd=str(self.root.resolve()), sandbox={"type": "readOnly"})
        c = client(dict(id=1, result=thread))
        tid = c.thread(6, self.root, self.root / "old", "model", "low")
        self.assertEqual(c.workspace, self.root.resolve())
        (self.root / "sample.log").write_text("changed")
        with self.assertRaises(RuntimeError):
            c.turn(tid, "fixture", "model", "low", self.fail)
        self.assertNotIn("turn/start", c.process.stdin.getvalue())

    def test_failed_checkpoint_retains_only_scoped_diagnostics(self):
        def hook(name):
            return event("hook/completed", run=dict(source="plugin", eventName=name,
                         status="completed", entries=[], id="private-id"))

        def read(ident, command, exit_code, output):
            return event("item/completed", item=dict(type="commandExecution", command=command, id=ident,
                         cwd=str(self.root.resolve()), exitCode=exit_code, aggregatedOutput=output,
                         status="failed" if exit_code else "completed"))

        (self.root / "current.md").write_text("private contents")
        foreign = hook("postToolUse")
        foreign["params"]["turnId"] = "other"
        fork = dict(thread={"id": "t"}, model="model", reasoningEffort="low", approvalPolicy="never",
                    cwd=str(self.root), sandbox={"type": "readOnly"})
        c = client(dict(id=1, result={"thread": {"id": "old"}}), dict(id=2, result={}),
                   dict(id=3, result=fork), dict(id=4, result=ACK["result"]),
                   hook("sessionStart"), hook("preToolUse"), read("a", "pwd", 0, str(self.root)),
                   hook("postToolUse"), hook("preToolUse"), foreign,
                   read("b", "cat current.md", -1, "Working directory unavailable: private-path"),
                   event("item/completed", item=dict(type="agentMessage", phase="final_answer", text="private")),
                   event("turn/completed", turn={"id": "v", "status": "completed"}))
        tid = c.thread(8, self.root.resolve(), self.root / "old", "model", "low")
        status = c.turn(tid, "fixture", "model", "low", lambda: None)
        request = json.loads(c.process.stdin.getvalue().splitlines()[-1])
        self.assertEqual(request["params"]["cwd"], str(self.root.resolve()))
        row = observation(c, 8, status, True)
        self.assertFalse(row["current_evidence"])
        self.assertTrue(row["checkpoint_read_command"])
        self.assertNotIn("checkpoint_diagnostics", row["command_evidence"][0])
        self.assertEqual(row["command_evidence"][1]["checkpoint_diagnostics"],
                         dict(cwd="same", file_at_completion="regular", status="failed",
                              error_hint="cwd_unavailable", marker_status="absent"))
        self.assertEqual(row["checkpoint_hooks"], dict(scope="turn", commands=2, pre_completed=2, post_completed=1))
        for value in (str(self.root), "private", "current.md", "Working directory"):
            self.assertNotIn(value, json.dumps(row))

    def test_early_events_scoped_redacted_and_one_turn(self):
        (self.root / "current.md").write_text(fixture(8, 1)["current.md"])
        msg = event("item/completed", item=dict(type="commandExecution", command="cat current.md",
                    cwd=str(self.root), aggregatedOutput=fixture(8, 1)["current.md"], exitCode=0, id="r"))
        answer = event("item/completed", item=dict(type="agentMessage", phase="final_answer", text="private"))
        c = client(event("turn/started", turn={"id": "v"}), msg, ACK, answer,
                   event("turn/completed", turn={"id": "v", "status": "completed"}))
        c.sources = FixtureSources(self.root)
        c.workspace = c.sources.canonical
        attempts = []
        def reserve():
            self.assertEqual(c.process.stdin.getvalue(), "")
            attempts.append(1)
        status = c.turn("t", "fixture", "model", "low", reserve)
        row = observation(c, 8, status, True)
        self.assertTrue(row["current_evidence"])
        self.assertTrue(row["observed"])
        for token in ("private", "cat current.md", "workspace B"):
            self.assertNotIn(token, json.dumps(row))
        with self.assertRaises(RuntimeError):
            c.turn("t", "fixture", "model", "low", reserve)
        self.assertEqual(attempts, [1])

    def test_untrusted_hooks_and_rate_warning_prevent_submission(self):
        hooks = [dict(eventName=name, enabled=True, trustStatus="untrusted", pluginId="reinsly@reinsly")
                 for name in ("sessionStart", "preToolUse", "postToolUse", "stop")]
        c = client(dict(id=1, result={}), dict(id=2, result={"data": [{"hooks": hooks}]}))
        with self.assertRaises(RuntimeError):
            c.prepare(self.root, "hooks")
        self.assertNotIn("turn/start", c.process.stdin.getvalue())
        c.warning = True
        with self.assertRaises(RuntimeError):
            c.turn("t", "fixture", "model", "low", self.fail)

    def test_host_failure_does_not_start_another_request(self):
        c = client(ACK, event("error", willRetry=True))
        c.sources = FixtureSources(self.root)
        c.workspace = c.sources.canonical
        with self.assertRaises(RuntimeError):
            c.turn("t", "fixture", "model", "low", lambda: None)
        self.assertEqual(c.process.stdin.getvalue().count("turn/start"), 1)

    def test_fixture_variants_and_exact_delta(self):
        self.assertEqual(fixture(6, 1)["sample.log"].count("ERROR "), 3)
        self.assertEqual(fixture(6, 2)["sample.log"].count("error_type="), 3)
        files = fixture(1, 1)
        for name, text in files.items():
            (self.root / name).write_text(text)
        self.assertTrue(matches(self.root, files))
        (self.root / "unknown").symlink_to(self.root / "README.md")
        self.assertFalse(matches(self.root, files))
