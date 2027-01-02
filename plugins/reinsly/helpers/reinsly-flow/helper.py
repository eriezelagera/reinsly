"""Run one authorized phase of a project's Python gate."""
import argparse
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gate", help="trusted .py file relative to the project root")
    parser.add_argument("arguments", nargs=argparse.REMAINDER, help="project phase and literal arguments")
    args = parser.parse_args()
    if not args.arguments or not args.arguments[0] or args.arguments[0].startswith("-"):
        parser.error("Expected a project phase")

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from reinsly.config import resolve
    from reinsly.validation import contained

    try:
        root = Path.cwd()
        policy = resolve(root, discover=True)
        if policy.root != root or not policy.allows("reinsly-flow"):
            parser.error("Run from a project root that allows reinsly-flow")
        gate = contained(root, args.gate)
        if gate.suffix != ".py" or not gate.is_file():
            parser.error("Expected a project Python gate")
        os.execv(sys.executable, [sys.executable, "-IB", str(gate), *args.arguments])
    except (ValueError, OSError):
        parser.error("Check the project configuration and gate path")


if __name__ == "__main__":
    main()
