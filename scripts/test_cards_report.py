"""Tests for the daily free-issue snapshot, the project README cards and the yearly report."""

import datetime as dt
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import chrome
import radar
from pages import projects, report

CONFIG = {"issues": {"updated_within_days": 180}}


def issue(repo, number, updated="2026-12-20", level="beginner"):
    return {
        "repo": repo,
        "number": number,
        "level": level,
        "updated": updated,
        "url": f"https://github.com/{repo}/issues/{number}",
    }


def payload(when, issues, repos=("a/one", "b/two")):
    return {"generated_at": when, "issues": issues, "repositories": {name: {} for name in repos}}


class DailySnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def day(self, name):
        return json.loads((self.root / radar.DAILY_DIR / f"{name}.json").read_text())

    def test_first_scan_starts_the_measurement_without_counting(self):
        path = radar.record_daily_snapshot(payload("2026-12-26T06:00:00+00:00", [issue("a/one", 1)]), CONFIG, self.root)
        self.assertEqual(path.name, "2026-12-26.json")
        record = self.day("2026-12-26")
        self.assertTrue(record["first_day"])
        self.assertEqual((record["scans"], record["free"], record["became_free"], record["left"]), (1, 1, 0, 0))
        state = json.loads((self.root / radar.FREE_STATE_PATH).read_text())
        self.assertEqual(state["issues"]["a/one#1"][0], None)

    def test_counts_issues_that_turn_up_and_leave(self):
        first = payload(
            "2026-12-26T06:00:00+00:00", [issue("a/one", 1), issue("a/one", 2), issue("b/two", 3, "2026-06-01")]
        )
        radar.record_daily_snapshot(first, CONFIG, self.root)
        second = payload(
            "2026-12-26T18:00:00+00:00",
            [issue("a/one", 2), issue("a/one", 4), issue("c/new", 5)],
            ("a/one", "b/two", "c/new"),
        )
        radar.record_daily_snapshot(second, CONFIG, self.root)
        record = self.day("2026-12-26")
        self.assertEqual(record["scans"], 2)
        self.assertEqual(record["became_free"], 1)  # a/one#4
        self.assertEqual(record["project_added"], 1)  # c/new#5, a project Radar did not scan before
        self.assertEqual(record["left"], 1)  # a/one#1
        self.assertEqual(record["left_unknown_start"], 1)  # it was already free when recording started
        self.assertEqual(record["aged_out"], 1)  # b/two#3, untouched for six months
        third = payload("2026-12-27T06:00:00+00:00", [issue("c/new", 5)], ("a/one", "c/new"))
        radar.record_daily_snapshot(third, CONFIG, self.root)
        record = self.day("2026-12-27")
        self.assertFalse(record.get("first_day"))
        self.assertEqual(record["left"], 2)  # a/one#2 (start unknown) and a/one#4 (seen turning up)
        self.assertEqual(record["left_hours"], [12])
        self.assertEqual(record["left_unknown_start"], 1)

    def test_the_same_scan_is_counted_once(self):
        data = payload("2026-12-26T06:00:00+00:00", [issue("a/one", 1)])
        radar.record_daily_snapshot(data, CONFIG, self.root)
        self.assertIsNone(radar.record_daily_snapshot(data, CONFIG, self.root))
        self.assertEqual(self.day("2026-12-26")["scans"], 1)

    def test_project_that_leaves_radar_is_counted_apart(self):
        radar.record_daily_snapshot(payload("2026-12-26T06:00:00+00:00", [issue("b/two", 3)]), CONFIG, self.root)
        radar.record_daily_snapshot(payload("2026-12-26T18:00:00+00:00", [], ("a/one",)), CONFIG, self.root)
        record = self.day("2026-12-26")
        self.assertEqual((record["project_dropped"], record["left"]), (1, 0))

    def test_bad_payload_writes_nothing(self):
        self.assertIsNone(radar.record_daily_snapshot(None, CONFIG, self.root))
        self.assertIsNone(radar.record_daily_snapshot({"issues": []}, CONFIG, self.root))
        self.assertFalse((self.root / radar.SNAPSHOT_DIR).exists())


