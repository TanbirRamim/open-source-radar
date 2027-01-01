"""The recheck between full refreshes: the lookup by number, the taken list, and what render does with it.

`radar.py recheck` asks GitHub for every listed issue again and writes data/taken.json; render leaves the
issues in it out of every page, feed, count and data file and prints the time of that check. These tests
run it against a fake GitHub, and build a small site to see that a taken issue is gone everywhere.
"""

from __future__ import annotations

import datetime as dt
import http.client
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

import radar
import test_site_url
import weekly_digest

ROOT = Path(__file__).resolve().parent.parent
SCANNED = "2026-12-20T05:17:00+00:00"
NOW = dt.datetime(2026, 12, 20, 9, 30, tzinfo=dt.UTC)
CHECKED = "2026-12-20T09:30:00+00:00"
UPDATED_SINCE = NOW - dt.timedelta(days=180)
CLAIMED_SINCE = NOW - dt.timedelta(days=21)
LABELS = ["good first issue", "help wanted"]
CONFIG = {
    "issues": {"labels": LABELS, "updated_within_days": 180, "claim_within_days": 21},
    # The real guard is 0.6. The command tests list four issues, so one taken issue is already a quarter.
    "safety": {"min_ratio": 0.3},
}
RESOURCE_LIMIT = {"type": "RESOURCE_LIMITS_EXCEEDED", "message": "Resource limits for this query exceeded."}
TARGET = re.compile(r'i(\d+): repository\(owner: "([^"]+)", name: "([^"]+)"\) \{\s+isArchived\s+issue\(number: (\d+)\)')


def node(**overrides):
    """One repository answer of the recheck query: an open issue nobody has touched."""
    issue = {
        "number": 1,
        "title": "Fix the parser",
        "url": "https://github.com/owner/repo/issues/1",
        "state": "OPEN",
        "createdAt": "2026-12-01T00:00:00Z",
        "updatedAt": "2026-12-19T00:00:00Z",
        "locked": False,
        "author": {"login": "maintainer", "__typename": "User"},
        "comments": {"totalCount": 0, "nodes": []},
        "assignees": {"totalCount": 0},
        "labels": {"totalCount": 1, "nodes": [{"name": "good first issue", "color": "7057ff"}]},
        "timelineItems": {"nodes": []},
        "closedByPullRequestsReferences": {"nodes": []},
    }
    archived = overrides.pop("isArchived", False)
    issue.update(overrides)
    return {"isArchived": archived, "issue": issue}


def reason(answer):
    return radar.taken_reason(answer, LABELS, UPDATED_SINCE, CLAIMED_SINCE)


class FakeGitHub:
    """Answers the budget probe, and every recheck query through ``answer(targets)``."""

    def __init__(self, answer=None, remaining=4000):
        self.answer = answer or (lambda targets: {})
        self.remaining = remaining
        self.batches = []

    def graphql(self, query):
        if "repository(" not in query:
            return {"data": {"rateLimit": {"remaining": self.remaining, "resetAt": "2026-12-20T10:00:00Z"}}}
        targets = [(f"{owner}/{name}", int(number)) for _, owner, name, number in TARGET.findall(query)]
        self.batches.append(targets)
        response = self.answer(targets)
        if isinstance(response, Exception):
            raise response
        data = {f"i{index}": node(number=number) for index, (_, number) in enumerate(targets)}
        data.update(response.get("data") or {})
        self.remaining -= 2
        data["rateLimit"] = {"cost": 2, "remaining": self.remaining, "resetAt": "2026-12-20T10:00:00Z"}
        return {"data": data, **({"errors": response["errors"]} if response.get("errors") else {})}


class DroppedConnectionTests(unittest.TestCase):
    """One dropped connection used to end a whole refresh after 40 minutes (run 181, 2026-12-17)."""

    class CutShort(io.BytesIO):
        def read(self, *args):
            raise http.client.IncompleteRead(b'{"data": {"r0"', 6629)

    def ask(self, answers):
        with (
            patch("radar.urllib.request.urlopen", side_effect=answers) as urlopen,
            patch("radar.time.sleep") as sleep,
        ):
            try:
                return radar.GitHub("test-token").graphql("query {}"), urlopen, sleep
            except RuntimeError as error:
                return error, urlopen, sleep

    def test_a_body_that_stops_short_is_asked_for_again(self):
        result, urlopen, sleep = self.ask([self.CutShort(), io.BytesIO(b'{"ok": true}')])
        self.assertEqual(result, {"ok": True})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_a_reset_connection_and_half_a_json_document_are_asked_for_again(self):
        answers = [
            ConnectionResetError(54, "Connection reset by peer"),
            io.BytesIO(b'{"data": {"r0"'),
            io.BytesIO(b"{}"),
        ]
        result, urlopen, sleep = self.ask(answers)
        self.assertEqual(result, {})
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_a_server_that_hangs_up_without_answering_is_asked_again(self):
        result, _, _ = self.ask([http.client.RemoteDisconnected("closed"), io.BytesIO(b'{"ok": true}')])
        self.assertEqual(result, {"ok": True})

    def test_it_still_gives_up_after_six_tries(self):
        result, urlopen, sleep = self.ask([self.CutShort() for _ in range(6)])
        self.assertIsInstance(result, RuntimeError)
        self.assertIn("IncompleteRead", str(result))
        self.assertEqual(urlopen.call_count, 6)
        self.assertEqual(sleep.call_args_list, [call(1), call(2), call(4), call(8), call(16)])

    def test_an_error_page_that_cannot_be_read_is_still_a_server_error(self):
        broken = HTTPError("https://api.github.com/graphql", 502, "Bad Gateway", {}, self.CutShort())
        result, urlopen, _ = self.ask([broken, io.BytesIO(b'{"ok": true}')])
        self.assertEqual(result, {"ok": True})
        self.assertEqual(urlopen.call_count, 2)


