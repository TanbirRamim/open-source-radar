"""Tests for what pages say about a project's pull requests: python -m unittest discover scripts

The figures in the fixtures are the ones GitHub gave on 1 January 2027 for the projects named in the
comments. No page, card or description may state a merge rate, a median or "none merged" from a read
that did not cover the whole 90 days.
"""

import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import radar
import weekly_digest
from pages import common, home, projects
from test_headline import fixture as small_dataset

GENERATED_AT = "2027-01-01T06:00:00+00:00"
TODAY = dt.date(2027, 1, 1)


def stats(**overrides):
    """A project read in full: 79 opened, 21 merged from 15 people, median 80.1 h (PrismLauncher)."""
    base = {
        "rules": radar.OUTSIDE_PR_RULES,
        "capped": False,
        "created_in_window": 79,
        "merged_in_window": 21,
        "outside_openers": 40,
        "outside_authors": 15,
        "returning_authors": 2,
        "open_in_window": 16,
        "merge_rate": 0.2658,
        "median_time_to_merge_hours": 80.1,
        "typical_merge_hours": 80.1,
    }
    base.update(overrides)
    return base


# astral-sh/uv: 1,697 pull requests in 90 days. None of the 39 outside ones among the newest 100 was merged yet.
BUSY_NONE = stats(
    capped=True,
    read=100,
    total=1697,
    created_in_window=39,
    merged_in_window=0,
    outside_authors=0,
    returning_authors=0,
    open_in_window=27,
    merge_rate=0.0,
    median_time_to_merge_hours=None,
    typical_merge_hours=None,
)
# pygments/pygments: 513 in 90 days, 40 merged among the newest 100 with a median of 2.6 h.
BUSY_SOME = stats(
    capped=True,
    read=100,
    total=513,
    created_in_window=100,
    merged_in_window=40,
    outside_authors=17,
    returning_authors=9,
    open_in_window=54,
    merge_rate=0.4,
    median_time_to_merge_hours=2.6,
    typical_merge_hours=4.1,
)
# golang/go: changes land through Gerrit and a bot closes the pull request.
GERRIT = stats(
    capped=True,
    read=100,
    total=727,
    created_in_window=99,
    merged_in_window=0,
    outside_authors=0,
    returning_authors=0,
    open_in_window=75,
    merge_rate=0.0,
    median_time_to_merge_hours=None,
    typical_merge_hours=None,
    lands_elsewhere={"closed": 24, "merged": 0},
)
# sawhorse3d/sawhorse: all 77 outside pull requests of the 90 days were read. 76 were closed by a commit
# on main ("on main now as one commit, with you as co-author") and none was merged with the button.
MIRROR = stats(
    created_in_window=77,
    merged_in_window=0,
    outside_authors=0,
    returning_authors=0,
    open_in_window=1,
    merge_rate=0.0,
    median_time_to_merge_hours=None,
    typical_merge_hours=None,
    lands_elsewhere={"closed": 76, "merged": 0},
)
# jenkins-x/jx: 21 of 22 merged in a median of 0.1 h, every one of them from the same account.
ONE_REGULAR = stats(
    created_in_window=22,
    merged_in_window=21,
    outside_openers=2,
    outside_authors=1,
    returning_authors=1,
    open_in_window=0,
    merge_rate=0.9545,
    median_time_to_merge_hours=0.1,
    typical_merge_hours=None,
)
# Data from before Radar stored how much it read: a first page of 100 and nothing else.
OLD_CAPPED = {key: value for key, value in BUSY_NONE.items() if key not in ("read", "total")}


def repo(external_prs, **overrides):
    base = {
        "url": "https://github.com/owner/repo",
        "description": "A project",
        "stars": 11500,
        "language": "C++",
        "pushed": "2026-12-30",
        "committed": "2026-12-30",
        "contributing": "CONTRIBUTING.md",
        "guide": "https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md",
        "policy": {"ai": "none", "ai_file": None, "cla": False, "dco": False},
        "external_prs": external_prs,
    }
    base.update(overrides)
    return base


def listed(name, number=1, **extra):
    return {
        "repo": name,
        "number": number,
        "title": f"Fix the parser bug {number}",
        "url": f"https://github.com/{name}/issues/{number}",
        "level": "beginner",
        "labels": ["good first issue"],
        "comments": 0,
        "created": "2026-12-28",
        "updated": "2026-12-30",
        "closed_pr": False,
        "maintainer_replied": True,
        **extra,
    }


