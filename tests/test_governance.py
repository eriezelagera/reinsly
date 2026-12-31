import copy
import json
import os
import shutil
import subprocess
import time
from unittest.mock import Mock, patch

from common import BIN, Sandbox, nested_fixture
from reinsly.config import resolve
from reinsly.hooks import session_scope
from reinsly.session_limit import limit
from reinsly.validation import project_report, review_for_delivery, validate_project

POLICY = '''schema_version=1
[governance]
mode="required"
levels=["low","medium","high","very_high"]
[governance.preflight]
low=[]
medium=["scope"]
high=["scope"]
very_high=["direction","independent_review"]
[governance.postflight]
low=["tests"]
medium=["tests"]
high=["tests","independent_review"]
very_high=["tests","independent_review"]
'''


class Governance(Sandbox):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args]).decode().strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("-c", "user.name=Example", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", message)
        self.head = self.git("rev-parse", "HEAD")

    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.file = self.repo / ".reinsly/config.toml"
        self.file.parent.mkdir()
        self.file.write_text(POLICY)
        self.git("init", "-q", "--object-format=sha256")
        self.commit("base")
        self.config = resolve(self.repo)
        self.proof = self.root.resolve() / "proof.json"

    def envelope(self, risk="low", phase="postflight"):
        checks = []
        for key in self.config.requirements(risk)[phase]:
            item = dict(id=key, subject=self.head, source="project", outcome="pass")
            if key == "independent_review":
                item["review"] = dict(author="one", reviewer="two", eligible=True, fresh=True,
                                      isolated=True, outstanding=0, provenance="review_one")
            checks.append(item)
        data = dict(schema_version=2, phase=phase, risk=risk, scope_id="feature", reason_code="scope",
                    base=self.head, candidate=self.head, policy_digest=self.config.policy_digest(),
                    checks=checks, status="pass")
        if phase == "postflight":
            data["preflight"] = self.envelope(risk, "preflight")
        return data

    def check(self, data, verifier=None):
        self.proof.write_text(json.dumps(data))
        return validate_project(self.config, self.head, self.proof, base=self.head,
                                phase=data["phase"], risk=data["risk"], scope_id="feature", verify=verifier)

    def cli(self, *extra):
        return subprocess.run([BIN, "--root", self.repo, "validate", "--scope", "project",
                               "--json", *extra], capture_output=True, text=True)

    def test_independent_delivery_modes(self):
        from reinsly.validation import delivery_report
        for mode in ("off", "advisory", "required"):
            for approval in ("off", "manual", "biometric"):
                with self.subTest(mode=mode, approval=approval):
                    self.file.write_text(POLICY.replace('"required"', f'"{mode}"') +
                                         f'[governance.approval]\nmode="{approval}"\n')
                    self.commit("policy")
                    self.config = resolve(self.repo)
                    self.proof.write_text(json.dumps(self.envelope("high")))
                    policy = self.config.policy_digest()
                    params = dict(trusted_policy=policy, scope_id="feature", base=self.head,
                                  risk="high", phase="postflight", verify=lambda *args: True)
                    args = self.config, self.head, self.proof if mode != "off" else None
                    result = delivery_report(*args, **params)
                    self.assertEqual(result["status"], "PASS" if approval == "off" else "BLOCKED")
                    provider = Mock(return_value=True)
                    result = delivery_report(*args, **params, verify_approval=provider)
                    self.assertEqual(result["status"], "PASS")
                    if approval == "off":
                        provider.assert_not_called()
                    else:
                        provider.assert_called_once_with(root=self.repo, mode=approval, candidate=self.head,
                                                         base=self.head, phase="postflight", scope_id="feature",
                                                         risk="high", policy_digest=policy)
                    params["verify"] = None
                    result = delivery_report(*args, **params, verify_approval=provider)
                    self.assertEqual(result["status"], {"off": "PASS", "advisory": "ADVISORY",
                                                       "required": "BLOCKED"}[mode])
                    if mode != "off":
                        provider.reset_mock()
                        params["verify"] = lambda *args: False
                        result = delivery_report(*args, **params, verify_approval=provider)
                        self.assertEqual(result["status"], "BLOCKED")
                        provider.assert_not_called()

    def test_delivery_cleanup_scope(self):
        from reinsly.validation import delivery_report
        self.file.write_text('schema_version=1\ngovernance.approval.mode="manual"\n')
        config = resolve(self.repo)
        provider = Mock(return_value=True)
        params = dict(phase="postflight", scope_id="feature", base=self.head, verify_approval=provider,
                      trusted_policy=config.policy_digest())
        for scope, expected in (("feature", "PASS"), ("other", "BLOCKED")):
            report = delivery_report(config, self.head, None, cleanup_scope=scope, **params)
            self.assertEqual(report["status"], expected)
        provider.assert_called_once()

    def test_approval_errors_and_policy_drift(self):
        from reinsly.validation import delivery_report
        self.file.write_text('schema_version=1\ngovernance.approval.mode="manual"\n')
        config = resolve(self.repo)
        def run(current, verifier):
            return delivery_report(current, self.head, None, trusted_policy=config.policy_digest(),
                                   phase="preflight", scope_id="feature", base=self.head,
                                   verify_approval=verifier)["status"]
        for provider in (Mock(return_value=1), Mock(side_effect=OSError), Mock(return_value=False)):
            self.assertEqual(run(config, provider), "BLOCKED")
            provider.assert_called_once()
        def drift(**kwargs):
            self.file.write_text("schema_version=1\n")
            return True
        self.assertEqual(run(config, drift), "BLOCKED")
        self.assertEqual(run(resolve(self.repo), None), "BLOCKED")

    def test_all_phases(self):
        for risk in self.config.get("governance.levels"):
            for phase in ("preflight", "postflight"):
                data = self.envelope(risk, phase)
                self.assertFalse(self.check(data, lambda *args: True))
                for key, value in [("base", "bad"), ("candidate", "bad"), ("scope_id", "other"),
                                   ("policy_digest", "stale"), ("status", "fail"), ("checks", None)]:
                    with self.subTest(risk=risk, phase=phase, key=key):
                        self.assertTrue(self.check(dict(data, **{key: value}), lambda *args: True))

    def test_authority(self):
        data = self.envelope("high")
        self.assertTrue(self.check(data))
        self.assertTrue(self.check(data, lambda *args: False))
        verify = Mock(return_value=True)
        self.assertFalse(self.check(data, verify))
        self.assertGreaterEqual(verify.call_count, 2)
        for field, value in [("reviewer", "one"), ("outstanding", 1), ("fresh", False),
                             ("eligible", False), ("isolated", None), ("trusted", True)]:
            changed = copy.deepcopy(data)
            changed["checks"][1]["review"][field] = value
            self.assertTrue(self.check(changed, verify))
        for pre in (None, dict(data["preflight"], status="fail"), dict(data["preflight"], risk="low")):
            self.assertTrue(self.check(dict(data, preflight=pre), verify))

    def delivery(self, data, invoke, verify=lambda *args: True):
        self.proof.write_text(json.dumps(data))
        return review_for_delivery(self.config, self.head, self.proof, base=self.head,
                                   risk=data["risk"], scope_id="feature", verify=verify, invoke=invoke)

    def test_delivery_dispatch_and_exact_reuse(self):
        signed = self.envelope("high")
        pending = copy.deepcopy(signed)
        pending["checks"].pop()
        checked = self.root.resolve() / "reviewed.json"
        checked.write_text(json.dumps(signed))
        invoke = Mock(return_value=checked)
        self.assertEqual(self.delivery(pending, invoke)["status"], "PASS")
        invoke.assert_called_once_with(base=self.head, candidate=self.head, scope_id="feature",
                                       risk="high", policy_digest=self.config.policy_digest())
        self.assertEqual(self.delivery(signed, invoke)["status"], "PASS")
        self.assertEqual(self.delivery(self.envelope("low"), invoke)["status"], "PASS")
        invoke.assert_called_once()

    def test_delivery_keeps_the_original_preflight(self):
        pending = self.envelope("high")
        pending["checks"].pop()
        for change in ("reason", "source"):
            with self.subTest(change=change):
                reviewed = self.envelope("high")
                if change == "reason":
                    reviewed["reason_code"] = reviewed["preflight"]["reason_code"] = "other"
                else:
                    reviewed["preflight"]["checks"][0]["source"] = "other"
                # Both histories are valid in isolation. Dispatch may replace the file in place.
                self.assertFalse(self.check(reviewed, lambda *args: True))

                def replace(**kwargs):
                    self.proof.write_text(json.dumps(reviewed))
                    return self.proof

                self.assertEqual(self.delivery(pending, replace)["status"], "BLOCKED")

    def test_delivery_never_bypasses_prior_gates(self):
        pending = self.envelope("high")
        pending["checks"].pop()
        invoke = Mock()
        for data in (dict(pending, preflight=None), dict(pending, checks=[]),
                     dict(pending, status="fail"), dict(pending, scope_id="other")):
            self.assertEqual(self.delivery(data, invoke)["status"], "BLOCKED")
        for verify in (None, lambda *args: False):
            self.assertEqual(self.delivery(pending, invoke, verify)["status"], "BLOCKED")
        self.assertEqual(self.delivery(pending, None)["status"], "BLOCKED")
        self.assertEqual(self.delivery(self.envelope("high"), invoke,
                                       lambda *args: args[3] != "independent_review")["status"], "BLOCKED")
        self.file.write_text(POLICY.replace("required", "advisory"))
        self.config = resolve(self.repo)
        pending = self.envelope("high")
        pending["checks"].pop()
        self.assertEqual(self.delivery(pending, invoke)["status"], "ADVISORY")
        invoke.assert_not_called()

    def test_delivery_rechecks_reviewer_and_candidate_without_retry(self):
        signed = self.envelope("high")
        pending = copy.deepcopy(signed)
        pending["checks"].pop()
        failed = Mock(side_effect=RuntimeError("private diagnostic"))
        report = self.delivery(pending, failed)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertNotIn("private diagnostic", str(report))
        failed.assert_called_once()
        checked = self.root.resolve() / "reviewed.json"
        for field, value in (("reviewer", "one"), ("isolated", False), ("outstanding", 1)):
            bad = copy.deepcopy(signed)
            bad["checks"][-1]["review"][field] = value
            checked.write_text(json.dumps(bad))
            self.assertEqual(self.delivery(pending, Mock(return_value=checked))["status"], "BLOCKED")
        checked.write_text(json.dumps(signed))
        self.assertEqual(self.delivery(pending, Mock(return_value=checked),
                                       lambda *args: args[3] != "independent_review")["status"], "BLOCKED")

        def drift(**kwargs):
            (self.repo / "new.py").write_text("changed")
            return checked

        self.assertEqual(self.delivery(pending, drift)["status"], "BLOCKED")

    def test_strict_and_advisory(self):
        self.assertEqual(self.cli().returncode, 2)
        self.file.write_text(POLICY.replace("required", "advisory"))
        result = self.cli()
        self.assertEqual(result.returncode, 0)
        self.assertTrue(json.loads(result.stdout)["warnings"])
        self.file.write_text('profiles=["strict"]\n' + POLICY.replace("required", "advisory"))
        self.assertEqual(self.cli().returncode, 2)

    def test_cli_proof(self):
        args = ["--candidate", self.head, "--base", self.head, "--phase", "postflight",
                "--risk", "low", "--scope-id", "feature", "--evidence", self.proof]
        data = self.envelope()
        self.proof.write_text(json.dumps(data))
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(json.loads(result.stdout)["status"], "PASS")
        for text in ('{"schema_version":1,"status":"pass"}', '{"status":"pass","status":"fail"}',
                     " " * 65537, "[]", "null", "{}"):
            self.proof.write_text(text)
            self.assertNotEqual(self.cli(*args).returncode, 0)
        self.proof.write_text(json.dumps(data))
        link = self.proof.with_name("alias")
        link.symlink_to(self.proof)
        self.assertNotEqual(self.cli(*args[:-1], link).returncode, 0)
        (self.repo / "extra").touch()
        self.assertNotEqual(self.cli(*args).returncode, 0)

    def test_project_veto_and_unavailable_verifier(self):
        self.assertTrue(self.check(self.envelope(), lambda *args: False))
        issues = self.check(self.envelope("high"), Mock(side_effect=RuntimeError("private")))
        self.assertTrue(issues)
        self.assertNotIn("private", str(issues))
        self.file.write_text(POLICY.replace("required", "advisory"))
        self.commit("advisory")
        self.config = resolve(self.repo)
        self.assertTrue(self.check(self.envelope(), lambda *args: False))

    def test_external_delta_and_timing(self):
        (self.repo / "edit").write_text("change")
        data = self.envelope("medium")
        data["candidate"] += "+" + "a" * 64
        data["checks"][0]["subject"] = data["candidate"]
        self.proof.write_text(json.dumps(data))

        def issues(excluded):
            return validate_project(self.config, data["candidate"], self.proof, base=self.head,
                                    phase="postflight", risk="medium", scope_id="feature",
                                    verify=lambda phase, scope, candidate, key, digest: key != excluded)
        self.assertTrue(issues("delta"))
        self.assertTrue(issues("timing"))
        self.assertFalse(issues(None))

    def test_empty_preflight_still_needs_a_known_snapshot(self):
        previous = self.head
        (self.repo / "new").write_text("change")
        self.commit("new revision")
        data = self.envelope()
        self.assertFalse(self.check(data))
        data["preflight"]["candidate"] = previous
        self.assertTrue(self.check(data))
        seen = []

        def verify(stage, scope, subject, name, digest):
            seen.append((stage, subject, name))
            return True

        self.assertFalse(self.check(data, verify))
        self.assertIn(("preflight", previous, "timing"), seen)

    def test_modified_baseline_invalidates_postflight(self):
        data = self.envelope("high")
        data["preflight"]["checks"][0]["subject"] = "stale"
        self.assertTrue(self.check(data, lambda *args: True))

    def test_metadata_clean_worktree_still_requires_matching_bytes(self):
        self.git("config", "--local", "core.trustctime", "false")
        source = self.repo / "module"
        source.write_bytes(b"old text\n")
        stamp = 1_500_000_000
        os.utime(source, (stamp, stamp))
        (self.repo / "binary").write_bytes(b"\0fixture")
        (self.repo / "link").symlink_to("module")
        self.commit("working snapshot")
        proof = self.envelope()
        self.assertFalse(self.check(proof))
        source.write_bytes(b"new text\n")
        os.utime(source, (stamp, stamp))
        saved = (self.repo / ".git/index").read_bytes()
        self.assertTrue(self.check(proof))
        with patch("reinsly.governance.git", return_value=b""):
            self.assertIn("Working content differs", str(self.check(proof)))
        self.assertEqual((self.repo / ".git/index").read_bytes(), saved)
        self.assertEqual(self.git("config", "core.trustctime"), "false")
        source.write_bytes(b"old text\n")
        self.assertFalse(self.check(proof))

    def test_git_must_report_the_physical_project_root(self):
        source = self.repo / "tracked"
        source.write_text("baseline")
        self.commit("root")
        proof = self.envelope()
        alias = self.root / "alias"
        alias.symlink_to(self.repo, target_is_directory=True)
        self.git("config", "--local", "core.worktree", str(alias))
        self.assertFalse(self.check(proof))
        copy = shutil.copytree(self.repo, self.root / "other", ignore=shutil.ignore_patterns(".git"))
        source.write_text("dirty")
        self.assertTrue(self.check(proof))
        self.git("config", "--local", "core.worktree", str(copy))
        self.assertEqual(self.git("rev-parse", "--show-prefix"), "")
        self.assertTrue(self.check(proof))

    def test_nested_index_is_outside_parent_proof(self):
        nested = self.repo / "src" / "library"
        index = nested_fixture(self.repo, nested, "sha256")
        self.commit("gitlink")
        saved = index.read_bytes()
        for phase in ("preflight", "postflight"):
            self.assertTrue(self.check(self.envelope(phase=phase)))
        self.assertEqual(index.read_bytes(), saved)
        nested.rename(self.root / "detached")
        nested.mkdir()
        self.assertTrue(self.check(self.envelope()))
        self.assertEqual(list(nested.iterdir()), [])

    def test_index_hints_cannot_hide_edits_from_postflight(self):
        source = self.repo / "module.txt"
        source.write_text("original\n")
        self.commit("subject")
        proof = self.envelope()
        self.assertFalse(self.check(proof))
        index = self.repo / ".git/index"
        for hint in ("assume-unchanged", "skip-worktree"):
            with self.subTest(hint=hint):
                self.git("update-index", "--" + hint, "module.txt")
                source.write_text("unseen edit\n")
                saved = index.read_bytes()
                self.assertTrue(self.check(proof))
                self.assertEqual(index.read_bytes(), saved)
                self.git("update-index", "--no-" + hint, "module.txt")
                self.assertTrue(self.check(proof))
                source.write_text("original\n")
                self.assertFalse(self.check(proof))

    def test_sparse_checkout_does_not_establish_complete_proof(self):
        omitted = self.repo / "other"
        omitted.mkdir()
        (omitted / "module").touch()
        self.commit("sparse fixture")
        self.assertFalse(self.check(self.envelope()))
        self.git("sparse-checkout", "set", "--cone", "--sparse-index", ".reinsly")
        self.assertFalse(omitted.exists())
        for phase in ("preflight", "postflight"):
            self.assertTrue(self.check(self.envelope(phase=phase)))
        self.assertFalse(omitted.exists())

    def test_handoff_cannot_attest_phase_or_override_veto(self):
        facts = dict(scope_id="feature", candidate=self.head, progress="Tests passed",
                     blockers="Review unverified", boundary="Delivery blocked", next_action="inspect evidence")
        options = dict(phase="postflight", scope_id="feature", risk="high", base=self.head,
                       require_session_limit=True)
        with patch.dict(os.environ, CODEX_THREAD_ID="expired", TMPDIR=str(self.root)):
            now = int(time.time())
            limit(session_scope(self.repo.resolve(), "expired", self.config), "enable", now, start=now - 90000)
            for mode in ("required", "advisory"):
                if mode != self.config.get("governance.mode"):
                    self.file.write_text(POLICY.replace("required", mode))
                    self.commit(mode)
                    self.config = resolve(self.repo)
                    options.update(base=self.head)
                    facts.update(candidate=self.head)
                self.proof.write_text(json.dumps(self.envelope("high")))

                def check(**kwargs):
                    return project_report(self.config, self.head, self.proof, **options, **kwargs)

                baseline = check()
                verify = Mock(return_value=True)
                result = check(handoff=facts, verify_handoff=verify)
                self.assertEqual(result.pop("handoff")["status"], "formatted")
                baseline.pop("handoff")
                self.assertEqual(result, baseline)
                self.assertEqual(result["status"], "BLOCKED")
                problems = result["issues"] if mode == "required" else result["warnings"]
                self.assertTrue(any("independent_review" in issue for issue in problems))
                mismatch = check(handoff=dict(facts, scope_id="other"), verify_handoff=verify)
                self.assertEqual(mismatch["handoff"]["status"], "unavailable")
                verify.assert_called_once()

    def test_session_verdict_is_shared_with_cli(self):
        self.proof.write_text(json.dumps(self.envelope()))
        args = ["--candidate", self.head, "--base", self.head, "--phase", "postflight",
                "--risk", "low", "--scope-id", "feature", "--evidence", self.proof]
        options = dict(base=self.head, phase="postflight", risk="low", scope_id="feature")
        now = int(time.time())
        for state in ("active", "due", "disabled", "unknown"):
            with patch.dict(os.environ, CODEX_THREAD_ID=state, TMPDIR=str(self.root)):
                scope = session_scope(self.repo.resolve(), state, self.config)
                if state != "unknown":
                    limit(scope, "enable", now, start=now - (90000 if state == "due" else 10))
                if state == "disabled":
                    limit(scope, "disable", now)
                for required in (False, True):
                    with self.subTest(state=state, required=required):
                        expected = "BLOCKED" if state == "due" or (required and state != "active") else "PASS"
                        cli = self.cli(*args, *(["--require-session-limit"] if required else []))
                        self.assertEqual(cli.returncode, 2 if expected == "BLOCKED" else 0)
                        report = project_report(self.config, self.head, self.proof,
                                                require_session_limit=required, **options)
                        self.assertEqual(report, json.loads(cli.stdout))
                        self.assertEqual(report["session_limit"], state)
                        if not required:
                            self.assertEqual(self.check(self.envelope()), report["issues"])

    def test_false_pass(self):
        data = self.envelope()
        check = data["checks"][0]
        for checks in [[], [check, check], [dict(check, subject="other")], [dict(check, outcome="fail")],
                       [dict(check, outcome="blocked")], [dict(check, outcome="unverified")]]:
            self.assertTrue(self.check(dict(data, checks=checks)))
