import json
import subprocess

from common import BIN, Sandbox


class Explain(Sandbox):
    def test_origins(self):
        d = self.root / ".reinsly"
        d.mkdir()
        (d / "config.toml").write_text("schema_version=1\ncommunication.summary=false")
        nested = self.root / "child"
        nested.mkdir()
        (self.root / ".git").mkdir()
        cmd = [BIN, "explain", "communication.summary"]
        data = json.loads(subprocess.check_output(cmd + ["--json"], cwd=nested))
        item = data["settings"]["communication.summary"]
        self.assertEqual((item["source"], item["value"]), ("project", False))
        human = subprocess.check_output(cmd, cwd=nested, text=True)
        for token in ["default", "true", "false", "project"]:
            self.assertIn(token, human)
        self.assertNotIn(str(self.root), human)
        overrides = json.loads(subprocess.check_output(
            [BIN, "explain", "--json", "--overrides"], cwd=nested))
        self.assertEqual(len(overrides["settings"]), 1)
        (d / "config.toml").write_text('token="secret"')
        bad = subprocess.run(cmd, cwd=nested, capture_output=True, text=True)
        self.assertEqual(bad.returncode, 3)
        self.assertNotIn("secret", bad.stderr)

    def test_cleanup_origin(self):
        folder = self.root / ".reinsly"
        folder.mkdir()
        (folder / "config.toml").write_text('schema_version=1\ncleanup.manual=["simulator"]')
        report = subprocess.check_output([BIN, "--root", self.root, "explain", "--overrides", "--json"])
        self.assertEqual(json.loads(report)["settings"]["cleanup.manual"]["source"], "project")