# Projects Radar has no merge figures for: read in part, or landing changes without the merge button.
UNMEASURED = {
    "busy and none merged yet": BUSY_NONE,
    "busy": BUSY_SOME,
    "gerrit": GERRIT,
    "closed and landed on main": MIRROR,
    "older data": OLD_CAPPED,
}
# Words a page uses to state a merge rate, a merge time or the lack of merges.
MERGE_CLAIM = re.compile(
    r"none merged|None of the|no outside pull requests merged|were merged|was merged|merged in a median|"
    r"typical wait was|get merged, it's usually|Not enough pull requests",
    re.IGNORECASE,
)


class MergeFiguresTests(unittest.TestCase):
    def test_a_full_read_gives_its_figures(self):
        full = repo(stats())
        self.assertEqual(common.merge_figures(full), full["external_prs"])
        self.assertEqual(common.merge_gap_words(full), "")

    def test_an_unmeasured_project_gives_none(self):
        for name, figures in UNMEASURED.items():
            with self.subTest(name=name):
                self.assertEqual(common.merge_figures(repo(figures)), {})
        for missing in (None, {}, {"external_prs": None}):
            with self.subTest(missing=missing):
                self.assertEqual(common.merge_figures(missing), {})
                self.assertEqual(common.merge_gap_words(missing), "")

    def test_a_busy_project_is_told_how_much_was_read(self):
        self.assertEqual(
            common.merge_gap_words(repo(BUSY_NONE)),
            "A busy project: 1,697 pull requests in the last 90 days. Radar read 100 of them, so it has no merge "
            "rate or merge time for it.",
        )
        self.assertEqual(
            common.merge_gap_words(repo(BUSY_SOME)),
            "A busy project: 513 pull requests in the last 90 days. Radar read 100 of them, so it has no merge "
            "rate or merge time for it. At least 40 of them came from outside the team and got merged.",
        )

    def test_older_data_without_the_total_says_at_least(self):
        self.assertEqual(
            common.merge_gap_words(repo(OLD_CAPPED)),
            "A busy project: 100 or more pull requests in the last 90 days. Radar read 100 of them, so it has no "
            "merge rate or merge time for it.",
        )

    def test_a_project_that_lands_changes_elsewhere_is_told_what_radar_saw(self):
        self.assertEqual(
            common.merge_gap_words(repo(GERRIT)),
            "Pull requests here get closed, not merged with GitHub's button: 24 closed and 0 merged among the 100 "
            "Radar read. Projects that review changes somewhere else work this way, so Radar can't measure merges "
            "here.",
        )
        self.assertEqual(
            common.merge_gap_words(repo(MIRROR)),
            "Pull requests here get closed, not merged with GitHub's button: 76 closed and 0 merged in the last 90 "
            "days. Projects that review changes somewhere else work this way, so Radar can't measure merges here.",
        )

    def test_the_words_hold_no_verdict_on_the_project(self):
        for name, figures in UNMEASURED.items():
            with self.subTest(name=name):
                words = common.merge_gap_words(repo(figures))
                self.assertNotRegex(words, r"(?i)\bnone\b|\bnever\b|\bslow|\bstall|\bignore|\breject|%")


class CardTests(unittest.TestCase):
    def title(self, svg):
        return ET.fromstring(svg).find("{http://www.w3.org/2000/svg}title").text

    def test_a_full_read_states_the_median(self):
        svg = projects.card_svg("PrismLauncher/PrismLauncher", repo(stats()), 5, TODAY)
        self.assertIn("outside pull requests merged in a median of 3 days", self.title(svg))
        self.assertIn(">median merge time<", svg)

    def test_an_unmeasured_project_gets_no_merge_claim(self):
        for name, figures in UNMEASURED.items():
            with self.subTest(name=name):
                svg = projects.card_svg("owner/repo", repo(figures), 5, TODAY)
                self.assertEqual(
                    self.title(svg), "owner/repo on Open Source Radar: 5 open beginner issues. Checked 1 Jan 2027."
                )
                self.assertNotIn("median merge time", svg)
                self.assertNotRegex(svg, MERGE_CLAIM)

    def test_golang_go_is_not_said_to_merge_nothing(self):
        svg = projects.card_svg("golang/go", repo(GERRIT), 5, TODAY, help_wanted=40)
        self.assertNotIn("no outside pull requests merged in 90 days", svg)
        self.assertIn(">help wanted issues<", svg)

    def test_none_merged_is_said_only_from_a_full_read(self):
        none = stats(created_in_window=38, merged_in_window=0, merge_rate=0.0, typical_merge_hours=None)
        self.assertIn(
            "no outside pull requests merged in 90 days", self.title(projects.card_svg("a/b", repo(none), 1, TODAY))
        )
        # A search that failed is unknown, not zero.
        unknown = projects.card_svg("a/b", repo(None), 1, TODAY)
        self.assertNotIn("no outside pull requests merged", unknown)


