"""Choose t_high and t_conf for engine/decide.py using cross-validation on reports.csv ONLY.

Out-of-fold = every report is scored by a model that never saw it (5-fold stratified CV).
We tune on the MODEL'S OWN out-of-fold probabilities, with the rules left out, because the
rules were written from these same reports and would look better here than on new reports.
The rules are still applied on top at run time (they can only raise a level).

Objective: maximise HIGH F2 (recall counts 4x more than precision) SUBJECT TO flagging at most
MAX_HIGH_SHARE of reports as HIGH. Without that cap F2 picks "call almost everything HIGH".
test_set.csv is never opened here.

  python -m engine.tune_thresholds
"""
import json

import numpy as np
import pandas as pd
from sklearn.metrics import fbeta_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from engine import model as M
from engine.decide import combine, model_level, rule_floor
from engine.evaluate_rules import label

MAX_HIGH_SHARE = 0.40          # decided with the team: at most 40% of reports may be flagged HIGH
T_HIGH_GRID = np.round(np.arange(0.20, 0.61, 0.01), 2)
T_CONF_GRID = np.round(np.arange(0.24, 0.51, 0.01), 2)
PICK_SEED = 0
CHECK_SEEDS = range(5)


def oof_probs(X, y, seed):
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    P = cross_val_predict(M.build(), X, y, cv=folds, method="predict_proba")
    classes = sorted(y.unique())
    return [dict(zip(classes, p)) for p in P]


def score(levels, actual_high):
    pred = np.array([lv == "HIGH" for lv in levels])
    return {"F2_HIGH": float(fbeta_score(actual_high, pred, beta=2)), "recall_HIGH": float(recall_score(actual_high, pred)),
            "precision_HIGH": float(precision_score(actual_high, pred, zero_division=0)), "flagged_HIGH": int(pred.sum()),
            "REVIEW_REQUIRED": int(sum(lv == "REVIEW REQUIRED" for lv in levels)),
            "flagged_for_human": int(sum(lv in ("HIGH", "MEDIUM", "REVIEW REQUIRED") for lv in levels))}


def main():
    df = pd.read_csv("data/reports.csv", keep_default_na=False)
    X, y = df["report_text"], df["risk_level"].map(label)
    actual_high = (y == "HIGH").values
    cap = int(MAX_HIGH_SHARE * len(df))
    floors = [rule_floor(t) for t in X]

    probs = oof_probs(X, y, PICK_SEED)
    grid = []
    for th in T_HIGH_GRID:
        for tc in T_CONF_GRID:
            levels = [model_level(p, th, tc)[0] for p in probs]
            s = score(levels, actual_high)
            if s["flagged_HIGH"] <= cap:
                grid.append({"t_high": float(th), "t_conf": float(tc), **s})
    best_f2 = max(g["F2_HIGH"] for g in grid)
    tied = [g for g in grid if abs(g["F2_HIGH"] - best_f2) < 1e-9]
    # many settings tie: take the one nearest the middle of the tied plateau, so it is not on a knife edge
    mid_h, mid_c = np.median([g["t_high"] for g in tied]), np.median([g["t_conf"] for g in tied])
    chosen = min(tied, key=lambda g: (abs(g["t_high"] - mid_h) + abs(g["t_conf"] - mid_c), g["t_high"], g["t_conf"]))

    print(f"Out-of-fold probabilities, 5-fold stratified CV on reports.csv ({len(df)} reports, {int(actual_high.sum())} HIGH).")
    print(f"Cap: at most {cap} of {len(df)} reports flagged HIGH. {len(tied)} settings tie for the best F2; taking the middle of that group.\n")
    print("Chosen:", {k: round(v, 3) if isinstance(v, float) else v for k, v in chosen.items()})

    t_high, t_conf = chosen["t_high"], chosen["t_conf"]
    model_only = score([model_level(p, t_high, t_conf)[0] for p in probs], actual_high)
    with_rules = score([combine(model_level(p, t_high, t_conf)[0], f) for p, f in zip(probs, floors)], actual_high)
    print("\n| System (out-of-fold, training reports) | HIGH F2 | Recall | Precision | Flagged HIGH | REVIEW REQUIRED | Sent to a human |")
    print("|---|---|---|---|---|---|---|")
    for name, s in (("Model only (what we tuned)", model_only), ("Model + rules (optimistic: rules were written from these reports)", with_rules)):
        print(f"| {name} | {s['F2_HIGH']:.3f} | {s['recall_HIGH']:.2f} | {s['precision_HIGH']:.2f} | {s['flagged_HIGH']} | {s['REVIEW_REQUIRED']} | {s['flagged_for_human']} |")

    stability = []
    for seed in CHECK_SEEDS:
        pr = probs if seed == PICK_SEED else oof_probs(X, y, seed)
        stability.append(score([model_level(p, t_high, t_conf)[0] for p in pr], actual_high))
    f2s = [s["F2_HIGH"] for s in stability]
    print(f"\nSame thresholds on 5 different CV shuffles: HIGH F2 ranges {min(f2s):.3f} to {max(f2s):.3f}; flagged HIGH {min(s['flagged_HIGH'] for s in stability)} to {max(s['flagged_HIGH'] for s in stability)} of {len(df)}.")

    ph = np.array([p["HIGH"] for p in probs])
    share = model_only["REVIEW_REQUIRED"] / len(df)
    print(f"\nREVIEW REQUIRED share of training reports at these thresholds: {model_only['REVIEW_REQUIRED']} of {len(df)} = {share:.0%} "
          f"(model only), {with_rules['REVIEW_REQUIRED']} of {len(df)} = {with_rules['REVIEW_REQUIRED'] / len(df):.0%} (model + rules)."
          + ("  ** MORE THAN ABOUT 15%: show the team before committing **" if share > 0.15 else ""))
    print(f"Warning: v0.5 probabilities are compressed. P(HIGH) 5th to 95th percentile = {np.percentile(ph, 5):.3f} to {np.percentile(ph, 95):.3f}, so the "
          "'confidence' on a result card stays near 0.26 and t_conf hardly ever fires; REVIEW REQUIRED mostly comes from the model's REVIEW class.")

    out = {"model_version": M.MODEL_VERSION, "data_fingerprint": M.data_fingerprint(), "t_high": t_high, "t_conf": t_conf,
           "method": "5-fold stratified CV out-of-fold probabilities on reports.csv only; model only (rules excluded); maximise HIGH F2 subject to a cap",
           "max_high_share": MAX_HIGH_SHARE, "cap_reports_flagged_HIGH": cap, "ties_at_best_F2": len(tied),
           "oof_model_only": model_only, "oof_model_plus_rules_optimistic": with_rules,
           "review_required_share_model_only": round(share, 3),
           "reference_p_high_percentiles": [round(float(x), 5) for x in np.percentile(ph, np.arange(0, 101))],
           "reference_note": "out-of-fold P(HIGH) of the 150 training reports; used for the relative risk score on result cards",
           "stability_F2_over_5_shuffles": [round(x, 3) for x in f2s],
           "note": "Chosen before test_set.csv was used. Model confidence is not the probability of injury."}
    with open("engine/thresholds.json", "w") as fh:
        json.dump(out, fh, indent=2)
    print("\nSaved to engine/thresholds.json. test_set.csv was not opened.")


if __name__ == "__main__":
    main()
