"""Counting for the HSE dashboard: reads data/analysed.db and works out the tables.

Kept separate from the dashboard page so the maths can be tested on its own, without starting a
web page. There is no Streamlit in this file.

Three words used throughout:
  reports        — how many reports are in this group (the VOLUME).
  HIGH           — how many of them our system rated HIGH.
  HIGH per 100   — the SIF-precursor rate: HIGH divided by reports, times 100.

A rate on its own is misleading, so every function here returns the volume next to the rate, and a
group with very few reports is marked so nobody reads a rate into it.
"""
import json

import pandas as pd

from app import storage

# Below this many reports a rate is too shaky to mean anything: one report moves it enormously.
# With 150 seeded reports across 13 sites, a typical site has about 11.
MIN_VOLUME = 10

LEVELS = ["HIGH", "MEDIUM", "LOW", "REVIEW REQUIRED"]


def load_analyses(db_path=storage.DB_PATH):
    """Read every analysed report out of the database into a pandas table.

    Adds two worked-out columns:
      life_saving_rules_list — the Life-Saving Rules as a real list, not JSON text;
      failed_controls        — [(rule_id, what it means), ...] for the controls that were missing
                               or only partial, taken from the engine's own rule evidence.
    """
    with storage.session(db_path) as conn:
        df = pd.read_sql_query("SELECT * FROM analyses", conn)
    if df.empty:
        df["life_saving_rules_list"] = []
        df["failed_controls"] = []
        return df

    df["life_saving_rules_list"] = df["life_saving_rules"].apply(_load_list)
    df["failed_controls"] = df["full_result_json"].apply(_failed_controls_of)
    df["site"] = df["site"].fillna("(not recorded)").replace("", "(not recorded)")
    df["reported_activity"] = df["reported_activity"].fillna("").replace("", None)
    # what the reporter filed it under, falling back to what the engine read from the text
    df["activity_shown"] = df["reported_activity"].fillna(df["activity"])
    return df


def _load_list(value):
    try:
        return json.loads(value) if value else []
    except (TypeError, json.JSONDecodeError):
        return []


def _failed_controls_of(full_result_json):
    """Pull the missing and partial controls out of one saved result.

    Each one comes back as (rule_id, meaning), for example
    ("R-CTRL-NO-EXCLUSION", "no exclusion zone / person in line of fire").
    We read them from rule_evidence, where the rule ID and its meaning are already paired up.
    """
    try:
        result = json.loads(full_result_json)
    except (TypeError, json.JSONDecodeError):
        return []
    return [(e["rule_id"], e["meaning"]) for e in result.get("rule_evidence", [])
            if e.get("kind") in ("control missing", "control partial")]


def top_failed_controls(rows, top=3):
    """The most common failed controls in a group of reports, commonest first.

    Returns [{"label": ..., "rule_ids": [...], "reports": n}, ...] where `reports` is how many
    reports in the group had that failed control. A report is counted once per distinct control.
    """
    counts, rule_ids = {}, {}
    for controls in rows["failed_controls"]:
        # tuple() so this works whether the pairs arrive as tuples or as lists (JSON gives lists);
        # dict.fromkeys keeps the order and drops repeats, so a report counts once per control
        for rule_id, meaning in dict.fromkeys(tuple(c) for c in controls):
            counts[meaning] = counts.get(meaning, 0) + 1
            rule_ids.setdefault(meaning, [])
            if rule_id not in rule_ids[meaning]:
                rule_ids[meaning].append(rule_id)
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    return [{"label": label, "rule_ids": rule_ids[label], "reports": n} for label, n in ordered]


def summarise(df, column, min_volume=MIN_VOLUME, top_controls=3):
    """One row per group (per site, or per activity): volume, HIGH count, rate, failed controls.

    Sorted by HIGH count then volume. The dashboard tables re-sort this with rank_by_density()
    (rate per 100, highest first, as the problem statement asks); there, a small group can rise to
    the top on one report, which is why every row keeps its volume and its too-few-reports marker.
    """
    if df.empty:
        return pd.DataFrame(columns=["group", "reports", "HIGH", "high_per_100",
                                     "enough_volume", "failed_controls"])
    out = []
    for name, rows in df.groupby(column, dropna=False):
        reports = len(rows)
        high = int((rows["risk_level"] == "HIGH").sum())
        out.append({
            "group": name,
            "reports": reports,
            "HIGH": high,
            "high_per_100": round(high / reports * 100, 1),
            "enough_volume": reports >= min_volume,
            "failed_controls": top_failed_controls(rows, top=top_controls),
        })
    return (pd.DataFrame(out)
            .sort_values(["HIGH", "reports"], ascending=False, ignore_index=True))


def summarise_life_saving_rules(df, min_volume=MIN_VOLUME, top_controls=3):
    """Same table, but grouped by IOGP Life-Saving Rule.

    A report can carry more than one Life-Saving Rule, so it is counted under each one it carries.
    That means these volumes add up to more than the number of reports — this is a tally of rule
    mentions, not a split of the reports.
    """
    if df.empty:
        return summarise(df, "site", min_volume)
    exploded = df.explode("life_saving_rules_list")
    exploded = exploded[exploded["life_saving_rules_list"].notna()]
    if exploded.empty:
        return pd.DataFrame(columns=["group", "reports", "HIGH", "high_per_100",
                                     "enough_volume", "failed_controls"])
    return summarise(exploded, "life_saving_rules_list", min_volume, top_controls)


