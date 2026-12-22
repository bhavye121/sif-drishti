"""SIF-Drishti — screen 1: paste a report, press Analyse, read the result card.

Run it from the project folder C:\\sif-drishti with:
    streamlit run app/streamlit_app.py

What this file does:
  1. loads the engine ONCE when the app starts (the model is slow to load, fast to use);
  2. lets you type a report or pick one of three sample reports;
  3. calls engine/decide.py, which is the only thing allowed to decide a risk level;
  4. draws the result card;
  5. saves the result into data/analysed.db.

This screen never decides anything itself. It shows what the engine returned, and says in one line
why that level came out (app/explain.py). A human HSE officer is always the final authority.

The look comes from app/ui.py, so the four risk colours are the same on every screen.
"""
import json
import os
import sys
from pathlib import Path

import streamlit as st

# The engine opens files by short paths like "engine/thresholds.json", so the app must run from the
# project folder and must be able to find the engine/ package. These four lines make that true no
# matter which folder Streamlit was started from.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app import explain                     # noqa: E402
from app import highlight                   # noqa: E402
from app import input_check                 # noqa: E402
from app import nav                         # noqa: E402
from app import storage                     # noqa: E402
from app import ui                          # noqa: E402
from app.highlight import highlighted_report  # noqa: E402
from app.ui import esc                      # noqa: E402
from engine import decide                   # noqa: E402

st.set_page_config(page_title="SIF-Drishti — analyse a report", page_icon="🛢️", layout="wide")
nav.sidebar_links()

DISCLAIMER = "Model confidence is not the probability of injury."
EMPTY_VALUES = ("", "none found")           # lines the card hides instead of printing

# Three sample reports for the demo. Each one is analysed LIVE by the engine when you press
# Analyse — no answer is stored here. The labels say what the engine produced on 2026-09-20 with
# model v0.5 and rules v2; if the engine changes, the answer on screen changes with it.
SAMPLES = {
    "— Type my own report —": "",
    "Sample 1 · came out HIGH (casing lift, no exclusion zone)":
        "Casing lift at workover site. Helper standing under the suspended load, "
        "no exclusion zone. Load swung, nobody hurt.",
    "Sample 2 · came out LOW (work at height with fall protection in place)":
        "Tank gauging at height, fall arrest anchored, handrail intact, ground below kept clear "
        "by the helper.",
    "Sample 3 · came out REVIEW REQUIRED (too vague to judge)":
        "Worker was doing some job at the site, not sure what happened.",
}

EEI_QUESTIONS = {
    "Q1_high_energy_present": "Was high energy present?",
    "Q2_released_with_worker_close": "Was it released with a worker in contact or close?",
    "Q3_serious_injury": "Was a serious injury sustained?",
    "Q4_direct_control_present": "Was a direct control present?",
}


# ---------------------------------------------------------------- loading the engine, once
@st.cache_resource(show_spinner="Loading the model… (this happens once, when the app starts)")
def load_engine():
    """Load the trained model, the thresholds and the meaning-reader ONE time.

    st.cache_resource means Streamlit keeps these in memory and hands the same ones back on every
    button press, instead of reading them from disk again. That is what makes each report fast.
    """
    from engine import embedder
    from engine import model as M

    model = M.load_model()                  # engine/model_v0.5.joblib
    thresholds = decide.load_thresholds()   # engine/thresholds.json — the two cut-off numbers
    embedder.load()                         # the 384-number meaning reader, loaded now not later
    return model, thresholds


@st.cache_data(show_spinner=False)
def load_measured_results():
    """Read the measured test-set numbers written by Tasks 2, 3 and 4. Never typed in by hand."""
    out = {}
    for key, path in (("rules", "engine/baseline_rules.json"),
                      ("model", "engine/baseline_model.json"),
                      ("system", "engine/baseline_system.json")):
        try:
            with open(path) as fh:
                out[key] = json.load(fh)
        except (OSError, json.JSONDecodeError):
            out[key] = None
    return out


# ---------------------------------------------------------------- the result card
def evidence_rows(result):
    """The few facts an HSE officer acts on, with anything the engine did not find left out.

    "Failed control" and "Control expected" sit next to each other on purpose: what was missing,
    and what should have been there, is the pair somebody has to act on.
    """
    rows = []
    for label, value in (("Energy", result["energy"]["value"]),
                         ("Exposure", result["exposure"]["value"]),
                         ("Failed control", result["failure"]["value"]),
                         ("Control expected", result["control_expected"])):
        if str(value).strip().lower() not in EMPTY_VALUES:
            rows.append((label, esc(value)))
    return rows


