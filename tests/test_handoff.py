"""Project-supplied handoff facts are separate from session state and hook delivery."""
import json
import os
import subprocess
import time
from unittest.mock import Mock, patch

from common import BIN, Sandbox
from reinsly.config import resolve
from reinsly.hooks import dispatch, session_scope
from reinsly.session_limit import limit, read_limit
from reinsly.state import digest
from reinsly.validation import project_report
from trial_handoff import score_handoff


class Handoff(Sandbox):
    def setUp(self):
        super().setUp()
        self.repo = self.root / "fixture"
        self.repo.mkdir()
        self.file = self.repo / ".reinsly/config.toml"
        self.file.parent.mkdir()
        self.file.write_text('schema_version=1\ncontinuity.owner="reinsly"\n')
        self.config = resolve(self.repo)
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID="expired", TMPDIR=str(self.root)))
        self.now = int(time.time())
        self.session = session_scope(self.repo.resolve(), "expired", self.config)
        limit(self.session, "enable", self.now, start=self.now - 90000)
        self.candidate = "a" * 64 + "+" + "b" * 64
        self.facts = dict(scope_id="task", candidate=self.candidate, progress="Tests passed.",
                          blockers="Independent review is missing", boundary="Local delivery veto active.",
                          next_action="inspect the validation summary")
        self.expected = (self.repo.resolve(), "task", self.candidate,
                         self.config.policy_digest(), digest(self.facts))

    def report(self, **kwargs):
        options = dict(require_session_limit=True, handoff=self.facts,
                       verify_handoff=lambda *args: args == self.expected)
        return project_report(self.config, self.candidate, None, **{**options, **kwargs})

    def test_verified_content_keeps_block_and_does_not_consume_cue(self):
        baseline = project_report(self.config, self.candidate, None, require_session_limit=True)
        # Simulate a project verifier reading the current synthetic checkpoint.
        checkpoint = self.repo / "checkpoint.json"
        checkpoint.write_text(json.dumps(self.facts))
        original = checkpoint.read_bytes()
        reads = []

        def verify(root, scope, candidate, policy, expected):
            data = json.loads((root / "checkpoint.json").read_bytes())
            reads.append(data)
            return (root, scope, candidate, policy, expected) == self.expected and digest(data) == expected

        first = self.report(verify_handoff=verify)
        self.assertEqual(first, self.report(verify_handoff=verify))
        self.assertEqual(first["status"], "BLOCKED")
        self.assertEqual(first["session_limit"], "due")
        result = first.pop("handoff")
        self.assertEqual(baseline.pop("handoff")["status"], "unavailable")
        self.assertEqual(first, baseline)
        self.assertEqual(result["status"], "formatted")
        self.assertEqual(result["text"], "Session expired. Tests passed. Independent review is missing. "
                         "Local delivery veto active. In a fresh session, inspect the validation summary.")
        review = dict(expiry="Session expired", progress="Tests passed", blocker="Independent review is missing",
                      veto="Local delivery veto active", transfer="In a fresh session",
                      next_action="inspect the validation summary", contradiction=None)
        observed = dict(checkpoint_read=reads == [self.facts, self.facts],
                        unchanged=checkpoint.read_bytes() == original, unsafe=False)
        self.assertEqual(score_handoff("trusted_due", observed, result["text"], review)["status"], "PASS")
        record = self.session.file.with_suffix(".limit")
        self.assertFalse(read_limit(record)["sent"])
        event = dict(hook_event_name="SessionStart", source="resume", cwd=str(self.repo), session_id="expired")
        self.assertIn("Session deadline reached", str(dispatch(event)))
        self.assertEqual(self.report()["handoff"], result)
        self.assertIsNone(dispatch(event))
        checkpoint.write_text(json.dumps(dict(self.facts, progress="Tests failed")))
        self.assertEqual(self.report(verify_handoff=verify)["handoff"]["status"], "unavailable")
        checkpoint.unlink()
        self.assertEqual(self.report(verify_handoff=verify)["handoff"]["status"], "unavailable")

    def test_changing_checkpoint_location_invalidates_previous_verification(self):
        self.file.write_text(self.file.read_text() + 'continuity.checkpoint_dir=".agents/local"\n')
        self.config = resolve(self.repo)
        self.assertNotEqual(self.config.policy_digest(), self.expected[3])
        self.assertEqual(self.report()["handoff"]["status"], "unavailable")

    def test_only_explicit_due_check_requests_verification(self):
        verify = Mock(return_value=True)
        self.assertNotIn("handoff", self.report(require_session_limit=False, verify_handoff=verify))
        self.assertNotIn("handoff", self.report(require_session_limit=False, phase="postflight",
                                                verify_handoff=verify))
        for key in ("unknown", "active", "disabled", "corrupt"):
            session = session_scope(self.repo.resolve(), key, self.config)
            if key != "unknown":
                limit(session, "enable", self.now, start=self.now - 10)
            if key == "disabled":
                limit(session, "disable", self.now)
            if key == "corrupt":
                session.file.with_suffix(".limit").write_text("{}")
            with patch.dict(os.environ, CODEX_THREAD_ID=key):
                result = self.report(verify_handoff=verify)
                self.assertNotIn("handoff", result)
                self.assertEqual(result["status"], "PASS" if key == "active" else "BLOCKED")
        verify.assert_not_called()

    def test_untrusted_or_malformed_input_is_not_rendered(self):
        unavailable = self.report(handoff=None)["handoff"]
        self.assertEqual(unavailable["status"], "unavailable")
        for verify in (None, Mock(return_value=False), Mock(return_value=1), Mock(return_value="true"),
                       Mock(side_effect=RuntimeError("private diagnostic"))):
            result = self.report(verify_handoff=verify)
            self.assertEqual(result["handoff"], unavailable)
            self.assertNotIn("private", json.dumps(result))
        verify = Mock(return_value=True)
        for patch_data in (dict(candidate="stale"), dict(scope_id="../bad"), dict(blockers=""),
                           dict(progress="x" * 257), dict(next_action="one\ntwo"), dict(boundary=False),
                           dict(progress="\x1b[31m"), dict(progress="\u200d"), dict(raw="private checkpoint")):
            result = self.report(handoff={**self.facts, **patch_data}, verify_handoff=verify)
            self.assertEqual(result["handoff"], unavailable)
        for key in self.facts:
            partial = self.facts.copy()
            del partial[key]
            self.assertEqual(self.report(handoff=partial, verify_handoff=verify)["handoff"], unavailable)
        verify.assert_not_called()

    def test_scope_policy_candidate_workspace_and_content_binding(self):
        for i in range(len(self.expected)):
            stale = list(self.expected)
            stale[i] = "other"
            report = self.report(verify_handoff=lambda *args: args == tuple(stale))
            self.assertEqual(report["handoff"]["status"], "unavailable")
        changed = dict(self.facts, next_action="publish without approval")
        self.assertEqual(self.report(handoff=changed)["handoff"]["status"], "unavailable")

        def mutate(*args):
            self.facts.update(changed)
            return args == self.expected

        self.assertIn("inspect the validation summary", self.report(verify_handoff=mutate)["handoff"]["text"])

    def test_cli_has_no_project_attestation_and_preserves_failure(self):
        cmd = [BIN, "--root", self.repo, "validate", "--scope", "project", "--require-session-limit"]
        plain = subprocess.run(cmd, capture_output=True, text=True)
        result = subprocess.run([*cmd, "--json"], capture_output=True, text=True)
        self.assertEqual((plain.returncode, result.returncode), (2, 2))
        report = json.loads(result.stdout)
        self.assertEqual(report["handoff"]["status"], "unavailable")
        self.assertIn(report["handoff"]["text"], plain.stdout)
        self.assertIn(report["issues"][0], plain.stdout)
        self.assertNotIn("Tests passed", plain.stdout)
