import json
import os
from pathlib import Path
from unittest.mock import Mock, patch

from common import Sandbox
from reinsly.config import resolve
from reinsly.resources import Run, inspect_run


class Fixture(Sandbox):
    def setUp(self):
        super().setUp()
        self.home = (self.root / "home").resolve()
        self.home.mkdir(mode=0o700)
        home = patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        self.repo = self.root / "workspace"
        self.repo.mkdir()
        self.config = resolve(self.repo)

    def begin(self, authorize=lambda kind, phase: "allow"):
        run = Run(self.config, "task", "revision+delta", "runner", authorize)
        self.addCleanup(run.finalize)
        return run

    def record(self, run):
        return next(self.home.rglob(run.run_id)) / "record.json"


class Resources(Fixture):
    def test_reserve_before_create_and_once(self):
        run = self.begin()
        key = run.reserve("scratch_file")
        self.assertEqual(json.loads(self.record(run).read_text())["items"][0]["id"], key)
        dispose = Mock(return_value=True)
        run.bind_created(key, "private-location", dispose, lambda: "absent")
        self.assertEqual(run.finalize(), run.finalize())
        dispose.assert_called_once_with()
        last = inspect_run(self.repo, run.run_id)
        self.assertEqual(last["items"][0]["result"], "removed")
        self.assertNotIn("private-location", str(last))

    def test_managed_files_and_untrusted_replacements(self):
        from reinsly.scratch import private_directory, create_file
        for case in ("clean", "link", "swap", "symlink", "mode", "unknown", "parent"):
            with self.subTest(case=case), patch("tempfile.tempdir", str(self.root)):
                run = self.begin()
                with private_directory("work", run=run) as folder:
                    path = create_file(run, folder, b"fixture")
                    other = self.root / case
                    if case == "link":
                        os.link(path, other)
                    if case in ("swap", "symlink"):
                        path.rename(other)
                        if case == "swap":
                            path.touch(mode=0o600)
                        else:
                            path.symlink_to(other)
                    if case == "mode":
                        path.chmod(0o644)
                    if case == "unknown":
                        (path.parent / "foreign").touch()
                    if case == "parent":
                        path.parent.rename(other)
                        path.parent.mkdir(mode=0o700)
                verdict = [item["result"] for item in run.finalize()["items"]]
                if case == "clean":
                    self.assertEqual(verdict, ["removed", "removed"])
                    self.assertFalse(path.parent.exists())
                elif case == "unknown":
                    self.assertEqual(verdict, ["failed", "removed"])
                    self.assertTrue((path.parent / "foreign").exists())
                else:
                    self.assertEqual(verdict, ["pending", "failed"])
                    self.assertTrue((other / path.name if case == "parent" else path).exists())

    def test_active_and_failed_dependencies(self):
        run = self.begin()
        release = Mock(return_value=True)
        for _ in range(2):
            key = run.reserve("process")
            run.bind_created(key, key, release, lambda: "absent")
        child = run.reserve("recording", depends=[key])
        run.bind_created(child, child, release, lambda: "absent")
        with run.use(child):
            snapshot = run.finalize()
        self.assertEqual([i["result"] for i in snapshot["items"]], ["removed", "pending", "pending"])
        release.assert_called_once()
        with self.assertRaises(ValueError):
            run.reserve("scratch_dir")

    def test_project_rules_and_manual_observations(self):
        folder = self.repo / ".reinsly"
        folder.mkdir()
        (folder / "config.toml").write_text('schema_version=1\n[cleanup]\n'
            'manual=["simulator","release_log"]\nretain=["release_log"]')
        self.config = resolve(self.repo)
        run = self.begin(lambda kind, phase: "retain" if kind == "diagnostic" and phase == "finalize" else "allow")
        dispose = Mock()
        for kind in ("simulator", "release_log", "release_evidence", "diagnostic"):
            key = run.reserve(kind)
            run.bind_created(key, kind, dispose, lambda: "custody")
        self.assertEqual([i["result"] for i in run.finalize()["items"]],
                         ["unverified", "retained", "retained", "retained"])
        dispose.assert_not_called()

    def test_parallel_and_partial_create(self):
        from reinsly.resources import pending_runs
        first, second = self.begin(), self.begin()
        first.reserve("simulator")
        self.assertCountEqual(pending_runs(self.repo), [first.run_id, second.run_id])
        with self.assertRaises(OSError):
            inspect_run(self.repo, first.run_id)
        second.finalize()
        first.finalize()
        for _ in range(2):
            self.assertEqual(list(pending_runs(self.repo, verified=lambda k, d: k == second.run_id)), [first.run_id])

    def test_policy_or_workspace_drift_blocks_action(self):
        run = self.begin()
        key = run.reserve("scratch_file")
        dispose = Mock(return_value=True)
        run.bind_created(key, key, dispose, lambda: "absent")
        (self.repo / ".reinsly").mkdir()
        (self.repo / ".reinsly/config.toml").write_text('schema_version=1\ncleanup.mode="required"')
        self.assertEqual(run.finalize()["items"][0]["result"], "failed")
        dispose.assert_not_called()

    def test_no_ambiguous_json_or_unsafe_storage(self):
        run = self.begin()
        run.finalize()
        path = self.record(run)
        content = path.read_bytes()
        for bad in (b'{"run":"fake",'+content[1:], b'{}', b'x'*262145):
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                inspect_run(self.repo, run.run_id)
        path.write_bytes(content)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            inspect_run(self.repo, run.run_id)
        self.home.chmod(0o777)
        with self.assertRaises(ValueError):
            self.begin()

    def test_every_class_and_protection(self):
        from reinsly.config import PROTECTED, RESOURCE_CLASSES
        run = self.begin()
        release = Mock(return_value=True)
        for kind in sorted(RESOURCE_CLASSES):
            borrowed = kind == "session_defaults"
            key = run.reserve(kind, borrowed=borrowed)
            if borrowed:
                run.bind_borrowed(key, kind, release, lambda: "original")
            else:
                run.bind_created(key, kind, release, lambda k=kind: "custody" if k in PROTECTED else "absent")
        data = run.finalize()
        self.assertEqual(release.call_count, len(RESOURCE_CLASSES - PROTECTED))
        self.assertEqual({i["kind"] for i in data["items"] if i["result"] == "retained"}, PROTECTED)

    def test_close_interrupted_and_no_replay(self):
        run = self.begin()
        release = Mock(side_effect=KeyboardInterrupt)
        key = run.reserve("process")
        run.bind_created(key, key, release, lambda: "absent")
        with self.assertRaises(KeyboardInterrupt):
            run.finalize()
        self.assertEqual(run.finalize()["items"][0]["result"], "failed")
        release.assert_called_once()

    def test_tampering_or_record_loss_never_triggers_release(self):
        for case in ("loss", "directory", "content", "interrupted"):
            run = Run(self.config, "task", "revision", "runner", lambda *args: "allow")
            key = run.reserve("diagnostic")
            release = Mock(return_value=True)
            run.bind_created(key, key, release, lambda: "absent")
            record = self.record(run)
            if case == "loss":
                record.unlink()
            elif case == "directory":
                record.parent.rename(record.parent.with_name("moved"))
                record.parent.mkdir(mode=0o700)
            elif case == "content":
                record.write_text("{}")
            with self.assertRaises((ValueError, OSError)), patch("os.replace", side_effect=OSError):
                run.finalize()
            release.assert_not_called()
            with self.assertRaises(ValueError):
                run.finalize()

    def test_rejects_denial_and_duplicate_binding(self):
        denied = self.begin(lambda *args: "deny")
        with self.assertRaises(ValueError):
            denied.reserve("process")
        self.assertTrue(denied.finalize()["veto"])
        run = self.begin()
        first = run.reserve("process")
        second = run.reserve("process")
        run.bind_created(first, "same", lambda: True, lambda: "absent")
        with self.assertRaises(ValueError):
            run.bind_created(second, "same", lambda: True, lambda: "absent")
        with self.assertRaises(ValueError):
            run.reserve("recording", depends=[first]*65)
        with self.assertRaises(ValueError):
            run.bind_borrowed(second, "other", lambda: True, lambda: "original")
        self.assertEqual(run.finalize()["items"][1]["result"], "pending")

    def test_abrupt_exit_keeps_intent_without_replay(self):
        import subprocess
        import sys
        from common import CORE
        from reinsly.resources import pending_runs
        self.assertEqual(list(pending_runs(self.repo)), [])
        program = """
import os, sys
from pathlib import Path
from reinsly.config import resolve
from reinsly.resources import Run
run = Run(resolve(Path(sys.argv[1])), "task", "subject", "runner", lambda *a: "allow")
run.reserve("simulator")
print(run.run_id, flush=True)
os._exit(0)
"""
        key = subprocess.check_output([sys.executable, "-B", "-c", program, self.repo],
                                      env={"HOME": str(self.home), "PYTHONPATH": str(CORE)},
                                      timeout=10, text=True).strip()
        self.assertEqual(list(pending_runs(self.repo)), [key])
        snapshot = inspect_run(self.repo, key)
        self.assertEqual(snapshot["state"], "open")
        self.assertIsNone(snapshot["items"][0]["identity"])

    def test_budget_includes_terminal_space(self):
        from reinsly.ledger import LIMIT, encode
        self.assertEqual(len(encode("x"*(LIMIT-2))), LIMIT)
        with self.assertRaises(ValueError):
            encode("x"*(LIMIT-1))
        # Exercise capacity without fsync per fixture entry.
        run = Run(self.config, "task", "revision", "runner", lambda *args: "allow")
        with patch.object(run._ledger, "save"), patch.object(run, "_current", return_value=self.config):
            for _ in range(256):
                run.reserve("scratch_file")
            with self.assertRaises(ValueError):
                run.reserve("scratch_file")
            self.assertEqual(len(run.finalize()["items"]), 256)

    def test_private_directory_stays_open_for_active_lease(self):
        from reinsly.scratch import private_directory, create_file
        with patch("tempfile.tempdir", str(self.root)):
            run = self.begin()
            with private_directory("work", run=run) as folder:
                file = create_file(run, folder)
                self.assertEqual([i["result"] for i in run.finalize()["items"]], ["pending", "pending"])
                self.assertTrue(file.exists())

    def test_active_directory_protects_each_registered_file(self):
        from reinsly.scratch import private_directory, create_file
        for checks in ([False, False], [True, False]):
            with self.subTest(checks=checks), patch("tempfile.tempdir", str(self.root)):
                run = self.begin()
                quiet = Mock(side_effect=checks)
                with private_directory("busy", run=run, quiescent=quiet) as folder:
                    first = create_file(run, folder, b"still in use")
                    second = create_file(run, folder)
                results = [i["result"] for i in run.finalize()["items"]]
                self.assertTrue(first.exists())
                self.assertEqual(first.read_bytes(), b"still in use")
                self.assertEqual(second.exists(), not checks[0])
                self.assertEqual(results[0], "pending")
                self.assertNotEqual(results[1], "removed")
                self.assertEqual(quiet.call_count, 2)

    def test_recheck_after_wait_before_unlink_or_rmdir(self):
        from reinsly.scratch import private_directory, create_file
        settings = self.repo / ".reinsly/config.toml"
        settings.parent.mkdir()
        for kind in ("scratch_file", "scratch_dir"):
            for change in ("policy", "ledger", "authorization"):
                with self.subTest(kind=kind, change=change), patch("tempfile.tempdir", str(self.root)):
                    settings.write_text('schema_version=1\ncleanup.mode="required"')
                    self.config = resolve(self.repo)
                    allowed = True
                    run = Run(self.config, "task", "revision", "runner",
                              lambda *_: "allow" if allowed else "deny")
                    record = self.record(run)

                    def quiet():
                        nonlocal allowed
                        if change == "policy":
                            settings.write_text(f'schema_version=1\ncleanup.retain=["{kind}"]')
                        elif change == "ledger":
                            record.unlink()
                        else:
                            allowed = False
                        return True

                    with private_directory("job", run=run, quiescent=quiet) as folder:
                        target = create_file(run, folder) if kind == "scratch_file" else Path(folder)
                    if change == "ledger":
                        with self.assertRaises(OSError):
                            run.finalize()
                    else:
                        result = run.finalize()
                        self.assertTrue(result["veto"])
                    self.assertTrue(target.exists())

    def test_directory_wide_consumers_guard_files_in_either_order(self):
        from contextlib import nullcontext
        from reinsly.scratch import private_directory, create_file, directory_lease
        for early in (True, False):
            for state in ("active", "failed", "unbound", "stopped"):
                with self.subTest(early=early, state=state), patch("tempfile.tempdir", str(self.root)):
                    run = self.begin()
                    with private_directory("job", run=run) as folder:
                        parent = directory_lease(run, folder)
                        if early:
                            process = run.reserve("process", depends=[parent])
                        files = [create_file(run, folder, kind=k) for k in ("scratch_file", "transient_log")]
                        if not early:
                            process = run.reserve("process", depends=[parent])
                        if state != "unbound":
                            run.bind_created(process, "worker", lambda: state == "stopped", lambda: "absent")
                    with private_directory("other", run=run) as separate:
                        other = create_file(run, separate)
                    with run.use(process) if state == "active" else nullcontext():
                        result = run.finalize()
                    self.assertFalse(other.exists())
                    self.assertEqual([f.exists() for f in files], [state != "stopped"] * 2)
                    self.assertEqual(Path(folder).exists(), state != "stopped")
                    self.assertEqual(run.finalize(), result)

    def test_release_authority_is_bound_to_current_action(self):
        run = self.begin()
        first, second = run.reserve("process"), run.reserve("process")
        checked = []

        def release():
            with self.assertRaises(ValueError):
                run.check_release(first)
            checked.append(run.check_release(second))
            return True

        run.bind_created(first, first, lambda: True, lambda: "absent")
        run.bind_created(second, second, release, lambda: "absent")
        with self.assertRaises(ValueError):
            run.check_release(second)
        self.assertEqual(run.finalize()["items"][1]["result"], "removed")
        self.assertEqual(checked, [True])
        with self.assertRaises(ValueError):
            run.check_release(second)
