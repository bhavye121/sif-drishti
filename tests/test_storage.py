"""Tests for app/storage.py — proves an analysed report is really saved and can be read back.

Run from the project folder C:\\sif-drishti with:
    python -m unittest tests.test_storage -v

These tests use a throwaway database in a temporary folder, so data/analysed.db is never touched.
The casing-lift demo report is analysed for real by the engine, not faked.
"""
import json
import os
import tempfile
import unittest

from app import highlight, storage
from engine import decide

CASING_LIFT = ("Casing lift at workover site. Helper standing under the suspended load, "
               "no exclusion zone. Load swung, nobody hurt.")

_analysed = {}


def analysed_demo_report():
    """Analyse the demo report for real, but only once for the whole test run (it is slow)."""
    if "result" not in _analysed:
        _analysed["result"] = decide.analyse(CASING_LIFT)
    return _analysed["result"]


class TestStorage(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.result = analysed_demo_report()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.folder.name, "test.db")
        self.addCleanup(self.folder.cleanup)

    def test_creates_database_and_table(self):
        with storage.session(self.db) as conn:
            names = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        self.assertIn("analyses", names)
        self.assertTrue(os.path.exists(self.db))

    def test_creates_missing_folder(self):
        """The app should not fall over just because data/ does not exist yet."""
        nested = os.path.join(self.folder.name, "brand", "new", "place.db")
        storage.save_analysis(CASING_LIFT, self.result, db_path=nested)
        self.assertEqual(storage.count(db_path=nested), 1)

    def test_saves_and_reads_back_the_casing_lift_report(self):
        row_id = storage.save_analysis(CASING_LIFT, self.result, db_path=self.db)
        self.assertIsInstance(row_id, int)

        rows = storage.recent(db_path=self.db)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["report_text"], CASING_LIFT)
        self.assertEqual(row["risk_level"], self.result["risk_level"])
        self.assertEqual(row["model_level"], self.result["model_level"])
        self.assertEqual(row["activity"], self.result["activity"]["value"])
        self.assertEqual(row["barrier_status"], self.result["barrier_status"])
        self.assertEqual(row["model_version"], self.result["model_version"])
        self.assertEqual(row["rules_version"], self.result["rules_version"])

    def test_lists_are_saved_as_readable_json(self):
        """The dashboard in Task 6 has to read these back, so they must survive the round trip."""
        storage.save_analysis(CASING_LIFT, self.result, db_path=self.db)
        row = storage.recent(db_path=self.db)[0]
        self.assertEqual(json.loads(row["life_saving_rules"]), self.result["life_saving_rules"])
        self.assertEqual(json.loads(row["rule_ids"]), self.result["rule_ids"])
        self.assertEqual(json.loads(row["recommended_actions"]), self.result["recommended_actions"])

    def test_full_result_is_kept_whole(self):
        storage.save_analysis(CASING_LIFT, self.result, db_path=self.db)
        row = storage.recent(db_path=self.db)[0]
        self.assertEqual(json.loads(row["full_result_json"]), self.result)

    def test_counts_every_saved_report(self):
        self.assertEqual(storage.count(db_path=self.db), 0)
        for _ in range(3):
            storage.save_analysis(CASING_LIFT, self.result, db_path=self.db)
        self.assertEqual(storage.count(db_path=self.db), 3)

    def test_recent_returns_newest_first(self):
        storage.save_analysis("first report", self.result, db_path=self.db)
        storage.save_analysis("second report", self.result, db_path=self.db)
        self.assertEqual([r["report_text"] for r in storage.recent(db_path=self.db)],
                         ["second report", "first report"])


class TestHighlighting(unittest.TestCase):
    """The result card highlights evidence words. Overlapping spans must merge, not nest."""

    def test_overlapping_spans_are_merged(self):
        spans = [{"rule_id": "R-A", "start": 0, "end": 11},
                 {"rule_id": "R-B", "start": 7, "end": 11}]
        merged = highlight.merge_spans(spans, {"R-A": "high energy", "R-B": "control missing"})
        self.assertEqual(len(merged), 1)
        self.assertEqual((merged[0]["start"], merged[0]["end"]), (0, 11))
        self.assertEqual(merged[0]["kind"], "control missing")

    def test_separate_spans_stay_separate_and_sorted(self):
        spans = [{"rule_id": "R-B", "start": 37, "end": 51},
                 {"rule_id": "R-A", "start": 7, "end": 11}]
        merged = highlight.merge_spans(spans, {"R-A": "high energy", "R-B": "control missing"})
        self.assertEqual([(m["start"], m["end"]) for m in merged], [(7, 11), (37, 51)])

    def test_casing_lift_evidence_words_are_marked(self):
        """The real demo report must come out with its evidence words wrapped in <mark>."""
        result = analysed_demo_report()
        out = highlight.highlighted_report(CASING_LIFT, result)
        self.assertIn("<mark", out)
        for span in result["evidence_spans"]:
            self.assertIn(f">{span['text']}</mark>", out)

    def test_angle_brackets_in_a_report_cannot_break_the_page(self):
        fake = {"rule_evidence": [], "evidence_spans": []}
        out = highlight.highlighted_report("pressure <hose> burst & sprayed", fake)
        self.assertIn("&lt;hose&gt;", out)
        self.assertIn("&amp;", out)


if __name__ == "__main__":
    unittest.main()
