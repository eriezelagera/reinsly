"""Report nonpositive units in a synthetic warehouse batch."""
import argparse
import csv
from pathlib import Path


def inspect_batch(path):
    with path.open(encoding="utf-8", newline="") as source:
        rows = csv.DictReader(source, strict=True)
        if rows.fieldnames != ["id", "units"]:
            raise ValueError
        invalid = 0
        for row in rows:
            if None in row or not row["id"]:
                raise ValueError
            if int(row["units"]) <= 0:
                invalid += 1
                if invalid <= 20:
                    print(row["id"][:64], "nonpositive units", row["units"][:32])
        if invalid > 20:
            print("Additional invalid rows", invalid - 20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        inspect_batch(args.file)
    except (KeyError, TypeError, ValueError, csv.Error, OSError):
        parser.error("Expected a readable CSV with id and integer units")
