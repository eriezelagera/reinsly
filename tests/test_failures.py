from common import Sandbox
from reinsly.failures import classify


class Failures(Sandbox):
    def test_known_only(self):
        for code in ["compiler_error", "test_failed", "no_matches", "unknown"]:
            self.assertIsNone(classify({"code": code}))
        self.assertEqual(classify({"code": "invalid_scope", "provider": "context-mode"}), "context")
        self.assertIsNone(classify({"code": "invalid_scope", "provider": "unknown"}))
        self.assertIsNone(classify({"provider": "rtk", "exit_code": 1}))
