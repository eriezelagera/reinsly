"""Synthetic project baselines and opt-in migration through the real launcher."""
import json
import os
import subprocess
import sys
from unittest.mock import patch

from common import CORE, Sandbox, hook_git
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

    def test_shell_text_recovery_is_exact_and_once_per_provider(self):
        self.configure("hooks.post_tool_use=true")

        def post(command, output):
            return self.event("PostToolUse", tool_input={"command": command}, tool_response=output)

        diagnostic = "zsh:1: command not found: rtk\n"
        for command, output in (
                ("rtk git status", "ok\n"), ("rtk git status", "private\n" + diagnostic),
                ("rtk git status", diagnostic + "private\n"), ("mdq --version", diagnostic),
                ("rtk git status && pwd", diagnostic), ("echo rtk", diagnostic),
                ("rtk git status", {"exit_code": 0, "stdout": diagnostic}),
                ("rtk git status", "Process exited with code 127\n")):
            with self.subTest(command=command, output=output):
                self.assertFalse(post(command, output))
        for command, output in (("rtk git status", diagnostic),
                                ("mdq --version", "bash: line 1: mdq: command not found\n")):
            response = post(command, output)["hookSpecificOutput"]
            self.assertEqual(response["hookEventName"], "PostToolUse")
            self.assertIn("additionalContext", response)
            self.assertNotIn("command not found", response["additionalContext"])
            self.assertFalse(post(command, output))
            self.assertFalse(post(command, {"exit_code": 127}))
        self.configure("hooks.post_tool_use=false")
        self.assertFalse(post("rtk git status", diagnostic))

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

    def test_session_is_passive_and_provider_keeps_continuity(self):
        self.configure('continuity.owner="provider"\ntools.shell={mode="preferred",provider="rtk"}\n'
                       'hooks.session={presence=true,freshness=true,slice=true}')
        start = self.event("SessionStart", source="startup")["hookSpecificOutput"]["additionalContext"]
        for value in ("rtk", "UTC", "slice"):
            self.assertIn(value, start)
        self.assertNotIn("fixture", start)
        self.assertFalse(self.event("SessionStart", source="startup"))
        resume = self.event("SessionStart", source="resume")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("original", resume)
        self.assertNotIn("checkpoint", resume)
        self.assertFalse(self.event("SessionStart", source="clear"))

    def test_harness_filters_advice_without_disabling_guards(self):
        settings = ('hooks.routing.shell=true\nhooks.post_tool_use=true\n'
                    'hooks.session.presence=true\ntools.shell.provider="rtk"\n'
                    'hooks.guards.subagents="block"\n')
        for switch in ('harness.exclude=["rtk"]', "harness.enabled=false"):
            self.configure(settings + switch)
            note = self.event("SessionStart", source="startup")["hookSpecificOutput"]["additionalContext"]
            self.assertNotIn("CLI presence", note)
            self.assertIn("Skip optional" if "false" in switch else "rtk", note)
            self.assertFalse(self.shell("git status"))
            self.assertFalse(self.event("PostToolUse", tool_input={"command": "rtk git status"},
                                        tool_response={"exit_code": 127}))
            denied = self.event(tool="Agent", permission_mode="bypassPermissions")
            self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_guard_modes_and_near_misses(self):
        self.configure('hooks.guards={branches="block",subagents="block",pr_titles="warn"}\n'
                       'hooks.protected_branches=["main"]')
        (self.root / ".git/HEAD").write_text("ref: refs/heads/main\n")
        for cmd in ("git commit -m update", "rtk git push origin HEAD:main",
                    "git push origin --delete main", "git branch -D main"):
            for _ in range(2):
                self.assertEqual(self.shell(cmd)["permissionDecision"], "deny")
        for cmd in ("echo git commit", "git push origin main:topic", "git push origin mainline",
                    "git push --dry-run origin main", "git commit --dry-run"):
            self.assertFalse(self.shell(cmd))
        self.assertFalse(self.event(tool="spawn_agent", permission_mode="default"))
        self.assertEqual(self.event(tool="Agent", permission_mode="bypassPermissions")
                         ["hookSpecificOutput"]["permissionDecision"], "deny")
        pr = "mcp__github_mcp_server__update_pull_request"
        self.assertFalse(self.event(tool=pr, tool_input={"body": "update"}))
        self.assertFalse(self.event(tool=pr, tool_input={"title": "feat: add support"}))
        self.assertIn("additionalContext", self.event(tool=pr, tool_input={"title": "bad"})
                      ["hookSpecificOutput"])
        self.assertFalse(self.event(tool=pr, tool_input={"title": "bad"}))

    def test_extra_shell_forms_do_not_change_schema_one(self):
        self.configure("", 1)
        self.assertFalse(self.shell("git status -sb"))
        self.configure("hooks.routing.shell=true")
        self.assertIn("RTK", self.shell("git status -sb")["additionalContext"])
        self.configure('hooks.routing.shell=true\ntools.shell.fallback=["git"]')
        self.assertFalse(self.shell("git status -sb"))

    def test_tracked_inline_edits_only(self):
        # Fixture setup must work even when the runner's PATH has no usable Git.
        with patch.dict(os.environ, PATH=str(self.root / "empty-bin")):
            hook_git(self.root, "init", "-q")
            (self.root / "unit.py").touch()
            hook_git(self.root, "add", "unit.py")
        self.configure('hooks.guards.tracked_edits="block"')
        self.assertFalse(self.shell("sed -i s/a/b/ untracked.py"))
        self.assertEqual(self.shell("sed -i '' s/a/b/ unit.py")["permissionDecision"], "deny")

    def test_apple_advice_stays_in_selected_routes(self):
        build = "mcp__mobilebuildmcp__build_sim"
        patch = {"input": "*** Begin Patch\n*** Update File: Feature.swift\n*** End Patch"}
        for settings in ('profiles=["apple"]', 'hooks.routing.apple=true',
                         'profiles=["apple"]\nhooks.routing.apple=true\nhooks.pre_tool_use=false'):
            self.configure(settings)
            self.assertFalse(self.event(tool=build))
            self.assertFalse(self.event(tool="apply_patch", tool_input=patch))
        self.configure('profiles=["apple"]\nhooks.routing.apple=true\nenforcement.tool_routing="warn"')
        note = self.event(tool=build)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("destination", note)
        self.assertNotIn("Warning", note)
        self.assertFalse(self.event(tool=build))
        self.assertFalse(self.event(tool="apply_patch", tool_input={"input": "print('File.swift')"}))
        self.assertIn("Swift", self.event(tool="apply_patch", tool_input={"command": patch["input"]})
                      ["hookSpecificOutput"]["additionalContext"])
        self.assertFalse(self.event(tool="apply_patch", tool_input=patch))
        self.configure('profiles=["apple"]\nhooks.routing.apple=true')
        self.assertIn("Swift", self.event(tool="apply_patch", tool_input=patch)
                      ["hookSpecificOutput"]["additionalContext"])
        self.assertIn("MobileBuildMCP", self.shell("xcodebuild test")["additionalContext"])
        self.assertFalse(self.event(tool="mcp__mobilebuildmcp__session_show_defaults"))
