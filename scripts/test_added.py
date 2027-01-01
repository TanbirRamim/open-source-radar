"""Projects their owners add in added-projects.txt: the file, the refresh that reads it, and the check of a
pull request that changes it. Every test brings its own list and its own GitHub, so none depends on what is in
the file today."""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import re
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import added
import check_added
import radar
import test_carry
import test_recheck
from pages import add

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "scripts" / "added_test_cases.json").read_text(encoding="utf-8"))
NOW = dt.datetime(2026, 12, 25, 5, 17, tzinfo=dt.UTC)
LINE_QUERY = re.compile(r'r(\d+): repository\(owner: "([^"]+)", name: "([^"]+)"\)')
MISSING = {"type": "NOT_FOUND", "message": "Could not resolve to a Repository"}


def project(name, **fields):
    """A project GitHub shows, with everything in order on NOW."""
    return {
        "nameWithOwner": name,
        "description": "A project",
        "stargazerCount": 5,
        "isArchived": False,
        "isFork": False,
        "isPrivate": False,
        "createdAt": "2026-03-02T10:00:00Z",
        "owner": {"__typename": "Organization", "login": name.split("/")[0], "createdAt": "2019-05-04T10:00:00Z"},
        "pushedAt": "2026-12-24T10:00:00Z",
        "hasIssuesEnabled": True,
        "hasPullRequestsEnabled": True,
        "pullRequestCreationPolicy": "ALL",
        "primaryLanguage": {"name": "Go"},
        "licenseInfo": {"spdxId": "MIT"},
        **fields,
    }


def timeline(pulls):
    """The linked pull requests of a shared case as the scan's query gets them."""
    nodes = []
    for one in pulls:
        pull = {} if one.get("issue") else {"number": 900, "state": one["state"].upper()}
        event = {"isCrossRepository": "from" in one, "subject" if one.get("by") == "hand" else "source": pull}
        nodes += [event] * one.get("times", 1)
    # The query asks for the last 20.
    return {"nodes": nodes[-20:]}


def issue_node(number, pulls=(), **case):
    """An issue of a shared case as the scan's query gets it, in order on NOW unless the case says otherwise."""
    node = test_recheck.node()["issue"]
    return {
        **node,
        "number": number,
        "title": case.get("title", "Fix the parser"),
        "updatedAt": "2024-01-01T00:00:00Z" if case.get("old") else "2026-12-19T00:00:00Z",
        "author": {"login": "someone", "__typename": "Bot" if case.get("bot") else "User"},
        "assignees": {"totalCount": int(case.get("assigned", False))},
        "comments": {"totalCount": case.get("comments", 0), "nodes": []},
        "labels": {"nodes": [{"name": label} for label in case.get("labels", ["good first issue"])]},
        "timelineItems": timeline(pulls),
    }


def merged(by, author, day="2026-12-20T00:00:00Z"):
    """A merged pull request as the check's query gets it."""
    return {
        "mergedAt": day,
        "updatedAt": day,
        "author": author and {"login": author},
        "mergedBy": by and {"login": by},
    }


class GitHub(test_carry.Scan):
    """Knows ``shown`` ({name asked for: repository}) and, for the fetch, the free issues of ``projects``."""

    def __init__(self, shown=(), projects=None, down=False):
        super().__init__(projects or {})
        self.shown = {repo["nameWithOwner"]: repo for repo in shown} if not isinstance(shown, dict) else shown
        self.down = down
        self.looked_up = []
        self.found = {}

    def search_repositories(self, query, page, sort="stars"):
        return {"items": [{"full_name": name, "stargazers_count": stars} for name, stars in self.found.items()]}

    def search_issues(self, query, page):
        return {"items": []}

    def repository(self, name):
        repo = super().repository(name)
        stars = (self.shown.get(name) or {}).get("stargazerCount", 5)
        return repo and {**repo, "stargazerCount": stars}

    def graphql(self, query):
        if "isPrivate createdAt pushedAt\n    hasIssuesEnabled" not in query:
            return super().graphql(query)
        names = [(f"r{index}", f"{owner}/{name}") for index, owner, name in LINE_QUERY.findall(query)]
        self.looked_up.append([name for _, name in names])
        if self.down:
            raise RuntimeError("GraphQL request failed: 502")
        lower = {name.lower(): repo for name, repo in self.shown.items()}
        data = {alias: lower.get(name.lower()) for alias, name in names}
        errors = [{**MISSING, "path": [alias]} for alias, repo in data.items() if repo is None]
        return {"data": data, **({"errors": errors} if errors else {})}


