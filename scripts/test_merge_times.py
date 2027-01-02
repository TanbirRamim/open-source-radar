"""Tests for how long people from outside wait for a merge: python -m unittest discover scripts

merge_times_test_cases.json has the waits of ten real projects, in hours (null: not merged), read on
1 January 2027, with made-up names. "before" is the time Radar showed: it took team members with a
private membership for outsiders, and one busy person could set the number for everybody.
"""

import contextlib
import datetime as dt
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

import radar
import team
from pages import common, projects
from test_radar import graph_issue, graph_repo, run_fetch

SINCE = dt.datetime(2026, 10, 3, tzinfo=dt.UTC)
TODAY = dt.date(2027, 1, 1)
CASES = json.loads((Path(__file__).parent / "merge_times_test_cases.json").read_text(encoding="utf-8"))


def pull(author, hours=None, *, merged_by="maintainer", association="CONTRIBUTOR", fork=True, **extra):
    """One pull request from ``author``, opened at the start of the window and merged after ``hours``."""
    merged = hours is not None
    return {
        "number": 1,
        "createdAt": SINCE.isoformat(),
        "mergedAt": (SINCE + dt.timedelta(hours=hours)).isoformat() if merged else None,
        "state": "MERGED" if merged else "OPEN",
        "authorAssociation": association,
        "isCrossRepository": fork,
        "author": {"__typename": "User", "login": author},
        "mergedBy": {"login": merged_by} if merged else None,
        **extra,
    }


def count(*pulls):
    return radar.external_merge_stats({"nodes": list(pulls), "pageInfo": {"hasNextPage": False}}, SINCE)


def case_pulls(case):
    nodes = []
    for index, person in enumerate(case["people"], 1):
        login = f"Person-{index}"
        own = [pull(login, hours) for hours in person["waits"]]
        if person.get("inside") == "branch":
            # One is enough, and the last one is the worst case: everything before it came from a fork.
            own[-1]["isCrossRepository"] = False
        if person.get("inside") == "merges":
            nodes.append(pull("shown-by-github", 1, association="MEMBER", merged_by=login.lower()))
        nodes += own
    return nodes


def repo(stats, **overrides):
    return {
        "url": "https://github.com/owner/repo",
        "description": "",
        "stars": 500,
        "language": "Go",
        "pushed": "2026-12-30",
        "committed": "2026-12-30",
        "contributing": "CONTRIBUTING.md",
        "guide": "https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md",
        "policy": {},
        "external_prs": stats,
        **overrides,
    }


def facts(stats):
    return "\n".join(projects._facts("owner/repo", repo(stats), 2, 0, "../../../", False))


class TeamTests(unittest.TestCase):
    """scripts/team.py is the one place that says who belongs to a project's team."""

    def test_who_github_shows(self):
        for association in ("OWNER", "MEMBER", "COLLABORATOR"):
            self.assertTrue(team.is_team(pull("ann", association=association), set()), association)
        for association in ("CONTRIBUTOR", "NONE", "FIRST_TIME_CONTRIBUTOR", None):
            self.assertFalse(team.is_team(pull("ann", association=association), set()), association)

    def test_whoever_merges_is_the_team_even_without_an_own_pull_request_in_it(self):
        inside = team.insiders([pull("ann", 5, merged_by="Bea"), pull("cem", 5, merged_by=None)])
        self.assertEqual(inside, {"bea"})
        self.assertTrue(team.is_team(pull("bea"), inside))
        self.assertFalse(team.is_team(pull("ann"), inside))

    def test_one_branch_inside_the_project_counts_for_everything_that_person_opens(self):
        inside = team.insiders([pull("Ann"), pull("Ann", fork=False), pull("Ann", 3), pull("cem")])
        self.assertEqual(inside, {"ann", "maintainer"})
        self.assertTrue(team.is_team(pull("Ann", 90), inside))
        self.assertFalse(team.is_team(pull("cem"), inside))

    def test_what_github_did_not_say_proves_nothing(self):
        unknown = pull("ann")
        del unknown["isCrossRepository"]
        gone = {**pull("gone", 4, fork=False), "author": None, "mergedBy": None}
        self.assertEqual(team.insiders([None, unknown, pull("bea", isCrossRepository=None), gone]), set())
        self.assertFalse(team.is_team(gone, set()))

    def test_the_query_asks_for_what_the_rule_needs(self):
        query = " ".join(radar.build_external_merge_query(["owner/one"], dt.date(2026, 10, 3)).split())
        self.assertIn(
            "number createdAt mergedAt state authorAssociation isCrossRepository "
            "author { __typename login } mergedBy { login } }",
            query,
        )


