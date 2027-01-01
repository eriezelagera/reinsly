"""Cross-language receipt and private Git trials. No installed service or network."""
import json
import os
import select
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from common import ROOT, Sandbox
from reinsly.state import digest

sys.path.insert(0, str(ROOT / "scripts"))
import approvals
from shipping import identities


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift host")
class VerifierTrial(Sandbox):
    def test_protected_delivery(self):
        root = self.root.resolve()
        swift = ROOT / "tools/ReinslyVerifier"
        flags = ["swiftc", "-swift-version", "6", "-warnings-as-errors", *sorted(swift.glob("*.swift"))]
        subprocess.run([*flags, "-DREINSLY_CLIENT", "-o", root / "verify"], check=True, timeout=120)
        subprocess.run([*flags, swift / "Tests/Trials.swift", "-o", root / "trial"], check=True, timeout=120)
        for collision in (False, True):
            work = root / ("collision" if collision else "normal")
            work.mkdir()
            with self.subTest(collision=collision):
                self.exercise(work, collision)

    def exercise(self, root, collision):
        source = root / "source"
        source.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        name, email = "Fixture", "1+fixture@users.noreply.github.com"

        def git(*args, cwd=source):
            return subprocess.check_output(["/usr/bin/git", *args], cwd=cwd, env=env, text=True).strip()

        git("init", "-q", "--object-format=sha256", "-b", "feat/example")
        git("config", "user.name", name)
        git("config", "user.email", email)
        (source / "README.md").write_text("before\n")
        git("add", "README.md")
        git("commit", "-qm", "docs: initial")
        base = git("rev-parse", "HEAD")
        for folder in ("broker", "remote"):
            repo = root / folder
            repo.mkdir(mode=0o700)
            git("init", "-q", "--bare", "--object-format=sha256", "--template=", cwd=repo)
        (source / "README.md").write_bytes(b"after\r\n")
        git("add", "README.md")
        tree = git("write-tree")
        pack = subprocess.check_output(["/usr/bin/git", "pack-objects", "--stdout", "--revs"],
                                       input=(tree + "\n" + base + "\n").encode(), cwd=source, env=env)
        (root / "pack").write_bytes(pack)
        (root / "state").mkdir(mode=0o700)
        policy = digest("trusted")
        common = dict(branch="feat/example", main=base, policy=policy, base=base,
                      scope="fixture", risk="very_high")
        context = dict(version=1, project="reinsly", checkout=str(source), origin=approvals.ORIGIN)
        before = dict(common, phase="preflight",
                      checks=["scope", "impact", "design", "direction", "independent_review"])

        def wire(record):
            return json.dumps(dict(context, request=record), sort_keys=True).encode()

        # Verify real Python requests against Swift results in one disposable service session.
        with subprocess.Popen([root.parent / "trial", str(int(collision))], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env=env) as proc:
            def call(record):
                proc.stdin.write(wire(record) + b"\n")
                proc.stdin.flush()
                if not select.select([proc.stdout], [], [], 45)[0]:
                    proc.kill()
                    self.fail("Timed out waiting for a trial response")
                line = proc.stdout.readline()
                self.assertTrue(line, "Swift trial stopped")
                return json.loads(line)

            receipt = call(before)["receipt"]
            self.assertEqual(receipt["binding"], digest(dict(context, request=before)))
            snapshot = dict(common, tree=tree, preflight=digest(receipt))
            tests = call(snapshot)
            self.assertEqual(tests.pop("operation"), "tests")
            self.assertEqual(tests["snapshot"], snapshot)
            message = "docs: protected delivery"
            with patch.dict(os.environ, env, clear=True):
                post = dict(snapshot, tests=digest(tests), message=message, title=message, phase="postflight",
                            identities=identities(source), checks=["regression", "primary_review",
                            "host_applicability", "offline", "independent_review"])
                post["delivery"] = approvals.plan(source, post, "push", tests["issued"], "0" * 64)
            answer = call(post)
            with patch.object(approvals.automated, "invoke", return_value=answer):
                proof = approvals.automated.verify("fixture", source, approvals.ORIGIN, post, "verify")
            self.assertEqual(proof["passed"], post["checks"])
            self.assertEqual(set(proof["authority"]), {"commit", "push"})
            self.assertEqual(proc.wait(timeout=45), 0)
        for repo in ("broker", "remote"):
            self.assertEqual(git("rev-parse", "refs/heads/feat/example", cwd=root / repo),
                             post["delivery"]["head"])
        self.assertEqual(git("rev-parse", "HEAD"), base)
        self.assertEqual(git("write-tree"), tree)
