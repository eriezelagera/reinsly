import json
import os
import shutil
import subprocess
from unittest.mock import patch

from common import Sandbox, BIN, nested_fixture
from reinsly.config import resolve
from reinsly.repository import git
from reinsly.size import count


class Size(Sandbox):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, "-c", "user.name=Example",
                                        "-c", "user.email=test@example.invalid",
                                        "-c", "commit.gpgsign=false", *args])

    def prepare(self, fmt="sha1"):
        self.git("init", "-q", "--object-format=" + fmt)
        self.src = self.root / "src"
        self.src.mkdir()
        folder = self.root / ".reinsly"
        folder.mkdir()
        (folder / "config.toml").write_text(
            'schema_version=1\n[size]\nreference=500\ninclude=["src/**"]\nexclude=["src/gen/**"]')
        (self.root / ".gitignore").write_text("*.tmp\n")
        self.original = self.src / "before"
        self.original.write_text("one\ntwo\n")
        self.commit()
        self.base = self.git("rev-parse", "HEAD").decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def report(self, *args, code=0):
        r = subprocess.run([BIN, "--root", self.root, "change-size", "--json",
                            "--base", self.base, *args], capture_output=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return json.loads(r.stdout)

    def test_threshold_and_exclusions(self):
        self.prepare()
        (self.src / "gen").mkdir()
        (self.src / "gen/out").write_text("x")
        (self.src / "skip.tmp").write_text("x")
        (self.root / "doc").write_text("x")
        for count in (499, 500, 501):
            (self.src / "odd\t\nname").write_text("x\n" * count)
            self.assertEqual(self.report()["total"], count)
        self.assertEqual(self.report("--head", "HEAD")["total"], 0)

    def test_mixed_changes_and_frozen_commits(self):
        self.prepare("sha256")
        self.original.write_text("x\n" * 6)
        self.git("add", ".")
        self.original.write_text("one\nthree")
        (self.src / "new").write_text("extra\n")
        before = self.git("ls-files", "--stage")
        report = self.report()
        self.assertEqual((report["added"], report["deleted"]), (2, 1))
        self.assertEqual(before, self.git("ls-files", "--stage"))
        self.commit()
        self.assertEqual(self.report("--head", "HEAD")["total"], 3)

    def test_moves_inside_and_across_scope(self):
        self.prepare()
        dest = self.src / "moved"
        self.original.rename(dest)
        self.assertEqual(self.report()["total"], 0)
        self.commit()
        self.assertEqual(self.report("--head", "HEAD")["total"], 0)
        dest.rename(self.root / "elsewhere")
        self.commit()
        self.assertEqual(self.report()["deleted"], 2)
        self.assertEqual(self.report("--head", "HEAD")["total"], 2)

    def test_hidden_edit_sha1(self):
        self.check_hidden("sha1", "--assume-unchanged")

    def test_hidden_edit_sha256(self):
        self.check_hidden("sha256", "--skip-worktree")

    def check_hidden(self, fmt, hint):
        self.prepare(fmt)
        self.assertEqual(self.report()["total"], 0)
        self.git("update-index", hint, "src/before")
        self.original.write_text("replacement\n")
        (self.src / "extra").write_text("visible\n")
        index = self.root / ".git/index"
        before = index.read_bytes()
        result = self.report(code=2)
        self.assertEqual((result["status"], result["uncounted"], result["total"]),
                         ("PARTIAL", 1, 1))
        self.assertEqual(self.report("--head", "HEAD")["status"], "COMPLETE")
        self.assertEqual(index.read_bytes(), before)

    def test_sparse_checkout_and_excluded_hints(self):
        self.prepare()
        self.git("update-index", "--assume-unchanged", ".gitignore")
        self.assertEqual(self.report()["status"], "COMPLETE")
        self.git("sparse-checkout", "set", "--cone", "--sparse-index", ".reinsly")
        self.assertFalse(self.original.exists())
        self.assertEqual(self.report(code=2)["uncounted"], 1)
        self.assertEqual(self.report("--head", "HEAD")["total"], 0)

    def test_metadata_clean_edit_never_returns_complete_zero(self):
        self.prepare()
        self.git("config", "--local", "core.trustctime", "false")
        path = self.src / "module"
        path.write_bytes(b"old text\n")
        stamp = 1_500_000_000
        os.utime(path, (stamp, stamp))
        self.commit()
        self.base = self.git("rev-parse", "HEAD").decode().strip()
        self.assertEqual(self.report()["total"], 0)
        path.write_bytes(b"new text\n")
        os.utime(path, (stamp, stamp))
        # Git's ability to see this edit depends on filesystem timestamp resolution.
        result = count(resolve(self.root), self.base)
        self.assertIn((result["status"], result["added"], result["deleted"], result["uncounted"]),
                      [("COMPLETE", 1, 1, 0), ("PARTIAL", 0, 0, 1)])
        self.assertEqual(self.report("--head", "HEAD")["total"], 0)

        def stale_diff(root, *args):
            return b"" if args[0] == "diff" else git(root, *args)

        with patch("reinsly.size.git", side_effect=stale_diff):
            result = count(resolve(self.root), self.base)
        self.assertEqual((result["status"], result["uncounted"]), ("PARTIAL", 1))

    def test_untracked_nested_repository_under_narrow_glob(self):
        self.prepare()
        (self.root / ".reinsly/config.toml").write_text(
            'schema_version=1\n[size]\ninclude=["src/**/*.py"]\nexclude=["src/gen/**"]')
        for name in ("gen", "lib"):
            nested = self.src / name
            nested.mkdir()
            self.git("-C", str(nested), "init", "-q")
            (nested / "code.py").write_text("content\n")
            if name == "gen":
                self.assertEqual(self.report()["status"], "COMPLETE")
        report = self.report(code=2)
        self.assertEqual((report["status"], report["uncounted"]), ("PARTIAL", 1))

    def test_redirected_worktree_cannot_report_zero(self):
        self.prepare()
        copy = shutil.copytree(self.root, self.root / "substitute",
                               ignore=shutil.ignore_patterns(".git", "substitute"))
        self.original.write_text("changed\n")
        self.git("config", "--local", "core.worktree", str(copy))
        self.assertEqual(self.report(code=2)["status"], "BLOCKED")
        self.assertEqual(self.report("--head", "HEAD", code=2)["status"], "BLOCKED")

    def test_populated_absent_and_removed_gitlinks(self):
        self.prepare()
        nested = self.src / "library"
        index = nested_fixture(self.root, nested, "sha1")
        self.commit()
        self.base = self.git("rev-parse", "HEAD").decode().strip()
        saved = index.read_bytes()
        (self.src / "other.py").write_text("x\n")
        report = self.report(code=2)
        self.assertEqual((report["status"], report["uncounted"], report["total"]), ("PARTIAL", 1, 1))
        self.assertEqual(self.report("--head", "HEAD")["status"], "COMPLETE")
        self.assertEqual(index.read_bytes(), saved)
        nested.rename(self.root / "detached")
        nested.mkdir()
        self.assertEqual(self.report(code=2)["uncounted"], 1)
        self.git("rm", "-q", "--cached", "src/library")
        self.assertEqual(self.report(code=2)["uncounted"], 1)

    def test_gitlink_glob_scope(self):
        self.prepare()
        nested = self.src / "gen" / "library"
        nested_fixture(self.root, nested, "sha1")
        self.commit()
        self.base = self.git("rev-parse", "HEAD").decode().strip()
        self.assertEqual(self.report()["status"], "COMPLETE")
        (self.root / ".reinsly/config.toml").write_text(
            'schema_version=1\n[size]\ninclude=["src/**/*.py"]')
        self.assertEqual(self.report(code=2)["uncounted"], 1)

    def test_partial_and_invalid(self):
        self.prepare()
        (self.src / "bytes").write_bytes(b"\0x")
        (self.src / "linked").symlink_to(self.original)
        report = self.report(code=2)
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["uncounted"], 2)
        self.commit()
        self.assertEqual(self.report("--head", "HEAD", code=2)["uncounted"], 2)
        self.base = "missing"
        self.assertEqual(self.report(code=2)["status"], "BLOCKED")