class IssueQueryTests(unittest.TestCase):
    def test_each_issue_is_asked_for_by_number_under_its_own_alias(self):
        query = radar.build_issue_query([("owner/repo", 12), ('we"ird/na.me', 7)])
        self.assertIn('i0: repository(owner: "owner", name: "repo") {', query)
        self.assertIn("issue(number: 12) {", query)
        self.assertIn('i1: repository(owner: "we\\"ird", name: "na.me") {', query)
        self.assertIn("issue(number: 7) {", query)
        self.assertTrue(query.rstrip().endswith("rateLimit { cost remaining resetAt }\n}"))

    def test_it_reads_what_the_listing_rules_read(self):
        # The recheck judges with issue_is_available and not_a_task, so it needs every issue field the core
        # query gives them. A field added there has to be added here too.
        core = radar.build_repo_query(["owner/repo"], ["good first issue"], 1)
        selection = core[core.index("number title") : core.index("rateLimit")]
        fields = set(re.findall(r"\b[A-Za-z_]+\b", selection)) - {"nodes", "on", "first", "last", "itemTypes"}
        for known in ("number", "title", "locked", "author", "comments", "assignees", "labels", "timelineItems"):
            self.assertIn(known, fields, "the core query changed shape; this test reads it wrong")
        query = radar.build_issue_query([("owner/repo", 1)])
        missing = sorted(field for field in fields if not re.search(rf"\b{field}\b", query))
        self.assertEqual(missing, [])

    def test_it_also_reads_what_only_matters_for_a_listed_issue(self):
        query = radar.build_issue_query([("owner/repo", 1)])
        self.assertIn("isArchived", query)
        self.assertRegex(query, r"\bstate\b")
        # As many comments as GitHub gives for the same points: with fewer, a few replies under a claim push
        # it out of sight, and an issue the last recheck found taken comes back as free.
        self.assertIn("comments(last: 10)", query)
        self.assertIn("closedByPullRequestsReferences(first: 5, includeClosedPrs: true) { nodes { state } }", query)


class RecheckGapsTests(unittest.TestCase):
    def test_not_found_is_an_answer_and_a_resource_limit_is_a_gap(self):
        response = {
            "errors": [
                {"type": "NOT_FOUND", "path": ["i0"], "message": "Could not resolve to a Repository"},
                {"type": "NOT_FOUND", "path": ["i1", "issue"], "message": "Could not resolve to an Issue"},
                {**RESOURCE_LIMIT, "path": ["i2", "issue", "comments", "nodes", 0, "author"]},
                {**RESOURCE_LIMIT, "path": ["i2", "issue", "timelineItems", "nodes", 1, "source", "state"]},
                {"type": "FORBIDDEN", "path": ["i3"], "message": "Resource protected by organization SAML enforcement"},
                {"type": "NOT_FOUND", "path": ["i9"], "message": "outside this batch"},
            ]
        }
        self.assertEqual(radar.recheck_gaps(response, 5), ({0, 1}, {3}, {2}))

    def test_an_error_without_a_path_hits_every_issue(self):
        response = {"errors": [{"message": "Something went wrong while executing your query."}]}
        self.assertEqual(radar.recheck_gaps(response, 3), (set(), set(), {0, 1, 2}))

    def test_a_gap_wins_over_not_found_on_the_same_issue(self):
        response = {
            "errors": [{"type": "NOT_FOUND", "path": ["i0", "issue"]}, {**RESOURCE_LIMIT, "path": ["i0", "issue"]}]
        }
        self.assertEqual(radar.recheck_gaps(response, 1), (set(), set(), {0}))

    def test_no_errors_no_gaps(self):
        self.assertEqual(radar.recheck_gaps({"data": {}}, 4), (set(), set(), set()))


