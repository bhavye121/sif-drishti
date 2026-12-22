"""The look of SIF-Drishti: colours, and small helpers that draw cards, badges, KPI tiles and pills.

Every page gets its styling from here, so the four risk colours are written down in ONE place.

One rule, on purpose: the style sheet below only styles elements WE create, with class names WE
choose (they all start with "sd-"). It never targets Streamlit's own internal class names, because
those change between Streamlit versions and the page would break silently.

Cards that hold Streamlit parts (a chart, a page link) are made with st.container(key="sd-card-…").
Streamlit's documentation says a container's key becomes a CSS class called "st-key-<key>", so that
class name is ours too.

The page colours and font themselves live in .streamlit/config.toml. The same hex codes are
repeated here for the parts we draw; if you change one, change both.
"""
import html

import streamlit as st

# ---------------------------------------------------------------- colours
SLATE = "#1E293B"          # main text
MUTED = "#475569"          # captions and small labels (7.1:1 on the page background)
ACCENT = "#C2410C"         # buttons, active states (white text on it: 5.2:1)
ACCENT_BRIGHT = "#EA580C"  # icons only, never text
ACCENT_TINT = "#FDF1EA"    # pale orange behind icons
CARD_BORDER = "#E7E1D8"
TOTAL_LINE = "#334155"     # slate line for "total reports" on charts
TOO_FEW_GREY = "#9CA3AF"   # months or groups with too few reports to read anything from

# Fixed risk colours: (background, text). Every badge also prints its label, so the colour is never
# the only signal. MEDIUM uses dark text on a yellow-leaning amber so it cannot be mistaken for the
# orange accent.
LEVEL_STYLE = {
    "HIGH": ("#B91C1C", "#FFFFFF"),             # 6.5:1
    "MEDIUM": ("#F59E0B", SLATE),               # 6.8:1
    "LOW": ("#15803D", "#FFFFFF"),              # 5.0:1
    "REVIEW REQUIRED": ("#1D4ED8", "#FFFFFF"),  # 6.7:1
}
HIGH_RED = LEVEL_STYLE["HIGH"][0]

# What the big badge SAYS above the level word. The words change with the level: a LOW report must
# never sit under the heading "SIF potential".
LEVEL_LABELS = {
    "HIGH": "SIF potential — review now",
    "MEDIUM": "Possible precursor",
    "LOW": "No SIF precursor found",
    "REVIEW REQUIRED": "Not enough detail to judge",
}

# ---------------------------------------------------------------- icons
# Small line drawings, drawn in the bright orange. Each is the inside of a 24x24 SVG picture.
_ICONS = {
    "reports": "<path d='M7 3h7l5 5v13H7z'/><path d='M14 3v5h5'/><path d='M10 13h6M10 17h6'/>",
    "alert": "<path d='M12 3 2 20h20z'/><path d='M12 10v4'/><circle cx='12' cy='17' r='0.6'/>",
    "inbox": "<path d='M3 13h5l2 3h4l2-3h5'/><path d='M5 5h14l2 8v6H3v-6z'/>",
    "rate": "<path d='M4 20V10M10 20V4M16 20v-7M22 20H2'/>",
    "chart": "<path d='M3 3v18h18'/><path d='M7 15l4-5 3 3 5-7'/>",
    "cluster": "<circle cx='7' cy='8' r='3'/><circle cx='17' cy='7' r='2'/><circle cx='14' cy='16' r='4'/>",
    "info": "<circle cx='12' cy='12' r='9'/><path d='M12 11v6'/><circle cx='12' cy='7.5' r='0.6'/>",
    "table": "<rect x='3' y='4' width='18' height='16' rx='2'/><path d='M3 10h18M9 10v10'/>",
    "shield": "<path d='M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z'/><path d='M9 12l2 2 4-4'/>",
    "person": "<circle cx='12' cy='8' r='4'/><path d='M4 21c1-4 4-6 8-6s7 2 8 6'/>",
}


def icon(name, size=20, colour=ACCENT_BRIGHT):
    """One small line icon as an inline SVG picture."""
    return (f"<svg class='sd-icon' width='{size}' height='{size}' viewBox='0 0 24 24' fill='none' "
            f"stroke='{colour}' stroke-width='2' stroke-linecap='round' stroke-linejoin='round' "
            f"aria-hidden='true'>{_ICONS.get(name, '')}</svg>")


