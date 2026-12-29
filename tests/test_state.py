from concurrent.futures import ThreadPoolExecutor
import json
import os
from tempfile import NamedTemporaryFile
from unittest.mock import Mock, patch

from common import Sandbox
from reinsly.state import Scope, cache_base, load_state, update_state, clear, cleanup


class State(Sandbox):
    def scope(self, project="project", session="private", revision="main"):
        return Scope(project, session, revision, "policy", self.root)

    def test_cache_base_uses_valid_tmpdir_or_platform_fallback(self):
        fallback = self.root / "fallback"
        with patch("tempfile.gettempdir", return_value=str(fallback)) as lookup:
            with patch.dict(os.environ, TMPDIR=str(self.root)):
                self.assertEqual(cache_base(), self.root)
                lookup.assert_not_called()
                with patch("os.access", return_value=False):
                    self.assertEqual(cache_base(), fallback)
            for path in ("", ".", str(self.root / "missing")):
                with patch.dict(os.environ, TMPDIR=path):
                    self.assertEqual(cache_base(), fallback)

    def test_boundaries(self):
        a = self.scope()
        self.assertTrue(update_state(a, {"diagnosed": ["semantic"]}, 10))
        self.assertEqual(a.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(a.file.parent.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("private", str(a.file) + a.file.read_text())
        for other in [self.scope(project="elsewhere"), self.scope(session="fork"),
                      self.scope(revision="topic")]:
            self.assertFalse(load_state(other, 11))
        self.assertTrue(load_state(a, 11))
        self.assertFalse(load_state(a, 86410))
        cleanup(a, 86411)
        self.assertFalse(a.file.exists())

    def test_corrupt_link_and_bound(self):
        a = self.scope()
        update_state(a, {"issued": ["resume"]}, 1)
        a.file.write_text("{")
        self.assertFalse(load_state(a, 2))
        clear(a)
        dst = self.root / "sensitive"
        dst.write_text("protected")
        a.file.symlink_to(dst)
        self.assertFalse(update_state(a, {"issued": ["resume"]}, 3))
        self.assertEqual(dst.read_text(), "protected")
        self.assertFalse(update_state(self.scope(session=""), {"issued":["resume"]}, 1))
        self.assertFalse(update_state(self.scope(session="other"), {"prompt":"raw"}, 1))

    def test_concurrent(self):
        a = self.scope()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda i: update_state(a, {"issued": [f"case{i}"]}, 10), range(12)))
        self.assertTrue(all(results), results)
        self.assertEqual(len(load_state(a, 12)["issued"]), 12)
        self.assertLess(len(json.dumps(load_state(a, 12))), 65536)

    def test_external_contention_still_stops_at_deadline(self):
        scope = self.scope()
        with patch("fcntl.flock", side_effect=BlockingIOError), \
                patch("time.monotonic", side_effect=[0, 0.081]):
            self.assertFalse(update_state(scope, {"issued": ["blocked"]}, 1))
        self.assertFalse(scope.file.exists())
        self.assertTrue(update_state(scope, {"issued": ["next"]}, 2))

    def test_stale_writer_preserves_newer_state(self):
        a = self.scope()
        update_state(a, {"issued": ["new"]}, 15)
        update_state(a, {"issued": ["old"]}, 12)
        self.assertEqual(load_state(a, 16)["issued"], ["new", "old"])

    def test_failed_write_removes_only_its_own_temporary_file(self):
        scope = self.scope()
        self.assertTrue(update_state(scope, {"issued": ["saved"]}, 10))
        neighbor = scope.file.parent / "other-work"
        neighbor.write_text("keep")
        before = set(scope.file.parent.iterdir())

        def broken_writer(**kwargs):
            temp = NamedTemporaryFile(**kwargs)
            temp.write = Mock(side_effect=OSError("write failed"))
            return temp

        with patch("tempfile.NamedTemporaryFile", side_effect=broken_writer):
            self.assertFalse(update_state(scope, {"issued": ["pending"]}, 11))
        self.assertEqual(load_state(scope, 12), {"issued": ["saved"]})
        self.assertEqual(neighbor.read_text(), "keep")
        self.assertEqual(set(scope.file.parent.iterdir()), before)

