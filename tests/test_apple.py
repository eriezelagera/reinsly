import json
import re
import shutil

from common import ROOT, APPLE, CORE, Sandbox
from reinsly.config import resolve
from reinsly.validation import validate_package


class Apple(Sandbox):
    def test_instruction_boundaries(self):
        # Check the directive in the skill body, excluding discovery metadata.
        for case, skill, directive in json.loads((ROOT / "tests/fixtures/apple/cases.json").read_text()):
            with self.subTest(case=case):
                text = (APPLE / "skills" / skill / "SKILL.md").read_text()
                body = " ".join(text.partition("\n---\n")[2].split())
                self.assertRegex(body, re.compile(r"(?:^|\. )" + directive + r"\.", re.IGNORECASE))
        self.assertFalse((APPLE / "hooks").exists())

    def test_optional_ui_observation(self):
        text = (APPLE / "references/boundaries.md").read_text()
        example = text.split("```toml\n", 1)[1].split("```", 1)[0]
        config = self.root / ".reinsly/config.toml"
        config.parent.mkdir()
        config.write_text("schema_version=1\n" + example)
        policy = resolve(self.root)
        self.assertEqual(policy.get("tools.local_ui.provider"), "peekaboo")
        self.assertEqual(policy.get("tools.local_ui.mode"), "preferred")
        self.assertEqual(policy.get("tools.local_ui.operations"), ["inspect_ui"])
        self.assertCountEqual(policy.get("tools.local_ui.optional_operations"), ["permissions", "see"])
        self.assertIn("verify the exact app and window, visible host operations and relevant permissions first",
                      " ".join(text.split()))
        for skill in ("debug-apple-runtime", "validate-apple-platforms"):
            self.assertIn("Peekaboo", (APPLE / "skills" / skill / "SKILL.md").read_text())

    def test_optional_extension(self):
        self.assertFalse(validate_package(CORE))
        self.assertFalse(validate_package(APPLE))
        target = shutil.copytree(APPLE, self.root / APPLE.name)
        shutil.rmtree(target / "skills")
        self.assertTrue(validate_package(target))
