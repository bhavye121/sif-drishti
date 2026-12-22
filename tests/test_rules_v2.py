"""Tests for the three general fixes in rules v2. Sentences are made up, not copied from any data file.

  python -m unittest tests.test_rules_v2 -v
"""
import unittest

from engine import rules


def fired(text):
    return set(rules.assess(text)["rules_fired"])


class TestNegation(unittest.TestCase):
    def test_no_face_shield_is_missing_not_present(self):
        text = "Acid transfer with goggles, no face shield, small splash."
        a = rules.assess(text)
        self.assertEqual(a["risk_level"], "HIGH")
        self.assertIn("R-CTRL-NEGATED", a["rules_fired"])
        self.assertNotIn("R-CTRL-PRESENT", a["rules_fired"])

    def test_no_safety_belt_is_missing_fall_protection(self):
        a = rules.assess("Painter on tank top 6 m, no safety belt.")
        self.assertEqual(a["risk_level"], "HIGH")
        self.assertIn("R-ENERGY-HEIGHT", a["rules_fired"])
        self.assertIn("R-CTRL-NEGATED", a["rules_fired"])

    def test_suspended_load_no_exclusion_zone(self):
        a = rules.assess("Suspended load over the walkway, no exclusion zone.")
        self.assertEqual(a["risk_level"], "HIGH")
        self.assertIn("R-ENERGY-LOAD", a["rules_fired"])
        self.assertIn("R-CTRL-NO-EXCLUSION", a["rules_fired"])

    def test_each_negator_works(self):
        for negator in ("no", "without", "not wearing", "w/o", "never used"):
            a = rules.assess(f"Worker on scaffold at 4 m {negator} harness.")
            self.assertEqual(a["risk_level"], "HIGH", negator)

    def test_the_same_control_words_still_count_when_present(self):
        a = rules.assess("Painter on tank top at 6 m with safety belt anchored to lifeline, guard rails intact.")
        self.assertEqual(a["risk_level"], "LOW")
        self.assertIn("R-CTRL-PRESENT", a["rules_fired"])
        self.assertNotIn("R-CTRL-NEGATED", a["rules_fired"])

    def test_negation_does_not_cross_a_comma_or_but(self):
        a = rules.assess("No injury, harness anchored to lifeline while working at 5 m.")
        self.assertNotIn("R-CTRL-NEGATED", a["rules_fired"])
        self.assertEqual(a["risk_level"], "LOW")

    def test_negation_only_raises_the_system_level_with_high_energy(self):
        from engine import decide
        self.assertIsNone(decide.rule_floor("Office corridor, no face shield needed for paperwork."))
        self.assertEqual(decide.rule_floor("Acid transfer from drum, no face shield."), "HIGH")

    def test_rules_still_never_lower_by_negation(self):
        # negated control + energy can only give HIGH; it never turns a HIGH into something lower
        a = rules.assess("Crane lifting pipe over the heads of the gang, no tagline, no barricade.")
        self.assertEqual(a["risk_level"], "HIGH")

    def test_negated_control_is_named(self):
        self.assertEqual(rules.negated_control_name("no face shield"), "face shield")
        self.assertEqual(rules.negated_control_name("not wearing a harness"), "harness")


class TestSuspendedLoadCue(unittest.TestCase):
    def test_suspended_load_alone_is_an_energy_cue(self):
        self.assertIn("R-ENERGY-LOAD", fired("Suspended load parked over the walkway."))

    def test_small_weights_are_still_not_high_energy(self):
        self.assertNotIn("R-ENERGY-LOAD", fired("Suspended load of 50 kg on the bench hoist."))


class TestBeltIsNotRotatingEquipment(unittest.TestCase):
    def test_safety_seat_and_harness_belts_are_not_rotating(self):
        for text in ("Worker wearing safety belt on the platform.", "Driver seat belt was worn.", "Harness belt clipped to lifeline."):
            self.assertNotIn("R-ENERGY-ROTATING", fired(text), text)

    def test_drive_belts_still_are(self):
        for text in ("Fan belt slipping on the running engine.", "Conveyor belt guard removed.", "Hand near the drive belt of the pump."):
            self.assertIn("R-ENERGY-ROTATING", fired(text), text)


class TestVersion(unittest.TestCase):
    def test_version_is_v2(self):
        self.assertEqual(rules.RULES_VERSION, "v2")


if __name__ == "__main__":
    unittest.main()
