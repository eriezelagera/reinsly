import json
import subprocess

from common import BIN, Sandbox


class Evidence(Sandbox):
    def test_candidate(self):
        d = self.root / ".reinsly"
        d.mkdir()
        (d / "config.toml").write_text('schema_version=1\nprofiles=["strict"]')
        cmd = [BIN, "--root", self.root, "validate", "--scope", "project"]
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        file = self.root / "proof.json"
        for candidate, status, expected in (("old", "pass", 2), ("current", "failed", 2),
                                           ("current", "pass", 0)):
            file.write_text(json.dumps(dict(schema_version=1, candidate=candidate, status=status)))
            run = subprocess.run(cmd + ["--evidence", file, "--candidate", "current"], capture_output=True)
            self.assertEqual(run.returncode, expected, run.stderr)

    def test_unavailable_required_route_and_missing_extension(self):
        file = self.root / ".reinsly/config.toml"
        file.parent.mkdir()
        file.write_text('schema_version=1\n[tools.semantic]\nmode="required"\nprovider="missing"')
        run = subprocess.run([BIN, "--root", self.root, "validate", "--scope", "project"], capture_output=True)
        self.assertEqual(run.returncode, 2)
        file.write_text('schema_version=1\nprofiles=["apple"]')
        health = subprocess.run([BIN, "--root", self.root, "doctor", "--json"], capture_output=True)
        self.assertIn("apple_extension", [c["name"] for c in json.loads(health.stdout)["checks"]])

    def test_missing_root_fails_closed(self):
        run = subprocess.run([BIN, "--root", self.root / "absent", "validate", "--scope", "project"],
                             capture_output=True)
        self.assertNotEqual(run.returncode, 0)


    def test_required_observation(self):
        from reinsly.capabilities import Observation
        from reinsly.validation import validate_project
        from reinsly.config import resolve
        file = self.root / ".reinsly/config.toml"
        file.parent.mkdir()
        file.write_text('schema_version=1\n[tools.shell]\nmode="required"\nprovider="rtk"')
        config = resolve(self.root)
        for status, expected in (("operational", []), ("available", ["Required capability unverified: shell"])):
            observed = {"rtk": Observation(status)}
            self.assertEqual(validate_project(config, None, None, observations=observed), expected)

