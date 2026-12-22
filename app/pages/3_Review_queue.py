"""SIF-Drishti — screen 3: the review queue.

The reports our system rated HIGH or REVIEW REQUIRED, newest first, for a human HSE officer to
agree with (Confirm) or disagree with (Correct). Opening a report also shows the three most similar
past reports: "have we seen this before?"

Every decision is written to data/feedback.csv by app/feedback_store.py. Nothing retrains. The
engine cannot even read that file — see the comment at the top of app/feedback_store.py.

The look (cards, badges, tiles) comes from app/ui.py, so the four risk colours are the same here
as on every other screen. The expander headings are plain text on purpose: Streamlit's own
:red-badge[] styling draws a pale tint, not our HIGH red, so the real badge goes inside.

Start the app the same way as always:
    streamlit run app/streamlit_app.py
"""
import json
import os
import sys
from pathlib import Path

import streamlit as st

# Streamlit runs a page script on its own, so this page cannot rely on the main script having
# run first. It fixes the import path and the working folder itself: the engine and the database
# are opened by short paths like "data/analysed.db", which only work from the project folder.
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import dashboard_data as dd        # noqa: E402
from app import nav                         # noqa: E402
from app import explain                     # noqa: E402
from app import feedback_store as fb        # noqa: E402
from app import similar as sim              # noqa: E402
from app import storage                     # noqa: E402
from app import ui                          # noqa: E402
from app.ui import esc, short                      # noqa: E402

st.set_page_config(page_title="SIF-Drishti — review queue", page_icon="✅", layout="wide")
nav.sidebar_links()

QUEUE_LEVELS = ["HIGH", "REVIEW REQUIRED"]
CONFIDENCE_NOTE = "Model confidence is not the probability of injury."


@st.cache_data(show_spinner="Reading the analysed reports…")
def load_reports(db_version):
    """db_version is storage.data_version(), the cache key (no underscore — see the dashboard)."""
    return dd.load_analyses()


@st.cache_data(show_spinner=False)
def load_review_budget():
    """The share of reports we agreed the system may flag HIGH, set before the thresholds were
    chosen so it could not buy recall by flagging everything. Read, never written."""
    try:
        with open("engine/thresholds.json") as fh:
            return float(json.load(fh).get("max_high_share", 0.4))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return 0.4


@st.cache_resource(show_spinner="Reading the meaning of every past report…")
def load_index(texts):
    """Encode every report once. Cached, so opening a report afterwards is instant."""
    return sim.build_index(texts)


def show_similar(matches):
    """The three closest past reports in meaning, closest first.

    No similarity number is printed: a number between 0 and 1 beside a risk level invites somebody
    to read it as a probability, and it is not one. The order is the information.
    """
    if not matches:
        st.caption("No other reports to compare with yet.")
        return
    for rank, m in enumerate(matches, start=1):
        if m["checked_by_human"]:
            tags = ui.outline_chip(f"✓ checked by a person: {m['human_level']}")
            if m["human_level"] != m["risk_level"]:
                tags += " " + ui.chip(f"engine had said {m['risk_level']}")
        else:
            tags = (ui.badge(m["risk_level"]) + " " +
                    ui.chip("engine's answer, not yet checked by a person"))
        ui.show(f"<div class='sd-similar'><div class='sd-similar-rank'>#{rank} closest in meaning"
                f"</div>{tags} <span class='sd-item-meta' style='display:inline;'>"
                f"{esc(m['report_id'])} · {esc(m['site'])}</span>"
                f"<div style='margin-top:5px;'>{esc(m['report_text'])}</div></div>")
    st.caption("Closest first. “Closest in meaning” compares what the two reports are about, so "
               "two reports can match without sharing a single word.")


def record(action, row, human_level, reason=""):
    """Write one decision to data/feedback.csv and remember it for this screen."""
    fb.append_feedback(
        report_id=dd.report_key(row), engine_level=row["risk_level"], human_level=human_level,
        action=action, reason=reason, db_row_id=int(row["id"]),
        model_version=row["model_version"] or "", rules_version=row["rules_version"] or "",
        decision_version=row["decision_version"] or "")
    st.session_state["feedback_version"] = st.session_state.get("feedback_version", 0) + 1