class ProjectPageTests(unittest.TestCase):
    def page(self, external_prs, name="owner/repo", **overrides):
        project = repo(external_prs, **overrides)
        ctx = common.Context(
            root=Path("."),
            generated_at=GENERATED_AT,
            repositories={name: project},
            issues=[listed(name, 1), listed(name, 2)],
        )
        return projects.project_page(ctx, name, project, ctx.issues, 0, False)

    def facts(self, page):
        return page.split('<dl class="pj-facts">', 1)[1].split("</dl>", 1)[0]

    def test_a_three_page_project_shows_its_whole_window(self):
        page = self.page(stats(), name="PrismLauncher/PrismLauncher")
        facts = self.facts(page)
        self.assertIn('<dt>Median merge time</dt><dd><span class="pj-fact-value">3 days</span>', facts)
        self.assertIn(
            "For pull requests from outside the team: 21 of the 79 opened in 90 days were merged, from 15 people.",
            facts,
        )
        self.assertIn(
            "Of the 79 pull requests people outside the team opened in the last 90 days, 21 were merged. "
            "For those, the typical wait was 3 days.",
            page,
        )
        self.assertIn("It shows your free beginner issues and how fast you merge outside pull requests, and", page)

    def test_one_person_is_no_pattern(self):
        page = self.page(ONE_REGULAR)
        self.assertNotIn("merge time", self.facts(page))
        self.assertNotIn("Merged in 90 days", self.facts(page))
        self.assertNotRegex(page, MERGE_CLAIM)
        self.assertNotIn("how fast you merge", page)

    def test_one_merged_out_of_hundreds_is_said_without_a_time(self):
        # One merged out of 419, in a project that got pull requests from 300 people.
        one = stats(
            created_in_window=419,
            merged_in_window=1,
            outside_openers=300,
            outside_authors=1,
            typical_merge_hours=None,
        )
        page = self.page(one)
        self.assertIn(
            '<dt>Merged in 90 days</dt><dd><span class="pj-fact-value">1 of 419</span>'
            '<span class="pj-fact-note">Pull requests from outside the team.</span>',
            self.facts(page),
        )
        self.assertIn(
            "Of the 419 pull requests people outside the team opened in the last 90 days, 1 was merged.", page
        )
        self.assertNotIn("merge time", self.facts(page))
        self.assertNotIn("typical wait", page)
        self.assertNotIn("how fast you merge", page)
        # Older data has no author count, and then none is claimed.
        older = {key: value for key, value in stats().items() if key != "outside_authors"}
        self.assertIn("21 of the 79 opened in 90 days were merged.", self.facts(self.page(older)))

    def test_an_unmeasured_project_says_not_measured_and_why(self):
        for name, figures in UNMEASURED.items():
            with self.subTest(name=name):
                page = self.page(figures)
                facts = self.facts(page)
                self.assertIn(
                    '<dt>Median merge time</dt><dd><span class="pj-fact-value is-empty">Not measured</span>', facts
                )
                self.assertIn(
                    f'<span class="pj-fact-note">{common.esc(common.merge_gap_words(repo(figures)))}</span>', facts
                )
                # Nowhere on the page, in its description or in its data for search engines.
                self.assertNotRegex(page, MERGE_CLAIM)
                self.assertNotIn("how fast you merge", page)
                self.assertIn("It shows your free beginner issues, and it updates by itself.", page)

    def test_the_description_for_search_engines_follows_the_same_rule(self):
        bare = {"description": ""}
        self.assertIn(
            "When outside pull requests get merged, it's usually in about 3 days.",
            projects.meta_description("a/b", repo(stats(), **bare), 2),
        )
        for name, figures in UNMEASURED.items():
            with self.subTest(name=name):
                self.assertEqual(
                    projects.meta_description("a/b", repo(figures, **bare), 2),
                    "2 free beginner issues in a/b, a C++ project with 11,500 stars. Checked against "
                    "GitHub through the day by Open Source Radar.",
                )
                sentence = projects.summary_sentence("a/b", repo(figures), 2, 0, TODAY)
                self.assertTrue(sentence.endswith("that nobody had claimed."), sentence)

    def test_none_merged_from_a_full_read_still_says_so(self):
        none = stats(created_in_window=38, merged_in_window=0, merge_rate=0.0, typical_merge_hours=None)
        facts = self.facts(self.page(none))
        self.assertIn("None in 90 days", facts)
        self.assertIn("None of the 38 pull requests from outside the team in 90 days was merged.", facts)

    def test_a_team_first_project_says_so_before_the_issues_are_picked(self):
        page = self.page(stats(), name="hackforla/website", pr_access="team")
        rules = page.split('aria-label="Project rules">', 1)[1].split("</ul>", 1)[0]
        self.assertTrue(rules.startswith('<li><span class="tag">Join the team first</span></li>'), rules)
        note = (
            '<p class="note">Only this project\'s own team can open pull requests, so join the team before you pick an '
            'issue. <a href="https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md">Its contributing guide says '
            "how</a>.</p>"
        )
        self.assertIn(note, page)
        self.assertLess(page.index('<ul class="pj-issues"'), page.index(note))
        self.assertLess(page.index(note), page.index("Say you are on it"))

    def test_a_team_first_project_is_not_said_to_merge_nothing(self):
        nobody = stats(created_in_window=0, merged_in_window=0, merge_rate=None, typical_merge_hours=None)
        page = self.page(nobody, name="hackforla/website", pr_access="team")
        facts = self.facts(page)
        self.assertIn('<dt>Median merge time</dt><dd><span class="pj-fact-value is-empty">Not measured</span>', facts)
        self.assertIn(
            "Only this project&#x27;s own team can open pull requests, so there are none from outside to measure.",
            facts,
        )
        self.assertNotRegex(page, MERGE_CLAIM)
        card = projects.card_svg("hackforla/website", repo(nobody, pr_access="team"), 24, TODAY)
        self.assertNotRegex(card, MERGE_CLAIM)
        # The same figures on a project anyone can send to: nobody tried, and the page says just that.
        self.assertNotRegex(projects.card_svg("a/b", repo(nobody), 24, TODAY), MERGE_CLAIM)
        self.assertIn("None from outside the team in 90 days.", self.facts(self.page(nobody)))

    def test_an_open_project_has_no_such_note(self):
        page = self.page(stats())
        self.assertNotIn("Join the team first", page)
        self.assertNotIn("own team can open pull requests", page)