def level_counts(df):
    """How many reports the ENGINE put in each risk level."""
    counts = df["risk_level"].value_counts().to_dict() if not df.empty else {}
    return {level: int(counts.get(level, 0)) for level in LEVELS}


def human_label_counts(csv_path="data/reports.csv"):
    """How many reports WE labelled in each risk level by hand, in the CSV.

    The CSV writes the fourth class as REVIEW; the engine writes REVIEW REQUIRED. Same thing.
    """
    df = pd.read_csv(csv_path, keep_default_na=False)
    counts = df["risk_level"].value_counts().to_dict()
    out = {level: int(counts.get("REVIEW" if level == "REVIEW REQUIRED" else level, 0))
           for level in LEVELS}
    return out, len(df)


def non_low_share(csv_path="data/reports.csv"):
    """The share of our hand-labelled reports that are NOT LOW, as a percentage.

    Worked out from the file every time rather than typed in, so the caveat printed on the
    dashboard cannot drift away from the data.
    """
    df = pd.read_csv(csv_path, keep_default_na=False)
    return (df["risk_level"] != "LOW").sum() / len(df) * 100, len(df)


# ---------------------------------------------------------------- for the dashboard's top cards

def report_key(row):
    """SR-0042 for a seeded report, app-17 for one typed into the app.

    The same key the Review queue page and data/feedback.csv use, so a decision recorded there
    can be matched to a row here.
    """
    rid = row["report_id"]
    if isinstance(rid, str) and rid:
        return rid
    # int() so a row pandas has read as a float cannot produce "app-12.0" here and "app-12"
    # somewhere else: this key is what matches a decision in data/feedback.csv to its report.
    try:
        return f"app-{int(row['id'])}"
    except (TypeError, ValueError):
        return f"app-{row['id']}"


def report_dates(df):
    """Each report's date as a real date. A report without one falls back to the day it was
    analysed, so a report typed into the app still lands in the right month."""
    return pd.to_datetime(df["report_date"].fillna(df["timestamp"].str[:10]), errors="coerce")


def latest_high(df, n=5):
    """The n most recent HIGH reports, newest report date first (then newest row first)."""
    high = df[df["risk_level"] == "HIGH"].assign(_date=lambda d: report_dates(d))
    return (high.sort_values(["_date", "id"], ascending=False, na_position="last")
            .drop(columns="_date").head(n))


def awaiting_review(df, decided_keys, levels=("HIGH", "REVIEW REQUIRED")):
    """HIGH and REVIEW REQUIRED reports nobody has recorded a decision for yet.

    Same rule and same order (newest row first) as the Review queue page. `decided_keys` is the
    set of report keys that already have a decision in data/feedback.csv.
    """
    queue = df[df["risk_level"].isin(levels)]
    if queue.empty:
        return queue
    waiting = queue[~queue.apply(lambda r: report_key(r) in decided_keys, axis=1)]
    return waiting.sort_values("id", ascending=False)


def monthly_counts(df, min_volume=MIN_VOLUME):
    """Reports and HIGH reports per calendar month, from each report's date.

    Every month between the first and the last report is listed, even a month with none, so the
    chart never quietly joins two distant months. A month with fewer than `min_volume` reports is
    marked enough_volume = False, the same rule as a small site.

    A report without a report date falls back to the day it was analysed.
    """
    columns = ["month", "reports", "HIGH", "enough_volume"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    dates = report_dates(df)
    known = df.assign(month=dates.dt.to_period("M"))[dates.notna()]
    if known.empty:
        return pd.DataFrame(columns=columns)
    reports = known.groupby("month").size()
    high = known[known["risk_level"] == "HIGH"].groupby("month").size()
    months = pd.period_range(known["month"].min(), known["month"].max(), freq="M")
    out = pd.DataFrame({"month": months})
    out["reports"] = [int(reports.get(m, 0)) for m in months]
    out["HIGH"] = [int(high.get(m, 0)) for m in months]
    out["enough_volume"] = out["reports"] >= min_volume
    return out


def top_groups(summary, column="HIGH", largest=True):
    """Every row of a summary table that shares the top (or bottom) value of `column`.

    Returns all of them, not just the first, so a tie is shown as a tie instead of the table's
    sort order quietly picking a winner.
    """
    if summary.empty:
        return summary
    target = summary[column].max() if largest else summary[column].min()
    return summary[summary[column] == target]


def _is_empty(value):
    """True for None, NaN, "" and the JSON text "[]" (how the database stores an empty list)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return True
    return str(value).strip() in ("", "[]")


def flagged_by_model_without_keywords(row):
    """True when the engine's saved output shows the model alone made this report HIGH and no
    rule matched a single word in it.

    Read from what the engine already saved, never re-worked out:
      model_level == "HIGH"   the model itself said HIGH;
      rules_floor is empty    the rules did not raise the level;
      rule_ids is empty       no rule matched anything, not even a high-energy word.
    If any rule matched (for example "work at height" with no failed control), this is False,
    because "no keyword evidence found" would then not be true.
    """
    return (row["risk_level"] == "HIGH" and row["model_level"] == "HIGH"
            and _is_empty(row["rules_floor"]) and _is_empty(row["rule_ids"]))


def rank_by_density(summary):
    """Sort a summary table by SIF-precursor rate per 100, highest first, as the problem statement
    asks. Ties are broken by volume (more reports first), then by name so the order is stable.

    Nothing is dropped or hidden: small groups stay in the table with their too-few marker.
    """
    if summary.empty:
        return summary
    return summary.sort_values(["high_per_100", "reports", "group"],
                               ascending=[False, False, True], ignore_index=True)
