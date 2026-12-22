"""SIF-Drishti — screen 2: the HSE dashboard.

Shows, for each site, each activity and each IOGP Life-Saving Rule: how many reports there were,
how many our system rated HIGH, the SIF-precursor rate per 100 reports, and the failed controls
that came up most often. Above those tables: four KPI tiles, the latest HIGH reports, the next
reports waiting for a human, a month-by-month chart and a short "where precursors cluster" card.

This page is reached from the sidebar of the app. Start the app the same way as always:
    streamlit run app/streamlit_app.py

The counting is done in app/dashboard_data.py. The look (cards, badges, tiles) is in app/ui.py.
This file only draws. Nothing here decides a risk level; it counts answers the engine already gave.
Every number on this page is read from data/analysed.db, data/reports.csv or data/feedback.csv.
"""
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Streamlit runs a page script on its own, so this page cannot rely on the main script having
# run first. It fixes the import path and the working folder itself: the engine and the database
# are opened by short paths like "data/analysed.db", which only work from the project folder.
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import dashboard_data as dd       # noqa: E402
from app import feedback_store as fb       # noqa: E402
from app import nav                        # noqa: E402
from app import storage                    # noqa: E402
from app import ui                         # noqa: E402
from app.ui import esc, short                     # noqa: E402

st.set_page_config(page_title="SIF-Drishti — HSE dashboard", page_icon="📊", layout="wide")
nav.sidebar_links()

LEARNING_NOTE = "Learning indicator, not a site performance score."
TOO_FEW_MONTH = "too few reports to read a trend from"
NO_FAILED_CONTROL = "none found"


@st.cache_data(show_spinner="Reading the analysed reports…")
def load(db_version):
    """db_version is storage.data_version(). It is the cache key, so it must NOT start with an
    underscore: Streamlit leaves underscore arguments out of the key, and then a report saved on
    the Analyse page would never show up here."""
    return dd.load_analyses()


MODEL_ONLY_TAG = "Flagged by the model from the meaning of the text — no keyword evidence found."


def high_card_lines(row):
    """Headline, extra lines and optional tag for one card in "Latest HIGH reports".

    If the engine found a failed control, that is the headline. If it found none, the headline is
    the start of the report itself, so the card still says what happened. The tag is shown only
    when the engine's saved output shows the model alone made it HIGH with no rule matching any
    word (see dd.flagged_by_model_without_keywords); otherwise the excerpt stands on its own.
    """
    failure = str(row["failure"] or "").strip()
    energy = str(row["energy"] or "").strip()
    extra = [f"Energy: {energy}"] if energy and energy != NO_FAILED_CONTROL else []
    if failure and failure != NO_FAILED_CONTROL:
        return failure[0].upper() + failure[1:], extra, ""
    tag = MODEL_ONLY_TAG if dd.flagged_by_model_without_keywords(row) else ""
    return f"“{short(row['report_text'], 80)}”", extra, tag


# ---------------------------------------------------------------- the tables
def rate_text(row, unit="reports"):
    """The rate, always with the volume it came from.

    `unit` is the thing being counted underneath the rate: "reports" for the site and activity
    tables, "mentions" for the Life-Saving Rule table, where one report can be counted more than
    once. The header and the cell must always name the same denominator.
    """
    if not row["enough_volume"]:
        return (f"{row['high_per_100']:.1f} per 100 ({row['reports']} {unit}) "
                f"{ui.too_few(f'too few {unit} to read a rate from')}")
    return f"<b>{row['high_per_100']:.1f}</b> per 100 (from {row['reports']} {unit})"


def controls_cell(controls, unit="reports"):
    """The failed controls as readable English, with the rule ID beside each one as a small tag."""
    if not controls:
        return "<i>none recorded</i>"
    return "<br>".join(
        f"{esc(c['label'])} &nbsp;{' '.join(ui.chip(r) for r in c['rule_ids'])} "
        f"<span style='color:{ui.MUTED};'>({c['reports']} {unit})</span>" for c in controls)


