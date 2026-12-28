"""Boot from this package only, including when run outside the source tree."""
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Reinsly requires Python 3.11 or newer.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reinsly.cli import main

sys.exit(main(sys.argv[1:]))
