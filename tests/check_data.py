"""Task 1 checker: sanity checks for the synthetic dataset in data/.

Run from the project root:  python tests/check_data.py
Prints label counts per file, checks that the training and test files share
no report IDs, and checks that no cell is empty. Exits with code 1 on failure.
"""
import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
FILES = {
    "reports.csv": "risk_level",       # training data
    "test_set.csv": "risk_level",      # held-out exam paper
    "case_notes.csv": "case_type",     # which kind of case each report is
}


def load(name):
    # keep_default_na=False so the text "none" is not turned into NaN
    return pd.read_csv(DATA / name, dtype=str, keep_default_na=False)


def main():
    failures = []
    frames = {name: load(name) for name in FILES}

    print("== Label counts ==")
    for name, column in FILES.items():
        df = frames[name]
        print(f"\n{name}: {len(df)} rows, counts of '{column}'")
        print(df[column].value_counts().to_string())

    print("\n== Shared report IDs (reports.csv vs test_set.csv) ==")
    shared = set(frames["reports.csv"]["report_id"]) & set(frames["test_set.csv"]["report_id"])
    if shared:
        failures.append(f"{len(shared)} report IDs appear in both files")
        print(f"FAIL: {sorted(shared)}")
    else:
        print("PASS: no shared report IDs")

    print("\n== Empty cells ==")
    for name, df in frames.items():
        empty = (df.apply(lambda col: col.str.strip()) == "").sum().sum()
        if empty:
            failures.append(f"{name} has {empty} empty cells")
            print(f"FAIL: {name} has {empty} empty cells")
        else:
            print(f"PASS: {name} has no empty cells")

    print()
    if failures:
        print("CHECK FAILED:")
        for f in failures:
            print(" -", f)
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