class CardTest(unittest.TestCase):
    CHECKED = dt.date(2026, 12, 25)

    def parse(self, svg):
        return ET.fromstring(svg)

    def test_card_shows_the_numbers_it_was_given(self):
        repo = {"external_prs": {"merged_in_window": 12, "median_time_to_merge_hours": 30.0}, "welcome": {"score": 63}}
        svg = projects.card_svg("lobsters/lobsters", repo, 13, self.CHECKED)
        root = self.parse(svg)
        text = " ".join(t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text"))
        for part in ("lobsters/lobsters", "13", "30 h", "63/100", "checked 25 Dec 2026", "Open Source Radar"):
            self.assertIn(part, text)
        self.assertEqual(root.get("role"), "img")
        self.assertIn("prefers-color-scheme:dark", svg)
        self.assertNotIn("<script", svg)

    def test_card_without_merges_or_listing_says_so(self):
        svg = projects.card_svg("a/b", {"external_prs": {"merged_in_window": 0}}, 1, self.CHECKED)
        self.assertIn("outside PRs merged", svg)
        self.assertIn(">beginner issue<", svg)
        self.assertNotIn("welcoming", svg)
        gone = projects.card_svg("a/b", None, 0, self.CHECKED)
        self.assertIn("No open beginner issues on Radar right now.", gone)

    def test_merge_short(self):
        self.assertEqual(projects.merge_short(0.4), "under 1 h")
        self.assertEqual(projects.merge_short(30), "30 h")
        self.assertEqual(projects.merge_short(24 * 15), "15 days")

    def test_paths_are_lowercase_and_safe(self):
        self.assertEqual(projects.page_slug("Lobsters/Lobsters"), "p/lobsters/lobsters")
        self.assertEqual(projects.card_file("Lobsters/Lobsters"), "cards/lobsters/lobsters.svg")
        self.assertIsNone(projects.folder("../etc"))


class ReportTest(unittest.TestCase):
    def test_pct_and_csv(self):
        self.assertEqual(report.pct(1, 3), 33)
        self.assertEqual(report.pct(1, 0), 0)
        self.assertEqual(report.csv_text(["a", "b"], [["x, y", 2]]), 'a,b\n"x, y",2\n')

    def test_chart_draws_one_row_per_value(self):
        svg = "\n".join(
            report.bar_chart("age", "Ages", [("Under a month", 3, "3", "3 issues"), ("Older", 6, "6", "6 issues")])
        )
        self.assertEqual(svg.count('class="rp-bar'), 2)
        self.assertRegex(svg, r'width="100(\.0)?%"')
        self.assertIn("<title>", svg)

    def test_edition_renders_only_in_its_year_or_when_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertTrue(report.will_render(root, dt.date(2026, 12, 26)))
            self.assertFalse(report.will_render(root, dt.date(2027, 1, 2)))
            (root / "data" / "reports").mkdir(parents=True)
            (root / "data" / "reports" / "2026.json").write_text("{}")
            self.assertTrue(report.will_render(root, dt.date(2027, 1, 2)))
            self.assertFalse(report.will_render(root, dt.date(2025, 6, 1)))

    def test_method_words_come_from_the_scan_rules(self):
        self.assertEqual(report.span_words(180), "six months")
        self.assertEqual(report.span_words(60), "two months")
        self.assertEqual(report.span_words(21), "three weeks")
        self.assertEqual(report.span_words(7), "a week")
        self.assertEqual(report.span_words(10), "10 days")
        ctx = type("Ctx", (), {"config": {"issues": {"claim_within_days": 14}}})()
        self.assertEqual(report.rule_days(ctx, {}, "claim_within_days", "issues", 21), 14)
        kept = {"rules_used": {"claim_within_days": 28}}
        self.assertEqual(report.rule_days(ctx, kept, "claim_within_days", "issues", 21), 28)
        self.assertEqual(report.rule_days(ctx, {}, "refresh_days", "policy", 7), 7)


class FooterTest(unittest.TestCase):
    def test_footer_links_the_yearly_report_not_the_broken_link_form(self):
        around = next(ids for key, _, ids in chrome.FOOTER_GROUPS if key == "footer.groupAround")
        self.assertIn("year-report", around)
        self.assertNotIn("report", around)
        self.assertEqual(chrome.DEST["year-report"].href, f"{report.SLUG}/")
        self.assertIn("issues/new", chrome.DEST["report"].href)


if __name__ == "__main__":
    unittest.main()
