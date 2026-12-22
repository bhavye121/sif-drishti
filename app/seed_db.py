"""Fills data/analysed.db by running every report in data/reports.csv through the engine.

WHY THIS EXISTS: data/analysed.db is in .gitignore, so it is never committed to GitHub. A teammate
who clones the project gets the code but an EMPTY database, and the dashboard would show nothing.
This script rebuilds the database from data/reports.csv, which IS committed.

Run it from the project folder C:\\sif-drishti:
    python -m app.seed_db

Important: every report is analysed LIVE by engine/decide.py, exactly as if it had been typed into
the app. The risk levels in the database are the ENGINE's answers, not the human labels in the CSV.
The human labels stay in the CSV as our exam answers; mixing the two would let the dashboard show
scores the system did not actually produce.

data/test_set.csv is deliberately NOT seeded. It is our held-out exam paper and stays out of the
app so nobody can accidentally demo it or train on it.
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import storage                     # noqa: E402
from engine import decide                   # noqa: E402

CSV_PATH = "data/reports.csv"
SOURCE = "seed:reports.csv"                 # marks these rows as seeded, not typed in by a person


def clear_seeded(db_path=storage.DB_PATH):
    """Remove only the rows this script put in. Reports people typed into the app are kept."""
    with storage.session(db_path) as conn:
        return conn.execute("DELETE FROM analyses WHERE source = ?", (SOURCE,)).rowcount


def seed(csv_path=CSV_PATH, db_path=storage.DB_PATH, limit=None, quiet=False):
    """Analyse every report in the CSV and save the results. Returns how many were saved."""
    df = pd.read_csv(csv_path, keep_default_na=False)
    if limit:
        df = df.head(limit)

    removed = clear_seeded(db_path)
    if removed and not quiet:
        print(f"Removed {removed} rows from an earlier seeding, so counts do not double up.")

    from engine import embedder
    from engine import model as M
    model = M.load_model()                  # loaded once for all the reports, like the app does
    thresholds = decide.load_thresholds()
    embedder.load()

    saved, started = 0, time.perf_counter()
    for r in df.itertuples():
        result = decide.analyse(r.report_text, model=model, thresholds=thresholds)
        storage.save_analysis(
            r.report_text, result, db_path=db_path, source=SOURCE,
            report_id=r.report_id, report_date=r.date, site=r.site, reported_activity=r.activity)
        saved += 1
        if not quiet and saved % 25 == 0:
            print(f"  analysed {saved} of {len(df)}...")
    seconds = time.perf_counter() - started

    if not quiet:
        report(df, saved, seconds, db_path)
    return saved


def report(df, saved, seconds, db_path):
    """Print what went in, so we can see the engine did the work and nothing was invented."""
    with storage.session(db_path) as conn:
        rows = conn.execute(
            "SELECT risk_level, COUNT(*) FROM analyses WHERE source = ? GROUP BY risk_level",
            (SOURCE,)).fetchall()
        total = conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
    engine_counts = {r[0]: r[1] for r in rows}
    human_counts = df["risk_level"].value_counts().to_dict()

    print(f"\nSeeded {saved} reports into {db_path} in {seconds:.1f} seconds "
          f"({seconds / max(saved, 1) * 1000:.0f} ms per report). {total} rows in the table now.\n")
    print("| Risk level | The engine said | Our human labels in the CSV |")
    print("|---|---|---|")
    for level in ("HIGH", "MEDIUM", "LOW", "REVIEW REQUIRED"):
        human_key = "REVIEW" if level == "REVIEW REQUIRED" else level
        print(f"| {level} | {engine_counts.get(level, 0)} | {human_counts.get(human_key, 0)} |")
    print("\nThe two columns are NOT expected to match. The left column is what our system produced;")
    print("the right column is what we labelled by hand. The measured comparison of the two is in")
    print("engine/baseline_system.json, and it was done on the held-out test set, not on this data.")
    print("Synthetic data, not real OIL incidents.")


def main():
    parser = argparse.ArgumentParser(description="Load data/reports.csv into data/analysed.db.")
    parser.add_argument("--db", default=storage.DB_PATH, help="database file to write to")
    parser.add_argument("--limit", type=int, help="only seed the first N reports (for a quick try)")
    parser.add_argument("--clear", action="store_true", help="only remove seeded rows, then stop")
    args = parser.parse_args()

    if args.clear:
        print(f"Removed {clear_seeded(args.db)} seeded rows from {args.db}.")
        return
    seed(db_path=args.db, limit=args.limit)


if __name__ == "__main__":
    main()