class TypicalTimeTests(unittest.TestCase):
    def test_ten_projects(self):
        for case in CASES:
            with self.subTest(case["project"], why=case["why"]):
                stats = count(*case_pulls(case))
                outside = [person["waits"] for person in case["people"] if "inside" not in person]
                merged = [[hours for hours in waits if hours is not None] for waits in outside]
                self.assertEqual(stats["rules"], 3)
                self.assertEqual(stats["created_in_window"], sum(map(len, outside)))
                self.assertEqual(stats["merged_in_window"], sum(map(len, merged)))
                self.assertEqual(stats["outside_openers"], len(outside))
                self.assertEqual(stats["outside_authors"], sum(1 for hours in merged if hours))
                self.assertEqual(stats["returning_authors"], sum(1 for hours in merged if len(hours) >= 2))
                if case["hours"] is None:
                    self.assertIsNone(stats["typical_merge_hours"])
                else:
                    self.assertAlmostEqual(stats["typical_merge_hours"], case["hours"], delta=0.11)
                self.assertEqual(common.merge_time(repo(stats)), stats["typical_merge_hours"])

    def test_one_busy_person_does_not_set_the_time(self):
        stats = count(*[pull("busy", 1)] * 20, pull("ann", 100), pull("bea", 200))
        self.assertEqual(stats["typical_merge_hours"], 100.0)
        # The score keeps counting every pull request.
        self.assertEqual(stats["median_time_to_merge_hours"], 1.0)
        self.assertEqual(stats["merge_rate"], 1.0)

    def test_everybody_counts_with_their_own_median(self):
        stats = count(pull("ann", 1), pull("ann", 3), pull("ann", 50), pull("bea", 10), pull("cem", 20), pull("cem"))
        self.assertEqual(stats["typical_merge_hours"], 10.0)

    def test_it_takes_three_people(self):
        two = [pull("ann", 1), pull("ann", 2), pull("bea", 3), pull("cem"), pull("dan")]
        self.assertIsNone(count(*two)["typical_merge_hours"])
        self.assertEqual(count(*two, pull("eve", 3))["typical_merge_hours"], 3.0)
        # A fourth person who is on the team doesn't help.
        self.assertIsNone(count(*two, pull("eve", 3, fork=False))["typical_merge_hours"])

    def test_a_time_needs_as_many_people_as_a_score(self):
        self.assertEqual(common.MIN_PEOPLE, radar.WELCOME_MIN_AUTHORS)

    def test_the_score_changes_only_by_who_is_on_the_team(self):
        outside = [pull(f"p{number}", 24 * 10) for number in range(12)]
        insider = [pull("ann", 1, fork=False)] * 30
        plain, mixed = count(*outside), count(*outside, *insider)
        self.assertEqual(plain, mixed)
        score = radar.welcomeness(repo(mixed), [], TODAY)
        self.assertEqual(score["parts"]["merge_rate"], 40)
        self.assertEqual(score["parts"]["merge_speed"], 15)


