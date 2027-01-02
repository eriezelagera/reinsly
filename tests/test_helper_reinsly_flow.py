import json
import subprocess
import sys

from common import CORE, Sandbox, hook_git

FLOW = CORE / "helpers/reinsly-flow/helper.py"


class Flow(Sandbox):
    def setUp(self):
        super().setUp()
        hook_git(self.root, "init", "-q")
        self.gate = self.root / "tools/checks.py"
        self.gate.parent.mkdir()
        self.gate.write_text(
            "import sys, json\nfrom pathlib import Path\n"
            "Path('called').write_text(json.dumps(sys.argv[1:]))\n"
            "sys.exit(0 if sys.argv[1] == 'verify' else 7)\n")

    def invoke(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-IB", FLOW, *args], cwd=cwd or self.root,
                              capture_output=True, timeout=10)

    def test_project_owns_phases_arguments_and_status(self):
        args = ["verify", "--", "two words", "; touch unexpected", "--target", "api"]
        self.assertEqual(self.invoke("tools/checks.py", *args).returncode, 0)
        self.assertEqual(json.loads((self.root / "called").read_text()), args)
        self.assertFalse((self.root / "unexpected").exists())
        self.assertEqual(self.invoke("tools/checks.py", "release").returncode, 7)
        self.assertFalse((self.gate.parent / "__pycache__").exists())

    def test_no_implicit_execution(self):
        (self.root / "alias.py").symlink_to(self.gate)
        self.assertEqual(self.invoke("--help").returncode, 0)
        for args in [(), ("tools/checks.py",), ("alias.py", "run"), ("absent.py", "run"),
                     ("tools/../tools/checks.py", "run"), (str(self.gate), "run")]:
            self.assertEqual(self.invoke(*args).returncode, 2)
        self.assertFalse((self.root / "called").exists())

    def test_project_switch_before_execution(self):
        config = self.root / ".reinsly/config.toml"
        config.parent.mkdir()
        for setting in ('exclude=["reinsly-flow"]', "enabled=false", 'enabled="invalid"'):
            config.write_text("schema_version=1\nharness." + setting)
            self.assertEqual(self.invoke("tools/checks.py", "verify").returncode, 2)
            self.assertEqual(self.invoke("checks.py", "verify", cwd=self.gate.parent).returncode, 2)
            self.assertFalse((self.root / "called").exists())
            self.assertFalse((self.gate.parent / "called").exists())
        config.write_text('schema_version=2\nharness.exclude=["reinsly-review"]')
        self.assertEqual(self.invoke("tools/checks.py", "verify").returncode, 0)
