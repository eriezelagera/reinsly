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
        if self._testMethodName == "test_automatic_trial":
            shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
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

    def select_mode(self, mode):
        path = self.repo / ".reinsly/config.toml"
        path.write_text((ROOT / ".reinsly/config.toml").read_text() +
                        (f'\n[governance.approval]\nmode="{mode}"\n' if mode else ""))
        self.git("add", ".reinsly/config.toml")
        self.git("commit", "-qm", "chore: select policy")
        self.base = self.git("rev-parse", "HEAD")
        self.git("update-ref", gate.MAIN, self.base)

    def test_protected_migration(self):
        api = gate.approvals
        self.assertEqual(api.route(self.repo), "operator")
        for mode in ("manual", "biometric", "off", None):
            self.select_mode(mode)
            with patch.object(api, "enrolled", return_value=True):
                if mode in ("manual", "off"):
                    with self.assertRaises(ValueError):
                        api.route(self.repo)
                else:
                    self.assertEqual(api.route(self.repo), "native-required")
            if mode in ("off", "biometric"):
                with self.assertRaises(ValueError):
                    api.route(self.repo)
            else:
                self.assertEqual(api.route(self.repo), "operator")
            with patch.object(api.automated, "provider", return_value="protected"):
                if mode == "off":
                    self.assertEqual(api.route(self.repo), "automatic")
                else:
                    with self.assertRaises(ValueError):
                        api.route(self.repo)
        self.select_mode("manual")
        shutil.copyfile(ROOT / ".reinsly/config.toml", self.repo / ".reinsly/config.toml")
        self.assertEqual(api.route(self.repo), "operator")
        with self.assertRaisesRegex(ValueError, "baseline"):
            self.check("preflight", **self.scope)

    def test_prior_route_allows_unrelated_config_edits(self):
        self.scope["risk"] = "very_high"
        self.stage()
        path = self.repo / ".reinsly/config.toml"
        path.write_text(path.read_text().replace("reference = 500", "reference = 501"))
        self.git("add", ".reinsly/config.toml")
        with patch.object(gate, "run_suite") as run:
            self.check("test")
            run.assert_called_once()
        path.write_text(path.read_text() + '\n[governance.approval]\nmode="off"\n')
        self.git("add", ".reinsly/config.toml")
        self.assertEqual(gate.approvals.route(self.repo), "operator")
        with self.assertRaisesRegex(ValueError, "baseline|Preflight context"):
            self.check("test")

    def test_automatic_trial(self):
        import native_delivery
        api = gate.approvals
        self.select_mode("off")
        self.git("remote", "set-url", "origin", api.ORIGIN)
        decisions, observed = {}, []
        issued = int(time.time())

        def provider(binary, operation, context):
            request = context["request"]
            observed.append(operation)
            if operation == "tests":
                return dict(operation="tests", snapshot=request, issued=issued)
            if operation == "status":
                return dict(operation="status", binding=gate.digest(context), committed=request["delivery"]["head"],
                            pushed=request["delivery"]["head"])
            phase = request["phase"]
            if phase not in decisions or gate.digest(decisions[phase][0]) != gate.digest(context):
                raise ValueError("No trusted evidence")
            return dict(operation=operation, receipt=decisions[phase][1])

        def certify(phase):
            request, = [p for p in map(gate.read_proof, self.folder.glob("*.request.json"))
                        if p["phase"] == phase]
            context = dict(version=1, project="reinsly", checkout=str(self.repo),
                           origin=api.ORIGIN, request=request)
            receipt = dict(binding=gate.digest(context), issued=int(time.time()), trial="a" * 64,
                           passed=request["checks"], evidence={k: gate.digest(k) for k in request["checks"]},
                           authority={})
            if phase == "postflight":
                receipt.update(review=dict(author="primary", reviewer="second", fresh=True,
                                           isolated=True, eligible=True, outstanding=0, provenance="fixture"),
                               authority={"commit": "b" * 64, "push": "c" * 64})
            decisions[phase] = context, receipt
            return request, receipt

        with patch.object(api.automated, "provider", return_value="protected"), \
                patch.object(api.automated, "invoke", provider), patch.object(api, "invoke") as touch:
            with self.assertRaisesRegex(ValueError, "confirmation"):
                self.check("preflight", confirm=True, **self.scope)
            with self.assertRaisesRegex(ValueError, "No trusted evidence"):
                self.check("preflight", **self.scope)
            _, receipt = certify("preflight")
            for changed in (dict(binding="b" * 64), dict(issued=0), dict(trial=""), dict(evidence={}),
                            dict(passed=[]), dict(authority={"commit": "a" * 64})):
                with patch.dict(receipt, changed), self.assertRaises(ValueError):
                    self.check("preflight", **self.scope)
            self.check("preflight", **self.scope)
            (self.repo / "README.md").write_text("# Example\n")
            self.git("add", "README.md")
            issued = int(time.time())
            with patch.object(gate, "run_suite") as suite:
                self.check("test")
                suite.assert_not_called()
                path, = self.folder.glob("*.tests.json")
                actual = path.read_bytes()
                fake = gate.read_proof(path)
                fake["issued"] += 1
                path.write_text(json.dumps(fake))
                with self.assertRaisesRegex(ValueError, "test evidence"):
                    self.check("test")
                path.write_bytes(actual)
            args = dict(self.final, through="push", expected_old="0" * 64)
            with self.assertRaisesRegex(ValueError, "No trusted evidence"):
                self.check("postflight", **args)
            post, receipt = certify("postflight")
            for changed in (dict(authority={}), dict(review=dict(receipt["review"], eligible=False)),
                            dict(review=dict(receipt["review"], outstanding=1))):
                with patch.dict(receipt, changed), self.assertRaises(ValueError):
                    self.check("postflight", **args)
            self.check("postflight", **args)
            # Neither public hooks nor a copied request can consume a grant.
            for action in ("consume-commit", "consume-push"):
                with self.assertRaisesRegex(ValueError, "broker"):
                    api.verify(self.repo, self.folder, post, action)
            ref = "refs/heads/feat/example"
            head = post["delivery"]["head"]
            with self.assertRaisesRegex(ValueError, "broker"):
                gate.pending_update(self.repo, [f"{self.base} {head} {ref}"])
            with self.assertRaisesRegex(ValueError, "broker"):
                self.check("commit-msg", file=self.repo / "README.md")
            with patch.object(native_delivery, "execute") as write, patch("builtins.print"):
                native_delivery.resume(self.repo, gate.digest(post))
                write.assert_not_called()
            self.assertEqual(observed[-1], "status")
            self.assertEqual(set(observed), {"verify", "tests", "status"})
            self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
            touch.assert_not_called()
            self.assertNotIn("reinsly.", self.git("config", "--local", "--name-only", "--list"))
            with patch.object(api.automated, "provider", return_value=None), self.assertRaises(ValueError):
                self.check("push")

    def test_native_branch_creation(self):
        # Use the real prepared-transaction hook in a disposable repository.
        # Only the enrollment probe is synthetic. No system profile is installed.
        shutil.copytree(ROOT / ".githooks", self.repo / ".githooks")
        scripts = self.repo / "scripts"
        scripts.mkdir()
        (scripts / "shipping.py").write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
            "import shipping\n"
            "shipping.ROOT = shipping.Path.cwd().resolve()\n"
            "shipping.approvals.enrolled = lambda root: True\n"
            "shipping.main()\n")
        self.git("config", "core.hooksPath", ".githooks")
        self.git("switch", "-q", "-c", "feat/fresh", "origin/main")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        other = self.git("commit-tree", "HEAD^{tree}", "-p", self.base, "-m", self.subject)
        existing = "refs/heads/feat/existing"
        self.git("-c", "core.hooksPath=/dev/null", "update-ref", existing, other)
        reset = subprocess.run(["git", "update-ref", existing, gate.MAIN], cwd=self.repo,
                               capture_output=True)
        self.assertNotEqual(reset.returncode, 0)
        self.assertEqual(self.git("rev-parse", existing), other)
        for branch, oid in (("main", self.base), ("feat/other", other)):
            result = subprocess.run(["git", "branch", branch, oid], cwd=self.repo, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git("branch", "--show-current"), "feat/fresh")

    def test_native_trial(self):
        # No real service, network, keys or user prompts. Test the adapter and
        # the actual staged tree, commit object and Git hook inputs together.
        api = gate.approvals
        self.git("remote", "set-url", "origin", api.ORIGIN)
        decisions, consumed = {}, set()

        def companion(root, operation, fields):
            phase = fields["phase"]
            if operation == "confirm" and phase not in decisions:
                decisions[phase] = (fields, int(time.time()))
            if phase not in decisions or decisions[phase][0] != fields:
                raise ValueError("unverified")
            if operation.startswith("consume-"):
                if operation in consumed:
                    raise ValueError("replay")
                consumed.add(operation)
            return decisions[phase][1], gate.digest(fields)

        with patch.object(api, "enrolled", return_value=True), patch.object(api, "invoke", companion):
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.check("preflight", **self.scope)
            self.check("preflight", confirm=True, **self.scope)
            self.check("preflight", **self.scope)
            (self.repo / "README.md").write_text("# Example\n")
            self.git("add", "README.md")
            with patch.object(gate, "run_suite"):
                self.check("test")
            args = dict(self.final, through="push", expected_old="0" * 64)
            with self.assertRaisesRegex(ValueError, "Awaiting independent review"):
                self.check("postflight", **args)
            post, = [gate.read_proof(p) for p in self.folder.glob("*.request.json")
                     if gate.read_proof(p)["phase"] == "postflight"]
            review = self.folder / "trial-postflight.md"
            report = (f"PASS {post['tree']}\nReinsly-Review: {gate.digest(post)} "
                      "primary second fixture\n")
            review.write_text(report)
            self.check("postflight", confirm=True, **args)
            for field in ("request", "report", "origin", "checks", "scope", "phase", "tree"):
                forged = dict(post, delivery=dict(post["delivery"], **{field: decisions["postflight"][0][field]}))
                with self.assertRaisesRegex(ValueError, "delivery fields"):
                    api.verify(self.repo, self.folder, forged)
            review.write_text(report + "drift")
            with self.assertRaisesRegex(ValueError, "unverified"):
                self.check("postflight", **args)
            review.write_text(report)
            date = post["delivery"]["timestamp"] + " +0000"
            with patch.dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date):
                oid = self.git("commit-tree", post["tree"], "-p", self.base, "-m", self.subject)
            self.assertEqual(oid, post["delivery"]["head"])
            ref = "refs/heads/feat/example"
            update = [f"{self.base} {oid} {ref}"]
            with patch.dict(os.environ, REINSLY_DELIVERY_REQUEST="d" * 64):
                with self.assertRaisesRegex(ValueError, "Delivery request changed"):
                    gate.pending_update(self.repo, update)
                with self.assertRaisesRegex(ValueError, "Delivery request changed"):
                    self.check("postflight", expected_request="d" * 64, **args)
                with self.assertRaisesRegex(ValueError, "Delivery request changed"):
                    self.check("commit-msg", file=self.repo / "README.md")
            self.assertFalse(consumed)
            os.environ["REINSLY_DELIVERY_REQUEST"] = gate.digest(post)
            gate.pending_update(self.repo, update)
            with self.assertRaisesRegex(ValueError, "replay"):
                gate.pending_update(self.repo, update)
            self.git("update-ref", ref, oid, self.base)
            self.check("push")
            def send(old):
                with patch.object(gate, "protocol_lines", return_value=[f"{ref} {oid} {ref} {old}"]):
                    self.check("pre-push", remote="origin", url=api.ORIGIN)
            with patch.dict(os.environ, REINSLY_DELIVERY_REQUEST="d" * 64):
                with self.assertRaisesRegex(ValueError, "Delivery request changed"):
                    send("0" * 64)
            self.assertEqual(consumed, {"consume-commit"})
            with self.assertRaisesRegex(ValueError, "remote revision"):
                send(self.base)
            send("0" * 64)
            with self.assertRaisesRegex(ValueError, "replay"):
                send("0" * 64)
            self.assertEqual(consumed, {"consume-commit", "consume-push"})
            self.assertEqual(len(decisions), 2)
            with patch.object(api, "invoke", side_effect=OSError("unavailable")):
                with self.assertRaises(OSError):
                    self.check("push")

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
