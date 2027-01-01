"""Synthetic App Store Connect checks. No Apple network or real account files."""

import base64
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from common import APPLE

spec = importlib.util.spec_from_file_location("apple_reads", APPLE / "app_store_connect.py")
asc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asc)
BUNDLE = "com.example.product"
TEAM = {"ASC_ISSUER_ID": "00000000-0000-0000-0000-000000000001", "ASC_KEY_ID": "EXAMPLE123"}


def item(kind, uid, **attributes):
    return dict(type=kind, id=uid, attributes=attributes)


def link(kind, uid):
    return dict(data=dict(type=kind, id=uid))


def inventory(data, **extra):
    return dict(data=data, meta=dict(paging=dict(total=len(data))), **extra)


class Reader(unittest.TestCase):
    def setUp(self):
        self.app = item("apps", "101", bundleId=BUNDLE)
        self.pages = {"/v1/apps?filter[bundleId]=" + BUNDLE: inventory([self.app])}

    def test_contradictory_paging_never_implies_complete_evidence(self):
        for bad in (None, [], [{"total": 2}], "total", 1):
            with self.subTest(paging=bad), self.assertRaises(ValueError):
                asc.rows(dict(data=[self.app], meta=dict(paging=bad)), "apps")
        for kind in ("apps", "appStoreVersions", "builds", "ciBuildRuns"):
            recent = kind == "ciBuildRuns"
            for count in (0, 1, 50 if recent else 200):
                data = [item(kind, str(n)) for n in range(count)]
                for incomplete in ({}, {"links": {}}, {"meta": {"paging": {"limit": 200}}}):
                    with self.subTest(kind=kind, count=count), self.assertRaises(ValueError):
                        asc.rows(dict(data=data, **incomplete), kind, recent)
            page = dict(data=[item(kind, "a")], meta=dict(paging=dict(total=1, limit=50)))
            self.assertEqual(asc.rows(page, kind, recent), page["data"])
            for total in (0, 2, True, -1, "1"):
                page["meta"]["paging"]["total"] = total
                with self.subTest(kind=kind, total=total), self.assertRaises(ValueError):
                    asc.rows(page, kind, recent)
            page["links"] = dict(next="more")
            page["meta"]["paging"]["total"] = 1
            with self.assertRaises(ValueError):
                asc.rows(page, kind, recent)

    def test_versions_are_exact_and_complete(self):
        row = item("appStoreVersions", "1", platform="IOS", versionString="1.0",
                   appVersionState="READY_FOR_DISTRIBUTION", copyright="unrelated")
        row["relationships"] = dict(app=link("apps", "101"))
        page = self.pages["/v1/apps/101/appStoreVersions?include=app&limit=200"] = inventory([row])
        self.assertEqual(asc.report("versions", BUNDLE, self.pages.__getitem__),
                         [dict(platform="IOS", versionString="1.0", id="1", appVersionState="READY_FOR_DISTRIBUTION")])
        row["relationships"]["app"] = link("apps", "other")
        with self.assertRaises(ValueError):
            asc.report("versions", BUNDLE, self.pages.__getitem__)
        row["relationships"]["app"] = link("apps", "101")
        page["links"] = {"next": "another"}
        with self.assertRaises(ValueError):
            asc.report("versions", BUNDLE, self.pages.__getitem__)
        for bundle in ("a.b/other", "x?y", "../app", "com.apple&other=1"):
            with self.assertRaises(ValueError):
                asc.report("versions", bundle, self.fail)
        for apps in ([], [self.app, self.app], [item("apps", "101", bundleId="other")],
                     [item("apps", "../escape", bundleId=BUNDLE)]):
            with self.assertRaises(ValueError):
                asc.report("builds", BUNDLE, lambda _: inventory(apps))

    def test_build_identity(self):
        version = item("preReleaseVersions", "v", platform="MAC_OS", version="1.0.0")
        build = item("builds", "b", expired=False, version="42", processingState="VALID",
                     buildAudienceType="APP_STORE_ELIGIBLE")
        build["relationships"] = dict(app=link("apps", "101"), preReleaseVersion=link("preReleaseVersions", "v"))
        route = "/v1/builds?filter[app]=101&filter[expired]=false&include=app,preReleaseVersion&limit=200"
        self.pages[route] = inventory([build], included=[self.app, version])
        result, = asc.report("builds", BUNDLE, self.pages.__getitem__)
        self.assertEqual((result["marketingVersion"], result["version"]), ("1.0.0", "42"))
        inline = dict(version, relationships=dict(app=link("apps", "foreign")))
        build["relationships"]["preReleaseVersion"]["data"] = inline
        with self.assertRaises(ValueError):
            asc.report("builds", BUNDLE, self.pages.__getitem__)
        build["relationships"]["preReleaseVersion"] = link("preReleaseVersions", "v")
        for other in (link("apps", "102"), link("wrong", "101"), dict(data=None)):
            version["relationships"] = dict(app=other)
            with self.assertRaises(ValueError):
                asc.report("builds", BUNDLE, self.pages.__getitem__)
        version["relationships"] = dict(app=link("apps", "101"))
        for conflict in (item("apps", "102", bundleId=BUNDLE), item("apps", "101", bundleId="other"),
                         version, item("ciProducts", "foreign")):
            self.pages[route]["included"] = [version, conflict]
            with self.assertRaises(ValueError):
                asc.report("builds", BUNDLE, self.pages.__getitem__)
        self.pages[route]["included"] = [self.app, version]
        self.assertEqual(len(asc.report("builds", BUNDLE, self.pages.__getitem__)), 1)
        build["relationships"]["app"] = link("apps", "102")
        with self.assertRaises(ValueError):
            asc.report("builds", BUNDLE, self.pages.__getitem__)

    def test_cloud_window_without_total(self):
        product = dict(item("ciProducts", "p"), relationships=dict(app=link("apps", "101")))
        self.pages["/v1/apps/101/ciProduct?include=app"] = dict(data=product)
        route = "/v1/ciProducts/p/buildRuns?include=product&sort=-number&limit=50"
        links = {"self": "https://api.appstoreconnect.apple.com" + route}
        page = self.pages[route] = dict(links=links, meta=dict(paging=dict(limit=50)), included=[product])
        for count in (0, 3, 50):
            page["data"] = [
                dict(item("ciBuildRuns", str(n), number=n, executionProgress="COMPLETE"),
                     relationships=dict(product=link("ciProducts", "p")))
                for n in range(count, 0, -1)
            ]
            result = asc.report("runs", BUNDLE, self.pages.__getitem__)
            self.assertEqual(len(result["runs"]), count)
            self.assertIs(result["more"], False)
        for container, key in ((links, "next"), (page["meta"]["paging"], "nextCursor")):
            container[key] = "opaque"
            self.assertIs(asc.report("runs", BUNDLE, self.pages.__getitem__)["more"], True)
            del container[key]

    def test_cloud_paging_exception_is_bounded(self):
        data = [item("ciBuildRuns", str(n)) for n in range(3)]
        links = {"self": "https://api.appstoreconnect.apple.com/v1/ciProducts/p/buildRuns"}
        for paging in ({}, {"limit": 2}, {"limit": 51}, {"limit": True}, {"limit": "3"},
                       {"limit": 3, "total": None}, {"limit": 3, "total": 4},
                       {"limit": 3, "total": 3, "nextCursor": "more"},
                       {"limit": 3, "nextCursor": False}, {"limit": 3, "nextCursor": " "}):
            with self.subTest(paging=paging), self.assertRaises(ValueError):
                asc.rows(dict(data=data, links=links, meta=dict(paging=paging)), "ciBuildRuns", recent=True)
        for bad in ({}, {"self": " "}, {"self": False}, dict(links, next=""), dict(links, prev="older")):
            with self.subTest(links=bad), self.assertRaises(ValueError):
                asc.rows(dict(data=data, links=bad, meta=dict(paging=dict(limit=50))), "ciBuildRuns", recent=True)
        for kind in ("apps", "appStoreVersions", "builds"):
            for paging in (dict(limit=50), dict(limit=50, total=1, nextCursor="more")):
                with self.subTest(kind=kind, paging=paging), self.assertRaises(ValueError):
                    asc.rows(dict(data=[item(kind, "1")], links=links, meta=dict(paging=paging)), kind)

    def test_cloud_binding(self):
        product = item("ciProducts", "p")
        product["relationships"] = dict(app=link("apps", "101"))
        self.pages["/v1/apps/101/ciProduct?include=app"] = dict(data=product, errors=[{"status": "403"}])
        # No build-runs response exists yet. Any subsequent GET would fail with KeyError.
        with self.assertRaises(ValueError):
            asc.report("runs", BUNDLE, self.pages.__getitem__)
        self.pages["/v1/apps/101/ciProduct?include=app"] = dict(data=product)
        run = item("ciBuildRuns", "r", number=7, executionProgress="RUNNING")
        run["relationships"] = dict(product=link("ciProducts", "p"))
        route = "/v1/ciProducts/p/buildRuns?include=product&sort=-number&limit=50"
        self.pages[route] = dict(data=[run], included=[product])
        with self.assertRaises(ValueError):
            asc.report("runs", BUNDLE, self.pages.__getitem__)
        self.pages[route] = inventory([run], included=[product])
        self.assertFalse(asc.report("runs", BUNDLE, self.pages.__getitem__)["more"])
        newer = dict(run, id="new", attributes=dict(number=9, executionProgress="COMPLETE"))
        self.pages[route] = inventory([newer, run], included=[product])
        result = asc.report("runs", BUNDLE, self.pages.__getitem__)
        self.assertEqual([row["number"] for row in result["runs"]], [9, 7])
        for other in (newer, dict(run, id="ambiguous")):
            self.pages[route] = inventory([run, other], included=[product])
            with self.assertRaises(ValueError):
                asc.report("runs", BUNDLE, self.pages.__getitem__)
        self.pages[route] = dict(data=[run], included=[product], links=dict(next="untrusted"), meta=dict(paging=dict(total=2)))
        self.assertTrue(asc.report("runs", BUNDLE, self.pages.__getitem__)["more"])
        for conflict in (item("ciProducts", "different"),
                         dict(item("ciProducts", "p"), relationships=dict(app=link("apps", "other")))):
            self.pages[route]["included"] = [conflict]
            with self.assertRaises(ValueError):
                asc.report("runs", BUNDLE, self.pages.__getitem__)
        self.pages[route]["included"] = [product]
        inline = dict(product, relationships=dict(app=link("apps", "foreign")))
        for other in (link("ciProducts", "other"), dict(data=inline)):
            run["relationships"]["product"] = other
            with self.assertRaises(ValueError):
                asc.report("runs", BUNDLE, self.pages.__getitem__)
        run["relationships"]["product"] = link("ciProducts", "p")
        product["relationships"]["app"] = link("apps", "foreign")
        with self.assertRaises(ValueError):
            asc.report("runs", BUNDLE, self.pages.__getitem__)

    def test_no_redirects_or_error_bodies(self):
        with patch.object(asc, "HTTPSConnection") as connect, patch.object(asc, "authorization", return_value="mock"):
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 302
            with self.assertRaises(ValueError):
                asc.read(None, "/v1/apps")
            self.assertEqual(connect.call_args.args[0], "api.appstoreconnect.apple.com")
            conn.request.assert_called_once_with("GET", "/v1/apps", headers={"Authorization": "mock"})
            response.read.assert_not_called()
            conn.close.assert_called_once()

    def test_inherited_trust_store_cannot_add_a_root(self):
        with tempfile.TemporaryDirectory() as folder:
            ca = Path(folder) / "fixture.pem"
            conf = Path(folder) / "fixture.cnf"
            conf.write_text("[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n"
                            "[dn]\nCN=Fixture\n[ext]\nbasicConstraints=critical,CA:TRUE\n")
            subprocess.run(["/usr/bin/openssl", "req", "-x509", "-config", conf, "-newkey", "rsa:2048",
                            "-nodes", "-keyout", os.devnull, "-out", ca, "-days", "1"],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            with patch.dict(os.environ, SSL_CERT_FILE=str(ca), SSL_CERT_DIR=folder), \
                    patch.object(asc, "HTTPSConnection") as connect, \
                    patch.object(asc, "authorization", return_value="mock"):
                response = connect.return_value.getresponse.return_value
                response.status, response.length = 200, 2
                response.read.return_value = b"{}"
                self.assertEqual(asc.read(None, "/v1/apps"), {})
                context = connect.call_args.kwargs["context"]
                self.assertTrue(context.check_hostname)
                self.assertEqual(context.verify_mode, asc.ssl.CERT_REQUIRED)
                roots = context.get_ca_certs(binary_form=True)
                self.assertTrue(roots)
                self.assertNotIn(asc.ssl.PEM_cert_to_DER_cert(ca.read_text()), roots)


@unittest.skipUnless(sys.platform == "darwin", "macOS credential storage and signer")
class Credentials(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name)
        root = home / ".appstoreconnect"
        root.mkdir(mode=0o700)
        keys = root / "private_keys"
        keys.mkdir(mode=0o700)
        self.path = keys / "AuthKey_EXAMPLE123.p8"
        self.config = root / "reinsly.json"
        self.config.write_text(json.dumps(TEAM))
        self.config.chmod(0o600)
        self.enterContext(patch.object(asc.pwd, "getpwuid")).return_value.pw_dir = str(home)

    def test_reject_unsafe_inputs_before_signing(self):
        with patch.object(asc, "openssl") as signer:
            self.path.write_text("fixture")
            self.path.chmod(0o644)
            with self.assertRaises(ValueError), asc.credentials():
                self.fail()
            self.path.unlink()
            self.path.symlink_to(self.config)
            with self.assertRaises(OSError), asc.credentials():
                self.fail()
            self.config.write_text(json.dumps(dict(TEAM, ASC_KEY_ID="../escape")))
            with self.assertRaises(ValueError), asc.credentials():
                self.fail()
            self.config.write_text('{"ASC_KEY_ID":"x","ASC_KEY_ID":"y"}')
            with self.assertRaises(ValueError), asc.credentials():
                self.fail()
            signer.assert_not_called()

    def test_extended_acl_rejected_on_private_file_and_directory(self):
        self.path.write_text("synthetic")
        self.path.chmod(0o600)
        for target, grant in ((self.path, "read"), (self.path.parent, "search")):
            with self.subTest(grant=grant), patch.object(asc, "openssl") as signer:
                subprocess.run(["/bin/chmod", "+a", "everyone allow " + grant, target], check=True)
                self.assertFalse(target.stat().st_mode & 0o077)
                with self.assertRaisesRegex(ValueError, "Extended ACL"), asc.credentials():
                    self.fail()
                signer.assert_not_called()
                subprocess.run(["/bin/chmod", "-N", target], check=True)

    def test_system_signer_scopes_and_verifies_synthetic_key(self):
        def run(*args, data=b""):
            return subprocess.run(["/usr/bin/openssl", *args], check=True, input=data,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout

        run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", self.path)
        self.path.chmod(0o600)
        route = "/v1/apps?filter[bundleId]=" + BUNDLE
        with asc.credentials() as auth:
            token = asc.authorization(auth, route).removeprefix("Bearer ")
        message, encoded = token.rsplit(".", 1)
        claims = json.loads(base64.urlsafe_b64decode(message.split(".")[1] + "=="))
        self.assertEqual(claims["scope"], ["GET " + route])
        self.assertEqual(claims["exp"] - claims["iat"], 120)
        signature = base64.urlsafe_b64decode(encoded + "==")
        self.assertEqual(len(signature), 64)
        parts = b""
        for raw in (signature[:32], signature[32:]):
            value = raw.lstrip(b"\0")
            if value[0] >= 128:
                value = b"\0" + value
            parts += bytes([2, len(value)]) + value
        sig = self.path.with_suffix(".sig")
        sig.write_bytes(bytes([48, len(parts)]) + parts)
        run("dgst", "-sha256", "-prverify", self.path, "-signature", sig, data=message.encode())