# ---------------------------------------------------------------- the style sheet
_CSS = f"""
<style>
[class*="st-key-sd-card-"] {{
  background: #FFFFFF;
  box-shadow: 0 1px 2px rgba(30,41,59,0.05), 0 6px 18px rgba(30,41,59,0.06);
}}
.sd-icon {{ flex: none; vertical-align: middle; }}
.sd-topbar {{ display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
  gap: 10px 16px; margin: 0 0 6px 0; }}
.sd-topbar-title {{ font-size: 1.9rem; font-weight: 700; color: {SLATE}; line-height: 1.2; }}
.sd-topbar-right {{ display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }}
.sd-viewer {{ display: inline-flex; align-items: center; gap: 6px; color: {MUTED};
  font-size: 0.92rem; font-weight: 600; }}
.sd-pill {{ display: inline-flex; align-items: center; gap: 6px; background: #FFFFFF;
  border: 1px solid {CARD_BORDER}; border-radius: 999px; padding: 4px 12px; color: {SLATE};
  font-size: 0.85rem; font-weight: 600; white-space: nowrap;
  box-shadow: 0 1px 2px rgba(30,41,59,0.05); }}
.sd-pill-dot {{ width: 8px; height: 8px; border-radius: 50%; background: {ACCENT_BRIGHT}; }}
.sd-intro {{ color: {MUTED}; font-size: 0.98rem; margin: 0 0 14px 0; }}
.sd-kpi {{ background: #FFFFFF; border: 1px solid {CARD_BORDER}; border-radius: 0.75rem;
  padding: 14px 16px; min-height: 178px; margin-bottom: 12px;
  box-shadow: 0 1px 2px rgba(30,41,59,0.05), 0 6px 18px rgba(30,41,59,0.06); }}
.sd-kpi-top {{ display: flex; align-items: center; gap: 10px; }}
.sd-kpi-icon {{ display: inline-flex; padding: 7px; border-radius: 10px; background: {ACCENT_TINT}; }}
.sd-kpi-label {{ color: {MUTED}; font-size: 0.9rem; font-weight: 600; }}
.sd-kpi-value {{ color: {SLATE}; font-size: 2.1rem; font-weight: 700; line-height: 1.15;
  margin-top: 8px; }}
.sd-kpi-unit {{ font-size: 1rem; font-weight: 500; color: {MUTED}; }}
.sd-kpi-note {{ color: {MUTED}; font-size: 0.82rem; margin-top: 2px; }}
.sd-kpi-warn {{ color: {SLATE}; font-size: 0.82rem; font-weight: 700; margin-top: 4px; }}
.sd-badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.76rem;
  font-weight: 700; letter-spacing: 0.03em; white-space: nowrap; }}
.sd-chip {{ display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 0.74rem;
  background: #F1ECE4; color: {SLATE}; white-space: nowrap; }}
.sd-too-few {{ display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 0.76rem;
  font-weight: 600; background: #EEF0F3; color: {MUTED}; border: 1px dashed {TOO_FEW_GREY}; }}
.sd-card-head {{ display: flex; align-items: center; gap: 8px; margin: 0 0 6px 0; }}
.sd-card-title {{ font-size: 1.08rem; font-weight: 700; color: {SLATE}; }}
.sd-card-note {{ margin-left: auto; color: {MUTED}; font-size: 0.85rem; }}
.sd-item {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 12px;
  padding: 10px 0; border-bottom: 1px solid #EFEAE2; }}
.sd-item:last-child {{ border-bottom: none; }}
.sd-item-title {{ font-weight: 650; color: {SLATE}; }}
.sd-item-tag {{ margin-top: 4px; }}
.sd-item-tag .sd-chip {{ white-space: normal; font-size: 0.78rem; }}
.sd-item-meta {{ color: {MUTED}; font-size: 0.85rem; margin-top: 2px; }}
.sd-fact {{ padding: 9px 0; border-bottom: 1px solid #EFEAE2; }}
.sd-fact:last-child {{ border-bottom: none; }}
.sd-fact-label {{ color: {MUTED}; font-size: 0.82rem; font-weight: 600; text-transform: uppercase;
  letter-spacing: 0.04em; }}
.sd-fact-value {{ color: {SLATE}; font-weight: 650; margin-top: 2px; }}
.sd-fact-meta {{ color: {MUTED}; font-size: 0.86rem; margin-top: 2px; }}
.sd-note {{ color: {SLATE}; font-size: 0.92rem; margin: 6px 0; }}
.sd-note-strong {{ color: {SLATE}; font-size: 0.95rem; font-weight: 700; margin: 6px 0; }}
.sd-table {{ width: 100%; border-collapse: collapse; font-size: 0.93rem; color: {SLATE}; }}
.sd-table th {{ text-align: left; font-size: 0.8rem; font-weight: 700; color: {MUTED};
  text-transform: uppercase; letter-spacing: 0.04em; padding: 8px 10px 8px 0;
  border-bottom: 2px solid {CARD_BORDER} !important; }}
.sd-table th, .sd-table td {{ border: none; background: transparent; }}
.sd-table td {{ padding: 9px 10px 9px 0; vertical-align: top; border-bottom: 1px solid #EFEAE2; }}
.sd-table tr:last-child td {{ border-bottom: none; }}
.sd-table .sd-num {{ font-size: 1.02rem; font-variant-numeric: tabular-nums; }}
.sd-table .sd-dim td {{ color: {MUTED}; }}
.sd-note-box {{ display: flex; align-items: flex-start; gap: 10px; background: #FFFFFF;
  border: 1px solid {CARD_BORDER}; border-left: 4px solid {ACCENT_BRIGHT}; border-radius: 0.6rem;
  padding: 10px 14px; margin: 6px 0 12px 0; color: {SLATE}; font-size: 0.93rem;
  box-shadow: 0 1px 2px rgba(30,41,59,0.05); }}
.sd-outline-chip {{ display: inline-block; padding: 1px 9px; border-radius: 999px;
  font-size: 0.76rem; font-weight: 600; background: #FFFFFF; color: {SLATE};
  border: 1px solid {CARD_BORDER}; white-space: nowrap; }}
.sd-quote {{ border-left: 3px solid {CARD_BORDER}; padding: 4px 0 4px 14px; margin: 8px 0 12px 0;
  color: {SLATE}; font-size: 1.02rem; }}
.sd-similar {{ border-left: 3px solid {CARD_BORDER}; padding: 2px 0 10px 14px; margin-bottom: 10px; }}
.sd-similar-rank {{ color: {MUTED}; font-size: 0.78rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.04em; }}
.sd-big-badge {{ border-radius: 0.9rem; padding: 18px 22px; margin-bottom: 10px; }}
.sd-big-badge-label {{ font-size: 0.95rem; font-weight: 700; letter-spacing: 0.08em;
  text-transform: uppercase; opacity: 0.95; }}
.sd-big-badge-level {{ font-size: 3rem; font-weight: 800; line-height: 1.1; margin: 2px 0 4px 0; }}
.sd-big-badge-note {{ font-size: 0.95rem; opacity: 0.97; }}
.sd-big-badge-heading {{ font-size: 2rem; font-weight: 800; line-height: 1.15;
  margin-bottom: 6px; }}
.sd-big-badge-sub {{ font-size: 0.95rem; opacity: 0.95; margin-top: 8px; }}
.sd-why {{ background: #F7F4EF; border: 1px solid {CARD_BORDER}; border-radius: 0.6rem;
  padding: 10px 14px; margin: 4px 0 8px 0; color: {SLATE}; font-size: 0.95rem; }}
.sd-answer {{ display: inline-block; min-width: 74px; text-align: center; padding: 1px 10px;
  border-radius: 999px; font-size: 0.78rem; font-weight: 700; border: 1px solid {CARD_BORDER};
  background: #FFFFFF; color: {SLATE}; }}
.sd-answer-no {{ background: #F1ECE4; color: {MUTED}; }}
.sd-answer-unclear {{ background: #FFFFFF; color: {MUTED}; border-style: dashed; }}
.sd-question {{ display: flex; align-items: flex-start; gap: 10px; padding: 8px 0;
  border-bottom: 1px solid #EFEAE2; }}
.sd-question:last-child {{ border-bottom: none; }}
.sd-question-text {{ color: {SLATE}; font-size: 0.95rem; }}
.sd-brand {{ display: flex; align-items: center; gap: 10px; margin: 4px 0 2px 0; }}
.sd-brand-name {{ font-size: 1.35rem; font-weight: 800; color: {SLATE}; line-height: 1.1; }}
.sd-brand-tag {{ color: {MUTED}; font-size: 0.84rem; margin: 2px 0 10px 0; }}
</style>
"""