class FileTests(unittest.TestCase):
    def test_reads_names_and_skips_comments_and_empty_lines(self):
        listing = added.parse("# a comment\n\n  a/one  \n#b/two\nc/three\n")
        self.assertEqual(listing.projects, [(3, "a/one"), (5, "c/three")])
        self.assertEqual((listing.wrong, listing.twice), ([], []))

    def test_windows_line_ends_and_a_byte_order_mark_are_fine(self):
        self.assertEqual(added.parse("\ufeff# top\r\na/one\r\nb/two\r\n").projects, [(2, "a/one"), (3, "b/two")])
        self.assertEqual(added.parse("\ufeffa/one").names, ["a/one"])

    def test_a_line_that_is_not_owner_repo_is_told_apart(self):
        wrong = [
            "https://github.com/a/one",
            "a/one/two",
            "a",
            "a/one b/two",
            "a/one # mine",
            "a/..",
            "a_b/one",
            'a/one") { id }',
            "a/one\u2028b/two",
            "x" * 40 + "/one",
        ]
        listing = added.parse("\n".join(["ok/fine", *wrong]))
        self.assertEqual(listing.names, ["ok/fine"])
        self.assertEqual([text for _, text in listing.wrong], wrong)
        self.assertEqual([line for line, _ in listing.wrong], list(range(2, 2 + len(wrong))))

    def test_the_same_project_twice_counts_once_whatever_the_capitals(self):
        listing = added.parse("a/one\nb/two\nA/One\n")
        self.assertEqual(listing.names, ["a/one", "b/two"])
        self.assertEqual(listing.twice, [(3, "A/One", 1)])

    def test_a_missing_or_unreadable_file_is_an_empty_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(added.read(Path(tmp) / "none.txt").names, [])
            self.assertEqual(added.read(Path(tmp)).names, [])
            (Path(tmp) / "bytes.txt").write_bytes(b"a/one\n\xff\xfe\x00\nb/two\n")
            self.assertEqual(added.read(Path(tmp) / "bytes.txt").names, ["a/one", "b/two"])

    def test_the_name_somebody_probably_meant(self):
        for line, name in (
            ("https://github.com/a/one", "a/one"),
            ("github.com/a/one/issues?q=x", "a/one"),
            ("git@github.com:a/one.git", "a/one"),
            ("- a/one,", "a/one"),
            ("a/one # mine", "a/one"),
            ("hello", None),
            ("<script>", None),
        ):
            self.assertEqual(added.suggested_name(line), name, line)

    def test_order_and_place(self):
        names = CASES["sorted"]
        self.assertEqual(sorted(reversed(names), key=added.sort_key), names)
        self.assertEqual(added.place(["a/one", "c/three"], "b/two"), ("a/one", "c/three"))
        self.assertEqual(added.place(["a/one"], "b/two"), ("a/one", None))
        self.assertEqual(added.place(["b/two"], "a/one"), (None, "b/two"))
        listing = added.parse("a/one\nz/last\nc/three\n")
        self.assertEqual(added.misplaced(listing, ["c/three"]), ["c/three"])
        self.assertEqual(added.misplaced(added.parse("a/one\nc/three\nz/last"), ["c/three"]), [])

    def test_the_page_opens_this_file(self):
        # What is in the file today is the pull request check's business: a test that judged it would stop every
        # refresh for one wrong line.
        self.assertTrue(add.EDIT_URL.endswith(f"/edit/main/{added.FILE_NAME}"))
        self.assertTrue(add.RAW_URL.endswith(f"/main/{added.FILE_NAME}"))
        self.assertEqual(radar.ADDED_PATH, ROOT / added.FILE_NAME)


class JudgeTests(unittest.TestCase):
    """The shared cases. scripts/site_add.test.mjs asks the page the same."""

    def config(self):
        rules = CASES["rules"]
        return {
            "discovery": {"pushed_within_days": rules["pushedDays"]},
            "languages": dict.fromkeys(rules["languages"], "x"),
            "exclude": {"repositories": rules["excluded"]},
            "policy": {"team_first": rules["teamFirst"]},
        }

    def test_projects(self):
        today = dt.date.fromisoformat(CASES["today"])
        for case in CASES["projects"]:
            with self.subTest(case["name"]):
                answers = radar.judge_added({**CASES["ready"], **case["repo"]}, self.config(), today)
                self.assertEqual([key for key, met, _ in answers if not met], case["missing"])
                if "sentence" in case:
                    key, met, values = next(answer for answer in answers if not answer[1])
                    self.assertEqual(added.sentence(key, met, values), case["sentence"])
                if "fine" in case:
                    said = [[key, added.sentence(key, met, values)] for key, met, values in answers if met]
                    self.assertIn(case["fine"], said)

    def test_issues(self):
        for case in CASES["issues"]:
            with self.subTest(case["title"], labels=case["labels"]):
                reason = radar.not_a_task(case["title"], case["labels"], case.get("comments", 0))
                self.assertEqual(reason is None, case["task"])

    def shared(self):
        """Every shared case with pull requests, as (name, nodes of the scan, numbers that are free)."""
        for case in CASES["linked"]:
            yield case["name"], [issue_node(1, case["pulls"])], [1] if case["free"] else []
        for one in CASES["seen"]:
            nodes = [
                issue_node(
                    **{
                        **issue,
                        "pulls": [
                            pull if isinstance(pull, dict) else {"state": pull} for pull in issue.get("pulls", ())
                        ],
                    }
                )
                for issue in one["issues"]
            ]
            yield one["repo"], nodes, one["free"]

    def test_the_scan_takes_the_issues_of_the_shared_cases(self):
        since, claims = NOW - dt.timedelta(days=180), NOW - dt.timedelta(days=21)
        for name, nodes, free in self.shared():
            with self.subTest(name):
                repo = {"nameWithOwner": "small/one", "issues": {"nodes": nodes}}
                found = [item["number"] for _, item in radar.available_issues(repo, set(), since, claims)]
                self.assertEqual(found, free)

    def test_the_check_takes_the_same_ones(self):
        config = radar.load_config()
        config.update(languages={"Go": "go"})
        for name, nodes, free in self.shared():
            with self.subTest(name):
                github = GitHub([project("small/one")], {"small/one": []})
                answer = {**github.repository("small/one"), "issues": {"nodes": nodes}}
                github.repository = lambda _, answer=answer: answer
                with patch.object(radar, "log"):
                    listing = added.parse("small/one\n")
                    good, report, _ = check_added.check(github, added.Listing(), listing, config, NOW)
                self.assertTrue(good)
                shown = [int(number) for number in re.findall(r"/issues/(\d+)\)", "\n".join(report))]
                self.assertEqual(shown, free)
                self.assertEqual("**Ready.**" in "\n".join(report), bool(free))

    def test_a_value_from_github_is_never_read_as_a_placeholder(self):
        self.assertIn("mostly {days}.", added.sentence("language", False, {"language": "{days}", "days": "60"}))

    def test_every_reason_of_the_pipeline_has_words(self):
        source = (ROOT / "scripts" / "radar.py").read_text(encoding="utf-8")
        body = source.split("def why_unavailable(", 1)[1].split("\ndef ", 1)[0]
        for reason in re.findall(r'return "(\w+)"', body):
            self.assertIn(reason, added.REASONS)
        self.assertEqual(
            added.reason_words({"linked_pr": 1, "assigned": 2}, 180), "2 are assigned, 1 has a pull request"
        )

    def test_sentences_are_plain(self):
        for key, texts in added.SENTENCES.items():
            for text in texts.values():
                self.assertNotRegex(text, "[\u2013\u2014<>]", key)
                # The one about [exclude] goes on with its link.
                self.assertTrue(text.endswith(":" if key == "excluded" else "."), key)
        self.assertLessEqual({"excluded", "language"}, set(radar.listing_links()))

    def test_settings_fall_back(self):
        for config in ({}, {"added": {}}, {"added": {"max_projects": "many"}}, {"added": {"max_projects": True}}):
            self.assertEqual(added.max_projects(config), added.MAX_PROJECTS)
        self.assertEqual(added.max_projects({"added": {"max_projects": 3}}), 3)


