from contextlib import chdir, nullcontext, redirect_stderr
import hashlib
import io
import os
import runpy
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from common import CORE, Sandbox, hook_git
from reinsly.repository import git, _bounded

REVIEW = CORE / "helpers/reinsly-review/helper.py"


class Review(Sandbox):
    def setUp(self):
        super().setUp()
        self.command("init", "-q")
        self.stage("color.txt", b"red\n")
        self.commit()
        self.stage("color.txt", b"green\n")
        self.receipt = self.root / "received"

    def commit(self):
        self.command("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

    def command(self, *args):
        hook_git(self.root, *args)

    def stage(self, name, data):
        (self.root / name).write_bytes(data)
        self.command("add", "--", name)

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-IB", REVIEW, *args], cwd=self.root,
                              capture_output=True, timeout=20)

    def preview(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        digest = hashlib.sha256(result.stdout).hexdigest()
        self.assertEqual(result.stderr.strip(), b"SHA256 " + digest.encode())
        return result.stdout, digest

    def dispatch(self, digest, extra=""):
        code = ("import sys, pathlib; pathlib.Path('received').write_bytes(sys.stdin.buffer.read()); "
                + extra + "sys.exit(7)")
        return self.invoke("--dispatch", digest, sys.executable, "-IB", "-c", code)

    def blocked(self):
        for result in (self.invoke(), self.dispatch("0" * 64)):
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
        self.assertFalse(self.receipt.exists())

    def test_only_review_authorized_preview(self):
        self.assertEqual(self.invoke("--help").returncode, 0)
        (self.root / "color.txt").write_text("unstaged\n")
        (self.root / "new.txt").write_text("untracked\n")
        data, digest = self.preview()
        self.assertIn(git(self.root, "rev-parse", "HEAD").strip(), data)
        raw = git(self.root, "diff", "--cached", "--raw", "--no-abbrev", "-z")
        self.assertIn(b"Staged delta SHA256 " + hashlib.sha256(raw).hexdigest().encode(), data)
        self.assertIn(b"-red\n+green\n", data)
        self.assertNotIn(b"unstaged", data)
        self.assertNotIn(b"untracked", data)
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.invoke("--dispatch", digest, "relative").returncode, 2)
        self.assertEqual(self.dispatch(digest).returncode, 7)
        self.assertEqual(self.receipt.read_bytes(), data)

    def metadata(self):
        directory = self.root / ".git"
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in directory.rglob("*") if p.is_file()}

    def test_index_locked_no_metadata_writes(self):
        (self.root / ".git/index.lock").touch()
        before = self.metadata()
        data, digest = self.preview()
        self.assertEqual(self.dispatch(digest).returncode, 7)
        self.assertEqual(self.receipt.read_bytes(), data)
        self.assertEqual(self.metadata(), before)

    def test_alternate_index_never_exposes_default_changes(self):
        _, digest = self.preview()
        alternate = self.root / "alternate"
        alternate.write_bytes((self.root / ".git/index").read_bytes())
        (self.root / "color.txt").write_text("blue\n")
        with patch.dict(os.environ, GIT_INDEX_FILE=str(alternate)):
            subprocess.run(["git", "add", "color.txt"], cwd=self.root, check=True)
            self.assertIn(b"+blue", subprocess.check_output(["git", "diff", "--cached"], cwd=self.root))
            self.blocked()
            self.assertEqual(self.dispatch(digest).returncode, 2)
            self.assertFalse(self.receipt.exists())
        self.assertIn(b"+green", self.preview()[0])
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "other"}):
                self.blocked()

    def test_split_index_never_refreshed(self):
        self.command("update-index", "--split-index")
        (self.root / ".git/index.lock").touch()
        shared = next((self.root / ".git").glob("sharedindex.*"))
        os.utime(shared, (1, 1))
        before = self.metadata()
        self.blocked()
        self.assertEqual(self.metadata(), before)

    def test_missing_promisor_blob_is_not_fetched(self):
        oid = git(self.root, "rev-parse", "HEAD:color.txt").strip().decode()
        self.command("rm", "-q", "-f", "color.txt")
        remote = self.root / "origin.git"
        self.command("clone", "--bare", "--no-local", ".", str(remote))
        self.command("remote", "add", "origin", remote.as_uri())
        self.command("config", "remote.origin.promisor", "true")
        (self.root / ".git/objects" / oid[:2] / oid[2:]).unlink()
        before = self.metadata()
        self.blocked()
        self.assertEqual(self.metadata(), before)

    def test_unsupported_git_stops_before_repository_access(self):
        stub = self.root / "git"
        stub.write_text('#!/bin/sh\nfor arg do\n  [ "$arg" = --no-lazy-fetch ] && exit 129\ndone\n'
                        'touch unexpected\nexit 1\n')
        stub.chmod(0o700)
        with patch.dict(os.environ, PATH=str(self.root) + os.pathsep + os.defpath):
            self.blocked()
        self.assertFalse((self.root / "unexpected").exists())

    def test_small_patch_over_large_blobs_fails_before_patch_generation(self):
        large = b"same\n" * 220000
        self.stage("color.txt", large + b"red\n")
        self.commit()
        self.stage("color.txt", large + b"green\n")

        def query(*args, **kwargs):
            self.assertNotIn("--patch", args)
            return git(self.root, *args, **kwargs)

        helper = runpy.run_path(str(REVIEW))
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            helper["packet"](query, *helper["snapshot"](query))
        self.blocked()

    def test_unresolved_index(self):
        old = git(self.root, "rev-parse", "HEAD:color.txt").strip()
        new = git(self.root, "rev-parse", ":color.txt").strip()
        self.command("rm", "--cached", "-f", "color.txt")
        entries = b"100644 %s 2\tcolor.txt\n100644 %s 3\tcolor.txt\n" % (old, new)
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.root, input=entries, check=True)
        self.stage("other.txt", b"valid\n")
        self.blocked()

    def test_reject_drift_before_and_during_handoff(self):
        _, digest = self.preview()
        self.stage("color.txt", b"blue\n")
        self.assertEqual(self.dispatch(digest).returncode, 2)
        self.assertFalse(self.receipt.exists())
        data, digest = self.preview()
        result = self.dispatch(digest, "import subprocess; subprocess.check_call(['git','add','received']); ")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"changed during review", result.stderr)
        self.assertEqual(self.receipt.read_bytes(), data)

    def test_staging_only_filter_cannot_leak_working_text(self):
        (self.root / ".gitattributes").write_text("color.txt filter=fixture\n")
        color = self.root / "color.txt"
        color.write_text("private-value\n")
        os.utime(color, (1000000000, 1000000000))
        self.command("-c", "filter.fixture.clean=sed s/private-value/public-value/", "add", "color.txt")
        self.assertEqual(git(self.root, "show", ":color.txt"), b"public-value\n")
        data, digest = self.preview()
        self.assertIn(b"+public-value", data)
        self.assertNotIn(b"private-value", data)
        self.assertEqual(self.dispatch(digest).returncode, 7)
        self.assertEqual(self.receipt.read_bytes(), data)

    def test_metadata_collision_stops_patch(self):
        self.stage("config", b"example\n")
        self.blocked()

    def test_clean_and_process_filters_stop_before_preview(self):
        _, digest = self.preview()
        (self.root / ".gitattributes").write_text("color.txt filter=fixture\n")
        for kind in ("clean", "process"):
            key = "filter.fixture." + kind
            self.command("config", key, "touch received && sed s/green/blue/")
            self.blocked()
            self.assertEqual(self.dispatch(digest).returncode, 2)
            self.assertFalse(self.receipt.exists())
            self.command("config", "--unset", key)

    def test_premature_reviewer_close_fails(self):
        _, digest = self.preview()
        main = runpy.run_path(str(REVIEW))["main"]
        launch = subprocess.Popen
        reader, writer = os.pipe()
        os.close(reader)
        errors = io.StringIO()
        with os.fdopen(writer, "wb") as stream:
            def closed_reviewer(command, **kwargs):
                if command == ["/reviewer"]:
                    return nullcontext(SimpleNamespace(stdin=stream, returncode=0))
                return launch(command, **kwargs)

            with chdir(self.root), redirect_stderr(errors), patch("subprocess.Popen", closed_reviewer), \
                    patch.object(sys, "argv", ["review", "--dispatch", digest, "/reviewer"]), \
                    patch.object(sys, "path", sys.path.copy()), self.assertRaises(SystemExit) as exit:
                main()
        self.assertEqual(exit.exception.code, 2)
        self.assertIn("Incomplete transfer", errors.getvalue())

    def test_failed_preview_never_prints_digest(self):
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as output:
            result = subprocess.run([sys.executable, "-IB", REVIEW], cwd=self.root,
                                    stdout=output, stderr=subprocess.PIPE, timeout=20)
        self.assertEqual(result.returncode, 2)
        self.assertNotRegex(result.stderr, rb"SHA256 [0-9a-f]{64}")

    def test_disabled_or_excluded(self):
        config = self.root / ".reinsly/config.toml"
        config.parent.mkdir()
        _, digest = self.preview()
        for setting in ("enabled=false", 'exclude=["reinsly-review"]', 'enabled="invalid"'):
            config.write_text("schema_version=2\nharness." + setting)
            self.assertEqual(self.invoke().returncode, 2)
            self.assertEqual(self.dispatch(digest).returncode, 2)
            self.assertFalse(self.receipt.exists())

    def test_reject_empty_binary_unsafe_and_oversized(self):
        self.stage("color.txt", b"red\n")
        self.blocked()
        for data in (b"\0", b"\xff", b"\x1b[2J", b"x" * 120001, b"x" * 2097153):
            self.stage("color.txt", data)
            self.blocked()

    def test_file_count_and_deletion(self):
        self.command("rm", "-q", "-f", "color.txt")
        self.assertIn(b"-red", self.preview()[0])
        for i in range(64):
            (self.root / str(i)).touch()
        self.command("add", "--all")
        self.blocked()

    def test_hidden_binary_and_drivers(self):
        self.stage(".gitattributes", b"color.txt -diff\n")
        self.blocked()
        self.stage(".gitattributes", b"color.txt diff=fixture\n")
        for key in ("textconv", "command"):
            self.command("config", "diff.fixture." + key, "touch received")
        self.command("config", "diff.fixture.binary", "false")
        self.preview()
        self.assertFalse(self.receipt.exists())
        prefix = b"\0" + b"same\n" * 20
        self.stage("color.txt", prefix + b"old\n")
        self.commit()
        self.stage("color.txt", prefix + b"new\n")
        self.blocked()

    def test_no_hidden_gitlinks_or_replaced_blobs(self):
        original = git(self.root, "rev-parse", ":color.txt").strip().decode()
        self.command("replace", original, "HEAD:color.txt")
        self.assertIn(b"+green", self.preview()[0])
        self.command("config", "diff.ignoreSubmodules", "all")
        head = git(self.root, "rev-parse", "HEAD").strip().decode()
        self.command("update-index", "--add", "--cacheinfo", f"160000,{head},module")
        self.blocked()

    def test_overflow_reaps_child(self):
        children = []
        launch = subprocess.Popen

        def capture(*args, **kwargs):
            children.append(launch(*args, **kwargs))
            return children[-1]

        with patch("subprocess.Popen", capture), self.assertRaisesRegex(ValueError, "exceeds"):
            _bounded([sys.executable, "-c", "import os; os.write(1,b'x'*1000000)"], self.root, os.environ, 32)
        self.assertIsNotNone(children[0].returncode)
