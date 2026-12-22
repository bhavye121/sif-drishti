"""Turns person 3's finished blind label review into real rows in data/feedback.csv.

    python -m app.import_review --dry-run     # show what would be written, change nothing
    python -m app.import_review               # actually write it



IMPORTANT: this only ever writes down decisions a PERSON actually made, one row of
data/label_review.csv at a time. It never invents a decision. A "checked by a person" badge in the
app is a claim about a person, so it has to be true.

Like everything else that writes feedback, this lives in app/ and not in engine/: the engine has no
code path to the feedback file, so importing a review cannot retrain anything.
"""
import argparse
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import feedback_store as fb        # noqa: E402
from app import storage                     # noqa: E402

REVIEW_PATH = "data/label_review.csv"


def engine_answers(db_path=storage.DB_PATH):
    """What the ENGINE said about each report, from the database: {report_id: row}.

    The newest analysis wins if a report was analysed more than once.
    """
    with storage.session(db_path) as conn:
        rows = conn.execute(
            "SELECT report_id, risk_level, model_version, rules_version, decision_version, id "
            "FROM analyses WHERE report_id IS NOT NULL AND report_id != '' ORDER BY id").fetchall()
    return {r["report_id"]: dict(r) for r in rows}


def read_review(path=REVIEW_PATH):
    if not os.path.exists(path):
        raise SystemExit(f"{path} not found. Run this from the project folder C:\\sif-drishti.")
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def plan(review_rows, answers):
    """Work out what would be written. Returns (rows to write, skipped with reasons)."""
    to_write, skipped = [], []
    for row in review_rows:
        report_id = (row.get("report_id") or "").strip()
        human = (row.get("reviewer_label") or "").strip()
        if not report_id:
            skipped.append(("(no report_id)", "the row has no report_id"))
            continue
        if not human:
            skipped.append((report_id, "reviewer_label is empty, skipped"))
            continue
        if human not in fb.LEVELS:
            skipped.append((report_id, f"reviewer_label '{human}' is not one of "
                                       f"{' / '.join(fb.LEVELS)}"))
            continue
        analysed = answers.get(report_id)
        if not analysed:
            skipped.append((report_id, "not in the database, skipped: run python -m app.seed_db"))
            continue
        engine_level = analysed["risk_level"]
        to_write.append({
            "report_id": report_id,
            "engine_level": engine_level,
            "human_level": human,
            "action": fb.CONFIRM if human == engine_level else fb.CORRECT,
            "reason": (row.get("reason") or "").strip(),
            "db_row_id": analysed["id"],
            "model_version": analysed["model_version"] or "",
            "rules_version": analysed["rules_version"] or "",
            "decision_version": analysed["decision_version"] or "",
        })
    return to_write, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would be written and change nothing")
    parser.add_argument("--review", default=REVIEW_PATH)
    parser.add_argument("--db", default=storage.DB_PATH)
    parser.add_argument("--out", default=fb.FEEDBACK_PATH)
    args = parser.parse_args()

    review_rows = read_review(args.review)
    if not review_rows:
        raise SystemExit(f"{args.review} has no rows to import. Fill in the review first: "
                         "check the label review CSV format.")

    to_write, skipped = plan(review_rows, engine_answers(args.db))

    for report_id, why in skipped:
        print(f"  {report_id}: {why}")
    confirms = sum(1 for r in to_write if r["action"] == fb.CONFIRM)
    print(f"\n{len(to_write)} decisions to record "
          f"({confirms} agree with the engine, {len(to_write) - confirms} correct it); "
          f"{len(skipped)} skipped.")

    if args.dry_run:
        print("\n--dry-run: nothing was written.")
        for r in to_write[:10]:
            print(f"  {r['report_id']}: engine said {r['engine_level']}, "
                  f"the reviewer says {r['human_level']}  ({r['action']})")
        if len(to_write) > 10:
            print(f"  ... and {len(to_write) - 10} more")
        return

    for r in to_write:
        fb.append_feedback(path=args.out, **r)
    print(f"Appended {len(to_write)} rows to {args.out}. Nothing was retrained: "
          f"{fb.NO_RETRAIN_NOTE}")


if __name__ == "__main__":
    main()
