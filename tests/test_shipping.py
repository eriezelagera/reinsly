"""Project gate trials in disposable repositories. Review reports are synthetic."""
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
        if self._testMethodName == "test_trial":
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
        gate.private(self.repo)
        (self.folder / "trial-proposal.md").write_text("Synthetic design")
        (self.folder / "replacement-proposal.md").write_text("Replacement")
        self.subject = "docs: add guide"
        self.scope = dict(scope="trial", risk="low")
        self.final = dict(message=self.subject, title=None)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def check(self, action, **params):
        if action in ("preflight", "postflight"):
            checks = gate.resolve(self.repo).requirements(self.scope["risk"])[action]
            params.setdefault("check", [(k, "fixture") for k in checks
                                        if k not in ("independent_review", "offline")])
        gate.delivery(self.repo, SimpleNamespace(action=action, **params))

    def reviewer(self, root, request):
        token = gate.digest(request)
        kind = "design" if request["phase"] == "preflight" else "postflight"
        self.report = self.folder / f"{request['scope']}-{kind}-{token}.md"
        self.report.write_text(
            f"PASS 0\n{request.get('tree', request['base'])}\n"
            f"Reinsly-Review: {token} primary reviewer fixture\n")

    def stage(self):
        with patch.object(gate, "dispatch", self.reviewer):
            self.check("preflight", **self.scope)
        (self.repo / "README.md").write_text("# Example\n")
        self.git("add", "README.md")

    def test_trial(self):
        self.stage()
        with patch.object(gate, "run_suite") as run:
            self.check("test")
            self.check("test")
            run.assert_called_once()
        self.git("remote", "set-url", "--push", "origin", str(self.repo / ".git" / "other.git"))
        with self.assertRaisesRegex(ValueError, "destination changed"):
            self.check("postflight", **self.final)
        self.git("config", "--unset", "remote.origin.pushurl")
        with patch.object(gate, "dispatch", self.reviewer):
            self.check("postflight", **self.final)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("commit", "-qm", "docs: change the reviewed subject")
        self.git("commit", "-qm", self.subject)
        self.check("push")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("update-ref", "refs/heads/feat/example", self.base)
        self.assertNotEqual(self.git("rev-parse", "HEAD"), self.base)
        linked = self.repo / ".git" / "linked"
        self.git("worktree", "add", "-q", "--detach", str(linked), "HEAD")
        head = self.git("rev-parse", "HEAD")
        # Simulate an existing unmerged branch from before hook installation.
        unusual = "refs/heads/feat/wip\u00a0"
        self.git("-c", "core.hooksPath=/dev/null", "update-ref", unusual, head)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("update-ref", unusual, self.base)
        self.assertEqual(self.git("rev-parse", unusual), head)
        gate.pending_update(self.repo, [f"{head} {head} refs/heads/feat/example"])
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("-C", str(linked), "update-ref", "refs/heads/feat/example", self.base, head)
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("-C", str(linked), "update-ref", "-d", "refs/heads/feat/example", head)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.git("branch", "feat/merged", self.base)
        self.git("branch", "-d", "feat/merged")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("-C", str(linked), "update-ref", "refs/heads/feat/merged", head)
        self.git("switch", "--detach", "-q")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("update-ref", "refs/heads/feat/example", self.base, head)
        self.assertEqual(self.git("rev-parse", "refs/heads/feat/example"), head)
        self.git("switch", "-q", "feat/example")
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("push", "origin", "HEAD:refs/heads/main")
        self.git("push", "origin", "HEAD:refs/heads/feat/example")
        other = self.repo / ".git" / "other.git"
        self.git("init", "--bare", "--object-format=sha256", "-q", str(other))
        self.git("remote", "set-url", "--push", "origin", str(other))
        with self.assertRaisesRegex(ValueError, "destination changed"):
            self.check("push")
        self.git("config", "--unset", "remote.origin.pushurl")
        self.report.write_text(self.report.read_text() + "Report changed.\n")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.check("push")

    def test_governance_and_risk(self):
        gate.policy(gate.resolve(ROOT))
        gate.policy(gate.resolve(self.repo))
        self.scope["risk"] = "very_high"
        with self.assertRaisesRegex(ValueError, "direction"):
            self.check("preflight", **self.scope, check=[("scope", "fixture")])
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")
        with patch.object(gate, "dispatch", self.reviewer):
            self.check("postflight", **self.final)
        original = self.report.read_text()
        with patch.object(gate, "dispatch") as dispatch:
            self.check("postflight", **self.final)
            dispatch.assert_not_called()
        self.report.write_text(original.replace("PASS 0", "PASS 1"))
        with self.assertRaisesRegex(ValueError, "Independent review mismatch"):
            self.check("commit-msg", file=self.report)
        self.report.write_text(original)
        with patch.object(gate, "dispatch", side_effect=ValueError("Reviewer unavailable")):
            with self.assertRaisesRegex(ValueError, "Reviewer unavailable"):
                self.check("postflight", **self.final, check=[
                    ("regression", "revised"), ("primary_review", "checked"), ("host_applicability", "fixture")])
        message = self.repo / ".git" / "COMMIT_EDITMSG"
        message.write_text(self.subject)
        with self.assertRaises(FileNotFoundError):
            self.check("commit-msg", file=message)
        for path, level in (("docs/guide.md", "low"), ("tests/test_example.py", "medium"),
                            ("plugins/reinsly/bin/reinsly", "high"), ("AGENTS.md", "very_high")):
            self.assertEqual(gate.classify(path), level)

    def test_design_change_requires_review(self):
        self.scope["risk"] = "very_high"
        with patch.object(gate, "dispatch", side_effect=self.reviewer) as dispatch:
            self.check("preflight", **self.scope)
            (self.folder / "trial-proposal.md").write_text("Revised design")
            self.check("preflight", **self.scope)
            self.assertEqual(dispatch.call_count, 2)

    def test_rejected_replacement_preflight(self):
        self.check("preflight", **self.scope)
        with self.assertRaisesRegex(ValueError, "Invalid scope ID"):
            self.check("preflight", scope="invalid scope", risk="low")
        with self.assertRaises(FileNotFoundError):
            self.check("test")
        self.check("preflight", **self.scope)
        proposal = self.folder / "replacement-proposal.md"
        proposal.unlink()
        with self.assertRaisesRegex(ValueError, "Missing design"):
            self.check("preflight", scope="replacement", risk="very_high")
        with self.assertRaises(FileNotFoundError):
            self.check("test")
        proposal.write_text("Replacement")
        self.check("preflight", **self.scope)
        self.scope = dict(scope="replacement", risk="very_high")
        with patch.object(gate, "dispatch", side_effect=ValueError("Blocked design")):
            with self.assertRaisesRegex(ValueError, "Blocked design"):
                self.check("preflight", **self.scope)
        with self.assertRaises(FileNotFoundError):
            self.check("test")

    def test_push_requires_review_for_every_outgoing_commit(self):
        (self.repo / "README.md").write_text("Unreviewed")
        self.git("add", "README.md")
        self.git("commit", "-qm", "docs: add initial draft")
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")
        with patch.object(gate, "dispatch", self.reviewer):
            self.check("postflight", **self.final)
        self.git("commit", "-qm", self.subject)
        with self.assertRaises(FileNotFoundError):
            self.check("push")
        self.git("update-ref", "refs/remotes/origin/feat/example", self.git("rev-parse", "HEAD^"))
        self.check("push")
        line = f"HEAD {self.git('rev-parse', 'HEAD')} refs/heads/feat/example {self.git('rev-parse', 'HEAD^')}"
        with patch.object(gate, "protocol_lines", return_value=[line]):
            self.check("pre-push", remote="origin", url=self.git("remote", "get-url", "origin"))

    def test_invalid_replacement_title_invalidates_review(self):
        self.stage()
        with patch.object(gate, "run_suite"):
            self.check("test")
        with patch.object(gate, "dispatch", self.reviewer):
            self.check("postflight", **self.final)
        with self.assertRaisesRegex(ValueError, "Invalid subject"):
            self.check("postflight", message=self.subject, title="invalid")
        with self.assertRaises(FileNotFoundError):
            self.check("commit-msg", file=self.report)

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
        record.parent.mkdir(parents=True, exist_ok=True)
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
