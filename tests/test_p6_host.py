"""Synthetic app-server events and local fixture shells. No host, approval, or model."""
import io
import json
import os
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from common import Sandbox
from p6_host import Client, observation, fixture, matches, server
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
                 for name in ("sessionStart", "preToolUse", "postToolUse")]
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
