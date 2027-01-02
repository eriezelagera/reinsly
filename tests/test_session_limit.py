from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
import subprocess
from unittest.mock import patch

from common import BIN, Sandbox
from reinsly.config import resolve
from reinsly.hooks import handle
from reinsly.session_limit import limit, run_limit
from reinsly.state import Scope, cleanup, clear


class Limits(Sandbox):
    def setUp(self):
        super().setUp()
        self.scope = Scope(str(self.root), "one", "main", "p", self.root)
        self.config = resolve(self.root)

    def test_late_enable_and_boundary(self):
        s = self.scope
        self.assertEqual(limit(s, "status", 20)["status"], "unknown")
        self.assertFalse(s.file.parent.exists())
        self.assertEqual(limit(s, "enable", 20, start=10)["deadline"], 86410)
        self.assertEqual(limit(s, "enable", 30, start=10, hours=36)["deadline"], 86410)
        self.assertEqual(limit(s, "enable", 40, start=15)["status"], "unknown")
        self.assertEqual(limit(s, "status", 86409)["status"], "active")
        clear(s)
        cleanup(s, 90000)
        for now in [86410, 86500]:
            self.assertEqual(limit(replace(s, policy="new", revision="next"), "status", now)["status"], "due")
        for changed in (replace(s, session="fork"), replace(s, workspace="other")):
            self.assertEqual(limit(changed, "status", 86500)["status"], "unknown")
        self.assertEqual(limit(s, "status", 30)["status"], "unknown")
        self.assertEqual(limit(s, "disable", 86501)["status"], "disabled")
        self.assertEqual(limit(s, "enable", 86502, start=10, hours=48)["status"], "due")

    def test_inconsistent_deadline_cannot_establish_freshness(self):
        s = self.scope
        self.assertEqual(limit(s, "enable", 20, start=10, hours=1)["deadline"], 3610)
        path = s.file.with_suffix(".limit")
        saved = path.read_bytes()
        for change in (dict(deadline=99999), dict(deadline=7210), dict(start=9),
                       dict(sent=True), dict(last=9), dict(hours=True)):
            with self.subTest(change=change):
                path.write_text(json.dumps({**json.loads(saved), **change}))
                before = path.read_bytes()
                for action in ("status", "cue", "enable"):
                    result = limit(s, action, 4000, start=10, hours=24)
                    self.assertEqual(result["status"], "unknown")
                self.assertEqual(path.read_bytes(), before)
        path.write_bytes(b'{"sent":true,' + saved[1:])
        self.assertEqual(limit(s, "status", 30)["status"], "unknown")
        path.write_bytes(saved)
        self.assertTrue(limit(s, "cue", 3610)["remind"])
        self.assertFalse(limit(s, "cue", 3611)["remind"])
        self.assertEqual(limit(s, "status", 4000)["status"], "due")

    def test_concurrent_cue_and_invalid(self):
        s = self.scope
        for start in (None, 100, -1, True):
            self.assertEqual(limit(s, "enable", 50, start=start)["status"], "unknown")
        limit(s, "enable", 80, start=1, hours=1)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda i: limit(s, "cue", 3700), range(4)))
        self.assertEqual(sum(bool(r.get("remind")) for r in results), 1)
        file = s.file.with_suffix(".limit")
        file.chmod(0o644)
        self.assertEqual(limit(s, "status", 4000)["status"], "unknown")

    def test_disabled_owner_and_hook(self):
        event = dict(hook_event_name="SessionStart", source="compact")
        limit(self.scope, "enable", 10, start=1, hours=1)
        for key, value in [("hooks.session_start", False), ("continuity.owner", "provider")]:
            config = resolve(self.root)
            config.history[key][-1]["value"] = value
            result = handle(event, config, self.scope)
            self.assertEqual(bool(result), key == "continuity.owner")
            self.assertNotIn("handoff", str(result))
        with patch("time.time", return_value=4000):
            self.assertIn("handoff", str(handle(event, self.config, self.scope)))
            self.assertIsNone(handle(event, self.config, self.scope))

    def test_visible_handoff_requested_once_across_events(self):
        cue = ("Session deadline reached. In your reply, give a brief handoff for the next "
               "session with verified progress, blockers and the next permitted action.")
        for owner in ("auto", "reinsly"):
            for first in ("startup", "resume", "compact"):
                with self.subTest(owner=owner, first=first):
                    config = resolve(self.root)
                    config.history["continuity.owner"][-1]["value"] = owner
                    scope = replace(self.scope, session=owner + first)
                    limit(scope, "enable", 10, start=1, hours=1)

                    def message(source, now):
                        event = dict(hook_event_name="SessionStart", source=source)
                        with patch("time.time", return_value=now):
                            result = handle(event, config, scope) or {}
                        return result.get("hookSpecificOutput", {}).get("additionalContext", "")

                    self.assertNotIn("handoff", message(first, 3600))
                    self.assertEqual(message(first, 3601).count(cue), 1)
                    for source in ("resume", "compact", "startup"):
                        self.assertNotIn("handoff", message(source, 3602))
                    self.assertEqual(limit(scope, "status", 3603)["status"], "due")

    def test_cue_does_not_duplicate_startup_guidance(self):
        s = self.scope
        config = resolve(self.root)
        config.history["session.auto_title"][-1]["value"] = True
        event = dict(hook_event_name="SessionStart", source="startup")
        limit(s, "enable", 10, start=1, hours=1)
        with patch("time.time", return_value=4000):
            self.assertIn("handoff", str(handle(event, config, s)))
            self.assertIsNone(handle(event, config, s))

    def test_phase_guard(self):
        env = dict(os.environ, TMPDIR=str(self.root), CODEX_THREAD_ID="one")
        args = [BIN, "--root", self.root, "validate", "--scope", "project", "--require-session-limit"]
        self.assertEqual(subprocess.run(args, env=env, capture_output=True).returncode, 2)
        limit(replace(self.scope, workspace=str(self.root.resolve())), "enable", 1, start=1)
        self.assertEqual(subprocess.run(args, env=env, capture_output=True).returncode, 2)

    def test_local_metadata_only(self):
        with patch.dict(os.environ, CODEX_THREAD_ID="one", TMPDIR=str(self.root)), \
                patch("reinsly.session_title.connection") as connection:
            request = connection.return_value.__enter__.return_value
            request.return_value = {"thread": dict(id="one", name=None, cwd=str(self.root), createdAt=100)}
            result = run_limit(self.root, self.config, "enable")
            self.assertEqual(result["deadline"], 86500)
            request.assert_called_once_with("thread/read", threadId="one", includeTurns=False)
        result = subprocess.run([BIN, "--root", self.root, "session-limit", "status", "--json"],
                                env=dict(os.environ, CODEX_THREAD_ID="", TMPDIR=str(self.root)), capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"unknown", result.stdout)
