import shutil

from common import CORE, Sandbox
from reinsly.validation import validate_package


class Workflows(Sandbox):
    def test_coverage(self):
        self.assertEqual({p.parent.name for p in CORE.glob("skills/*/SKILL.md")},
                         {"plan-implementation","implement-change","investigate-bug","review-code","validate-change","prepare-delivery"})

    def test_metadata_and_links(self):
        copy = shutil.copytree(CORE, self.root / "core")
        path = copy / "skills/review-code/SKILL.md"
        original = path.read_text()
        for invalid in ("", "duplicate", "[dead](absent.md)"):
            path.write_text((copy / "skills/validate-change/SKILL.md").read_text()
                            if invalid == "duplicate" else original + invalid if invalid else "")
            self.assertTrue(validate_package(copy))
