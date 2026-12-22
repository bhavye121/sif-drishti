"""Saves every analysed report into a SQLite database file.

SQLite is a database that lives inside ONE ordinary file (data/analysed.db). There is no server to
start and nothing to install: Python can already read and write it (the built-in sqlite3 module).

Why a database and not another CSV: the dashboard in Task 6 needs to count and group thousands of
saved results, and two people using the app at once must not overwrite each other's file.

This file only stores results. It never changes a risk level and never calls the model.
"""
import json
import os
import sqlite3
from contextlib import contextmanager

DB_PATH = "data/analysed.db"

# One row per analysed report. The list columns hold JSON text (a list written as a string),
# and full_result_json holds the complete result so nothing is ever lost.
SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp           TEXT NOT NULL,
    source              TEXT,
    report_id           TEXT,
    report_date         TEXT,
    site                TEXT,
    reported_activity   TEXT,
    report_text         TEXT NOT NULL,
    risk_level          TEXT NOT NULL,
    model_level         TEXT,
    rules_floor         TEXT,
    hse_review_required INTEGER,
    review_status       TEXT,
    activity            TEXT,
    energy              TEXT,
    exposure            TEXT,
    control_expected    TEXT,
    barrier_status      TEXT,
    failure             TEXT,
    life_saving_rules   TEXT,
    rule_ids            TEXT,
    recommended_actions TEXT,
    relative_percentile INTEGER,
    model_version       TEXT,
    rules_version       TEXT,
    decision_version    TEXT,
    full_result_json    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analyses_risk_level ON analyses (risk_level);
CREATE INDEX IF NOT EXISTS idx_analyses_timestamp  ON analyses (timestamp);
CREATE INDEX IF NOT EXISTS idx_analyses_site       ON analyses (site);
CREATE INDEX IF NOT EXISTS idx_analyses_source     ON analyses (source);
"""

# Columns added after the first version of this file. If a teammate already has an analysed.db
# made by the older code, these are added to it instead of losing their rows.
ADDED_COLUMNS = {
    "report_id": "TEXT",
    "report_date": "TEXT",
    "site": "TEXT",
    "reported_activity": "TEXT",
}


def _add_missing_columns(conn):
    """Bring an older database file up to date without deleting anything in it."""
    have = {row[1] for row in conn.execute("PRAGMA table_info(analyses)")}
    for name, kind in ADDED_COLUMNS.items():
        if name not in have:
            conn.execute(f"ALTER TABLE analyses ADD COLUMN {name} {kind}")


def connect(db_path=DB_PATH):
    """Open the database file, creating the folder and the table the first time.

    Whoever calls this must close the connection afterwards. Inside this file we always use
    the `session()` helper below, which closes it for us.
    """
    folder = os.path.dirname(db_path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row          # rows can be read by column name, not just by number
    conn.executescript(SCHEMA)
    _add_missing_columns(conn)
    conn.commit()
    return conn


@contextmanager
def session(db_path=DB_PATH):
    """Open the database, save the change at the end, and ALWAYS close the file afterwards.

    Closing matters: on Windows an open connection keeps a lock on the file, so a database that is
    never closed cannot be deleted or replaced. `with conn:` on its own saves but does not close.
    """
    conn = connect(db_path)
    try:
        with conn:                          # saves (commits) if nothing went wrong
            yield conn
    finally:
        conn.close()                        # runs even if something went wrong


def save_analysis(report_text, result, db_path=DB_PATH, source="app",
                  report_id=None, report_date=None, site=None, reported_activity=None):
    """Save one result from decide.analyse(). Returns the new row's id number.

    The report text is passed in separately because decide.analyse() does not put the text it was
    given into its result. Nothing here is rounded, renamed or re-decided: the values are written
    exactly as the engine produced them, and the whole result is kept as JSON as well.

    report_id, report_date, site and reported_activity come from the report form or from
    data/reports.csv — they are facts a person filed, not anything the engine worked out. They stay
    separate from the `activity` column, which is the activity the engine read out of the text.
    """
    row = (
        result["timestamp"],
        source,
        report_id,
        report_date,
        site,
        reported_activity,
        report_text,
        result["risk_level"],
        result.get("model_level"),
        result.get("rules_floor"),
        1 if result.get("hse_review_required") else 0,
        result.get("review_status"),
        result["activity"]["value"],
        result["energy"]["value"],
        result["exposure"]["value"],
        result.get("control_expected"),
        result.get("barrier_status"),
        result["failure"]["value"],
        json.dumps(result.get("life_saving_rules", [])),
        json.dumps(result.get("rule_ids", [])),
        json.dumps(result.get("recommended_actions", [])),
        result.get("relative_risk_score", {}).get("percentile"),
        result.get("model_version"),
        result.get("rules_version"),
        result.get("decision_version"),
        json.dumps(result, ensure_ascii=False),
    )
    with session(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO analyses (
                   timestamp, source, report_id, report_date, site, reported_activity,
                   report_text, risk_level, model_level, rules_floor,
                   hse_review_required, review_status, activity, energy, exposure,
                   control_expected, barrier_status, failure, life_saving_rules, rule_ids,
                   recommended_actions, relative_percentile, model_version, rules_version,
                   decision_version, full_result_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", row)
        return cur.lastrowid


def count(db_path=DB_PATH):
    """How many reports have been analysed and saved so far."""
    with session(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]


def data_version(db_path=DB_PATH):
    """A cheap fingerprint of the saved reports: (how many rows, the newest row's id).

    The dashboard and Review queue cache their copy of the database. They pass this in as the
    cache key, so any new, removed or re-seeded report changes the key and the pages read again.
    """
    with session(db_path) as conn:
        return tuple(conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM analyses").fetchone())


def recent(limit=10, db_path=DB_PATH):
    """The most recently analysed reports, newest first, as a list of dictionaries."""
    with session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM analyses ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
