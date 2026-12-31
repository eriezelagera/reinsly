"""Synthetic project baselines and opt-in migration through the real launcher."""
import json
import subprocess
import sys

from common import CORE, Sandbox
from reinsly.config import ConfigError, resolve
from reinsly.explain import explain


class SharedHooks(Sandbox):
    def setUp(self):
        super().setUp()
        (self.root / ".git").mkdir()
        (self.root / ".reinsly").mkdir()
        self.file = self.root / ".reinsly/config.toml"

    def configure(self, settings="", version=2):
        self.file.write_text(f"schema_version={version}\n" + settings)
        return resolve(self.root)

    def event(self, kind="PreToolUse", tool="Bash", **payload):
        data = dict(hook_event_name=kind, tool_name=tool, session_id="fixture",
                    cwd=str(self.root), **payload)
        run = subprocess.run([sys.executable, "-ISB", CORE / "reinsly/hook_entry.py"],
                             cwd=self.root, input=json.dumps(data), text=True,
                             capture_output=True, check=True, timeout=2,
                             env={"TMPDIR": str(self.root)})
        self.assertEqual(run.stderr, "")
        return json.loads(run.stdout) if run.stdout else {}

    def shell(self, command):
        return self.event(tool_input={"command": command}).get("hookSpecificOutput", {})

    def test_existing_consumers_remain_silent(self):
        for directory in (".git/records", ".agents/local"):
            self.configure(f'profiles=["apple"]\ncontinuity.owner="provider"\n'
                           f'continuity.checkpoint_dir="{directory}"\nsession.auto_title=false\n'
                           '[hooks]\nsession_start=false\npre_tool_use=false\n'
                           'post_tool_use=false\nstop=false', 1)
            for source in ("startup", "fork", "clear", "compact", "resume"):
                self.assertFalse(self.event("SessionStart", source=source))
            self.assertFalse(self.shell("git status"))
            self.assertFalse(self.event("PostToolUse", tool_input={"command": "rtk git status"},
                                        tool_response={"exit_code": 127}))
            self.assertFalse(self.event("Stop"))

    def test_route_cutover_and_event_veto(self):
        self.configure("", 1)
        self.assertIn("RTK", self.shell("git status")["additionalContext"])
        self.configure()
        self.assertFalse(self.shell("git status"))
        enabled = "hooks.routing.shell=true\n"
        self.configure(enabled)
        self.assertIn("RTK", self.shell("git status")["additionalContext"])
        self.assertFalse(self.shell("git status"))
        policy = self.configure(enabled + "hooks.pre_tool_use=false")
        self.assertFalse(self.shell("git status"))
        report = explain(policy)
        self.assertEqual(report["schema_version"], 2)
        self.assertEqual(report["settings"]["hooks.routing.shell"]["effective"], False)

    def test_closed_schema(self):
        for version, setting in [(1, "hooks.routing.logs=true"), (1, "hooks.stop=true"),
                                 (2, "hooks.routing.logs=1"), (2, "hooks.routing.unknown=true"),
                                 (3, "")]:
            with self.subTest(setting=setting), self.assertRaises(ConfigError):
                self.configure(setting, version)
