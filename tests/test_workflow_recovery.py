"""Exercise the exact command shapes through the packaged entry point."""
import json
import os
import subprocess

from common import CORE, Sandbox


class Recovery(Sandbox):
    def setUp(self):
        super().setUp()
        self.home = self.root / "project"
        self.home.mkdir()
        self.log = self.home / "service.log"
        self.log.write_text("ok\n" * 35000 + "ERROR retry\n")
        self.settings = self.home / ".reinsly/config.toml"
        self.settings.parent.mkdir()
        self.registry = json.loads((CORE / "hooks/hooks.json").read_text())["hooks"]

    def invoke(self, command=None, source=None, session="fixture", *, timeout=None):
        kind = "SessionStart" if source else "PreToolUse"
        event = dict(hook_event_name=kind, cwd=str(self.home), session_id=session)
        if source:
            event["source"] = source
        else:
            event.update(tool_name="Bash", tool_input={"command": command})
        handler = self.registry[kind][0]["hooks"][0]
        result = subprocess.run(["/bin/sh", "-c", handler["command"]], cwd=self.home,
                                input=json.dumps(event), timeout=handler["timeout"] if timeout is None else timeout,
                                text=True, check=True, capture_output=True,
                                env=dict(os.environ, PLUGIN_ROOT=str(CORE), TMPDIR=str(self.root)))
        self.assertFalse(result.stderr)
        if not result.stdout:
            return ""
        output = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(set(output), {"hookEventName", "additionalContext"})
        return output["additionalContext"]

    def test_early_guidance_and_no_repeated_nudges(self):
        msg = self.invoke("pwd && rg --files -g 'service.log' -g 'README.md'")
        self.assertIn("whole", msg)
        self.assertIn("rg", msg)
        self.assertNotIn("service.log", msg)
        self.assertFalse(self.invoke("cat service.log"))
        self.assertFalse(self.invoke("head -40 service.log"))

    def test_harness_filters_log_methods_without_losing_safety_guidance(self):
        for session, setting, compare, rg in (
                ("off", "enabled=false", False, False),
                ("neither", 'exclude=["rg","compare-log-errors"]', False, False),
                ("compare", 'exclude=["rg"]', True, False),
                ("count", 'exclude=["compare-log-errors"]', False, True)):
            with self.subTest(setting=setting):
                self.settings.write_text('schema_version=1\ntools.semantic.fallback=["rg"]\nharness.' + setting)
                hint = self.invoke("cat service.log", session=session)
                self.assertIn("whole log", hint)
                self.assertIn("redact", hint)
                self.assertEqual("compare-log-errors" in hint, compare)
                self.assertEqual("rg -c" in hint, rg)
                if session == "off":
                    self.assertNotIn("context tools", hint)

    def test_discovery_warns_before_a_combined_read(self):
        discovery = "pwd && rg --files -g service.log -g earlier.md"
        combined = "cat earlier.md service.log SKILL.md"
        hint = self.invoke(discovery)
        self.assertIn("separately", hint)
        self.assertIn("Never cat the log", hint)
        self.assertLess(hint.index("separately"), hint.index("rg -c"))
        self.assertIn("whole log", hint)
        self.assertIn("reinsly compare-log-errors", hint)
        self.assertIn("redact", hint)
        self.assertFalse(self.invoke(combined))
        self.assertFalse(self.invoke("rg -c ERROR service.log"))
        self.assertEqual(self.invoke(combined, session="fresh"), hint)
        for name in ("earlier.md", "service.log", "SKILL.md"):
            self.assertNotIn(name, hint)

    def test_sampling_and_whole_reads(self):
        for i, command in enumerate(["cat service.log", "cat notes.md && cat service.log",
                                     "sed -n '1,240p' service.log; cat notes.md",
                                     "head -n 80 service.log", "rtk cat ./service.log",
                                     "tail -10 service.log", "cat 'service.log'"]):
            with self.subTest(command=command):
                self.assertIn("whole", self.invoke(command, session=str(i)))

    def test_context_suggestion_respects_disabled_routing(self):
        self.assertIn("approved context", self.invoke("cat service.log"))
        self.settings.write_text('schema_version=1\ntools.context.mode="disabled"')
        hint = self.invoke("cat service.log", session="local")
        self.assertIn("whole", hint)
        self.assertNotIn("context", hint)

    def test_login_shell_wrappers(self):
        self.assertIn("whole", self.invoke("/bin/zsh -lc 'cat service.log'"))
        self.assertFalse(self.invoke("/bin/sh -c 'rg ERROR service.log'", session="other"))
        self.assertFalse(self.invoke("echo -lc 'cat service.log'", session="other"))

    def test_discovery_and_covered_search_do_not_conflict(self):
        self.assertFalse(self.invoke("rg --files -g service.log && rg -c ERROR service.log"))
        self.assertFalse(self.invoke("cat service.log | head -20 && rg -c ERROR service.log"))

    def test_no_guidance_for_ambiguous_or_targeted_reads(self):
        (self.home / "tiny.log").write_text("ok")
        (self.root / "external.log").write_bytes(self.log.read_bytes())
        (self.home / "linked.log").symlink_to(self.root / "external.log")
        for command in ["rg -n ERROR service.log", "rg -c ERROR service.log | head",
                        "cat tiny.log", "echo 'cat service.log'", "cat missing.log",
                        "cat ../external.log", "cat linked.log", "cat $FILE.log",
                        "cat service.log | rg ERROR", "cd other && cat service.log",
                        "rg --files -g '*.log'", "cat 'service.log"]:
            with self.subTest(command=command):
                self.assertFalse(self.invoke(command))
        self.settings.write_text("schema_version=1\nhooks.pre_tool_use=false")
        self.assertFalse(self.invoke("cat service.log"))

    def test_startup_guidance_once_and_cleanup(self):
        cache = self.root / f"reinsly-{os.getuid()}"
        note = self.invoke(source="startup")
        self.assertIn("reuse suitable approved helpers", note)
        self.assertIn("privately test and reuse one script", note)
        self.assertIn("checkpoint", self.invoke(source="fork"))
        current, = cache.glob("*.json")
        expired = cache / ("0" * 64 + ".json")
        expired.write_text(json.dumps(dict(json.loads(current.read_text()), time=0)))
        expired.chmod(0o600)
        self.assertFalse(self.invoke(source="startup"))
        self.assertFalse(expired.exists())
        self.assertTrue(current.exists())
        self.assertFalse(self.invoke(source="fork"))

    def test_startup_respects_first_run_project_settings(self):
        self.settings.write_text('schema_version=1\npolicy.required_capabilities=["shell"]\nsession.auto_title=true\n'
                                 'tools.shell.mode="required"\ntools.shell.provider="rtk"')
        note = self.invoke(source="startup")
        self.assertIn("shell", note)
        self.assertIn("session-title", note)
        self.assertFalse(self.invoke(source="startup"))

    def test_concurrent_startup_claims(self):
        from concurrent.futures import ThreadPoolExecutor

        def start(session):
            # Allow for scheduling nine interpreters. Serial tests use the host deadline.
            return self.invoke(source="startup", session=session, timeout=5)

        sessions = [f"fresh-{i}" for i in range(9)]
        with ThreadPoolExecutor(max_workers=len(sessions)) as pool:
            notes = list(pool.map(start, sessions))
            self.assertTrue(all("Reinsly skill" in note for note in notes))
            repeated = list(pool.map(start, ["shared"] * len(sessions)))
            self.assertEqual(sum(bool(note) for note in repeated), 1)

    def test_harness_on_startup_and_restoration(self):
        for source in ("startup", "fork", "resume", "compact"):
            self.settings.write_text('schema_version=1\nharness.exclude=["rtk","inspect_batch"]')
            note = self.invoke(source=source)
            self.assertIn("skills.list then skills.read", note)
            self.assertIn("Never search plugin caches", note)
            self.assertIn("rtk, inspect_batch", note)
            self.assertFalse(self.invoke(source=source))
            self.settings.write_text("schema_version=1\nharness.enabled=false")
            note = self.invoke(source=source)
            self.assertIn("Do not run or draft optional helper scripts", note)
            self.assertNotIn("privately test and reuse", note)
            self.assertIn("even documented read-only diagnostics", note)
            self.assertIn("Keep required checks", note)
            self.assertIn("Never search plugin caches", note)
            self.assertIn("without RTK, MDQ or Serena", note)
            self.assertNotIn("reuse suitable", note)
        names = [f"helper_{i}" for i in range(50)]
        self.settings.write_text("schema_version=1\nharness.exclude=" + json.dumps(names))
        note = self.invoke(source="startup")
        self.assertIn("harness.exclude", note)
        self.assertNotIn("helper_0", note)

    def test_fork_and_delegation(self):
        self.assertIn("Reinsly skill", self.invoke(source="startup"))
        msg = self.invoke(source="fork")
        self.assertIn("checkpoint", msg)
        self.assertIn("read-only", msg)
        self.assertNotIn("fixture", msg)
        self.assertFalse(self.invoke(source="clear"))
        self.settings.write_text('schema_version=1\ncontinuity.owner="reinsly"')
        self.assertIn("checkpoint", self.invoke(source="resume"))
        for owner in ("none", "provider"):
            self.settings.write_text(f'schema_version=1\ncontinuity.owner="{owner}"')
            self.assertNotIn("checkpoint", self.invoke(source="fork"))
            self.assertNotIn("checkpoint", self.invoke(source="resume"))

    def test_oversized_input_valid_but_no_guidance(self):
        self.assertFalse(self.invoke("cat service.log " + ("a" * 150000)))
