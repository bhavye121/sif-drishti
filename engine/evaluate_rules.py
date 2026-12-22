"""Run the rule engine on a labelled CSV and print recall / precision / F1 for HIGH.

  python -m engine.evaluate_rules            -> test_set.csv (the exam paper), saves baseline
  python -m engine.evaluate_rules --train    -> reports.csv (practice set, for developing rules)

case_notes.csv is used only to split the results by case type, never as an input.
"""
import json
import sys
import time

import pandas as pd

from engine import rules

DATA = "data"


def label(x):
    return "REVIEW" if x.startswith("REVIEW") else x


def metrics(df):
    actual = df["risk_level"] == "HIGH"
    pred = df["pred"] == "HIGH"
    tp = int((actual & pred).sum())
    fn = int((actual & ~pred).sum())
    fp = int((~actual & pred).sum())
    recall = tp / (tp + fn) if tp + fn else None
    precision = tp / (tp + fp) if tp + fp else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {"HIGH_in_set": tp + fn, "HIGH_caught": tp, "HIGH_missed": fn, "false_HIGH_alarms": fp,
            "recall_HIGH": recall, "precision_HIGH": precision, "f1_HIGH": f1}


def show(name, m):
    f = lambda v: "n/a" if v is None else f"{v:.2f}"
    print(f"{name}: HIGH reports {m['HIGH_in_set']}, caught {m['HIGH_caught']}, MISSED {m['HIGH_missed']}, "
          f"false HIGH alarms {m['false_HIGH_alarms']} | recall {f(m['recall_HIGH'])}  "
          f"precision {f(m['precision_HIGH'])}  F1 {f(m['f1_HIGH'])}")


def main():
    train = "--train" in sys.argv
    df = pd.read_csv(f"{DATA}/{'reports' if train else 'test_set'}.csv", keep_default_na=False)
    df["risk_level"] = df["risk_level"].map(label)
    start = time.perf_counter()
    results = [rules.assess(t) for t in df["report_text"]]
    per_report_ms = (time.perf_counter() - start) / len(df) * 1000
    df["pred"] = [r["risk_level"] for r in results]
    df["fired"] = [" ".join(r["rules_fired"]) for r in results]

    print(f"Rules only, on {'reports.csv (practice)' if train else 'test_set.csv (exam)'}, {len(df)} reports")
    overall = metrics(df)
    show("ALL", overall)
    print("\nConfusion table (rows = true label, columns = rules said):")
    print(pd.crosstab(df["risk_level"], df["pred"]))

    notes = pd.read_csv(f"{DATA}/case_notes.csv")
    hard = df.merge(notes, on="report_id")
    hard = hard[hard["case_type"] == "hard_no_keyword"]
    hard_res = metrics(hard)
    print()
    show("hard_no_keyword only", hard_res)
    for r in hard.itertuples():
        print(f"   {r.report_id} true={r.risk_level} rules said={r.pred}  {r.report_text[:70]}")

    if train:
        print("\nHIGH reports the rules missed:")
        for r in df[(df.risk_level == "HIGH") & (df.pred != "HIGH")].itertuples():
            print(f"   {r.report_id} said {r.pred}: {r.report_text[:90]}")
        return

    # hard_no_keyword across all 200 reports: fair for rules because nothing is trained
    both = pd.concat([pd.read_csv(f"{DATA}/reports.csv", keep_default_na=False), df.drop(columns=["pred", "fired"])])
    both["risk_level"] = both["risk_level"].map(label)
    both["pred"] = [rules.assess(t)["risk_level"] for t in both["report_text"]]
    hard_all = both.merge(notes, on="report_id")
    hard_all = hard_all[hard_all["case_type"] == "hard_no_keyword"]
    all13 = metrics(hard_all)
    show("hard_no_keyword, all 200 reports (train + test)", all13)

    out = {"model": "rules only", "data": "test_set.csv", "reports": len(df),
           "test_set": overall, "hard_no_keyword_test_only": hard_res,
           "hard_no_keyword_all_200": all13,
           "time_per_report_ms": round(per_report_ms, 3),
           "note": "Synthetic data. Rules written from reports.csv only. Model confidence is not the probability of injury."}
    with open("engine/baseline_rules.json", "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"\nTime per report: {per_report_ms:.3f} ms. Baseline saved to engine/baseline_rules.json")


if __name__ == "__main__":
    main()
