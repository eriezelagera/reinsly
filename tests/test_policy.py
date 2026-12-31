import json
import subprocess

from common import BIN, Sandbox
from reinsly.config import ConfigError, resolve


class Policy(Sandbox):
    def setUp(self):
        super().setUp()
        self.file = self.root / ".reinsly/config.toml"
        self.profiles = self.file.parent / "profiles"
        self.profiles.mkdir(parents=True)

    def put(self, body):
        self.file.write_text("schema_version=1\n" + body)
        return resolve(self.root)

    def cli(self, *args):
        return subprocess.run([BIN, "--root", self.root, *args], capture_output=True, text=True)

    def test_approval_default_and_source(self):
        key = "governance.approval.mode"
        original = self.put("")
        self.assertEqual(original.get(key), "off")
        digests = {original.policy_digest()}
        for mode in (None, "off", "manual", "biometric"):
            config = self.put(f'{key}="{mode}"' if mode else "")
            data = json.loads(self.cli("explain", "--json").stdout)
            self.assertEqual(data["approval_mode"], mode or "off")
            self.assertEqual(data["settings"][key]["source"], "project" if mode else "default")
            digests.add(config.policy_digest())
        self.assertEqual(len(digests), 4)
        for value in ('"required"', "true", "[]"):
            with self.assertRaises(ConfigError):
                self.put(key + "=" + value)
        self.put("")
        with self.assertRaises(ConfigError):
            resolve(self.root, {"governance": {"approval": {"mode": "manual"}}})

    def test_phase_history(self):
        (self.profiles / "base.toml").write_text(
            'governance.levels=["low"]\ngovernance.preflight.low=[]\ngovernance.postflight.low=["tests"]')
        self.put('profiles=["local/base"]\ngovernance.mode="required"\ngovernance.postflight.low=["build"]')
        data = json.loads(self.cli("explain", "--risk", "low", "--json").stdout)
        self.assertEqual(data["requirements"], {"preflight": [], "postflight": ["build"]})
        self.assertEqual(len(data["settings"]["governance.postflight.low"]["history"]), 2)
        self.assertEqual(len(data["policy_digest"]), 64)
        self.assertEqual(self.cli("explain", "--risk", "other").returncode, 3)
        self.assertIn("postflight", self.cli("explain", "--risk", "low").stdout)

    def test_invalid_additions(self):
        for line in ['governance.mode="required"', 'governance.levels=["a","a"]',
                     'governance.mode="warn"', 'governance.preflight.low=["a","a"]',
                     'governance.levels=["x"]\ngovernance.postflight.low=[]',
                     'session.limit_hours=true', 'session.limit_hours=0', 'naming.suffix=" x"',
                     'size.reference=-1', 'size.include=["../outside"]', 'size.exclude=["/test"]',
                     'size.include=[]', 'governance.preflight."x.y"=[]', 'governance.preflight.x={}',
                     'tools.local_a.mode="required"', 'tools.local_a.command="x"']:
            with self.subTest(line=line), self.assertRaises(ConfigError):
                self.put(line)

    def test_project_only(self):
        for setting in ['governance.mode="required"', 'governance.approval.mode="off"', 'session.limit_hours=24',
                        'tools.local_ui.provider="demo"']:
            (self.profiles / "x.toml").write_text(setting)
            with self.assertRaises(ConfigError):
                self.put('profiles=["local/x"]')
        self.put('')
        for value in [{"session": {"limit_hours": 1}}, {"governance": {"mode": "off"}}]:
            with self.assertRaises(ConfigError):
                resolve(self.root, value)

    def test_risk_names_do_not_inherit_tool_field_types(self):
        for risk in ("provider", "mode", "operations", "optional_operations", "fallback"):
            header = f'governance.mode="required"\ngovernance.levels=["{risk}"]\n'
            rows = [f"governance.{phase}.{risk}=" for phase in ("preflight", "postflight")]
            with self.subTest(risk=risk):
                policy = self.put(header + "\n".join(row + '["tests"]' for row in rows))
                self.assertEqual(policy.requirements(risk), {"preflight": ["tests"], "postflight": ["tests"]})
            for index in (0, 1):
                with self.subTest(risk=risk, index=index), self.assertRaises(ConfigError):
                    self.put(header + rows[index] + '"tests"\n' + rows[1-index] + '["tests"]')

    def test_internal_verifier_keys_are_not_project_checks(self):
        header = 'governance.mode="required"\ngovernance.levels=["delta"]\n'
        for reserved in ("delta", "timing"):
            for phase in ("preflight", "postflight"):
                other = "postflight" if phase == "preflight" else "preflight"
                fields = f'governance.{phase}.delta=["{reserved}"]\ngovernance.{other}.delta=[]'
                with self.subTest(key=reserved, phase=phase), self.assertRaises(ConfigError):
                    self.put(header + fields)
            (self.profiles / "team.toml").write_text(f'governance.preflight.delta=["{reserved}"]')
            with self.assertRaises(ConfigError):
                self.put('profiles=["local/team"]\n' + header + 'governance.postflight.delta=[]')
        config = self.put(header + 'governance.preflight.delta=["team_timing"]\n'
                          'governance.postflight.delta=["team_delta"]')
        self.assertEqual(config.requirements("delta")["postflight"], ["team_delta"])

    def test_suffix(self):
        suffix = "👩‍💻"
        self.put(f'naming.suffix="{suffix}"')
        valid = "fix: subject " + suffix
        for value in ["fix: subject", "fix: " + suffix, valid + " " + suffix, valid + " end",
                      valid + "\n", "fix: subject  " + suffix]:
            self.assertEqual(self.cli("check-name", "commit", value).returncode, 2, value)
        self.assertEqual(self.cli("check-name", "branch", "fix/one").returncode, 0)
        self.assertEqual(self.cli("check-name", "pr-title", valid, "--actual", valid+" ").returncode, 2)
        self.assertEqual(self.cli("check-name-pair", "--single-change", valid, valid).returncode, 0)
        self.assertEqual(self.cli("check-name-pair", valid, "fix: other " + suffix).returncode, 0)
        self.assertEqual(self.cli("check-name-pair", valid, "fix: other").returncode, 2)