class RecheckIssuesTests(unittest.TestCase):
    def targets(self, count):
        return [(f"owner/repo{index}", index + 1) for index in range(count)]

    def run_recheck(self, github, count, budget=None):
        with patch.object(radar, "log"):
            return radar.recheck_issues(github, self.targets(count), {"remaining": 4000} if budget is None else budget)

    def test_issues_go_out_fifty_to_a_query(self):
        github = FakeGitHub()
        answers = self.run_recheck(github, 120)
        self.assertEqual([len(batch) for batch in github.batches], [50, 50, 20])
        self.assertEqual(len(answers), 120)

    def test_a_partial_answer_is_asked_for_again_in_a_smaller_batch(self):
        def answer(targets):
            if len(targets) == 50:
                # GitHub gave up on two issues of the big batch: their comments came back null.
                return {
                    "data": {"i3": node(number=4, comments=None), "i40": node(number=41, timelineItems=None)},
                    "errors": [
                        {**RESOURCE_LIMIT, "path": ["i3", "issue", "comments", "nodes", 0, "author"]},
                        {**RESOURCE_LIMIT, "path": ["i40", "issue", "timelineItems", "nodes", 0, "source", "state"]},
                    ],
                }
            return {"data": {"i0": node(number=4, assignees={"totalCount": 1})}}

        github = FakeGitHub(answer)
        answers = self.run_recheck(github, 50)
        self.assertEqual([len(batch) for batch in github.batches], [50, 2])
        self.assertEqual(github.batches[1], [("owner/repo3", 4), ("owner/repo40", 41)])
        self.assertEqual(len(answers), 50)
        # The verdict comes from the complete second answer, not from the first one with holes in it.
        self.assertEqual(reason(answers[("owner/repo3", 4)]), "assigned")
        self.assertIsNone(reason(answers[("owner/repo40", 41)]))

    def test_the_batch_shrinks_down_to_one_issue_and_then_gives_up_on_it(self):
        def answer(targets):
            stuck = [index for index, target in enumerate(targets) if target == ("owner/repo7", 8)]
            return {"errors": [{**RESOURCE_LIMIT, "path": [f"i{index}", "issue", "comments"]} for index in stuck]}

        github = FakeGitHub(answer)
        answers = self.run_recheck(github, 50)
        self.assertEqual([len(batch) for batch in github.batches], [50, 1, 1, 1])
        self.assertEqual(len(answers), 49)
        self.assertNotIn(("owner/repo7", 8), answers)

    def test_an_issue_github_cannot_find_is_answered_with_none(self):
        def answer(targets):
            return {
                "data": {"i0": None, "i1": {"isArchived": False, "issue": None}},
                "errors": [{"type": "NOT_FOUND", "path": ["i0"]}, {"type": "NOT_FOUND", "path": ["i1", "issue"]}],
            }

        github = FakeGitHub(answer)
        answers = self.run_recheck(github, 3)
        self.assertEqual(len(github.batches), 1)
        self.assertIsNone(answers[("owner/repo0", 1)])
        self.assertIsNone(answers[("owner/repo1", 2)])
        self.assertEqual(reason(answers[("owner/repo0", 1)]), "gone")

    def test_a_null_answer_without_an_error_is_asked_for_again(self):
        calls = []

        def answer(targets):
            calls.append(targets)
            return {"data": {"i1": None}} if len(calls) == 1 else {}

        answers = self.run_recheck(FakeGitHub(answer), 3)
        self.assertEqual(calls[1], [("owner/repo1", 2)])
        self.assertEqual(len(answers), 3)

    def test_a_repository_github_will_not_show_gets_no_answer_and_no_second_try(self):
        github = FakeGitHub(lambda targets: {"data": {"i0": None}, "errors": [{"type": "FORBIDDEN", "path": ["i0"]}]})
        answers = self.run_recheck(github, 2)
        self.assertEqual(len(github.batches), 1)
        self.assertEqual(list(answers), [("owner/repo1", 2)])

    def test_it_stops_when_the_shared_budget_runs_low(self):
        github = FakeGitHub(remaining=1003)
        with self.assertRaisesRegex(radar.RecheckStopped, "999 GraphQL points left"):
            self.run_recheck(github, 200, {"remaining": 1003})
        # 1,003 and 1,001 were enough for two queries; at 999 the third was never sent.
        self.assertEqual(len(github.batches), 2)

    def test_it_stops_when_github_says_the_rate_limit_is_used_up(self):
        github = FakeGitHub(
            lambda targets: {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}
        )
        with self.assertRaisesRegex(radar.RecheckStopped, "rate limit"):
            self.run_recheck(github, 10)

    def test_one_failed_request_is_tried_again_smaller_and_three_stop_the_run(self):
        failures = iter([RuntimeError("POST failed: 502")])
        github = FakeGitHub(lambda targets: next(failures, {}))
        answers = self.run_recheck(github, 50)
        self.assertEqual([len(batch) for batch in github.batches], [50, 25, 25])
        self.assertEqual(len(answers), 50)

        down = FakeGitHub(lambda targets: RuntimeError("POST failed: timed out"))
        with self.assertRaisesRegex(radar.RecheckStopped, "3 requests failed"):
            self.run_recheck(down, 200)
        self.assertEqual(len(down.batches), 3)


