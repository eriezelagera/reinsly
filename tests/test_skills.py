import shutil
import subprocess

from common import BIN, CORE, ROOT, Sandbox
from reinsly.validation import validate_package


class Workflows(Sandbox):
    def test_shared_pair_syntax_and_explicit_single_change(self):
        subject = "fix: preserve edits"
        other = "fix: preserve edits during rollback"

        def check(commit, title, *options):
            return subprocess.run([BIN, "check-name-pair", commit, title, *options],
                                  cwd=self.root, text=True, capture_output=True, timeout=5)

        for commit, title in [(subject, subject), (subject, other)]:
            result = check(commit, title)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Project acceptance unverified", result.stdout)
        self.assertEqual(check(subject, subject, "--single-change").returncode, 0)
        self.assertEqual(check(subject, other, "--single-change").returncode, 2)
        for commit, title in [(subject, "Preserve edits"), ("", subject), (subject, subject + " "),
                              ("Invalid", "Invalid"), (subject, "fix: preserve\nedits")]:
            result = check(commit, title)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("preserve edits", result.stdout)
        invalid = check("Bad", "Bad").stdout
        self.assertIn("commit", invalid)
        self.assertIn("pr-title", invalid)

    def test_shared_syntax_cannot_approve_a_project_suffix(self):
        suffix = " [sample]"
        subject = "fix: preserve edits"
        accepted = subject + suffix
        for kind in ("commit", "pr-title"):
            for title, saved, shared_ok, project_ok in [
                    (subject, subject, True, False),
                    (accepted + suffix, accepted + suffix, True, False),
                    (accepted + " later", accepted + " later", True, False),
                    (accepted, accepted, True, True),
                    (accepted, subject, False, False)]:
                result = subprocess.run([BIN, "check-name", kind, title, "--actual", saved],
                                        cwd=self.root, text=True, capture_output=True, timeout=5)
                self.assertEqual(result.returncode == 0, shared_ok)
                if shared_ok:
                    self.assertIn("Shared", result.stdout)
                    self.assertIn("project acceptance unverified", result.stdout.lower())
                project_accepts = title == saved and title.endswith(suffix) and title.count(suffix) == 1
                self.assertEqual(project_accepts, project_ok)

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
        delivery = CORE / "skills/prepare-delivery/SKILL.md"
        for path in (ROOT / "AGENTS.md", CORE / "skills/implement-change/SKILL.md", delivery):
            self.assertIn("references/git-naming.md", path.read_text())
        self.assertEqual(delivery.read_text().count("](../../bin/reinsly)"), 1)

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
