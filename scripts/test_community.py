"""Tests for /community/ and /stories/: scripts/community.py (the data refresh), the shape of
data/community.json, and the page renderers in scripts/pages/community.py and scripts/pages/stories.py.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import community
from pages import common
from pages import community as community_page
from pages import stories as stories_page

ROOT = Path(__file__).resolve().parents[1]
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def user(login: str, kind: str = "User") -> dict:
    return {"login": login, "type": kind}


def pull(number: int, login: str, created: str, merged: str | None, kind: str = "User") -> dict:
    return {
        "number": number,
        "title": f"  Change   {number} ",
        "user": user(login, kind),
        "created_at": created,
        "merged_at": merged,
    }


class ContributorsTest(unittest.TestCase):
    def test_bots_are_left_out_and_the_most_commits_come_first(self) -> None:
        rows = [
            {"login": "b", "contributions": 2, "avatar_url": "https://avatars.githubusercontent.com/u/2?v=4"},
            {"login": "dependabot[bot]", "type": "Bot", "contributions": 9, "avatar_url": "x"},
            {"login": "a", "contributions": 5, "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4"},
            {"login": "c", "contributions": 2, "avatar_url": "https://avatars.githubusercontent.com/u/3?v=4"},
        ]
        people = community.contributors_from(rows)
        self.assertEqual([p["login"] for p in people], ["a", "b", "c"])
        self.assertEqual(set(people[0]), {"login", "contributions", "avatar"}, "only the public login and avatar")


class MergedTest(unittest.TestCase):
    def setUp(self) -> None:
        self.pulls = [
            pull(1, "ann", "2026-10-01T10:00:00Z", "2026-10-01T11:00:00Z"),
            pull(2, "TanbirRamim", "2026-10-02T10:00:00Z", "2026-10-02T10:05:00Z"),
            pull(3, "github-actions[bot]", "2026-10-03T10:00:00Z", "2026-10-03T10:01:00Z", "Bot"),
            pull(4, "ben", "2026-10-30T10:00:00Z", None),
            pull(5, "ben", "2026-11-03T00:00:00Z", "2026-11-05T00:00:00Z"),
            pull(6, "ann", "2026-12-01T00:00:00Z", "2026-12-01T03:00:00Z"),
        ]

    def test_only_merged_pull_requests_from_outside_the_project_count(self) -> None:
        merged = community.outside_merged(self.pulls)
        self.assertEqual([p["number"] for p in merged], [6, 5, 1], "newest merge first")
        self.assertEqual(merged[0]["title"], "Change 6", "titles are tidied")

    def test_stats_are_computed_from_the_merged_pull_requests(self) -> None:
        stats = community.stats_from(community.outside_merged(self.pulls), "2026-12-26")
        self.assertEqual(stats["outside_merged_prs"], 3)
        self.assertEqual(stats["outside_contributors"], 2)
        self.assertEqual(stats["median_merge_minutes"], 180)  # 1 h, 3 h, 48 h
        self.assertEqual(stats["share_merged_within_24h"], round(2 / 3, 3))
        self.assertEqual(stats["first_merge"], "2026-10-01")
        self.assertEqual(stats["outside_merged_prs_per_month"], {"2026-10": 1, "2026-11": 1, "2026-12": 1})
        # ann's second pull request is not a new contributor.
        self.assertEqual(stats["new_outside_contributors_per_month"], {"2026-10": 1, "2026-11": 1, "2026-12": 0})

    def test_months_run_without_gaps_up_to_the_check_day(self) -> None:
        self.assertEqual(
            community.months_between("2026-11-20", "2027-02-01"), ["2026-11", "2026-12", "2027-01", "2027-02"]
        )

    def test_percentile_interpolates_like_numpy(self) -> None:
        self.assertEqual(community.percentile([1, 2, 3, 4], 0.75), 3.25)
        self.assertEqual(community.percentile([], 0.5), 0.0)

    def test_no_merges_gives_zero_counts(self) -> None:
        self.assertEqual(community.stats_from([], "2026-12-26")["outside_merged_prs"], 0)


class GoodFirstIssuesTest(unittest.TestCase):
    def test_pull_requests_are_dropped_and_free_issues_come_first(self) -> None:
        issues = [
            {"number": 1, "title": "Old free", "labels": [], "created_at": "2026-12-01T00:00:00Z"},
            {"number": 2, "title": "Taken", "labels": [], "assignees": [user("x")],
             "created_at": "2026-12-20T00:00:00Z"},
            {"number": 3, "title": "New free", "labels": [{"name": "good first issue"}, {"name": "website"}],
             "created_at": "2026-12-10T00:00:00Z"},
            {"number": 4, "title": "A PR", "pull_request": {}, "labels": [], "created_at": "2026-12-22T00:00:00Z"},
        ]  # fmt: skip
        out = community.good_first_from(issues)
        self.assertEqual([i["number"] for i in out], [3, 1, 2])
        self.assertEqual(out[0]["labels"], ["website"], "the good first issue label itself is not repeated")
        self.assertTrue(out[2]["claimed"])


class BuildTest(unittest.TestCase):
    def test_hand_made_parts_are_kept_and_photo_logins_must_still_be_contributors(self) -> None:
        previous = {"about": "kept", "owner": "TanbirRamim", "photo": ["ann", "gone"]}
        rows = [{"login": "ann", "contributions": 3, "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4"}]
        pulls = [pull(1, "ann", "2026-12-20T10:00:00Z", "2026-12-20T11:00:00Z")]
        data = community.build(previous, rows, pulls, [], dt.date(2026, 12, 26))
        self.assertEqual(data["about"], "kept")
        self.assertEqual(data["photo"], ["ann"])
        self.assertEqual(data["checked"], "2026-12-26")
        self.assertEqual(data["recent_merged"][0]["login"], "ann")
        self.assertNotIn("created_at", data["recent_merged"][0])

    def test_without_a_token_the_file_is_left_alone(self) -> None:
        with unittest.mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}):
            self.assertEqual(community.main([]), 0)


class CommunityFileTest(unittest.TestCase):
    """data/community.json, as committed and as the refresh rewrites it."""

    def setUp(self) -> None:
        self.data = json.loads((ROOT / "data" / "community.json").read_text(encoding="utf-8"))

    def test_top_level_shape(self) -> None:
        for key in (
            "source",
            "checked",
            "owner",
            "photo",
            "contributors",
            "stats",
            "recent_merged",
            "good_first_issues",
        ):
            self.assertIn(key, self.data)
        self.assertRegex(self.data["checked"], DAY)
        self.assertTrue(self.data["source"].startswith("https://api.github.com/repos/TanbirRamim/open-source-radar/"))

    def test_contributors_hold_only_public_login_avatar_and_count(self) -> None:
        logins = set()
        for person in self.data["contributors"]:
            self.assertEqual(set(person), {"login", "contributions", "avatar"}, person.get("login"))
            self.assertRegex(person["login"], r"^[A-Za-z0-9-]+$", "bots and odd names are left out")
            self.assertGreater(person["contributions"], 0)
            self.assertTrue(person["avatar"].startswith("https://avatars.githubusercontent.com/"))
            logins.add(person["login"])
        self.assertEqual(len(logins), len(self.data["contributors"]))
        self.assertLessEqual(set(self.data["photo"]), logins, "photo logins are contributors")

    def test_stats_add_up(self) -> None:
        stats = self.data["stats"]
        self.assertRegex(stats["as_of"], DAY)
        self.assertEqual(sum(stats["outside_merged_prs_per_month"].values()), stats["outside_merged_prs"])
        self.assertEqual(sum(stats["new_outside_contributors_per_month"].values()), stats["outside_contributors"])
        self.assertLessEqual(stats["outside_contributors"], stats["outside_merged_prs"])
        self.assertTrue(0 <= stats["share_merged_within_24h"] <= 1)
        self.assertGreaterEqual(stats["p90_merge_hours"], stats["p75_merge_hours"])
        self.assertGreaterEqual(stats["p75_merge_hours"] * 60, stats["median_merge_minutes"])
        months = list(stats["outside_merged_prs_per_month"])
        self.assertEqual(months, sorted(months))

    def test_recent_merges_and_issues_have_the_fields_the_page_uses(self) -> None:
        merged = self.data["recent_merged"]
        self.assertEqual([p["merged_at"] for p in merged], sorted((p["merged_at"] for p in merged), reverse=True))
        for item in merged:
            self.assertEqual(set(item), {"number", "title", "login", "merged_at"})
            self.assertRegex(item["merged_at"], STAMP)
            self.assertNotEqual(item["login"], self.data["owner"])
        for issue in self.data["good_first_issues"]:
            self.assertEqual(set(issue), {"number", "title", "labels", "claimed", "created_at"})
            self.assertIsInstance(issue["claimed"], bool)


def context(root: Path) -> common.Context:
    return common.Context(root=root, generated_at="2026-12-26T05:17:00Z")


class StoriesPageTest(unittest.TestCase):
    def test_regions_and_paths_come_from_the_story(self) -> None:
        story = {"region": "Latin America / Europe", "tags": ["gsoc", "first-bug", "rust"]}
        self.assertEqual(stories_page.regions_of(story), ["Latin America", "Europe"])
        self.assertEqual(stories_page.paths_of(story), ["gsoc", "first-pr"])
        # Mentoring in GSoC is not how someone got in, so a mentor isn't under the GSoC filter.
        self.assertEqual(stories_page.paths_of({"tags": ["gsoc-mentor"]}), [])
        self.assertEqual(stories_page.regions_of({"region": None}), [])

    def test_long_or_unattributed_quotes_are_not_shown(self) -> None:
        self.assertEqual(
            stories_page.quote_of({"quote": "Short and true.", "quote_attribution": "A"}), "Short and true."
        )
        self.assertIsNone(stories_page.quote_of({"quote": " ".join(["word"] * 15), "quote_attribution": "A"}))
        self.assertIsNone(stories_page.quote_of({"quote": "No name", "quote_attribution": ""}))

    def test_every_story_is_on_the_page_with_its_source(self) -> None:
        stories = json.loads((ROOT / "data" / "stories.json").read_text(encoding="utf-8"))["stories"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "stories.json").write_text(json.dumps({"checked": "2026-12-26", "stories": stories}))
            self.assertTrue(stories_page.render(context(root)))
            page = (root / "site" / "stories" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count('class="st-story"'), len(stories))
        for story in stories:
            self.assertIn(common.esc(story["story_url"]), page)
        self.assertIn("share-your-story.yml", page)
        self.assertIn("26 Dec 2026", page)

    def test_no_stories_means_no_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(stories_page.render(context(Path(tmp))))


class CommunityPageTest(unittest.TestCase):
    def render(self, data: dict) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "community.json").write_text(json.dumps(data))
            self.assertTrue(community_page.render(context(root)))
            return (root / "site" / "community" / "index.html").read_text(encoding="utf-8")

    def test_the_committed_data_renders_every_section(self) -> None:
        data = json.loads((ROOT / "data" / "community.json").read_text(encoding="utf-8"))
        page = self.render(data)
        self.assertEqual(page.count('<li><a href="https://github.com/'), len(data["contributors"]), "the full wall")
        for anchor in ('id="cm-figures-title"', 'id="cm-merged-title"', 'id="cm-wall-title"', 'id="contribute"',
                       'id="maintainers"', 'href="../welcoming/"', 'href="../badge/"'):  # fmt: skip
            self.assertIn(anchor, page)

    def test_a_quiet_week_shows_the_latest_merges_instead_of_an_empty_list(self) -> None:
        data = {
            "checked": "2026-12-26",
            "owner": "o",
            "contributors": [{"login": "ann", "contributions": 1, "avatar": "https://avatars.githubusercontent.com/u/1?v=4"}],
            "recent_merged": [{"number": 7, "title": "Old fix", "login": "ann", "merged_at": "2026-11-01T00:00:00Z"}],
            "good_first_issues": [{"number": 9, "title": "Taken", "labels": [], "claimed": True,
                                   "created_at": "2026-12-01T00:00:00Z"}],
        }  # fmt: skip
        page = self.render(data)
        self.assertIn("Merged lately.", page)
        self.assertIn("Old fix", page)
        self.assertIn("Every good first issue is taken right now", page)
        self.assertNotIn("cm-figures-title", page, "no figures without merged pull requests")

    def test_partial_month_is_only_the_current_unfinished_one(self) -> None:
        self.assertTrue(community_page.is_partial("2026-12", "2026-12-26"))
        self.assertFalse(community_page.is_partial("2026-12", "2026-12-31"))
        self.assertFalse(community_page.is_partial("2026-11", "2026-12-26"))


if __name__ == "__main__":
    unittest.main()
