import json
import subprocess
from copy import deepcopy

from common import BIN
from test_resources import Fixture
from reinsly.cleanup import evaluate
from reinsly.config import resolve
from reinsly.state import digest
from reinsly.validation import project_report


class Cleanup(Fixture):
    def assess(self, data, proof, **extra):
        args = dict(candidate="revision+delta", scope_id="task", run_id=data["run"],
                    project="runner", verify=lambda **kw: proof)
        return evaluate(self.config, data, **(args | extra))

    def test_closed_zero_needs_independent_proof(self):
        run = self.begin()
        data = run.finalize()
        for value in [None, True, {}, {"status": "pass"}]:
            self.assertEqual(self.assess(data, value)["status"], "BLOCKED")
        proof = {"inventory": digest(data), "observations": {}}
        self.assertEqual(self.assess(data, proof)["status"], "PASS")
        for change in (dict(candidate="other"), dict(scope_id="wrong"), dict(project="wrong")):
            self.assertEqual(self.assess(data, proof, **change)["status"], "BLOCKED")

    def test_cli_required_without_contract(self):
        cmd = [BIN, "--root", self.repo, "validate", "--scope", "project", "--json"]
        result = subprocess.run(cmd + ["--require-cleanup", "--run-id", "1"*32], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["cleanup"]["status"], "BLOCKED")

    def test_bound_verifier_and_mixed_inventory(self):
        run = self.begin()
        key = run.reserve("process")
        run.bind_created(key, "producer", lambda: True, lambda: "absent")
        data = run.finalize()
        proof = dict(inventory=digest(data), observations={key: (digest("producer"), "absent")})
        def verifier(**kw):
            self.assertEqual(kw["root"], self.repo.resolve())
            self.assertEqual(kw["inventory"], digest(data))
            self.assertEqual(kw["revision"], data["revision"])
            return proof
        report = project_report(self.config, "revision+delta", None, require_cleanup=True,
                                cleanup_scope="task", cleanup_project="runner", run_id=run.run_id,
                                verify_cleanup=verifier)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cleanup"]["removed"], 1)
        self.assertNotIn("producer", str(report))
        for change in ({}, {key: True}, {key: (digest("other"), "absent")},
                       {key: (digest("producer"), "custody")}, {key: None, "extra": None}):
            result = self.assess(data, dict(proof, observations=change))
            self.assertEqual(result["status"], "BLOCKED")
            self.assertEqual(result["unverified"], 1)

    def test_malformed_and_partial_inventory(self):
        run = self.begin()
        key = run.reserve("diagnostic")
        run.bind_created(key, "file", lambda: True, lambda: "absent")
        data = run.finalize()
        for patch in [dict(revision=True), dict(state="open"), dict(revision=9), dict(extra=1),
                      dict(schema_version=True), dict(items=data["items"]*2)]:
            altered = data | patch
            self.assertEqual(self.assess(altered, None)["status"], "BLOCKED")
        for patch in [dict(depends=[key]), dict(depends=["other"]), dict(kind="bogus"),
                      dict(kind="release_evidence"), dict(borrowed=True), dict(policy="retain"),
                      dict(identity=None), dict(result="retained"), dict(result="pass")]:
            altered = deepcopy(data)
            altered["items"][0].update(patch)
            self.assertEqual(self.assess(altered, None)["reasons"], ["invalid_record"])

    def test_retention_borrow_and_unresolved_counts(self):
        run = self.begin()
        a = run.reserve("session_defaults", borrowed=True)
        run.bind_borrowed(a, "old", lambda: True, lambda: "original")
        b = run.reserve("release_evidence")
        run.bind_created(b, "signed", self.fail, lambda: "custody")
        c = run.reserve("recording")
        run.bind_created(c, "video", lambda: True, lambda: "present")
        d = run.reserve("process")
        data = run.finalize()
        observations = {a: (digest("old"), "original"), b: (digest("signed"), "custody"),
                        c: (digest("video"), "present"), d: None}
        result = self.assess(data, dict(inventory=digest(data), observations=observations))
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["registered"], 4)
        for field in ("pending", "retained", "restored", "unverified"):
            self.assertEqual(result[field], 1)
        self.assertEqual(result["reasons"], ["process_pending", "recording_unverified"])

    def test_modes_and_veto(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        for mode, expected in (("off", "PASS"), ("advisory", "ADVISORY"), ("required", "BLOCKED")):
            settings.write_text(f'schema_version=1\ncleanup.mode="{mode}"')
            self.config = resolve(self.repo)
            self.assertEqual(project_report(self.config, None, None)["status"], expected)
            if mode != "off":
                self.assertNotIn("cleanup", project_report(self.config, None, None, phase="preflight"))
            self.assertEqual(project_report(self.config, None, None, require_cleanup=True)["status"], "BLOCKED")
            run = self.begin()
            run.finalize()
            result = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                    run_id=run.run_id, cleanup_project="runner", verify_cleanup=lambda **kw: False)
            self.assertEqual(result["status"], "BLOCKED")

    def test_recorded_veto_counts_only_bound_resources(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        settings.write_text('schema_version=1\ncleanup.mode="advisory"')
        self.config = resolve(self.repo)
        run = self.begin(lambda kind, phase: "deny" if (kind, phase) == ("scratch_file", "finalize") else "allow")
        parent = run.reserve("scratch_dir")
        run.bind_created(parent, "folder", self.fail, self.fail)
        child = run.reserve("scratch_file", depends=[parent])
        run.bind_created(child, "file", self.fail, self.fail)
        run.finalize()
        for candidate, count in (("revision+delta", 2), ("different", 0)):
            result = project_report(self.config, candidate, None, cleanup_scope="task",
                                    run_id=run.run_id, cleanup_project="runner")
            report = result["cleanup"]
            self.assertEqual(result["status"], "BLOCKED")
            self.assertFalse(report["inventory_verified"])
            self.assertIn("project_veto", report["reasons"])
            self.assertEqual((report["registered"], report["unverified"]), (count, count))
            classes = {"scratch_dir_unverified", "scratch_file_unverified"}
            self.assertEqual(classes.intersection(report["reasons"]), classes if count else set())

    def test_strict_and_original_failures_survive(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        settings.write_text('schema_version=1\nprofiles=["strict"]\ncleanup.mode="advisory"')
        self.config = resolve(self.repo)
        evidence = self.repo / "proof"
        evidence.write_text(json.dumps(dict(schema_version=1, candidate="revision+delta", status="pass")))
        self.assertEqual(project_report(self.config, "revision+delta", evidence)["status"], "BLOCKED")
        run = self.begin()
        data = run.finalize()
        result = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                run_id=run.run_id, cleanup_project="runner",
                                verify_cleanup=lambda **kw: dict(inventory=digest(data), observations={}))
        self.assertEqual(result["cleanup"]["status"], "PASS")
        self.assertEqual(result["status"], "BLOCKED")

    def test_changes_during_verification_invalidate_pass(self):
        run = self.begin()
        data = run.finalize()
        def drift(**kwargs):
            settings = self.repo / ".reinsly/config.toml"
            settings.parent.mkdir()
            settings.write_text('schema_version=1\ncleanup.mode="required"')
            return dict(inventory=digest(data), observations={})
        result = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                run_id=run.run_id, cleanup_project="runner", verify_cleanup=drift)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["cleanup"]["reasons"], ["binding_changed"])

    def test_callback_failure_cannot_downgrade_a_veto(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        settings.write_text('schema_version=1\ncleanup.mode="advisory"')
        self.config = resolve(self.repo)
        run = self.begin()
        run.finalize()
        def veto(**kwargs):
            raise RuntimeError("private condition")
        result = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                run_id=run.run_id, cleanup_project="runner", verify_cleanup=veto)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("private condition", str(result))

    def test_stale_disabled_config_cannot_skip_required_cleanup(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        for text in ('cleanup.mode="required"', 'cleanup.mode="invalid"'):
            settings.write_text("schema_version=1\n" + text)
            report = project_report(self.config, None, None)
            self.assertEqual(report["status"], "BLOCKED")
            self.assertTrue(report["issues"])

    def test_advisory_cannot_survive_stricter_or_unreadable_policy(self):
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        for updated in ('cleanup.mode="required"', 'cleanup.mode="invalid"'):
            for confirmed in (True, False):
                with self.subTest(updated=updated, confirmed=confirmed):
                    settings.write_text('schema_version=1\ncleanup.mode="advisory"')
                    self.config = resolve(self.repo)
                    run = self.begin()
                    snapshot = run.finalize()

                    def change(**kwargs):
                        settings.write_text("schema_version=1\n" + updated)
                        return dict(inventory=digest(snapshot), observations={}) if confirmed else None

                    report = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                            run_id=run.run_id, cleanup_project="runner", verify_cleanup=change)
                    self.assertEqual(report["status"], "BLOCKED")
                    self.assertEqual(report["cleanup"]["status"], "BLOCKED")
                    self.assertTrue(report["issues"])

    def test_borrowed_defaults_need_original_even_when_retained(self):
        for observed in ("custody", "conflict", "original"):
            with self.subTest(observed=observed):
                run = self.begin(lambda *_: "retain")
                key = run.reserve("session_defaults", borrowed=True)
                actions = []
                run.bind_borrowed(key, "destination", lambda: actions.append("changed"), lambda: observed)
                snapshot = run.finalize()
                self.assertFalse(actions)
                item = snapshot["items"][0]
                self.assertEqual(item["result"], "restored" if observed == "original" else "unverified")
                proof = dict(inventory=digest(snapshot), observations={key: (digest("destination"), observed)})
                self.assertEqual(self.assess(snapshot, proof)["status"], "PASS" if observed == "original" else "BLOCKED")

    def test_forged_borrowed_custody_rejected_even_with_matching_inventory(self):
        run = self.begin()
        key = run.reserve("session_defaults", borrowed=True)
        run.bind_borrowed(key, "old", lambda: True, lambda: "original")
        data = run.finalize()
        data["items"][0].update(policy="retain", result="retained")
        proof = dict(inventory=digest(data), observations={key: (digest("old"), "custody")})
        self.assertEqual(self.assess(data, proof)["reasons"], ["invalid_record"])

    def test_personal_provider_survives_policy_refresh(self):
        personal = {"tools": {"shell": {"provider": "custom"}}}
        self.config = resolve(self.repo, personal)
        personal["tools"]["shell"]["provider"] = "edited"
        run = self.begin()
        data = run.finalize()
        report = project_report(self.config, "revision+delta", None, cleanup_scope="task",
                                run_id=run.run_id, cleanup_project="runner",
                                verify_cleanup=lambda **kw: dict(inventory=digest(data), observations={}))
        self.assertEqual(report["status"], "PASS")

    def test_cli_preserves_personal_provider(self):
        personal = self.root / "preferences.toml"
        personal.write_text('tools.shell.provider="custom"')
        cmd = [BIN, "--root", self.repo, "--personal", personal, "validate", "--scope", "project", "--json"]
        result = subprocess.run(cmd, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout)["status"], "PASS")