class TakenReasonTests(unittest.TestCase):
    def test_an_untouched_issue_is_still_free(self):
        self.assertIsNone(reason(node()))

    def test_gone_closed_pull_request_assigned_claimed(self):
        claim = {
            "totalCount": 1,
            "nodes": [
                {
                    "createdAt": "2026-12-20T08:00:00Z",
                    "body": "Can I work on this?",
                    "authorAssociation": "NONE",
                    "author": {"login": "newcomer", "__typename": "User"},
                }
            ],
        }
        cases = {
            "gone": None,
            "closed": node(state="CLOSED"),
            "pr": node(timelineItems={"nodes": [{"source": {"state": "OPEN"}}]}),
            "assigned": node(assignees={"totalCount": 1}),
            "claimed": node(comments=claim),
        }
        for expected, answer in cases.items():
            with self.subTest(expected):
                self.assertEqual(reason(answer), expected)
        self.assertEqual(reason({"isArchived": False, "issue": None}), "gone")

    @staticmethod
    def said(*bodies, by="MEMBER", earlier=0, **overrides):
        """An answer whose thread ends with these comments, after ``earlier`` ones nobody fetched."""
        nodes = [
            {
                "createdAt": f"2026-12-19T{hour:02}:00:00Z",
                "body": body,
                "authorAssociation": by,
                "author": {"login": "someone", "__typename": "User"},
            }
            for hour, body in enumerate(bodies)
        ]
        return node(comments={"totalCount": earlier + len(nodes), "nodes": nodes}, **overrides)

    def test_a_beginner_issue_on_hold_is_not_free_and_a_help_wanted_one_stays(self):
        # issue_is_available() doesn't know about this rule; the scan asks told_to_wait() next to it.
        hold = "Please hold off on this one until the new parser lands."
        self.assertEqual(reason(self.said(hold)), "other")
        help_wanted = {"totalCount": 1, "nodes": [{"name": "help wanted", "color": "x"}]}
        self.assertIsNone(reason(self.said(hold, labels=help_wanted)))
        self.assertIsNone(reason(self.said(hold, "This is unblocked now, go ahead.")))

    def test_a_thread_that_says_the_work_is_done_is_not_free(self):
        self.assertEqual(reason(self.said("This is already fixed on main, thanks!")), "other")
        self.assertIsNone(reason(self.said("This is already fixed on main, thanks!", by="NONE")))

    def test_a_beginner_label_on_a_standing_thread_counts_all_its_comments(self):
        self.assertIsNone(reason(self.said("Nice.", earlier=radar.STANDING_THREAD_COMMENTS - 2)))
        self.assertEqual(reason(self.said("Nice.", earlier=radar.STANDING_THREAD_COMMENTS - 1)), "other")

    def test_a_claim_nine_comments_back_still_counts(self):
        # The scan's thread pass reads ten comments. A recheck that read fewer would free what it took out.
        self.assertEqual(radar.RECHECK_COMMENTS, radar.THREAD_COMMENTS)
        talk = ["Can I work on this?", *["Any news from the reporter about the locale?"] * 9]
        self.assertEqual(reason(self.said(*talk, by="NONE")), "claimed")

    def test_a_pull_request_set_to_close_the_issue_counts_when_the_timeline_no_longer_shows_it(self):
        # freeCodeCamp/freeCodeCamp#70497: the open pull request is older than the last 20 timeline events.
        self.assertEqual(reason(node(closedByPullRequestsReferences={"nodes": [{"state": "OPEN"}]})), "pr")
        self.assertEqual(reason(node(closedByPullRequestsReferences={"nodes": [None, {"state": "MERGED"}]})), "pr")
        self.assertIsNone(reason(node(closedByPullRequestsReferences={"nodes": [{"state": "CLOSED"}]})))
        self.assertIsNone(reason(node(timelineItems={"nodes": [{"source": {"state": "CLOSED"}}]})))

    def test_the_most_final_reason_is_the_one_given(self):
        busy = {"assignees": {"totalCount": 2}, "timelineItems": {"nodes": [{"subject": {"state": "MERGED"}}]}}
        self.assertEqual(reason(node(state="CLOSED", **busy)), "closed")
        self.assertEqual(reason(node(**busy)), "pr")

    def test_other_covers_the_rest_of_the_listing_rules(self):
        cases = {
            "locked": node(locked=True),
            "archived project": node(isArchived=True),
            "quiet for 180 days": node(updatedAt="2026-06-01T00:00:00Z"),
            "newcomer label removed": node(labels={"totalCount": 1, "nodes": [{"name": "bug"}]}),
            "now waiting on the reporter": node(
                labels={"totalCount": 2, "nodes": [{"name": "good first issue"}, {"name": "needs info"}]}
            ),
        }
        for name, answer in cases.items():
            with self.subTest(name):
                self.assertEqual(reason(answer), "other")

    def test_labels_match_in_any_case_and_an_unread_label_gets_the_benefit_of_the_doubt(self):
        self.assertIsNone(reason(node(labels={"totalCount": 1, "nodes": [{"name": "Good First Issue"}]})))
        many = [{"name": f"area/{index}"} for index in range(20)]
        self.assertIsNone(reason(node(labels={"totalCount": 23, "nodes": many})))
        self.assertEqual(reason(node(labels={"totalCount": 20, "nodes": many})), "other")


class TakenListTests(unittest.TestCase):
    keys = frozenset({"owner/repo#1", "owner/repo#2"})

    def taken(self, **overrides):
        base = {
            "based_on": SCANNED,
            "checked_at": CHECKED,
            "taken": {"owner/repo#1": {"reason": "pr", "since": "2026-12-20T08:30:00+00:00"}},
        }
        base.update(overrides)
        return base

    def problem(self, payload):
        return radar.taken_problem(payload, SCANNED, self.keys, NOW)

    def test_a_good_list_has_no_problem(self):
        self.assertIsNone(self.problem(self.taken()))
        self.assertIsNone(self.problem(radar.empty_taken(SCANNED)))

    def test_a_list_made_from_another_scan_is_refused(self):
        self.assertIn("made from the scan", self.problem(self.taken(based_on="2026-12-19T17:17:00+00:00")))

    def test_only_listed_issues_and_known_reasons_pass(self):
        entry = {"reason": "pr", "since": CHECKED}
        self.assertIn("not a listed issue", self.problem(self.taken(taken={"other/repo#9": entry})))
        for bad in ({"reason": "bored", "since": CHECKED}, {"reason": "pr"}, {**entry, "note": "x"}, "pr", None):
            with self.subTest(bad):
                self.assertIn("no reason this version knows", self.problem(self.taken(taken={"owner/repo#1": bad})))

    def test_times_have_to_make_sense(self):
        self.assertIn("not a time", self.problem(self.taken(checked_at="soon")))
        self.assertIn("not a time", self.problem(self.taken(checked_at="2026-12-20T09:30:00")))
        self.assertIn("earlier than the scan", self.problem(self.taken(checked_at="2026-12-20T05:00:00+00:00")))
        self.assertIn("in the future", self.problem(self.taken(checked_at="2026-12-20T10:00:00+00:00")))
        for since in ("2026-12-20T05:00:00+00:00", "2026-12-20T09:31:00+00:00", "yesterday", 5):
            with self.subTest(since):
                entry = {"owner/repo#1": {"reason": "pr", "since": since}}
                self.assertIn("first seen taken", self.problem(self.taken(taken=entry)))

    def test_anything_that_is_not_the_three_fields_is_refused(self):
        for bad in (None, [], "taken", {}, {"based_on": SCANNED, "checked_at": CHECKED}, self.taken(extra=1)):
            with self.subTest(bad):
                self.assertIn("not an object with", self.problem(bad))
        self.assertIn("taken is not an object", self.problem(self.taken(taken=["owner/repo#1"])))


