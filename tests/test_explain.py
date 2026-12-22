"""Tests for app/explain.py — the "why this level" sentence.

Run from the project folder C:\\sif-drishti with:
    python -m unittest tests.test_explain -v

Every case is built by hand here, so the right answer is known. Nothing loads the model or the
database, and nothing in this file decides a risk level.
"""
import json
import unittest

from app import explain

LOAD = {"rule_id": "R-ENERGY-LOAD", "kind": "high energy", "meaning": "suspended load",
        "words": "lift"}
NO_ZONE = {"rule_id": "R-CTRL-NO-EXCLUSION", "kind": "control missing",
           "meaning": "no exclusion zone", "words": "no exclusion zone"}
WEAK = {"rule_id": "R-CTRL-PARTIAL", "kind": "control partial",
        "meaning": "control present but weak", "words": "some barricading"}


class TestWhyThisLevel(unittest.TestCase):

    def test_rules_raised_the_level_names_both_rules(self):
        """A raise needs a high-energy rule AND a missing-control rule, so both must be named."""
        sentence = explain.why_this_level({
            "risk_level": "HIGH", "model_level": "MEDIUM", "rules_floor": "HIGH",
            "rule_evidence": [LOAD, NO_ZONE]})
        self.assertIn("raised from MEDIUM", sentence)
        self.assertIn("R-ENERGY-LOAD (suspended load)", sentence)
        self.assertIn("R-CTRL-NO-EXCLUSION (no exclusion zone)", sentence)
        self.assertIn("control missing", sentence)

    def test_model_and_rules_agree(self):
        sentence = explain.why_this_level({
            "risk_level": "HIGH", "model_level": "HIGH", "rules_floor": "HIGH",
            "rule_evidence": [LOAD, NO_ZONE]})
        self.assertIn("the rules agree", sentence)
        self.assertNotIn("raised", sentence)

    def test_model_alone_with_no_rule_evidence_at_all(self):
        """The case that will happen live: the model flags a report no rule can point at."""
        sentence = explain.why_this_level({
            "risk_level": "HIGH", "model_level": "HIGH", "rules_floor": None,
            "rule_evidence": []})
        self.assertIn("the model's reading of the whole text alone", sentence)
        self.assertIn("No rule matched anything", sentence)
        self.assertIn("no keyword evidence", sentence)

    def test_model_alone_when_rules_matched_but_raised_nothing(self):
        sentence = explain.why_this_level({
            "risk_level": "MEDIUM", "model_level": "MEDIUM", "rules_floor": None,
            "rule_evidence": [LOAD]})
        self.assertIn("from the model's reading", sentence)
        self.assertIn("R-ENERGY-LOAD", sentence)
        self.assertIn("no rule raised the level", sentence)

    def test_rules_found_a_partial_control_but_the_report_stays_for_a_human(self):
        sentence = explain.why_this_level({
            "risk_level": "REVIEW REQUIRED", "model_level": "REVIEW REQUIRED",
            "rules_floor": "MEDIUM", "rule_evidence": [LOAD, WEAK]})
        self.assertIn("REVIEW REQUIRED", sentence)
        self.assertIn("control partial", sentence)
        self.assertIn("R-CTRL-PARTIAL", sentence)

    def test_underscores_in_a_rule_meaning_are_shown_as_spaces(self):
        """The engine keys some meanings as "suspended_load". That is a machine detail: the card
        reads "suspended load". Nothing in engine/ changes, and the rule ID is printed as given."""
        sentence = explain.why_this_level({
            "risk_level": "HIGH", "model_level": "MEDIUM", "rules_floor": "HIGH",
            "rule_evidence": [{"rule_id": "R-ENERGY-LOAD", "kind": "high energy",
                               "meaning": "suspended_load", "words": "lift"}, NO_ZONE]})
        self.assertIn("(suspended load)", sentence)
        self.assertNotIn("suspended_load", sentence)
        self.assertIn("R-ENERGY-LOAD", sentence)        # the ID itself keeps its hyphens

    def test_every_sentence_starts_with_the_level_that_is_shown(self):
        for level in ("HIGH", "MEDIUM", "LOW", "REVIEW REQUIRED"):
            sentence = explain.why_this_level({
                "risk_level": level, "model_level": level, "rules_floor": None,
                "rule_evidence": []})
            self.assertTrue(sentence.startswith(f"Level: {level} —"), sentence)


class TestFromADatabaseRow(unittest.TestCase):
    """The review queue reads rows out of data/analysed.db, not the engine's own dictionary."""

    def row(self, **changes):
        base = {"risk_level": "HIGH", "model_level": "MEDIUM", "rules_floor": "HIGH",
                "full_result_json": json.dumps({"rule_evidence": [LOAD, NO_ZONE]})}
        base.update(changes)
        return base

    def test_reads_the_rules_out_of_the_saved_result(self):
        self.assertIn("R-CTRL-NO-EXCLUSION", explain.from_row(self.row()))

    def test_a_missing_rules_floor_is_treated_as_no_floor(self):
        """SQLite gives NULL back as None, and pandas can turn it into the text "nan"."""
        for empty in (None, "nan", ""):
            sentence = explain.from_row(self.row(risk_level="LOW", model_level="LOW",
                                                 rules_floor=empty))
            # this row HAS rule evidence, so the wording is "no rule raised the level"
            self.assertIn("no rule raised the level", sentence)
            self.assertNotIn("raised from", sentence)

    def test_unreadable_saved_result_still_gives_a_sentence(self):
        sentence = explain.from_row(self.row(full_result_json="not json at all"))
        self.assertTrue(sentence.startswith("Level: HIGH —"))
        self.assertIn("raised from MEDIUM", sentence)      # from the columns, with no rule names


if __name__ == "__main__":
    unittest.main()
