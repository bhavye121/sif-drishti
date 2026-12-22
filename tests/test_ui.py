"""Tests for the parts of app/ui.py that could mislead a reader if they went wrong.

Run from the project folder C:\\sif-drishti with:
    python -m unittest tests.test_ui -v

The one that matters most: when the engine recognised NOTHING in a report, the card must not show
a reassuring green LOW badge. "I could not read this" and "this work was safe" are different
answers, and only one of them is true.
"""
import unittest

from app import input_check, ui

NOTHING_FOUND = {"activity": {"value": "unclear"},
                 "energy": {"value": "none found", "types": []},
                 "exposure": {"value": "unclear"},
                 "rule_ids": []}


class TestTheBigBadge(unittest.TestCase):

    def test_a_normal_low_report_gets_the_green_badge(self):
        html = ui.big_badge_html("LOW")
        self.assertIn(ui.LEVEL_STYLE["LOW"][0], html)          # the green
        self.assertIn("No SIF precursor found", html)
        self.assertNotIn(ui.NOT_RECOGNISED_HEADING, html)

    def test_an_unrecognised_report_is_grey_and_never_green(self):
        html = ui.big_badge_html("LOW", unrecognised=True)
        self.assertIn(ui.NOT_RECOGNISED_GREY, html)
        self.assertNotIn(ui.LEVEL_STYLE["LOW"][0], html)       # no green anywhere
        self.assertNotIn("No SIF precursor found", html)

    def test_an_unrecognised_report_says_this_is_not_a_judgement_of_safety(self):
        html = ui.big_badge_html("LOW", unrecognised=True)
        self.assertIn(ui.NOT_RECOGNISED_HEADING, html)
        self.assertIn("not a judgement that the work was safe", html)
        self.assertIn("a person should read it", html)

    def test_the_engines_own_answer_is_still_shown(self):
        """We change how the answer is framed, never what the engine returned."""
        for level in ("LOW", "MEDIUM", "HIGH", "REVIEW REQUIRED"):
            html = ui.big_badge_html(level, unrecognised=True)
            self.assertIn(f"<b>{level}</b>", html)

    def test_the_label_matches_the_level(self):
        """A LOW report must never sit under the words "SIF potential"."""
        self.assertIn("SIF potential", ui.big_badge_html("HIGH"))
        for level in ("MEDIUM", "LOW", "REVIEW REQUIRED"):
            self.assertNotIn("SIF potential", ui.big_badge_html(level))

    def test_the_grey_badge_is_used_exactly_when_the_engine_found_nothing(self):
        """The condition that drives the grey badge is input_check.nothing_recognised."""
        self.assertTrue(input_check.nothing_recognised(NOTHING_FOUND))
        found_something = {**NOTHING_FOUND,
                           "energy": {"value": "Work at height", "types": ["height"]}}
        self.assertFalse(input_check.nothing_recognised(found_something))


class TestRiskColoursAreNotUsedForOtherThings(unittest.TestCase):
    """Red, amber, green and blue mean risk levels in this app. Nothing else may borrow them."""

    def test_answer_tags_carry_no_risk_colour(self):
        for answer in ("yes", "no", "unclear"):
            tag = ui.answer_tag(answer)
            for colour, _ in ui.LEVEL_STYLE.values():
                self.assertNotIn(colour, tag, f"{answer} tag uses the {colour} risk colour")

    def test_evidence_highlighting_carries_no_risk_colour(self):
        from app import highlight
        marked = highlight.highlighted_report(
            "lift with no exclusion zone",
            {"rule_evidence": [{"rule_id": "R-A", "kind": "high energy", "meaning": "load",
                                "words": "lift"}],
             "evidence_spans": [{"rule_id": "R-A", "text": "lift", "start": 0, "end": 4}]})
        self.assertIn("<mark", marked)
        for colour, _ in ui.LEVEL_STYLE.values():
            self.assertNotIn(colour.lower(), marked.lower())
        self.assertIn("text-decoration-style:dashed", marked)   # the kind is shown by the underline


if __name__ == "__main__":
    unittest.main()
