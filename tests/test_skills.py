import shutil
import subprocess

from common import BIN, CORE, ROOT, Sandbox
from reinsly.validation import validate_package


class Workflows(Sandbox):
    def test_delivery_names(self):
        def check(kind, value, *extra):
            return subprocess.run([BIN, "check-name", kind, value, *extra],
                                  cwd=self.root, capture_output=True).returncode

        for name in ("feat/shared-governance", "fix/issue-42", "hotfix/startup",
                     "chore/refresh-fixtures", "release/v2"):
            self.assertEqual(check("branch", name), 0)
        for name in ("main", "feat/", "feat/Bad_Name", "fix/a--b", "feat/a/b", "feat/name-"):
            self.assertNotEqual(check("branch", name), 0)
        for kind in ("commit", "pr-title"):
            for title in ("feat: add initial support", "fix(cli): preserve output", "refactor(api)!: rename field"):
                self.assertEqual(check(kind, title, "--actual", title), 0)
                self.assertNotEqual(check(kind, title, "--actual", title + " "), 0)
            for bad in ("Initial commit", "Fix: case", "fix(Scope): case", "fix: ", "fix:  padded",
                        "fix: trailing ", "fix: line\nbreak", "fix: hidden\u200b"):
                self.assertNotEqual(check(kind, bad), 0)

    def test_naming_reference(self):
        guide = CORE / "references/git-naming.md"
        self.assertTrue(guide.is_file())
        for path in (ROOT / "AGENTS.md", CORE / "skills/implement-change/SKILL.md",
                     CORE / "skills/prepare-delivery/SKILL.md"):
            self.assertIn("references/git-naming.md", path.read_text())

    def test_coverage(self):
        self.assertEqual({p.parent.name for p in CORE.glob("skills/*/SKILL.md")},
                         {"plan-implementation", "implement-change", "investigate-bug",
                          "review-code", "validate-change", "prepare-delivery",
                          "compare-log-errors", "resume-project-work"})

    def test_metadata_and_links(self):
        copy = shutil.copytree(CORE, self.root / "core")
        path = copy / "skills/review-code/SKILL.md"
        original = path.read_text()
        for invalid in ("", "duplicate", "[dead](absent.md)"):
            path.write_text((copy / "skills/validate-change/SKILL.md").read_text()
                            if invalid == "duplicate" else original + invalid if invalid else "")
            self.assertTrue(validate_package(copy))
