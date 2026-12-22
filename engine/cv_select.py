"""Pick the best model settings using 5-fold stratified cross-validation on reports.csv ONLY.

Cross-validation = split the 150 training reports into 5 groups, train on 4, test on the
5th, and rotate. Every report gets predicted once by a model that never saw it.
"Stratified" = every group keeps the same mix of HIGH / MEDIUM / LOW / REVIEW.
test_set.csv is never opened here.

We choose by HIGH F2: like F1 but recall counts 4x more than precision, because
missing a HIGH report is worse than a false alarm.

Candidates: (1) word-based TF-IDF (12 settings), (2) sentence embeddings, (3) embeddings + the
rule engine's features (hybrid). Each embedding candidate is tried at C = 0.1, 1 and 10.

  python -m engine.cv_select
"""
import itertools
import json

import pandas as pd
from sklearn.metrics import fbeta_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from engine import model as M
from engine.evaluate_rules import label

STOP_OPTIONS = ["none", "english_except_negations"]
CHAR_OPTIONS = [None, [3, 5]]
C_OPTIONS = [0.1, 1, 10]
PICK_SEED = 0            # the pick uses this one shuffle, as asked
CHECK_SEEDS = range(5)   # extra shuffles, shown only to see how stable the ranking is


def candidates():
    """All settings to compare, simplest first (ties go to the earlier one)."""
    out = [{**M.SETTINGS, "features": "tfidf", "embedding_model": None, "stop_words": stop, "char_ngrams": char, "C": c}
           for stop, char, c in itertools.product(STOP_OPTIONS, CHAR_OPTIONS, C_OPTIONS)]
    for kind in ("embeddings", "embeddings+rules"):
        out += [{**M.SETTINGS, "features": kind, "embedding_model": M.EMBEDDING_MODEL, "stop_words": "none",
                 "char_ngrams": None, "C": c} for c in C_OPTIONS]
    return out


def describe(s):
    if s["features"] == "embeddings":
        return "embeddings (MiniLM)"
    if s["features"] == "embeddings+rules":
        return "embeddings + rule features"
    stop = "stop words removed" if s["stop_words"] != "none" else "words"
    return f"TF-IDF {stop}" + (" + char 3-5" if s["char_ngrams"] else "")


def cv_scores(settings, X, y, seed):
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    pred = cross_val_predict(M.build(settings), X, y, cv=folds)
    return {
        "F2_HIGH": fbeta_score(y, pred, beta=2, labels=["HIGH"], average=None)[0],
        "recall_HIGH": recall_score(y, pred, labels=["HIGH"], average=None)[0],
        "precision_HIGH": precision_score(y, pred, labels=["HIGH"], average=None, zero_division=0)[0],
        "HIGH_missed": int(((y == "HIGH") & (pred != "HIGH")).sum()),
        "false_HIGH_alarms": int(((y != "HIGH") & (pred == "HIGH")).sum()),
    }


def main():
    df = pd.read_csv("data/reports.csv", keep_default_na=False)
    X, y = df["report_text"], df["risk_level"].map(label)
    rows = []
    for settings in candidates():
        r = cv_scores(settings, X, y, PICK_SEED)
        r["F2_HIGH_mean_of_5_shuffles"] = sum(cv_scores(settings, X, y, s)["F2_HIGH"] for s in CHECK_SEEDS) / len(CHECK_SEEDS)
        r["settings"] = settings
        rows.append(r)

    # ties go to the earlier (simpler, more regularised) setting because max() keeps the first
    winner = max(rows, key=lambda r: round(r["F2_HIGH"], 6))
    print(f"5-fold stratified CV on reports.csv ({len(df)} reports, {int((y == 'HIGH').sum())} HIGH). Pick = HIGH F2 on shuffle {PICK_SEED}.\n")
    print("| Features | C | HIGH F2 | Recall | Precision | HIGH missed | False alarms | F2 mean of 5 shuffles |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        s = r["settings"]
        mark = "  <- winner" if r is winner else ""
        print(f"| {describe(s)} | {s['C']} | {r['F2_HIGH']:.3f} | {r['recall_HIGH']:.2f} | "
              f"{r['precision_HIGH']:.2f} | {r['HIGH_missed']} | {r['false_HIGH_alarms']} | {r['F2_HIGH_mean_of_5_shuffles']:.3f} |{mark}")
    best_mean = max(rows, key=lambda r: r["F2_HIGH_mean_of_5_shuffles"])
    if best_mean is not winner:
        print("\nNote: a different setting has the best average over 5 shuffles, so the gap is within noise:", best_mean["settings"])

    out = {"method": "5-fold stratified CV on reports.csv only, pick = HIGH F2 (beta=2)", "data_fingerprint": M.data_fingerprint(),
           "winner": {k: v for k, v in winner.items() if k != "settings"}, "winner_settings": winner["settings"],
           "all_results": rows}
    with open("engine/cv_results.json", "w") as fh:
        json.dump(out, fh, indent=2, default=float)
    print("\nWinner settings:", json.dumps(winner["settings"]))
    print("Saved to engine/cv_results.json. test_set.csv was not opened.")


if __name__ == "__main__":
    main()