def table_card(key, title, summary, group_heading, unit="reports", note=""):
    """One grouped table inside a card. Volume sits next to the rate in every single row.

    `unit` names what is being counted, and is used in the column headers AND in every cell, so a
    reader can never mistake the denominator.
    """
    with ui.card(key):
        ui.card_header(title, "table")
        if note:
            st.caption(note)
        if summary.empty:
            st.info("No reports to count yet. Run `python -m app.seed_db` to load data/reports.csv.")
            return
        rows = ["<table class='sd-table'><tr>"
                f"<th>{esc(group_heading)}</th><th>{esc(unit.capitalize())}</th><th>HIGH</th>"
                f"<th>SIF-precursor rate (per 100 {esc(unit)})</th>"
                "<th>Most common failed controls</th></tr>"]
        for _, r in summary.iterrows():
            dim = "" if r["enough_volume"] else " class='sd-dim'"
            rows.append(
                f"<tr{dim}><td><b>{esc(r['group'])}</b></td>"
                f"<td class='sd-num'>{r['reports']}</td><td class='sd-num'>{r['HIGH']}</td>"
                f"<td>{rate_text(r, unit)}</td><td>{controls_cell(r['failed_controls'], unit)}</td></tr>")
        rows.append("</table>")
        ui.show("".join(rows))
        st.caption(f"{LEARNING_NOTE} SIF-precursor rate = {unit} our system rated HIGH, per 100 "
                   f"{unit}. A group with fewer than {dd.MIN_VOLUME} {unit} is marked, because one "
                   f"{unit[:-1]} moves a small group's rate a long way.")


# ---------------------------------------------------------------- the monthly chart
def monthly_chart_spec(monthly):
    """A Vega-Lite chart (Streamlit draws these natively): HIGH and total reports per month.

    Months with fewer than MIN_VOLUME reports are drawn as grey points joined by a grey dashed
    line, with the legend entry "too few reports to read a trend from" — the same rule as a small
    site. The coloured lines are only drawn through runs of months that have enough reports.
    """
    rows, run, previous_enough = [], 0, False
    for _, m in monthly.iterrows():
        enough = bool(m["enough_volume"])
        if enough and not previous_enough:
            run += 1
        previous_enough = enough
        for series, column in (("HIGH reports", "HIGH"), ("Total reports", "reports")):
            rows.append({
                "month": m["month"].start_time.strftime("%Y-%m-01"),
                "month_label": m["month"].start_time.strftime("%b %Y"),
                "series": series,
                "count": int(m[column]),
                "month_total": int(m["reports"]),
                "enough": enough,
                "run": f"{series}-{run}" if enough else None,
                "colour_key": series if enough else f"Month with {TOO_FEW_MONTH}",
            })
    colour = {"field": "colour_key", "type": "nominal", "title": None,
              "scale": {"domain": ["HIGH reports", "Total reports", f"Month with {TOO_FEW_MONTH}"],
                        "range": [ui.HIGH_RED, ui.TOTAL_LINE, ui.TOO_FEW_GREY]},
              "legend": {"orient": "bottom", "labelFontSize": 13, "symbolSize": 120,
                         "labelLimit": 0}}
    x = {"field": "month", "type": "temporal", "timeUnit": "yearmonth", "title": None,
         "axis": {"format": "%b %Y", "labelAngle": 0, "labelFontSize": 12, "grid": False}}
    y = {"field": "count", "type": "quantitative", "title": "Reports",
         "axis": {"labelFontSize": 12, "titleFontSize": 12, "tickMinStep": 1}}
    tooltip = [{"field": "month_label", "title": "Month"},
               {"field": "series", "title": "Line"},
               {"field": "count", "title": "Count"},
               {"field": "month_total", "title": "Reports that month"}]
    return pd.DataFrame(rows), {
        "height": 290,
        "background": "#FFFFFF",
        "config": {"view": {"stroke": None}},
        "layer": [
            {"mark": {"type": "line", "strokeDash": [4, 4], "strokeWidth": 1.5,
                      "color": ui.TOO_FEW_GREY},
             "encoding": {"x": x, "y": y, "detail": {"field": "series"}}},
            {"transform": [{"filter": "datum.enough"}],
             "mark": {"type": "line", "strokeWidth": 3},
             "encoding": {"x": x, "y": y, "color": colour, "detail": {"field": "run"}}},
            {"mark": {"type": "point", "filled": True, "size": 70, "opacity": 1},
             "encoding": {"x": x, "y": y, "color": colour, "tooltip": tooltip}},
        ],
    }


# ---------------------------------------------------------------- the page
ui.top_bar("HSE dashboard")
ui.show("<div class='sd-intro'>Where SIF precursors are showing up: by site, by activity and by "
        "IOGP Life-Saving Rule. Every number counts what <b>our system</b> produced for reports it "
        "has analysed. It is not a count of injuries and not a score for any site.</div>")

df = load(storage.data_version())

if df.empty:
    st.error("The database is empty. From the project folder, run:  `python -m app.seed_db`  "
             "— that loads data/reports.csv through the engine so this dashboard has data.")
    st.stop()

total = len(df)
counts = dd.level_counts(df)
decisions = fb.latest_by_report()
waiting = dd.awaiting_review(df, set(decisions))
rate = counts["HIGH"] / total * 100

# ---- KPI tiles
k1, k2, k3, k4 = st.columns(4)
with k1:
    ui.kpi_tile("Reports analysed", total, "reports", note="every report in data/analysed.db")