class WhatPagesSayTests(unittest.TestCase):
    CLAIM = r"(?i)none (in|of)|no outside pull requests|were merged|was merged|median of|typical wait"
    FEW = count(pull("ann", 1), pull("bea", 2), pull("cem"), pull("dan"))
    TRIED = count(pull("ann"), pull("bea"))

    def everything_said(self, stats):
        bare = repo(stats)
        return "\n".join(
            [
                projects.card_svg("owner/repo", bare, 2, TODAY),
                projects.summary_sentence("owner/repo", bare, 2, 0, TODAY),
                projects.meta_description("owner/repo", bare, 2),
            ]
        )

    def test_a_time_counts_each_person_once_and_says_so(self):
        stats = count(pull("ann", 20), pull("bea", 30), pull("cem", 90), pull("cem", 90))
        page = facts(stats)
        self.assertIn('<dt>Median merge time</dt><dd><span class="pj-fact-value">30 h</span>', page)
        self.assertIn(
            "For pull requests from outside the team: 4 of the 4 opened in 90 days were merged, from 3 people. "
            "Each person counts once.",
            page,
        )
        said = self.everything_said(stats)
        self.assertIn("outside pull requests merged in a median of 30 h", said)
        self.assertIn("4 were merged. For those, the typical wait was 30 h.", said)
        self.assertIn("When outside pull requests get merged, it's usually in about 1 day.", said)

    def test_a_time_is_never_said_of_those_that_were_not_merged(self):
        # Four of 310 merged: the other 306 did not wait six days, they are still waiting.
        few = [pull(f"p{number}", 24 * 6) for number in range(4)]
        said = self.everything_said(count(*few, *[pull(f"q{number}") for number in range(306)]))
        self.assertIn(
            "Of the 310 pull requests people outside the team opened in the last 90 days, 4 were merged. "
            "For those, the typical wait was 6 days.",
            said,
        )

    def test_fewer_than_three_people_get_no_time_no_verdict_and_no_word_about_it(self):
        for stats in (self.FEW, self.TRIED):
            with self.subTest(stats):
                page = facts(stats)
                self.assertIn("Free beginner issues", page)
                self.assertNotIn("merge time", page)
                self.assertNotRegex(page, self.CLAIM)
                self.assertNotRegex(self.everything_said(stats), self.CLAIM)
                self.assertIsNone(common.merge_time(repo(stats)))
                self.assertFalse(common.none_merged(repo(stats)))

    def test_none_merged_needs_three_people_who_tried(self):
        stats = count(pull("ann"), pull("bea"), pull("cem"), pull("insider", 2, fork=False))
        self.assertTrue(common.none_merged(repo(stats)))
        self.assertIn("None in 90 days", facts(stats))
        self.assertIn("None of the 3 pull requests from outside the team in 90 days was merged.", facts(stats))
        self.assertIn("no outside pull requests merged in 90 days", self.everything_said(stats))
        self.assertFalse(common.none_merged(repo({**stats, "capped": True})))
        self.assertFalse(common.none_merged(repo(None)))

    def test_rarely_merged_needs_few_of_the_pull_requests_and_few_of_the_people(self):
        def rare(merged, opened, openers, **extra):
            stats = count(*[pull(f"p{number % openers}", 5 if number < merged else None) for number in range(opened)])
            self.assertEqual((stats["outside_authors"], stats["outside_openers"]), (min(merged, openers), openers))
            return common.rarely_merged(repo({**stats, **extra}))

        # With one more merged from one more person it is still at most 5% of both.
        self.assertTrue(rare(1, 40, 40))
        self.assertTrue(rare(2, 60, 60))
        # One more merged, one fewer opened, or one fewer who tried.
        self.assertFalse(rare(2, 40, 40))
        self.assertFalse(rare(1, 39, 39))
        self.assertFalse(rare(1, 40, 39))
        # 8 of 182 from 6 of 128 people is under 5%, but one change landed by hand makes it 7 of 128.
        stats = count(
            *[pull("ann", 5)] * 3, *[pull(f"p{number % 127}", 5 if number < 5 else None) for number in range(179)]
        )
        self.assertEqual([stats[key] for key in ("merged_in_window", "created_in_window")], [8, 182])
        self.assertEqual([stats[key] for key in ("outside_authors", "outside_openers")], [6, 128])
        self.assertFalse(common.rarely_merged(repo(stats)))
        # Few of the pull requests but more than one in twenty of the people, as where a team lands by hand.
        self.assertFalse(rare(1, 50, 19))
        self.assertFalse(rare(4, 96, 32))
        self.assertFalse(rare(1, 50, 2))
        # Few of the people, but one of them landed a lot.
        stats = count(*[pull("ann", 5)] * 3, *[pull(f"p{number}") for number in range(57)])
        self.assertEqual((stats["outside_authors"], stats["outside_openers"]), (1, 58))
        self.assertFalse(common.rarely_merged(repo(stats)))
        # The same two limits when three or more got in, next to their time.
        self.assertTrue(rare(4, 206, 115))
        self.assertTrue(rare(4, 100, 100))
        self.assertFalse(rare(4, 99, 99))
        self.assertFalse(rare(13, 375, 164))
        # Figures without the number of people who got in say nothing.
        self.assertFalse(rare(1, 50, 40, outside_authors=None))
        # Nothing merged has words of its own.
        self.assertFalse(rare(0, 50, 40))
        # A partial read says nothing, and neither do figures from before the rule.
        self.assertFalse(rare(1, 50, 40, capped=True))
        self.assertFalse(common.rarely_merged(repo({**OlderDataTests.OLD, "merged_in_window": 1})))
        self.assertFalse(common.rarely_merged(repo(None)))

    def test_lists_and_data_files_take_the_same_time(self):
        busy = count(*[pull("busy", 1)] * 12, pull("ann", 100), pull("ann", 100), pull("bea", 200))
        few = count(*[pull("busy", 1)] * 12, *[pull("ann", 3)] * 2)
        repositories = {"a/busy": repo(busy), "a/few": repo(few)}
        issues = [
            {"repo": name, "number": 1, "level": "beginner", "created": "2026-12-20", "maintainer_replied": True}
            for name in repositories
        ]
        radar.add_welcome_scores(repositories, issues, "2027-01-01T06:00:00+00:00")
        index = radar.welcoming_index(repositories, issues, "2027-01-01T06:00:00+00:00")["projects"]
        self.assertEqual((index["a/busy"]["hours"], index["a/few"]["hours"]), (100.0, None))
        self.assertEqual((index["a/busy"]["reason"], index["a/few"]["reason"]), (None, "few_authors"))
        row = "\n".join(radar._welcoming_row(1, "a/busy", repositories["a/busy"], {"beginner": 1}))
        self.assertIn(
            "<span>Merged 15 of the 15 opened in 90 days</span> <span>When merged, usually in about 4 days</span>", row
        )
        times = {r["repo"]: r["median_time_to_merge_hours"] for r in radar.stats_returning_projects(repositories)}
        self.assertEqual(times, {"a/busy": 100.0, "a/few": None})


