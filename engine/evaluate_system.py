"""Test the WHOLE combined system (model v0.5 + rules + thresholds) on test_set.csv, ONCE.

  python -m engine.evaluate_system

Refuses to run unless engine/thresholds.json is committed to Git (we choose thresholds first, on
training data only, and commit them before the test set is used). Refuses a second run unless you
add --again, so the exam paper is not used to tune anything.
"""
import glob
import json
import os
import subprocess
import sys
import time

import pandas as pd

from engine import decide, embedder, rules
from engine import model as M
from engine.evaluate_rules import label, metrics

OUT = "engine/baseline_system.json"                 # the OFFICIAL first run (rules v1)
OUT_V2 = "engine/baseline_system_rules_v2.json"     # the post-test re-run after the rules v2 bug fixes
AGAIN_LABEL = "after rules v2 bug fixes (post-test)"


def committed(path):
    tracked = subprocess.run(["git", "ls-files", "--error-unmatch", path], capture_output=True).returncode == 0
    clean = subprocess.run(["git", "status", "--porcelain", "--", path], capture_output=True, text=True).stdout.strip() == ""
    return tracked and clean


def main():
    if not committed(decide.THRESHOLDS_PATH):
        raise SystemExit(f"STOP: {decide.THRESHOLDS_PATH} is not committed yet. Commit the chosen thresholds first, then run this.")
    again = "--again" in sys.argv
    if again:
        if not os.path.exists(OUT):
            raise SystemExit(f"STOP: there is no official first run ({OUT}) to compare with.")
        if os.path.exists(OUT_V2):
            raise SystemExit(f"STOP: the post-test re-run already exists ({OUT_V2}).")
    elif os.path.exists(OUT):
        raise SystemExit(f"STOP: the test set was already used for the system ({OUT} exists). Add --again only if you really mean to; "
                         "the official first result is never overwritten.")

    df = pd.read_csv("data/test_set.csv", keep_default_na=False)
    df["risk_level"] = df["risk_level"].map(label)
    model, thr = decide._model()
    embedder.load()                                   # loaded once at app start, so keep it out of the timing
    start = time.perf_counter()
    results = [decide.analyse(t, model, thr) for t in df["report_text"]]
    ms = (time.perf_counter() - start) / len(df) * 1000
    df["pred"] = [r["risk_level"] for r in results]
    m = metrics(df)

    notes = pd.read_csv("data/case_notes.csv")
    hard = df.merge(notes, on="report_id")
    hard = hard[hard["case_type"] == "hard_no_keyword"]
    hm = metrics(hard)

    flagged = df["pred"].isin(["HIGH", "MEDIUM", "REVIEW REQUIRED"])
    real_high = df["risk_level"] == "HIGH"
    workload = {"reports": len(df), "sent_to_human": int(flagged.sum()),
                "of_which_HIGH": int((df["pred"] == "HIGH").sum()), "of_which_MEDIUM": int((df["pred"] == "MEDIUM").sum()),
                "of_which_REVIEW_REQUIRED": int((df["pred"] == "REVIEW REQUIRED").sum()),
                "not_flagged_LOW": int((df["pred"] == "LOW").sum()),
                "real_HIGH_total": int(real_high.sum()),
                "real_HIGH_labelled_HIGH_by_system": int((real_high & (df["pred"] == "HIGH")).sum()),
                "real_HIGH_reaching_a_human_at_any_level": int((real_high & flagged).sum()),
                "real_HIGH_missed_completely_called_LOW": int((real_high & ~flagged).sum()),
                "raised_by_rules": int(sum(r["model_level"] != r["risk_level"] for r in results))}

    f = lambda v: "n/a" if v is None else f"{v:.2f}"
    row = lambda name, x, t, hk: (f"| {name} | {f(x['recall_HIGH'])} | {f(x['precision_HIGH'])} | {f(x['f1_HIGH'])} | "
                                  f"{x['HIGH_missed']} of {x['HIGH_in_set']} | {x['false_HIGH_alarms']} | {hk} | {t:.3f} ms |")
    with open("engine/baseline_rules.json") as fh:
        base = json.load(fh)
    print("Test set: 50 reports, never used for training or tuning.\n")
    print("| Model | Recall (HIGH) | Precision | F1 | HIGH reports missed | False HIGH alarms | hard_no_keyword caught | Time per report |")
    print("|---|---|---|---|---|---|---|---|")
    print(row("Rules only", base["test_set"], base["time_per_report_ms"],
              f"{base['hard_no_keyword_test_only']['HIGH_caught']} of {base['hard_no_keyword_test_only']['HIGH_in_set']}"))
    for path in sorted(glob.glob("engine/model_card_v*.json")):
        with open(path) as fh:
            c = json.load(fh)
        if "test_metrics" in c and c["model_version"] in ("v0.2", "v0.5"):
            t = c["test_metrics"]
            print(row(f"{M.kind_name(c['settings'])} {c['model_version']}", t, t["time_per_report_ms"], t["hard_no_keyword_HIGH_caught"]))
    if again:
        with open(OUT) as fh:
            first = json.load(fh)
        print(row("**Combined system, rules v1: OFFICIAL first run**", first["test_set"], first["time_per_report_ms"],
                  f"{first['hard_no_keyword_test_only']['HIGH_caught']} of {first['hard_no_keyword_test_only']['HIGH_in_set']}"))
        rules_only_v2 = df.assign(pred=[rules.assess(t)["risk_level"] for t in df["report_text"]])
        print(row(f"Rules only, v2 ({AGAIN_LABEL})", metrics(rules_only_v2), 0.0, "not measured yet").replace("0.000 ms", "not measured yet"))
    name = f"Combined system, {AGAIN_LABEL}" if again else "**Combined system**"
    print(row(f"{name} (v0.5 + rules {rules.RULES_VERSION}, t_high {thr['t_high']}, t_conf {thr['t_conf']})", m, ms,
              f"{hm['HIGH_caught']} of {hm['HIGH_in_set']}"))
    print("\nConfusion table for the system (rows = true label, columns = system said):")
    print(pd.crosstab(df["risk_level"], df["pred"]))
    print("\nReview workload:")
    print(f"  {workload['sent_to_human']} of {workload['reports']} reports flagged for a human: "
          f"{workload['of_which_HIGH']} HIGH, {workload['of_which_MEDIUM']} MEDIUM, {workload['of_which_REVIEW_REQUIRED']} REVIEW REQUIRED; "
          f"{workload['not_flagged_LOW']} LOW not flagged.")
    print(f"  Real HIGH reports: {workload['real_HIGH_total']}. Labelled HIGH by the system: {workload['real_HIGH_labelled_HIGH_by_system']}. "
          f"Reaching a human at any level: {workload['real_HIGH_reaching_a_human_at_any_level']}. "
          f"Called LOW (missed completely): {workload['real_HIGH_missed_completely_called_LOW']}.")
    print(f"  Reports raised by the rules: {workload['raised_by_rules']}.")

    print("\nQueues (of the 50 reports):")
    for queue in ("HIGH", "MEDIUM", "REVIEW REQUIRED", "LOW"):
        got = df[df["pred"] == queue]
        print(f"  {queue:<16} {len(got):>2} reports   (of which really HIGH: {int((got['risk_level'] == 'HIGH').sum())}, "
              f"MEDIUM: {int((got['risk_level'] == 'MEDIUM').sum())}, LOW: {int((got['risk_level'] == 'LOW').sum())}, REVIEW: {int((got['risk_level'] == 'REVIEW').sum())})")

    print("\nWhere each of the real HIGH reports ended up:")
    print("  report   case type          model said        final level       raised by rules?  rules fired")
    high_rows = []
    for r, res in zip(df.itertuples(), results):
        if r.risk_level != "HIGH":
            continue
        case = notes.loc[notes["report_id"] == r.report_id, "case_type"].iloc[0]
        raised = res["model_level"] != res["risk_level"]
        fired = [i for i in res["rule_ids"] if not i.startswith("R-LSR")]
        high_rows.append({"report_id": r.report_id, "case_type": case, "model_level": res["model_level"],
                          "final_level": res["risk_level"], "raised_by_rules": raised, "rules_fired": fired})
        print(f"  {r.report_id}  {case:<18} {res['model_level']:<17} {res['risk_level']:<17} {'yes' if raised else 'no':<17} {', '.join(fired) or '-'}")
    workload["real_HIGH_reports"] = high_rows
    print("\nModel confidence is not the probability of injury. Learning indicator, not a site performance score.")

    out_path = OUT_V2 if again else OUT
    status = ("official first run" if not again else
              f"POST-TEST re-run, {AGAIN_LABEL}. The official result is {OUT} (rules v1). The negation bug was found by inspecting "
              "a test-set miss (SR-0166), so this is not an untouched estimate.")
    with open(out_path, "w") as fh:
        json.dump({"system": f"model v0.5 + rules {rules.RULES_VERSION} + thresholds", "rules_version": rules.RULES_VERSION,
                   "status": status, "thresholds": {"t_high": thr["t_high"], "t_conf": thr["t_conf"]},
                   "test_set": m, "hard_no_keyword_test_only": hm, "workload": workload, "time_per_report_ms": round(ms, 3),
                   "note": "Synthetic data. Thresholds chosen on training data only and committed before the first run."}, fh, indent=2)
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