def inject_css():
    """Add our style sheet to the page. Called once per page, from app/nav.py."""
    st.html(_CSS)


# ---------------------------------------------------------------- small pieces (return HTML text)
def esc(text):
    return html.escape(str(text))


def short(text, limit=80):
    """The first `limit` characters of a report, with an ellipsis when it was cut.

    One limit for the whole app: 80 characters is about what fits on one line of a card heading.
    """
    text = str(text)
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def badge(level):
    """A risk level as a coloured pill that always carries its text label."""
    bg, fg = LEVEL_STYLE.get(level, ("#64748B", "#FFFFFF"))
    return f"<span class='sd-badge' style='background:{bg}; color:{fg};'>{esc(level)}</span>"


def pill(text):
    """A small rounded label with an orange dot, for the top bar."""
    return f"<span class='sd-pill'><span class='sd-pill-dot'></span>{esc(text)}</span>"


def chip(text):
    """A small grey tag, for rule IDs."""
    return f"<span class='sd-chip'>{esc(text)}</span>"


def too_few(text="too few reports to read a rate from"):
    """The marker for a group so small that one report moves its rate a long way."""
    return f"<span class='sd-too-few'>{esc(text)}</span>"


# ---------------------------------------------------------------- blocks (draw straight onto the page)
def show(markup):
    """Draw a piece of our own HTML."""
    st.markdown(markup, unsafe_allow_html=True)