class WelcomeScoreTests(unittest.TestCase):
    replied: tuple = ({"repo": "owner/repo", "level": "beginner", "maintainer_replied": True},)

    def score(self, external_prs):
        return radar.welcomeness(repo(external_prs), list(self.replied), TODAY)

    def test_a_score_needs_merged_pull_requests_from_three_people(self):
        self.assertEqual(radar.WELCOME_MIN_AUTHORS, 3)
        self.assertEqual(radar.welcome_gap(repo(ONE_REGULAR)), "few_authors")
        self.assertIsNone(self.score(ONE_REGULAR))
        self.assertIsNone(self.score({**ONE_REGULAR, "outside_authors": 2}))
        self.assertIsNotNone(self.score({**ONE_REGULAR, "outside_authors": 3}))
        self.assertIsNone(radar.welcome_gap(repo(stats())))

    def test_data_from_before_authors_were_counted_keeps_its_score(self):
        older = {key: value for key, value in ONE_REGULAR.items() if key != "outside_authors"}
        self.assertIsNone(radar.welcome_gap(repo(older)))
        self.assertIsNotNone(self.score(older))

    def test_a_project_that_lands_changes_elsewhere_has_no_score_and_its_own_reason(self):
        self.assertEqual(radar.welcome_gap(repo(GERRIT)), "lands_elsewhere")
        self.assertIsNone(self.score(GERRIT))
        # Also when its 90 days were read in full: zero merges there is not "none merged".
        whole = stats(created_in_window=30, merged_in_window=0, lands_elsewhere={"closed": 76, "merged": 0})
        self.assertEqual(radar.welcome_gap(repo(whole)), "lands_elsewhere")

    def test_a_project_that_takes_pull_requests_from_its_team_only_has_its_own_reason(self):
        # hackforla/website on 1 January 2027: no pull request from outside the team in 90 days, by design.
        nobody = stats(
            created_in_window=0,
            merged_in_window=0,
            outside_authors=0,
            returning_authors=0,
            open_in_window=0,
            merge_rate=None,
            median_time_to_merge_hours=None,
            typical_merge_hours=None,
        )
        team = repo(nobody, pr_access="team")
        self.assertEqual(radar.welcome_gap(team), "team")
        self.assertEqual(radar.welcome_gap(repo(nobody)), "few")
        # Also with figures that would score: they come from before the door was closed.
        self.assertEqual(radar.welcome_gap(repo(stats(), pr_access="team")), "team")
        self.assertIsNone(radar.welcomeness(repo(stats(), pr_access="team"), list(self.replied), TODAY))
        self.assertEqual(common.merge_figures(team), {})
        self.assertEqual(
            common.merge_gap_words(team),
            "Only this project's own team can open pull requests, so there are none from outside to measure.",
        )

    def test_reasons_keep_their_order(self):
        self.assertEqual(radar.welcome_gap(repo(BUSY_SOME)), "capped")
        few = stats(created_in_window=9, merged_in_window=9, outside_authors=1)
        self.assertEqual(radar.welcome_gap(repo(few)), "few")
        none = stats(created_in_window=38, merged_in_window=0, outside_authors=0)
        self.assertEqual(radar.welcome_gap(repo(none)), "none_merged")

    def test_the_index_says_how_many_people_and_how_many_a_score_needs(self):
        repositories = {
            "regular/one": repo(ONE_REGULAR),
            "full/two": repo(stats()),
            "busy/three": repo(BUSY_SOME),
            "gerrit/four": repo(GERRIT),
        }
        issues = [listed(name) for name in repositories]
        radar.add_welcome_scores(repositories, issues, GENERATED_AT)
        index = radar.welcoming_index(repositories, issues, GENERATED_AT)
        self.assertEqual(index["min_authors"], 3)
        rows = index["projects"]
        self.assertEqual(
            {name: row["reason"] for name, row in rows.items()},
            {"busy/three": "capped", "full/two": None, "gerrit/four": "lands_elsewhere", "regular/one": "few_authors"},
        )
        self.assertEqual(rows["regular/one"]["authors"], 1)
        self.assertIsNone(rows["regular/one"]["score"])
        self.assertEqual((rows["regular/one"]["merged"], rows["regular/one"]["prs"]), (21, 22))
        self.assertNotIn("authors", rows["full/two"])
        # A median only from a full read.
        self.assertEqual(rows["full/two"]["hours"], 80.1)
        self.assertIsNone(rows["busy/three"]["hours"])
        self.assertIsNone(rows["gerrit/four"]["hours"])

    def test_the_welcoming_page_explains_both_kinds_of_missing_score(self):
        repositories = {"full/two": repo(stats()), "regular/one": repo(ONE_REGULAR)}
        issues = [listed(name) for name in repositories]
        radar.add_welcome_scores(repositories, issues, GENERATED_AT)
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_welcoming_page(repositories, issues, GENERATED_AT, {"C++": "cpp"})
            page = (Path(tmp) / "site" / "welcoming" / "index.html").read_text(encoding="utf-8")
        how = page.split('id="how"', 1)[1]
        self.assertIn("merged ones from at least 3 different people", how)
        self.assertIn("more pull requests in 90 days than Radar reads for one project", how)
        self.assertIn("land the changes somewhere else get none, because Radar can't see those merges", how)
        self.assertIn("no score means not enough data, not a bad project", how)
        # Ranked: the project with a score. Not ranked: the one whose merges came from one person.
        self.assertEqual(re.findall(r'data-repo="([^"]+)"', page)[:1], ["full/two"])
        self.assertNotIn('data-repo="regular/one"', page)