with k2:
    ui.kpi_tile("HIGH", counts["HIGH"], "alert", note=f"of {total} reports, rated by the engine")
with k3:
    ui.kpi_tile("Awaiting review", len(waiting), "inbox",
                note="HIGH or REVIEW REQUIRED with no human decision yet on this laptop")
with k4:
    ui.kpi_tile("SIF-precursor rate", f"{rate:.1f}", "rate", unit="per 100",
                note=f"HIGH per 100 reports, from {total} reports", warn=LEARNING_NOTE)

# ---- main area: left (wide) and right (narrow) columns
left, right = st.columns([2, 1], gap="medium")

with left:
    # Latest HIGH reports
    latest = dd.latest_high(df, n=5)
    with ui.card("latest-high"):
        ui.card_header("Latest HIGH reports", "alert", note=f"{counts['HIGH']} HIGH in total")
        if latest.empty:
            st.caption("No HIGH reports yet.")
        else:
            items = []
            for _, r in latest.iterrows():
                headline, extra, tag = high_card_lines(r)
                meta = " · ".join(esc(x) for x in (r["site"], dd.report_key(r),
                                                    r["report_date"] or r["timestamp"][:10]))
                extra_html = "".join(f"<div class='sd-item-meta'>{esc(x)}</div>" for x in extra)
                tag_html = f"<div class='sd-item-tag'>{ui.chip(tag)}</div>" if tag else ""
                items.append(f"<div class='sd-item'><div><div class='sd-item-title'>{esc(headline)}"
                             f"</div>{tag_html}{extra_html}<div class='sd-item-meta'>{meta}</div>"
                             f"</div>{ui.badge('HIGH')}</div>")
            ui.show("".join(items))
            st.caption("Headline = the failed control the engine found. Where it found none, the "
                       "headline is the start of the report in quotes. Newest report date first; "
                       "nothing is filtered out. A human HSE officer is the final authority.")

    # Monthly chart
    monthly = dd.monthly_counts(df)
    with ui.card("monthly-chart"):
        ui.card_header("HIGH reports vs total reports, by month", "chart")
        if monthly.empty:
            st.caption("No report dates to chart yet.")
        else:
            data, spec = monthly_chart_spec(monthly)
            st.vega_lite_chart(data, spec, width="stretch")
            st.caption(f"Synthetic demonstration data. Months with fewer than {dd.MIN_VOLUME} "
                       f"reports are drawn in grey: {TOO_FEW_MONTH}. Reports typed into the "
                       "Analyse page are dated the day they were analysed.")

    # Where precursors cluster
    by_site = dd.summarise(df, "site")
    by_lsr = dd.summarise_life_saving_rules(df)
    top_control = dd.top_failed_controls(df, top=1)
    with ui.card("cluster"):
        ui.card_header("Where precursors cluster", "cluster")
        facts = []
        top_lsr = dd.top_groups(by_lsr[by_lsr["HIGH"] > 0]) if not by_lsr.empty else by_lsr
        if not top_lsr.empty:
            names = " and ".join(esc(g) for g in top_lsr["group"])
            each = " each" if len(top_lsr) > 1 else ""
            volumes = " and ".join(str(v) for v in top_lsr["reports"])
            facts.append(("Life-Saving Rule with the most HIGH mentions", names,
                          f"{int(top_lsr['HIGH'].iloc[0])} HIGH mentions{each} "
                          f"(out of {volumes} mentions in total)"))
        if top_control:
            c = top_control[0]
            facts.append(("Most common failed control", esc(c["label"][0].upper() + c["label"][1:]),
                          f"in {c['reports']} of {total} reports &nbsp;"
                          + " ".join(ui.chip(r) for r in c["rule_ids"])))
        smallest = dd.top_groups(by_site, "reports", largest=False)
        if not smallest.empty:
            n_small = int(smallest["reports"].iloc[0])
            warning = "" if smallest["enough_volume"].iloc[0] else " &nbsp;" + ui.too_few()
            facts.append(("Site with the fewest reports",
                          " and ".join(esc(g) for g in smallest["group"]),
                          f"{n_small} reports{warning}"))
        ui.show("".join(f"<div class='sd-fact'><div class='sd-fact-label'>{label}</div>"
                        f"<div class='sd-fact-value'>{value}</div>"
                        f"<div class='sd-fact-meta'>{meta}</div></div>"
                        for label, value, meta in facts))
        st.caption("Patterns in what was reported, counted from the engine's answers. Not a "
                   "ranking of sites: a site with more reports may simply report more honestly.")