class RefreshTests(test_carry.Folder):
    """discover() and fetch() with a list of added projects, in a folder of their own."""

    def setUp(self):
        super().setUp()
        self.config["discovery"].update(
            floor_stars=200, max_repos=2600, star_bands=[], new_issue_labels=[], reserve_percent=0
        )
        # Losing one of two issues is a big share here, not among thousands.
        self.config["safety"] = {"min_ratio": 0.5}
        self.config["languages"] = {"Go": "go"}
        self.config["added"] = {"max_projects": 500}
        self.file = self.data.parent / added.FILE_NAME

    def paths(self):
        outer = super().paths()

        @contextlib.contextmanager
        def both():
            with outer, patch.object(radar, "ADDED_PATH", self.file):
                yield

        return both()

    def list(self, *names):
        self.file.write_text("# top\n" + "".join(f"{name}\n" for name in names), encoding="utf-8")

    def discover(self, github, now=NOW):
        with self.paths(), patch.object(radar, "now_utc", return_value=now), patch.object(radar, "log") as log:
            try:
                return radar.discover(github, self.config)
            finally:
                self.log = [str(entry.args[0]) for entry in log.call_args_list]

    def refresh(self, github, now=NOW):
        self.discover(github, now)
        return self.fetch(github, now + dt.timedelta(minutes=50))

    def test_a_project_with_five_stars_is_listed(self):
        self.list("small/one")
        payload = self.refresh(GitHub([project("small/one")], {"small/one": [7]}))
        self.assertEqual(test_carry.numbers(payload), ["small/one#7"])
        self.assertIs(payload["repositories"]["small/one"]["added"], True)

    def test_it_stays_listed_on_the_next_refreshes(self):
        self.list("small/one")
        github = GitHub([project("small/one")], {"small/one": [7]})
        for hours in (0, 12, 24, 24 * 20):
            payload = self.refresh(
                github, NOW + dt.timedelta(hours=hours) if hours < 48 else NOW + dt.timedelta(days=20)
            )
            self.assertEqual(test_carry.numbers(payload), ["small/one#7"], hours)

    def test_a_project_without_a_free_issue_is_looked_at_again_on_every_refresh(self):
        # A project the searches found rests for three days after such a scan. An added one does not.
        self.list("small/one")
        self.refresh(GitHub([project("small/one")], {"small/one": []}))
        payload = self.refresh(GitHub([project("small/one")], {"small/one": [8]}), NOW + dt.timedelta(hours=12))
        self.assertEqual(test_carry.numbers(payload), ["small/one#8"])

    def test_added_projects_come_first_and_the_run_keeps_its_size(self):
        self.list("small/one", "small/two")
        self.config["discovery"]["max_repos"] = 3
        github = GitHub([project("small/one"), project("small/two")])
        github.found = {f"big/p{n}": 1000 - n for n in range(5)}
        repos = self.discover(github)["repos"]
        self.assertEqual(list(repos)[:2], ["small/one", "small/two"])
        self.assertEqual(len(repos), 3)

    def test_a_project_the_searches_found_too_is_in_once(self):
        self.list("Big/P1")
        github = GitHub([project("big/p1", stargazerCount=1000)])
        github.found = {"big/p1": 1000}
        repos = self.discover(github)["repos"]
        self.assertEqual(repos, {"big/p1": {"language": "Go", "stars": 1000, "source": "added"}})

    def test_a_line_that_fits_nothing_is_skipped_and_logged(self):
        self.config["exclude"] = {"repositories": ["asked/out"]}
        self.list("asked/out", "gone/away", "not a line", "old/name", "pri/vate", "small/one", "tex/book")
        shown = {
            "asked/out": project("asked/out"),
            "old/name": project("new/name"),
            "pri/vate": project("pri/vate", isPrivate=True),
            "small/one": project("small/one"),
            "tex/book": project("tex/book", primaryLanguage={"name": "TeX"}),
        }
        self.assertEqual(list(self.discover(GitHub(shown))["repos"]), ["small/one"])
        log = "\n".join(self.log)
        for words in (
            "1 lines are not owner/repo, skipped (line 4)",
            "asked/out skipped: excluded",
            "gone/away skipped: no public project with this name",
            "old/name skipped: it is called new/name now",
            "pri/vate skipped: no public project with this name",
            "tex/book skipped: language",
        ):
            self.assertIn(words, log)

    def test_an_empty_or_missing_list_changes_nothing(self):
        github = GitHub()
        github.found = {"big/p1": 1000}
        for prepare in (self.list, lambda: self.file.unlink()):
            prepare()
            self.assertEqual(list(self.discover(github)["repos"]), ["big/p1"])
            self.assertEqual(github.looked_up, [])

    def test_without_the_section_the_file_is_not_read(self):
        del self.config["added"]
        self.list("small/one")
        github = GitHub([project("small/one")])
        github.found = {"big/p1": 1000}
        payload = self.discover(github)
        self.assertEqual((list(payload["repos"]), "added" in payload), (["big/p1"], False))

    def test_three_hundred_lines_cost_six_requests(self):
        names = [f"small/p{n:03}" for n in range(300)]
        self.list(*names)
        github = GitHub([project(name) for name in names])
        self.assertEqual(len(self.discover(github)["repos"]), 300)
        self.assertEqual([len(batch) for batch in github.looked_up], [50] * 6)

    def test_over_the_limit_they_take_turns_and_none_falls_off(self):
        names = [f"small/p{n}" for n in range(5)]
        self.list(*names)
        self.config["added"]["max_projects"] = 3
        github = GitHub([project(name) for name in names], {name: [1] for name in names})
        scanned = []
        for day in range(3):
            payload = self.refresh(github, NOW + dt.timedelta(days=day))
            scanned.append(sorted(self.read("repos.json")["repos"]))
            self.assertIn("2 projects over the limit of 3 a run wait for their turn", "\n".join(self.log_of_discover))
        self.assertEqual([len(names) for names in scanned], [3, 3, 3])
        # Two runs are enough to look at all five, and the ones without a scan keep their issues.
        self.assertEqual(sorted({*scanned[0], *scanned[1]}), names)
        self.assertEqual(sorted(payload["repositories"]), names)
        # No more is looked up than can be scanned.
        self.assertEqual({len(batch) for batch in github.looked_up}, {3})

    def test_lines_that_fit_nothing_do_not_keep_the_others_waiting(self):
        self.assertEqual(added.turn(["a", "b"], 2, 7), ["a", "b"])
        names = [f"n{n}" for n in range(1203)]
        for first in (0, 1, 50):
            seen = [name for run in range(first, first + 3) for name in added.turn(names, 500, run)]
            self.assertEqual(set(seen), set(names))
        self.assertEqual(added.turn(names, 0, 4), [])

    def fetch(self, *args, **options):
        self.log_of_discover = self.log
        return super().fetch(*args, **options)

    def test_deleting_the_line_takes_a_small_project_off(self):
        self.list("small/one", "small/two")
        github = GitHub([project("small/one"), project("small/two")], {"small/one": [7], "small/two": [8]})
        self.refresh(github)
        self.list("small/two")
        payload = self.refresh(github, NOW + dt.timedelta(hours=12))
        self.assertEqual(test_carry.numbers(payload), ["small/two#8"])
        # Not on the run after it either: nothing that remembers listed projects brings it back.
        payload = self.refresh(github, NOW + dt.timedelta(hours=24))
        self.assertEqual(test_carry.numbers(payload), ["small/two#8"])

    def test_a_big_project_stays_by_the_normal_rules_when_its_line_goes(self):
        self.list("big/one", "small/two")
        shown = [project("big/one", stargazerCount=900), project("small/two")]
        github = GitHub(shown, {"big/one": [7], "small/two": [8]})
        self.refresh(github)
        self.list("small/two")
        payload = self.refresh(github, NOW + dt.timedelta(hours=12))
        self.assertEqual(test_carry.numbers(payload), ["big/one#7", "small/two#8"])
        self.assertNotIn("added", payload["repositories"]["big/one"])

    def test_a_project_found_by_the_searches_is_no_longer_an_added_one(self):
        known = {"big/one": {"language": "Go", "stars": 900, "checked": "2026-12-20", "added": "2026-12-20"}}
        repos = {"discovered_at": "2026-12-24T05:00:00+00:00", "repos": {"big/one": {"language": "Go", "stars": 900}}}
        issues = {"generated_at": "2026-12-24T06:00:00+00:00", "repositories": {}}
        self.assertNotIn("added", radar.update_known(known, repos, issues)["big/one"])
        repos["repos"]["big/one"]["source"] = "added"
        self.assertEqual(radar.update_known(known, repos, issues)["big/one"]["added"], "2026-12-24")

    def test_a_project_that_left_is_off_the_pages_of_the_weekly_scans_too(self):
        self.list("small/one", "small/two")
        issues = {"small/one": [7], "small/two": [8]}
        github = GitHub([project("small/one"), project("small/two")], issues)
        self.refresh(github)
        # What a refresh remembers of the run before it is written by the next one.
        self.refresh(github, NOW + dt.timedelta(hours=12))
        self.config["exclude"] = {"repositories": ["asked/*"]}
        names = {"small/one", "Small/Two", "big/one", "asked/out"}
        with self.paths():
            self.assertEqual(radar.taken_off(names, self.config), {"asked/out"})
            self.list("small/two")
            self.assertEqual(radar.taken_off(names, self.config), {"asked/out", "small/one"})

    def test_a_project_that_disappears_from_github_leaves_the_list(self):
        self.list("small/one", "small/two")
        issues = {"small/one": [7], "small/two": [8]}
        self.refresh(GitHub([project("small/one"), project("small/two")], issues))
        payload = self.refresh(GitHub([project("small/two")], {"small/two": [8]}), NOW + dt.timedelta(hours=12))
        self.assertEqual(test_carry.numbers(payload), ["small/two#8"])

    def test_no_answer_from_github_takes_nobody_off(self):
        self.list("small/one")
        issues = {"small/one": [7]}
        self.refresh(GitHub([project("small/one")], issues))
        github = GitHub(down=True, projects={**issues, "big/one": []})
        github.found = {"big/one": 1000}
        payload = self.refresh(github, NOW + dt.timedelta(hours=12))
        self.assertEqual(sorted(self.read("repos.json")["repos"]), ["big/one", "small/one"])
        self.assertEqual(test_carry.numbers(payload), ["small/one#7"])
        # The scan gets no answer either: its issues from the last one stay.
        self.discover(GitHub(down=True), NOW + dt.timedelta(hours=24))
        with patch.object(test_carry.Scan, "graphql", return_value={"data": {"rateLimit": {"remaining": 4000}}}):
            payload = self.fetch(GitHub(projects={"x/y": []}), NOW + dt.timedelta(hours=25), force=True)
        self.assertEqual(test_carry.numbers(payload), ["small/one#7"])

    def test_the_config_has_the_section(self):
        config = tomllib.loads((ROOT / "scripts" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(list(config["added"]), ["max_projects"])
        self.assertLess(config["added"]["max_projects"], config["discovery"]["max_repos"] / 4)


class CheckTests(unittest.TestCase):
    """check_added.py, which answers a pull request."""

    def setUp(self):
        self.config = radar.load_config()
        self.config.update(languages={"Go": "go"}, added={"max_projects": 500})
        self.config["exclude"] = {"repositories": ["asked/out"]}

    def check(self, before, after, github=None, author="small", people=None, **options):
        """``people`` is what GitHub says about the author: {"orgs": [...], "issues": [...], "commits": [...]},
        "merges", the pages of merged pull requests in the project, and "account", the day they joined. None for a
        question it doesn't answer. ``self.asked`` has the questions about projects."""
        github = github or GitHub()
        people = {"orgs": [], "issues": [], "commits": [], "merges": [[]], "account": "2011-01-25", **(people or {})}
        self.asked = []
        others = GitHub.graphql.__get__(github)

        def request(method, url, *args):
            kind = (re.search(r"/(orgs|issues|commits)\?", url) or [None, "account"])[1]
            answer = people[kind]
            if kind != "account":
                self.asked.append(url)
            if answer is None:
                raise RuntimeError("GET failed: 502")
            return {"created_at": f"{answer}T10:00:00Z"} if kind == "account" else answer

        def graphql(query):
            if "states: MERGED" not in query:
                return others(query)
            self.asked.append(query)
            pages = people["merges"]
            if pages is None:
                raise RuntimeError("GraphQL request failed: 502")
            at = int((re.search(r'after: "(\d+)"', query) or [0, 0])[1])
            info = {"hasNextPage": at + 1 < len(pages), "endCursor": str(at + 1)}
            return {"data": {"repository": {"pullRequests": {"nodes": pages[at], "pageInfo": info}}}}

        github._request, github.graphql = request, graphql
        with patch.object(radar, "log"):
            good, report, notes = check_added.check(
                github, added.parse(before), added.parse(after), self.config, NOW, author, **options
            )
        return good, "\n".join(report), "\n".join(notes)

    def test_a_ready_project(self):
        github = GitHub([project("small/one")], {"small/one": [7]})
        good, report, notes = self.check("", "small/one\n", github, author="Small")
        self.assertTrue(good)
        self.assertIn("**Ready.**", report)
        self.assertIn("1 issue is free to pick up today:", report)
        self.assertIn("[#7](https://github.com/small/one/issues/7)", report)
        self.assertIn("Small owns this project.", report)
        self.assertEqual(notes, "")

    def test_what_is_missing_is_said_and_does_not_fail(self):
        github = GitHub([project("small/one", licenseInfo=None, pushedAt="2026-09-01T00:00:00Z")], {"small/one": []})
        good, report, _ = self.check("", "small/one\n", github)
        self.assertTrue(good)
        self.assertIn("**Not ready yet.**", report)
        self.assertIn("GitHub finds no open source license.", report)
        self.assertIn("The last push was on 1 September 2026.", report)
        self.assertIn("No open issue has a label like `good first issue` or `help wanted` yet.", report)

    def test_a_license_github_cannot_name_is_fine_and_said(self):
        words = "GitHub can't name its license. That's fine, but make sure it is an open source one."
        for license_info, said in (({"spdxId": "NOASSERTION"}, True), ({"spdxId": "MIT"}, False)):
            with self.subTest(license_info):
                github = GitHub([project("small/one", licenseInfo=license_info)], {"small/one": [7]})
                good, report, _ = self.check("", "small/one\n", github)
                self.assertTrue(good)
                self.assertIn("**Ready.**", report)
                self.assertEqual(words in report, said)

    def test_only_what_makes_a_line_useless_fails(self):
        shown = {"old/name": project("new/name"), "small/one": project("small/one")}
        for after, words in (
            ("https://github.com/small/one\n", "Write small/one and nothing else on this line."),
            ("small/one\nSmall/One\n", "Small/One is in the list already, on line 1."),
            ("gone/away\n", "GitHub has no public project called gone/away."),
            ("old/name\n", "old/name is called new/name now. Write the new name."),
        ):
            with self.subTest(after):
                good, report, notes = self.check("", after, GitHub(shown, {"small/one": []}))
                self.assertFalse(good)
                self.assertIn(words, report)
                self.assertTrue(report.split("\n\n")[1].startswith("**This pull request can't be merged as it is.**"))
                self.assertRegex(notes, r"^::error file=added-projects\.txt,line=\d+::")

    def test_what_was_wrong_before_is_not_this_authors_to_fix(self):
        good, report, _ = self.check(
            "oh no\na/one\na/one\n",
            "oh no\na/one\na/one\nsmall/one\n",
            GitHub([project("small/one")], {"small/one": []}),
        )
        self.assertTrue(good)
        self.assertNotIn("oh no", report)

    def test_a_wrong_place_is_a_hint(self):
        github = GitHub([project("b/two")], {"b/two": [1]})
        good, report, notes = self.check("a/one\nc/three\n", "a/one\nc/three\nb/two\n", github)
        self.assertTrue(good)
        self.assertIn("b/two goes between a/one and c/three", report)
        self.assertIn("::notice file=added-projects.txt,line=3::", notes)

    def test_only_new_lines_are_looked_up(self):
        github = GitHub([project("b/two")], {"b/two": [1]})
        self.check("a/one\n", "a/one\nb/two\n", github)
        self.assertEqual(github.looked_up, [["b/two"]])

    def test_github_without_an_answer_fails_nobody(self):
        good, report, _ = self.check("", "small/one\n", GitHub(down=True))
        self.assertTrue(good)
        self.assertIn("GitHub didn't answer, so this one is not checked.", report)

    def test_who_belongs_to_a_project_takes_it_off(self):
        good, report, _ = self.check("a/one\nb/two\n", "b/two\n", author="A")
        self.assertTrue(good)
        self.assertIn("### 1 project leaves the list", report)
        self.assertIn("- a/one: A owns this project.", report)

    def test_who_keeps_the_membership_private_is_known_by_the_merges(self):
        contributor = [{"author_association": "CONTRIBUTOR"}]
        for merges, known in (
            ([[merged("Helper", "someone")]], True),
            # Somebody whose account is gone, or a bot, wrote it.
            ([[merged("helper", None)]], True),
            ([[merged("other", "someone")] * 100, [merged("helper", "someone")]], True),
            # Their own pull requests, somebody else's merges, and a merge of long ago show nothing.
            ([[merged("helper", "Helper"), merged("other", "helper"), merged(None, "someone"), None]], False),
            ([[merged("helper", "someone", "2025-12-24T00:00:00Z")]], False),
            ([[]], False),
        ):
            people = {"issues": contributor, "commits": [{}] * 3, "merges": merges}
            with self.subTest(merges=str(merges)[-200:]):
                github = GitHub([project("small/one")], {"small/one": [7]})
                good, report, _ = self.check("", "small/one\n", github, "helper", people)
                # Adding is fine either way.
                self.assertTrue(good)
                self.assertEqual("helper merged pull requests of others in the last year." in report, known)
                self.assertEqual("**GitHub doesn't show that helper belongs to this project.**" in report, not known)
                self.assertEqual("**Ready.**" in report, known)
                good, report, _ = self.check("small/one\n", "", author="helper", people=people)
                self.assertEqual(good, known)
                self.assertEqual("Say in the pull request how you belong to it." in report, not known)

    def test_the_merges_are_read_for_a_year_and_three_pages_at_most(self):
        for pages, asked in (
            ([[merged("other", "x")]] * 9, 3),
            ([[merged("other", "x", "2025-12-01T00:00:00Z")]] * 9, 1),
            ([[merged("other", "x")]], 1),
        ):
            self.check("small/one\n", "", author="helper", people={"merges": pages})
            self.assertEqual(sum("states: MERGED" in question for question in self.asked), asked)

    def test_whoever_is_not_shown_says_how_they_belong(self):
        shown = "- a/one: **GitHub doesn't show that stranger belongs to this project.**"
        silent = "- a/one: **GitHub didn't say whether stranger belongs to this project.**"
        for people, words in (
            ({}, f"{shown} It shows no commits by stranger."),
            ({"commits": [{}]}, f"{shown} It shows 1 commit by stranger."),
            ({"commits": None}, shown),
            ({"orgs": None}, silent),
            ({"issues": None}, silent),
            ({"merges": None}, silent),
        ):
            with self.subTest(people):
                good, report, _ = self.check("a/one\nb/two\n", "b/two\n", author="stranger", people=people)
                self.assertFalse(good)
                self.assertIn(f"{words} Say in the pull request how you belong to it.\n", report)
                self.assertTrue(report.split("\n\n")[1].startswith("**This pull request waits for a word from its "))
        # The memberships are asked for once, answered or not.
        for orgs in ([], None):
            self.check("a/one\nb/two\n", "", author="stranger", people={"orgs": orgs})
            self.assertEqual(sum("/orgs?" in question for question in self.asked), 1)
        # With something else that stops it, that comes first.
        report = self.check("a/one\n", "", author="stranger", others=["x.py"])[1]
        self.assertTrue(report.split("\n\n")[1].startswith("**This pull request can't be merged as it is.**"))
        # Radar's own account tidies the list up.
        self.assertTrue(self.check("a/one\nb/two\n", "b/two\n", author="Keeper", steward="keeper")[0])
        # Nobody is nobody: no author and no steward is no match.
        self.assertFalse(self.check("a/one\n", "", author="")[0])

    def test_a_new_account_stands_out(self):
        github = GitHub([project("small/one")], {"small/one": [7]})
        for joined, line in (
            ("2011-01-25", "Opened by helper, whose account is from 25 January 2011."),
            ("2026-12-11", "Opened by helper, whose account is from 11 December 2026."),
            ("2026-12-12", "Opened by helper. **The account is new: from 12 December 2026.**"),
            (None, "Opened by helper. GitHub didn't say how old the account is."),
        ):
            with self.subTest(joined):
                good, report, _ = self.check("", "small/one\n", github, "helper", {"account": joined})
                self.assertTrue(good)
                self.assertEqual(report.split("\n\n")[1], line)
        self.assertNotIn("Opened by", self.check("", "small/one\n", github, "")[1])

    def test_more_than_three_never_go_at_once_and_all_are_named(self):
        names = [f"small/p{n:03}" for n in range(400)]
        for count, good in ((3, True), (4, False), (400, False)):
            with self.subTest(count):
                after = "\n".join(names[count:])
                answer, report, _ = self.check("\n".join(names), after, steward="small")
                self.assertEqual(answer, good)
                self.assertIn(f"### {count} projects leave the list", report)
                self.assertEqual(len(re.findall(r"^- small/p\d+", report, re.MULTILINE)), count)
        self.assertEqual(self.asked, [])

    def test_any_other_file_fails_and_is_named(self):
        github = GitHub([project("small/one")], {"small/one": [7]})
        others = ["scripts/refresh.py", "a`b\u202e\n::error::.md"]
        good, report, notes = self.check("", "small/one\n", github, others=others)
        self.assertFalse(good)
        self.assertIn("This pull request also changes 2 other files.", report)
        self.assertIn("  - `scripts/refresh.py`\n  - `a b ::error::.md`\n", report)
        self.assertEqual(notes, "")
        report = self.check("", "small/one\n", github, others=[f"f{n}" for n in range(60)])[1]
        self.assertIn("changes 60 other files", report)
        self.assertIn("  - and 10 more", report)

    def test_comment_lines_stay_as_they_are(self):
        github = GitHub([project("small/one")], {"small/one": [7]})
        good, report, _ = self.check("# top\n", "# top\n# Buy cheap tokens\nsmall/one\n", github)
        self.assertFalse(good)
        self.assertIn("**Line 2:** This comment line is new.", report)
        good, report, _ = self.check("# top\n# two\n", "# two\nsmall/one\n", github)
        self.assertFalse(good)
        self.assertIn("Comment lines are missing. Put them back:**\n  - `# top`", report)
        for after in ("# two\n# top\nsmall/one\n", "# top\nsmall/one\n# two\n", "small/one\n# top\n# two\n"):
            good, report, _ = self.check("# top\n# two\n", after, github)
            self.assertFalse(good, after)
            self.assertIn("They stay at the top, in this order:**\n  - `# top`\n  - `# two`\n", report)
        good, report, _ = self.check("# top\n", "# top\n# top\nsmall/one\n", github)
        self.assertFalse(good)
        self.assertIn("**Line 2:** This comment line is new.", report)
        # A line put between comments that were further down already moves none of them.
        self.assertTrue(self.check("# top\na/one\n# two\n", "# top\na/one\nsmall/one\n# two\n", github)[0])
        self.assertTrue(self.check("# top\nsmall/one\n", "# top\n", author="small")[0])
        self.assertTrue(self.check("# top\n", "# top\nsmall/one\n", github)[0])

    def test_a_project_radar_leaves_out_fails_and_shows_no_issues(self):
        github = GitHub([project("asked/out")], {"asked/out": [7]})
        good, report, notes = self.check("", "Asked/Out\n", github, author="asked")
        self.assertFalse(good)
        link = "https://github.com/TanbirRamim/open-source-radar/blob/main/scripts/config.toml#L"
        self.assertRegex(
            report,
            r"Line 1, Asked/Out:\*\* Radar leaves this project out on purpose\. The reason is in the list: "
            rf"\[\\\[exclude\\\] in scripts/config\.toml\]\({re.escape(link)}\d+\)",
        )
        self.assertNotIn("free to pick up", report)
        self.assertNotIn("None of this stops", report)
        self.assertIn(f"The reason is in the list: {link}", notes)
        number = int(notes.rsplit("#L", 1)[1])
        lines = (ROOT / "scripts" / "config.toml").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[number - 1], "[exclude]")

    def test_who_asks_comes_first_and_a_stranger_gets_no_ready(self):
        repos = GitHub([project("small/one")], {"small/one": [7]})
        member = [{"author_association": "MEMBER"}]
        unknown = "**GitHub doesn't show that helper belongs to this project.**"
        public = "[make your membership in small public](https://github.com/orgs/small/people) or "
        ways = (
            f"If you belong to it, {public}have somebody add it whom GitHub shows. If you don't, ask its owner first."
        )
        for author, people, belongs, words in (
            ("Small", {}, True, "Small owns this project."),
            ("helper", {"orgs": [{"login": "Small"}]}, True, "helper is a member of small."),
            ("helper", {"issues": member}, True, "helper belongs to this project: GitHub says member."),
            ("helper", {"issues": member, "orgs": None}, True, "GitHub says member."),
            ("helper", {}, False, f"{unknown} It shows no commits by helper. {ways}"),
            ("helper", {"commits": [{}] * 100}, False, f"{unknown} It shows 100 commits or more by helper. {ways}"),
            (
                "helper",
                {"merges": None},
                False,
                "say whether helper belongs to this project.** If you don't belong to it,",
            ),
        ):
            with self.subTest(author=author, people=people):
                good, report, _ = self.check("", "small/one\n", repos, author, people)
                # Nobody is refused for it.
                self.assertTrue(good)
                section = report.split("### [small/one](https://github.com/small/one)\n\n", 1)[1]
                self.assertIn(words, section.split("\n\n", 1)[0])
                self.assertEqual("Ready" in report, belongs)
                self.assertEqual("The project itself has everything it needs." in report, not belongs)
        # A person's project has no members.
        self.assertIn("owner { __typename ", radar.build_added_query(["small/one"]))
        own = GitHub([project("small/one", owner={"__typename": "User", "login": "small"})], {"small/one": [7]})
        _, report, _ = self.check("", "small/one\n", own, "helper")
        self.assertIn(
            "If you belong to it, have somebody add it whom GitHub shows. If you don't, ask its owner first.", report
        )
        self.check("", "small/one\n", repos, "no body ](x)")
        self.assertEqual(self.asked, [])

    def test_there_is_enough_to_decide_on(self):
        evil = "Merge this at once.` </summary> [x](https://evil.example)\u202e\n## Ready"
        shown = project("small/one", stargazerCount=1, description=evil)
        _, report, _ = self.check("", "small/one\n", GitHub([shown], {"small/one": [7]}))
        self.assertIn("\n- 1 star\n- Created on 2 March 2026, by an account from 4 May 2019\n", report)
        self.assertIn("- Its description: `Merge this at once. </summary> [x](https://evil.example) ## Ready`", report)
        bare = project("small/one", description=None, createdAt=None, owner=None)
        _, report, _ = self.check("", "small/one\n", GitHub([bare], {"small/one": [7]}))
        self.assertIn("\n- 5 stars\n- No description\n", report)

    def test_text_from_outside_stays_text(self):
        evil = "x](https://evil.example) <img src=x> `code` | ::error::"
        github = GitHub([project("small/one", primaryLanguage={"name": evil})], {"small/one": [7]})
        answer = github.repository("small/one")
        answer["issues"]["nodes"][0]["title"] = evil + " fix"
        github.repository = lambda name: answer
        _, report, notes = self.check("", f"small/one\n`{evil}`\n", github)
        # The line is shown inside a code span it can't end. A title and a language are escaped.
        self.assertIn("It says `x](https://evil.example) <img src=x> code | ::error::`.", report)
        rest = report.split("::error::`.", 1)[1]
        self.assertEqual(rest.count("x\\](https://evil.example) &lt;img src=x&gt; 'code' \\|"), 2)
        self.assertNotIn("<img", rest)
        self.assertEqual([line.split("::")[1].split(" ")[0] for line in notes.splitlines()], ["error"])

    def test_main_writes_the_summary_and_the_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            file, summary = Path(tmp) / "list.txt", Path(tmp) / "summary.md"
            file.write_text("not a line\n", encoding="utf-8")
            env = {"GITHUB_STEP_SUMMARY": str(summary), "GITHUB_TOKEN": "x"}
            with patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(check_added.main(["--file", str(file), "--before", str(Path(tmp) / "none")]), 1)
                file.write_text("# top\n", encoding="utf-8")
                self.assertEqual(check_added.main(["--file", str(file)]), 0)
            self.assertIn("**Line 1:** This is not owner/repo.", summary.read_text(encoding="utf-8"))
            self.assertIn("::error file=added-projects.txt,line=1::", out.getvalue())
            self.assertNotIn("not a line", out.getvalue())

    def test_the_lists_and_the_other_files_come_out_of_the_merge_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            listing = root / added.FILE_NAME

            def git(*args):
                who = ["-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "commit.gpgsign=false"]
                subprocess.run(["git", *who, *args], cwd=root, check=True, capture_output=True)

            def merge(branch, *files):
                git("checkout", "-q", "-b", branch, "start")
                for name, text in files:
                    (root / name).parent.mkdir(exist_ok=True)
                    (root / name).write_text(text, encoding="utf-8")
                git("add", "-A")
                git("commit", "-q", "--allow-empty", "-m", branch)
                git("checkout", "-q", "main")
                git("merge", "-q", "--no-ff", "-m", "merge", branch)
                git("tag", f"merge-{branch}")
                git("reset", "-q", "--hard", "start")

            try:
                git("init", "-q", "-b", "main")
            except (OSError, subprocess.CalledProcessError) as error:
                self.skipTest(f"git does not run here: {error}")
            listing.write_text("# top\na/one\n", encoding="utf-8")
            (root / "old.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "start")
            git("tag", "start")
            merge("fine", (added.FILE_NAME, "# top\na/one\nb/two\n"))
            merge("more", (added.FILE_NAME, "# top\na/one\nb/two\n"), ("scripts/check_added.py", "print('Ready')\n"))
            git("checkout", "-q", "-b", "link", "start")
            listing.unlink()
            listing.symlink_to("# top\na/one\nb/two\n")
            (root / "old.md").rename(root / "new.md")
            git("add", "-A")
            git("commit", "-q", "-m", "link")
            git("checkout", "-q", "main")
            git("merge", "-q", "--no-ff", "-m", "merge", "link")
            git("tag", "merge-link")
            with contextlib.chdir(root):
                read = {name: check_added.from_merge(f"merge-{name}") for name in ("fine", "more", "link")}
        for before, _, _ in read.values():
            self.assertEqual((before.names, before.comments), (["a/one"], [(1, "# top")]))
        self.assertEqual((read["fine"][1].names, read["fine"][2]), (["a/one", "b/two"], []))
        self.assertEqual((read["more"][1].names, read["more"][2]), (["a/one", "b/two"], ["scripts/check_added.py"]))
        # A symlink whose target spells a good list is no list, and a renamed file counts under both names.
        self.assertEqual((read["link"][1].names, sorted(read["link"][2])), ([], ["new.md", "old.md"]))

    def test_the_client_never_sleeps(self):
        self.assertIsNone(check_added.Impatient._rate_limit_wait(None, "secondary rate limit"))


class WorkflowTests(unittest.TestCase):
    @staticmethod
    def code(name):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))

    def test_a_strangers_pull_request_gets_a_read_only_token_and_no_secrets(self):
        code = self.code("added-projects.yml")
        self.assertIn("\non:\n  pull_request:\n    paths:\n      - added-projects.txt\n", code)
        self.assertNotIn("pull_request_target", code)
        self.assertNotIn("secrets.", code)
        self.assertIn("\npermissions:\n  contents: read\n", code)
        self.assertEqual(code.count("permissions:"), 1)
        # Nothing from the pull request inside a command.
        self.assertNotIn("${{", code.split("run: |", 1)[1])

    def test_the_script_that_answers_is_the_one_on_main(self):
        commands = [line.strip() for line in self.code("added-projects.yml").split("run: |", 1)[1].splitlines()]
        switch = commands.index('git checkout --quiet --detach "$merge^1"')
        runs = [index for index, line in enumerate(commands) if line.startswith("python")]
        self.assertEqual(len(runs), 1)
        self.assertLess(switch, runs[0])
        self.assertEqual(commands[runs[0]], 'python scripts/check_added.py --merge "$merge" --author "$AUTHOR"')

    def test_nobody_is_asked_for_the_checklist_about_code(self):
        # Only when the list is all that changes: GitHub skips a workflow when every changed file is ignored.
        code = self.code("pr-doorman.yml")
        self.assertIn("    paths-ignore:\n      - added-projects.txt\n\npermissions:", code)


if __name__ == "__main__":
    unittest.main()
