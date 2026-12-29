import json
import shutil

from common import ROOT, APPLE, CORE, Sandbox
from reinsly.validation import validate_package


class Apple(Sandbox):
    def test_instructions(self):
        for case, skill, term in json.loads((ROOT / "tests/fixtures/apple/cases.json").read_text()):
            with self.subTest(case=case):
                text = (APPLE / "skills" / skill / "SKILL.md").read_text()
                self.assertIn(term, text)
        self.assertFalse((APPLE / "hooks").exists())

    def test_optional_ui_observation(self):
        text = (APPLE / "references/boundaries.md").read_text()
        for name in ("Peekaboo", "inspect_ui", "local_ui", "exact app", "permission"):
            self.assertIn(name, text)
        for skill in ("debug-apple-runtime", "validate-apple-platforms"):
            self.assertIn("Peekaboo", (APPLE / "skills" / skill / "SKILL.md").read_text())

    def test_optional_extension(self):
        self.assertFalse(validate_package(CORE))
        self.assertFalse(validate_package(APPLE))
        target = shutil.copytree(APPLE, self.root / APPLE.name)
        shutil.rmtree(target / "skills")
        self.assertTrue(validate_package(target))
