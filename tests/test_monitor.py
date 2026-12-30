import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from common import BIN, Sandbox
from reinsly.monitor import wait_for


class Monitor(Sandbox):
    def test_only_pending_can_repeat(self):
        with patch("reinsly.monitor.probe", side_effect=[75, 0]) as check, patch("time.sleep"):
            self.assertEqual(wait_for([sys.executable], 10, 1), 0)
            self.assertEqual(check.call_count, 2)
        with patch("reinsly.monitor.probe", return_value=2) as check:
            self.assertEqual(wait_for([sys.executable], 10, 1), 1)
            check.assert_called_once()

    def test_deadline_does_not_trigger_restart(self):
        with patch("reinsly.monitor.probe", return_value=75) as check, patch("time.monotonic", side_effect=[0, 0, 5]):
            self.assertEqual(wait_for([sys.executable], 5, 1), 124)
            check.assert_called_once()

    def test_isolated_scratch_and_no_private_output(self):
        folder = self.root / "folder"
        script = self.root / "check.py"
        script.write_text("import pathlib,sys,tempfile\nprint('secret')\n"
                          "pathlib.Path(sys.argv[1]).write_text(tempfile.gettempdir())\n")
        result = subprocess.run([BIN, "monitor", "--timeout", "5", "--check", sys.executable, script, folder],
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("secret", result.stdout)
        self.assertFalse(Path(folder.read_text()).exists())

    def test_invalid_parameters_and_timeout(self):
        for command, timeout, interval in [(["relative"], 5, 1), ([sys.executable], 0, 1), ([sys.executable], 5, 0)]:
            with self.assertRaises(ValueError):
                wait_for(command, timeout, interval)
        self.assertEqual(wait_for([sys.executable, "-c", "import time; time.sleep(10)"], 1, 1), 124)

    def test_group_in_use_preserves_directory_and_verdict(self):
        import io
        from contextlib import redirect_stderr
        from reinsly.monitor import probe
        stderr = io.StringIO()
        with patch("tempfile.tempdir", str(self.root)), patch("os.killpg") as signal, redirect_stderr(stderr):
            self.assertEqual(probe([sys.executable, "-c", "raise SystemExit(4)"], 5), 4)
        self.assertEqual(signal.call_count, 1)
        self.assertEqual(signal.call_args.args[1], 0)
        self.assertEqual(len(list(self.root.iterdir())), 1)
        self.assertIn("unverified cleanup", stderr.getvalue())