class StatsPageTests(unittest.TestCase):
    def render(self, repositories, issues, **kwargs):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, issues, GENERATED_AT, **kwargs)
            folder = Path(tmp) / "site" / "stats"
            page = (folder / "index.html").read_text(encoding="utf-8")
            snapshot = json.loads((folder / "stats.json").read_text(encoding="utf-8"))
        return page, snapshot

    def fixture(self):
        repositories = {
            "full/two": repo(stats()),
            "busy/three": repo(BUSY_SOME),
            "gerrit/four": repo(GERRIT),
        }
        return repositories, [listed(name) for name in repositories]

    def test_only_projects_read_in_full_are_ranked(self):
        page, snapshot = self.render(*self.fixture())
        self.assertEqual([row["repo"] for row in snapshot["welcoming_projects"]], ["full/two"])
        table = page.split('id="welcoming-projects"', 1)[1]
        self.assertIn(">full/two</a>", table)
        self.assertNotIn(">busy/three</a>", table)
        self.assertNotIn(">gerrit/four</a>", table)
        self.assertIn("only from projects whose last 90 days of pull requests Radar read in full", page)

    def test_returning_contributors_come_from_full_reads_only(self):
        repositories, _ = self.fixture()
        rows = radar.stats_returning_projects(repositories)
        self.assertEqual([row["repo"] for row in rows], ["full/two"])

    def test_the_method_says_how_many_projects_were_left_out_when_the_refresh_counted_them(self):
        repositories, issues = self.fixture()
        counted, _ = self.render(repositories, issues, left_out={"closed_doors": {"projects": 34, "issues": 83}})
        sentence = (
            "Left out at this check: 34 projects that take no pull requests from outside their own team, with 83 "
            "issues."
        )
        self.assertIn(sentence, counted)
        self.assertIn("nobody holding a recent claim and no maintainer saying the work is done", counted)
        # Data from before the rule has no count, so the page gives none.
        older, _ = self.render(repositories, issues)
        self.assertNotIn("Left out at this check", older)

    def test_the_readme_block_carries_the_same_sentence(self):
        numbers = radar.headline_numbers({}, [], GENERATED_AT)
        block = radar.readme_stats_block(numbers, [], [], left_out={"closed_doors": {"projects": 34, "issues": 83}})
        first = block.split("\n\n", 1)[0]
        self.assertTrue(
            first.endswith(
                " Left out at this check: 34 projects that take no pull requests from outside their own team, with "
                "83 issues."
            ),
            first,
        )
        self.assertNotIn("Left out", radar.readme_stats_block(numbers, [], []))

    def test_a_render_carries_the_count_from_the_data_file_to_both(self):
        data = small_dataset(unknown_repo=False)
        data["left_out"] = {"closed_doors": {"projects": 34, "issues": 83}}
        # The pages read site/data/issues.json, so the new facts have to get there as well.
        listed_issue = data["issues"][0]
        facts = {"last_comment": {"at": "2026-12-30T10:00:00Z", "outside": True}, "closed_prs": 3, "wait": True}
        listed_issue.update(facts)
        data["repositories"][listed_issue["repo"]]["pr_access"] = "team"
        sentence = (
            "Left out at this check: 34 projects that take no pull requests from outside their own team, with 83 "
            "issues."
        )
        source = Path(radar.__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "issues.json").write_text(json.dumps(data), encoding="utf-8")
            shutil.copy(source / "README.md", root / "README.md")
            shutil.copytree(source / "site", root / "site", ignore=shutil.ignore_patterns("badges", "data", "beginner"))
            with (
                patch.object(radar, "ROOT", root),
                patch.object(radar, "ISSUES_PATH", root / "data" / "issues.json"),
                patch.object(radar, "SITE_DATA_PATH", root / "site" / "data" / "issues.json"),
                patch.object(radar, "log"),
            ):
                radar.render(radar.load_config())
            readme = (root / "README.md").read_text(encoding="utf-8")
            page = (root / "site" / "stats" / "index.html").read_text(encoding="utf-8")
            published = json.loads((root / "site" / "data" / "issues.json").read_text(encoding="utf-8"))
        self.assertEqual(published["left_out"], data["left_out"])
        self.assertEqual(published["repositories"][listed_issue["repo"]]["pr_access"], "team")
        self.assertEqual({key: published["issues"][0].get(key) for key in facts}, facts)
        block = readme.split("<!-- RADAR:STATS:START -->", 1)[1].split("<!-- RADAR:STATS:END -->", 1)[0]
        self.assertIn(sentence, block.split("\n\n", 1)[0])
        self.assertIn(sentence, page)


