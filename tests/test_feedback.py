"""Tests for app/feedback_store.py and app/similar.py — the review queue's two moving parts.

Run from the project folder C:\\sif-drishti with:
    python -m unittest tests.test_feedback -v

The most important test in this file is test_engine_never_imports_app: it checks that no file in
engine/ imports anything from app/. That is what makes "the engine does not retrain itself" a fact
about the code rather than a promise — the engine has no way to reach data/feedback.csv.

These tests write to a throwaway file in a temporary folder. The real data/feedback.csv is never
touched.
"""
import os
import re
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from app import feedback_store as fb
from app import similar as sim

ROOT = Path(__file__).resolve().parent.parent


class TestTheNoRetrainPromise(unittest.TestCase):
    """The engine must have no code path to the feedback file."""

    def test_engine_never_imports_app(self):
        offenders = []
        for path in (ROOT / "engine").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"^\s*(from\s+app[\s.]|import\s+app\b)", text, re.MULTILINE):
                offenders.append(path.name)
        self.assertEqual(offenders, [], f"engine/ must not import from app/: {offenders}")

    def test_no_engine_file_mentions_the_feedback_file(self):
        offenders = [p.name for p in (ROOT / "engine").glob("*.py")
                     if "feedback.csv" in p.read_text(encoding="utf-8")]
        self.assertEqual(offenders, [], f"engine/ must not reference feedback.csv: {offenders}")


