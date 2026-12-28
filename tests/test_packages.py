import json
import shutil
import subprocess

from common import APPLE, BIN, CORE, ROOT, Sandbox


class Packages(Sandbox):
    def test_launcher_isolated(self):
        (self.root / "reinsly.py").write_text("raise Exception('unsafe import')")
        for source in (CORE, APPLE):
            target = shutil.copytree(source, self.root / source.name)
            for command in ([str(BIN), "--root", str(target)],):
                subprocess.run(command + ["validate", "--scope", "package"],
                               cwd=self.root, check=True, capture_output=True)
        self.assertIn("1.0.0", subprocess.check_output(
            [self.root / CORE.name / "bin/reinsly", "--version"], cwd=self.root, text=True))

    def test_catalog(self):
        from reinsly.validation import validate_package
        self.assertEqual(validate_package(ROOT), [])
        config = ".agents/plugins/marketplace.json"
        shutil.copytree(ROOT / ".agents", self.root / ".agents")
        shutil.copytree(ROOT / "plugins", self.root / "plugins")
        file = self.root / config
        original = json.loads(file.read_text())
        for wrong in ("../escape", "./plugins/Reinsly", "./plugins/missing"):
            item = json.loads(json.dumps(original))
            item["plugins"][0]["source"]["path"] = wrong
            file.write_text(json.dumps(item))
            self.assertTrue(validate_package(self.root))
        original["plugins"].append(original["plugins"][0])
        file.write_text(json.dumps(original))
        self.assertTrue(validate_package(self.root))

    def test_mismatch_and_missing_resource(self):
        from reinsly.validation import validate_package
        shutil.copytree(ROOT / ".agents", self.root / ".agents")
        shutil.copytree(ROOT / "plugins", self.root / "plugins")
        file = self.root / "plugins/reinsly/plugin.json"
        meta = json.loads(file.read_text())
        for field, value in [("version", "1.1.0"), ("skills", "./bad")]:
            file.write_text(json.dumps({**meta, field: value}))
            self.assertTrue(validate_package(self.root))

    def test_broken_runtime(self):
        from reinsly.validation import validate_package
        copy = shutil.copytree(CORE, self.root / "copy")
        for name in ["bin/reinsly", "profiles/default.toml", "adapters/serena.toml",
                     "skills/implement-change", "reinsly/state.py"]:
            backup = self.root / "item"
            (copy / name).rename(backup)
            with self.subTest(name=name):
                self.assertTrue(validate_package(copy))
            backup.rename(copy / name)
        file = copy / "hooks/hooks.json"
        file.write_text(file.read_text().replace("hook_entry.py", "missing.py"))
        self.assertTrue(validate_package(copy))
        apple = shutil.copytree(APPLE, self.root / "apple")
        file = apple / "plugin.json"
        meta = json.loads(file.read_text())
        meta["extensions"] = {"com.openai": {"hooks":"./other.json"}}
        file.write_text(json.dumps(meta))
        self.assertTrue(validate_package(apple))

