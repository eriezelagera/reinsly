import shutil
import subprocess

from common import BIN, CORE, ROOT, Sandbox
from reinsly.validation import validate_name, validate_name_pair, validate_package


class Workflows(Sandbox):
    def test_naming_cli(self):
        def check(code, *args):
            result = subprocess.run([BIN, *args], cwd=self.root, text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, code, result.stderr)
            if code == 0:
                self.assertIn("Shared", result.stdout)
                self.assertIn("Project acceptance unverified", result.stdout)
            return result.stdout

        subject = "fix: preserve edits"
        check(0, "check-name", "branch", "fix/issue-42")
        check(0, "check-name", "commit", subject, "--actual", subject)
        check(2, "check-name", "pr-title", subject, "--actual", subject + " ")
        pair = ("check-name-pair", subject, subject + " later")
        check(0, *pair)
        check(2, *pair, "--single-change")
        invalid = check(2, "check-name-pair", "Bad", subject + " ")
        self.assertIn("commit", invalid)
        self.assertIn("pr-title", invalid)
        self.assertNotIn("preserve edits", invalid)

    def test_pair_syntax(self):
        subject = "fix: preserve edits"
        self.assertFalse(validate_name_pair(subject, subject))
        self.assertFalse(validate_name_pair(subject, subject, single_change=True))
        for commit, title in [(subject, "Preserve edits"), ("", subject), (subject, subject + " "),
                              ("Invalid", "Invalid"), (subject, "fix: preserve\nedits")]:
            with self.subTest(commit=commit, title=title):
                issues = validate_name_pair(commit, title)
                self.assertTrue(issues)
                self.assertNotIn("preserve edits", "\n".join(issues))

    def test_shared_syntax_cannot_approve_a_project_suffix(self):
        suffix = "[sample]"
        subject = "fix: preserve edits"
        accepted = f"{subject} {suffix}"
        for kind in ("commit", "pr-title"):
            for title, saved, shared_ok, project_ok in [
                    (subject, subject, True, False),
                    (accepted + " " + suffix, accepted + " " + suffix, True, False),
                    (accepted + " later", accepted + " later", True, False),
                    (accepted, accepted, True, True),
                    (accepted, subject, False, False)]:
                with self.subTest(kind=kind, title=title, saved=saved):
                    self.assertEqual(not validate_name(kind, title, saved), shared_ok)
                    self.assertEqual(not validate_name(kind, title, saved, suffix=suffix), project_ok)

    def test_delivery_names(self):
        for name in ("feat/shared-governance", "fix/issue-42", "hotfix/startup",
                     "chore/refresh-fixtures", "release/v2"):
            self.assertFalse(validate_name("branch", name), name)
        for name in ("main", "feat/", "feat/Bad_Name", "fix/a--b", "feat/a/b", "feat/name-"):
            self.assertTrue(validate_name("branch", name), name)
        for kind in ("commit", "pr-title"):
            for title in ("feat: add initial support", "fix(cli): preserve output", "refactor(api)!: rename field"):
                self.assertFalse(validate_name(kind, title, title), (kind, title))
                self.assertTrue(validate_name(kind, title, title + " "), (kind, title))
            for bad in ("Initial commit", "Fix: case", "fix(Scope): case", "fix: ", "fix:  padded",
                        "fix: trailing ", "fix: line\nbreak", "fix: hidden\u200b"):
                self.assertTrue(validate_name(kind, bad), (kind, bad))

    def test_naming_reference(self):
        guide = CORE / "references/git-naming.md"
        self.assertTrue(guide.is_file())
        delivery = CORE / "skills/prepare-delivery/SKILL.md"
        for path in (ROOT / "AGENTS.md", CORE / "skills/implement-change/SKILL.md", delivery):
            self.assertIn("references/git-naming.md", path.read_text())
        self.assertEqual(delivery.read_text().count("`bin/reinsly`"), 1)

    def test_coverage(self):
        self.assertEqual({p.parent.name for p in CORE.glob("skills/*/SKILL.md")},
                         {"plan-implementation", "implement-change", "investigate-bug",
                          "review-code", "validate-change", "prepare-delivery",
                          "compare-log-errors", "resume-project-work", "persist-helper"})

    def test_decline_convention_matches_across_plugins(self):
        for package in (CORE, ROOT / "plugins/reinsly-apple"):
            with self.subTest(package=package.name):
                section = (package / "references/boundaries.md").read_text().split(
                    "## Reusable helpers", 1)[1].split("\n## ", 1)[0]
                self.assertIn(".private/reinsly-declined.txt", section)
                self.assertIn("mktemp -d", section)
        for guide in ("skills/persist-helper/SKILL.md", "references/persisted-helpers.md"):
            self.assertIn("reinsly-declined.txt", (CORE / guide).read_text())
        example = (ROOT / "docs/adoption.md").read_text().split("\n> ", 1)[1].split("\n\n", 1)[0]
        self.assertIn("reinsly-declined.txt", example)
        self.assertIn("mktemp -d", example)

    def test_helper_inventory_is_exact(self):
        copy = shutil.copytree(CORE, self.root / "core")
        self.assertFalse(validate_package(copy))
        extra = copy / "skills/extra"
        extra.mkdir()
        self.assertTrue(validate_package(copy))
        extra.rmdir()
        helper = copy / "skills/persist-helper"
        (helper / "SKILL.md").write_text("invalid")
        self.assertTrue(validate_package(copy))
        helper.rename(copy / "missing")
        self.assertTrue(validate_package(copy))

    def test_metadata_and_links(self):
        copy = shutil.copytree(CORE, self.root / "core")
        path = copy / "skills/review-code/SKILL.md"
        original = path.read_text()
        for invalid in ("", "duplicate", "[dead](absent.md)", "[outside](../../references/boundaries.md)",
                        "`references/missing.md`", "`references/../plugin.json`"):
            path.write_text((copy / "skills/validate-change/SKILL.md").read_text()
                            if invalid == "duplicate" else original + invalid if invalid else "")
            self.assertTrue(validate_package(copy))
