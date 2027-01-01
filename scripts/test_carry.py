"""Listed projects that a scan does not get to stay on the list.

A scan checks at most max_repos projects, and more than that have listable issues. The ones a run left out
used to be missing from the data until a later run had room for them: about 550 projects on most refreshes,
with their project pages, cards and badges, although their issues were still free. These tests run the
selection and the fetch against a fake GitHub. The projects a run leaves out keep their issues, they go
first in the next run, the guard against a lost scan still counts only what the scan found, and a card
says "no open beginner issues" only for a project Radar looked at.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import radar
import test_recheck
from pages import projects

ROOT = Path(__file__).resolve().parent.parent
REPO_QUERY = re.compile(r'r(\d+): repository\(owner: "([^"]+)", name: "([^"]+)"\) \{\s+nameWithOwner url')


def at(day, hour=5, minute=17):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.UTC)


def stamp(day, hour=5, minute=17):
    return at(day, hour, minute).isoformat(timespec="seconds")


class Scan:
    """GitHub during a fetch. ``projects`` maps a name to the numbers of its free beginner issues. A name
    that is not in it gets no answer, like a repository GitHub won't show or a batch it dropped."""

    def __init__(self, projects):
        self.projects = projects
        self.asked = []

    def graphql(self, query):
        asked = [(index, f"{owner}/{name}") for index, owner, name in REPO_QUERY.findall(query)]
        self.asked.extend(name for _, name in asked)
        data = {f"r{index}": self.repository(name) for index, name in asked}
        return {"data": {**data, "rateLimit": {"remaining": 4000}}}

    def repository(self, name):
        if name not in self.projects:
            return None
        issue = test_recheck.node()["issue"]
        return {
            "nameWithOwner": name,
            "url": f"https://github.com/{name}",
            "description": "A project",
            "stargazerCount": 900,
            "forkCount": 10,
            "isArchived": False,
            "pushedAt": "2026-12-19T00:00:00Z",
            "primaryLanguage": {"name": "Go"},
            "licenseInfo": {"spdxId": "MIT"},
            "repositoryTopics": {"nodes": []},
            "issues": {
                "nodes": [
                    {
                        **issue,
                        "number": number,
                        "url": f"https://github.com/{name}/issues/{number}",
                        "labels": {"nodes": [{"name": "good first issue"}]},
                    }
                    for number in self.projects[name]
                ]
            },
        }


def repository(name, **fields):
    return {
        "url": f"https://github.com/{name}",
        "description": "A project",
        "stars": 900,
        "forks": 10,
        "language": "Go",
        "license": "MIT",
        "pushed": "2026-12-19",
        "committed": None,
        "topics": [],
        "buckets": [],
        "open_count": 1,
        "policy": {"ai": None, "ai_file": None, "cla": None, "dco": None},
        "contributing": None,
        "guide": None,
        "external_prs": None,
        **fields,
    }


def listed_issue(name, number, **fields):
    return {
        "repo": name,
        "number": number,
        "title": "Fix the parser",
        "url": f"https://github.com/{name}/issues/{number}",
        "labels": ["good first issue"],
        "created": "2026-12-01",
        "updated": "2026-12-19",
        "comments": 0,
        "level": "beginner",
        "kind": "code",
        "maintainer_replied": False,
        "latest_claim_at": None,
        "claim_history_complete": True,
        "closed_pr": False,
        **fields,
    }


def listed(generated_at, projects, **fields):
    """Issue data listing ``projects``: {name: [issue numbers]}, or {name: ([numbers], {repository fields})}."""
    repositories, issues = {}, []
    for name, value in projects.items():
        numbers, extra = value if isinstance(value, tuple) else (value, {})
        repositories[name] = repository(name, open_count=len(numbers), **extra)
        issues.extend(listed_issue(name, number) for number in numbers)
    return {"generated_at": generated_at, "repositories": repositories, "issues": issues, **fields}


def numbers(payload):
    return sorted(radar.issue_key(issue) for issue in payload["issues"])


