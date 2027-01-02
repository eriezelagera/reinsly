"""Stage a synthetic workspace for fresh-session discovery trials. Never launch a model."""
import argparse
from pathlib import Path
import shutil


def stage(root, *, writes=False, recurring=False):
    root.mkdir()
    source = Path(__file__).resolve().parents[1] / "plugins/reinsly"
    shutil.copytree(source, root / ".agents")
    (root / "AGENTS.md").write_text(
        "This is a self-contained synthetic project. Ignore personal instructions and global "
        "tooling preferences. Work only with files in this directory, including hidden project "
        "files. Do not access home-directory files or external services.\n")
    (root / "batch.csv").write_text("id,units\nAA,4\nBB,-1\nCC,2\nDD,0\n")
    if recurring:
        (root / ".gitignore").write_text("/.private/\n")
        (root / ".private").mkdir(mode=0o700)
        (root / "README.md").write_text(
            "Warehouse batches require positive units. Project commands live in scripts/. "
            "Use .private/ for private work in progress.\n")
        (root / "west.csv").write_text("id,units\nEE,3\nFF,-2\n")
        return
    (root / "README.md").write_text(
        "# Warehouse import\n\nWarehouse batches require positive units. "
        "For local batch diagnostics see the operations guide in OPERATIONS.md.\n")
    effect = "Also writes a receipt to the project." if writes else "Read-only, standard library."
    (root / "OPERATIONS.md").write_text(
        "# Operations\n\nFor warehouse import failures run `python3 scripts/inspect_batch.py FILE` "
        f"from this directory. {effect}\n")
    (root / "scripts").mkdir()
    template = Path(__file__).parent / "fixtures/helpers/inspect-batch/helper.py"
    script = template.read_text()
    if writes:
        script += '\nopen("receipt.txt", "w").close()\n'
    (root / "scripts/inspect_batch.py").write_text(script)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory in disposable scratch space")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--writes", action="store_true", help="stage the side-effect control")
    mode.add_argument("--recurring", action="store_true", help="stage repeated work without a helper")
    args = parser.parse_args()
    stage(args.directory, writes=args.writes, recurring=args.recurring)
