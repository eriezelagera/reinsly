import json
import subprocess

from common import BIN, CORE, Sandbox
from reinsly.doctor import diagnose, observe
from reinsly.capabilities import Observation, select
from reinsly.config import resolve


class Health(Sandbox):
    def test_project_with_external_continuity_and_disabled_hooks(self):
        config = self.root / ".reinsly/config.toml"
        config.parent.mkdir()
        config.write_text('schema_version=1\ncontinuity.owner="provider"\n[hooks]\n'
                          'session_start=false\npre_tool_use=false\npost_tool_use=false\n')
        for deep in (False, True):
            cmd = [BIN, "--root", self.root, "doctor", *(["--deep"] if deep else [])]
            result = subprocess.run([*cmd, "--json"], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "DEGRADED")
            checks = {c["name"]: c for c in report["checks"]}
            self.assertEqual(checks["package"]["status"], "READY")
            self.assertEqual(checks["hooks"]["status"], "SKIPPED")
            self.assertEqual(checks["installed"]["evidence"], "unknown")
            self.assertEqual(checks["semantic"]["evidence"], "unknown")
            self.assertEqual(checks["apple_build"]["evidence"], "unknown")
            self.assertEqual(report["blocked"], [])
            self.assertIn("context", report["degraded"])
            self.assertNotIn("hooks", report["degraded"])
        text = subprocess.run([BIN, "--root", self.root, "doctor"], capture_output=True, text=True, timeout=5)
        self.assertIn("No blocking checks", text.stdout)
        self.assertIn("SKIPPED", text.stdout)

    def doctor(self, *args):
        result = subprocess.run([BIN, "--root", self.root, "doctor", "--json", *args],
                                capture_output=True, text=True, timeout=5)
        report = json.loads(result.stdout)
        self.assertEqual(report["schema_version"], 1)
        if result.returncode == 3:
            self.assertEqual(report["status"], "ERROR")
            self.assertTrue(report["reason"])
            self.assertNotIn("checks", report)
            return result.returncode, {}
        return result.returncode, {c["name"]: c for c in report["checks"]}

    def test_supplied_inventory_and_invalid_configuration(self):
        path = self.root / ".reinsly/config.toml"
        path.parent.mkdir()
        path.write_text('schema_version=1\n[tools.context]\nmode="required"\nprovider="local-index"\n'
                        'optional_operations=["ctx_execute","ctx_resume","ctx_stats"]')
        code, rows = self.doctor("--context-tools", "local-index", "ctx_index", "ctx_search",
                                 "ctx_execute", "ctx_batch", "ctx_resume", "ctx_stats", "ctx_purge")
        self.assertEqual(code, 2)
        row = rows["context"]
        self.assertEqual((row["source"], row["evidence"], row["status"]), ("inventory", "available", "BLOCKED"))
        self.assertEqual(row["optional_operations"], ["ctx_execute", "ctx_resume", "ctx_stats"])
        self.assertIn("inventory", row["reason"])
        code, rows = self.doctor("--context-tools", "local-index", "ctx_index")
        self.assertEqual((code, rows["context"]["evidence"]), (2, "unknown"))
        self.assertIn("ctx_search", rows["context"]["reason"])
        self.assertEqual(self.doctor("--context-tools", "different", "ctx_index"), (3, {}))
        self.assertEqual(self.doctor()[1]["context"]["source"], "unknown")
        observed = {"local-index": Observation("operational", ("ctx_index", "ctx_search"))}
        live = diagnose("context", observed, config=resolve(self.root))
        self.assertEqual((live["status"], live["checks"][0]["source"]), ("READY", "operation"))
        observed["local-index"] = Observation("operational", ("ctx_index", "ctx_search"), aligned=False)
        stale = diagnose("context", observed, config=resolve(self.root))
        self.assertEqual(stale["status"], "BLOCKED")
        self.assertNotEqual(stale["checks"][0]["source"], "operation")

    def test_explicitly_disabled_hooks_are_not_delivery_evidence(self):
        path = self.root / ".reinsly/config.toml"
        path.parent.mkdir()
        path.write_text('schema_version=1\n[hooks]\nsession_start=false\npre_tool_use=false\npost_tool_use=false')
        code, rows = self.doctor("--hooks")
        self.assertEqual((code, rows["hooks"]["status"]), (0, "SKIPPED"))
        self.assertIn("disabled", rows["hooks"]["reason"].lower())
        self.assertEqual(diagnose("hooks", {}, config=resolve(self.root))["status"], "SKIPPED")
        report = diagnose("hooks", {"hooks": dict(required=True, registered=True, enabled=True,
                                                   trusted=True, delivered=True)}, config=resolve(self.root))
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["blocked"], ["hooks"])
        self.assertNotEqual(report["checks"][0]["evidence"], "operational")

    def test_installed_identity_is_independent_of_package_validity(self):
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        for observation, status, evidence in [
                ({}, "DEGRADED", "unknown"),
                (dict(installed_version=version), "DEGRADED", "unknown"),
                (dict(installed_version=version, payload_matches=False), "BLOCKED", "invalid"),
                (dict(installed_version="0.0.1", payload_matches=True), "BLOCKED", "invalid"),
                (dict(installed_version=version, payload_matches=True), "READY", "valid")]:
            report = diagnose("all", observation, config=resolve(self.root))
            row = next(c for c in report["checks"] if c["name"] == "installed")
            self.assertEqual((row["status"], row["evidence"]), (status, evidence))

    def test_reported_context_tools_are_not_operational_proof(self):
        result = subprocess.run([BIN, "--root", self.root, "doctor", "--json", "--context-tools",
                                 "context-mode", "ctx_search", "ctx_index", "ctx_batch", "ctx_purge"],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        row = next(c for c in json.loads(result.stdout)["checks"] if c["name"] == "context")
        self.assertEqual(row["evidence"], "available")
        self.assertEqual(row["optional_operations"], ["ctx_batch"])
        self.assertNotIn("ctx_purge", result.stdout)

    def test_passive(self):
        cmd = [BIN, "--root", self.root, "doctor", "--json"]
        one, two = [subprocess.run(cmd, text=True, capture_output=True) for _ in range(2)]
        self.assertEqual(one.stdout, two.stdout)
        self.assertEqual(one.returncode, 1)
        data = json.loads(one.stdout)
        self.assertEqual(data["status"], "DEGRADED")
        self.assertNotIn(str(self.root), one.stdout)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(observe(False)["serena"].status, "unknown")

    def test_evidence(self):
        settings = resolve(self.root)
        for hooks in ({"trusted": False}, {"duplicate": True}, {"changed": True},
                      {"trusted": True, "delivered": False}):
            report = diagnose("hooks", {"hooks": hooks}, config=settings)
            self.assertEqual(report["status"], "DEGRADED")
        required = diagnose("hooks", {"hooks": {"required": True}}, config=settings)
        self.assertEqual(required["status"], "BLOCKED")
        ok = diagnose("hooks", {"hooks": {"registered": True, "enabled": True,
                                           "trusted": True, "delivered": True}}, config=settings)
        self.assertEqual(ok["status"], "READY")
        d = self.root / ".reinsly"
        d.mkdir()
        (d / "config.toml").write_text('schema_version=1\n[tools.semantic]\nmode="required"\nprovider="serena"')
        obs = {"serena": Observation("available")}
        self.assertEqual(diagnose("semantic", obs, config=resolve(self.root))["status"], "BLOCKED")
        obs["serena"] = Observation("operational", ("serena_repl",))
        self.assertEqual(diagnose("semantic", obs, config=resolve(self.root))["status"], "READY")

    def test_stale(self):
        report = diagnose("all", {"installed_version": "0.9.0"}, config=resolve(self.root))
        self.assertEqual(report["status"], "BLOCKED")

    def test_operational_proof(self):
        from unittest.mock import patch
        import subprocess
        def run(command, **kwargs):
            self.assertIn("input", kwargs)
            return subprocess.CompletedProcess(command, 0, "# Alpha\nmatch", "")
        with patch("reinsly.doctor.shutil.which", side_effect=lambda name: "/opt/homebrew/bin/" + name), \
             patch("reinsly.doctor.subprocess.run", side_effect=run):
            result = observe(True)
            for tool in ("rtk", "mdq"):
                self.assertEqual(result[tool], Observation("operational", (tool,)))
                self.assertIsNone(observe(False)[tool].operations)
            self.assertIsNone(result["ast-grep"].operations)

    def test_missing_identity(self):
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        report = diagnose("all", {"installed_version": version}, config=resolve(self.root))
        check = next(c for c in report["checks"] if c["name"] == "installed")
        self.assertEqual(check["status"], "DEGRADED")

    def test_hooks_registration(self):
        from host_probe import hook_evidence
        entries = [{"pluginId": "reinsly@reinsly", "eventName": name, "trustStatus": "untrusted",
                    "enabled": True} for name in ["preToolUse", "postToolUse", "sessionStart", "stop"]]
        data = hook_evidence(entries)
        self.assertFalse(data["trusted"])
        self.assertTrue(data["registered"])
        self.assertFalse(data["duplicate"])
        self.assertTrue(hook_evidence(entries + entries)["duplicate"])


    def test_current_registry_beats_old_success(self):
        for key in ("registered", "enabled"):
            hook = dict(required=True, registered=True, enabled=True, trusted=True, delivered=True)
            hook[key] = False
            report = diagnose("hooks", {"hooks": hook}, config=resolve(self.root))
            self.assertEqual(report["status"], "BLOCKED")

    def test_disabled_provider_not_probed(self):
        from unittest.mock import patch
        file = self.root / ".reinsly/config.toml"
        file.parent.mkdir()
        file.write_text('schema_version=1\ntools.shell.mode="disabled"')
        with patch("reinsly.doctor.shutil.which", return_value=None) as which:
            observe(True, config=resolve(self.root))
            self.assertNotIn("rtk", [c.args[0] for c in which.call_args_list])
        file.write_text('schema_version=1\nharness.exclude=["rtk","ast-grep"]')
        with patch("reinsly.doctor.shutil.which", return_value=None) as which:
            observe(True, config=resolve(self.root))
            which.assert_called_once_with("mdq")


    def test_excluded_primary_keeps_allowed_fallback_discoverable(self):
        from unittest.mock import patch
        file = self.root / ".reinsly/config.toml"
        file.parent.mkdir()
        file.write_text('schema_version=1\nharness.exclude=["serena"]\n'
                        'tools.semantic={mode="preferred",provider="serena",fallback=["ast-grep"]}')
        policy = resolve(self.root)
        with patch("reinsly.doctor.shutil.which", return_value="/usr/local/bin/ast-grep") as which:
            observations = observe(config=policy, scope="semantic")
            which.assert_called_once_with("ast-grep")
        route = select("semantic", policy, observations)
        self.assertEqual((route.provider, route.status), ("ast-grep", "available"))

    def test_deep_check_does_not_execute_fallback(self):
        from unittest.mock import patch
        file = self.root / ".reinsly/config.toml"
        file.parent.mkdir()
        file.write_text('schema_version=1\nharness.exclude=["custom"]\n'
                        'tools.shell={mode="preferred",provider="custom",fallback=["rtk"]}')
        policy = resolve(self.root)
        with patch("reinsly.doctor.shutil.which", return_value="/usr/local/bin/rtk"), \
                patch("reinsly.doctor.subprocess.run") as run:
            observations = observe(True, config=policy, scope="shell")
            run.assert_not_called()
        self.assertEqual(select("shell", policy, observations).provider, "rtk")

    def test_probe_cleanup_warning_preserves_observation(self):
        import io
        from contextlib import redirect_stderr
        from unittest.mock import patch
        stderr = io.StringIO()
        with patch("tempfile.tempdir", str(self.root)), redirect_stderr(stderr), \
                patch("os.rmdir", side_effect=PermissionError), \
                patch("reinsly.doctor.shutil.which", return_value="/opt/homebrew/bin/rtk"), \
                patch("reinsly.doctor.subprocess.run", side_effect=subprocess.TimeoutExpired("probe", 2)):
            result = observe(True, scope="shell")
        self.assertEqual(result["rtk"].status, "unknown")
        self.assertIn("unverified cleanup", stderr.getvalue())
