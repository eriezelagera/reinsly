"""Only synthetic metadata. Never start a live host or rename a real chat."""
from contextlib import nullcontext
from io import StringIO
import json
import os
import subprocess
from unittest.mock import patch

from common import BIN, Sandbox
from reinsly.config import resolve
from reinsly.hooks import handle
from reinsly.session_title import apply_title, connection, rename
from reinsly.state import Scope


class Titles(Sandbox):
    def setUp(self):
        super().setUp()
        (self.root / ".reinsly").mkdir()
        self.file = self.root / ".reinsly/config.toml"
        self.scope = Scope(str(self.root), "synthetic", "branch", "policy", self.root)
        self.thread = dict(id="synthetic", name=None, cwd=str(self.root))
        self.calls = []

    def request(self, method, **params):
        self.calls.append(method)
        self.assertEqual(params["threadId"], self.scope.session)
        if method == "thread/read":
            self.assertIs(params["includeTurns"], False)
            return {"thread": self.thread.copy()}
        self.assertEqual(method, "thread/name/set")
        self.thread["name"] = params["name"]
        return {}

    def test_disabled_by_default_and_opt_in_in_explain(self):
        result = subprocess.run([BIN, "session-title", "Fix log counts"], cwd=self.root,
                                capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
        self.assertEqual(result.returncode, 0)
        self.assertIn("disabled", result.stdout)
        self.file.write_text("schema_version=1\nsession.auto_title=true")
        item = json.loads(subprocess.check_output([BIN, "explain", "session.auto_title", "--json"],
                                                  cwd=self.root))["settings"]["session.auto_title"]
        self.assertEqual([v["value"] for v in item["history"]], [False, True])

    def test_activation_once_with_existing_guidance(self):
        event = dict(hook_event_name="SessionStart", source="startup")
        default = Scope(str(self.root), "default", "branch", "policy", self.root)
        self.assertNotIn("Task titles enabled", str(handle(event, resolve(self.root), default)))
        self.file.write_text('schema_version=1\nsession.auto_title=true\npolicy.required_capabilities=["shell"]\n'
                             'tools.shell.mode="required"\ntools.shell.provider="rtk"')
        settings = resolve(self.root)
        note = handle(event, settings, self.scope)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("session-title", note)
        self.assertIn("shell", note)
        self.assertIsNone(handle(event, settings, self.scope))
        self.assertIn("session-title", handle(dict(event, source="resume"), settings, self.scope)
                      ["hookSpecificOutput"]["additionalContext"])

    def test_harness_controls_title_reminder(self):
        event = dict(hook_event_name="SessionStart", source="startup")
        for setting, expected in (("enabled=false", False), ('exclude=["session-title"]', False),
                                  ("enabled=true", True)):
            with self.subTest(setting=setting):
                self.file.write_text("schema_version=1\nsession.auto_title=true\nharness." + setting)
                policy = resolve(self.root)
                scope = Scope(str(self.root), "synthetic", "branch", policy.policy_digest(), self.root)
                note = handle(event, policy, scope)
                self.assertEqual("Task titles enabled" in str(note), expected)

    def test_task_change_and_manual_override(self):
        for title, status in [("Fix log counts", "updated"), ("Fix log counts", "unchanged"),
                              ("Verify signed change", "updated")]:
            self.assertEqual(apply_title(self.scope, title, self.request), status)
        self.assertEqual(self.calls.count("thread/name/set"), 2)
        self.thread["name"] = "My own title"
        self.assertEqual(apply_title(self.scope, "Check runner", self.request), "preserved")
        self.assertEqual(self.thread["name"], "My own title")
        for secret in ("My own title", "Verify signed change", "synthetic", str(self.root)):
            self.assertNotIn(secret, self.scope.file.read_text())

    def test_unowned_title_and_changed_during_read_are_preserved(self):
        self.thread["name"] = "Existing title"
        self.assertEqual(apply_title(self.scope, "Check runner", self.request), "preserved")
        second = Scope(str(self.root), "second", "branch", "policy", self.root)
        def concurrent(method, **params):
            self.assertEqual(method, "thread/read")
            result = dict(thread=dict(id="second", name=self.thread["name"], cwd=str(self.root)))
            self.thread["name"] = "User edit"
            return result
        self.thread["name"] = None
        self.assertEqual(apply_title(second, "Check runner", concurrent), "preserved")

    def test_other_thread_workspace_and_subagent_cannot_be_renamed(self):
        for patch_data in [dict(id="other"), dict(cwd=str(self.root.parent)), dict(parentThreadId="parent"),
                           dict(ephemeral=True)]:
            with self.subTest(data=patch_data), patch.dict(self.thread, patch_data), self.assertRaises(ValueError):
                apply_title(self.scope, "Check runner", self.request)
        self.assertNotIn("thread/name/set", self.calls)

    def test_unconfirmed_write_is_not_retried(self):
        def unconfirmed(method, **params):
            if method == "thread/name/set":
                self.calls.append(method)
                return {}
            return self.request(method, **params)
        with self.assertRaises(ValueError):
            apply_title(self.scope, "Check runner", unconfirmed)
        self.assertEqual(apply_title(self.scope, "Check runner", self.request), "preserved")
        self.assertEqual(self.calls.count("thread/name/set"), 1)

    def test_active_thread_only_and_safe_title(self):
        self.file.write_text("schema_version=1\nsession.auto_title=true")
        settings = resolve(self.root)
        with patch.dict(os.environ, {}, clear=True), patch("reinsly.session_title.connection") as connect:
            with self.assertRaises(ValueError):
                rename(self.root, settings, "Check runner")
            os.environ["CODEX_THREAD_ID"] = "synthetic"
            for title in ("", "secret@site.test", "path/to/file", "raw\nprompt", "x" * 80):
                with self.assertRaises(ValueError):
                    rename(self.root, settings, title)
            connect.assert_not_called()
            connect.return_value = nullcontext(self.request)
            with patch("reinsly.hooks.cache_base", return_value=self.root):
                self.assertEqual(rename(self.root, settings, "Check runner"), "updated")

    def test_metadata_transport_and_readback_without_a_model_turn(self):
        replies = [
            {}, {"thread": self.thread}, {"thread": self.thread}, {},
            {"thread": dict(self.thread, name="Check runner")},
        ]
        with patch("reinsly.session_title.shutil.which", return_value="/fixture/codex"), \
             patch("reinsly.session_title.subprocess.Popen") as popen:
            host = popen.return_value.__enter__.return_value
            host.stdin = StringIO()
            host.stdout = StringIO("".join(json.dumps(dict(id=i, result=reply)) + "\n"
                                          for i, reply in enumerate(replies, 1)))
            with connection() as request:
                self.assertEqual(apply_title(self.scope, "Check runner", request), "updated")
            calls = list(map(json.loads, host.stdin.getvalue().splitlines()))
            self.assertEqual([c["method"] for c in calls], [
                "initialize", "initialized", "thread/read", "thread/read", "thread/name/set", "thread/read"])
            self.assertEqual(calls[4]["params"], {"threadId": "synthetic", "name": "Check runner"})
            self.assertTrue(all(c["params"]["includeTurns"] is False
                                for c in calls if c["method"] == "thread/read"))
            host.kill.assert_called_once()

    def test_interrupted_title_host_stopped_once(self):
        with patch("reinsly.session_title.shutil.which", return_value="/fixture/codex"), \
                patch("reinsly.session_title.subprocess.Popen") as popen, \
                patch("reinsly.session_title.threading.Timer") as timer:
            host = popen.return_value.__enter__.return_value
            host.stdout = StringIO('{"id":1,"result":{}}\n')
            with self.assertRaises(KeyboardInterrupt), connection():
                timer.call_args.args[1]()
                raise KeyboardInterrupt
            host.kill.assert_called_once()
