"""Boot from this package only, including when run outside the source tree."""
import os
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Reinsly requires Python 3.11 or newer.")
# -B alone still reads bytecode, including the verifier's own cached imports.
sys.pycache_prefix = os.devnull
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reinsly.cli import main

sys.exit(main(sys.argv[1:]))
