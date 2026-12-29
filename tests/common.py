import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "plugins/reinsly"
APPLE = ROOT / "plugins/reinsly-apple"
BIN = CORE / "bin/reinsly"
sys.path.insert(0, str(CORE))


def nested_fixture(root, path, fmt):
    """Create a disposable nested checkout with a hidden edit, without network access."""
    path = path.resolve()
    relative = path.relative_to(root.resolve()).as_posix()

    def git(*args):
        return subprocess.check_output(["git", "-C", path, *args], stderr=subprocess.PIPE)

    path.mkdir(parents=True)
    git("init", "-q", "--object-format=" + fmt)
    source = path / "module.py"
    source.write_text("value = 1\n")
    git("add", "module.py")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "nested")
    git("update-index", "--assume-unchanged", "module.py")
    source.write_text("value = 2\n")
    oid = git("rev-parse", "HEAD").decode().strip()
    subprocess.check_call(["git", "-C", root, "update-index", "--add", "--cacheinfo",
                           f"160000,{oid},{relative}"])
    return path / ".git/index"


class Sandbox(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="test reinsly ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