class RecheckCommandTests(unittest.TestCase):
    """radar.recheck end to end, on a data folder of its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.issues = [
            {"repo": "owner/one", "number": 1, "title": "A"},
            {"repo": "owner/one", "number": 2, "title": "B"},
            {"repo": "owner/two", "number": 3, "title": "C"},
            {"repo": "owner/two", "number": 3, "title": "C, listed twice after a rename"},
            {"repo": "owner/two", "number": 4, "title": "D"},
        ]
        repositories = {"owner/one": {"open_count": 2}, "owner/two": {"open_count": 3}}
        self.write("issues.json", {"generated_at": SCANNED, "repositories": repositories, "issues": self.issues})
        for target, value in (("ISSUES_PATH", self.data / "issues.json"), ("now_utc", lambda: NOW)):
            patcher = patch.object(radar, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, payload):
        (self.data / name).write_text(json.dumps(payload), encoding="utf-8")

    def saved(self):
        path = self.data / "taken.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def recheck(self, github, config=CONFIG, **options):
        with patch.object(radar, "log") as log:
            result = radar.recheck(github, config, **options)
        return result, " | ".join(str(entry.args[0]) for entry in log.call_args_list)

    def test_it_writes_what_is_taken_with_the_time_and_the_scan_it_belongs_to(self):
        def answer(targets):
            taken = {("owner/one", 2): node(number=2, state="CLOSED"), ("owner/two", 3): None}
            data = {f"i{index}": taken[target] for index, target in enumerate(targets) if target in taken}
            errors = [{"type": "NOT_FOUND", "path": [f"i{targets.index(('owner/two', 3))}", "issue"]}]
            return {"data": data, "errors": errors}

        github = FakeGitHub(answer)
        result, log = self.recheck(github)
        # Four lookups for five rows: the issue listed twice is asked about once.
        self.assertEqual(github.batches, [[("owner/one", 1), ("owner/one", 2), ("owner/two", 3), ("owner/two", 4)]])
        self.assertEqual(
            result,
            {
                "based_on": SCANNED,
                "checked_at": CHECKED,
                "taken": {
                    "owner/one#2": {"reason": "closed", "since": CHECKED},
                    "owner/two#3": {"reason": "gone", "since": CHECKED},
                },
            },
        )
        self.assertEqual(self.saved(), result)
        self.assertIsNone(radar.taken_problem(result, SCANNED, {radar.issue_key(issue) for issue in self.issues}, NOW))
        self.assertIn("2 of 4 listed issues are taken (1 closed, 1 gone)", log)
        self.assertIn("1 requests, 2 GraphQL points", log)

    def test_a_pull_request_named_by_a_done_comment_is_looked_up_like_in_the_scan(self):
        # A maintainer wrote "Fixed in #12". When #12 was closed without merging the scan keeps the issue, and
        # the recheck right after it must not take it out for not knowing what #12 is.
        def github(state):
            fake = FakeGitHub(lambda targets: {"data": {"i0": TakenReasonTests.said("Fixed in #12.")}}, remaining=4000)
            ask, asked = fake.graphql, []

            def graphql(query):
                if "issueOrPullRequest" not in query:
                    return ask(query)
                asked.append(query)
                return {"data": {"look0": {"n12": {"state": state}}}}

            fake.graphql = graphql
            return fake, asked

        fake, asked = github("CLOSED")
        result, _ = self.recheck(fake)
        self.assertEqual(result["taken"], {})
        self.assertEqual(len(asked), 1)
        self.assertIn('repository(owner: "owner", name: "one") { n12: issueOrPullRequest(number: 12)', asked[0])
        result, _ = self.recheck(github("MERGED")[0])
        self.assertEqual(result["taken"], {"owner/one#1": {"reason": "other", "since": CHECKED}})

    def test_the_first_time_an_issue_was_seen_taken_is_kept_and_a_freed_issue_comes_back(self):
        earlier = "2026-12-20T07:30:00+00:00"
        self.write(
            "taken.json",
            {
                "based_on": SCANNED,
                "checked_at": "2026-12-20T08:30:00+00:00",
                "taken": {
                    "owner/one#1": {"reason": "claimed", "since": earlier},
                    "owner/one#2": {"reason": "assigned", "since": earlier},
                },
            },
        )
        # #1 went from a claim comment to an open pull request; #2 was unassigned again; #4 is newly taken.
        states = {
            1: node(number=1, timelineItems={"nodes": [{"source": {"state": "OPEN"}}]}),
            4: node(number=4, locked=True),
        }
        github = FakeGitHub(
            lambda targets: {"data": {f"i{i}": states[n] for i, (_, n) in enumerate(targets) if n in states}}
        )
        result, _ = self.recheck(github)
        self.assertEqual(
            result["taken"],
            {
                "owner/one#1": {"reason": "pr", "since": earlier},
                "owner/two#4": {"reason": "other", "since": CHECKED},
            },
        )

    def test_a_list_from_an_older_scan_is_not_carried_over(self):
        stale = {"based_on": "2026-12-19T17:17:00+00:00", "checked_at": "2026-12-19T20:00:00+00:00"}
        self.write("taken.json", {**stale, "taken": {"owner/one#1": {"reason": "pr", "since": stale["checked_at"]}}})
        result, _ = self.recheck(FakeGitHub())
        self.assertEqual(result, {"based_on": SCANNED, "checked_at": CHECKED, "taken": {}})

    def test_under_a_thousand_points_it_asks_nothing_and_keeps_the_list(self):
        before = {"based_on": SCANNED, "checked_at": "2026-12-20T08:30:00+00:00", "taken": {}}
        self.write("taken.json", before)
        github = FakeGitHub(remaining=999)
        result, log = self.recheck(github)
        self.assertIsNone(result)
        self.assertEqual(github.batches, [])
        self.assertEqual(self.saved(), before)
        self.assertIn("stopped early, 999 GraphQL points left", log)
        self.assertIn("Keeping the list checked 2026-12-20T08:30:00+00:00", log)

    def test_an_issue_without_a_complete_answer_is_hidden_and_too_many_keep_the_old_list(self):
        def answer(targets):
            stuck = [index for index, target in enumerate(targets) if target == ("owner/two", 4)]
            return {"errors": [{**RESOURCE_LIMIT, "path": [f"i{index}", "issue"]} for index in stuck]}

        with patch.object(radar, "RECHECK_MAX_UNANSWERED", 0.5):
            result, log = self.recheck(FakeGitHub(answer))
        self.assertEqual(result["taken"], {"owner/two#4": {"reason": "other", "since": CHECKED}})
        self.assertIn("1 of them because GitHub gave no complete answer", log)

        (self.data / "taken.json").unlink()
        result, log = self.recheck(FakeGitHub(answer))
        self.assertIsNone(result)
        self.assertIsNone(self.saved())
        self.assertIn("no complete answer for 1 of 4 issues", log)

    def test_a_result_that_empties_the_list_is_not_believed(self):
        everything_gone = FakeGitHub(
            lambda targets: {
                "data": {f"i{index}": None for index in range(len(targets))},
                "errors": [{"type": "NOT_FOUND", "path": [f"i{index}"]} for index in range(len(targets))],
            }
        )
        config = {**CONFIG, "safety": {"min_ratio": 0.6}}
        result, log = self.recheck(everything_gone, config)
        self.assertIsNone(result)
        self.assertIsNone(self.saved())
        self.assertIn("4 of 4 issues look taken, which would leave under 60% of the list", log)
        result, _ = self.recheck(everything_gone, config, hide_any_number=True)
        self.assertEqual(len(result["taken"]), 4)

    def test_force_is_for_a_scan_and_leaves_the_limit_of_a_recheck_alone(self):
        for flags, expected in ((["--force"], False), (["--hide-any-number"], True), ([], False)):
            with (
                self.subTest(flags),
                patch.object(radar, "load_config", return_value=CONFIG),
                patch.object(radar, "recheck", return_value=None) as recheck,
                patch.dict(os.environ, {"GITHUB_OUTPUT": "", "GITHUB_TOKEN": "test-token"}),
            ):
                self.assertEqual(radar.main(["recheck", *flags]), 0)
                self.assertEqual(recheck.call_args.kwargs, {"hide_any_number": expected})

    def test_the_command_tells_the_workflow_whether_there_is_a_new_list(self):
        output = self.data / "output.txt"
        for remaining, expected in ((4000, "rechecked=true\n"), (500, "rechecked=true\nrechecked=false\n")):
            with (
                patch.object(radar, "GitHub", return_value=FakeGitHub(remaining=remaining)),
                patch.object(radar, "load_config", return_value=CONFIG),
                patch.object(radar, "log"),
                patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "GITHUB_TOKEN": "test-token"}),
            ):
                self.assertEqual(radar.main(["recheck"]), 0)
            self.assertEqual(output.read_text(encoding="utf-8"), expected)


def site_fixture():
    """Three projects: one keeps both issues, one loses one of two, one loses its only issue."""

    def repository(name, language="Python", open_count=1):
        return {
            "url": f"https://github.com/{name}",
            "language": language,
            "buckets": ["devtools"],
            "stars": 900,
            "policy": {},
            "description": f"The {name} project",
            "open_count": open_count,
            "license": "MIT",
            "topics": [],
        }

    def issue(repo, number, title, level="beginner"):
        return {
            "repo": repo,
            "number": number,
            "title": title,
            "url": f"https://github.com/{repo}/issues/{number}",
            "labels": ["good first issue"] if level == "beginner" else ["help wanted"],
            "created": "2026-12-18",
            "updated": "2026-12-19",
            "comments": 0,
            "level": level,
            "maintainer_replied": False,
        }

    return {
        "generated_at": SCANNED,
        "repositories": {
            "keeps/both": repository("keeps/both", open_count=2),
            "loses/one": repository("loses/one", open_count=2),
            "loses/all": repository("loses/all", language="Go"),
        },
        "issues": [
            issue("keeps/both", 1, "Keep the first"),
            issue("keeps/both", 2, "Keep the second", level="help-wanted"),
            issue("loses/one", 3, "Still free here"),
            issue("loses/one", 4, "Taken by a pull request"),
            issue("loses/all", 5, "The only one and now closed"),
        ],
    }


# What a recheck of site_fixture() found, plus one entry for an issue that is not listed.
SITE_TAKEN = {
    "based_on": SCANNED,
    "checked_at": CHECKED,
    "taken": {
        "loses/one#4": {"reason": "pr", "since": "2026-12-20T08:30:00+00:00"},
        "loses/all#5": {"reason": "closed", "since": CHECKED},
        "never/listed#9": {"reason": "gone", "since": CHECKED},
    },
}


class SiteRender(unittest.TestCase):
    """render, on a copy of the site in a folder of its own. Also used by test_carry.py."""

    def render(self, taken=None, now=NOW, payload=None, data=None):
        """Render ``payload`` (site_fixture() when None) with the taken list and any other data files
        given as {name: content}. Returns the folder; the log lines are in ``self.log``."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "data").mkdir()
        (root / "data" / "issues.json").write_text(json.dumps(payload or site_fixture()), encoding="utf-8")
        if taken is not None:
            (root / "data" / "taken.json").write_text(json.dumps(taken), encoding="utf-8")
        for name, content in (data or {}).items():
            (root / "data" / name).parent.mkdir(exist_ok=True)
            (root / "data" / name).write_text(json.dumps(content), encoding="utf-8")
        shutil.copy(ROOT / "README.md", root / "README.md")
        # Only what the repository tracks: a local render leaves its output in site/, and an old stats
        # month or project page from it would look like something this render wrote.
        built = {Path(path).name for path in test_site_url.generated_site_paths()} | {"index.html"}
        shutil.copytree(
            ROOT / "site", root / "site", ignore=lambda folder, names: built if folder == str(ROOT / "site") else ()
        )
        with (
            patch.object(radar, "ROOT", root),
            patch.object(radar, "ISSUES_PATH", root / "data" / "issues.json"),
            patch.object(radar, "SITE_DATA_PATH", root / "site" / "data" / "issues.json"),
            patch.object(radar, "now_utc", return_value=now),
            patch.object(radar, "log") as log,
        ):
            radar.render(radar.load_config())
        self.log = " | ".join(str(entry.args[0]) for entry in log.call_args_list)
        return root

    @staticmethod
    def read(root, path):
        return (root / path).read_text(encoding="utf-8")


