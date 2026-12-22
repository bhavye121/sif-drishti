"""Tests for app/dashboard_data.py — the counting behind the HSE dashboard.

Run from the project folder C:\\sif-drishti with:
    python -m unittest tests.test_dashboard -v

These tests build a small made-up table by hand, so we know exactly what the right answer is and
can check the maths. They do not touch data/analysed.db and never load the model.
"""
import ast
import json
import os
import tempfile
import unittest

import pandas as pd

from app import dashboard_data as dd
from app import storage


def fake_result(level, failed=(), lsr=()):
    """A cut-down version of what decide.analyse() returns, enough for the counting to work."""
    return {
        "timestamp": "2026-09-20T12:00:00",
        "risk_level": level,
        "hse_review_required": level in ("HIGH", "MEDIUM"),
        "review_status": "test",
        "model_level": level,
        "rules_floor": None,
        "activity": {"value": "Lifting", "evidence": "", "rule_ids": []},
        "energy": {"value": "Suspended load", "evidence": "", "rule_ids": []},
        "exposure": {"value": "Helper", "evidence": "", "rule_ids": []},
        "control_expected": "Exclusion zone",
        "barrier_status": "Missing" if failed else "Unclear",
        "failure": {"value": "; ".join(m for _, m in failed) or "none found",
                    "evidence": "", "rule_ids": [r for r, _ in failed]},
        "life_saving_rules": list(lsr),
        "rule_ids": [r for r, _ in failed],
        "rule_evidence": [{"rule_id": r, "kind": "control missing", "meaning": m, "words": ""}
                          for r, m in failed],
        "evidence_spans": [],
        "recommended_actions": [],
        "relative_risk_score": {"percentile": 50},
        "model_version": "test", "rules_version": "test", "decision_version": "test",
    }


NO_ZONE = ("R-CTRL-NO-EXCLUSION", "no exclusion zone / person in line of fire")
NO_LOTO = ("R-CTRL-NO-ISOLATION", "isolation / LOTO not applied")


