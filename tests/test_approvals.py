"""Synthetic operator and native policy probes. Never access real enrollment."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import shipping as gate
import approvals
import native_delivery


class NativePolicy(unittest.TestCase):
    def test_protected_evidence_transport(self):
        adapter = approvals.automated
        with tempfile.TemporaryDirectory() as d, patch.object(adapter.sys, "platform", "darwin"), \
                patch.object(adapter, "INSTALL", Path(d) / "Shipping"), \
                patch.object(adapter, "checkout_path", return_value=Path(d)):
            self.assertIsNone(adapter.provider(Path(d)))
            adapter.INSTALL.symlink_to(d)
            with self.assertRaises(ValueError):
                adapter.provider(Path(d))
        for response in (b"{}", b'{"receipt":1,"receipt":2}', b"0" * 65537):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, response)) as run:
                with self.assertRaises(ValueError):
                    adapter.verify("protected", ROOT, approvals.ORIGIN, {"checks": []}, "verify")
                self.assertEqual(run.call_args.args[0], ["protected", "verify"])
                self.assertEqual(run.call_args.kwargs["env"], {"PATH": "/usr/bin:/bin"})

    def test_branch_lookup_requires_confirmed_absence(self):
        for status in (0, 1, 2, 128, 129):
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], status)):
                self.assertEqual(approvals.absent(ROOT, "refs/heads/feat/fresh"), status == 2)

    def test_legacy_only_when_unenrolled(self):
        with tempfile.TemporaryDirectory() as d, patch.object(approvals.sys, "platform", "darwin"):
            path = Path(d) / "Install"
            with patch.object(approvals, "INSTALL", path):
                self.assertFalse(approvals.enrolled(Path(d)))
                path.symlink_to(d)
                with self.assertRaises(ValueError):
                    approvals.enrolled(Path(d))

    def test_invalid_review_and_origin(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            request = dict(phase="preflight", scope="../escape", checks=["independent_review"])
            with self.assertRaises(ValueError):
                approvals.review(root, request)
            with patch.object(approvals, "enrolled", return_value=True), \
                    patch.object(approvals, "git", return_value=b"other\n"), \
                    patch.object(approvals, "invoke") as op:
                with self.assertRaises(ValueError):
                    approvals.verify(root, root, request)
                op.assert_not_called()

    def test_distinct_authorities(self):
        post = dict(delivery=dict(through="postflight"))
        for action in ("commit", "push", "merge", "pr", "publish"):
            with self.assertRaises(ValueError):
                approvals.permission(post, action)
        post["delivery"].update(through="commit", head="a")
        approvals.permission(post, "commit", "a")
        with self.assertRaises(ValueError):
            approvals.permission(post, "push")
        post["delivery"].update(through="push", old="b")
        for head, old in (("c", "b"), ("a", "d")):
            with self.assertRaises(ValueError):
                approvals.permission(post, "push", head, old)

    def test_uncertain_remote(self):
        with patch.object(subprocess, "check_output", return_value="x abc\ny abc\n"):
            with self.assertRaises(ValueError):
                native_delivery.remote(Path("."), "abc")
        with patch.object(subprocess, "check_output", side_effect=subprocess.TimeoutExpired("git", 30)):
            with self.assertRaises(subprocess.TimeoutExpired):
                native_delivery.remote(Path("."), "abc")

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift host")
    def test_swift(self):
        source = ROOT / "tools/ReinslyApproval"
        with tempfile.TemporaryDirectory() as d:
            common = ["swiftc", "-swift-version", "6", "-warnings-as-errors", source / "Decision.swift"]
            subprocess.run(common + ["-o", Path(d) / "companion", source / "Companion.swift"],
                           check=True, timeout=90)
            subprocess.run(common + ["-o", Path(d) / "trial", source / "Tests/Trials.swift"],
                           check=True, timeout=90)
            subprocess.run([Path(d) / "trial"], check=True, timeout=15)
