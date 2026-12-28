import json
import os
import shutil
import subprocess

from common import CORE, ROOT, Sandbox
from reinsly.config import resolve
from reinsly.hooks import handle
from reinsly.state import Scope
from reinsly.validation import validate_package


class Events(Sandbox):
    def setUp(self):
        super().setUp()
        self.events = json.loads((ROOT / "tests/fixtures/hooks/events.json").read_text())
        (self.root / "huge.md").write_text("x" * 100000)
        (self.root / ".reinsly").mkdir()
        (self.root / ".reinsly/config.toml").write_text(
            'schema_version=1\ncontinuity.owner="reinsly"\n')
        self.config = resolve(self.root)
        self.scope = Scope(str(self.root), "fixture", "rev", "policy", self.root)

    def test_once(self):
        for event in self.events:
            result = handle(event, self.config, self.scope)
            self.assertIn("additionalContext", result["hookSpecificOutput"])
            self.assertNotIn("decision", result)
            self.assertFalse(handle(event, self.config, self.scope))

    def test_silent(self):
        for event in [{}, {"hook_event_name": "Stop"}, {**self.events[0], "source":"clear"},
                      {**self.events[1], "tool_input":{"command":"cat huge.md | head"}},
                      {**self.events[2], "tool_response": {"exit_code": 1}},
                      {**self.events[2], "tool_response": {"code": "compiler_error"}}]:
            self.assertFalse(handle(event, self.config, self.scope))
        self.assertIsNone(handle(self.events[0], resolve(self.root.parent), self.scope))
        self.assertIsNone(handle(self.events[2], self.config, None))

    def test_command_and_registration(self):
        hook = CORE / "hooks/hooks.json"
        registry = json.loads(hook.read_text())["hooks"]
        self.assertEqual(set(registry), {e["hook_event_name"] for e in self.events})
        for event in self.events:
            command = registry[event["hook_event_name"]][0]["hooks"][0]["command"]
            payload = json.dumps(dict(event, session_id="example", cwd=str(self.root)))
            env = dict(os.environ, PLUGIN_ROOT=str(CORE), TMPDIR=str(self.root))
            for data in (payload, "{bad", "null"):
                run = subprocess.run(["/bin/sh", "-c", command], input=data, env=env,
                                     text=True, capture_output=True, timeout=2, cwd=self.root)
                self.assertEqual(run.returncode, 0, run.stderr)
                if data == payload:
                    self.assertIn("additionalContext", run.stdout)
                else:
                    self.assertFalse(run.stdout.strip())
        folder = shutil.copytree(CORE, self.root / "copy")
        registry["SessionStart"] *= 2
        (folder / "hooks/hooks.json").write_text(json.dumps({"hooks":registry}))
        self.assertTrue(validate_package(folder))

    def test_opt_out_and_denial(self):
        file = self.root / ".reinsly/config.toml"
        file.write_text('schema_version=1\nhooks.pre_tool_use=false')
        self.assertIsNone(handle(self.events[1], resolve(self.root), self.scope))
        file.write_text('schema_version=1\nenforcement.tool_routing="block"\n'
                        'tools.apple_build.mode="required"\ntools.apple_build.provider="mobilebuildmcp"')
        event = dict(self.events[1], tool_input={"command": "xcodebuild test"})
        self.assertEqual(handle(event, resolve(self.root), self.scope)["hookSpecificOutput"]["permissionDecision"], "deny")
        event["tool_input"]["command"] = "echo xcodebuild test"
        self.assertIsNone(handle(event, resolve(self.root), self.scope))

    def test_recovery_invalidates_suppression(self):
        error = self.events[2]
        self.assertTrue(handle(error, self.config, self.scope))
        success = dict(error, tool_response={"isError": False})
        self.assertFalse(handle(success, self.config, self.scope))
        self.assertTrue(handle(error, self.config, self.scope))


    def test_only_one_concurrent_diagnosis(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from reinsly.doctor import diagnose
        with patch("reinsly.doctor.diagnose", wraps=diagnose) as probe:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: handle(self.events[2], self.config, self.scope), range(8)))
            self.assertEqual(probe.call_count, 1)
            self.assertEqual(sum(map(bool, results)), 1)


    def test_revision_and_version(self):
        from reinsly.hooks import dispatch
        from unittest.mock import patch
        head = self.root / ".git/HEAD"
        head.parent.mkdir()
        head.write_text("ref: refs/heads/main")
        event = dict(self.events[0], cwd=str(self.root), session_id="trial")
        with patch("reinsly.hooks.tempfile.gettempdir", return_value=str(self.root)):
            self.assertTrue(dispatch(event))
            self.assertFalse(dispatch(event))
            head.write_text("ref: refs/heads/new")
            self.assertTrue(dispatch(event))
            with patch("reinsly.hooks.package_version", return_value="2.0.0"):
                self.assertTrue(dispatch(event))
            head.unlink()
            head.parent.rmdir()
            head.parent.write_text("gitdir: ../outside")
            self.assertIsNone(dispatch(event))