class RenderWithTakenTests(SiteRender):
    """With and without a taken list next to the issue data."""

    def test_a_taken_issue_is_gone_from_every_list_and_count(self):
        root = self.render(SITE_TAKEN)
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual([issue["number"] for issue in data["issues"]], [1, 2, 3])
        # A project that lost an issue counts one fewer, and one that lost its last issue is not listed.
        self.assertEqual(sorted(data["repositories"]), ["keeps/both", "loses/one"])
        self.assertEqual(data["repositories"]["loses/one"]["open_count"], 1)
        self.assertEqual(data["repositories"]["keeps/both"]["open_count"], 2)
        self.assertEqual(data["headline"]["beginner"], 2)
        self.assertEqual(data["headline"]["issues"], 3)
        self.assertEqual(data["headline"]["projects"], 2)
        listed = json.loads(self.read(root, "site/data/listed.json"))
        self.assertEqual(listed["repos"], ["keeps/both", "loses/one"])
        self.assertEqual(listed["languages"], {"python": "Python"})
        # Every project with a page of its own is named, so the chips on /contributor/ never lead to a page
        # that went with its last free issue.
        pages = {path.parent.relative_to(root / "site" / "p").as_posix() for path in root.glob("site/p/*/*/index.html")}
        self.assertEqual(set(listed["pages"]), pages)
        self.assertEqual(listed["pages"], ["keeps/both", "loses/one"])
        dealt = json.loads(self.read(root, "site/data/session.json"))
        self.assertEqual(
            [(issue["repo"], issue["number"]) for issue in dealt["issues"]], [("keeps/both", 1), ("loses/one", 3)]
        )
        self.assertEqual(sorted(dealt["repositories"]), ["keeps/both", "loses/one"])

        gone = ("https://github.com/loses/one/issues/4", "https://github.com/loses/all/issues/5")
        kept = "https://github.com/loses/one/issues/3"
        # Where an issue shows by its link, the one still free is there and the two taken ones are not.
        for path in (
            "site/feeds/all.xml",
            "site/feeds/python.xml",
            "site/beginner/python/index.html",
            "site/p/loses/one/index.html",
            "issues/by-language/python.md",
        ):
            with self.subTest(path):
                text = self.read(root, path)
                self.assertIn(kept, text)
                for url in gone:
                    self.assertNotIn(url, text)
        self.assertFalse((root / "site" / "p" / "loses" / "all" / "index.html").exists())
        self.assertFalse((root / "site" / "beginner" / "go" / "index.html").exists())
        self.assertNotIn("loses/all", self.read(root, "projects/README.md"))
        self.assertIn(
            "2 free beginner issues in 2 projects",
            self.read(root, "site/index.html").replace("<b>", "").replace("</b>", ""),
        )
        self.assertIn("**2** free beginner issues in **2** projects", self.read(root, "README.md"))

    def test_the_time_of_the_check_is_the_time_the_pages_print(self):
        root = self.render(SITE_TAKEN)
        data = json.loads(self.read(root, "site/data/issues.json"))
        # The scan time stays what it was: it says which scan the list belongs to.
        self.assertEqual(data["generated_at"], SCANNED)
        self.assertEqual(data["checked_at"], CHECKED)
        self.assertEqual(data["headline"]["checked"], CHECKED)
        listed = json.loads(self.read(root, "site/data/listed.json"))
        self.assertEqual((listed["generated_at"], listed["checked_at"]), (SCANNED, CHECKED))
        # /session/ deals by this time, and a link has to deal the same list at every recheck in between.
        self.assertEqual(json.loads(self.read(root, "site/data/session.json"))["generated_at"], SCANNED)
        stamp = f'<time datetime="{CHECKED}">20 Dec 2026, 09:30 UTC</time>'
        for path in ("site/feeds/index.html", "site/beginner/index.html", "site/beginner/python/index.html"):
            with self.subTest(path):
                self.assertIn(stamp, self.read(root, path))
                self.assertNotIn(f'datetime="{SCANNED}"', self.read(root, path))
        self.assertIn("checked 20 Dec 2026, 09:30 UTC", self.read(root, "README.md"))
        self.assertIn(
            "<lastBuildDate>Sun, 20 Dec 2026 09:30:00 +0000</lastBuildDate>", self.read(root, "site/feeds/all.xml")
        )
        self.assertIn(f'data-ago="{CHECKED}"', self.read(root, "site/index.html"))

    def test_the_months_archive_keeps_a_scan_not_a_recheck(self):
        # "One scan a month is kept as it was." A recheck commits nothing, so a month it started would be
        # rebuilt from every runner's checkout until a full refresh replaced it.
        root = self.render()
        self.assertTrue((root / "data" / "stats" / "2026-12.json").is_file())
        self.assertTrue((root / "site" / "stats" / "2026-12" / "index.html").is_file())
        root = self.render(SITE_TAKEN)
        self.assertTrue((root / "site" / "stats" / "index.html").is_file())
        self.assertFalse((root / "data" / "stats").exists())
        # The first check of a new month, before that month's first scan.
        new_year = "2027-01-01T00:40:00+00:00"
        root = self.render({**SITE_TAKEN, "checked_at": new_year}, now=dt.datetime.fromisoformat(new_year))
        self.assertEqual(json.loads(self.read(root, "site/stats/stats.json"))["generated_at"], new_year)
        self.assertFalse((root / "data" / "stats").exists())
        self.assertFalse((root / "site" / "stats" / "2027-01").exists())
        self.assertNotIn("stats/2027-01/", self.read(root, "site/sitemap.xml"))

    def test_the_list_the_pages_were_built_with_is_published_next_to_the_data(self):
        root = self.render(SITE_TAKEN)
        published = json.loads(self.read(root, "site/data/taken.json"))
        # Without the entry for an issue that is not listed: what is published passes the strict check.
        self.assertEqual(sorted(published["taken"]), ["loses/all#5", "loses/one#4"])
        self.assertEqual((published["based_on"], published["checked_at"]), (SCANNED, CHECKED))
        keys = {radar.issue_key(issue) for issue in site_fixture()["issues"]}
        self.assertIsNone(radar.taken_problem(published, SCANNED, keys, NOW))

    def test_without_a_list_the_scan_is_shown_as_it_is(self):
        root = self.render()
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual(len(data["issues"]), 5)
        self.assertEqual(data["checked_at"], SCANNED)
        self.assertEqual(json.loads(self.read(root, "site/data/taken.json")), radar.empty_taken(SCANNED))
        self.assertIn("https://github.com/loses/one/issues/4", self.read(root, "site/feeds/all.xml"))

    def test_a_list_made_from_another_scan_is_set_aside(self):
        root = self.render({**SITE_TAKEN, "based_on": "2026-12-19T17:17:00+00:00"})
        data = json.loads(self.read(root, "site/data/issues.json"))
        self.assertEqual(len(data["issues"]), 5)
        self.assertEqual(data["checked_at"], SCANNED)
        self.assertIn("ignoring taken.json: it was made from the scan of", self.log)

    def test_a_broken_list_is_set_aside_too(self):
        for broken in ("{not json", '{"based_on": 1}', "[]"):
            with self.subTest(broken):
                folder = tempfile.TemporaryDirectory()
                self.addCleanup(folder.cleanup)
                path = Path(folder.name) / "issues.json"
                path.with_name("taken.json").write_text(broken, encoding="utf-8")
                with patch.object(radar, "ISSUES_PATH", path), patch.object(radar, "log") as log:
                    self.assertEqual(radar.read_taken(SCANNED, site_fixture()["issues"]), radar.empty_taken(SCANNED))
                log.assert_called_once()

    def test_the_weekly_digest_reads_the_list_with_the_recheck_applied(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "issues.json"
        path.write_text(json.dumps(site_fixture()), encoding="utf-8")
        path.with_name("taken.json").write_text(json.dumps(SITE_TAKEN), encoding="utf-8")
        with patch.object(radar, "ISSUES_PATH", path), patch.object(radar, "now_utc", return_value=NOW):
            listed = radar.read_listed()
        self.assertEqual([issue["number"] for issue in listed["issues"]], [1, 2, 3])
        self.assertEqual(listed["checked_at"], CHECKED)
        with patch.object(radar, "ISSUES_PATH", path.with_name("missing.json")):
            self.assertIsNone(radar.read_listed())
        # And that is what the digest picks from.
        with (
            patch.object(radar, "ISSUES_PATH", path),
            patch.object(radar, "now_utc", return_value=NOW),
            patch.object(weekly_digest, "pick", return_value=[]) as pick,
            patch("builtins.print"),
        ):
            self.assertEqual(weekly_digest.main(["--dry-run"]), 0)
        self.assertEqual(pick.call_args.args[0], listed)


class FullRefreshStartsEmptyTests(unittest.TestCase):
    def test_fetch_writes_an_empty_list_for_the_new_scan(self):
        repo = {
            "nameWithOwner": "owner/repo",
            "url": "https://github.com/owner/repo",
            "description": "A project",
            "stargazerCount": 900,
            "forkCount": 10,
            "isArchived": False,
            "pushedAt": "2026-12-19T00:00:00Z",
            "primaryLanguage": {"name": "Python"},
            "licenseInfo": {"spdxId": "MIT"},
            "repositoryTopics": {"nodes": []},
            "issues": {"nodes": [{**node(number=7)["issue"], "labels": {"nodes": [{"name": "good first issue"}]}}]},
        }

        class Scan:
            def graphql(self, query):
                return {"data": {"r0": repo, "rateLimit": {"remaining": 4000}}}

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data"
            radar.write_json(data / "repos.json", {"repos": {"owner/repo": {"language": "Python"}}})
            # What the last recheck of the old scan found: it must not survive into the new one.
            old = {"based_on": "2026-12-19T17:17:00+00:00", "checked_at": "2026-12-20T04:00:00+00:00"}
            radar.write_json(
                data / "taken.json", {**old, "taken": {"owner/repo#7": {"reason": "pr", "since": old["checked_at"]}}}
            )
            with (
                patch.multiple(
                    radar,
                    ROOT=Path(tmp),
                    REPOS_PATH=data / "repos.json",
                    POLICY_PATH=data / "policies.json",
                    ISSUES_PATH=data / "issues.json",
                ),
                patch.object(radar, "now_utc", return_value=NOW),
                patch.object(radar, "log"),
            ):
                result = radar.fetch(Scan(), radar.load_config(), force=True)
            self.assertEqual([issue["number"] for issue in result["issues"]], [7])
            self.assertEqual(
                json.loads((data / "taken.json").read_text(encoding="utf-8")),
                {"based_on": CHECKED, "checked_at": CHECKED, "taken": {}},
            )


if __name__ == "__main__":
    unittest.main()
