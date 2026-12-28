from concurrent.futures import ThreadPoolExecutor
import json

from common import Sandbox
from reinsly.state import Scope, load_state, update_state, clear, cleanup


class State(Sandbox):
    def scope(self, project="project", session="private", revision="main"):
        return Scope(project, session, revision, "policy", self.root)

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
            list(pool.map(lambda i: update_state(a, {"issued": [f"case{i}"]}, 10), range(12)))
        self.assertEqual(len(load_state(a, 12)["issued"]), 12)
        self.assertLess(len(json.dumps(load_state(a, 12))), 65536)

    def test_stale_writer_preserves_newer_state(self):
        a = self.scope()
        update_state(a, {"issued": ["new"]}, 15)
        update_state(a, {"issued": ["old"]}, 12)
        self.assertEqual(load_state(a, 16)["issued"], ["new", "old"])

