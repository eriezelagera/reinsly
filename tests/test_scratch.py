from contextlib import redirect_stderr
import io
from pathlib import Path
from unittest.mock import patch

from common import Sandbox
from reinsly.scratch import private_directory
from reinsly.state import atomic_write


class Scratch(Sandbox):
    def test_cancellation_and_parallel(self):
        with patch("tempfile.tempdir", str(self.root)):
            with private_directory("a") as first:
                with self.assertRaises(KeyboardInterrupt), private_directory("a") as other:
                    self.assertNotEqual(first, other)
                    raise KeyboardInterrupt
                self.assertFalse(Path(other).exists())
                self.assertTrue(Path(first).exists())
        self.assertFalse(Path(first).exists())

    def test_unknown_nested_file_or_swap(self):
        for case in ("unknown", "swap", "mode"):
            stderr = io.StringIO()
            with patch("tempfile.tempdir", str(self.root)), redirect_stderr(stderr):
                with private_directory("job") as temp:
                    p = Path(temp)
                    if case == "unknown":
                        (p / "sub").mkdir()
                        (p / "sub/private").touch()
                    if case == "swap":
                        p.rename(self.root / "moved")
                        p.symlink_to(self.root, target_is_directory=True)
                    if case == "mode":
                        p.chmod(0o755)
                self.assertTrue(p.exists())
                self.assertIn("1", stderr.getvalue())
                self.assertNotIn(str(self.root), stderr.getvalue())

    def test_file_identity_change(self):
        def swap(src, dst):
            Path(src).rename(self.root / "moved")
            Path(src).write_text("preserve")
            raise OSError
        with self.assertRaises(OSError), patch("os.replace", side_effect=swap):
            atomic_write(self.root / "target", b"test")
        self.assertIn("preserve", [p.read_text() for p in self.root.iterdir()])

    def test_failure_preserves_original_operation(self):
        stderr = io.StringIO()
        with patch("tempfile.tempdir", str(self.root)), redirect_stderr(stderr), \
                patch("os.rmdir", side_effect=PermissionError), self.assertRaises(TimeoutError):
            with private_directory("test"):
                raise TimeoutError
        self.assertIn("unverified cleanup", stderr.getvalue())
        self.assertNotIn(str(self.root), stderr.getvalue())
