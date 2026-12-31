"""Disposable bundle and enrollment trials. No signing credentials or live profiles."""
import datetime as dt
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT

sys.path.insert(0, str(ROOT / "tools/ReinslyApproval"))
import enroll
import approval_bundle as bundle
sys.path.insert(0, str(ROOT / "scripts"))
import approvals

TEAM = "TEAMCODE00"
IDENTIFIER = "org.example.demo"
PROFILE = dict(binary="a"*64, checkout="/trial", epoch="b"*64, exclusive="verified",
               expires="2000000000", identifier=IDENTIFIER, info="c"*64, provision="d"*64,
               resources="e"*64, team=TEAM, uid="501", key="pending")
FINGERPRINT = "f"*64


class Enrollment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app = self.root / bundle.APP.name

    def test_provisioning(self):
        valid = dict(TeamIdentifier=[TEAM], ProvisionsAllDevices=True, Platform=["OSX"],
                     Entitlements=bundle.entitlements(TEAM, IDENTIFIER),
                     ExpirationDate=dt.datetime(2099, 1, 1))
        bundle.validate_profile(valid, TEAM, IDENTIFIER)
        for change in (dict(TeamIdentifier=["OTHER"]), dict(ProvisionsAllDevices=False),
                       dict(ExpirationDate=dt.datetime(2020, 1, 1)), dict(Platform=["iOS"]),
                       dict(Entitlements=bundle.entitlements(TEAM, "*")),
                       dict(Entitlements=bundle.entitlements(TEAM, "org.example.unrelated"))):
            with self.assertRaises(ValueError):
                bundle.validate_profile(dict(valid, **change), TEAM, IDENTIFIER)

    @unittest.skipUnless(sys.platform == "darwin", "Darwin filesystem spelling")
    def test_checkout_case_alias(self):
        checkout = self.root / "TrialRepo"
        (checkout / ".git").mkdir(parents=True)
        alias = checkout.with_name("trialrepo")
        if not alias.exists():
            self.skipTest("Case-sensitive volume")
        self.assertTrue(checkout.samefile(alias))
        with patch.object(enroll, "INSTALL", self.root), patch.object(approvals, "INSTALL", self.root), \
                patch.object(approvals, "protected"), patch.object(enroll, "admin_path"), \
                patch.object(bundle, "admin_path"):
            target = enroll.policy_path(checkout)
            target.parent.mkdir()
            target.touch()
            self.assertTrue(approvals.enrolled(checkout))
            self.assertTrue(approvals.enrolled(alias))
            with self.assertRaises(ValueError):
                enroll.policy_path(alias)
            target.unlink()
            legacy = self.root / bundle.sha(os.fsencode(alias))
            legacy.write_text(json.dumps({"checkout": str(alias)}))
            for spelling in (checkout, alias):
                with self.assertRaisesRegex(ValueError, "migration"):
                    approvals.enrolled(spelling)
            with self.assertRaisesRegex(ValueError, "migration"):
                enroll.policy_path(checkout)

    @unittest.skipUnless(sys.platform == "darwin", "Darwin filesystem spelling")
    def test_alternate_output_path(self):
        checkout = self.root / "SourceRepo"
        source = checkout / "tools/ReinslyApproval"
        source.mkdir(parents=True)
        alias = checkout.with_name("sourcerepo")
        if not alias.exists():
            self.skipTest("Case-sensitive volume")
        with patch.object(enroll, "SOURCE", source), self.assertRaises(ValueError):
            enroll.private_folder(alias / "output")
        self.assertFalse((checkout / "output").exists())

    def test_layout_and_pins(self):
        for part in bundle.FILES.values():
            path = self.app / part
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
            path.chmod(0o700)
        bundle.layout(self.app, False)
        path = self.app / bundle.FILES["provision"]
        path.unlink()
        with self.assertRaises(ValueError):
            bundle.layout(self.app, False)
        path.symlink_to(self.app / bundle.FILES["info"])
        with self.assertRaises(ValueError):
            bundle.layout(self.app, False)
        with patch.object(bundle, "verify", return_value={"binary": PROFILE["binary"],
                                                          "provision": "changed"}):
            with self.assertRaises(ValueError):
                bundle.installed_binary(PROFILE)

    def test_unrelated_private_enrollment(self):
        owner = self.root / "owner"
        owner.mkdir()
        other = self.root / "other"
        other.mkdir()
        record = bundle.profile_path(self.root, owner)
        self.assertEqual(record.name, "v1.json")
        self.assertEqual(record.parent.name, bundle.sha(os.fsencode(owner)))
        record.parent.mkdir()
        # The previous detector probes this exact location and requires a
        # regular file, so it must fail closed before it could return False.
        with self.assertRaises(ValueError):
            bundle.admin_path(record.parent)
        record.touch(mode=0)
        with patch.object(approvals.sys, "platform", "darwin"), \
                patch.object(approvals, "INSTALL", self.root), patch.object(approvals, "protected"), \
                patch.object(approvals, "checkout_path", return_value=other), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("read private record")):
            self.assertFalse(approvals.enrolled(other))

    def test_binding_matches_swift(self):
        expected = "703ce62f1ff577d75f3985eb4143c6efa2e639e9ca2fb09c7d70f8aa5adf208f"
        self.assertEqual(enroll.binding(PROFILE), expected)
        for k in PROFILE:
            altered = dict(PROFILE, **{k: "changed"})
            self.assertEqual(enroll.binding(altered) == expected, k == "key")

    def test_create_only_and_finalization(self):
        args = SimpleNamespace(state=self.root, checkout=self.root, binding=enroll.binding(PROFILE),
                               fingerprint=FINGERPRINT)
        path = self.root / "pending.json"
        enroll.write(path, json.dumps(PROFILE).encode())
        path.chmod(0o600)
        with self.assertRaises(FileExistsError):
            enroll.write(path, b"overwrite")
        with patch.object(enroll, "pending") as pending, patch.object(enroll, "confirm") as confirm:
            pending.return_value = (dict(PROFILE, epoch="9"*64), args.binding, None)
            with self.assertRaises(ValueError):
                enroll.finalize(args)
            confirm.assert_not_called()
            pending.return_value = (PROFILE, args.binding, None)
            confirm.side_effect = ValueError("Cancelled")
            with self.assertRaises(ValueError):
                enroll.finalize(args)
            active = self.root / "active.json"
            self.assertFalse(active.exists())
            confirm.side_effect = None
            enroll.finalize(args)
            self.assertEqual(json.loads(active.read_bytes()), dict(PROFILE, key=FINGERPRINT))
            with self.assertRaises(FileExistsError):
                enroll.finalize(args)

    def test_owner_binding_and_ambiguous_response(self):
        record = dict(PROFILE, uid=str(os.getuid()))
        token = enroll.binding(record)
        args = SimpleNamespace(binding="wrong", checkout=self.root)
        with patch.object(enroll, "pending", return_value=(record, token, "/fixture")), \
                patch.object(enroll, "confirm"), patch.object(subprocess, "run") as run:
            with self.assertRaises(ValueError):
                enroll.enroll(args)
            run.assert_not_called()
            args.binding = token
            run.return_value.stdout = b"ambiguous\n"
            with self.assertRaises(ValueError):
                enroll.enroll(args)
            run.assert_called_once()

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift host")
    def test_disposable_bundle_rejects_ad_hoc_signature(self):
        out = self.root / "output"
        app = enroll.build(out, IDENTIFIER)
        with self.assertRaises(FileExistsError):
            enroll.build(out, IDENTIFIER)
        self.assertEqual(plistlib.loads((app / bundle.FILES["info"]).read_bytes()),
                         bundle.metadata(IDENTIFIER))
        profile = app / bundle.FILES["provision"]
        profile.write_bytes(b"synthetic")
        entitlements = bundle.entitlements(TEAM, IDENTIFIER)
        claims = out / "claims.plist"
        claims.write_bytes(plistlib.dumps(entitlements))
        bundle.run("/usr/bin/codesign", "--force", "--sign", "-", "--options", "runtime",
                   "--entitlements", claims, app)
        bundle.layout(app, False)
        self.assertEqual(plistlib.loads(bundle.run("/usr/bin/codesign", "-d", "--entitlements",
                                                  "-", "--xml", app)), entitlements)
        with self.assertRaises(subprocess.CalledProcessError):
            bundle.verify(app, TEAM, IDENTIFIER, installed=False)
