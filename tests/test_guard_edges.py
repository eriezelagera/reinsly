"""Independent controls for direct argument roles and executable lookup."""
import os
import subprocess
from unittest.mock import patch

from common import Sandbox
from reinsly.config import resolve
from reinsly.guards import violation
from reinsly.hook_entry import route_candidate


class DirectCommands(Sandbox):
    def test_operands(self):
        (self.root / ".reinsly").mkdir()
        file = self.root / ".reinsly/config.toml"
        file.write_text('schema_version=2\nhooks.guards.branches="block"\nhooks.protected_branches=["main"]')
        (self.root / ".git").mkdir()
        (self.root / ".git/HEAD").write_text("ref: refs/heads/main")
        policy = resolve(self.root)
        for command in ("git  push origin main", "git\tcommit", "git commit -m '--dry-run'",
                        "git update-ref -d refs/heads/main", "git branch -D topic main",
                        "git push origin topic#1:main", "git push --quiet origin HEAD:main",
                        "git push -q --no-verify origin main", "git push -qf origin HEAD:main",
                        "git push -u4q --repo=origin HEAD:main", "git push -o note origin main",
                        "git push --force-with-lease=main:abc origin HEAD:main",
                        "git push -qf origin tag main HEAD:refs/heads/main"):
            self.assertTrue(route_candidate(command.encode()))
            self.assertTrue(violation(policy, dict(tool_name="Bash", tool_input={"command": command})))
        for command in ("git push origin topic # main", "git branch -f topic main",
                        "git push origin main#topic", "git commit --dry-run",
                        "git push -qnf origin HEAD:main", "git push -o main origin topic",
                        "git push -qf origin tag main", "git push origin HEAD:refs/tags/main"):
            self.assertFalse(violation(policy, dict(tool_name="Bash", tool_input={"command": command})))
        file.write_text(file.read_text() + '\nnaming.suffix="fixture"')
        self.assertNotEqual(policy.policy_digest(), resolve(self.root).policy_digest())

    def test_git_lookup_ignores_workspace_path(self):
        from reinsly.guards import tracked_edit
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        fake = self.root / "git"
        fake.write_text("#!/bin/sh\ntouch ran\n")
        fake.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root) + os.pathsep + os.defpath):
            self.assertFalse(tracked_edit(["-i", "s/a/b/", "git"], self.root.resolve(), self.root))
        self.assertFalse((self.root / "ran").exists())
