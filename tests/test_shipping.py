"""Project gate trials in disposable repositories. Owner pins are synthetic."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT, Sandbox

sys.path.insert(0, str(ROOT / "scripts"))
import shipping as gate


class Shipping(Sandbox):
    def setUp(self):
        super().setUp()
        self.repo = self.root.resolve()
        self.env = patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        for key in list(os.environ):
            if key.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_")):
                del os.environ[key]
        self.git("init", "-q", "--object-format=sha256", "-b", "feat/example")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "1+fixture@users.noreply.github.com")
        self.git("remote", "add", "origin", "https://example.invalid/repo.git")
        (self.repo / ".gitignore").write_text("/.agents/local/\n")
        config = self.repo / ".reinsly/config.toml"
        config.parent.mkdir()
        shutil.copyfile(ROOT / ".reinsly/config.toml", config)
        if self._testMethodName in {"test_trial", "test_expired_preflight_transaction"}:
            for folder in ("scripts", ".githooks", "plugins/reinsly"):
                shutil.copytree(ROOT / folder, self.repo / folder)
            self.git("config", "core.hooksPath", ".githooks")
            remote = self.root / ".git" / "fixture.git"
            self.git("init", "--bare", "--object-format=sha256", "-q", str(remote))
            self.git("remote", "set-url", "origin", str(remote))
        self.git("add", ".")
        self.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "chore: bootstrap")
        self.base = self.git("rev-parse", "HEAD")
        self.git("update-ref", gate.MAIN, self.base)
        self.folder = self.repo / ".agents/local/shipping"
        self.subject = "docs: add guide"
        self.scope = dict(scope="trial", risk="low")
        self.final = dict(message=self.subject, title=None)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def check(self, action, **params):
        gate.delivery(self.repo, SimpleNamespace(action=action, **params))

    def pin(self, key, value):
        self.git("config", "--local", "reinsly." + key, value)

    def attest(self, phase, params):
        with self.assertRaisesRegex(ValueError, "Awaiting") as failure:
            self.check(phase, **params)
        token = str(failure.exception).split()[-1].split(".")[0]
        request = gate.read_proof(self.folder / (token + ".request.json"))
        receipt = dict(request=token, issued=int(time.time()), passed=request["checks"])
        if "independent_review" in request["checks"]:
            receipt["review"] = dict(author="primary", reviewer="second", fresh=True,
                                     isolated=True, eligible=True, outstanding=0, provenance="fixture")
        path = self.folder / (token + ".json")
        gate.save(path, receipt)
        self.pin(phase, gate.digest(receipt))
        return path

    def stage(self):
        self.attest("preflight", self.scope)
        self.check("preflight", **self.scope)
        (self.repo / "README.md").write_text("# Example\n")
        self.git("add", "README.md")

    def test_trial(self):
        self.stage()
        with patch.object(gate, "run_suite", side_effect=ValueError("failed")):
            with self.assertRaisesRegex(ValueError, "failed"):
                self.check("test")
        with patch.object(gate, "run_suite") as run:
            self.check("test")
            self.check("test")
            run.assert_called_once()
        path = self.attest("postflight", self.final)
        original = gate.read_proof(path)
        for key, val in (("isolated", False), ("reviewer", "primary"), ("outstanding", 1)):
            invalid = dict(original, review=dict(original["review"], **{key: val}))
            path.write_text(json.dumps(invalid))
            self.pin("postflight", gate.digest(invalid))
            with self.assertRaisesRegex(ValueError, "independent"):
                self.check("postflight", **self.final)
        path.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, "postflight"):
            self.check("postflight", **self.final)
        self.pin("postflight", gate.digest(original))
        with self.assertRaisesRegex(ValueError, "reinsly.commit") as blocked:
            self.check("postflight", **self.final)
        consent = str(blocked.exception).split()[-1]
        self.pin("commit", consent)
        self.check("postflight", **self.final)
        # A linked worktree shares Git configuration but has no delivery receipts.
        linked = self.repo / ".git" / "linked"
        self.git("worktree", "add", "--detach", "-q", str(linked), "HEAD")
        self.git("-C", str(linked), "branch", "feat/unrelated")
        denied = subprocess.run(["git", "update-ref", "refs/heads/feat/example", self.git(
            "commit-tree", "HEAD^{tree}", "-p", self.base, "-m", self.subject), self.base],
            cwd=linked, capture_output=True, text=True)
        self.assertNotEqual(denied.returncode, 0)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        message = self.folder / "message"
        message.write_text(self.subject)
        self.check("commit-msg", file=message)
        denied = subprocess.run(["git", "commit", "-qm", "docs: wrong subject"], cwd=self.repo,
                                capture_output=True, text=True)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("Commit message changed", denied.stderr)
        partial = subprocess.run(["git", "commit", "-qm", self.subject, "--", "README.md"],
                                 cwd=self.repo, capture_output=True, text=True)
        self.assertNotEqual(partial.returncode, 0)
        self.assertIn("Partial commits", partial.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        amend = subprocess.run(["git", "commit", "--amend", "-qm", self.subject],
                               cwd=self.repo, capture_output=True, text=True)
        self.assertNotEqual(amend.returncode, 0)
        self.assertIn("Unexpected commit parent or tree", amend.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        sibling = self.git("commit-tree", "HEAD^{tree}", "-m", "test: sibling")
        # A pending merge can use the approved index and message with extra parents.
        merge_head = self.repo / ".git/MERGE_HEAD"
        merge_head.write_text(sibling + "\n")
        try:
            merge = subprocess.run(["git", "commit", "-qm", self.subject],
                                   cwd=self.repo, capture_output=True, text=True)
            self.assertNotEqual(merge.returncode, 0)
            self.assertIn("Unexpected commit parent or tree", merge.stderr)
            self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        finally:
            merge_head.unlink(missing_ok=True)
        self.git("commit", "-qm", self.subject)
        self.pin("commit", "stale")
        with self.assertRaisesRegex(ValueError, "reinsly.commit"):
            self.check("push")
        self.pin("commit", consent)
        with self.assertRaisesRegex(ValueError, "reinsly.push") as blocked:
            self.check("push")
        self.pin("push", str(blocked.exception).split()[-1])
        self.check("push")
        for dest in ("main", "feat/example\u00a0"):
            denied = subprocess.run(["git", "push", "origin", "HEAD:refs/heads/" + dest],
                                    cwd=self.repo, capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn("Wrong source or destination", denied.stderr)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/*"), "")
        self.git("push", "-q", "origin", "HEAD:refs/heads/feat/example")
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/feat/example").split()[0],
                         self.git("rev-parse", "HEAD"))
        self.git("-c", "core.hooksPath=/dev/null", "commit", "--amend", "-qm", "docs: another title")
        with self.assertRaisesRegex(ValueError, "message changed"):
            self.check("push")

    def test_expired_preflight_transaction(self):
        now = int(time.time())
        with patch.object(gate.time, "time", return_value=now - gate.DAY - 60):
            self.stage()
        with patch.object(gate.time, "time", return_value=now - 120):
            with patch.object(gate, "run_suite"):
                self.check("test")
            self.attest("postflight", self.final)
            with self.assertRaisesRegex(ValueError, "reinsly.commit") as blocked:
                self.check("postflight", **self.final)
            self.pin("commit", str(blocked.exception).split()[-1])
            self.check("postflight", **self.final)
        candidate = self.git("commit-tree", self.git("write-tree"), "-p", self.base, "-m", self.subject)
        result = subprocess.run(["git", "update-ref", "refs/heads/feat/example", candidate, self.base],
                                cwd=self.repo, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expired", result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)

    def test_governance_and_risk(self):
        gate.policy(gate.resolve(ROOT))
        gate.policy(gate.resolve(self.repo))
        self.scope["risk"] = "very_high"
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")
        self.attest("postflight", self.final)
        with self.assertRaisesRegex(ValueError, "reinsly.commit"):
            self.check("postflight", **self.final)
        for path, level in (("docs/guide.md", "low"), ("tests/test_example.py", "medium"),
                            ("plugins/reinsly/bin/reinsly", "high"), ("AGENTS.md", "very_high")):
            self.assertEqual(gate.classify(path), level)

    def test_fail_closed(self):
        self.git("switch", "-q", "-c", "main")
        with self.assertRaisesRegex(ValueError, "branch"):
            self.check("preflight", **self.scope)
        self.git("switch", "-q", "feat/example")
        self.git("switch", "-q", "-c", "feat/example\u00a0")
        with self.assertRaisesRegex(ValueError, "branch"):
            self.check("preflight", **self.scope)
        self.git("switch", "-q", "feat/example")
        self.stage()
        self.git("update-index", "--assume-unchanged", "README.md")
        with self.assertRaisesRegex(ValueError, "Hidden"):
            self.check("test")
        self.git("update-index", "--no-assume-unchanged", "README.md")
        (self.repo / "AGENTS.md").write_text("changed")
        self.git("add", ".")
        with self.assertRaisesRegex(ValueError, "very_high"):
            self.check("test")

    def test_private_history(self):
        record = self.repo / ".agents/local/private"
        record.parent.mkdir(parents=True)
        record.write_text("synthetic")
        self.git("add", "-f", ".agents/local/private")
        self.git("commit", "-qm", "test: insert fixture")
        self.git("rm", "-q", ".agents/local/private")
        self.git("commit", "-qm", "test: remove fixture")
        with self.assertRaisesRegex(ValueError, "Private material"):
            self.check("preflight", **self.scope)

    def test_reverted_high_risk(self):
        (self.repo / "AGENTS.md").write_text("synthetic")
        self.git("add", ".")
        self.git("commit", "-qm", "test: add fixture")
        self.git("rm", "-q", "AGENTS.md")
        self.git("commit", "-qm", "test: revert fixture")
        with self.assertRaisesRegex(ValueError, "very_high"):
            self.check("preflight", **self.scope)
        self.scope["risk"] = "very_high"
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")

    def test_stale(self):
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")
        self.git("config", "user.email", "fixture@example.invalid")
        with self.assertRaisesRegex(ValueError, "noreply"):
            self.check("postflight", **self.final)
        (self.repo / "README.md").write_text("changed")
        self.git("add", ".")
        with self.assertRaises(FileNotFoundError):
            self.check("postflight", **self.final)
        with patch.object(gate.time, "time", return_value=time.time() + gate.DAY + 10):
            with self.assertRaisesRegex(ValueError, "Expired"):
                self.check("test")

    def test_push_refs(self):
        for width in (40, 64):
            head, zero, target = "a" * width, "0" * width, "refs/heads/feat/example"
            valid = f"HEAD {head} {target} {zero}"
            gate.validate_refs(self.repo, [valid], target, head)
            for lines in ([], [valid, valid], [valid.replace(target, "refs/heads/main")],
                          [valid.replace(target, target + "\u00a0")],
                          [valid.replace(head, zero)]):
                with self.assertRaises(ValueError):
                    gate.validate_refs(self.repo, lines, target, head)

    def test_project_links(self):
        for name in ("README.md", "AGENTS.md", "docs/shipping.md", ".agents/skills/ship-reinsly/SKILL.md"):
            page = ROOT / name
            for target in re.findall(r'(?:\]\(|(?:href|src)=")([^")]+)', page.read_text()):
                if target.startswith("https://"):
                    continue
                path, _, fragment = target.partition("#")
                destination = (page.parent / path).resolve() if path else page
                with self.subTest(page=name, target=target):
                    self.assertTrue(destination.is_relative_to(ROOT) and destination.exists())
                    if fragment:
                        headings = re.findall(r"^#+ (.+)$", destination.read_text(), re.M)
                        self.assertIn(fragment, [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                                                 for h in headings])