class GeneratedPagesTests(unittest.TestCase):
    """/welcoming/ and /stats/, written from a project one busy person would have made look fast."""

    TWO_TIMES = (
        "These points count every merged pull request. The time shown next to a project counts each person once, so "
        "one busy person can't set it."
    )
    A_WEEK = (
        "In 1 of these 1 projects, a pull request from outside the team that got merged typically took a week or less"
    )
    NEW_TEAM = (
        "Outside means anyone but bots and the project's team: its owners, members and collaborators, and everybody "
        "who in those 90 days merged a pull request there or opened one from a branch inside the project."
    )
    OLD_TEAM = (
        "Outside means anyone but the project's owners, members and collaborators, people who merge their own pull "
        "requests, and bots."
    )
    COUNTS_ONCE = "The time counts each person once, and it takes at least 3 people."
    # While some projects still have figures counted the old way: true for both kinds.
    BOTH_TIMES = "The time shown next to a project is the typical wait until a pull request from outside got merged."
    BOTH_TEAMS = (
        "Outside means anyone but bots and the project's team: at least its owners, members and collaborators, and "
        "people who merge their own pull requests."
    )
    BOTH_WAITS = "The time is the typical wait until one of them got merged."

    def write(self, stats, **others):
        repositories = {"a/busy": repo(stats), **{f"b/{name}": repo(other) for name, other in others.items()}}
        issue = {
            "repo": "a/busy",
            "number": 1,
            "title": "Fix the parser",
            "url": "https://github.com/a/busy/issues/1",
            "level": "beginner",
            "labels": ["good first issue"],
            "comments": 0,
            "created": "2026-12-20",
            "updated": "2026-12-30",
            "closed_pr": False,
            "maintainer_replied": True,
        }
        now = "2027-01-01T06:00:00+00:00"
        radar.add_welcome_scores(repositories, [issue], now)
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_welcoming_page(repositories, [issue], now, {"Go": "go"})
            radar.render_stats_page(repositories, [issue], now)
            site = Path(tmp) / "site"
            return [
                " ".join((site / name / "index.html").read_text(encoding="utf-8").split())
                for name in ("welcoming", "stats")
            ]

    def test_they_take_the_time_that_counts_each_person_once(self):
        # Every pull request: 1 hour. Each person once: 100 hours.
        welcoming, stats = self.write(count(*[pull("busy", 1)] * 12, pull("ann", 100), pull("bea", 200)))
        self.assertIn(self.A_WEEK, welcoming)
        self.assertIn("and in 0 a day or less.", welcoming)
        self.assertIn(self.TWO_TIMES, welcoming)
        self.assertIn(self.NEW_TEAM, welcoming)
        self.assertNotIn(self.OLD_TEAM, welcoming)
        # Both tables: the projects that merge the most, and the ones people come back to.
        self.assertEqual(stats.count("<td>4 days</td>"), 2)
        self.assertIn(self.COUNTS_ONCE, stats)

    def test_older_data_is_not_described_by_the_new_rule(self):
        welcoming, stats = self.write(OlderDataTests.OLD)
        self.assertIn(self.A_WEEK, welcoming)
        self.assertNotIn(self.TWO_TIMES, welcoming)
        self.assertIn(self.OLD_TEAM, welcoming)
        self.assertNotIn(self.NEW_TEAM, welcoming)
        self.assertIn("<td>30 h</td>", stats)
        self.assertNotIn(self.COUNTS_ONCE, stats)
        for words in (self.BOTH_TIMES, self.BOTH_TEAMS, self.BOTH_WAITS):
            self.assertNotIn(words, welcoming + stats)

    def test_old_and_new_figures_in_one_file_get_words_that_fit_both(self):
        new = count(*[pull("busy", 1)] * 12, pull("ann", 100), pull("bea", 200))
        # Whichever kind the page shows, one project of the other kind anywhere in the file is enough.
        for shown, other, hours in ((new, OlderDataTests.OLD, "4 days"), (OlderDataTests.OLD, new, "30 h")):
            with self.subTest(hours):
                welcoming, stats = self.write(shown, other=other)
                self.assertIn(f"<td>{hours}</td>", stats)
                self.assertIn(self.BOTH_TIMES, welcoming)
                self.assertIn(self.BOTH_TEAMS, welcoming)
                self.assertIn(self.BOTH_WAITS, stats)
                for words in (self.TWO_TIMES, self.NEW_TEAM, self.OLD_TEAM, self.COUNTS_ONCE):
                    self.assertNotIn(words, welcoming + stats)
        # A project without figures is of neither kind.
        welcoming, stats = self.write(new, failed=None)
        self.assertIn(self.TWO_TIMES, welcoming)
        self.assertIn(self.COUNTS_ONCE, stats)


