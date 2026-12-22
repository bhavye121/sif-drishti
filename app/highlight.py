"""Turns a report plus its evidence spans into HTML with the evidence words marked.

This is kept separate from streamlit_app.py so it can be tested on its own: it is plain Python
with no Streamlit in it, so a test can import it without starting a web page.

An "evidence span" is a pair of character positions telling us which words in the report made a
rule fire, for example {"rule_id": "R-ENERGY-LOAD", "text": "lift", "start": 7, "end": 11}.
"""
import html

# Every highlight has the SAME neutral background. The KIND is shown by the underline style, not
# by a colour, because in this app red, amber, green and blue already mean risk levels and orange
# is the accent colour: a coloured word inside the report would look like a risk level.
HIGHLIGHT_BACKGROUND = "rgba(109, 40, 217, 0.10)"   # a very light violet, used for all evidence
UNDERLINE_COLOUR = "#4C1D95"                        # deep violet, readable on white (10.4:1)

KIND_UNDERLINES = {
    "high energy": "dashed",       # the energy that can kill
    "control missing": "double",   # the barrier that was NOT there: the heaviest mark
    "control partial": "dotted",   # a weak or unclear barrier
    "control present": "solid",    # a barrier that was in place
}
DEFAULT_UNDERLINE = "dotted"

# What the caption on the result card should say. Kept here beside the styles so the two can
# never drift apart.
LEGEND = ("Every highlighted word is evidence the engine used. The underline says which kind: "
          "dashed = high energy · double = the direct control that was missing · "
          "dotted = a weak or partial control · solid = a control that was in place. "
          "Hover over a highlight to see which rule matched it.")


def merge_spans(spans, kinds):
    """Join evidence spans that overlap, so one highlight never sits inside another.

    Two different rules can match words that overlap (for example "lift" inside "Casing lift").
    Writing one <mark> inside another would produce broken colours, so overlapping spans become a
    single highlight that lists both rule IDs. The result is sorted, earliest words first.

    kinds: {rule_id: kind}, where kind is "high energy", "control missing", and so on.
    """
    merged = []
    for s in sorted(spans, key=lambda x: (x["start"], -x["end"])):
        if merged and s["start"] < merged[-1]["end"]:
            last = merged[-1]
            last["end"] = max(last["end"], s["end"])
            if s["rule_id"] not in last["rule_ids"]:
                last["rule_ids"].append(s["rule_id"])
        else:
            merged.append({"start": s["start"], "end": s["end"], "rule_ids": [s["rule_id"]]})
    for m in merged:
        # colour by the first rule's kind, except that a missing control always wins:
        # the barrier that was not there is the most important thing on the card
        found = [kinds.get(r, "high energy") for r in m["rule_ids"]]
        m["kind"] = "control missing" if "control missing" in found else found[0]
    return merged


def highlighted_report(text, result):
    """Return the report text as HTML, with the evidence words marked in colour.

    html.escape() is used on every piece of the report so that a report containing < or & is shown
    as plain text and cannot break the page.
    """
    kinds = {e["rule_id"]: e["kind"] for e in result["rule_evidence"]}
    spans = merge_spans(result["evidence_spans"], kinds)
    pieces, at = [], 0
    for s in spans:
        pieces.append(html.escape(text[at:s["start"]]))
        underline = KIND_UNDERLINES.get(s["kind"], DEFAULT_UNDERLINE)
        tip = html.escape(f"{s['kind']}: {', '.join(s['rule_ids'])}")
        pieces.append(
            f"<mark title='{tip}' style='background:{HIGHLIGHT_BACKGROUND}; color:inherit; "
            f"padding:2px 3px; border-radius:3px; text-decoration:underline; "
            f"text-decoration-style:{underline}; text-decoration-color:{UNDERLINE_COLOUR}; "
            f"text-decoration-thickness:2px; text-underline-offset:3px;'>"
            f"{html.escape(text[s['start']:s['end']])}</mark>")
        at = s["end"]
    pieces.append(html.escape(text[at:]))
    body = "".join(pieces).replace("\n", "<br>")
    return (f"<div style='line-height:2.0; font-size:1.05rem; padding:14px 16px; "
            f"border:1px solid #E7E1D8; border-radius:10px; background:#FFFFFF;'>{body}</div>")
