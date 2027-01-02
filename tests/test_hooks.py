import json
import os
import shutil
import subprocess
import sys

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

    def test_routing_levels_and_repeat_suppression(self):
        (self.root / "unit.py").touch()
        settings = self.root / ".reinsly/config.toml"
        for level in ("guide", "warn", "block"):
            settings.write_text(f'schema_version=1\nenforcement.tool_routing="{level}"\n'
                                'tools.semantic={mode="required",provider="serena"}\n'
                                'tools.markdown={mode="required",provider="mdq"}\n'
                                'tools.shell={mode="required",provider="rtk"}\n')
            policy = resolve(self.root)
            scope = Scope(str(self.root), level, "rev", "policy", self.root)
            start = dict(self.events[0], source="startup")
            self.assertEqual(str(handle(start, policy, scope)).count("Reinsly skill"), 1)
            self.assertFalse(handle(start, policy, scope))
            for cmd, provider in [("rtk proxy rg -n '^def parse' unit.py", "Serena"),
                                  ("rg '^## Setup' huge.md", "MDQ"), ("git status", "RTK")]:
                with self.subTest(level=level, command=cmd):
                    event = dict(self.events[1], tool_input={"command": cmd})
                    results = [(handle(event, policy, scope) or {}).get("hookSpecificOutput", {})
                               for _ in range(3)]
                    self.assertIn(provider, str(results[0]))
                    if level == "block":
                        self.assertTrue(all(r.get("permissionDecision") == "deny" for r in results))
                    else:
                        self.assertNotIn("permissionDecision", results[0])
                        self.assertEqual(bool(results[1]), level == "warn")
                        if level == "warn":
                            self.assertIn("Repeated", results[1]["additionalContext"])
                        self.assertFalse(results[2])

    def test_routing_respects_project_and_ambiguous_reads(self):
        (self.root / "unit.py").touch()
        def observe(config, cmd):
            (self.root / ".reinsly/config.toml").write_text(
                'schema_version=1\nenforcement.tool_routing="block"\n' + config)
            event = dict(self.events[1], tool_input={"command": cmd})
            return handle(event, resolve(self.root), self.scope)

        required = 'tools.semantic={mode="required",provider="serena"}'
        direct = "rg '^def parse' unit.py"
        fallback = required[:-1] + ',fallback=["text-search"]}'
        for config in ['tools.semantic.mode="disabled"', required.replace("serena", "other"),
                       fallback.replace("required", "preferred")]:
            self.assertIsNone(observe(config, direct))
        self.assertEqual(observe(fallback, direct)["hookSpecificOutput"]["permissionDecision"], "deny")
        for cmd in ("rtk git status", "rg 'parse' unit.py", "rg '^def parse' ../unit.py",
                    "rg '^def parse' unit.py | head", "mdq '# Setup' huge.md", "git status && pwd"):
            self.assertIsNone(observe(required, cmd))
        advice = observe(required, "rtk proxy sed -n '12,18p' unit.py")
        self.assertIn("Serena", advice["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("permissionDecision", advice["hookSpecificOutput"])
        other = fallback.replace("required", "preferred").replace("text-search", "ast-grep")
        self.assertIn("Serena", observe(other, direct)["hookSpecificOutput"]["additionalContext"])

    def test_silent(self):
        for event in [{}, {"hook_event_name": "Stop"}, {**self.events[0], "source":"clear"},
                      {**self.events[1], "tool_input":{"command":"cat huge.md | head"}},
                      {**self.events[2], "tool_response": {"exit_code": 1}},
                      {**self.events[2], "tool_response": {"code": "compiler_error"}}]:
            self.assertFalse(handle(event, self.config, self.scope))
        self.assertNotIn("checkpoint", str(handle(self.events[0], resolve(self.root.parent), self.scope)))
        self.assertIsNone(handle(self.events[2], self.config, None))

    def test_command_and_registration(self):
        hook = CORE / "hooks/hooks.json"
        registry = json.loads(hook.read_text())["hooks"]
        self.assertEqual(set(registry), {e["hook_event_name"] for e in self.events} | {"Stop"})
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

    def test_idle_command_avoids_heavy_imports(self):
        entry = CORE / "reinsly/hook_entry.py"
        config = self.root / ".reinsly/config.toml"
        config.write_text("schema_version=1\nhooks.session_start=false")
        for kind in ("PreToolUse", "PostToolUse", "SessionStart"):
            event = dict(hook_event_name=kind, cwd=str(self.root), session_id="idle",
                         source="startup", tool_name="Bash", tool_input={"command": "rtk git status"},
                         tool_response={"exit_code": 0})
            result = subprocess.run(["python3", "-ISB", "-X", "importtime", entry],
                                    input=json.dumps(event), text=True, capture_output=True, check=True)
            loaded = {line.split("|")[-1].strip() for line in result.stderr.splitlines()}
            with self.subTest(kind=kind):
                self.assertFalse(result.stdout)
                self.assertNotIn("reinsly.state", loaded)
                self.assertNotIn("json", loaded)
                self.assertNotIn("pathlib", loaded)

    def test_plain_startup_is_a_strict_json_subset(self):
        from reinsly.hook_entry import plain_startup
        event = dict(hook_event_name="SessionStart", cwd="/a b", session_id=" idle ",
                     tool_response={"exit_code": 0}, tool_input={"command": "a ,:{} b"})
        message = json.dumps(event).encode()
        self.assertEqual(plain_startup(message), event)
        for i in range(len(message)):
            for token in (b"", b'"', b":", b" ", b",", b"}", b"\t"):
                data = message[:i] + token + message[i+1:]
                parsed = plain_startup(data)
                if parsed is not None:
                    self.assertEqual(parsed, json.loads(data))
        for data in [message + b"!", message.replace(b"0", b"00"), message + b" " * 4096,
                     message.replace(b"idle", br"\u0069dle"), message.decode().encode("utf-16"),
                     message[:-1] + b', "hook_event_name":"PreToolUse"}',
                     json.dumps(dict(event, hook_event_name="PreToolUse", source="SessionStart")).encode()]:
            self.assertIsNone(plain_startup(data))

    def test_opt_out_requires_complete_policy(self):
        import io
        from unittest.mock import patch
        from reinsly.config import ConfigError, resolve_project
        from reinsly.hook_entry import main
        event = dict(hook_event_name="SessionStart", source="startup", cwd=str(self.root), session_id="idle")
        for extra in ['profiles=["strict"]', 'session.auto_title=true', 'hooks.stop=true',
                      'hooks.extra=true', 'continuity.owner="bad"', '[continuity]', 'unknown=true']:
            (self.root / ".reinsly/config.toml").write_text(
                'schema_version=1\nhooks.session_start=false\n' + extra)
            with self.subTest(extra=extra), patch("sys.stdin") as stdin, patch("sys.path", sys.path.copy()), \
                    patch("reinsly.config.resolve_project", wraps=resolve_project) as full:
                stdin.buffer = io.BytesIO(json.dumps(event).encode())
                if extra.startswith(("profiles", "session")):
                    main()
                else:
                    with self.assertRaises(ConfigError):
                        main()
                full.assert_called_once()

    def test_invalid_session_does_not_read_project_settings(self):
        import io
        from unittest.mock import patch
        from reinsly.hook_entry import main
        event = dict(hook_event_name="SessionStart", source="startup", cwd=str(self.root), session_id=123)
        with patch("sys.stdin") as stdin, patch("sys.path", sys.path.copy()), \
                patch("reinsly.profiles.project_settings") as read:
            stdin.buffer = io.BytesIO(json.dumps(event).encode())
            main()
            read.assert_not_called()

    def test_hard_link_cannot_authorize_opt_out(self):
        import io
        from unittest.mock import patch
        from reinsly.config import ConfigError
        from reinsly.hook_entry import main
        config = self.root / ".reinsly/config.toml"
        config.write_text("schema_version=1\nhooks.session_start=false")
        (self.root / "alias").hardlink_to(config)
        event = dict(hook_event_name="SessionStart", source="startup", cwd=str(self.root), session_id="idle")
        with patch("sys.stdin") as stdin, patch("sys.path", sys.path.copy()), \
                patch("reinsly.profiles.simple_opt_out") as shortcut:
            stdin.buffer = io.BytesIO(json.dumps(event).encode())
            with self.assertRaises(ConfigError):
                main()
            shortcut.assert_not_called()

    def test_shortcut_verifies_policy_binding_before_return(self):
        import io
        from unittest.mock import patch
        from reinsly.config import ConfigError
        from reinsly.hook_entry import main
        from reinsly.profiles import simple_opt_out
        config = self.root / ".reinsly/config.toml"
        config.write_text("schema_version=1\nhooks.session_start=false")
        event = dict(hook_event_name="SessionStart", source="startup", cwd=str(self.root), session_id="idle")

        def replace(project):
            self.assertTrue(simple_opt_out(project))
            config.rename(config.with_name("old"))
            config.write_text("schema_version=1\nhooks.session_start=true")
            return True

        with patch("sys.stdin") as stdin, patch("sys.path", sys.path.copy()), \
                patch("reinsly.profiles.simple_opt_out", replace), self.assertRaises(ConfigError):
            stdin.buffer = io.BytesIO(json.dumps(event).encode())
            main()

    def test_searchable_directories_preserve_cli_and_hook_policy(self):
        from common import BIN
        project = self.root / "project"
        folder = project / ".reinsly"
        profiles = folder / "profiles"
        profiles.mkdir(parents=True)
        (folder / "config.toml").write_text('schema_version=1\nprofiles=["local/test"]')
        (profiles / "test.toml").write_text(
            'enforcement.tool_routing="block"\ntools.apple_build.mode="required"\n'
            'tools.apple_build.provider="mobilebuildmcp"')
        event = dict(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "xcodebuild test"},
                     cwd=str(project), session_id="search")
        command = json.loads((CORE / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        try:
            for path in (profiles, folder, project):
                path.chmod(0o100)
            cli = subprocess.run([BIN, "--root", project, "explain", "enforcement.tool_routing"],
                                 capture_output=True, text=True, timeout=5)
            hook = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(event), text=True,
                                  env=dict(os.environ, PLUGIN_ROOT=str(CORE), TMPDIR=str(self.root)),
                                  cwd=project, capture_output=True, timeout=5, check=True)
            with self.subTest(path="cli"):
                self.assertEqual(cli.returncode, 0)
                self.assertIn("block", cli.stdout)
            with self.subTest(path="hook"):
                self.assertTrue(hook.stdout)
                self.assertEqual(json.loads(hook.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        finally:
            for path in (project, folder, profiles):
                path.chmod(0o700)

    def test_legacy_newlines_preserve_cli_and_hook_policy(self):
        from common import BIN
        config = self.root / ".reinsly/config.toml"
        policy = ('schema_version=1\nenforcement.tool_routing="block"\n'
                  'tools.apple_build.mode="required"\ntools.apple_build.provider="mobilebuildmcp"\n')
        event = dict(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "xcodebuild test"},
                     cwd=str(self.root), session_id="legacy")
        command = json.loads((CORE / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        for newline in ("\r", "\r\n", "\n"):
            config.write_bytes(policy.replace("\n", newline).encode())
            with self.subTest(newline=newline, path="cli"):
                cli = subprocess.run([BIN, "--root", self.root, "explain", "enforcement.tool_routing"],
                                     capture_output=True, text=True, timeout=5)
                self.assertEqual(cli.returncode, 0)
                self.assertIn("block", cli.stdout)
            with self.subTest(newline=newline, path="hook"):
                hook = subprocess.run(["/bin/sh", "-c", command], input=json.dumps(event), text=True,
                                      env=dict(os.environ, PLUGIN_ROOT=str(CORE), TMPDIR=str(self.root)),
                                      cwd=self.root, capture_output=True, timeout=5, check=True)
                self.assertTrue(hook.stdout)
                self.assertEqual(json.loads(hook.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_command_preserves_denial_and_recovery(self):
        (self.root / ".reinsly/config.toml").write_text(
            'schema_version=1\nenforcement.tool_routing="block"\n'
            'tools.semantic={mode="required",provider="serena"}\n'
            'tools.markdown={mode="required",provider="mdq"}\n'
            'tools.shell={mode="required",provider="rtk"}\n'
            'tools.apple_build.mode="required"\ntools.apple_build.provider="mobilebuildmcp"')

        def invoke(event, encoding="utf-8", escape=False):
            message = json.dumps(dict(event, cwd=str(self.root), session_id="commands"))
            if escape:
                message = message.replace("xcodebuild", r"\u0078codebuild")
            result = subprocess.run(["python3", "-ISB", CORE / "reinsly/hook_entry.py"],
                                    env=dict(os.environ, TMPDIR=str(self.root)),
                                    input=message.encode(encoding), capture_output=True, check=True)
            self.assertFalse(result.stderr)
            return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout else {}

        build = dict(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "xcodebuild test"})
        self.assertEqual(invoke(dict(build, source="SessionStart"))["permissionDecision"], "deny")
        (self.root / "unit.py").touch()
        for command in ("rg '^def parse' unit.py", "rtk rg -n '^## Setup' huge.md", "git status", "cat huge.md"):
            self.assertEqual(invoke(dict(build, tool_input={"command": command})).get("permissionDecision"), "deny")
        for encoding, escape in [("utf-8", False), ("utf-8", True), ("utf-16", False), ("utf-32", False)]:
            self.assertEqual(invoke(build, encoding, escape)["permissionDecision"], "deny")
        error = self.events[2]
        self.assertIn("additionalContext", invoke(error))
        self.assertFalse(invoke(error))
        self.assertFalse(invoke(dict(error, tool_response={"isError": False})))
        self.assertIn("additionalContext", invoke(error))
        failure = dict(hook_event_name="PostToolUse", tool_name="Bash",
                       tool_input={"command": "rtk git status"}, tool_response={"exit_code": 127},
                       other={"exit_code": 0})
        self.assertIn("additionalContext", invoke(failure))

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
        with patch("reinsly.hooks.cache_base", return_value=self.root):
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

