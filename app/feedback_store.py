"""Records what a human HSE officer decided about a report, into data/feedback.csv.

WHY THIS FILE IS IN app/ AND NOT IN engine/
-------------------------------------------
"The engine does not retrain itself" is the promise we make about this system. We enforce that
promise with the folder layout, not just by saying it: the feedback file is written from app/, and
NOTHING IN engine/ IMPORTS FROM app/. The engine therefore has no code path to the feedback file at
all. It cannot read a correction, and it cannot learn from one, because it cannot reach it.

Corrections wait in data/feedback.csv until a person decides to run a training round and looks at
them. That is a human decision, taken deliberately, not something a button click causes.

(tests/test_feedback.py checks that no file in engine/ imports app, so this stays true.)
person 3 owns the review of these corrections; this file only writes them down.

The file is APPENDED to, never rewritten: a correction already recorded can never be lost by a
later one. It is created, with its header row, the first time something is written.
data/feedback.csv is in .gitignore — it is made by clicking, and each of us clicks on our own
laptop, so sharing it through Git would only cause merge conflicts.
"""
import csv
import os
from datetime import datetime

FEEDBACK_PATH = "data/feedback.csv"

# The model and rules versions are recorded with every correction, so a future training round knows
# WHICH engine the officer was disagreeing with. A correction of v0.5 may not apply to v0.7.
COLUMNS = [
    "timestamp",          # when the officer pressed the button
    "report_id",          # which report (SR-0042, or app-<row id> for one typed into the app)
    "db_row_id",          # the row in data/analysed.db this came from
    "action",             # "confirm" (agrees) or "correct" (disagrees)
    "engine_level",       # what our system said
    "human_level",        # what the officer says it should be
    "reason",             # optional one line from the officer
    "model_version",
    "rules_version",
    "decision_version",
]

CONFIRM = "confirm"
CORRECT = "correct"
LEVELS = ["HIGH", "MEDIUM", "LOW", "REVIEW REQUIRED"]

NO_RETRAIN_NOTE = ("Feedback is recorded for the next model review. "
                   "The engine does not retrain itself.")


def append_feedback(report_id, engine_level, human_level, action=CONFIRM, reason="",
                    db_row_id=None, model_version="", rules_version="", decision_version="",
                    path=FEEDBACK_PATH, timestamp=None):
    """Add ONE row to data/feedback.csv and return it as a dictionary.

    Opened with mode "a" (append), so everything already in the file stays exactly as it was.
    The header row is written only when the file is new or empty.
    newline="" is what the csv module needs on Windows to avoid blank lines between rows.
    """
    row = {
        "timestamp": timestamp or datetime.now().isoformat(timespec="seconds"),
        "report_id": report_id,
        "db_row_id": "" if db_row_id is None else db_row_id,
        "action": action,
        "engine_level": engine_level,
        "human_level": human_level,
        "reason": (reason or "").strip().replace("\n", " "),   # keep it to one line
        "model_version": model_version,
        "rules_version": rules_version,
        "decision_version": decision_version,
    }
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    is_new = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerow(row)
    return row


def read_feedback(path=FEEDBACK_PATH):
    """Every recorded decision, oldest first. An empty list if nobody has reviewed anything yet."""
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def latest_by_report(path=FEEDBACK_PATH):
    """The MOST RECENT decision for each report, as {report_id: row}.

    If an officer confirms a report and later corrects it, the correction is what counts: rows are
    read oldest first, so a later row replaces an earlier one for the same report.
    """
    out = {}
    for row in read_feedback(path):
        out[row["report_id"]] = row
    return out


def human_level_for(report_id, path=FEEDBACK_PATH):
    """What a human said this report should be, or None if nobody has reviewed it.

    Used by the review queue and by similar-case retrieval, so an officer can see whether a past
    answer was checked by a person or is still only the engine's.
    """
    row = latest_by_report(path).get(str(report_id))
    return row["human_level"] if row else None
