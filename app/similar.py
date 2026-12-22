"""Finds past reports that MEAN the same thing as the one an officer is looking at.

The "have we seen this before?" feature. It reuses the sentence embeddings the model already uses
(engine/embedder.py): every report becomes 384 numbers describing its meaning, and two reports with
similar meanings end up with similar numbers — even when they share no words at all.

How "similar" is measured: the embeddings come back normalised (each one scaled to length 1), so
multiplying two of them together and adding up the result gives the cosine similarity — 1.0 means
"the same direction", 0.0 means "unrelated". No new library: numpy comes with scikit-learn.

This file only READS from engine/. It never writes there and never changes a risk level.
"""
import numpy as np

from app.dashboard_data import report_key
from engine import embedder


def build_index(texts):
    """Turn a list of report texts into a block of numbers, one row per report.

    Done once for the whole database, because encoding 150 reports takes a moment and looking one
    up afterwards is instant.
    """
    texts = list(texts)
    if not texts:
        return np.zeros((0, 384))
    return np.asarray(embedder.embed(texts))


def most_similar(query_index, matrix, k=3, exclude=()):
    """The positions of the k most similar reports to the one at `query_index`.

    Returns [(position, similarity), ...], most similar first. The report itself is always left
    out — a report is perfectly similar to itself, which would be a useless answer.
    """
    if matrix.shape[0] == 0:
        return []
    scores = matrix @ matrix[query_index]        # cosine similarity against every report at once
    skip = {query_index, *exclude}
    order = np.argsort(-scores)
    out = []
    for pos in order:
        pos = int(pos)
        if pos in skip:
            continue
        out.append((pos, float(scores[pos])))
        if len(out) == k:
            break
    return out


def similar_reports(df, row_id, matrix, k=3, human_levels=None):
    """The k most similar past reports to the report with this database row id.

    df must be the same table, in the same order, that `matrix` was built from.
    human_levels: {report_id: level} from app/feedback_store, so each match can say whether its
    level was checked by a person or is still only the engine's answer.

    Each match comes back as a dictionary with:
        report_id, report_text, risk_level (the engine's), similarity,
        human_level (a person's correction, or None), checked_by_human (True/False).
    """
    positions = df.index[df["id"] == row_id].tolist()
    if not positions:
        return []
    query = df.index.get_loc(positions[0])
    human_levels = human_levels or {}

    out = []
    for pos, score in most_similar(query, matrix, k=k):
        row = df.iloc[pos]
        # the SHARED key, so a report typed into the app during a demo (no report ID, and read
        # back from the database as None or NaN) is named the same way here, in the review queue
        # and in data/feedback.csv
        key = report_key(row)
        human = human_levels.get(str(key))
        out.append({
            "report_id": key,
            "report_text": row["report_text"],
            "risk_level": row["risk_level"],
            "site": row["site"],
            "similarity": score,
            "human_level": human,
            "checked_by_human": human is not None,
        })
    return out
