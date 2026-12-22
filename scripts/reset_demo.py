"""Put the demo back to a known-clean state: exactly the 150 reports from data/reports.csv.

Run this before judging, or any time the database has picked up test reports:

    cd C:\\sif-drishti
    python scripts/reset_demo.py

What it does:
  1. deletes data/analysed.db completely;
  2. runs the seed script, which analyses all 150 reports in data/reports.csv through the engine;
  3. checks the result really is 150 rows and nothing else.

What it does NOT do: touch data/feedback.csv. Those are decisions a person made, and person 3's
imported label review may be in there. Pass --also-feedback if you really want them gone.

Nothing is retrained and no model is changed. This only rebuilds the analysed-reports database.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import feedback_store as fb        # noqa: E402
from app import seed_db                     # noqa: E402
from app import storage                     # noqa: E402

EXPECTED = 150


def main():
    parser = argparse.ArgumentParser(description="Reset the demo database to a clean 150 reports.")
    parser.add_argument("--also-feedback", action="store_true",
                        help="ALSO delete data/feedback.csv (human decisions). Not the default.")
    args = parser.parse_args()

    if os.path.exists(storage.DB_PATH):
        before = storage.count()
        os.remove(storage.DB_PATH)
        print(f"Deleted {storage.DB_PATH} ({before} rows).")
    else:
        print(f"{storage.DB_PATH} did not exist yet.")

    if args.also_feedback:
        if os.path.exists(fb.FEEDBACK_PATH):
            gone = len(fb.read_feedback())
            os.remove(fb.FEEDBACK_PATH)
            print(f"Deleted {fb.FEEDBACK_PATH} ({gone} human decisions).")
        else:
            print(f"{fb.FEEDBACK_PATH} did not exist.")
    else:
        kept = len(fb.read_feedback())
        print(f"Left {fb.FEEDBACK_PATH} alone ({kept} human decisions kept). "
              f"Use --also-feedback to clear them too.")

    print()
    seed_db.seed()

    total = storage.count()
    if total != EXPECTED:
        raise SystemExit(f"\nSTOP: expected {EXPECTED} rows after reset but found {total}. "
                         f"Check data/reports.csv has {EXPECTED} rows.")
    print(f"\nClean: exactly {total} reports in {storage.DB_PATH}, all from data/reports.csv.")
    print("The demo is ready. Start it with:  streamlit run app/streamlit_app.py")


if __name__ == "__main__":
    main()