class TestFeedbackFile(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "feedback.csv")

    def test_confirm_writes_one_row_with_the_same_level(self):
        fb.append_feedback("SR-0012", "HIGH", "HIGH", action=fb.CONFIRM, path=self.path)
        rows = fb.read_feedback(self.path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["report_id"], "SR-0012")
        self.assertEqual(rows[0]["action"], "confirm")
        self.assertEqual(rows[0]["engine_level"], "HIGH")
        self.assertEqual(rows[0]["human_level"], "HIGH")

    def test_correct_records_both_levels_and_the_reason(self):
        fb.append_feedback("SR-0012", "HIGH", "MEDIUM", action=fb.CORRECT,
                           reason="crane was barricaded, photo attached", path=self.path)
        row = fb.read_feedback(self.path)[0]
        self.assertEqual(row["engine_level"], "HIGH")
        self.assertEqual(row["human_level"], "MEDIUM")
        self.assertEqual(row["reason"], "crane was barricaded, photo attached")

    def test_the_file_is_appended_to_and_never_overwritten(self):
        """The whole point: a decision already recorded can never be lost by a later one."""
        fb.append_feedback("SR-0001", "HIGH", "HIGH", path=self.path)
        fb.append_feedback("SR-0002", "REVIEW REQUIRED", "LOW", action=fb.CORRECT, path=self.path)
        fb.append_feedback("SR-0003", "HIGH", "MEDIUM", action=fb.CORRECT, path=self.path)
        rows = fb.read_feedback(self.path)
        self.assertEqual([r["report_id"] for r in rows], ["SR-0001", "SR-0002", "SR-0003"])

    def test_the_header_is_written_once_only(self):
        for i in range(3):
            fb.append_feedback(f"SR-000{i}", "HIGH", "HIGH", path=self.path)
        with open(self.path, encoding="utf-8") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 4)                       # 1 header + 3 decisions
        self.assertTrue(lines[0].startswith("timestamp,report_id"))
        self.assertEqual(sum(1 for ln in lines if ln.startswith("timestamp,")), 1)

    def test_an_existing_file_survives_a_new_process_writing_to_it(self):
        """Simulates a second person, or the app being restarted, writing to the same file."""
        fb.append_feedback("SR-0001", "HIGH", "HIGH", path=self.path)
        before = Path(self.path).read_text(encoding="utf-8")
        fb.append_feedback("SR-0002", "HIGH", "LOW", action=fb.CORRECT, path=self.path)
        after = Path(self.path).read_text(encoding="utf-8")
        self.assertTrue(after.startswith(before), "the earlier rows must still be there, unchanged")

    def test_the_file_is_created_on_first_write_if_it_is_missing(self):
        nested = os.path.join(self.folder.name, "brand", "new", "feedback.csv")
        self.assertFalse(os.path.exists(nested))
        fb.append_feedback("SR-0001", "HIGH", "HIGH", path=nested)
        self.assertTrue(os.path.exists(nested))
        self.assertEqual(len(fb.read_feedback(nested)), 1)

    def test_reading_a_file_that_does_not_exist_gives_an_empty_list(self):
        self.assertEqual(fb.read_feedback(os.path.join(self.folder.name, "nothing.csv")), [])

    def test_a_comma_in_the_reason_does_not_break_the_file(self):
        fb.append_feedback("SR-0012", "HIGH", "LOW", action=fb.CORRECT,
                           reason="barricade was up, permit signed, no exposure", path=self.path)
        fb.append_feedback("SR-0013", "HIGH", "HIGH", path=self.path)
        rows = fb.read_feedback(self.path)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["reason"], "barricade was up, permit signed, no exposure")
        self.assertEqual(rows[1]["report_id"], "SR-0013")

    def test_a_newline_in_the_reason_is_flattened_to_one_line(self):
        fb.append_feedback("SR-0012", "HIGH", "LOW", action=fb.CORRECT,
                           reason="line one\nline two", path=self.path)
        rows = fb.read_feedback(self.path)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("\n", rows[0]["reason"])

    def test_the_model_and_rules_versions_are_recorded(self):
        """A correction of v0.5 may not apply to a later engine, so we record which one it was."""
        fb.append_feedback("SR-0012", "HIGH", "MEDIUM", action=fb.CORRECT, path=self.path,
                           model_version="v0.5", rules_version="v2", decision_version="decide v0.1")
        row = fb.read_feedback(self.path)[0]
        self.assertEqual(row["model_version"], "v0.5")
        self.assertEqual(row["rules_version"], "v2")
        self.assertEqual(row["decision_version"], "decide v0.1")

    def test_every_row_has_a_timestamp(self):
        fb.append_feedback("SR-0012", "HIGH", "HIGH", path=self.path)
        self.assertRegex(fb.read_feedback(self.path)[0]["timestamp"],
                         r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_the_latest_decision_for_a_report_wins(self):
        fb.append_feedback("SR-0012", "HIGH", "HIGH", action=fb.CONFIRM, path=self.path,
                           timestamp="2026-09-20T10:00:00")
        fb.append_feedback("SR-0012", "HIGH", "LOW", action=fb.CORRECT, path=self.path,
                           timestamp="2026-09-21T10:00:00")
        self.assertEqual(len(fb.read_feedback(self.path)), 2)          # both kept in the file
        self.assertEqual(fb.human_level_for("SR-0012", self.path), "LOW")

    def test_a_report_nobody_reviewed_has_no_human_level(self):
        self.assertIsNone(fb.human_level_for("SR-9999", self.path))


class TestSimilarCases(unittest.TestCase):
    """Uses made-up numbers instead of the real embedder, so the maths can be checked exactly."""

    def setUp(self):
        # four reports as points on a circle: 0 and 1 point almost the same way (very similar),
        # 2 is at right angles (unrelated), 3 is opposite (most different)
        self.matrix = np.array([[1.0, 0.0], [0.99, 0.141], [0.0, 1.0], [-1.0, 0.0]])
        self.df = pd.DataFrame({
            "id": [10, 11, 12, 13],
            "report_id": ["SR-0001", "SR-0002", "", "SR-0004"],
            "report_text": ["crane load overhead", "load suspended above men", "office paperwork", "tidy desk"],
            "risk_level": ["HIGH", "HIGH", "LOW", "LOW"],
            "site": ["Rig-12", "Rig-12", "Office", "Office"],
        })

    def test_the_report_itself_is_never_returned(self):
        matches = sim.most_similar(0, self.matrix, k=3)
        self.assertNotIn(0, [pos for pos, _ in matches])

    def test_results_are_ranked_most_similar_first(self):
        matches = sim.most_similar(0, self.matrix, k=3)
        self.assertEqual([pos for pos, _ in matches], [1, 2, 3])
        scores = [s for _, s in matches]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_asking_for_three_gives_three(self):
        self.assertEqual(len(sim.most_similar(0, self.matrix, k=3)), 3)

    def test_asking_for_more_than_exist_gives_what_there_is(self):
        self.assertEqual(len(sim.most_similar(0, self.matrix, k=10)), 3)

    def test_similar_reports_returns_the_level_and_the_text(self):
        out = sim.similar_reports(self.df, 10, self.matrix, k=2)
        self.assertEqual(out[0]["report_id"], "SR-0002")
        self.assertEqual(out[0]["risk_level"], "HIGH")
        self.assertEqual(out[0]["report_text"], "load suspended above men")
        self.assertGreater(out[0]["similarity"], 0.9)

    def test_a_report_with_no_report_id_is_named_after_its_database_row(self):
        out = sim.similar_reports(self.df, 10, self.matrix, k=3)
        self.assertIn("app-12", [m["report_id"] for m in out])

    def test_a_report_typed_into_the_app_during_a_demo_is_named_safely(self):
        """A report typed in has no report ID. SQLite gives that back as None, and pandas can turn
        it into NaN — both must come out as "app-<row id>", not crash and not print "nan"."""
        import numpy as np_
        for empty in (None, np_.nan, ""):
            df = self.df.copy()
            df.loc[df["id"] == 12, "report_id"] = empty
            out = sim.similar_reports(df, 10, self.matrix, k=3)
            names = [m["report_id"] for m in out]
            self.assertIn("app-12", names, f"report_id={empty!r}")
            self.assertNotIn("nan", [str(n).lower() for n in names])

    def test_the_key_is_the_same_one_the_review_queue_and_feedback_file_use(self):
        from app import dashboard_data as dd
        row = self.df[self.df["id"] == 12].iloc[0]
        out = sim.similar_reports(self.df, 10, self.matrix, k=3)
        key = [m["report_id"] for m in out if m["report_text"] == row["report_text"]][0]
        self.assertEqual(key, dd.report_key(row))

    def test_a_match_says_when_a_person_checked_its_level(self):
        out = sim.similar_reports(self.df, 10, self.matrix, k=2,
                                  human_levels={"SR-0002": "MEDIUM"})
        self.assertTrue(out[0]["checked_by_human"])
        self.assertEqual(out[0]["human_level"], "MEDIUM")
        self.assertEqual(out[0]["risk_level"], "HIGH")      # the engine's answer is still shown

    def test_a_match_nobody_checked_says_so(self):
        out = sim.similar_reports(self.df, 10, self.matrix, k=2, human_levels={})
        self.assertFalse(out[0]["checked_by_human"])
        self.assertIsNone(out[0]["human_level"])

    def test_an_unknown_row_id_gives_nothing_instead_of_crashing(self):
        self.assertEqual(sim.similar_reports(self.df, 999, self.matrix, k=3), [])

    def test_an_empty_database_gives_nothing(self):
        self.assertEqual(sim.most_similar(0, np.zeros((0, 2)), k=3), [])


if __name__ == "__main__":
    unittest.main()