class LandsElsewhereListTests(unittest.TestCase):
    """[external_contributions] lands_elsewhere in config.toml: changes land there, but not as merged pull requests."""

    PULLS = (pull("ann", 1), *[pull(f"p{number}") for number in range(40)])

    def test_a_listed_project_is_not_measured_and_never_called_rare(self):
        nodes = {"nodes": list(self.PULLS), "pageInfo": {"hasNextPage": False}}
        self.assertTrue(common.rarely_merged(repo(radar.external_merge_stats(nodes, SINCE))))
        stats = radar.external_merge_stats(nodes, SINCE, lands_elsewhere=True)
        self.assertIs(stats["lands_elsewhere"], True)
        self.assertEqual(radar.welcome_gap(repo(stats)), "lands_elsewhere")
        self.assertIsNone(common.merge_time(repo(stats)))
        self.assertFalse(common.rarely_merged(repo(stats)) or common.none_merged(repo(stats)))
        page = facts(stats)
        self.assertIn(">Not measured</span>", page)
        self.assertIn(
            "Changes from outside can land here without GitHub&#x27;s merge button, so Radar can&#x27;t measure merges "
            "here.",
            page,
        )
        self.assertNotIn("1 of 41", page)

    def test_the_figures_keep_their_own_mark(self):
        closed = [{**pull(f"p{number}"), "state": "CLOSED"} for number in range(30)]
        nodes = {"nodes": closed, "pageInfo": {"hasNextPage": False}}
        stats = radar.external_merge_stats(nodes, SINCE, lands_elsewhere=True)
        self.assertEqual(stats["lands_elsewhere"], {"closed": 30, "merged": 0})

    def test_the_refresh_goes_by_the_list(self):
        class FakeGitHub:
            def graphql(self, query):
                page = {"issueCount": 1, "pageInfo": {"hasNextPage": False}, "nodes": [pull("ann", 1)]}
                return {"data": {"external0": page, "external1": page}}

        stats, *_ = radar.fetch_external_merge_stats(FakeGitHub(), ["Otter/Mesh", "wren/stage"], SINCE, ["otter/mesh "])
        self.assertIs(stats["Otter/Mesh"]["lands_elsewhere"], True)
        self.assertNotIn("lands_elsewhere", stats["wren/stage"])

    def test_a_listed_project_that_merges_with_the_button_is_reported_and_stays_unmeasured(self):
        def refresh(*pulls, listed=("wren/stage",), actions="true"):
            class FakeGitHub:
                def graphql(self, query):
                    page = {"issueCount": len(pulls), "pageInfo": {"hasNextPage": False}, "nodes": list(pulls)}
                    return {"data": {"external0": page}}

            out = io.StringIO()
            with (
                patch.dict(os.environ, {"GITHUB_ACTIONS": actions}),
                contextlib.redirect_stdout(out),
                patch.object(radar, "log") as log,
            ):
                stats, *_ = radar.fetch_external_merge_stats(FakeGitHub(), ["wren/stage"], SINCE, listed)
            return stats["wren/stage"], out.getvalue(), [call.args[0] for call in log.call_args_list]

        def of_ten(merged):
            return [pull(f"p{number}", 1 if number < merged else None) for number in range(10)]

        stats, shown, logged = refresh(*of_ten(2))
        self.assertIs(stats["lands_elsewhere"], True)
        self.assertEqual(shown.count("::warning::wren/stage is on the lands_elsewhere list, but merged 2 of 10"), 1)
        self.assertTrue(any("merged 2 of 10" in line for line in logged))
        self.assertEqual(refresh(*of_ten(2), actions="")[1], "")
        self.assertEqual(refresh(*of_ten(2), listed=())[1], "")
        # None or a few with the button, or no pull request at all: that is why it's on the list.
        for pulls in (of_ten(0), of_ten(1), self.PULLS, ()):
            self.assertEqual(refresh(*pulls)[1], "")

    def test_a_whole_refresh_reads_the_list_from_the_config(self):
        name = radar.load_config()["external_contributions"]["lands_elsewhere"][0]

        class FakeGitHub:
            def graphql(self, query):
                if "external0" in query:
                    return {"data": {"external0": {"nodes": [], "pageInfo": {"hasNextPage": False}}}}
                return {"data": {"r0": graph_repo(name, [graph_issue(1)])}}

        result, _ = run_fetch(FakeGitHub(), [name])
        self.assertIs(result["repositories"][name]["external_prs"]["lands_elsewhere"], True)

    def test_every_entry_is_a_project_name(self):
        listed = radar.load_config()["external_contributions"]["lands_elsewhere"]
        self.assertEqual(listed, sorted(set(listed), key=str.lower))
        text = radar.CONFIG_PATH.read_text(encoding="utf-8")
        for name in listed:
            self.assertRegex(name, r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
            # Each with a pull request that landed another way, right next to it.
            self.assertRegex(text, rf'"{re.escape(name)}",  # https://github\.com/{re.escape(name)}/pull/\d+ \S')


class SessionFileTests(unittest.TestCase):
    def test_the_session_file_keeps_the_new_figures(self):
        stats = count(pull("ann", 20), pull("bea", 30), pull("cem", 90), pull("dan"))
        issue = {"repo": "a/b", "number": 1, "title": "Fix it", "level": "beginner", "comments": 0}
        slim = radar.session_payload("2027-01-01T06:00:00+00:00", {"a/b": repo(stats)}, [issue])
        kept = slim["repositories"]["a/b"]["external_prs"]
        self.assertEqual((kept["typical_merge_hours"], kept["outside_openers"], kept["outside_authors"]), (30.0, 4, 3))


class ExplainedTests(unittest.TestCase):
    def test_the_rule_is_explained_only_next_to_such_times(self):
        new, old = repo(count(pull("ann"))), repo(OlderDataTests.OLD)
        nothing = {"a/a": {}, "a/b": repo(None)}
        self.assertEqual(common.counted_by({**nothing, "a/c": new}), "person")
        self.assertEqual(common.counted_by({**nothing, "a/c": old}), "pull")
        self.assertEqual(common.counted_by({**nothing, "a/c": old, "a/d": new}), "both")
        self.assertEqual(common.counted_by(nothing), "pull")


class OlderDataTests(unittest.TestCase):
    """Between a deploy and the next refresh the data still has the figures of rules 2. They stay on the site."""

    OLD: ClassVar[dict[str, Any]] = {
        "rules": 2,
        "capped": False,
        "created_in_window": 20,
        "merged_in_window": 12,
        "outside_authors": 5,
        "returning_authors": 2,
        "open_in_window": 3,
        "merge_rate": 0.6,
        "median_time_to_merge_hours": 30.0,
    }

    def test_the_time_and_the_score_stay(self):
        self.assertEqual(common.merge_time(repo(self.OLD)), 30.0)
        self.assertIsNone(radar.welcome_gap(repo(self.OLD)))
        self.assertIsNotNone(radar.welcomeness(repo(self.OLD), [], TODAY))
        page = facts(self.OLD)
        self.assertIn(">30 h</span>", page)
        # Nobody counted people for these.
        self.assertNotIn("Each person counts once", page)

    def test_nothing_bad_is_said_from_older_figures(self):
        # Nobody counted how many people tried, so a page says nothing until the project is counted again.
        for opened, merged in ((3, 0), (38, 0), (400, 0), (400, 1)):
            with self.subTest(opened=opened, merged=merged):
                old = {**self.OLD, "created_in_window": opened, "merged_in_window": merged, "outside_authors": merged}
                old["median_time_to_merge_hours"] = None
                self.assertFalse(common.none_merged(repo(old)) or common.rarely_merged(repo(old)))
                said = facts(old) + WhatPagesSayTests().everything_said(old)
                self.assertNotRegex(said, WhatPagesSayTests.CLAIM)
                self.assertNotIn("Merged in 90 days", said)

    def test_a_mixed_file_says_it_only_where_people_were_counted(self):
        none = {**self.OLD, "merged_in_window": 0, "outside_authors": 0, "median_time_to_merge_hours": None}
        few = count(*[pull(f"p{number}", 5 if number < 2 else None) for number in range(60)])
        repositories = {
            "a/old-nobody": repo({**none, "created_in_window": 0}),
            "a/old-three": repo({**none, "created_in_window": 3}),
            "a/old-nine": repo({**none, "created_in_window": 9}),
            "a/old-ten": repo({**none, "created_in_window": 10}),
            "a/old-many": repo({**none, "created_in_window": 400}),
            "a/old-few": repo({**self.OLD, "created_in_window": 9, "merged_in_window": 2}),
            "a/old-open": repo(self.OLD),
            "b/new-two": repo(count(pull("ann"), pull("bea"), pull("bea"))),
            "b/new-three": repo(count(pull("ann"), pull("bea"), pull("cem"))),
            "b/new-none": repo(count(*[pull(f"p{number}") for number in range(38)])),
            "b/new-few": repo(few),
        }
        self.assertEqual(common.counted_by(repositories), "both")
        radar.add_welcome_scores(repositories, [], "2027-01-01T06:00:00+00:00")
        index = radar.welcoming_index(repositories, [], "2027-01-01T06:00:00+00:00")["projects"]
        # /welcoming/ and /badge/ say "None of the 38 pull requests ... got merged" for "none_merged" only.
        self.assertEqual(
            {name: (one["reason"], one["prs"], one["merged"]) for name, one in index.items()},
            {
                # "A score needs at least 10" stays. Only "Merged 0 of the 3" goes.
                "a/old-nobody": ("few", 0, None),
                "a/old-three": ("few", 3, None),
                "a/old-nine": ("few", 9, None),
                "a/old-ten": ("pending", None, None),
                "a/old-many": ("pending", None, None),
                "a/old-few": ("few", 9, 2),
                "a/old-open": (None, 20, 12),
                "b/new-two": ("few", 3, None),
                "b/new-three": ("few", 3, 0),
                "b/new-none": ("none_merged", 38, 0),
                "b/new-few": ("few_authors", 60, 2),
            },
        )
        said = {name: facts(one["external_prs"]) for name, one in repositories.items()}
        self.assertEqual([name for name in said if "None in 90 days" in said[name]], ["b/new-three", "b/new-none"])
        self.assertEqual([name for name in said if "2 of 60" in said[name]], ["b/new-few"])

    def test_still_older_rules_get_no_score(self):
        for rules in (None, 1):
            self.assertEqual(radar.welcome_gap(repo({**self.OLD, "rules": rules})), "pending")


if __name__ == "__main__":
    unittest.main()
