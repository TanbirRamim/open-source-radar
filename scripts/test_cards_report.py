"""Tests for the daily free-issue snapshot, the project README cards and the yearly report."""

import ast
import datetime as dt
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import chrome
import radar
from pages import common, projects, report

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

    def test_project_that_comes_back_has_unknown_start(self):
        radar.record_daily_snapshot(
            payload("2026-12-26T06:00:00+00:00", [issue("a/one", 1)], ("a/one",)), CONFIG, self.root
        )
        back = payload("2026-12-26T18:00:00+00:00", [issue("a/one", 1), issue("b/two", 3)], ("a/one", "b/two"))
        radar.record_daily_snapshot(back, CONFIG, self.root)
        state = json.loads((self.root / radar.FREE_STATE_PATH).read_text())
        self.assertIsNone(state["issues"]["b/two#3"][0])
        radar.record_daily_snapshot(payload("2026-12-27T06:00:00+00:00", [issue("a/one", 1)]), CONFIG, self.root)
        record = self.day("2026-12-27")
        self.assertEqual((record["left"], record["left_hours"], record["left_unknown_start"]), (1, [], 1))

    def test_broken_snapshot_files_never_stop_the_refresh(self):
        issues_path = self.root / "issues.json"
        issues_path.write_text(json.dumps(payload("2026-12-26T06:00:00+00:00", [issue("a/one", 1)])))
        state = self.root / radar.FREE_STATE_PATH
        state.parent.mkdir(parents=True)
        state.write_text('{\n"scan": ')
        day = self.root / radar.DAILY_DIR / "2026-12-26.json"
        day.parent.mkdir(parents=True)
        day.write_text('{"day": "2026-12-26", "scans": "x", "left_hours": 3}')
        path = radar.safe_daily_snapshot(CONFIG, issues_path, self.root)
        self.assertEqual(path, day)
        self.assertEqual(self.day("2026-12-26")["scans"], 1)
        # Even an error the snapshot doesn't expect only skips it.
        issues_path.write_text("[1, 2")
        self.assertIsNone(radar.safe_daily_snapshot(CONFIG, issues_path, self.root))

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
        for part in ("lobsters/lobsters", "13", "30 h", "63 of 100", "checked 25 Dec 2026", "Open Source Radar"):
            self.assertIn(part, text)
        self.assertEqual(root.get("role"), "img")
        self.assertIn("prefers-color-scheme:dark", svg)
        self.assertNotIn("<script", svg)

    def test_card_without_merges_shows_no_zero(self):
        repo = {
            "external_prs": {"created_in_window": 8, "merged_in_window": 0, "outside_openers": 6},
            "committed": "2026-12-17",
            "pushed": "2026-12-18",
        }
        svg = projects.card_svg("a/b", repo, 1, self.CHECKED)
        self.assertNotIn("outside PRs merged", svg)
        self.assertNotIn(">0<", svg)
        self.assertIn(">17 Dec<", svg)
        self.assertIn(">last commit<", svg)
        self.assertIn(">beginner issue<", svg)
        self.assertNotIn("welcoming", svg)
        # The screen reader text still says what is missing.
        self.assertIn("no outside pull requests merged in 90 days", svg)
        # Older figures don't say how many people tried, so the card doesn't either.
        older = {**repo, "external_prs": {"rules": 2, "created_in_window": 8, "merged_in_window": 0}}
        self.assertNotIn("outside", projects.card_svg("a/b", older, 1, self.CHECKED))
        with_help = projects.card_svg("a/b", repo, 1, self.CHECKED, help_wanted=3)
        self.assertIn(">help wanted issues<", with_help)
        self.assertNotIn("last commit", with_help)
        pushed_only = projects.card_svg("a/b", {"pushed": "2026-12-18"}, 2, self.CHECKED)
        self.assertIn(">last push<", pushed_only)

    def test_card_for_a_project_that_left_says_so(self):
        gone = projects.card_svg("a/b", None, 0, self.CHECKED)
        self.assertIn("No open beginner issues on Radar right now.", gone)

    def test_merge_short(self):
        self.assertEqual(projects.merge_short(0.4), "under 1 h")
        self.assertEqual(projects.merge_short(30), "30 h")
        self.assertEqual(projects.merge_short(24 * 15), "15 days")

    def test_language_ids_differ_for_c_cpp_and_csharp(self):
        ids = [projects.slugify(name) for name in ("C", "C++", "C#", "F#", "Objective-C", "")]
        self.assertEqual(ids, ["lang-c", "lang-cpp", "lang-csharp", "lang-fsharp", "lang-objective-c", "lang-other"])

    def test_issue_row_never_starts_a_line_with_a_dot(self):
        row = projects._issue_row(
            {"url": "https://github.com/a/b/issues/7", "number": 7, "title": "Fix it", "created": "2026-12-01"},
            dt.date(2026, 12, 25),
        )
        self.assertIn("<span>#7&nbsp;·</span>", row)
        self.assertNotIn("> ·", row)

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

    def test_headline_words(self):
        self.assertEqual(report.age_span(547), "about 18 months")
        self.assertEqual(report.age_span(40), "40 days")
        self.assertEqual(report.age_span(900), "about 2 years")
        self.assertEqual(report.number_word(2), "two")
        self.assertEqual(report.number_word(12), "12")

    def test_broken_daily_files_never_stop_the_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            daily = root / "data" / "snapshots" / "daily"
            daily.mkdir(parents=True)
            (daily / "2026-12-26.json").write_text(
                json.dumps({"day": "2026-12-26", "became_free": "many", "left": 2, "left_hours": [5, "x", -1, True]})
            )
            (daily / "2026-13-45.json").write_text(json.dumps({"day": "2026-13-45", "left": 9}))
            (daily / "2026-12-27.json").write_text("{")
            ctx = common.Context(
                root=root,
                generated_at="2026-12-27T12:00:00Z",
                repositories={"a/one": {"language": "Python"}},
                issues=[{**issue("a/one", 1), "created": "2026-12-20"}],
            )
            days = report.daily_snapshots(ctx)
            self.assertEqual([d["day"] for d in days], ["2026-12-26"])
            self.assertEqual(report.count(days[0]["became_free"]), 0)
            self.assertEqual(report.count(days[0]["left"]), 2)
            totals = report.compute(ctx)["daily"]
            self.assertEqual((totals["measured"], totals["median_hours"]), (1, 5))

    def test_month_table_ends_with_this_report(self):
        data = {
            "generated_at": "2026-12-25T22:54:00Z",
            "issues": 2018,
            "projects": 890,
            "median_age_days": 547,
            "opened_last_30_days": 295,
            "replied": 515,
            "months": [
                {
                    "month": "2026-11",
                    "beginner_issues": 900,
                    "projects": 400,
                    "median_age_days": 500,
                    "opened_last_30_days": 100,
                    "maintainer_replied_pct": 30,
                },
                {
                    "month": "2026-12",
                    "beginner_issues": 1184,
                    "projects": 513,
                    "median_age_days": 520,
                    "opened_last_30_days": 200,
                    "maintainer_replied_pct": 32,
                },
            ],
        }
        html, csv = report.months_section(data)
        page = "\n".join(html)
        self.assertIn("These are the two it kept", page)
        self.assertIn("25 Dec 2026 (this report)", page)
        self.assertTrue(csv.rstrip().endswith("25 Dec 2026 (this report),2018,890,547,295,26"))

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


class ComprehensionShadowTest(unittest.TestCase):
    def test_no_comprehension_reuses_a_module_function_name_it_also_calls(self):
        # CPython 3.12.0 to 3.12.3 (Ubuntu 24.04's python3) raise UnboundLocalError when a comprehension
        # in a function uses a module-level function's name as its loop variable and the function calls
        # that helper too (python/cpython#118513). report.compute hit it with count, see #1116.
        found = []
        for path in sorted(Path(__file__).parent.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
            for function in ast.walk(tree):
                if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                targets, calls = set(), set()
                for node in ast.walk(function):
                    if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                        for generator in node.generators:
                            targets |= {n.id for n in ast.walk(generator.target) if isinstance(n, ast.Name)}
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                        calls.add(node.func.id)
                for name in sorted(targets & calls & names):
                    found.append(f"{path.name}:{function.name}:{name}")
        self.assertEqual(found, [])
