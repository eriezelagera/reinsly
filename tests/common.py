import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "plugins/reinsly"
APPLE = ROOT / "plugins/reinsly-apple"
BIN = CORE / "bin/reinsly"
sys.path.insert(0, str(CORE))


class Sandbox(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="test reinsly ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