def show_report(row, decided):
    """Everything inside one opened report: the evidence, the decision buttons, similar cases."""
    ui.show(ui.badge(row["risk_level"]) + " " +
            ui.chip(f"risk score: higher than {row['relative_percentile']}% of past reports") +
            " " + ui.chip(f"model {row['model_version']} · rules {row['rules_version']}"))
    st.caption(f"{CONFIDENCE_NOTE} The risk score is this report's place among past reports, "
               "not a chance of injury.")

    # Where the level came from. A low risk score beside a HIGH badge looks self-contradictory
    # until you can see that the model read it lower and the RULES raised it.
    ui.why_line(explain.from_row(row))

    ui.show(ui.quote(row["report_text"]))

    lsr = row["life_saving_rules_list"]
    left, right = st.columns(2)
    with left:
        ui.show(ui.facts([
            ("Failed control", esc(row["failure"])),
            ("Control expected", esc(row["control_expected"])),
            ("Barrier status", esc(row["barrier_status"])),
        ]))
    with right:
        ui.show(ui.facts([
            ("Life-Saving Rules", " ".join(ui.chip(x) for x in lsr) if lsr else "<i>none matched</i>"),
            ("Activity", esc(row["activity_shown"])),
            ("Energy", esc(row["energy"])),
        ]))

    if decided:
        reason = f" Reason: “{decided['reason']}”" if decided["reason"] else ""
        ui.note(f"<b>Already reviewed on {esc(decided['timestamp'])}: {esc(decided['action'])}</b> "
                f"— a person says this is {ui.badge(decided['human_level'])}.{esc(reason)}<br>"
                f"<span class='sd-item-meta'>You can record a new decision below; the earlier one "
                f"is kept in the file.</span>", "shield")

    st.markdown("##### Your decision")
    agree, disagree = st.columns([1, 2])

    with agree:
        if st.button("Confirm", key=f"confirm_{row['id']}", type="primary", width="stretch",
                     help=f"You agree this report is {row['risk_level']}."):
            record(fb.CONFIRM, row, row["risk_level"])
            st.rerun()
        st.caption(f"I agree: this is {row['risk_level']}.")

    with disagree:
        with st.form(f"correct_{row['id']}"):
            st.caption("I disagree — the right level is:")
            new_level = st.selectbox("Correct level", fb.LEVELS,
                                     index=fb.LEVELS.index(row["risk_level"])
                                     if row["risk_level"] in fb.LEVELS else 0,
                                     key=f"level_{row['id']}", label_visibility="collapsed")
            reason = st.text_input("Reason (optional, one line)",
                                   placeholder="why the level should be different",
                                   key=f"reason_{row['id']}")
            if st.form_submit_button("Correct", width="stretch"):
                record(fb.CORRECT, row, new_level, reason)
                st.rerun()

    st.caption(fb.NO_RETRAIN_NOTE)

    st.markdown("##### Have we seen this before?")
    st.caption("The three past reports closest in meaning to this one.")
    show_similar(sim.similar_reports(df, row["id"], matrix, k=3, human_levels=human_levels))


# ---------------------------------------------------------------- the page
ui.top_bar("Review queue")
ui.show("<div class='sd-intro'>The reports our system rated <b>HIGH</b> or "
        "<b>REVIEW REQUIRED</b>, newest first. A human HSE officer is the final authority: the "
        "buttons below record what <b>you</b> decide, not what the system decided.</div>")
ui.note(f"<b>{esc(fb.NO_RETRAIN_NOTE)}</b>")

df = load_reports(storage.data_version())
if df.empty:
    st.error("No analysed reports yet. From the project folder, run:  `python -m app.seed_db`")
    st.stop()