class StartListTests(unittest.TestCase):
    """Lists of things to start on skip a project whose team takes you in first."""

    def test_the_feeds_skip_it(self):
        repositories = {
            "open/one": {"language": "Python", "stars": 10, "buckets": []},
            "hackforla/website": {"language": "Python", "stars": 20, "buckets": [], "pr_access": "team"},
        }
        issues = [listed("open/one", title="Open to all"), listed("hackforla/website", title="Team only")]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_feeds({"Python": "python"}, repositories, issues, GENERATED_AT, {"topics": {}})
            feeds = Path(tmp) / "site" / "feeds"
            for name in ("all.xml", "python.xml"):
                with self.subTest(feed=name):
                    items = ET.parse(feeds / name).getroot().findall("./channel/item")
                    self.assertEqual([item.findtext("title") for item in items], ["Open to all"])

    def test_the_weekly_digest_skips_it(self):
        payload = {
            "issues": [listed("open/one", 1), listed("hackforla/website", 2)],
            "repositories": {
                "open/one": {"stars": 10, "language": "Python", "external_prs": {"merge_rate": 0.5}},
                "hackforla/website": {
                    "stars": 900,
                    "language": "Python",
                    "external_prs": {"merge_rate": 0.9},
                    "pr_access": "team",
                },
            },
        }
        self.assertEqual([item["repo"] for item in weekly_digest.pick(payload, dt.date(2026, 12, 30))], ["open/one"])

    def test_the_digest_takes_only_projects_seen_merging_outside_pull_requests(self):
        # The post says "from projects that merge pull requests from outside contributors".
        self.assertFalse(weekly_digest.merges_outside_prs({"external_prs": GERRIT}))
        self.assertFalse(weekly_digest.merges_outside_prs({"external_prs": stats(merge_rate=0.0)}))

    def test_the_home_page_skips_it(self):
        ctx = common.Context(
            root=Path("."),
            generated_at="2026-12-30T05:00:00Z",
            repositories={"open/one": {}, "hackforla/website": {"pr_access": "team"}},
            issues=[listed("open/one", 1), listed("hackforla/website", 2)],
        )
        self.assertEqual([item["repo"] for item in home.fresh_issues(ctx)], ["open/one"])

    def test_the_beginner_pages_skip_it_and_their_counts_agree(self):
        plain = {"stars": 10, "language": "Python", "buckets": ["web"]}
        repositories = {"gsoc/one": plain, "hackforla/website": {**plain, "pr_access": "team"}}
        issues = [
            listed(name, number, title=f"{title} {number}", kind="docs")
            for name, title in (("gsoc/one", "Open to all"), ("hackforla/website", "Team only"))
            for number in range(1, 7)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Python": "python"}, repositories, issues, GENERATED_AT)
            radar.render_topic_pages({"web": "Web development"}, repositories, issues, GENERATED_AT)
            self.assertEqual(radar.render_kind_pages(repositories, issues, GENERATED_AT), {"docs": 6})
            self.assertEqual(radar.render_gsoc_page(["gsoc", "hackforla"], issues, GENERATED_AT, repositories), 6)
            counts = radar.beginner_page_counts({"python": "Python"}, {"web": "Web development"}, repositories, issues)
            self.assertEqual(counts, ({"python": 6}, {"web": 6}))
            radar.render_beginner_hub(
                {"python": "Python"},
                {"web": "Web development"},
                repositories,
                issues,
                GENERATED_AT,
                kind_pages={"docs": 6},
            )
            for rel in ("python", "topic/web", "docs", "gsoc", "."):
                with self.subTest(page=rel):
                    page = (Path(tmp) / "site" / "beginner" / rel / "index.html").read_text(encoding="utf-8")
                    self.assertIn("Open to all", page)
                    self.assertNotIn("Team only", page)

    def test_a_language_with_nothing_else_gets_no_page(self):
        repositories = {"hackforla/website": {"stars": 1, "language": "Python", "buckets": [], "pr_access": "team"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            issues = [listed("hackforla/website")]
            self.assertEqual(radar.render_language_pages({"Python": "python"}, repositories, issues, GENERATED_AT), [])

    def test_startable_issues_keeps_projects_it_knows_nothing_about(self):
        issues = [listed("open/one"), listed("gone/repo"), listed("hackforla/website")]
        repositories = {"open/one": {}, "hackforla/website": {"pr_access": "team"}}
        self.assertEqual([i["repo"] for i in radar.startable_issues(repositories, issues)], ["open/one", "gone/repo"])


if __name__ == "__main__":
    unittest.main()