def show_result(text, result, saved_row_id, save_error):
    level = result["risk_level"]
    # If the engine found nothing at all, say so loudly: LOW must never be read as "safe" when the
    # system simply could not read the text. The badge goes neutral grey and the engine's own
    # answer is printed inside it, so nothing is hidden.
    unrecognised = input_check.nothing_recognised(result)
    ui.big_badge(level, unrecognised)

    if unrecognised:
        with ui.card("nothing-recognised"):
            ui.card_header("Why this happened, and what to do", "alert")
            st.markdown(input_check.NOTHING_RECOGNISED_MESSAGE)

    # One line saying WHERE this level came from: the model, the rules, or the rules raising the
    # model's level. Without it, a low risk score beside a HIGH badge looks self-contradictory.
    ui.why_line(explain.why_this_level(result), explain.rule_note(result))

    score = result["relative_risk_score"]
    ui.show(ui.chip(f"risk score: higher than {score['percentile']}% of past reports") + " " +
            ui.chip(f"model {result['model_version']} · rules {result['rules_version']}"))
    st.caption(f"**{DISCLAIMER}** {score['text']} — compared with {score['compared_with']}.")

    st.markdown("##### The four EEI SCL questions")
    ui.show("".join(ui.question_row(question, result["eei"][key]["answer"],
                                    result["eei"][key]["basis"])
                    for key, question in EEI_QUESTIONS.items()))

    st.markdown("##### SIF-precursor evidence")
    rows = evidence_rows(result)
    if rows:
        ui.show(ui.facts(rows))
    else:
        st.caption("The engine did not find an energy, an exposure or a failed control in this "
                   "report. That means the report did not say — not that there was none.")

    lsr = result["life_saving_rules"]
    ui.show(f"<div class='sd-fact'><div class='sd-fact-label'>IOGP Life-Saving Rules</div>"
            f"<div class='sd-fact-value'>"
            f"{' '.join(ui.chip(x) for x in lsr) if lsr else '<i>none matched</i>'}"
            f"</div></div>")

    st.markdown("##### The report, with the evidence marked")
    ui.show(highlighted_report(text, result))
    st.caption(highlight.LEGEND)

    with st.expander("Full evidence and audit"):
        ui.show(ui.facts([
            ("Activity", esc(result["activity"]["value"])),
            ("Barrier status", esc(result["barrier_status"])),
            ("Energy, in the report's own words", esc(result["energy"]["evidence"] or "—")),
            ("Exposure, in the report's own words", esc(result["exposure"]["evidence"] or "—")),
        ]))
        st.markdown("**Recommended actions**")
        for a in result["recommended_actions"]:
            st.markdown(f"- {a}")
        st.markdown("**Rules that fired**")
        ui.show(" ".join(ui.chip(r) for r in result["rule_ids"]) if result["rule_ids"]
                else "<i>none</i>")
        for e in result["rule_evidence"]:
            st.markdown(f"- **{e['rule_id']}** · {e['kind']} — {e['meaning']} "
                        f"— matched “{e['words']}”")
        st.markdown("**Raw model output**")
        st.write(result["audit_model"]["probabilities"])
        st.caption(result["audit_model"]["note"])
        st.caption(f"Thresholds used: t_high = {result['thresholds']['t_high']}, "
                   f"t_conf = {result['thresholds']['t_conf']}")
        saved = (f"saved to data/analysed.db as row #{saved_row_id}" if saved_row_id
                 else "NOT saved to the database")
        st.caption(
            f"**Audit** · model {result['model_version']} · rules {result['rules_version']} · "
            f"{result['decision_version']} · analysed {result['timestamp']} · "
            f"{result['review_status']} · {saved}")

    if save_error:
        ui.note(f"<b>Could not save this result to the database:</b> {esc(save_error)}<br>"
                f"The result above is still valid — only the saving step failed.", "alert")


# ---------------------------------------------------------------- the evaluation section
def show_evaluation():
    m = load_measured_results()
    st.markdown("These numbers come from running our code on `data/test_set.csv` — 50 reports the "
                "model has never trained on. They are read from the result files written in Tasks "
                "2, 3 and 4, not typed in by hand.")

    def row(name, blob):
        if not blob:
            return f"| {name} | not measured yet | not measured yet | not measured yet | not measured yet | not measured yet |"
        t = blob["test_set"]
        return (f"| {name} | {t['recall_HIGH']:.2f} | {t['precision_HIGH']:.2f} | {t['f1_HIGH']:.2f} "
                f"| {t['HIGH_missed']} of {t['HIGH_in_set']} | {t['false_HIGH_alarms']} |")

    st.markdown("\n".join([
        "| What was tested | Recall (HIGH) | Precision (HIGH) | F1 (HIGH) | HIGH reports missed | False HIGH alarms |",
        "|---|---|---|---|---|---|",
        row("Rules only", m["rules"]),
        row(f"Model only ({m['model']['version'] if m['model'] else '?'})", m["model"]),
        row("**Both together (what this app runs)**", m["system"]),
    ]))
    st.caption("Recall on HIGH is the number that matters most to us: of the truly HIGH reports, "
               "how many did we catch. Missing a dangerous report is worse than sending a safe one "
               "for review.")
    if m["system"]:
        w = m["system"]["workload"]
        st.markdown(
            f"**Workload on those same 50 reports:** {w['sent_to_human']} sent to a human "
            f"({w['of_which_HIGH']} HIGH, {w['of_which_MEDIUM']} MEDIUM, "
            f"{w['of_which_REVIEW_REQUIRED']} REVIEW REQUIRED), {w['not_flagged_LOW']} not flagged. "
            f"Of the {w['real_HIGH_total']} truly HIGH reports, "
            f"{w['real_HIGH_reaching_a_human_at_any_level']} reached a human at some level and "
            f"{w['real_HIGH_missed_completely_called_LOW']} was missed completely. "
            f"The rules raised the level on {w['raised_by_rules']} reports.")
        st.caption("Our test set is deliberately hard (well over half of it is not LOW), so these "
                   "workload figures are not real-world rates. Synthetic data, not real OIL "
                   "incidents.")