# The embedding index covers EVERY report, so a HIGH report can be matched against a LOW one.
matrix = load_index(tuple(df["report_text"]))
decisions = fb.latest_by_report()
human_levels = {k: v["human_level"] for k, v in decisions.items()}

queue = df[df["risk_level"].isin(QUEUE_LEVELS)].sort_values("id", ascending=False)
reviewed_count = sum(1 for _, r in df.iterrows() if dd.report_key(r) in decisions)

only_unreviewed = st.checkbox("Hide reports I have already reviewed", value=False)
if only_unreviewed:
    queue = queue[~queue.apply(lambda r: dd.report_key(r) in decisions, axis=1)]

total = len(df)
n_high = int((df["risk_level"] == "HIGH").sum())
n_review = int((df["risk_level"] == "REVIEW REQUIRED").sum())

k1, k2, k3, k4 = st.columns(4)
with k1:
    ui.kpi_tile("In the queue", len(queue), "inbox",
                note="HIGH and REVIEW REQUIRED reports shown below")
with k2:
    ui.kpi_tile("HIGH", int((queue["risk_level"] == "HIGH").sum()), "alert",
                note="in the queue: a full HSE review each")
with k3:
    ui.kpi_tile("REVIEW REQUIRED", int((queue["risk_level"] == "REVIEW REQUIRED").sum()), "info",
                note="too vague to judge: ask the reporter for detail")
with k4:
    ui.kpi_tile("Reviewed so far", reviewed_count, "reports",
                note="decisions recorded in data/feedback.csv on this laptop")
st.caption("MEDIUM reports also carry 'HSE review required' on their result card; this queue "
           "shows HIGH and REVIEW REQUIRED, the two that need a person's eyes first.")

# The two kinds of work in this queue are not the same size of job, so they are counted separately.
budget = load_review_budget()
inside = "inside" if n_high / total <= budget else "above"
with ui.card("workload"):
    ui.card_header("How much work this queue is asking for", "rate",
                   note=f"out of {total} analysed reports")
    ui.show(ui.facts([
        ("HIGH — a full HSE review",
         f"<b>{n_high} of {total} ({n_high / total * 100:.0f}%)</b> — {inside} our "
         f"{budget * 100:.0f}% review budget"),
        ("REVIEW REQUIRED — ask the reporter for detail",
         f"<b>{n_review} of {total} ({n_review / total * 100:.0f}%)</b>"),
    ]))
    st.caption(f"The {budget * 100:.0f}% review budget is the cap we set before choosing the "
               "thresholds (`max_high_share` in engine/thresholds.json), so the system could not "
               "buy recall by flagging everything. Synthetic data: these shares are not "
               "real-world rates.")

if queue.empty:
    ui.note("<b>Nothing left in the queue.</b> Every HIGH and REVIEW REQUIRED report has a "
            "decision recorded on this laptop.", "shield")
    st.stop()

for _, row in queue.iterrows():
    key = dd.report_key(row)
    decided = decisions.get(key)
    heading = f"{row['risk_level']} · {key} · {row['site']} — {short(row['report_text'])}"
    if decided:
        heading = ("✅ " if decided["action"] == fb.CONFIRM else "✏️ ") + heading
    with st.expander(heading):
        show_report(row, decided)

with st.expander("Where the decisions are saved"):
    st.markdown(
        f"- Every Confirm and every Correct appends one row to `{fb.FEEDBACK_PATH}`.\n"
        "- The file is only ever **appended to**, so an earlier decision is never overwritten.\n"
        "- Each row records the model and rules version, so a future training round knows which "
        "engine the officer was disagreeing with.\n"
        f"- **{fb.NO_RETRAIN_NOTE}** The writer lives in `app/`, and nothing in `engine/` imports "
        "from `app/`, so the engine has no way to reach this file at all.\n"
        "- `data/feedback.csv` is not committed to Git: each of us clicks on our own laptop.")
    rows = fb.read_feedback()
    st.caption(f"{len(rows)} decisions recorded so far.")
    if rows:
        st.dataframe(rows[::-1], width="stretch", hide_index=True)