with right:
    # Awaiting human review
    with ui.card("awaiting"):
        ui.card_header("Awaiting human review", "inbox", note=f"{len(waiting)} waiting")
        if waiting.empty:
            st.caption("Nothing waiting: every HIGH and REVIEW REQUIRED report has a decision.")
        else:
            items = []
            for _, r in waiting.head(4).iterrows():
                items.append(f"<div class='sd-item'><div><div class='sd-item-title'>"
                             f"{esc(short(r['report_text'], 70))}</div><div class='sd-item-meta'>"
                             f"{esc(r['site'])} · {esc(dd.report_key(r))}</div></div>"
                             f"{ui.badge(r['risk_level'])}</div>")
            ui.show("".join(items))
        try:
            st.page_link(nav.REVIEW_QUEUE_PAGE, label="View all →", icon=":material/fact_check:")
        except Exception:                                # noqa: BLE001 — started from the wrong file
            st.caption("Open the Review queue from the sidebar.")
        st.caption("Decisions are read from data/feedback.csv, which each laptop keeps for itself.")

    # How to read this
    share, n_labelled = dd.non_low_share()
    human, n_human = dd.human_label_counts()
    seeded = df[df["source"] == "seed:reports.csv"]
    engine = dd.level_counts(seeded)
    with ui.card("how-to-read"):
        ui.card_header("How to read this", "info")
        ui.show(f"<div class='sd-note-strong'>Synthetic demonstration data. {share:.0f}% of these "
                f"reports are non-LOW by design, so the rates here are not real-world rates.</div>"
                f"<div class='sd-note'>The {n_labelled} reports in data/reports.csv were written by "
                f"us to exercise the system, with hard cases deliberately over-represented. They are "
                f"not real OIL incidents.</div>"
                f"<div class='sd-note-strong'>{LEARNING_NOTE}</div>"
                f"<div class='sd-note'>A site near the top of a table may simply be a site whose "
                f"crew reports honestly and often. Reporting more is a good thing; these tables "
                f"point a human at what to look into next.</div>")
        rows = "".join(f"<tr><td>{ui.badge(lvl)}</td><td class='sd-num'>{engine[lvl]}</td>"
                       f"<td class='sd-num'>{human[lvl]}</td></tr>" for lvl in dd.LEVELS)
        ui.show(f"<div class='sd-fact-label' style='margin-top:12px;'>Engine vs our human labels"
                f"</div><table class='sd-table'><tr><th>Risk level</th><th>The engine said</th>"
                f"<th>We labelled by hand</th></tr>{rows}<tr><td><b>Total</b></td>"
                f"<td class='sd-num'><b>{sum(engine.values())}</b></td>"
                f"<td class='sd-num'><b>{n_human}</b></td></tr></table>"
                f"<div class='sd-note-strong'>The engine flags more reports as HIGH than we "
                f"labelled by hand. That is deliberate over-caution: we would rather a human reads "
                f"a safe report than miss a dangerous one.</div>")
        st.caption(f"Both columns cover the same {n_human} reports in data/reports.csv. This is a "
                   "comparison on reports the model was trained on, so it shows the system's "
                   "leaning, not its accuracy. Our measured accuracy is on the held-out test set: "
                   "see 'How we evaluated this' on the Analyse page.")

# ---- the full tables, ranked by rate per 100 (highest first)
st.caption("Ranked by SIF-precursor density, as the problem statement asks.")
table_card("by-site", "By site", dd.rank_by_density(by_site), "Site")
table_card("by-activity", "By activity", dd.rank_by_density(dd.summarise(df, "activity_shown")),
           "Activity",
           note="The activity the reporter filed it under, or, for reports typed straight into the "
                "app without one, the activity the engine read out of the text.")
table_card("by-lsr", "By IOGP Life-Saving Rule", dd.rank_by_density(by_lsr), "Life-Saving Rule",
           unit="mentions",
           note="A report can carry more than one Life-Saving Rule, so it is counted under each "
                "one it carries. These volumes therefore add up to more than the number of "
                "reports: this is a tally of rule mentions, not a split of the reports.")

with st.expander("Where this data comes from"):
    st.markdown(
        f"- **{len(seeded)} reports** were loaded from `data/reports.csv` by `python -m app.seed_db`, "
        "each one analysed live by the engine exactly as if it had been typed in.\n"
        f"- **{total - len(seeded)} reports** were typed into the Analyse page in this app.\n"
        "- `data/test_set.csv` is **not** here. It is our held-out exam paper and is kept out of "
        "the app so it can never be demonstrated or trained on.\n"
        "- The database file is `data/analysed.db`. It is not committed to GitHub, so after a "
        "fresh clone run `python -m app.seed_db` to fill it.")
    st.caption(f"{storage.count()} rows in data/analysed.db.")
