# Inspect a warehouse batch

This fictional contribution is a template, outside the active helper directories.

**When to use it** — Find records with nonpositive units in a warehouse import. Use only for UTF-8 CSV files with an `id,units` header and integer quantities.

**Run** — From this folder, use `python3 -IB helper.py FILE` with Python 3.11 or later. The script reads one file and writes no files. It prints record IDs and quantities, so use synthetic data for shared examples.

**Results** — Exit 0 means the scan completed, even if invalid rows were found. Report at most 20 rows and count additional findings. Exit 2 means usage or input failure. Discard partial output on failure.

**Example** — For the following input expect `BB nonpositive units -1`. Changing the header to `id,price` should fail.

```csv
id,units
AA,4
BB,-1
```
