import datetime as dt
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import weekly_digest as wd

TODAY = dt.date(2026, 11, 2)


def issue(repo, number, created="2026-10-30", level="beginner", comments=0, closed_pr=False):
    return {
        "repo": repo,
        "number": number,
        "title": f"Fix the parser bug {number}",
        "url": f"https://github.com/{repo}/issues/{number}",
        "created": created,
        "level": level,
        "comments": comments,
        "closed_pr": closed_pr,
    }


def repo(stars, merge_rate=0.5):
    return {"stars": stars, "language": "Python", "external_prs": {"merge_rate": merge_rate}}


class WeeklyDigestTests(unittest.TestCase):
    def payload(self, issues, repos):
        return {"generated_at": "2026-11-02T05:17:00+00:00", "issues": issues, "repositories": repos}

    def test_picks_fresh_quiet_beginner_issues_one_per_project_by_stars(self):
        payload = self.payload(
            [
                issue("a/small", 1),
                issue("b/big", 2),
                issue("b/big", 3),
                issue("c/old", 4, created="2026-10-01"),
                issue("d/busy", 5, comments=5),
                issue("e/help", 6, level="help-wanted"),
                issue("f/retried", 7, closed_pr=True),
            ],
            {
                "a/small": repo(10),
                "b/big": repo(1000),
                "c/old": repo(500),
                "d/busy": repo(500),
                "e/help": repo(500),
                "f/retried": repo(500),
            },
        )
        self.assertEqual([i["number"] for i in wd.pick(payload, TODAY)], [3, 1])

    def test_skips_projects_that_rarely_merge_outside_prs(self):
        payload = self.payload(
            [issue("a/closed", 1), issue("b/unknown", 2)],
            {"a/closed": repo(10, merge_rate=0.05), "b/unknown": {"stars": 5, "language": None, "external_prs": None}},
        )
        self.assertEqual([i["number"] for i in wd.pick(payload, TODAY)], [2])

    def test_picks_the_newest_eligible_issue_for_each_project(self):
        payload = self.payload(
            [
                issue("a/large", 1, created="2026-10-27"),
                issue("a/large", 2, created="2026-10-31"),
                issue("a/large", 3, created="2026-11-01", closed_pr=True),
                issue("b/small", 4, created="2026-11-01"),
            ],
            {"a/large": repo(1000), "b/small": repo(10)},
        )

        self.assertEqual([item["number"] for item in wd.pick(payload, TODAY)], [2, 4])

    def test_same_day_issues_prefer_the_later_number(self):
        payload = self.payload(
            [issue("a/large", 7, created="2026-10-31"), issue("a/large", 9, created="2026-10-31")],
            {"a/large": repo(1000)},
        )
        self.assertEqual([item["number"] for item in wd.pick(payload, TODAY)], [9])

    def test_caps_the_number_of_picks(self):
        repos = {f"o/r{n}": repo(n) for n in range(20)}
        payload = self.payload([issue(f"o/r{n}", n) for n in range(20)], repos)
        self.assertEqual(len(wd.pick(payload, TODAY)), wd.PICKS)

    def test_readable_title_checks_length_after_removing_tags(self):
        self.assertFalse(wd.readable_title("[good first issue] [help]"))
        self.assertFalse(wd.readable_title("Fix typo"))
        self.assertTrue(wd.readable_title("Add a dark mode toggle"))
        self.assertTrue(wd.readable_title("[docs] Read the FAQ"))
        self.assertFalse(wd.readable_title("[docs] See the FAQ"))

    def test_tags_in_the_middle_do_not_pad_the_length(self):
        self.assertFalse(wd.readable_title("Fix [a] [b] [c] [d] typo"))
        self.assertTrue(wd.readable_title("Fix [ui] the login typo"))

    def test_skips_template_and_bot_titles(self):
        self.assertFalse(wd.readable_title("[ACTION]"))
        self.assertFalse(wd.readable_title("Link Checker Report"))
        self.assertTrue(wd.readable_title("[docs] Fix the install command on Windows"))

    def test_brackets_in_titles_are_escaped(self):
        self.assertEqual(wd.escape("[bug] x"), "\\[bug\\] x")

    def test_trailing_backslash_in_title_is_escaped_in_the_link(self):
        raw_title = "Crash in [path] C:" + chr(92)
        item = issue("b/big", 2)
        item["title"] = raw_title
        payload = self.payload([item], {"b/big": repo(1234)})
        _, body = wd.render(wd.pick(payload, TODAY), payload, TODAY)
        expected_label = r"Crash in \[path\] C:" + chr(92) * 2
        self.assertIn(f"[{expected_label}](https://github.com/b/big/issues/2)", body)

    def test_backticks_in_titles_are_escaped(self):
        self.assertEqual(wd.escape("Support `--flag] x"), r"Support \`--flag\] x")

    def test_angle_brackets_in_titles_are_escaped(self):
        self.assertEqual(wd.escape("Support <details> tags"), r"Support \<details> tags")
        item = issue("b/big", 2)
        item["title"] = "Handle `foo](bar` in config"
        payload = self.payload([item], {"b/big": repo(1234)})
        _, body = wd.render(wd.pick(payload, TODAY), payload, TODAY)
        self.assertIn(r"[Handle \`foo\](bar\` in config](https://github.com/b/big/issues/2)", body)

    def test_long_titles_are_cut_at_a_word_boundary(self):
        title = (
            "daily.php refresh_alert_rules wipes the query of alert rules with an empty builder "
            "(since #18542) - rules silently stop"
        )
        short = wd.shorten(title)
        self.assertLessEqual(len(short), wd.MAX_TITLE)
        self.assertTrue(short.endswith("builder…"), short)
        self.assertTrue(title.startswith(short[:-1]))
        self.assertEqual(wd.shorten("Add ASCII FBX detection"), "Add ASCII FBX detection")
        self.assertEqual(wd.shorten("x" * 120), "x" * 89 + "…")

    def test_render(self):
        payload = self.payload([issue("b/big", 2)], {"b/big": repo(1234)})
        title, body = wd.render(wd.pick(payload, TODAY), payload, TODAY)
        self.assertEqual(title, "Fresh beginner issues, week of 2026-11-02")
        line = "- [Fix the parser bug 2](https://github.com/b/big/issues/2) in **b/big** (Python, 1,234 stars)"
        self.assertIn(line, body)

    def test_render_shortens_long_titles(self):
        payload = self.payload([issue("b/big", 2)], {"b/big": repo(1234)})
        payload["issues"][0]["title"] = "word " * 40
        _, body = wd.render(wd.pick(payload, TODAY), payload, TODAY)
        self.assertIn("- [" + ("word " * 17).strip() + "…](", body)

    def test_accepts_issue_with_max_comments(self):
        payload = self.payload(
            [issue("a/at_limit", 1, comments=wd.MAX_COMMENTS), issue("b/over", 2, comments=wd.MAX_COMMENTS + 1)],
            {"a/at_limit": repo(100), "b/over": repo(100)},
        )
        self.assertEqual([item["number"] for item in wd.pick(payload, TODAY)], [1])

    def test_window_includes_the_cutoff_day(self):
        cutoff = TODAY - dt.timedelta(days=7)
        payload = self.payload(
            [
                issue("a/edge", 1, created=cutoff.isoformat()),
                issue("b/stale", 2, created=(cutoff - dt.timedelta(days=1)).isoformat()),
            ],
            {"a/edge": repo(100), "b/stale": repo(100)},
        )
        self.assertEqual([item["number"] for item in wd.pick(payload, TODAY)], [1])

    def test_accepts_project_at_min_merge_rate(self):
        self.assertTrue(wd.merges_outside_prs(repo(10, merge_rate=wd.MIN_MERGE_RATE)))
        self.assertFalse(wd.merges_outside_prs(repo(10, merge_rate=wd.MIN_MERGE_RATE - 0.01)))

    def test_main_no_fresh_issues(self):
        payload = self.payload([], {})

        with tempfile.TemporaryDirectory() as temp_dir:
            issues_path = Path(temp_dir) / "issues.json"
            issues_path.write_text(json.dumps(payload), encoding="utf-8")

            output = StringIO()

            with (
                patch.object(wd.radar, "ISSUES_PATH", issues_path),
                patch.object(wd, "GitHub") as github,
                redirect_stdout(output),
            ):
                result = wd.main([])

        self.assertEqual(result, 0)
        github.assert_not_called()
        self.assertIn(
            "no fresh beginner issues this week, nothing posted",
            output.getvalue(),
        )

    def test_main_dry_run(self):
        today = dt.date.today()

        payload = self.payload(
            [issue("a/project", 1, created=today.isoformat())],
            {"a/project": repo(100)},
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            issues_path = Path(temp_dir) / "issues.json"
            issues_path.write_text(json.dumps(payload), encoding="utf-8")

            output = StringIO()

            with (
                patch.object(wd.radar, "ISSUES_PATH", issues_path),
                patch.object(wd, "GitHub") as github,
                redirect_stdout(output),
            ):
                result = wd.main(["--dry-run"])

        self.assertEqual(result, 0)
        github.assert_not_called()
        self.assertTrue(output.getvalue().startswith("Fresh beginner issues"))
        self.assertIn("https://github.com/a/project/issues/1", output.getvalue())


if __name__ == "__main__":
    unittest.main()
