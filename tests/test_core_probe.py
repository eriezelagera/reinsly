"""Synthetic host controls. The real CLI probe is opt-in."""
import json
from pathlib import Path
import shutil
import subprocess
import tomllib
from unittest.mock import patch

from common import CORE, Sandbox
import core_probe


class CoreProbe(Sandbox):
    def test_installed_pair_controls_detect_a_missing_or_permissive_checker(self):
        for code in (0, 2, 127):
            response = subprocess.CompletedProcess([], code, "Shared naming syntax passed. Project acceptance unverified.\n", "")
            with self.subTest(code=code), patch("core_probe.sandboxed", return_value=response):
                with self.assertRaisesRegex(RuntimeError, "pair"):
                    core_probe.check_pairs(CORE, self.root, {})

    def test_host_has_no_unsandboxed_fallback(self):
        with patch("core_probe.sys.platform", "other"), patch("core_probe.subprocess.run") as invoke:
            with self.assertRaises(RuntimeError):
                core_probe.sandboxed(["codex"], self.root, {"PATH": ""})
            invoke.assert_not_called()

    def test_invocation_denies_network_and_disables_hooks(self):
        with patch("core_probe.sys.platform", "darwin"), patch("core_probe.Path.is_file", return_value=True), \
                patch("core_probe.shutil.which", return_value="/example/codex"), \
                patch("core_probe.subprocess.run", return_value=subprocess.CompletedProcess([], 0, "ok")) as call:
            core_probe.offline_cli(["debug", "prompt-input", "example"], self.root, {"PATH": ""})
        argv = call.call_args.args[0]
        self.assertEqual(argv[0], "/usr/bin/sandbox-exec")
        self.assertIn("(deny network*)", argv[argv.index("-p") + 1])
        self.assertEqual(argv[-5:], ["--disable", "hooks", "debug", "prompt-input", "example"])

    def test_discovery_requires_exactly_one_copy_and_project_fallback(self):
        skills = sorted(core_probe.descriptions())
        prompt = core_probe.PROMPTS[-1]
        local = " ".join([core_probe.INSTRUCTION, *core_probe.LOCAL_SKILLS, prompt])
        active = local + " " + " ".join(skills)
        self.assertEqual(core_probe.inspect(active, prompt), len(skills))
        self.assertEqual(core_probe.inspect(local, prompt), 0)
        for bad in (active + " " + skills[0], active.replace(skills[0], ""),
                    active.replace(core_probe.INSTRUCTION, ""), active.replace(prompt, ""),
                    active.replace(core_probe.LOCAL_SKILLS[0], ""), active + " reinsly-apple:other:"):
            with self.assertRaises(RuntimeError):
                core_probe.inspect(bad, prompt)

    def test_saved_disable_changes_only_owned_registration(self):
        initial = ('[features]\nhooks = false\n[plugins."other@sample"]\nenabled = true\n'
                   '[plugins."reinsly@reinsly"]\nenabled = true\n')
        result = tomllib.loads(core_probe.disabled_config(initial))
        original = tomllib.loads(initial)
        original["plugins"]["reinsly@reinsly"]["enabled"] = False
        self.assertEqual(result, original)
        with self.assertRaises(RuntimeError):
            core_probe.disabled_config(initial.replace("reinsly@reinsly", "different"))

    def test_scoped_and_broad_local_controls_are_mutually_exclusive(self):
        prompt = core_probe.PROMPTS[-1]
        scoped = " ".join([core_probe.SCOPED, *core_probe.LOCAL_SKILLS, prompt])
        self.assertEqual(core_probe.inspect(scoped, prompt, core_probe.SCOPED), 0)
        for invalid in (scoped + core_probe.INSTRUCTION, scoped.replace(core_probe.SCOPED, ""),
                        scoped + core_probe.PLAN_MARKER, scoped + core_probe.DELIVERY_MARKER):
            with self.assertRaises(RuntimeError):
                core_probe.inspect(invalid, prompt, core_probe.SCOPED)
        self.assertEqual(core_probe.inspect(prompt, prompt, None), 0)
        with self.assertRaises(RuntimeError):
            core_probe.inspect(scoped, prompt, None)

    def test_description_control_requires_the_correct_skill_and_full_text(self):
        descriptions = core_probe.descriptions()
        names = " ".join(descriptions)
        visible = " ".join(f"{name} {text}" for name, text in descriptions.items())
        self.assertEqual(core_probe.visible_descriptions(names, descriptions), 0)
        self.assertEqual(core_probe.visible_descriptions(visible, descriptions), len(descriptions))
        label, text = next(iter(descriptions.items()))
        for invalid in (visible.replace(text, ""), visible.replace(label, "other:"),
                        visible + " " + text, names + " " + text):
            with self.assertRaises(RuntimeError):
                core_probe.visible_descriptions(invalid, descriptions)

    def test_planning_and_delivery_cues_are_distinct(self):
        entries = core_probe.descriptions()
        plan = entries["reinsly:plan-implementation:"].lower()
        delivery = entries["reinsly:prepare-delivery:"].lower()
        for cue in ("implementation plan", "migration plan"):
            self.assertIn(cue, plan)
            self.assertNotIn(cue, delivery)
        for cue in ("commit subject", "pr title"):
            self.assertIn(cue, delivery)
            self.assertNotIn(cue, plan)
        for text in (plan, delivery):
            self.assertIn("project", text)
            self.assertIn("whether to release", text)

    def test_offline_sequence_and_cleanup(self):
        calls = []
        installed = None
        fixtures = {}

        def fake(cmd, cwd, env):
            nonlocal installed
            home = Path(env["CODEX_HOME"])
            self.assertTrue(home.is_relative_to(self.root.resolve()))
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertFalse((home / "auth.json").exists())
            config = home / "config.toml"
            settings = tomllib.loads(config.read_text())
            self.assertIs(settings["features"]["hooks"], False)
            action = cmd[:2]
            if cmd[:3] == ["plugin", "marketplace", "add"]:
                market = Path(cmd[3])
                self.assertFalse((market / "plugins/reinsly-apple").exists())
                calls.append("market")
            elif action == ["plugin", "add"]:
                self.assertEqual(cmd[2], "reinsly@reinsly")
                installed = home / "plugins/cache/reinsly/reinsly/test"
                shutil.copytree(CORE, installed, ignore=shutil.ignore_patterns("__pycache__"))
                with config.open("a") as output:
                    output.write('\n[plugins."reinsly@reinsly"]\nenabled = true\n')
                calls.append("install")
                return json.dumps(dict(installedPath=str(installed),
                                       version=json.loads((CORE / "plugin.json").read_text())["version"]))
            elif action == ["debug", "prompt-input"]:
                self.assertIn(cmd[-1], core_probe.PROMPTS)
                active = installed and settings["plugins"]["reinsly@reinsly"]["enabled"]
                local = cwd / ".agents/skills"
                instruction = (cwd / "AGENTS.md").read_text().strip() if local.exists() else ""
                entries = {}
                if local.exists():
                    fixtures[instruction] = core_probe.identity(local)
                    entries.update(core_probe.LOCAL_DESCRIPTIONS)
                if active:
                    entries.update(core_probe.descriptions())
                # Simulate a host ignoring the per-command switch.
                show = cmd[2:4] == ["--disable", "omit_skill_descriptions"]
                return " ".join([instruction, *(f"{k} {v}" if show else k for k, v in entries.items()), cmd[-1]])
            elif action == ["plugin", "remove"]:
                shutil.rmtree(installed)
                installed = None
                calls.append("remove")
            elif cmd[:3] == ["plugin", "marketplace", "remove"]:
                calls.append("cleanup")
            else:
                self.fail("Unexpected host call")
            return "{}"

        with patch("core_probe.offline_cli", side_effect=fake), patch("core_probe.standalone_health", return_value={}):
            report = core_probe.probe(self.root)
        self.assertEqual(calls, ["market", "install", "remove", "cleanup"])
        core = len(core_probe.descriptions())
        local = len(core_probe.LOCAL_SKILLS)
        self.assertEqual(report["discovery"], dict(baseline=0, enabled=core, override=core,
                                                   saved_disabled=0, restored=core, removed=0))
        self.assertEqual(report["routing"], "unverified")
        self.assertEqual(set(fixtures), {core_probe.INSTRUCTION, core_probe.SCOPED})
        self.assertEqual(fixtures[core_probe.INSTRUCTION], fixtures[core_probe.SCOPED])
        self.assertEqual(len(fixtures[core_probe.SCOPED]), 2)
        for case, count in {"core": core, "broad": core + local, "scoped": core + local,
                            "disabled_broad": local, "disabled_scoped": local}.items():
            self.assertEqual(report["descriptions"][case], {"default": 0, "requested": count})
        self.assertFalse(list(self.root.iterdir()))

    def test_doctor_error_without_checks_is_not_an_inventory(self):
        body = json.dumps(dict(status="ERROR", reason="private"))
        with patch("core_probe.sandboxed", return_value=subprocess.CompletedProcess([], 3, body)):
            with self.assertRaisesRegex(RuntimeError, "^Doctor configuration error$"):
                core_probe.standalone_health(self.root, self.root, {})

    def test_blocked_doctor_cannot_pass_with_optional_gaps(self):
        body = json.dumps(dict(status="BLOCKED", blocked=["context"], degraded=["installed"], checks=[]))
        with patch("core_probe.sandboxed", return_value=subprocess.CompletedProcess([], 2, body)):
            with self.assertRaisesRegex(RuntimeError, "Unexpected standalone"):
                core_probe.standalone_health(self.root, self.root, {})

    def test_failure_cleans_its_own_files_only(self):
        neighbor = self.root / "neighbor"
        neighbor.write_text("keep")
        with patch("core_probe.offline_cli", side_effect=RuntimeError("host unavailable")):
            with self.assertRaises(RuntimeError):
                core_probe.probe(self.root)
        self.assertEqual(list(self.root.iterdir()), [neighbor])
