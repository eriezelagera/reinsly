import os
import shutil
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


def hook_git(root, *args):
    """Initialize fixtures with the hooks' system Git outside their latency budget."""
    binary = shutil.which("git", path=os.defpath)
    if not binary or not os.path.isabs(binary):
        raise RuntimeError("Hook tests require Git on the system search path")
    env = dict(PATH=os.defpath, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    result = subprocess.run([binary, "-c", "core.hooksPath=" + os.devnull, *args],
                            cwd=root, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=10)
    if result.returncode:
        detail = result.stderr[:400].decode(errors="replace")
        raise RuntimeError(f"Fixture git {args[0]} failed ({result.returncode}): {detail}")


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