def brand():
    """SIF-Drishti name and tagline, for the top of the sidebar."""
    show(f"<div class='sd-brand'>{icon('shield', 26)}<span class='sd-brand-name'>SIF-Drishti</span>"
         f"</div><div class='sd-brand-tag'>AI-assisted SIF-precursor screening for human HSE "
         f"review</div>")


def top_bar(title):
    """Page title on the left; the team pill and 'HSE Officer view' on the right. No user name."""
    show(f"<div class='sd-topbar'><div class='sd-topbar-title'>{esc(title)}</div>"
         f"<div class='sd-topbar-right'>{pill('SIH26165 · Team Data Sentinel')}"
         f"<span class='sd-viewer'>{icon('person', 18, MUTED)}HSE Officer view</span></div></div>")


def kpi_tile(label, value, icon_name, note="", unit="", warn=""):
    """One KPI tile: icon, label, big number, and a small note saying where the number came from."""
    unit_html = f" <span class='sd-kpi-unit'>{esc(unit)}</span>" if unit else ""
    note_html = f"<div class='sd-kpi-note'>{esc(note)}</div>" if note else ""
    warn_html = f"<div class='sd-kpi-warn'>{esc(warn)}</div>" if warn else ""
    show(f"<div class='sd-kpi'><div class='sd-kpi-top'><span class='sd-kpi-icon'>"
         f"{icon(icon_name)}</span><span class='sd-kpi-label'>{esc(label)}</span></div>"
         f"<div class='sd-kpi-value'>{esc(value)}{unit_html}</div>{note_html}{warn_html}</div>")


def outline_chip(text):
    """A white tag with a thin border, for facts that are NOT a risk level (so it can never be
    mistaken for one) — for example "checked by a person"."""
    return f"<span class='sd-outline-chip'>{esc(text)}</span>"


def quote(text):
    """The report's own words."""
    return f"<div class='sd-quote'>{esc(text)}</div>"


def note(text_html, icon_name="info"):
    """A short standing message, drawn in our own colours.

    Streamlit's own st.info box is blue and st.success is green, and on this app blue means
    REVIEW REQUIRED and green means LOW. A neutral note cannot be misread as a risk level.
    """
    show(f"<div class='sd-note-box'>{icon(icon_name)}<div>{text_html}</div></div>")


