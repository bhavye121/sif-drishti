"""Tests for engine/decide.py. Uses only made-up sentences and the TRAINING reports, never test_set.csv.

  python -m unittest tests.test_decide -v
"""
import itertools
import re
import unittest

import pandas as pd

from engine import decide, extract, rules

DEMO = "Casing lift at workover site. Helper standing under the suspended load, no exclusion zone. Load swung, nobody hurt."
PROBS = {"HIGH": 0.30, "LOW": 0.28, "MEDIUM": 0.22, "REVIEW": 0.20}


class TestDecisionLogic(unittest.TestCase):
    """The pure combining rules, with made-up probabilities (no model needed)."""

    def test_high_when_p_high_reaches_t_high(self):
        self.assertEqual(decide.model_level({"HIGH": 0.30, "LOW": 0.40, "MEDIUM": 0.2, "REVIEW": 0.1}, 0.30, 0.25)[0], "HIGH")

    def test_most_likely_level_otherwise(self):
        self.assertEqual(decide.model_level({"HIGH": 0.10, "LOW": 0.60, "MEDIUM": 0.2, "REVIEW": 0.1}, 0.30, 0.25)[0], "LOW")

    def test_low_top_probability_means_review_required(self):
        self.assertEqual(decide.model_level({"HIGH": 0.20, "LOW": 0.26, "MEDIUM": 0.27, "REVIEW": 0.27}, 0.30, 0.40)[0], "REVIEW REQUIRED")

    def test_review_class_means_review_required(self):
        self.assertEqual(decide.model_level({"HIGH": 0.10, "LOW": 0.10, "MEDIUM": 0.1, "REVIEW": 0.70}, 0.90, 0.25)[0], "REVIEW REQUIRED")

    def test_rules_never_lower_a_level(self):
        for level, floor in itertools.product(["HIGH", "MEDIUM", "LOW", "REVIEW REQUIRED"], [None, "MEDIUM", "HIGH"]):
            out = decide.combine(level, floor)
            if level in decide.RANK:
                self.assertGreaterEqual(decide.RANK[out], decide.RANK[level], (level, floor))
            else:
                self.assertIn(out, ("REVIEW REQUIRED", "HIGH"), (level, floor))

    def test_high_rule_beats_review_required(self):
        self.assertEqual(decide.combine("REVIEW REQUIRED", "HIGH"), "HIGH")

    def test_partial_control_rule_raises_low_to_medium(self):
        self.assertEqual(decide.combine("LOW", "MEDIUM"), "MEDIUM")

    def test_partial_control_rule_does_not_override_review_required(self):
        self.assertEqual(decide.combine("REVIEW REQUIRED", "MEDIUM"), "REVIEW REQUIRED")

    def test_rule_floor_needs_energy_and_a_control_finding(self):
        self.assertEqual(decide.rule_floor("Crane lifting pipe, helper standing under the load, no exclusion zone."), "HIGH")
        self.assertIsNone(decide.rule_floor("Tube light in corridor not working."))
        self.assertIsNone(decide.rule_floor("Cable damaged."))   # a weak control but no high-energy cue


class TestNothingSpecialForTheDemo(unittest.TestCase):
    def test_no_rule_or_extractor_mentions_the_demo_sentence(self):
        for module in (rules, extract, decide):
            with open(module.__file__, encoding="utf-8") as fh:
                source = fh.read().lower()
            self.assertNotIn("casing", source, module.__name__)
            self.assertNotIn("helper standing", source, module.__name__)

    def test_every_missing_control_rule_has_an_expected_control_and_action(self):
        for rid, _, _ in rules.MISSING_CONTROL_RULES:
            self.assertIn(rid, extract.EXPECTED_BY_RULE)
            self.assertIn(rid, decide.ACTIONS_BY_CONTROL)


class TestFullResult(unittest.TestCase):
    """The whole pipeline (needs models/ and engine/model_v0.5.joblib)."""

    @classmethod
    def setUpClass(cls):
        cls.demo = decide.analyse(DEMO)

    def test_casing_lift_demo_is_high_with_both_expected_rules(self):
        self.assertEqual(self.demo["risk_level"], "HIGH")
        self.assertIn("R-ENERGY-LOAD", self.demo["rule_ids"])
        self.assertIn("R-CTRL-NO-EXCLUSION", self.demo["rule_ids"])

    def test_demo_life_saving_rules_and_fields(self):
        self.assertEqual(set(self.demo["life_saving_rules"]), {"Safe Mechanical Lifting", "Line of Fire"})
        self.assertEqual(self.demo["activity"]["value"], "Casing lift")
        self.assertEqual(self.demo["energy"]["value"], "Suspended load")
        self.assertEqual(self.demo["control_expected"], "Exclusion zone")
        self.assertEqual(self.demo["barrier_status"], "Missing")

    def test_high_carries_hse_review_and_actions(self):
        self.assertTrue(self.demo["hse_review_required"])
        self.assertIn("HSE review required", self.demo["review_status"])
        self.assertIn("Immediate HSE review", self.demo["recommended_actions"])
        self.assertIn("Verify exclusion zone", self.demo["recommended_actions"])

    def test_relative_score_not_raw_confidence(self):
        self.assertNotIn("model_confidence", self.demo)
        self.assertNotIn("probabilities", self.demo)
        score = self.demo["relative_risk_score"]
        self.assertIn("of past reports", score["text"])
        self.assertIn("not the probability of injury", score["note"])

    def test_result_has_every_field_from_the_brief(self):
        for key in ("risk_level", "eei", "activity", "energy", "exposure", "control_expected", "failure", "rule_ids",
                    "rule_evidence", "evidence_spans", "recommended_actions", "model_version", "timestamp"):
            self.assertIn(key, self.demo)
        self.assertEqual(len(self.demo["eei"]), 4)

    def test_eei_says_unclear_when_the_text_is_silent(self):
        silent = decide.analyse("Crane lifting pipe, helper standing under the load, no exclusion zone.")["eei"]
        self.assertEqual(silent["Q2_released_with_worker_close"]["answer"], "unclear")
        self.assertEqual(silent["Q3_serious_injury"]["answer"], "unclear")
        # the demo says the load swung with a helper under it, and that nobody was hurt
        self.assertEqual(self.demo["eei"]["Q2_released_with_worker_close"]["answer"], "yes")
        self.assertEqual(self.demo["eei"]["Q3_serious_injury"]["answer"], "no")

    def test_evidence_spans_point_at_the_report_words(self):
        for span in self.demo["evidence_spans"]:
            self.assertEqual(DEMO[span["start"]:span["end"]], span["text"])

    def test_final_level_is_never_below_the_model_level_on_training_reports(self):
        texts = pd.read_csv("data/reports.csv", keep_default_na=False)["report_text"].tolist()
        for text in texts:
            r = decide.analyse(text)
            if r["model_level"] in decide.RANK:
                self.assertGreaterEqual(decide.RANK[r["risk_level"]], decide.RANK[r["model_level"]], text)
            else:
                self.assertIn(r["risk_level"], ("REVIEW REQUIRED", "HIGH"), text)
            if r["risk_level"] in ("HIGH", "MEDIUM"):
                self.assertTrue(r["hse_review_required"])
                self.assertIn("HSE review required", r["review_status"])

    def test_thresholds_match_the_model_version(self):
        self.assertEqual(decide.load_thresholds()["model_version"], decide.M.MODEL_VERSION)


if __name__ == "__main__":
    unittest.main()
