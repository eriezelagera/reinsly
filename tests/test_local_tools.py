import json
import subprocess

from common import BIN, Sandbox
from reinsly.config import ConfigError, resolve
from reinsly.capabilities import Observation
from reinsly.doctor import diagnose
from reinsly.validation import validate_project

UI = '''[tools.local_ui]
mode="preferred"
provider="screen"
operations=["inspect"]
optional_operations=["see"]
'''


class LocalTools(Sandbox):
    def put(self, body):
        f = self.root / ".reinsly/config.toml"
        f.parent.mkdir(exist_ok=True)
        f.write_text("schema_version=1\n" + body)
        return resolve(self.root)

    def report(self, *args):
        result = subprocess.run([BIN, "--root", self.root, "doctor", "--json", *args],
                                capture_output=True)
        report = json.loads(result.stdout)
        if result.returncode == 3:
            self.assertNotIn("checks", report)
            return report
        return next(c for c in report["checks"] if c["name"] == "local_ui")

    def test_local_inventory(self):
        self.put(UI)
        self.assertEqual(self.report()["evidence"], "unknown")
        inv = ("--tool-inventory", "local_ui", "screen", "inspect", "see", "click")
        data = self.report(*inv)
        self.assertEqual(data["optional_operations"], ["see"])
        self.assertEqual(data["source"], "inventory")
        self.assertEqual(data["status"], "DEGRADED")
        self.assertEqual(self.report(*inv[:3], "see")["evidence"], "unknown")
        for bad in [inv+inv, inv[:2]+("other", "inspect"), ("--hooks",)+inv,
                    ("--tool-inventory", "local_x", "screen", "inspect"), inv+("see",)]:
            self.assertEqual(self.report(*bad)["status"], "ERROR")
        self.put(UI.replace("preferred", "disabled"))
        self.assertEqual(self.report()["status"], "SKIPPED")

    def test_required_linter(self):
        config = self.put('policy.required_capabilities=["local_lint"]\n' +
                          UI.replace("local_ui", "local_lint").replace("preferred", "required"))
        for observation, ok in [(Observation("available", ("inspect",)), False),
                                (Observation("operational", ("inspect",), False), False),
                                (Observation("operational", ("other",)), False),
                                (Observation("operational", ("inspect",)), True)]:
            issues = validate_project(config, None, None, observations={"screen": observation})
            self.assertEqual(not issues, ok)

    def test_only_valid_aligned_observations_satisfy_required_routes(self):
        config = self.put(UI.replace("preferred", "required"))

        def check(obs, ready=False):
            observations = {"screen": obs}
            report = diagnose("local_ui", observations, config=config)
            self.assertEqual(report["status"], "READY" if ready else "BLOCKED")
            issues = validate_project(config, None, None, observations=observations)
            self.assertEqual(not issues, ready)

        for aligned in (True, False, None, "false", 0, 1):
            with self.subTest(aligned=aligned):
                check(Observation("operational", ("inspect",), aligned), aligned is True)
        for ops in ("inspect", ["inspect"], {"inspect": True}, (["inspect"],),
                    ("inspect", "inspect"), ("inspect", 1), ("inspect", "bad/name"), 1):
            with self.subTest(ops=ops):
                check(Observation("operational", ops))
        check({"status": "operational"})

    def test_caller_binds_observations_to_workspace_and_task(self):
        config = self.put(UI.replace("preferred", "required"))
        other = self.root / "second"
        (other / ".reinsly").mkdir(parents=True)
        (other / ".reinsly/config.toml").write_text((self.root / ".reinsly/config.toml").read_text())
        observed = (config.root.resolve(), "build")
        for active, task, expected in ((config, "build", True), (config, "review", False),
                                       (resolve(other), "build", False)):
            aligned = observed == (active.root.resolve(), task)
            scoped = {"screen": Observation("operational", ("inspect",), aligned=aligned)}
            self.assertEqual(not validate_project(active, None, None, observations=scoped), expected)

    def test_local_diagnostics_are_isolated_from_context(self):
        self.put('tools.context.provider="context-proxy"\n' + UI.replace("preferred", "required"))
        local = ("--tool-inventory", "local_ui", "screen", "see")
        context = ("--context-tools", "context-proxy", "ctx_index", "ctx_search")
        for other in ((), context):
            with self.subTest(other=other):
                absent = self.report(*other)
                self.assertEqual((absent["status"], absent["source"]), ("BLOCKED", "unknown"))
                self.assertNotIn("lacks", absent["reason"])
                incomplete = self.report(*other, *local)
                self.assertEqual((incomplete["status"], incomplete["source"]), ("BLOCKED", "inventory"))
                self.assertIn("lacks inspect", incomplete["reason"])

    def test_closed_contracts(self):
        for body in [UI.replace("screen", "hooks"), UI.replace("screen", "serena"),
                     UI.replace("screen", "ast-grep"), UI.replace("inspect", "see"),
                     UI.replace("inspect", "/bin/x"), UI + UI.replace("local_ui", "local_x"),
                     'policy.required_capabilities=["local_ui"]\n'+UI,
                     'tools.semantic.provider="screen"\n'+UI]:
            with self.subTest(body=body), self.assertRaises(ConfigError):
                self.put(body)