def facts(rows):
    """A short list of "label / value" facts, as used on the cards."""
    return "".join(
        f"<div class='sd-fact'><div class='sd-fact-label'>{esc(label)}</div>"
        f"<div class='sd-fact-value'>{value}</div></div>" for label, value in rows)


NOT_RECOGNISED_GREY = "#64748B"
NOT_RECOGNISED_HEADING = "Nothing recognised in this text"
NOT_RECOGNISED_LINE = ("The engine did not recognise anything in this report. This is not a "
                       "judgement that the work was safe — a person should read it.")


def big_badge_html(level, unrecognised=False):
    """The result headline as HTML: what this level MEANS, then the level word, large.

    The label changes with the level on purpose. A LOW report must never appear under the words
    "SIF potential", and a HIGH one must say plainly that it needs a review now.

    When the engine recognised NOTHING in the report (no activity, no energy, nobody exposed and
    not one rule matched), the badge is neutral grey whatever the level was, because a green LOW
    badge would read as "this work was safe" when the truth is "this text could not be read".
    The engine's own answer is still printed underneath: nothing is hidden.
    """
    if unrecognised:
        return (f"<div class='sd-big-badge' style='background:{NOT_RECOGNISED_GREY}; "
                f"color:#FFFFFF;'><div class='sd-big-badge-heading'>"
                f"{esc(NOT_RECOGNISED_HEADING)}</div>"
                f"<div class='sd-big-badge-note'>{esc(NOT_RECOGNISED_LINE)}</div>"
                f"<div class='sd-big-badge-sub'>The engine's own answer was <b>{esc(level)}</b>. "
                f"A human HSE officer is the final authority.</div></div>")
    bg, fg = LEVEL_STYLE.get(level, (NOT_RECOGNISED_GREY, "#FFFFFF"))
    label = LEVEL_LABELS.get(level, "Result")
    return (f"<div class='sd-big-badge' style='background:{bg}; color:{fg};'>"
            f"<div class='sd-big-badge-label'>{esc(label)}</div>"
            f"<div class='sd-big-badge-level'>{esc(level)}</div>"
            f"<div class='sd-big-badge-note'>A human HSE officer is the final authority.</div></div>")


def big_badge(level, unrecognised=False):
    """Draw the result headline (see big_badge_html)."""
    show(big_badge_html(level, unrecognised))


def why_line(sentence, note=""):
    """The one-line reason this report came out at this level (see app/explain.py)."""
    note_html = (f"<div class='sd-item-meta' style='margin-top:4px;'>{esc(note)}</div>"
                 if note else "")
    show(f"<div class='sd-why'><b>{esc(sentence)}</b>{note_html}</div>")


def answer_tag(answer):
    """yes / no / unclear for one EEI question. These are answers, not risk levels, so they get
    no risk colours: a green "yes" would read as LOW."""
    answer = str(answer).lower()
    mark = {"yes": "✓ yes", "no": "✗ no"}.get(answer, "? unclear")
    extra = {"yes": "", "no": " sd-answer-no"}.get(answer, " sd-answer-unclear")
    return f"<span class='sd-answer{extra}'>{esc(mark)}</span>"


def question_row(question, answer, basis=""):
    """One line of the EEI checklist: the answer tag, the question, and what it was based on."""
    basis_html = f"<div class='sd-item-meta'>from the report: “{esc(basis)}”</div>" if basis else ""
    return (f"<div class='sd-question'>{answer_tag(answer)}<div>"
            f"<div class='sd-question-text'>{esc(question)}</div>{basis_html}</div></div>")


def card(key):
    """A white rounded card with a soft shadow. Use it as:  with ui.card("latest-high"): ...

    It is an ordinary Streamlit container, so charts, tables and page links can go inside it.
    """
    return st.container(border=True, key=f"sd-card-{key}")


def card_header(title, icon_name, note=""):
    """The title row at the top of a card."""
    note_html = f"<span class='sd-card-note'>{esc(note)}</span>" if note else ""
    show(f"<div class='sd-card-head'>{icon(icon_name)}<span class='sd-card-title'>{esc(title)}"
         f"</span>{note_html}</div>")