class TestCounting(unittest.TestCase):
    """A small database we build ourselves, so every expected number can be worked out by hand."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = os.path.join(self.folder.name, "test.db")
        # Rig-12: 4 reports, 2 HIGH  -> 50.0 per 100, below MIN_VOLUME
        # GGS-2 : 1 report,  0 HIGH  ->  0.0 per 100, below MIN_VOLUME
        rows = [
            ("Rig-12", "Lifting", fake_result("HIGH", [NO_ZONE], ["Safe Mechanical Lifting", "Line of Fire"])),
            ("Rig-12", "Lifting", fake_result("HIGH", [NO_ZONE], ["Line of Fire"])),
            ("Rig-12", "Lifting", fake_result("LOW", [], [])),
            ("Rig-12", "Electrical", fake_result("MEDIUM", [NO_LOTO], ["Energy Isolation"])),
            ("GGS-2", "Electrical", fake_result("LOW", [], [])),
        ]
        for site, activity, result in rows:
            storage.save_analysis("some report text", result, db_path=self.db,
                                  site=site, reported_activity=activity, source="test")
        self.df = dd.load_analyses(self.db)

    def test_loads_every_row(self):
        self.assertEqual(len(self.df), 5)

    def test_lists_come_back_as_real_lists(self):
        first = self.df.iloc[0]
        self.assertEqual(first["life_saving_rules_list"],
                         ["Safe Mechanical Lifting", "Line of Fire"])
        self.assertEqual(first["failed_controls"], [NO_ZONE])

    def test_rate_is_high_per_hundred_reports(self):
        by_site = dd.summarise(self.df, "site").set_index("group")
        self.assertEqual(by_site.loc["Rig-12", "reports"], 4)
        self.assertEqual(by_site.loc["Rig-12", "HIGH"], 2)
        self.assertEqual(by_site.loc["Rig-12", "high_per_100"], 50.0)   # 2 of 4
        self.assertEqual(by_site.loc["GGS-2", "HIGH"], 0)
        self.assertEqual(by_site.loc["GGS-2", "high_per_100"], 0.0)

    def test_small_groups_are_marked_as_too_few_reports(self):
        by_site = dd.summarise(self.df, "site").set_index("group")
        self.assertFalse(by_site.loc["Rig-12", "enough_volume"])        # 4 reports, under 10
        self.assertFalse(by_site.loc["GGS-2", "enough_volume"])

    def test_a_group_with_enough_reports_is_not_marked(self):
        big = pd.concat([self.df] * 3, ignore_index=True)               # Rig-12 now has 12 reports
        by_site = dd.summarise(big, "site").set_index("group")
        self.assertTrue(by_site.loc["Rig-12", "enough_volume"])
        self.assertEqual(by_site.loc["Rig-12", "high_per_100"], 50.0)   # 6 of 12, same rate

    def test_sorted_by_high_count_not_by_rate(self):
        """A tiny group with a scary rate must not jump above a place with real HIGH counts."""
        by_site = dd.summarise(self.df, "site")
        self.assertEqual(list(by_site["group"]), ["Rig-12", "GGS-2"])

    def test_failed_controls_are_counted_with_their_rule_ids(self):
        by_site = dd.summarise(self.df, "site").set_index("group")
        controls = by_site.loc["Rig-12", "failed_controls"]
        self.assertEqual(controls[0]["label"], NO_ZONE[1])
        self.assertEqual(controls[0]["reports"], 2)
        self.assertEqual(controls[0]["rule_ids"], [NO_ZONE[0]])
        self.assertEqual({c["label"] for c in controls}, {NO_ZONE[1], NO_LOTO[1]})

    def test_a_report_counts_once_even_if_the_same_rule_fires_twice(self):
        """One report that trips the same rule twice is still one report, not two."""
        rows = pd.DataFrame([{"failed_controls": [NO_ZONE, NO_ZONE]}])
        self.assertEqual(dd.top_failed_controls(rows)[0]["reports"], 1)

    def test_control_pairs_may_arrive_as_lists(self):
        """JSON turns tuples into lists, so the counter must accept either shape."""
        rows = pd.DataFrame([{"failed_controls": [list(NO_ZONE)]},
                             {"failed_controls": [NO_ZONE]}])
        counted = dd.top_failed_controls(rows)
        self.assertEqual(len(counted), 1)
        self.assertEqual(counted[0]["reports"], 2)

    def test_activity_grouping_uses_what_the_reporter_filed(self):
        by_activity = dd.summarise(self.df, "activity_shown").set_index("group")
        self.assertEqual(by_activity.loc["Lifting", "reports"], 3)
        self.assertEqual(by_activity.loc["Electrical", "reports"], 2)

    def test_life_saving_rule_counts_a_report_under_each_rule_it_carries(self):
        by_lsr = dd.summarise_life_saving_rules(self.df).set_index("group")
        self.assertEqual(by_lsr.loc["Line of Fire", "reports"], 2)
        self.assertEqual(by_lsr.loc["Safe Mechanical Lifting", "reports"], 1)
        self.assertEqual(by_lsr.loc["Energy Isolation", "reports"], 1)
        # 4 rule mentions across 3 reports: the totals deliberately add up to more than the reports
        self.assertEqual(int(by_lsr["reports"].sum()), 4)

    def test_reports_with_no_life_saving_rule_are_left_out_of_that_table(self):
        by_lsr = dd.summarise_life_saving_rules(self.df)
        self.assertNotIn("", list(by_lsr["group"]))
        self.assertNotIn(None, list(by_lsr["group"]))

    def test_level_counts_covers_all_four_classes(self):
        self.assertEqual(dd.level_counts(self.df),
                         {"HIGH": 2, "MEDIUM": 1, "LOW": 2, "REVIEW REQUIRED": 0})

    def test_missing_site_does_not_break_the_grouping(self):
        """A report typed into the app without a site must still be counted somewhere."""
        storage.save_analysis("typed in", fake_result("HIGH"), db_path=self.db, source="submit page")
        df = dd.load_analyses(self.db)
        by_site = dd.summarise(df, "site").set_index("group")
        self.assertEqual(by_site.loc["(not recorded)", "reports"], 1)


class TestNewReportReachesTheDashboard(unittest.TestCase):
    """Bug fix: a report saved on the Analyse page must show up on the dashboard and Review queue.

    The pages cache their copy of the database, keyed on storage.data_version(). These tests save
    a report the same way the Analyse page does and check both halves: the counting sees it, and
    the cache key changes so the pages actually read it again.
    """

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = os.path.join(self.folder.name, "test.db")
        for _ in range(3):
            storage.save_analysis("seeded", fake_result("LOW"), db_path=self.db, site="GGS-2",
                                  source="seed", report_date="2026-01-15")

    def save_like_the_analyse_page(self):
        result = fake_result("HIGH", [NO_ZONE], ["Line of Fire"])
        return storage.save_analysis("typed on the Analyse page", result, db_path=self.db,
                                     source="submit page", site="Rig-99",
                                     reported_activity="Lifting",
                                     report_date=result["timestamp"][:10])

    def test_saving_a_report_changes_the_cache_key(self):
        before = storage.data_version(self.db)
        self.save_like_the_analyse_page()
        after = storage.data_version(self.db)
        self.assertNotEqual(before, after)
        self.assertEqual(after[0], storage.count(self.db))

    def test_the_new_report_is_counted_in_tiles_latest_high_and_by_site(self):
        row_id = self.save_like_the_analyse_page()
        df = dd.load_analyses(self.db)
        self.assertEqual(len(df), 4)
        self.assertEqual(dd.level_counts(df)["HIGH"], 1)
        self.assertEqual(dd.latest_high(df).iloc[0]["id"], row_id)
        by_site = dd.summarise(df, "site").set_index("group")
        self.assertEqual(by_site.loc["Rig-99", "reports"], 1)
        self.assertEqual(by_site.loc["Rig-99", "HIGH"], 1)
        self.assertEqual(int(by_site["reports"].sum()), storage.count(self.db))

    def test_the_new_report_is_in_the_review_queue(self):
        row_id = self.save_like_the_analyse_page()
        waiting = dd.awaiting_review(dd.load_analyses(self.db), decided_keys=set())
        self.assertIn(row_id, list(waiting["id"]))

    def test_page_cache_keys_do_not_start_with_an_underscore(self):
        """Streamlit leaves arguments starting with _ out of the cache key. That was the bug: the
        pages' loaders took `_cache_buster` / `_version`, so the cached table never refreshed."""
        pages = os.path.join(os.path.dirname(__file__), os.pardir, "app", "pages")
        for page, loader in (("2_HSE_dashboard.py", "load"), ("3_Review_queue.py", "load_reports")):
            with open(os.path.join(pages, page), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == loader)
            self.assertEqual([a.arg for a in fn.args.args], ["db_version"], page)
            calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and getattr(n.func, "id", None) == loader]
            self.assertTrue(calls, page)
            for call in calls:
                self.assertEqual(ast.unparse(call.args[0]), "storage.data_version()", page)


