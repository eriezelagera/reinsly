import json
import subprocess

from common import BIN, CORE, Sandbox
from reinsly.doctor import diagnose, observe
from reinsly.capabilities import Observation
from reinsly.config import resolve


class Health(Sandbox):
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
        obs["serena"] = Observation("operational")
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
            self.assertEqual(result["mdq"].status, "operational")

    def test_missing_identity(self):
        version = json.loads((CORE / "plugin.json").read_text())["version"]
        report = diagnose("all", {"installed_version": version}, config=resolve(self.root))
        check = next(c for c in report["checks"] if c["name"] == "installed")
        self.assertEqual(check["status"], "DEGRADED")

    def test_hooks_registration(self):
        from host_probe import hook_evidence
        entries = [{"pluginId": "reinsly@reinsly", "eventName": name, "trustStatus": "untrusted",
                    "enabled": True} for name in ["preToolUse", "postToolUse", "sessionStart"]]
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