# ---------------------------------------------------------------- the page
ui.top_bar("Analyse a safety report")
ui.show("<div class='sd-intro'>SIF-Drishti turns an unstructured UA/UC or near-miss report into "
        "<b>structured SIF-precursor evidence</b> — activity, energy, exposure, failed barrier and "
        "IOGP Life-Saving Rules — and <b>prioritises cases for human HSE review</b>.</div>")

model, thresholds = load_engine()

if "text" not in st.session_state:
    st.session_state["text"] = ""

form_col, result_col = st.columns([2, 3], gap="large")

with form_col:
    with ui.card("report-input"):
        ui.card_header("The report", "reports")
        choice = st.selectbox(
            "Try a sample report, or type your own",
            list(SAMPLES),
            help="Every sample is analysed live by the engine when you press Analyse. "
                 "No answers are stored.")
        if SAMPLES[choice] and st.session_state["text"] != SAMPLES[choice]:
            st.session_state["text"] = SAMPLES[choice]

        text = st.text_area("Report text", key="text", height=150,
                            placeholder="Paste or type the report exactly as the field worker "
                                        "wrote it…")

        # Optional details the reporter fills in. They are not used to decide anything — they let
        # this report appear under the right site and activity on the HSE dashboard.
        col_site, col_act = st.columns(2)
        site = col_site.text_input("Site (optional)", placeholder="for example: Rig-12",
                                   help="Only used to group this report on the HSE dashboard.")
        activity = col_act.text_input("Activity (optional)", placeholder="for example: Lifting",
                                      help="What job was going on. The engine also reads an "
                                           "activity from the text; this is what the reporter "
                                           "filed it under.")

        analyse_clicked = st.button("Analyse", type="primary", width="stretch")
        st.caption("The samples run through the same engine as anything you type — nothing is "
                   "pre-computed.")
    ui.note("<b>Synthetic data, not real OIL incidents.</b> Every report here was written by us to "
            "exercise the system. A human HSE officer is always the final authority.")

if analyse_clicked:
    problem = input_check.problem_with(text)
    if problem:
        # Text that cannot be a report is not analysed at all: a risk level printed beside
        # "12345" would be nonsense. A short or vague report IS analysed — that is what
        # REVIEW REQUIRED is for.
        st.session_state.pop("last", None)
        st.session_state["problem"] = problem
    else:
        st.session_state.pop("problem", None)
        with st.spinner("Analysing…"):
            result = decide.analyse(text, model=model, thresholds=thresholds)
        # Saving must never break the demo: if the database cannot be written, warn and carry on.
        saved_row_id, save_error = None, None
        try:
            saved_row_id = storage.save_analysis(
                text, result, source="submit page",
                site=site.strip() or None, reported_activity=activity.strip() or None,
                report_date=result["timestamp"][:10])
        except Exception as exc:                        # noqa: BLE001 — any save problem, same handling
            save_error = f"{type(exc).__name__}: {exc}"
        st.session_state["last"] = (text, result, saved_row_id, save_error)

with result_col:
    if st.session_state.get("problem"):
        with ui.card("problem"):
            ui.card_header("That text cannot be analysed", "alert")
            st.markdown(st.session_state["problem"])
    elif "last" in st.session_state:
        show_result(*st.session_state["last"])
    else:
        with ui.card("result-placeholder"):
            ui.card_header("The result appears here", "shield")
            st.markdown("Pick a sample report or type one on the left, then press **Analyse**. "
                        "The engine returns one of four answers — HIGH, MEDIUM, LOW or "
                        "REVIEW REQUIRED — with the evidence it used.")
            st.caption("Nothing on this screen is pre-computed, and nothing here decides a level "
                       "by itself: the engine decides, a human HSE officer reviews.")

with ui.card("evaluation"):
    ui.card_header("How we evaluated this", "chart")
    with st.expander("Show the measured test-set results"):
        show_evaluation()

try:
    st.caption(f"{storage.count()} reports analysed and saved so far in data/analysed.db.")
except Exception as exc:                                # noqa: BLE001
    st.caption(f"Could not read the database: {type(exc).__name__}: {exc}")