class Folder(unittest.TestCase):
    """A data folder of its own, and a fetch that reads and writes only there."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.config = radar.load_config()
        self.config["discovery"].update(carry_days=7, pushed_within_days=60)
        self.config["exclude"] = {"repositories": ["asked/out"]}
        self.log = []

    def write(self, name, payload):
        radar.write_json(self.data / name, payload, compact=True)

    def read(self, name):
        return json.loads((self.data / name).read_text(encoding="utf-8"))

    def paths(self):
        return patch.multiple(
            radar,
            ROOT=self.data.parent,
            REPOS_PATH=self.data / "repos.json",
            POLICY_PATH=self.data / "policies.json",
            ISSUES_PATH=self.data / "issues.json",
            KNOWN_PATH=self.data / "known_repos.json",
        )

    def fetch(self, github, now, tracked=None, **options):
        if tracked is not None:
            repos = {name: {"language": "Go", "stars": 900} for name in tracked}
            self.write("repos.json", {"discovered_at": (now - dt.timedelta(minutes=50)).isoformat(), "repos": repos})
        with self.paths(), patch.object(radar, "now_utc", return_value=now), patch.object(radar, "log") as log:
            try:
                return radar.fetch(github, self.config, **options)
            finally:
                self.log = [str(entry.args[0]) for entry in log.call_args_list]


class SelectionOrderTests(unittest.TestCase):
    today = dt.date(2026, 12, 25)
    config: ClassVar[dict] = {"discovery": {"pushed_within_days": 60}, "languages": {"Go": "go"}, "exclude": {}}

    @staticmethod
    def settings(**overrides):
        return {"keep_days": 14, "rest_days": 3, "max_repos": 0, **overrides}

    @staticmethod
    def project(open_count, checked="2026-12-24", stars=500):
        return {
            "language": "Go",
            "stars": stars,
            "checked": checked,
            "listed": checked,
            "pushed": "2026-12-24",
            "open": open_count,
        }

    def select(self, known, waiting=None, **settings):
        return radar.select_repos({}, known, self.config, self.settings(**settings), self.today, waiting)

    def test_the_listed_projects_the_last_run_left_out_are_scanned_first(self):
        known = {
            "owner/big": self.project(9),
            "owner/middle": self.project(5),
            "owner/small": self.project(1),
            "owner/tiny": self.project(1, stars=300),
        }
        chosen, counts = self.select(known, max_repos=2)
        self.assertEqual(list(chosen), ["owner/big", "owner/middle"])
        self.assertEqual((counts["waited"], counts["waiting"], counts["over_cap"]), (0, 0, 2))
        # The run before had no room for the two small ones. Now they go first, the longest wait first.
        waiting = {"owner/small": stamp(24, 17, 50), "owner/tiny": stamp(24, 5, 50)}
        chosen, counts = self.select(known, waiting, max_repos=2)
        self.assertEqual(list(chosen), ["owner/tiny", "owner/small"])
        self.assertEqual((counts["waited"], counts["waiting"], counts["over_cap"]), (2, 0, 2))

    def test_when_the_waiting_ones_do_not_all_fit_the_longest_wait_goes_first(self):
        known = {name: self.project(3) for name in ("owner/a", "owner/b", "owner/c")}
        waiting = {"owner/a": stamp(24, 17, 50), "owner/b": stamp(23, 5, 50), "owner/c": stamp(24, 5, 50)}
        chosen, counts = self.select(known, waiting, max_repos=2)
        self.assertEqual(list(chosen), ["owner/b", "owner/c"])
        self.assertEqual((counts["waited"], counts["waiting"]), (2, 1))

    def test_the_rest_go_by_the_day_of_their_last_check_then_by_open_issues(self):
        known = {
            "owner/many": self.project(9),
            "owner/few": self.project(1, checked="2026-12-22"),
            "owner/some": self.project(4),
        }
        chosen, _ = self.select(known, max_repos=2)
        self.assertEqual(list(chosen), ["owner/few", "owner/many"])

    def test_a_waiting_project_that_is_no_candidate_any_more_is_not_brought_back(self):
        # Waiting is an order among the projects the rules still pick, not a way into the run.
        known = {
            "owner/listed": self.project(2),
            "owner/quiet": {**self.project(2), "pushed": "2026-09-01"},
            "owner/long-ago": self.project(2, checked="2026-12-01"),
        }
        waiting = dict.fromkeys(("owner/quiet", "owner/long-ago", "owner/unknown"), stamp(24, 5, 50))
        chosen, counts = self.select(known, waiting)
        self.assertEqual(list(chosen), ["owner/listed"])
        self.assertEqual((counts["waited"], counts["waiting"]), (0, 0))

    def test_no_listed_project_sits_out_two_runs_in_a_row(self):
        # Ten listed projects and room for six. Picking by open issues alone left the same four small
        # projects out of every run.
        known = {f"owner/p{n}": self.project(10 - n) for n in range(10)}
        waiting: dict[str, str] = {}
        scans = dict.fromkeys(known, 0)
        # Three runs on one day and three on the next: the day of the last check can't tell them apart.
        for run, now in enumerate([at(25, 2), at(25, 11), at(25, 20), at(26, 5), at(26, 14), at(26, 23)]):
            chosen, _ = radar.select_repos({}, known, self.config, self.settings(max_repos=6), now.date(), waiting)
            self.assertEqual(len(chosen), 6)
            self.assertLessEqual(set(waiting), set(chosen), f"run {run}: a project sat out twice in a row")
            # What fetch and the next discover record: a scan for the chosen, the time of their own last
            # scan for the rest.
            for name in chosen:
                known[name]["checked"] = known[name]["listed"] = now.date().isoformat()
                scans[name] += 1
            waiting = {name: waiting.get(name, stamp(24)) for name in known if name not in chosen}
        self.assertGreaterEqual(min(scans.values()), 3)

    def test_discover_hands_the_projects_the_last_fetch_kept_to_the_selection(self):
        class NothingNew:
            def search_repositories(self, query, page, sort="stars"):
                return {"items": []}

            def search_issues(self, query, page):
                return {"items": []}

        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "keep_days": 14,
                "rest_days": 3,
                "max_repos": 2,
            },
            "languages": {"Go": "go"},
            "exclude": {"repositories": []},
        }
        known = {f"owner/{name}": self.project(count) for name, count in (("big", 9), ("middle", 5), ("small", 1))}
        before = listed(
            stamp(24, 17, 50),
            {"owner/big": [1], "owner/middle": [2], "owner/small": ([3], {"scanned_at": stamp(24, 5, 50)})},
        )
        with tempfile.TemporaryDirectory() as tmp:
            paths = {name: Path(tmp) / f"{name}.json" for name in ("repos", "issues", "known")}
            paths["known"].write_text(json.dumps(known), encoding="utf-8")
            paths["issues"].write_text(json.dumps(before), encoding="utf-8")
            with (
                patch.object(radar, "REPOS_PATH", paths["repos"]),
                patch.object(radar, "ISSUES_PATH", paths["issues"]),
                patch.object(radar, "KNOWN_PATH", paths["known"]),
                patch.object(radar, "now_utc", return_value=at(25)),
                patch.object(radar, "log") as log,
            ):
                result = radar.discover(NothingNew(), config)
        self.assertEqual(list(result["repos"]), ["owner/small", "owner/big"])
        lines = [str(entry.args[0]) for entry in log.call_args_list]
        self.assertIn("1 listed projects the last run left out are scanned first; 0 wait once more", lines)

    def test_the_projects_a_fetch_kept_are_read_from_its_data(self):
        payload = listed(stamp(24), {"owner/scanned": [1], "owner/kept": ([2], {"scanned_at": stamp(23)})})
        self.assertEqual(radar.carried_projects(payload), {"owner/kept": stamp(23)})
        for nothing in (None, {}, {"repositories": []}, {"repositories": {"owner/odd": None, "owner/old": {}}}):
            self.assertEqual(radar.carried_projects(nothing), {})

    def test_a_kept_project_keeps_the_dates_of_its_own_scan(self):
        # It is in the issue data, but the fetch got no answer for it: marking it checked or listed
        # again would keep it waiting, and on the list, for ever.
        known = {"owner/kept": self.project(1, checked="2026-12-22")}
        repos = {
            "discovered_at": stamp(24, 4),
            "repos": {"owner/scanned": {"language": "Go", "stars": 900}},
            "fetched": {"owner/scanned": "owner/scanned"},
        }
        payload = listed(stamp(24), {"owner/scanned": [1], "owner/kept": ([2], {"scanned_at": stamp(22)})})
        known = radar.update_known(known, repos, payload)
        self.assertEqual((known["owner/kept"]["checked"], known["owner/kept"]["listed"]), ("2026-12-22", "2026-12-22"))
        self.assertEqual((known["owner/scanned"]["checked"], known["owner/scanned"]["listed"]), ("2026-12-24",) * 2)


class CarryOverTests(Folder):
    def test_a_listed_project_the_scan_did_not_get_to_stays_listed(self):
        before = listed(
            stamp(24, 17, 50),
            {"scanned/again": [1], "left/out": [2, 3], "now/empty": [4], "no/answer": [5]},
        )
        before["issues"][2]["updated"] = "2026-12-24"
        self.write("issues.json", before)
        github = Scan({"scanned/again": [1, 6, 8], "now/empty": [], "brand/new": [7]})
        result = self.fetch(github, at(25), tracked=["scanned/again", "now/empty", "no/answer", "brand/new"])

        self.assertEqual(sorted(result["repositories"]), ["brand/new", "left/out", "no/answer", "scanned/again"])
        self.assertEqual(
            numbers(result),
            [
                "brand/new#7",
                "left/out#2",
                "left/out#3",
                "no/answer#5",
                "scanned/again#1",
                "scanned/again#6",
                "scanned/again#8",
            ],
        )
        # The run had no room for left/out, and GitHub gave no answer for no/answer: both keep what
        # their own last scan found, and say when that was. now/empty answered, and has nothing left.
        for name in ("left/out", "no/answer"):
            self.assertEqual(result["repositories"][name]["scanned_at"], stamp(24, 17, 50))
            self.assertEqual(result["repositories"][name]["url"], f"https://github.com/{name}")
        self.assertEqual(result["repositories"]["left/out"]["open_count"], 2)
        for name in ("scanned/again", "brand/new"):
            self.assertNotIn("scanned_at", result["repositories"][name])
        self.assertEqual(github.asked.count("left/out"), 0)
        # One list, newest update first, whatever scan an issue comes from.
        self.assertEqual(radar.issue_key(result["issues"][0]), "left/out#3")
        self.assertEqual(self.read("issues.json"), result)
        self.assertIn("collected 4 issues from 2 repositories", self.log)
        self.assertIn(
            "kept 3 issues of 2 listed projects this scan did not get to; the list has 7 issues from 4 projects",
            self.log,
        )

    def test_the_scan_of_a_kept_project_stays_its_own_and_ends_after_carry_days(self):
        before = listed(
            stamp(24, 17, 50),
            {
                "scanned/again": [1],
                "kept/before": ([2], {"scanned_at": stamp(23)}),
                "seven/days": ([3], {"scanned_at": stamp(18)}),
                "too/old": ([4], {"scanned_at": stamp(18, 5, 16)}),
                "no/time": ([5], {"scanned_at": "last week"}),
                "from/later": ([6], {"scanned_at": stamp(26)}),
                "gone/quiet": ([7], {"pushed": "2026-10-25"}),
                "still/pushing": ([8], {"pushed": "2026-10-26"}),
                "asked/out": [9],
            },
        )
        self.write("issues.json", before)
        result = self.fetch(Scan({"scanned/again": [1]}), at(25), tracked=["scanned/again"], force=True)
        kept = radar.carried_projects(result)
        self.assertEqual(
            kept,
            {"kept/before": stamp(23), "seven/days": stamp(18), "still/pushing": stamp(24, 17, 50)},
        )
        self.assertEqual(numbers(result), ["kept/before#2", "scanned/again#1", "seven/days#3", "still/pushing#8"])

    def test_an_issue_the_last_recheck_found_taken_is_not_kept(self):
        before = listed(stamp(24, 17, 50), {"scanned/again": [1], "left/out": [2, 3], "all/taken": [9]})
        self.write("issues.json", before)
        checked = stamp(25, 4, 7)
        taken = {
            "left/out#2": {"reason": "pr", "since": checked},
            "all/taken#9": {"reason": "closed", "since": checked},
        }
        self.write("taken.json", {"based_on": stamp(24, 17, 50), "checked_at": checked, "taken": taken})
        result = self.fetch(Scan({"scanned/again": [1]}), at(25), tracked=["scanned/again"], force=True)
        self.assertEqual(numbers(result), ["left/out#3", "scanned/again#1"])
        self.assertEqual(result["repositories"]["left/out"]["open_count"], 1)
        self.assertNotIn("all/taken", result["repositories"])
        # The kept issue was last looked at by that recheck, not by this scan.
        self.assertEqual(result["carried_checked_at"], checked)
        self.assertEqual(self.read("taken.json"), radar.empty_taken(stamp(25)))

    def test_an_issue_that_was_excluded_since_is_not_kept(self):
        self.write("issues.json", listed(stamp(24, 17, 50), {"scanned/again": [1], "left/out": [2, 3]}))
        config = {**radar.load_config(), "exclude": {"repositories": [], "issues": ["Left/Out#2"]}}
        shown = self.read("issues.json")
        repositories, issues = radar.carry_over(shown, {"scanned/again"}, config, at(25))
        self.assertEqual(([issue["number"] for issue in issues], sorted(repositories)), ([3], ["left/out"]))

    def test_without_a_recheck_the_kept_issues_were_last_looked_at_by_the_scan_before(self):
        self.write("issues.json", listed(stamp(24, 17, 50), {"scanned/again": [1, 2, 3], "left/out": [4]}))
        github = Scan({"scanned/again": [1, 2, 3], "left/out": [4]})
        result = self.fetch(github, at(25), tracked=["scanned/again"])
        self.assertEqual(result["carried_checked_at"], stamp(24, 17, 50))
        # And one scan later, still without a recheck and without room for it: no later than that.
        result = self.fetch(github, at(25, 14), tracked=["scanned/again"])
        self.assertEqual(radar.carried_projects(result), {"left/out": stamp(24, 17, 50)})
        self.assertEqual(result["carried_checked_at"], stamp(24, 17, 50))
        # A scan that keeps nothing has nothing older than itself.
        result = self.fetch(github, at(26), tracked=["scanned/again", "left/out"])
        self.assertNotIn("carried_checked_at", result)
        self.assertEqual(radar.carried_projects(result), {})

    def test_the_guard_holds_a_scan_to_the_projects_it_asked_about(self):
        names = [f"owner/p{n}" for n in range(5)]
        before = listed(stamp(24, 17, 50), {name: [1, 2] for name in names})
        self.write("issues.json", before)
        # GitHub answers for one project in five. Keeping the other four would make the list look whole.
        with self.assertRaises(SystemExit) as refused:
            self.fetch(Scan({"owner/p0": [1, 2]}), at(25), tracked=names)
        self.assertIn(
            "2 issues collected, previously 10 in the projects this scan had to check",
            str(refused.exception),
        )
        self.assertEqual(self.read("issues.json"), before)
        # Four were asked and two answered: the one it had no room for is not what is missing.
        with self.assertRaises(SystemExit) as refused:
            self.fetch(Scan({name: [1, 2] for name in names[:2]}), at(25), tracked=names[:4])
        self.assertIn("4 issues collected, previously 8 in the projects this scan had to check", str(refused.exception))
        # A run with room for two of the five, and an answer for both, is an ordinary run: how many
        # projects wait for their turn is not the guard's business.
        result = self.fetch(Scan({name: [1, 2] for name in names[:2]}), at(25), tracked=names[:2])
        self.assertEqual((len(result["issues"]), len(radar.carried_projects(result))), (10, 3))
        # Forcing publishes what there is, with the rest kept.
        result = self.fetch(Scan({"owner/p0": [1, 2]}), at(25, 14), tracked=names, force=True)
        self.assertEqual((len(result["issues"]), len(radar.carried_projects(result))), (10, 4))

    def test_the_guard_counts_a_project_that_was_dropped_without_a_scan_as_lost(self):
        # Most of the list has waited past carry_days: something kept the scans from getting to it.
        before = listed(
            stamp(24, 17, 50),
            {"scanned/again": [1, 2], "too/old": ([3, 4, 5, 6, 7, 8], {"scanned_at": stamp(17)})},
        )
        self.write("issues.json", before)
        with self.assertRaises(SystemExit) as refused:
            self.fetch(Scan({"scanned/again": [1, 2]}), at(25), tracked=["scanned/again"])
        self.assertIn("2 issues collected, previously 8 in the projects this scan had to check", str(refused.exception))
        result = self.fetch(Scan({"scanned/again": [1, 2]}), at(25), tracked=["scanned/again"], force=True)
        self.assertEqual(sorted(result["repositories"]), ["scanned/again"])

    def test_a_test_run_on_some_languages_keeps_nothing(self):
        self.write("issues.json", listed(stamp(24, 17, 50), {"scanned/again": [1], "left/out": [2]}))
        result = self.fetch(Scan({"scanned/again": [1]}), at(25), tracked=["scanned/again"], force=True, carry=False)
        self.assertEqual(sorted(result["repositories"]), ["scanned/again"])
        self.assertNotIn("carried_checked_at", result)
        with (
            patch.object(radar, "fetch", return_value={"repositories": {}}) as fetch,
            patch.object(radar, "GitHub"),
            patch.object(radar, "safe_collect_triage"),
            patch.object(radar, "safe_daily_snapshot"),
        ):
            radar.main(["fetch", "--languages", "Go"])
            self.assertEqual(fetch.call_args.kwargs, {"force": True, "carry": False})
            radar.main(["fetch"])
            self.assertEqual(fetch.call_args.kwargs, {"force": False, "carry": True})

    def test_nothing_is_kept_while_the_setting_is_off(self):
        self.config["discovery"]["carry_days"] = 0
        self.write("issues.json", listed(stamp(24, 17, 50), {"scanned/again": [1], "left/out": [2]}))
        result = self.fetch(Scan({"scanned/again": [1]}), at(25), tracked=["scanned/again"], force=True)
        self.assertEqual(sorted(result["repositories"]), ["scanned/again"])
        self.assertEqual(radar.discovery_settings({"discovery": {}})["carry_days"], 0)
        self.assertGreater(radar.discovery_settings(radar.load_config())["carry_days"], 0)
        # A project that is kept is still one the selection checks again.
        settings = radar.discovery_settings(radar.load_config())
        self.assertLessEqual(settings["carry_days"], settings["keep_days"])


class RotationTests(Folder):
    """The selection and the fetch together, over a few refreshes, as discover() and fetch() run them."""

    def refresh(self, now, github):
        previous = self.read("issues.json")
        known = radar.update_known(self.known, self.read("repos.json"), previous)
        self.known = radar.forget_old(known, now.date())
        chosen, _ = radar.select_repos(
            {}, self.known, self.config, self.settings, now.date(), radar.carried_projects(previous)
        )
        self.write("repos.json", {"discovered_at": (now - dt.timedelta(minutes=50)).isoformat(), "repos": chosen})
        return self.fetch(github, now)

    def test_more_listed_projects_than_a_run_has_room_for_and_none_is_lost(self):
        names = [f"owner/p{n}" for n in range(10)]
        github = Scan({name: [1] for name in names})
        first = at(24)
        self.write("issues.json", listed(first.isoformat(), {name: [1] for name in names}))
        self.write(
            "repos.json",
            {
                "discovered_at": stamp(24, 4),
                "repos": {name: {"language": "Go", "stars": 900} for name in names},
                "fetched": {name: name for name in names},
            },
        )
        self.known = {}
        self.settings = {**radar.discovery_settings(self.config), "max_repos": 7, "reserve_percent": 0}
        kept_before: set[str] = set()
        last_scan = dict.fromkeys(names, first)
        # Three refreshes on one day, then two on the next.
        for now in (at(25, 2), at(25, 11), at(25, 20), at(26, 5), at(26, 14)):
            result = self.refresh(now, github)
            # Room for seven of the ten, and all ten are on the list after every run.
            self.assertEqual(sorted(result["repositories"]), sorted(names))
            self.assertEqual(len(result["issues"]), 10)
            kept = radar.carried_projects(result)
            self.assertEqual(len(kept), 3)
            self.assertFalse(set(kept) & kept_before, "a project was left out of two runs in a row")
            for name in names:
                if name not in kept:
                    last_scan[name] = now
            # Each kept project says when its own last scan was.
            self.assertEqual(kept, {name: last_scan[name].isoformat() for name in kept})
            kept_before = set(kept)


class CheckTimeTests(unittest.TestCase):
    def test_until_a_recheck_the_list_was_last_checked_when_the_kept_issues_were(self):
        scanned, before = stamp(25), stamp(25, 4, 7)
        payload = listed(scanned, {"owner/kept": ([1], {"scanned_at": stamp(24)})}, carried_checked_at=before)
        shown = radar.without_taken(payload, radar.empty_taken(scanned))
        self.assertEqual((shown["generated_at"], shown["checked_at"]), (scanned, before))
        self.assertNotIn("carried_checked_at", shown)
        # The recheck looked at every listed issue, the kept ones too.
        rechecked = {"based_on": scanned, "checked_at": stamp(25, 6, 7), "taken": {}}
        self.assertEqual(radar.without_taken(payload, rechecked)["checked_at"], stamp(25, 6, 7))
        # Nothing kept, or a time that can't be right: the scan is the last check.
        for odd in ({}, {"carried_checked_at": stamp(25, 6)}, {"carried_checked_at": "yesterday"}):
            plain = {**listed(scanned, {"owner/scanned": [1]}), **odd}
            self.assertEqual(radar.without_taken(plain, radar.empty_taken(scanned))["checked_at"], scanned)

    def test_the_recheck_looks_kept_issues_up_like_the_rest(self):
        payload = listed(
            test_recheck.SCANNED,
            {"owner/scanned": [1], "owner/kept": ([2, 3], {"scanned_at": "2026-12-19T17:17:00+00:00"})},
            carried_checked_at="2026-12-20T04:07:00+00:00",
        )

        def answer(targets):
            return {
                "data": {
                    f"i{index}": test_recheck.node(number=number, state="CLOSED")
                    for index, (name, number) in enumerate(targets)
                    if (name, number) == ("owner/kept", 2)
                }
            }

        github = test_recheck.FakeGitHub(answer)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "issues.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with (
                patch.object(radar, "ISSUES_PATH", path),
                patch.object(radar, "now_utc", return_value=test_recheck.NOW),
                patch.object(radar, "log"),
            ):
                result = radar.recheck(github, test_recheck.CONFIG)
                shown = radar.read_listed()
        self.assertEqual(
            sorted(target for batch in github.batches for target in batch),
            [("owner/kept", 2), ("owner/kept", 3), ("owner/scanned", 1)],
        )
        self.assertEqual(result["taken"], {"owner/kept#2": {"reason": "closed", "since": test_recheck.CHECKED}})
        self.assertEqual(numbers(shown), ["owner/kept#3", "owner/scanned#1"])
        self.assertEqual(shown["checked_at"], test_recheck.CHECKED)


class LastLookTests(unittest.TestCase):
    def looks(self, repos, known, scanned, shown):
        """For a scan that ended on the 20th and a recheck of it on the 21st."""
        scanned_at, checked_at = stamp(20), stamp(21, 0, 40)
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            for name, payload in (("repos.json", repos), ("known_repos.json", known)):
                if payload is not None:
                    radar.write_json(data / name, payload)
            with patch.object(radar, "ROOT", Path(tmp)), patch.object(radar, "log"):
                return radar.last_looks(scanned, shown, scanned_at, checked_at)

    def test_the_day_radar_last_looked_and_whether_it_found_nothing(self):
        repos = {
            "discovered_at": stamp(20, 4),
            "repos": {},
            "fetched": {"scan/empty": "scan/empty", "old/name": "New/Name", "still/listed": "still/listed"},
        }
        known = {
            "earlier/empty": {"checked": "2026-12-17", "listed": "2026-12-10"},
            "never/listed": {"checked": "2026-12-16"},
            "left/unchecked": {"checked": "2026-12-12", "listed": "2026-12-12"},
            "scan/empty": {"checked": "2026-12-15", "listed": "2026-12-15"},
            "still/listed": {"checked": "2026-12-19", "listed": "2026-12-19"},
            "no/check": {"listed": "2026-12-01"},
        }
        scanned = {"still/listed": {}, "All/Taken": {}}
        looks = self.looks(repos, known, scanned, {"still/listed": {}})
        self.assertEqual(
            looks,
            {
                # Every listed issue of it was taken when the list was last checked.
                "all/taken": ("2026-12-21", True),
                # The scan behind this data asked about it, under either name, and listed nothing.
                "scan/empty": ("2026-12-20", True),
                "old/name": ("2026-12-20", True),
                "new/name": ("2026-12-20", True),
                # An earlier scan found nothing to list.
                "earlier/empty": ("2026-12-17", True),
                "never/listed": ("2026-12-16", True),
                # Its last scan listed issues, and no run has looked at it since.
                "left/unchecked": ("2026-12-12", False),
            },
        )

    def test_a_list_of_projects_from_another_scan_says_nothing_about_this_one(self):
        known = {"scan/empty": {"checked": "2026-12-15", "listed": "2026-12-15"}}
        # A discovery ran after this scan and its fetch never finished: nobody was asked in this scan.
        later = {"discovered_at": stamp(20, 9), "repos": {}, "fetched": {"scan/empty": "scan/empty"}}
        self.assertEqual(self.looks(later, known, {}, {}), {"scan/empty": ("2026-12-15", False)})
        for odd in (None, [], {"fetched": {"scan/empty": "scan/empty"}}, {"discovered_at": stamp(20, 4)}):
            self.assertEqual(self.looks(odd, known, {}, {}), {"scan/empty": ("2026-12-15", False)})
        self.assertEqual(self.looks(None, None, {}, {}), {})


class CardDateTests(unittest.TestCase):
    TODAY = dt.date(2026, 12, 25)

    def test_a_kept_project_shows_the_day_of_its_own_scan(self):
        self.assertEqual(projects.scan_day({"scanned_at": stamp(23)}, self.TODAY), dt.date(2026, 12, 23))
        for scanned_now in ({}, None, {"scanned_at": None}, {"scanned_at": "last week"}):
            self.assertEqual(projects.scan_day(scanned_now, self.TODAY), self.TODAY)

    def test_a_card_says_no_open_issues_only_when_a_look_found_none(self):
        found_none = projects.card_svg("a/b", None, 0, dt.date(2026, 12, 17))
        self.assertIn("No open beginner issues on Radar right now.", found_none)
        self.assertIn("no open beginner issues on Radar right now. Checked 17 Dec 2026.", found_none)
        self.assertIn(">checked 17 Dec 2026<", found_none)
        unchecked = projects.card_svg("a/b", None, 0, dt.date(2026, 12, 12), found_none=False)
        self.assertNotIn("open beginner issues", unchecked)
        self.assertIn(">Not on Radar&#x27;s list right now.<", unchecked)
        self.assertIn("not on Radar&#x27;s list right now. Checked 12 Dec 2026.", unchecked)
        unknown = projects.card_svg("a/b", None, 0, None, found_none=False)
        self.assertIn(">Not on Radar&#x27;s list right now.<", unknown)
        self.assertNotIn("hecked", unknown)
        for svg in (found_none, unchecked, unknown):
            self.assertEqual(ET.fromstring(svg).get("role"), "img")

    def test_a_listed_card_without_a_date_still_draws(self):
        repo = {"external_prs": {"merged_in_window": 0}, "committed": "2026-12-17"}
        self.assertIn(">17 Dec<", projects.card_svg("a/b", repo, 1, None))


class KeptProjectPagesTests(test_recheck.SiteRender):
    def kept_fixture(self):
        payload = test_recheck.site_fixture()
        payload["repositories"]["keeps/both"]["scanned_at"] = "2026-12-18T17:17:00+00:00"
        payload["carried_checked_at"] = "2026-12-20T04:07:00+00:00"
        return payload

    def test_a_kept_project_says_when_its_own_scan_was(self):
        root = self.render(payload=self.kept_fixture())
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual(data["repositories"]["keeps/both"]["scanned_at"], "2026-12-18T17:17:00+00:00")
        self.assertNotIn("scanned_at", data["repositories"]["loses/one"])
        kept = self.read(root, "site/p/keeps/both/index.html")
        self.assertIn(
            'Radar last read this project\'s full issue list on <time datetime="2026-12-18">18 Dec 2026</time>. '
            "An issue opened since then is not here yet.",
            kept,
        )
        self.assertNotIn("full issue list", self.read(root, "site/p/loses/one/index.html"))
        self.assertIn(">checked 18 Dec 2026<", self.read(root, "site/cards/keeps/both.svg"))
        self.assertIn(">checked 20 Dec 2026<", self.read(root, "site/cards/loses/one.svg"))

    def test_until_a_recheck_the_pages_print_when_the_kept_issues_were_last_looked_at(self):
        root = self.render(payload=self.kept_fixture())
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual(data["generated_at"], test_recheck.SCANNED)
        self.assertEqual(data["checked_at"], "2026-12-20T04:07:00+00:00")
        self.assertNotIn("carried_checked_at", data)
        self.assertIn('<time datetime="2026-12-20T04:07:00+00:00">', self.read(root, "site/beginner/index.html"))
        # It is still a scan, so it is the one the month's archive keeps.
        self.assertTrue((root / "data" / "stats" / "2026-12.json").is_file())
        root = self.render(test_recheck.SITE_TAKEN, payload=self.kept_fixture())
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual(data["checked_at"], test_recheck.CHECKED)
        self.assertFalse((root / "data" / "stats").exists())

    def test_the_first_scan_of_a_new_year_leaves_the_old_month_and_the_old_report_closed(self):
        # The scan kept projects last looked at on 31 December, so until the recheck its pages carry that
        # day. Its numbers are January's, and must not replace what December and the 2026 report ended with.
        scanned = "2027-01-01T00:45:00+00:00"
        payload = self.kept_fixture()
        payload["generated_at"] = scanned
        payload["carried_checked_at"] = "2026-12-31T23:10:00+00:00"
        last_year = json.loads((test_recheck.ROOT / "data" / "reports" / "2026.json").read_text(encoding="utf-8"))
        root = self.render(
            payload=payload, now=dt.datetime.fromisoformat(scanned), data={"reports/2026.json": last_year}
        )
        self.assertIn('<time datetime="2026-12-31T23:10:00+00:00">', self.read(root, "site/beginner/index.html"))
        self.assertEqual(json.loads(self.read(root, "data/reports/2026.json")), last_year)
        self.assertIn(f'datetime="{last_year["generated_at"]}"', self.read(root, "site/report/2026/index.html"))
        self.assertFalse((root / "data" / "stats").exists())

    def test_a_card_of_a_project_off_the_list_carries_the_day_radar_looked_at_it(self):
        later = "2026-12-21T00:40:00+00:00"
        names = ["keeps/both", "loses/one", "loses/all", "scan/empty"]
        root = self.render(
            {**test_recheck.SITE_TAKEN, "checked_at": later},
            now=dt.datetime.fromisoformat(later),
            data={
                # Every project that had a badge once: render_badges() keeps the names.
                "badges.json": ["earlier/empty", "left/unchecked", "long/gone", "loses/all", "scan/empty"],
                "repos.json": {
                    "discovered_at": "2026-12-20T04:20:00+00:00",
                    "repos": {},
                    "fetched": {name: name for name in names},
                },
                "known_repos.json": {
                    "earlier/empty": {"language": "Go", "checked": "2026-12-17", "listed": "2026-12-10"},
                    "left/unchecked": {"language": "Go", "checked": "2026-12-12", "listed": "2026-12-12"},
                },
            },
        )
        none_free = "No open beginner issues on Radar right now."
        for name, day in (("loses/all", "21 Dec"), ("scan/empty", "20 Dec"), ("earlier/empty", "17 Dec")):
            with self.subTest(name):
                card = self.read(root, f"site/cards/{name}.svg")
                self.assertIn(none_free, card)
                self.assertIn(f">checked {day} 2026<", card)
        unchecked = self.read(root, "site/cards/left/unchecked.svg")
        self.assertNotIn(none_free, unchecked)
        self.assertIn("Not on Radar&#x27;s list right now.", unchecked)
        self.assertIn(">checked 12 Dec 2026<", unchecked)
        gone = self.read(root, "site/cards/long/gone.svg")
        self.assertIn("Not on Radar&#x27;s list right now.", gone)
        self.assertNotIn("hecked", gone)
        # A listed project: the day the list was last checked.
        self.assertIn(">checked 21 Dec 2026<", self.read(root, "site/cards/loses/one.svg"))
        # The badge has one text for a project that is off the list, and it is true for all of them.
        for name in ("loses/all", "left/unchecked", "long/gone"):
            self.assertIn(">not listed now</text>", self.read(root, f"site/badges/{name}.svg"))


class WorkflowTests(unittest.TestCase):
    def test_a_full_refresh_reads_the_live_taken_list_before_it_scans(self):
        # fetch() leaves out of the kept projects what the last recheck found taken, and that list is on
        # the site, not in the repository.
        workflow = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
        steps = re.split(r"\n      - ", workflow)
        names = [re.match(r"(?:name: )?(.*)", step).group(1) for step in steps[1:]]
        pull = names.index("Use the taken list of the live site")
        self.assertLess(names.index("Test the pipeline"), pull)
        self.assertLess(pull, names.index("Collect issues"))
        self.assertLess(pull, names.index("Check the listed issues again"))
        step = steps[pull + 1]
        self.assertIn("run: python scripts/refresh.py pull", step)
        self.assertIn("if: ${{ steps.plan.outputs.mode == 'full' || steps.plan.outputs.mode == 'recheck' }}", step)


if __name__ == "__main__":
    unittest.main()