class TestEmptyDatabase(unittest.TestCase):
    """A fresh clone has an empty database. The dashboard must say so, not crash."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = os.path.join(self.folder.name, "empty.db")

    def test_empty_database_gives_an_empty_table_not_an_error(self):
        df = dd.load_analyses(self.db)
        self.assertTrue(df.empty)
        self.assertTrue(dd.summarise(df, "site").empty)
        self.assertTrue(dd.summarise_life_saving_rules(df).empty)
        self.assertEqual(dd.level_counts(df)["HIGH"], 0)


class TestTheRealDataFiles(unittest.TestCase):
    """The caveat and the comparison panel must be read from the real files, never typed in."""

    def test_non_low_share_is_read_from_the_csv(self):
        share, n = dd.non_low_share()
        self.assertEqual(n, 150)
        self.assertGreater(share, 50)          # our data is deliberately hard
        self.assertLess(share, 100)

    def test_human_label_counts_map_REVIEW_to_REVIEW_REQUIRED(self):
        counts, n = dd.human_label_counts()
        self.assertEqual(n, 150)
        self.assertEqual(sum(counts.values()), 150)
        self.assertGreater(counts["REVIEW REQUIRED"], 0)
        self.assertEqual(set(counts), set(dd.LEVELS))


class TestDashboardCards(unittest.TestCase):
    """The counting behind the top cards and the monthly chart, on a table we build by hand."""

    def setUp(self):
        # id, report_id, date, level
        rows = [
            (1, "SR-0001", "2026-01-05", "HIGH"),
            (2, "SR-0002", "2026-01-20", "LOW"),
            (3, "SR-0003", "2026-03-02", "REVIEW REQUIRED"),
            (4, "SR-0004", "2026-03-15", "HIGH"),
            (5, None,      None,         "HIGH"),        # typed into the app, no report date
        ]
        self.df = pd.DataFrame([{
            "id": i, "report_id": rid, "report_date": date, "risk_level": level,
            "timestamp": "2026-03-20T10:00:00"} for i, rid, date, level in rows])

    def test_report_key_matches_the_review_queue(self):
        self.assertEqual(dd.report_key(self.df.iloc[0]), "SR-0001")
        self.assertEqual(dd.report_key(self.df.iloc[4]), "app-5")

    def test_report_key_never_shows_a_row_id_as_a_decimal(self):
        """A row pandas has read as floats must still give "app-5", not "app-5.0": this key is
        what matches a human decision in data/feedback.csv to its report."""
        import numpy as np
        floaty = pd.Series({"report_id": np.nan, "id": 5.0})
        self.assertEqual(dd.report_key(floaty), "app-5")

    def test_latest_high_is_newest_report_date_first(self):
        latest = dd.latest_high(self.df, n=5)
        # report 5 has no report date, so it uses the day it was analysed (2026-03-20): newest
        self.assertEqual(list(latest["id"]), [5, 4, 1])

    def test_awaiting_review_leaves_out_decided_reports(self):
        waiting = dd.awaiting_review(self.df, {"SR-0004"})
        self.assertEqual(list(waiting["id"]), [5, 3, 1])     # newest row first, like the queue
        self.assertNotIn("LOW", set(waiting["risk_level"]))

    def test_monthly_counts_list_every_month_including_empty_ones(self):
        m = dd.monthly_counts(self.df, min_volume=2)
        self.assertEqual([str(p) for p in m["month"]], ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(list(m["reports"]), [2, 0, 3])     # report 5 falls back to its analysed day
        self.assertEqual(list(m["HIGH"]), [1, 0, 2])
        self.assertEqual(list(m["enough_volume"]), [True, False, True])

    def test_monthly_counts_default_uses_the_small_site_rule(self):
        m = dd.monthly_counts(self.df)
        self.assertFalse(m["enough_volume"].any())          # every month is under MIN_VOLUME

    def test_top_groups_keeps_ties(self):
        summary = pd.DataFrame({"group": ["A", "B", "C"], "HIGH": [9, 9, 2], "reports": [17, 12, 30]})
        self.assertEqual(list(dd.top_groups(summary)["group"]), ["A", "B"])
        self.assertEqual(list(dd.top_groups(summary, "reports", largest=False)["group"]), ["B"])

    def test_flagged_by_model_without_keywords_reads_the_saved_output(self):
        base = {"risk_level": "HIGH", "model_level": "HIGH", "rules_floor": None, "rule_ids": "[]"}
        self.assertTrue(dd.flagged_by_model_without_keywords(base))
        self.assertTrue(dd.flagged_by_model_without_keywords({**base, "rules_floor": float("nan")}))
        # rules raised it: not the model alone
        self.assertFalse(dd.flagged_by_model_without_keywords({**base, "rules_floor": "HIGH"}))
        # a rule matched a word, so "no keyword evidence" would be untrue
        self.assertFalse(dd.flagged_by_model_without_keywords(
            {**base, "rule_ids": '["R-ENERGY-HEIGHT"]'}))
        # the model said MEDIUM (so something else made it HIGH)
        self.assertFalse(dd.flagged_by_model_without_keywords({**base, "model_level": "MEDIUM"}))

    def test_rank_by_density_is_highest_rate_first_and_keeps_small_groups(self):
        summary = pd.DataFrame({"group": ["A", "B", "C", "D"], "reports": [20, 3, 10, 12],
                                "HIGH": [10, 3, 5, 6], "high_per_100": [50.0, 100.0, 50.0, 50.0],
                                "enough_volume": [True, False, True, True]})
        ranked = dd.rank_by_density(summary)
        # B's 100 per 100 comes first even though it is small; ties at 50 go by volume
        self.assertEqual(list(ranked["group"]), ["B", "A", "D", "C"])
        self.assertEqual(len(ranked), 4)
        self.assertFalse(ranked.iloc[0]["enough_volume"])   # its too-few marker is kept

    def test_empty_table_does_not_crash(self):
        empty = self.df.iloc[0:0]
        self.assertTrue(dd.latest_high(empty).empty)
        self.assertTrue(dd.awaiting_review(empty, set()).empty)
        self.assertTrue(dd.monthly_counts(empty).empty)


if __name__ == "__main__":
    unittest.main()


class TestInputGuards(unittest.TestCase):
    """What the screen does with text that is not a report. Nothing here changes a risk level."""

    def test_empty_and_whitespace_are_refused(self):
        from app import input_check
        for text in ("", "   ", "\n\t "):
            self.assertIsNotNone(input_check.problem_with(text))

    def test_text_with_no_letters_is_refused(self):
        from app import input_check
        for text in ("12345", "!!!???...", "-- 42 --", "1.2"):
            self.assertIsNotNone(input_check.problem_with(text), text)

    def test_the_same_character_held_down_is_refused(self):
        from app import input_check
        self.assertIsNotNone(input_check.problem_with("a" * 5000))
        self.assertIsNotNone(input_check.problem_with("aaaa aaaa"))

    def test_short_real_reports_are_still_accepted(self):
        """'LEAK SEEN' is a real two-word report in data/reports.csv. Vague is not invalid."""
        from app import input_check
        for text in ("LEAK SEEN", "crane work not proper", "no LOTO", "person at height, check"):
            self.assertIsNone(input_check.problem_with(text), text)

    def test_nothing_recognised_is_true_when_the_engine_found_nothing(self):
        from app import input_check
        blank = {"activity": {"value": "unclear"}, "energy": {"value": "none found", "types": []},
                 "exposure": {"value": "unclear"}, "rule_ids": []}
        self.assertTrue(input_check.nothing_recognised(blank))

    def test_nothing_recognised_is_false_when_anything_was_found(self):
        from app import input_check
        base = {"activity": {"value": "unclear"}, "energy": {"value": "none found", "types": []},
                "exposure": {"value": "unclear"}, "rule_ids": []}
        for change in ({"activity": {"value": "Lifting"}},
                       {"energy": {"value": "Suspended load", "types": ["suspended_load"]}},
                       {"exposure": {"value": "Helper under the load"}},
                       {"rule_ids": ["R-ENERGY-LOAD"]}):
            self.assertFalse(input_check.nothing_recognised({**base, **change}), change)
