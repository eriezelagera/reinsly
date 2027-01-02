import json
import shutil
import subprocess

from common import APPLE, BIN, CORE, ROOT, Sandbox
from host_probe import stage_marketplace


class Packages(Sandbox):
    def test_launcher_isolated(self):
        (self.root / "reinsly.py").write_text("raise Exception('unsafe import')")
        for source in (CORE, APPLE):
            target = shutil.copytree(source, self.root / source.name)
            for command in ([str(BIN), "--root", str(target)],):
                subprocess.run(command + ["validate", "--scope", "package"],
                               cwd=self.root, check=True, capture_output=True)
        self.assertEqual(json.loads((CORE / "plugin.json").read_text())["version"],
                         subprocess.check_output([self.root / CORE.name / "bin/reinsly", "--version"],
                                                 cwd=self.root, text=True).strip())

    def test_catalog(self):
        from reinsly.validation import validate_package
        self.assertEqual(validate_package(ROOT), [])
        config = ".agents/plugins/marketplace.json"
        stage_marketplace(ROOT, self.root)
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
        stage_marketplace(ROOT, self.root)
        file = self.root / "plugins/reinsly/plugin.json"
        meta = json.loads(file.read_text())
        alternate = str(int(meta["version"].split(".")[0]) + 1) + ".0.0"
        for field, value in [("version", alternate), ("skills", "./bad")]:
            file.write_text(json.dumps({**meta, field: value}))
            self.assertTrue(validate_package(self.root))

    def test_shared_owners_and_adapter_drift(self):
        from reinsly.validation import validate_package
        for source in (CORE, APPLE):
            copy = shutil.copytree(source, self.root / source.name)
            skill = next(copy.glob("skills/*/SKILL.md"))
            original = skill.read_text()
            for replacement in ("", "`references/boundaries.md`" * 2):
                skill.write_text(original.replace("`references/boundaries.md`", replacement))
                self.assertTrue(validate_package(copy))
            skill.write_text(original)
        adapter = self.root / CORE.name / "adapters/context-mode.toml"
        adapter.write_text(adapter.read_text().replace("ctx_execute", "ctx_index"))
        self.assertTrue(validate_package(self.root / CORE.name))

    def test_broken_runtime(self):
        from reinsly.validation import validate_package
        copy = shutil.copytree(CORE, self.root / "copy")
        for name in ["bin/reinsly", "profiles/default.toml", "adapters/serena.toml",
                     "skills/implement-change", "reinsly/state.py", "reinsly/governance.py",
                     "reinsly/repository.py", "reinsly/size.py", "reinsly/session_limit.py",
                     "reinsly/scratch.py"]:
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


    def test_development_pair_and_required_helpers(self):
        from reinsly.validation import validate_package
        for source, helpers in [(CORE, ("reinsly/cleanup.py", "reinsly/resources.py", "reinsly/ledger.py",
                                       "helpers/reinsly-flow/helper.py", "helpers/reinsly-review/helper.py",
                                       "helpers/reinsly-flow/README.md", "helpers/reinsly-review/README.md")),
                                (APPLE, ("resources.py", "references/resource-lifecycle.md"))]:
            self.assertEqual(json.loads((source / "plugin.json").read_text())["version"], "0.1.0")
            copy = shutil.copytree(source, self.root / source.name)
            for name in helpers:
                (copy / name).unlink()
                self.assertTrue(validate_package(copy))
                shutil.copy2(source / name, copy / name)
            self.assertFalse(validate_package(copy))
