"""Unit tests for the pure parts of the radar pipeline: python -m unittest discover scripts"""

import datetime as dt
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unicodedata
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import MappingProxyType
from typing import ClassVar
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError, URLError
from urllib.parse import unquote

import chrome
import radar


class ClockTests(unittest.TestCase):
    def test_now_utc_returns_a_timezone_aware_utc_datetime(self):
        value = radar.now_utc()

        self.assertIsInstance(value, dt.datetime)
        self.assertIsNotNone(value.tzinfo)
        self.assertEqual(value.utcoffset(), dt.timedelta(0))

    def test_now_utc_can_be_compared_with_github_timestamps(self):
        # GitHub sends "Z" timestamps; mixing naive and aware datetimes would raise TypeError here.
        before = radar.iso_to_datetime(dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
        value = radar.now_utc()
        self.assertLessEqual(before, value)
        self.assertLess(value - before, dt.timedelta(minutes=1))


class GitHubRequestTests(unittest.TestCase):
    url = "https://api.github.com/graphql"

    def http_error(self, status, headers=None):
        return HTTPError(self.url, status, "error", headers or {}, io.BytesIO(b"request failed"))

    def test_retry_after_header_is_honored(self):
        error = self.http_error(429, {"Retry-After": "7"})
        response = io.BytesIO(b'{"ok": true}')
        with (
            patch("radar.urllib.request.urlopen", side_effect=[error, response]) as urlopen,
            patch("radar.time.sleep") as sleep,
        ):
            self.assertEqual(radar.GitHub("test-token").graphql("query {}"), {"ok": True})

        sleep.assert_called_once_with(8.0)
        self.assertEqual(urlopen.call_count, 2)
        for args in urlopen.call_args_list:
            request = args.args[0]
            self.assertEqual(request.full_url, self.url)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.data, b'{"query": "query {}"}')
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            self.assertEqual(args.kwargs, {"timeout": 60})

    def test_remembers_when_the_limit_behind_the_last_answer_resets(self):
        class Answer(io.BytesIO):
            headers: ClassVar[dict] = {"X-RateLimit-Reset": "1798799102", "X-RateLimit-Remaining": "0"}

        github = radar.GitHub("test-token")
        self.assertIsNone(github.rate_limit_reset)
        with patch("radar.urllib.request.urlopen", side_effect=[Answer(b'{"ok": true}'), io.BytesIO(b"{}")]):
            github.graphql("query {}")
            self.assertEqual(github.rate_limit_reset, 1798799102.0)
            # An answer without the header (or without headers at all) leaves nothing to wait for.
            github.graphql("query {}")
            self.assertIsNone(github.rate_limit_reset)
        # Nor does a value that is no point in time: waiting until "nan" would be no wait at all.
        for headers in (
            {"X-RateLimit-Reset": "later"},
            {"X-RateLimit-Reset": "nan"},
            {"X-RateLimit-Reset": "inf"},
            {},
            None,
        ):
            with self.subTest(headers=headers):
                self.assertIsNone(radar.GitHub._reset_header(headers))

    def test_primary_rate_limit_waits_until_reset(self):
        error = self.http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "130"})
        with patch("radar.time.time", return_value=100):
            self.assertEqual(radar.GitHub._rate_limit_wait(error), 32.0)
        with patch("radar.time.time", return_value=140):
            self.assertEqual(radar.GitHub._rate_limit_wait(error), 1.0)

    def test_secondary_rate_limit_without_headers_uses_fallback(self):
        error = self.http_error(429)
        self.assertEqual(radar.GitHub._rate_limit_wait(error), 60.0)

    def test_secondary_rate_limit_403_is_detected_from_the_message(self):
        error = self.http_error(403)
        self.assertEqual(radar.GitHub._rate_limit_wait(error, "You have exceeded a secondary rate limit."), 60.0)
        self.assertIsNone(radar.GitHub._rate_limit_wait(error, "Resource not accessible by integration"))

    def test_forbidden_without_rate_limit_is_not_retried(self):
        error = HTTPError(self.url, 403, "error", {}, io.BytesIO(b"Bad credentials"))
        with (
            patch("radar.urllib.request.urlopen", side_effect=error) as urlopen,
            patch("radar.time.sleep") as sleep,
            self.assertRaisesRegex(RuntimeError, "403 Bad credentials"),
        ):
            radar.GitHub("test-token").graphql("query {}")

        urlopen.assert_called_once()
        sleep.assert_not_called()

    def test_transient_http_and_network_failures_back_off_then_recover(self):
        failures = [self.http_error(503), URLError("offline"), io.BytesIO(b'{"ok": true}')]
        with (
            patch("radar.urllib.request.urlopen", side_effect=failures) as urlopen,
            patch("radar.time.sleep") as sleep,
        ):
            self.assertEqual(radar.GitHub("test-token").graphql("query {}"), {"ok": True})

        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_permanent_http_error_is_not_retried(self):
        with (
            patch("radar.urllib.request.urlopen", side_effect=self.http_error(404)) as urlopen,
            patch("radar.time.sleep") as sleep,
            self.assertRaisesRegex(RuntimeError, "404 request failed"),
        ):
            radar.GitHub("test-token").graphql("query {}")

        urlopen.assert_called_once()
        sleep.assert_not_called()

    def test_retry_budget_is_bounded(self):
        failures = [self.http_error(503) for _ in range(6)]
        with (
            patch("radar.urllib.request.urlopen", side_effect=failures) as urlopen,
            patch("radar.time.sleep") as sleep,
            self.assertRaisesRegex(RuntimeError, "503 request failed"),
        ):
            radar.GitHub("test-token").graphql("query {}")

        self.assertEqual(urlopen.call_count, 6)
        self.assertEqual(sleep.call_args_list, [call(1), call(2), call(4), call(8), call(16)])


class JsonHelpersTests(unittest.TestCase):
    def test_read_json_returns_default_when_file_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            default = {"fallback": True}
            path = Path(tmp) / "missing.json"

            self.assertEqual(radar.read_json(path, default), default)

    def test_write_json_creates_missing_parent_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "folders" / "data.json"

            radar.write_json(path, {"ok": True})

            self.assertTrue(path.parent.is_dir())
            self.assertTrue(path.is_file())

    def test_write_json_indents_sorts_keys_and_ends_with_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"

            radar.write_json(path, {"z": 2, "a": 1})

            self.assertEqual(path.read_text(encoding="utf-8"), '{\n  "a": 1,\n  "z": 2\n}\n')

    def test_write_json_compact_omits_separator_spaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"

            radar.write_json(path, {"z": [1, 2], "a": 3}, compact=True)

            self.assertEqual(path.read_text(encoding="utf-8"), '{"a":3,"z":[1,2]}\n')

    def test_write_json_preserves_non_ascii_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"

            radar.write_json(path, {"name": "Café"})

            contents = path.read_text(encoding="utf-8")
            self.assertIn('"Café"', contents)
            self.assertNotIn("\\u00e9", contents)

    def test_write_json_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            payload = {"items": [1, "two"], "enabled": True, "name": "Café"}

            for compact in (False, True):
                with self.subTest(compact=compact):
                    radar.write_json(path, payload, compact=compact)
                    self.assertEqual(radar.read_json(path, None), payload)

    def test_a_write_that_stops_halfway_leaves_the_old_file(self):
        # The adopt step has a time limit. A cut file would be committed and the page would have no list.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.json"
            radar.write_json(path, {"old": True})
            with self.assertRaises(TypeError):
                radar.write_json(path, {"new": [1, 2, object()]})
            self.assertEqual(radar.read_json(path, None), {"old": True})
            self.assertEqual([found.name for found in Path(tmp).iterdir()], ["data.json"])

    def test_git_ignores_a_data_file_that_is_still_being_written(self):
        # A killed job can't clean up, and the refresh runs `git add data`.
        ignored = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".*.json.tmp", ignored)


def issue(**overrides):
    base = {
        "number": 1,
        "title": "Fix it",
        "updatedAt": "2026-09-01T00:00:00Z",
        "locked": False,
        "assignees": {"totalCount": 0},
        "timelineItems": {"nodes": []},
    }
    base.update(overrides)
    return base


SINCE = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
CLAIM_SINCE = dt.datetime(2026, 9, 1, tzinfo=dt.UTC)


def comment(body, **overrides):
    base = {"body": body, "createdAt": "2026-09-10T00:00:00Z"}
    base.update(overrides)
    return base


class LinkedPRStatesTests(unittest.TestCase):
    def test_issue_without_timeline_items_returns_no_states(self):
        self.assertEqual(radar.linked_pr_states({}), [])

    def test_null_nodes_are_skipped(self):
        timeline = {
            "nodes": [
                None,
                {"subject": {"state": "CLOSED"}},
                None,
                {"source": {"state": "OPEN"}},
                None,
            ]
        }
        self.assertEqual(radar.linked_pr_states(issue(timelineItems=timeline)), ["CLOSED", "OPEN"])

    def test_subject_and_source_prs_return_states_in_order(self):
        timeline = {"nodes": [{"subject": {"state": "OPEN"}}, {"source": {"state": "MERGED"}}]}
        self.assertEqual(radar.linked_pr_states(issue(timelineItems=timeline)), ["OPEN", "MERGED"])

    def test_nodes_without_state_are_skipped(self):
        timeline = {
            "nodes": [
                {"subject": {"state": "OPEN"}},
                {"subject": {"title": "PR without a state"}},
                {},
                {"source": {"title": "Another PR without a state"}},
                {"source": {"state": "MERGED"}},
            ]
        }
        self.assertEqual(radar.linked_pr_states(issue(timelineItems=timeline)), ["OPEN", "MERGED"])

    def test_mention_from_another_issue_keeps_issue_available(self):
        # The query only selects PullRequest fields, so an issue that merely
        # mentions this one comes back as an empty source and must not hide it.
        timeline = {"nodes": [{"source": {}}, {"subject": {}}]}
        self.assertEqual(radar.linked_pr_states(issue(timelineItems=timeline)), [])
        self.assertTrue(radar.issue_is_available(issue(timelineItems=timeline), SINCE))


class MaintainerReplyTests(unittest.TestCase):
    def test_owner_member_and_collaborator_comments_count_as_replies(self):
        for association in ("OWNER", "MEMBER", "COLLABORATOR"):
            with self.subTest(association=association):
                nodes = [comment("Happy to help", authorAssociation=association)]
                self.assertIs(radar.has_maintainer_reply(issue(comments={"nodes": nodes})), True)

    def test_other_associations_do_not_count_as_replies(self):
        for association in ("CONTRIBUTOR", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR", "NONE", "owner", "", None):
            with self.subTest(association=association):
                nodes = [comment("Happy to help", authorAssociation=association, author={"login": "owner"})]
                self.assertIs(radar.has_maintainer_reply(issue(comments={"nodes": nodes})), False)

    def test_missing_null_and_empty_comments_return_false(self):
        for item in (
            {},
            {"comments": None},
            {"comments": {}},
            {"comments": {"nodes": None}},
            {"comments": {"nodes": []}},
        ):
            with self.subTest(issue=item):
                self.assertIs(radar.has_maintainer_reply(item), False)

    def test_missing_associations_and_null_nodes_are_skipped(self):
        nodes = [None, {}, comment("No association"), comment("No association", authorAssociation=None)]
        self.assertIs(radar.has_maintainer_reply(issue(comments={"nodes": nodes})), False)
        nodes.insert(1, comment("Happy to help", authorAssociation="MEMBER"))
        self.assertIs(radar.has_maintainer_reply(issue(comments={"nodes": nodes})), True)


class AvailabilityTests(unittest.TestCase):
    def test_open_unassigned_recent_issue_is_available(self):
        self.assertTrue(radar.issue_is_available(issue(), SINCE))

    def test_assigned_issue_is_not_available(self):
        self.assertFalse(radar.issue_is_available(issue(assignees={"totalCount": 1}), SINCE))

    def test_open_or_merged_linked_pr_hides_issue(self):
        for state in ("OPEN", "MERGED"):
            timeline = {"nodes": [{"source": {"state": state}}]}
            self.assertFalse(radar.issue_is_available(issue(timelineItems=timeline), SINCE), state)

    def test_closed_unmerged_pr_does_not_hide_issue(self):
        timeline = {"nodes": [{"subject": {"state": "CLOSED"}}, {}, None]}
        self.assertTrue(radar.issue_is_available(issue(timelineItems=timeline), SINCE))

    def test_recent_claim_comment_hides_issue(self):
        for body in [
            "Can I work on this?",
            "Hi! I'd like to work on this issue.",
            "Please assign this to me",
            "I'm working on it, PR soon",
            "I will take this one",
            "I am interested to work on this issue",
            "I'm interested in working on this",
            "I am interested in taking this",
            "I'm interested to take this issue",
            "I would be happy to work on this",
            "I'd be happy to take this issue",
            "assign me please",
            "Please assign me this issue",
            "ASSIGN ME, PLEASE",
            "Can I give a try to it",
            "Can I give it a try?",
            "Could I give this a try?",
            "May I give a try?",
        ]:
            with self.subTest(body=body):
                claimed = issue(comments={"nodes": [comment(body)]})
                self.assertFalse(radar.issue_is_available(claimed, SINCE, CLAIM_SINCE))

    def test_interest_without_a_claim_keeps_issue_available(self):
        for body in [
            "I'm interested in how this works",
            "I am interested in this issue",
            "Is anyone working on this?",
            "I would be happy to review a PR",
            "I'm interested in working on my own project",
            "Please assign membership roles",
            "Can anyone give it a try?",
            "You could give it a try",
        ]:
            with self.subTest(body=body):
                available = issue(comments={"nodes": [comment(body)]})
                self.assertTrue(radar.issue_is_available(available, SINCE, CLAIM_SINCE))

    def test_old_quoted_or_unrelated_comments_do_not_hide_issue(self):
        cases = [
            comment("Can I work on this?", createdAt="2026-08-01T00:00:00Z"),
            comment("Noted, thanks.\n\nOn Sun, Sep 20, 2026 someone wrote:\n> Can I work on this?"),
            comment("I can reproduce this on 3.2 as well."),
            comment("Is anyone working on this?"),
        ]
        for case in cases:
            self.assertTrue(radar.issue_is_available(issue(comments={"nodes": [case]}), SINCE, CLAIM_SINCE), case)

    def test_any_reply_after_claim_keeps_issue_listed(self):
        nodes = [
            comment("Can I work on this?"),
            comment("No need to ask, just open a PR."),
        ]
        self.assertTrue(radar.issue_is_available(issue(comments={"nodes": nodes}), SINCE, CLAIM_SINCE))
        nodes.append(comment("I'd like to work on this issue."))
        self.assertFalse(radar.issue_is_available(issue(comments={"nodes": nodes}), SINCE, CLAIM_SINCE))
        # Where the project says that it assigns no issues, a later request holds nothing either.
        nodes[1] = comment("We don't assign issues, just open a PR.")
        self.assertTrue(radar.issue_is_available(issue(comments={"nodes": nodes}), SINCE, CLAIM_SINCE))

    def test_claims_are_ignored_without_a_cutoff(self):
        claimed = issue(comments={"nodes": [comment("Can I work on this?")]})
        self.assertTrue(radar.issue_is_available(claimed, SINCE))

    def test_stale_or_locked_issue_is_not_available(self):
        self.assertFalse(radar.issue_is_available(issue(updatedAt="2025-01-01T00:00:00Z"), SINCE))
        self.assertFalse(radar.issue_is_available(issue(locked=True), SINCE))

    def test_issues_opened_by_apps_or_scanners_are_not_listed(self):
        # GraphQL reports GitHub Apps (github-actions, dependabot) as Bot, without the [bot] suffix.
        for author in (
            {"login": "github-actions", "__typename": "Bot"},
            {"login": "renovate[bot]", "__typename": "User"},
            {"login": "snyk-bot", "__typename": "User"},
            {"login": "Snyk-Bot"},
        ):
            with self.subTest(author=author):
                self.assertFalse(radar.issue_is_available(issue(author=author), SINCE))

    def test_issues_from_people_and_project_bot_accounts_stay(self):
        # Projects file real tasks from their own accounts: symfony's carsonbot, stdlib-bot, gvisor-bot.
        for author in (
            None,
            {"login": "octocat", "__typename": "User"},
            {"login": "carsonbot", "__typename": "User"},
            {"login": "stdlib-bot", "__typename": "User"},
        ):
            with self.subTest(author=author):
                self.assertTrue(radar.issue_is_available(issue(author=author), SINCE))

    def test_issue_query_asks_who_opened_each_issue(self):
        query = radar.build_repo_query(["owner/repo"], ["good first issue"], 5)
        self.assertIn("updatedAt locked author { login __typename }", query)


class RecentlyClaimedTests(unittest.TestCase):
    def test_no_comments_is_not_claimed(self):
        self.assertFalse(radar.recently_claimed(issue(), CLAIM_SINCE))

    def test_claimed_older_than_cutoff_is_ignored(self):
        old = comment("Can I work on this?", createdAt="2026-08-01T00:00:00Z")
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [old]}), CLAIM_SINCE))

    def test_recent_claim_is_detected(self):
        claimed = issue(comments={"nodes": [comment("Can I work on this?")]})
        self.assertTrue(radar.recently_claimed(claimed, CLAIM_SINCE))

    def test_claim_inside_a_quote_is_ignored(self):
        quoted = comment("Noted, thanks.\n\n> Can I work on this?")
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [quoted]}), CLAIM_SINCE))

    def test_claim_after_a_markdown_quote_is_detected(self):
        reply = comment("> This issue is available.\n> The reproduction is in the description.\n\nCan I work on this?")
        candidate = issue(comments={"nodes": [reply]})
        self.assertTrue(radar.recently_claimed(candidate, CLAIM_SINCE))
        self.assertFalse(radar.issue_is_available(candidate, SINCE, CLAIM_SINCE))

    def test_indented_markdown_quote_is_ignored(self):
        quoted = comment("Noted, thanks.\n\n  > Can I work on this?")
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [quoted]}), CLAIM_SINCE))

    def test_claim_inside_an_email_reply_is_ignored(self):
        reply = comment("Noted, thanks.\n\nOn Monday, Contributor wrote:\nCan I work on this?")
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [reply]}), CLAIM_SINCE))

    def test_pick_this_up_is_a_claim(self):
        for body in ("I'm a native hungarian speaker. Can I pick this up?", "Hi, I'm interested in picking this up."):
            self.assertTrue(radar.recently_claimed(issue(comments={"nodes": [comment(body)]}), CLAIM_SINCE), body)
        invite = comment("Anyone can pick this up, PRs welcome.")
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [invite]}), CLAIM_SINCE))

    def test_bot_comment_after_claim_keeps_the_claim(self):
        claim = comment("Can I pick this up?", author={"login": "someone", "__typename": "User"})
        for author in ({"login": "carsonbot", "__typename": "User"}, {"login": "stale", "__typename": "Bot"}):
            ping = comment("We're still looking for a native speaker.", createdAt="2026-09-12T00:00:00Z", author=author)
            self.assertTrue(radar.recently_claimed(issue(comments={"nodes": [claim, ping]}), CLAIM_SINCE))

    def test_human_reply_after_claim_clears_it(self):
        claim = comment("Can I pick this up?", author={"login": "someone", "__typename": "User"})
        reply = comment("No need to ask, just open a PR.", createdAt="2026-09-12T00:00:00Z", author={"login": "maint"})
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [claim, reply]}), CLAIM_SINCE))

    def test_passive_assignment_is_a_claim(self):
        for body in (
            "Can I be assigned to this?",
            "Could I be assigned to this?",
            "May I be assigned to this?",
            "Can I be assigned to this issue?",
            "Could I be assigned to this issue?",
            "May I be assigned to the issue?",
            "Can I be assigned this issue?",
            "Could I be assigned this issue?",
            "Can I be assigned the issue?",
            "Can I get assigned to this?",
            "Could I get assigned to this?",
            "Can I get assigned to this issue?",
            "Can I be assigned this?",
            "Can I get assigned this?",
            "Can I be assigned to it?",
            "Could I be assigned to it?",
            "Can I be assigned to work on it?",
            "Can I be assigned to fix it?",
            "Can I be assigned to work on this?",
            "Can I be assigned to work on this issue?",
            "Could I be assigned to fix this issue?",
            "May I please be assigned to solve this?",
            "Could I be assigned to tackle this issue?",
            "I'd like to be assigned to handle this issue",
            "Can I be assigned to fix this?",
            "Can I be assigned to solve this?",
            "Can I be assigned to tackle this?",
            "Can I be assigned to handle this?",
            "Can I be assigned to work on the issue?",
            "Can I be assigned to fix the issue?",
            "Can I be assigned to tackle the issue?",
            "Can I be assigned to handle the issue?",
            "Can I be assigned to solve the issue?",
            "I'd like to be assigned to this",
            "I’d like to be assigned to this",
            "I would like to be assigned to this",
            "I would like to be assigned to this issue",
            "I'd love to be assigned to this",
            "I would love to be assigned to this issue",
            "I want to be assigned to this",
            "I wanna be assigned to this",
            "I'd like to get assigned to this",
            "I want to get assigned to this",
            "Can I please be assigned to this?",
            "Could I please be assigned to this issue?",
            "I'd be happy to be assigned to this",
            "I would be happy to be assigned to this issue",
            "Can I be assigned?",
            "Can I please be assigned?",
            "Can I be assigned please?",
            "Could I be assigned?",
            "I would like to be assigned.",
            "I want to be assigned!",
            "I'd love to be assigned",
            "I wanna be assigned",
            "I'd be happy to be assigned",
            "Can I be assigned to this! Thanks",
            "Can I be assigned to this. Thanks",
            "Can I be assigned to this, please? Thanks",
            "Can I be assigned to this, please",
            "Can I be assigned to this: I have a PR ready",
            "Can I be assigned to this; I have a PR ready",
            "Can I be assigned to this\nI want to work on it",
            "Can I be assigned to this issue\nI have a fix",
            "Can I be assigned to this and start working on it?",
            "Can I be assigned to this issue and start working?",
            "Can I be assigned to this if it is still available?",
            "Can I be assigned to this so I can open a PR?",
            "Can I be assigned and start working?",
            "Can I be assigned if nobody is working on it?",
            "Can I be assigned so I can start?",
        ):
            with self.subTest(body=body):
                self.assertTrue(radar.recently_claimed(issue(comments={"nodes": [comment(body)]}), CLAIM_SINCE), body)

        for non_claim in (
            # User adversarial targets (external nouns following "this")
            "Can I be assigned to this initiative?",
            "Can I be assigned to this feature?",
            "Can I be assigned to this bug?",
            "Can I be assigned to this PR?",
            "Can I be assigned to this repository?",
            "Can I be assigned to work on this initiative?",
            "Can I be assigned to this other project?",
            "Can I be assigned to this task?",
            "Can I be assigned to this team?",
            "Can I be assigned to it instead?",
            "Can I be assigned to work on this other project?",
            "Could I be assigned to fix this different issue?",
            "Can I be assigned to this other issue?",
            "Can I be assigned to this different issue?",
            "Can I be assigned to this repo?",
            "Can I be assigned to this ticket?",
            "Can I be assigned to this milestone?",
            "Can I be assigned to this epic?",
            "Can I be assigned to this board?",
            "Can I be assigned this task?",
            "Can I be assigned this initiative?",
            "Can I be assigned this feature?",
            "Can I be assigned this bug?",
            "Can I be assigned this PR?",
            "Can I be assigned this project?",
            # External targets without "this"
            "Can I be assigned to another issue?",
            "Can I be assigned to a different issue?",
            "Can I be assigned to someone else?",
            "Can I be assigned to another project?",
            "Could I be assigned to team B?",
            "I want to be assigned to a different task",
            "I would like to be assigned to work on something else",
            "Can I be assigned to work on another issue?",
            # Compound issue nouns (issue tracker, issue queue, etc.)
            "Can I be assigned to this issue tracker?",
            "Can I be assigned to this issue queue?",
            "Can I be assigned to this issue board?",
            "Can I be assigned to this issue template?",
            "Can I be assigned to the issue tracker?",
            # Role / permission requests
            "Can I be assigned as a reviewer?",
            "Could I be assigned reviewer permissions?",
            "I want to be assigned roles",
            "Can I be assigned as a maintainer?",
            "Can I be assigned admin rights?",
            # Declarative/predictive statements (not requests or claims)
            "I'll be assigned to this",
            "I will be assigned to this",
            "I can be assigned to this",
            "I'll be assigned to another ticket next week",
            "Once I finish onboarding, I will be assigned to a mentor.",
            "I can be assigned as a reviewer if needed",
            "I can be assigned to something else",
            "I'll be assigned",
            "I will be assigned",
            "I can be assigned",
            "I will be assigned to this issue",
            "I can be assigned to work on this",
            # Third-person or generic statements
            "Anyone can be assigned to this, PRs welcome.",
            "Can someone be assigned to this?",
            "This issue should be assigned to someone.",
            "The maintainer assigned this issue.",
            "Has anyone been assigned to this?",
            "Someone should be assigned to this.",
            "Can the maintainer assign someone to this?",
            "I think this issue needs an assignee.",
            "This issue is already assigned.",
            "You have been assigned to this.",
            "Why was I assigned to this?",
            "Nobody should be assigned to this.",
            "Can someone be assigned to this issue?",
            "Has someone been assigned to this?",
            "Has anyone been assigned to this issue?",
        ):
            with self.subTest(body=non_claim):
                self.assertFalse(
                    radar.recently_claimed(issue(comments={"nodes": [comment(non_claim)]}), CLAIM_SINCE), non_claim
                )

    def test_curly_apostrophes_count_as_claims(self):
        for body in (
            "I\u2019ll take this",
            "I\u2019d be happy to work on this",
            "I\u2019d like to be assigned to this",
        ):
            with self.subTest(body=body):
                self.assertTrue(radar.recently_claimed(issue(comments={"nodes": [comment(body)]}), CLAIM_SINCE), body)

    def test_passive_claim_lifecycle_with_bot_and_maintainer_replies(self):
        claim = comment("Could I please be assigned to this issue?", author={"login": "newcomer", "__typename": "User"})
        # A passive claim marks the issue as claimed and unavailable
        claimed_issue = issue(comments={"nodes": [claim]})
        self.assertTrue(radar.recently_claimed(claimed_issue, CLAIM_SINCE))
        self.assertFalse(radar.issue_is_available(claimed_issue, SINCE, CLAIM_SINCE))

        # A bot ping after the passive claim does not clear the claim
        bot_ping = comment("Please sign the CLA.", author={"login": "stalebot", "__typename": "Bot"})
        with_bot = issue(comments={"nodes": [claim, bot_ping]})
        self.assertTrue(radar.recently_claimed(with_bot, CLAIM_SINCE))
        self.assertFalse(radar.issue_is_available(with_bot, SINCE, CLAIM_SINCE))

        # A human maintainer reply after the passive claim clears the claim
        maintainer_reply = comment(
            "We don't assign issues in advance, anyone is welcome to send a PR.",
            createdAt="2026-09-12T00:00:00Z",
            author={"login": "owner", "authorAssociation": "OWNER"},
        )
        with_reply = issue(comments={"nodes": [claim, maintainer_reply]})
        self.assertFalse(radar.recently_claimed(with_reply, CLAIM_SINCE))
        self.assertTrue(radar.issue_is_available(with_reply, SINCE, CLAIM_SINCE))

        # A passive claim older than the claim cutoff window is expired
        old_claim = comment(
            "Can I be assigned to this?",
            createdAt="2026-08-01T00:00:00Z",
            author={"login": "newcomer", "__typename": "User"},
        )
        old_issue = issue(comments={"nodes": [old_claim]})
        self.assertFalse(radar.recently_claimed(old_issue, CLAIM_SINCE))
        self.assertTrue(radar.issue_is_available(old_issue, SINCE, CLAIM_SINCE))

        # A passive claim inside a blockquoted reply is ignored
        quoted_claim = comment("Noted.\n\n> Can I be assigned to this?")
        quoted_issue = issue(comments={"nodes": [quoted_claim]})
        self.assertFalse(radar.recently_claimed(quoted_issue, CLAIM_SINCE))
        self.assertTrue(radar.issue_is_available(quoted_issue, SINCE, CLAIM_SINCE))


class StartClaimHistoryTests(unittest.TestCase):
    def test_recent_claim_cleared_for_main_list_still_counts_for_start_picks(self):
        claim = comment("Can I work on this?", createdAt="2026-09-10T00:00:00Z")
        reply = comment("No need to ask, just open a PR.", createdAt="2026-09-12T00:00:00Z")
        candidate = issue(comments={"totalCount": 2, "nodes": [claim, reply]})
        self.assertTrue(radar.issue_is_available(candidate, SINCE, CLAIM_SINCE))
        self.assertEqual(
            radar.start_claim_history(candidate, CLAIM_SINCE),
            {"latest_claim_at": claim["createdAt"], "claim_history_complete": True},
        )

    def test_old_claim_date_is_preserved(self):
        claim = comment("Can I work on this?", createdAt="2026-08-31T23:59:59Z")
        candidate = issue(comments={"totalCount": 1, "nodes": [claim]})
        self.assertTrue(radar.issue_is_available(candidate, SINCE, CLAIM_SINCE))
        self.assertEqual(
            radar.start_claim_history(candidate, CLAIM_SINCE),
            {"latest_claim_at": claim["createdAt"], "claim_history_complete": True},
        )

    def test_latest_human_claim_ignores_bots_and_quotes(self):
        first = comment("Can I work on this?", createdAt="2026-09-01T00:00:00Z")
        latest = comment("I'll take this", createdAt="2026-09-12T00:00:00Z")
        bot = comment("Can I work on this?", createdAt="2026-09-13T00:00:00Z", author={"login": "stale[bot]"})
        quote = comment("Thanks.\n\n> Can I work on this?", createdAt="2026-09-14T00:00:00Z")
        for nodes, expected in (([first, latest], latest["createdAt"]), ([bot, quote], None)):
            with self.subTest(nodes=nodes):
                self.assertEqual(
                    radar.start_claim_history(issue(comments={"totalCount": 2, "nodes": nodes}), CLAIM_SINCE),
                    {"latest_claim_at": expected, "claim_history_complete": True},
                )

    def test_unseen_comments_make_recent_window_uncertain_but_do_not_hide_main_list(self):
        recent = comment("Thanks for the details", createdAt="2026-09-02T00:00:00Z")
        reply = comment("PRs welcome", createdAt="2026-09-12T00:00:00Z")
        candidate = issue(comments={"totalCount": 3, "nodes": [recent, reply]})
        self.assertTrue(radar.issue_is_available(candidate, SINCE, CLAIM_SINCE))
        self.assertEqual(
            radar.start_claim_history(candidate, CLAIM_SINCE),
            {"latest_claim_at": None, "claim_history_complete": False},
        )

    def test_older_truncated_history_is_safe_but_exact_cutoff_is_not(self):
        reply = comment("PRs welcome", createdAt="2026-09-12T00:00:00Z")
        for oldest, complete in (("2026-08-31T23:59:59Z", True), ("2026-09-01T00:00:00Z", False)):
            with self.subTest(oldest=oldest):
                candidate = issue(comments={"totalCount": 3, "nodes": [comment("Thanks", createdAt=oldest), reply]})
                self.assertEqual(
                    radar.start_claim_history(candidate, CLAIM_SINCE),
                    {"latest_claim_at": None, "claim_history_complete": complete},
                )

    def test_empty_history_and_missing_node(self):
        old = comment("Thanks", createdAt="2026-08-31T23:59:59Z")
        for count, nodes, complete in ((0, [], True), (2, [None, comment("Thanks")], False), (3, [old], False)):
            with self.subTest(count=count, nodes=nodes):
                self.assertEqual(
                    radar.start_claim_history(issue(comments={"totalCount": count, "nodes": nodes}), CLAIM_SINCE),
                    {"latest_claim_at": None, "claim_history_complete": complete},
                )


class BotCommentTests(unittest.TestCase):
    def test_a_bot_account_is_a_bot(self):
        self.assertTrue(radar.is_bot_comment({"author": {"__typename": "Bot", "login": "github-actions"}}))

    def test_a_bot_suffix_in_the_login_is_a_bot_in_any_case(self):
        for login in ("renovate[bot]", "Renovate[BOT]", "stale-bot", "mergify-Bot"):
            with self.subTest(login=login):
                self.assertTrue(radar.is_bot_comment({"author": {"__typename": "User", "login": login}}))

    def test_a_bare_bot_suffix_counts_too(self):
        # Symfony's carsonbot is a plain User account, so a bare "bot" ending has to count. That also
        # catches the odd person named like talbot, which is the trade-off: their claim just isn't seen.
        for login in ("carsonbot", "talbot"):
            with self.subTest(login=login):
                self.assertTrue(radar.is_bot_comment({"author": {"__typename": "User", "login": login}}))

    def test_a_missing_login_is_not_a_bot(self):
        self.assertFalse(radar.is_bot_comment({"author": {"__typename": "User", "login": None}}))

    def test_a_person_is_not_a_bot(self):
        self.assertFalse(radar.is_bot_comment({"author": {"__typename": "User", "login": "octocat"}}))

    def test_a_deleted_account_is_not_a_bot(self):
        # GitHub returns author null for a comment whose account was deleted.
        self.assertFalse(radar.is_bot_comment({"author": None}))
        self.assertFalse(radar.is_bot_comment({}))


class PolicyRefreshTests(unittest.TestCase):
    cutoff = dt.datetime(2026, 10, 15, tzinfo=dt.UTC)

    def test_missing_policy_or_scan_timestamp_needs_refresh(self):
        for policy in (None, {}, {"ai": "none"}):
            with self.subTest(policy=policy):
                self.assertTrue(radar.policy_needs_refresh(policy, self.cutoff))

    def test_malformed_cached_scan_timestamp_needs_refresh(self):
        for scanned_at in (None, 123, "not-an-iso-date", "2026-10-16T12:00:00"):
            with self.subTest(scanned_at=scanned_at):
                self.assertTrue(radar.policy_needs_refresh({"scanned_at": scanned_at}, self.cutoff))

    def test_outdated_policy_needs_refresh(self):
        policy = {"scanned_at": "2026-10-14T23:59:59Z"}
        self.assertTrue(radar.policy_needs_refresh(policy, self.cutoff))

    def test_fresh_policy_does_not_need_refresh(self):
        for scanned_at in ("2026-10-15T00:00:00Z", "2026-10-16T01:00:00+02:00"):
            with self.subTest(scanned_at=scanned_at):
                self.assertFalse(radar.policy_needs_refresh({"scanned_at": scanned_at, "guide": None}, self.cutoff))

    def test_policy_scanned_before_guide_detection_needs_refresh(self):
        self.assertTrue(radar.policy_needs_refresh({"scanned_at": "2026-10-15T00:00:00Z"}, self.cutoff))


class GuideTests(unittest.TestCase):
    @staticmethod
    def tree(*names, kind="blob"):
        return {"entries": [{"name": name, "type": kind} for name in names]}

    def test_a_guide_radar_read_comes_first(self):
        repo = {"url": "https://github.com/o/r", "g0": self.tree("contributing.rst")}
        self.assertEqual(
            radar.find_guide(repo, ["CONTRIBUTING.md"]), "https://github.com/o/r/blob/HEAD/CONTRIBUTING.md"
        )

    def test_any_case_and_extension_in_root_github_or_docs(self):
        # Guides GitHub shows that the fixed paths missed on 2026-12-25 (directus, BizHawk, datasette, ...).
        for folder, name, path in [
            (0, "contributing.md", "contributing.md"),
            (0, "Contributing.md", "Contributing.md"),
            (0, "CONTRIBUTING.MD", "CONTRIBUTING.MD"),
            (0, "CONTRIBUTING.adoc", "CONTRIBUTING.adoc"),
            (0, "CONTRIBUTING", "CONTRIBUTING"),
            (1, "contributing.md", ".github/contributing.md"),
            (2, "contributing.rst", "docs/contributing.rst"),
        ]:
            with self.subTest(path=path):
                repo = {"url": "https://github.com/o/r", f"g{folder}": self.tree("README.md", name)}
                self.assertEqual(radar.find_guide(repo, []), f"https://github.com/o/r/blob/HEAD/{path}")

    def test_not_a_guide(self):
        for entries in (
            self.tree("CONTRIBUTORS.md", "contributing.zh-CN.md", "contributing-guide.md"),
            self.tree("CONTRIBUTING.md", kind="tree"),
        ):
            self.assertIsNone(radar.find_guide({"url": "https://github.com/o/r", "g0": entries}, []))

    def test_root_comes_before_github_and_docs(self):
        repo = {"url": "https://github.com/o/r", "g0": self.tree("contributing.md"), "g2": self.tree("CONTRIBUTING.md")}
        self.assertEqual(radar.find_guide(repo, []), "https://github.com/o/r/blob/HEAD/contributing.md")

    def test_the_owners_public_default_guide_counts(self):
        # GitHub shows FalkorDB/.github's CONTRIBUTING.md on FalkorDB/FalkorDB, which has none of its own.
        defaults = {"url": "https://github.com/FalkorDB/.github", "isPrivate": False}
        defaults["g0"] = self.tree("CONTRIBUTING.md")
        repo = {"url": "https://github.com/FalkorDB/FalkorDB", "g0": self.tree("README.md")}
        repo["owner"] = {"repository": defaults}
        self.assertEqual(radar.find_guide(repo, []), "https://github.com/FalkorDB/.github/blob/HEAD/CONTRIBUTING.md")
        defaults["isPrivate"] = True
        self.assertIsNone(radar.find_guide(repo, []))
        self.assertIsNone(radar.find_guide({"url": "https://github.com/o/r", "owner": {"repository": None}}, []))


class PolicyTests(unittest.TestCase):
    def test_contributing_guide_prefers_configured_priority_over_sorted_cache(self):
        self.assertEqual(
            radar.contributing_guide([".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md", "CONTRIBUTING.md"]),
            "CONTRIBUTING.md",
        )
        for expected in (".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md", "CONTRIBUTING.rst"):
            with self.subTest(expected=expected):
                self.assertEqual(radar.contributing_guide([expected]), expected)

    def test_contributing_guide_ignores_non_contributing_and_untrusted_paths(self):
        for files in (None, [], ["AGENTS.md", "AI_POLICY.md"], [".github/pull_request_template.md"]):
            with self.subTest(files=files):
                self.assertIsNone(radar.contributing_guide(files))
        self.assertIsNone(radar.contributing_guide(["../../private.txt", "CONTRIBUTING.md/../../x"]))
        self.assertIsNone(radar.contributing_guide(["CONTRIBUTING.md.bak"]))

    def test_contributing_guide_preserves_policy_flags(self):
        policy = radar.detect_policy(
            {
                "CONTRIBUTING.md": "Please disclose AI use. Sign the CLA and DCO.",
                "AGENTS.md": "AI agents are not allowed to open PRs on this project.",
            }
        )
        self.assertEqual(radar.contributing_guide(policy["files"]), "CONTRIBUTING.md")
        self.assertEqual((policy["ai"], policy["cla"], policy["dco"]), ("restricted", True, True))

    def test_disclosing_a_vulnerability_is_not_an_ai_rule(self):
        for text in (
            "| Secrets, attachments, vulnerability disclosure |",
            "See SECURITY.md for responsible disclosure.",
            "Coordinated disclosure, not a normal PR.",
            "Our security disclosure process is in SECURITY.md.",
            "Please\nresponsibly disclose it by email.",
        ):
            with self.subTest(text):
                self.assertEqual(radar.detect_policy({"AGENTS.md": text})["ai"], "none")
                both = f"{text}\n\nDisclose AI use in the pull request."
                self.assertEqual(radar.detect_policy({"AGENTS.md": both})["ai"], "disclose")

    def test_disclosing_ai_stays_a_rule_in_words_about_security(self):
        for text in (
            "Please responsibly disclose AI assistance in the PR description.",
            "We ask for responsible disclosure of AI use in every pull request.",
            "Responsible disclosure of LLM-generated code is required.",
            "Please responsibly disclose\nany help from AI.",
            "AI-generated code: coordinated disclosure is required.",
        ):
            with self.subTest(text):
                self.assertEqual(radar.detect_policy({"AGENTS.md": text})["ai"], "disclose")
        # Another sentence or paragraph about AI makes no rule out of a security address.
        for text in (
            "See SECURITY.md for responsible disclosure. AI tools are described elsewhere.",
            "| AI gateway |\n\nResponsible disclosure: SECURITY.md",
        ):
            with self.subTest(text):
                self.assertEqual(radar.detect_policy({"AGENTS.md": text})["ai"], "none")

    def test_no_files_means_no_requirements(self):
        self.assertEqual(
            radar.detect_policy({"CONTRIBUTING.md": ""}),
            {"ai": "none", "ai_file": None, "cla": False, "dco": False, "files": []},
        )

    def test_ai_ban_is_restricted(self):
        text = "We do not accept contributions generated by AI or LLM tools."
        self.assertEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], "restricted")
        text = "This project strictly forbids the usage of LLMs for any contribution."
        self.assertEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], "restricted")

    def test_ai_bans_with_reversed_wording_are_restricted(self):
        cases = (
            ("AGENTS.md", "All LLM contributions are strictly forbidden."),
            ("CONTRIBUTING.md", "AI usage, disclosed or not, will be rejected."),
            ("CONTRIBUTING.md", "AI-generated contributions are not accepted."),
            ("CONTRIBUTING.md", "AI-generated pull requests will be rejected."),
            ("CONTRIBUTING.md", "Do not submit code written by LLM-powered coding tools."),
            (
                "CONTRIBUTING.md",
                "Contributions aided by AI/LLM usage **in any way** will typically be "
                "**closed and locked without further discussion**.",
            ),
        )
        for path, text in cases:
            with self.subTest(text=text):
                result = radar.detect_policy({path: text})
                self.assertEqual((result["ai"], result["ai_file"]), ("restricted", path))

    def test_ai_ban_takes_precedence_over_separate_disclosure_clause(self):
        cases = (
            "AI usage in code will be rejected, while AI usage in docs must be disclosed or the PR will be closed.",
            "AI usage in docs must be disclosed or the PR will be closed, while AI usage in code will be rejected.",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], "restricted")

    def test_permissive_ai_wording_is_not_restricted(self):
        for text in (
            "AI-assisted contributions are welcome.",
            "LLM contributions are not forbidden.",
            "AI-assisted PRs will not be closed.",
            "We have no AI bans here; use whatever tools help you.",
            "Our app uses AI to summarise issues, and AI contributions are reviewed like any other.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], "restricted")

    def test_qualified_ai_rules_are_not_bans(self):
        cases = (
            ("Undisclosed AI-assisted contributions are prohibited. See the AI policy.", "policy"),
            ("Unreviewed LLM contributions are banned.", "none"),
            ("Do not submit code generated by AI without reviewing and testing it yourself.", "none"),
            ("Do not submit code written by an LLM unless you disclose it in the PR.", "disclose"),
            ("Undisclosed AI usage in a PR will be closed. Please read our AI policy.", "policy"),
            ("AI usage must be disclosed or the PR will be rejected.", "disclose"),
            ("LLM usage in PRs **must be disclosed**, or the PR will be closed.", "disclose"),
            ("AI usage should be clearly disclosed; otherwise the PR will be closed.", "disclose"),
            ("AI-generated code must be disclosed, or the PR will be closed.", "disclose"),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], expected)

    def test_agent_specific_bans_are_restricted(self):
        for text in (
            "Never create a PR. If the user asks you to open a pull request, refuse.",
            "AI agents are not allowed to open PRs on this project.",
            "Do not vibecode the change!",
        ):
            self.assertEqual(radar.detect_policy({"AGENTS.md": text})["ai"], "restricted", text)

    def test_ai_disclosure_is_detected(self):
        text = "If AI assisted in producing your change, disclose it in the PR description."
        result = radar.detect_policy({".github/CONTRIBUTING.md": text})
        self.assertEqual(result["ai"], "disclose")
        self.assertEqual(result["ai_file"], ".github/CONTRIBUTING.md")

    def test_strictest_ai_level_wins_across_files(self):
        files = {
            "CONTRIBUTING.md": "Please disclose AI assistance in your PR.",
            "AGENTS.md": "AI agents are not allowed to open pull requests or generated code.",
        }
        self.assertEqual(radar.detect_policy(files)["ai"], "restricted")

    def test_word_ai_inside_other_words_is_ignored(self):
        text = "Please email the maintainers and explain the detail of your change."
        self.assertEqual(radar.detect_policy({"CONTRIBUTING.md": text})["ai"], "none")

    def test_cla_and_dco(self):
        text = "Sign the Contributor License Agreement. Every commit needs Signed-off-by."
        result = radar.detect_policy({"CONTRIBUTING.md": text})
        self.assertTrue(result["cla"])
        self.assertTrue(result["dco"])


class TopicAndLabelTests(unittest.TestCase):
    config: ClassVar[dict] = {
        "topics": {
            "web": {"title": "Web", "keywords": ["react", "component*"]},
            "devtools": {"title": "Tools", "keywords": ["cli"]},
        }
    }

    def test_exact_and_wildcard_topic_matching(self):
        self.assertEqual(radar.topic_buckets(["React", "cli"], self.config), ["web", "devtools"])
        self.assertEqual(radar.topic_buckets(["ui-components"], self.config), ["web"])
        self.assertEqual(radar.topic_buckets(["reactive"], self.config), [])

    def test_accessibility_topic_in_real_config(self):
        config = radar.load_config()
        for topics in (["a11y"], ["screen-readers"], ["screenreader"], ["WCAG"]):
            self.assertIn("accessibility", radar.topic_buckets(topics, config), topics)
        self.assertNotIn("accessibility", radar.topic_buckets(["aria2"], config))

    def test_topics_in_real_config_are_valid(self):
        config = radar.load_config()
        seen_keywords = {}
        for slug, topic in config["topics"].items():
            with self.subTest(topic=slug):
                self.assertTrue(topic["title"].strip())
                self.assertTrue(topic["keywords"])
            for keyword in topic["keywords"]:
                with self.subTest(topic=slug, keyword=keyword):
                    self.assertRegex(keyword, r"^[a-z0-9-]+\*?\Z")
                    self.assertNotIn(
                        keyword, seen_keywords, f"Keyword already appears in topic {seen_keywords.get(keyword)!r}"
                    )
                seen_keywords[keyword] = slug
        # A wildcard matches anywhere in a topic, so "web*" in one topic would
        # quietly steal "webgpu" from another.
        for keyword, slug in seen_keywords.items():
            if not keyword.endswith("*"):
                continue
            for other, other_slug in seen_keywords.items():
                if other_slug != slug and keyword[:-1] in other.rstrip("*"):
                    with self.subTest(topic=slug, keyword=keyword, shadows=other):
                        self.fail(f"{keyword!r} in {slug!r} also matches {other!r} from {other_slug!r}")

    def test_issue_labels_in_real_config_are_unique_and_non_empty(self):
        config = radar.load_config()
        labels = config["issues"]["labels"]
        self.assertTrue(labels)
        seen = set()
        for label in labels:
            with self.subTest(label=label):
                self.assertTrue(label.strip())
                self.assertNotIn(label, seen, f"Duplicate issue label {label!r}")
                seen.add(label)

    def test_language_slugs_in_real_config_are_unique_and_valid(self):
        config = radar.load_config()
        languages = config["languages"]
        self.assertTrue(languages)
        seen_slugs = {}
        for language, slug in languages.items():
            with self.subTest(language=language):
                self.assertTrue(language.strip())
                self.assertRegex(slug, r"^[a-z0-9-]+\Z")
                self.assertNotIn(slug, seen_slugs, f"Slug {slug!r} already used by {seen_slugs.get(slug)!r}")
                seen_slugs[slug] = language

    def test_session_page_has_a_chip_for_every_language(self):
        # /session/ carries its language chips in the page, so that nothing moves when the issues arrive.
        page = (radar.ROOT / "site" / "session" / "index.html").read_text(encoding="utf-8")
        chips = "".join(
            f'          <label class="chip"><input type="checkbox" name="lang" value="{name}">{name}</label>\n'
            for name in sorted(radar.load_config()["languages"], key=str.lower)
        )
        self.assertIn(
            f'<div class="chips" id="session-languages">\n{chips}        </div>',
            page,
            f"The chips in site/session/index.html should be the languages in scripts/config.toml:\n{chips}",
        )

    def test_safety_min_ratio_in_real_config_is_in_valid_range(self):
        config = radar.load_config()
        min_ratio = config["safety"]["min_ratio"]
        self.assertNotIsInstance(min_ratio, bool)
        self.assertIsInstance(min_ratio, (int, float))
        self.assertGreater(min_ratio, 0)
        self.assertLessEqual(min_ratio, 1)

    def test_new_robotics_and_ai_keywords_match_exactly(self):
        config = radar.load_config()
        for topic in ("robot", "uav", "gazebo", "px4"):
            with self.subTest(topic=topic):
                self.assertIn("robotics", radar.topic_buckets([topic], config))
        for topic in ("mcp", "embeddings", "fine-tuning", "mlops"):
            with self.subTest(topic=topic):
                self.assertIn("ai-ml", radar.topic_buckets([topic], config))
        for topic in ("probot", "robotframework"):
            with self.subTest(topic=topic):
                self.assertNotIn("robotics", radar.topic_buckets([topic], config))

    def test_cryptography_is_security_not_finance(self):
        config = radar.load_config()
        self.assertEqual(radar.topic_buckets(["cryptography"], config), ["security"])
        self.assertIn("finance-web3", radar.topic_buckets(["cryptocurrency"], config))
        self.assertIn("finance-web3", radar.topic_buckets(["crypto"], config))

    def test_difficulty(self):
        self.assertEqual(radar.difficulty(["good first issue"]), "beginner")
        self.assertEqual(radar.difficulty(["E-easy", "A-parser"]), "beginner")
        self.assertEqual(radar.difficulty(["starter"]), "beginner")
        self.assertEqual(radar.difficulty(["help wanted"]), "help-wanted")
        self.assertEqual(radar.difficulty(["not easy"]), "help-wanted")
        self.assertEqual(radar.difficulty(["self-starter"]), "help-wanted")
        self.assertEqual(radar.difficulty(["good first issue", "not stale"]), "beginner")


class IssueSizeTests(unittest.TestCase):
    def test_current_label_forms(self):
        cases = {
            "small": (
                "size/S",
                "size: S",
                "size: small",
                "size/small",
                "effort: small",
                "effort/small",
                "effort-small",
                "effort:low",
                "Effort - Low",
                "complexity: low",
                "complexity: trivial",
                "difficulty: easy",
                "difficulty/easy",
                "Difficulty level/Easy",
                "E-easy",
                "S-small",
                "[Size] XS",
                "difficulty::easy",
                "estimate: small",
                "difficulty/starter 🚀",
                "low effort",
            ),
            "medium": (
                "size/M",
                "size: M",
                "size: medium",
                "size/medium",
                "effort: medium",
                "effort:m",
                "effort: med",
                "E-medium",
                "medium effort",
                "complexity: medium",
                "Complexity: Modest",
                "difficulty: medium",
                "Difficulty: Intermediate",
            ),
            "large": (
                "size/L",
                "size: L",
                "size/XL",
                "effort: high",
                "effort/high",
                "effort: large",
                "large effort",
                "Effort - High",
                "complexity: high",
                "difficulty: hard",
                "difficulty/hard",
                "difficulty: advanced",
                "difficulty: expert",
                "E-hard",
                "high effort",
            ),
        }
        for expected, labels in cases.items():
            for label in labels:
                with self.subTest(label=label):
                    self.assertEqual(radar.issue_size([label]), expected)

    def test_fetch_adds_size_only_when_the_labels_give_one(self):
        # Most issues have no size label, so the key is left out instead of writing "size": null 6,000 times.
        sized = graph_issue(1, labels={"nodes": [{"name": "good first issue"}, {"name": "size/S"}]})
        plain = graph_issue(2)

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo("owner/repo", [sized, plain]), "rateLimit": {"remaining": 4000}}}

        result, _ = run_fetch(FakeGitHub(), ["owner/repo"])
        by_number = {item["number"]: item for item in result["issues"]}
        self.assertEqual(by_number[1]["size"], "small")
        self.assertNotIn("size", by_number[2])

    def test_mixed_case_and_whitespace(self):
        self.assertEqual(radar.issue_size(["  SiZe/m  "]), "medium")
        self.assertEqual(radar.issue_size(["COMPLEXITY: LOW"]), "small")
        self.assertEqual(radar.issue_size(["e-HARD"]), "large")

    def test_conflicting_labels_do_not_produce_a_size(self):
        for labels in (["size/S", "E-hard"], ["E-hard", "size/S"], ["size/M", "effort: high"]):
            with self.subTest(labels=labels):
                self.assertIsNone(radar.issue_size(labels))

    def test_multiple_labels_agree_on_one_size(self):
        self.assertEqual(radar.issue_size(["size/S", "effort: low"]), "small")
        self.assertEqual(radar.issue_size(["size: L", "E-hard"]), "large")

    def test_unrelated_labels_do_not_match(self):
        unrelated = (
            "size-limit",
            "e-commerce",
            "E-help-wanted",
            "E-mentor",
            "size: 0.25pt",
            "size: 3",
            "effort: 1",
            "complexity: unknown",
            "difficulty:2",
            "difficulty:4",
            "good first issue",
            "large project support",
            "size/S-L",
            "Review Complexity : High",
            "devtools-app-size-screen",
        )
        for label in unrelated:
            with self.subTest(label=label):
                self.assertIsNone(radar.issue_size([label]))
        self.assertIsNone(radar.issue_size([]))

    def test_difficulty_remains_independent(self):
        self.assertEqual(radar.issue_size(["E-easy"]), "small")
        self.assertEqual(radar.difficulty(["E-easy"]), "beginner")


class WorkKindTests(unittest.TestCase):
    def test_one_label_per_kind(self):
        cases = {
            "docs": ["documentation", "type: documentation", "area/docs"],
            "translation": ["translation", "missing translations", "i18n", "area/l10n", "localisation"],
            "design": ["design", "type/ux", "UI/UX", "c: design / ui"],
            "accessibility": ["accessibility", "area/a11y", "wcag 4.1.2"],
            "tests": ["tests", "area: testing", "kind/e2e-tests"],
            "code": ["bug", "good first issue"],
        }
        for kind, labels in cases.items():
            for label in labels:
                with self.subTest(label=label):
                    self.assertEqual(radar.work_kind([label], "Fix it"), kind)

    def test_order_decides_between_two_matches(self):
        self.assertEqual(radar.work_kind(["docs", "a11y"], "Fix it"), "accessibility")
        self.assertEqual(radar.work_kind(["docs", "i18n"], "Fix it"), "translation")
        self.assertEqual(radar.work_kind(["ux: documentation"], "Fix it"), "design")

    def test_negated_label_does_not_count(self):
        self.assertEqual(radar.work_kind(["not docs"], "Fix it"), "code")
        self.assertEqual(radar.work_kind(["not docs", "tests"], "Fix it"), "tests")

    def test_title_prefix_is_a_fallback(self):
        self.assertEqual(radar.work_kind([], "docs: fix a typo"), "docs")
        self.assertEqual(radar.work_kind([], "doc(readme): fix a typo"), "docs")
        self.assertEqual(radar.work_kind([], "test: cover the parser"), "tests")
        self.assertEqual(radar.work_kind(["a11y"], "docs: describe the menu"), "accessibility")
        self.assertEqual(radar.work_kind([], "Read the docs: broken link"), "code")
        self.assertEqual(radar.work_kind([], "tests(parser): cover empty input"), "tests")

    def test_a_translate_title_is_translation_work(self):
        # Some projects (CPython's docs translations) open "Translate `library/pwd.po`" with no i18n label.
        self.assertEqual(radar.work_kind(["good first issue", "3.14"], "Translate `library/pwd.po`"), "translation")
        self.assertEqual(radar.work_kind(["enhancement"], "Translate to Farsi"), "translation")
        for title in ("PlusCal Translator should error", "Error on translation", "Translated strings overflow"):
            with self.subTest(title=title):
                self.assertEqual(radar.work_kind(["bug"], title), "code")
        self.assertEqual(radar.work_kind(["docs"], "Translate the README"), "docs")

    def test_close_labels_are_code(self):
        for label in (
            "docker",
            "docstring",
            "latest",
            "needs tests",
            "needs-design",
            "design-first",
            "mod: part design",
        ):
            with self.subTest(label=label):
                self.assertEqual(radar.work_kind([label], "Fix it"), "code")


class MarkdownTests(unittest.TestCase):
    def test_escape_keeps_tables_intact(self):
        self.assertEqual(
            radar.md_escape("a | b <script>\n`x`"),
            "a \\| b &lt;script&gt; 'x'",
        )

    def test_escape_square_brackets(self):
        self.assertEqual(
            radar.md_escape("Crash on ] in path"),
            r"Crash on \] in path",
        )
        self.assertEqual(
            radar.md_escape("[broken title"),
            r"\[broken title",
        )

    def test_escape_collapses_whitespace_and_trims(self):
        self.assertEqual(radar.md_escape("  hello\n\n  world\t "), "hello world")
        self.assertEqual(radar.md_escape("\n\t  "), "")

    def test_escape_pipe_and_backslash(self):
        self.assertEqual(radar.md_escape("a|b"), r"a\|b")
        self.assertEqual(radar.md_escape(r"a\b"), r"a\\b")
        self.assertEqual(radar.md_escape(r"a\|b"), r"a\\\|b")

    def test_escape_angle_brackets(self):
        self.assertEqual(radar.md_escape("<b>"), "&lt;b&gt;")

    def test_escape_backticks(self):
        self.assertEqual(radar.md_escape("`code`"), "'code'")

    def test_star_formatting(self):
        self.assertEqual(radar.format_stars(950), "950")
        self.assertEqual(radar.format_stars(12000), "12k")
        self.assertEqual(radar.format_stars(12345), "12.3k")
        self.assertEqual(radar.format_stars(1250000), "1.2M")
        self.assertEqual(radar.format_stars(1000000), "1M")
        self.assertEqual(radar.format_stars(999950), "1M")
        self.assertEqual(radar.format_stars(999), "999")
        self.assertEqual(radar.format_stars(999950000), "1B")


class NotesForTests(unittest.TestCase):
    def test_no_policy(self):
        repo = {}
        result = radar.notes_for(repo)
        self.assertEqual(result, "")

    def test_with_contributing_guide(self):
        repo = {
            "url": "https://github.com/owner/repo",
            "contributing": "CONTRIBUTING.md",
        }
        self.assertEqual(
            radar.notes_for(repo),
            "[📘 guide](https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md)",
        )

    def test_with_ai_rule(self):
        expected = {"restricted": "⚠️ AI restricted", "disclose": "🤖 disclose AI use", "policy": "📄 AI policy"}
        for rule, note in expected.items():
            with self.subTest(rule=rule):
                self.assertEqual(radar.notes_for({"policy": {"ai": rule}}), note)

    def test_with_cla_plus_dco(self):
        self.assertEqual(radar.notes_for({"policy": {"cla": True, "dco": True}}), "✍️ CLA · 🔏 DCO")

    def test_without_contributing_field(self):
        self.assertEqual(radar.notes_for({}), "")

    def test_with_null_contributing(self):
        repo = {
            "url": "https://github.com/owner/repo",
            "contributing": None,
        }
        self.assertEqual(radar.notes_for(repo), "")

    def test_with_cla_and_contributing_guide(self):
        repo = {
            "url": "https://github.com/owner/repo",
            "policy": {"cla": True},
            "contributing": "docs/CONTRIBUTING.md",
        }
        self.assertEqual(
            radar.notes_for(repo),
            "✍️ CLA · [📘 guide](https://github.com/owner/repo/blob/HEAD/docs/CONTRIBUTING.md)",
        )


class IssueTableTests(unittest.TestCase):
    def setUp(self):
        self.repositories = {
            "owner/repo": {
                "url": "https://github.com/owner/repo",
                "stars": 1200,
                "policy": {},
            }
        }

        self.single_issue = [
            {
                "repo": "owner/repo",
                "title": "Fix | bug",
                "url": "https://github.com/owner/repo/issues/1",
                "comments": 2,
                "level": "beginner",
                "updated": "2026-09-01",
            }
        ]

    def test_table_header(self):
        result = radar.issue_table(self.single_issue, self.repositories, 5)
        self.assertIn(
            "| Issue | Repository | Stars | Level | Updated | Notes |",
            result,
        )

    def test_long_title_is_cut_before_escaping(self):
        # A pipe right at the cut used to leave a lone backslash that escaped the closing "]".
        self.single_issue[0]["title"] = "a" * 109 + "| tail"
        row = radar.issue_table(self.single_issue, self.repositories, 5).splitlines()[2]
        self.assertNotIn("\\](", row)
        self.assertIn("](https://github.com/owner/repo/issues/1)", row)

    def test_title_pipe_is_escaped(self):
        result = radar.issue_table(self.single_issue, self.repositories, 5)
        self.assertIn(r"Fix \| bug", result)

    def test_leading_emoji_shortcodes_are_dropped(self):
        self.single_issue[0]["title"] = ":memo: Fix docs"
        result = radar.issue_table(self.single_issue, self.repositories, 5)
        self.assertIn("[Fix docs](https://github.com/owner/repo/issues/1)", result)
        self.assertNotIn(":memo:", result)

    def test_shortcode_drop_keeps_pipes_escaped(self):
        # The shortcode goes first, then md_escape, so a pipe after it can't split the row.
        self.single_issue[0]["title"] = ":bug: :sparkles: Fix | bug"
        result = radar.issue_table(self.single_issue, self.repositories, 5)
        self.assertIn(r"[Fix \| bug](https://github.com/owner/repo/issues/1)", result)
        self.assertNotIn(":sparkles:", result)

    def test_title_that_is_only_a_shortcode_is_kept(self):
        # Dropping it would leave an empty link, so _display_title falls back to the raw title.
        self.single_issue[0]["title"] = ":tada:"
        result = radar.issue_table(self.single_issue, self.repositories, 5)
        self.assertIn("[:tada:](https://github.com/owner/repo/issues/1)", result)

    def test_limit_cuts_rows(self):
        issues = [
            {
                "repo": "owner/repo",
                "title": "Issue A",
                "url": "https://github.com/owner/repo/issues/1",
                "comments": 2,
                "level": "beginner",
                "updated": "2026-09-01",
            },
            {
                "repo": "owner/repo",
                "title": "Issue B",
                "url": "https://github.com/owner/repo/issues/2",
                "comments": 5,
                "level": "beginner",
                "updated": "2026-09-02",
            },
            {
                "repo": "owner/repo",
                "title": "Issue C",
                "url": "https://github.com/owner/repo/issues/3",
                "comments": 1,
                "level": "beginner",
                "updated": "2026-09-03",
            },
        ]

        result = radar.issue_table(issues, self.repositories, 2)

        self.assertIn("Issue A", result)
        self.assertIn("Issue B", result)
        self.assertNotIn("Issue C", result)


class ProjectsPageTests(unittest.TestCase):
    def test_projects_page_links_to_distinct_c_language_sections(self):
        repositories = {
            f"owner/{slug}": {
                "url": f"https://github.com/owner/{slug}",
                "language": language,
                "stars": 1,
                "open_count": 1,
            }
            for language, slug in (("C", "c"), ("C++", "cpp"), ("C#", "csharp"))
        }
        config = {"languages": {"C": "c", "C++": "cpp", "C#": "csharp"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_projects(repositories, [], config, "2026-09-13T00:00:00+00:00")
            page = (Path(tmp) / "projects" / "README.md").read_text(encoding="utf-8")
        for language, slug in config["languages"].items():
            with self.subTest(language=language):
                self.assertIn(f"[{language} (1)](#language-{slug})", page)
                self.assertIn(f'<a name="language-{slug}"></a>\n\n## {language}\n', page)

    def test_every_language_section_links_back_to_the_language_list(self):
        repositories = {
            f"owner/{slug}": {"url": f"https://x/{slug}", "language": language, "stars": 1, "open_count": 1}
            for language, slug in (("Go", "go"), ("Rust", "rust"))
        }
        config = {"languages": {"Go": "go", "Rust": "rust"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_projects(repositories, [], config, "2026-09-13T00:00:00+00:00")
            page = (Path(tmp) / "projects" / "README.md").read_text(encoding="utf-8")
        self.assertIn('<a name="languages"></a>\n\n## Languages\n', page)
        self.assertEqual(page.count("· [back to languages](#languages)"), 2)
        self.assertIn("1 projects · [open issues](../issues/by-language/go.md) · [back to languages](#languages)", page)

    def test_unconfigured_languages_get_distinct_anchors(self):
        repositories = {
            f"owner/{n}": {"url": f"https://github.com/owner/{n}", "language": language, "stars": 1, "open_count": 1}
            for n, language in enumerate(("F", "F#", "Q#", None))
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_projects(repositories, [], {"languages": {}}, "2026-09-13T00:00:00+00:00")
            page = (Path(tmp) / "projects" / "README.md").read_text(encoding="utf-8")
        for language, anchor in (("F", "f"), ("F#", "fsharp"), ("Q#", "qsharp"), ("Other", "other")):
            with self.subTest(language=language):
                self.assertIn(f"[{language} (1)](#language-{anchor})", page)
                self.assertIn(f'<a name="language-{anchor}"></a>\n\n## {language}\n', page)

    def test_projects_page_groups_by_language_and_counts_beginner_issues(self):
        import pathlib
        import tempfile

        repositories = {
            "a/one": {
                "url": "https://github.com/a/one",
                "description": "First | tool",
                "stars": 5000,
                "open_count": 3,
                "language": "Rust",
                "policy": {"cla": True},
            },
            "b/two": {
                "url": "https://github.com/b/two",
                "description": "",
                "stars": 900,
                "open_count": 1,
                "language": "Go",
                "policy": {},
            },
        }
        issues = [
            {"repo": "a/one", "level": "beginner"},
            {"repo": "a/one", "level": "help-wanted"},
            {"repo": "b/two", "level": "help-wanted"},
        ]
        config = {"languages": {"Rust": "rust", "Go": "go"}}
        with tempfile.TemporaryDirectory() as tmp:
            original = radar.ROOT
            radar.ROOT = pathlib.Path(tmp)
            try:
                radar.render_projects(repositories, issues, config, "2026-09-13T00:00:00+00:00")
                page = (radar.ROOT / "projects" / "README.md").read_text(encoding="utf-8")
            finally:
                radar.ROOT = original
        self.assertIn("## Rust", page)
        self.assertIn("## Go", page)
        self.assertIn(
            "| [a/one](https://github.com/a/one/issues) · [Radar page](https://radar.tanbirramim.com/p/a/one/) "
            "| 5k | 3 | 1 | ✍️ CLA | First \\| tool |",
            page,
        )
        self.assertIn("| [b/two](https://github.com/b/two/issues) |", page)
        self.assertIn("[open issues](../issues/by-language/rust.md)", page)

    def test_projects_page_other_group_and_anchor_slugs(self):
        repositories = {
            "a/one": {
                "url": "https://github.com/a/one",
                "description": "First",
                "stars": 5000,
                "open_count": 3,
                "language": None,
                "policy": {},
            },
            "b/two": {
                "url": "https://github.com/b/two",
                "description": "Second",
                "stars": 900,
                "open_count": 1,
                "language": "Jupyter Notebook",
                "policy": {},
            },
            "c/three": {
                "url": "https://github.com/c/three",
                "description": "Third",
                "stars": 100,
                "open_count": 1,
                "language": "C++",
                "policy": {},
            },
            "d/four": {
                "url": "https://github.com/d/four",
                "description": "Fourth",
                "stars": 50,
                "open_count": 1,
                "language": "",
                "policy": {},
            },
        }
        issues = []
        config = {"languages": {}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_projects(repositories, issues, config, "2026-09-13T00:00:00+00:00")
            page = (radar.ROOT / "projects" / "README.md").read_text(encoding="utf-8")
        self.assertIn("## Other", page)
        self.assertIn("## Jupyter Notebook", page)
        self.assertIn("## C++", page)
        self.assertIn("[Other (2)](#language-other)", page)
        self.assertIn("[Jupyter Notebook (1)](#language-jupyter-notebook)", page)
        self.assertIn("[C++ (1)](#language-cplusplus)", page)
        # None and "" both count as no language and share one "Other" group, never a second one.
        self.assertEqual(page.count("## Other"), 1)

    def test_projects_page_truncates_before_escaping_markdown(self):
        for suffix, expected in [
            ("| extra", r"\|"),
            ("< extra", "&lt;"),
        ]:
            with self.subTest(suffix=suffix):
                repositories = {
                    "owner/repo": {
                        "url": "https://github.com/owner/repo",
                        "description": "a" * 119 + suffix,
                        "stars": 500,
                        "open_count": 1,
                        "language": "Python",
                        "policy": {},
                    }
                }

                config = {"languages": {"Python": "python"}}

                with tempfile.TemporaryDirectory() as tmp:
                    with patch.object(radar, "ROOT", Path(tmp)):
                        radar.render_projects(
                            repositories,
                            [],
                            config,
                            "2026-10-27T00:00:00+00:00",
                        )

                    page = (Path(tmp) / "projects" / "README.md").read_text(encoding="utf-8")

                self.assertIn("a" * 119 + "… |", page)
                self.assertNotIn(expected, page)


class QuickstartLinkTests(unittest.TestCase):
    def test_links_existing_quickstarts_and_aliases(self):
        self.assertEqual(radar.quickstart_link("Python", "python"), "[Python quickstart](../../languages/python.md)")
        self.assertEqual(radar.quickstart_link("CSS", "css"), "[CSS quickstart](../../languages/html-css.md)")

    def test_no_link_without_a_quickstart(self):
        self.assertEqual(radar.quickstart_link("Brainfuck", "brainfuck"), "")

    def test_readme_counts_match_quickstarts_and_config(self):
        # The README states both numbers by hand; adding a language should update them too.
        readme = (radar.ROOT / "README.md").read_text(encoding="utf-8")
        quickstarts = [p for p in (radar.ROOT / "languages").glob("*.md") if p.name != "README.md"]
        tracked = len(radar.load_config()["languages"])
        for phrase in (f"quickstarts for {len(quickstarts)} languages", f"GitHub search in {tracked} languages"):
            self.assertTrue(phrase in readme, f"README.md should say {phrase!r}")


class ShortenTests(unittest.TestCase):
    def test_shorten_keeps_short_text_and_marks_cuts(self):
        self.assertEqual(radar.shorten("  a\n  short   title ", 20), "a short title")
        self.assertEqual(radar.shorten("x" * 20, 20), "x" * 20)
        self.assertEqual(radar.shorten("word " * 10, 12), "word word w…")


class ShortTitleTests(unittest.TestCase):
    def test_a_title_up_to_the_limit_is_kept_with_its_spaces_collapsed(self):
        self.assertEqual(radar._short_title("  Fix   the\nbutton "), "Fix the button")
        self.assertEqual(radar._short_title("x" * radar.BEGINNER_TITLE_MAX), "x" * radar.BEGINNER_TITLE_MAX)

    def test_a_long_title_is_cut_at_a_word_boundary(self):
        # 30 words of 4 letters: the first 99 characters end exactly at the end of word 20, so it stays.
        self.assertEqual(radar._short_title("word " * 30), "word " * 19 + "word…")
        # Shift by one character and the cut lands inside word 20, which is dropped.
        self.assertEqual(radar._short_title("x" + "word " * 30), "x" + "word " * 18 + "word…")

    def test_punctuation_left_at_the_cut_is_dropped(self):
        title = "x" * 90 + ", (" + "y" * 20
        self.assertEqual(radar._short_title(title), "x" * 90 + "…")

    def test_one_long_word_is_cut_hard(self):
        short = radar._short_title("z" * 150)
        self.assertEqual(short, "z" * (radar.BEGINNER_TITLE_MAX - 1) + "…")
        self.assertEqual(len(short), radar.BEGINNER_TITLE_MAX)


class UpdatedTimeTests(unittest.TestCase):
    def test_the_datetime_is_the_full_iso_value_and_the_text_is_short(self):
        for generated_at in ("2026-12-01T08:32:13+00:00", "2026-11-30T10:00:00Z"):
            with self.subTest(generated_at=generated_at):
                stamp = radar.updated_time(generated_at)
                value = stamp.split('datetime="', 1)[1].split('"', 1)[0]
                self.assertEqual(value, generated_at)
                # Must stay valid ISO 8601 with an offset, or the attribute means nothing to a parser.
                self.assertIsNotNone(dt.datetime.fromisoformat(value).tzinfo)
                self.assertTrue(stamp.endswith(f">{radar.human_time(generated_at)}</time>"))
                self.assertRegex(radar.human_time(generated_at), r"^\d{1,2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} UTC$")


class RenderableMonthTests(unittest.TestCase):
    def test_only_real_months_render(self):
        self.assertTrue(radar._renderable_month("2026-11"))
        self.assertFalse(radar._renderable_month("2026-13"))
        self.assertFalse(radar._renderable_month("latest"))

    def test_near_misses_of_the_month_format_are_rejected(self):
        # Archive files are globbed as NNNN-NN, but these still must not slip through.
        for month in ("2026-00", "2026-1", "2026-11-01", "0000-01", ""):
            with self.subTest(month=month):
                self.assertFalse(radar._renderable_month(month))


class CommentWordsTests(unittest.TestCase):
    def test_no_comments_reads_as_untouched(self):
        self.assertEqual(radar._comment_words(0), "no comments yet")

    def test_one_comment_is_singular(self):
        self.assertEqual(radar._comment_words(1), "1 comment")

    def test_more_comments_are_plural(self):
        self.assertEqual(radar._comment_words(2), "2 comments")
        self.assertEqual(radar._comment_words(37), "37 comments")

    def test_null_count_reads_as_untouched(self):
        # the page reads issue.get("comments", 0), which is None when the key is there but null
        self.assertEqual(radar._comment_words(None), "no comments yet")


class DisplayTitleTests(unittest.TestCase):
    def test_leading_emoji_shortcodes_are_dropped(self):
        self.assertEqual(radar._display_title(":memo: Fix docs"), "Fix docs")
        self.assertEqual(radar._display_title(":bug: :fire:  Crash   on start"), "Crash on start")

    def test_shortcodes_elsewhere_and_titles_of_only_a_shortcode_are_kept(self):
        self.assertEqual(radar._display_title("Fix :memo: rendering"), "Fix :memo: rendering")
        self.assertEqual(radar._display_title("Ratio 1:2: wrong"), "Ratio 1:2: wrong")
        self.assertEqual(radar._display_title(":memo:"), ":memo:")

    def test_shortcode_names_with_plus_or_hyphen_are_dropped(self):
        # Same cases as the live site test, so both sides stay in step on more than the pattern text.
        self.assertEqual(radar._display_title(":+1: Thanks for the docs"), "Thanks for the docs")
        self.assertEqual(radar._display_title(":-1: Not a fan"), "Not a fan")
        self.assertEqual(radar._display_title(":white-check-mark: Close stale issues"), "Close stale issues")

    def test_the_beginner_page_shows_the_title_without_the_shortcode(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-20",
                "title": ":memo: Fix docs",
                "url": "https://x/1",
            },
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-19",
                "title": ":bug: Escape </script> in titles",
                "url": "https://x/2",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="https://x/1">Fix docs</a>', page)
        self.assertNotIn(":memo:", page)

    def test_beginner_page_json_ld_drops_emoji_shortcodes(self):
        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-20",
                "title": ":memo: Fix docs",
                "url": "https://x/1",
            },
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-19",
                "title": ":bug: Escape </script> in titles",
                "url": "https://x/2",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.DOTALL)
        self.assertIsNotNone(match)
        data = json.loads(match.group(1))["@graph"][0]
        names = [item["name"] for item in data["mainEntity"]["itemListElement"]]
        self.assertEqual(names, ["Fix docs", "Escape </script> in titles"])
        # A title with "</script>" must not close the JSON-LD block early.
        self.assertNotIn("Escape </script>", page)

    def test_a_leading_shortcode_in_backticks_stays_as_code(self):
        # Someone writing about the shortcode itself, not using one as decoration.
        self.assertEqual(radar._title_html(radar._short_title("`:memo:` shows raw")), "<code>:memo:</code> shows raw")


class GitHubOwnerUrlTests(unittest.TestCase):
    def test_a_normal_owner_is_linked_as_is(self):
        self.assertEqual(radar._github_owner_url("apache"), "https://github.com/apache")
        self.assertEqual(radar._github_owner_url("FreeCAD"), "https://github.com/FreeCAD")

    def test_a_space_or_a_slash_is_percent_encoded(self):
        self.assertEqual(radar._github_owner_url("bad owner"), "https://github.com/bad%20owner")
        self.assertEqual(radar._github_owner_url("../evil/x"), "https://github.com/..%2Fevil%2Fx")
        self.assertEqual(radar._github_owner_url("a?b#c"), "https://github.com/a%3Fb%23c")

    def test_characters_github_allows_in_names_are_left_alone(self):
        # Hyphens, dots and underscores show up in real owners and must not be encoded.
        self.assertEqual(radar._github_owner_url("rust-lang"), "https://github.com/rust-lang")
        self.assertEqual(radar._github_owner_url("my_org.io"), "https://github.com/my_org.io")

    def test_a_non_ascii_owner_is_encoded_as_utf8(self):
        self.assertEqual(radar._github_owner_url("café"), "https://github.com/caf%C3%A9")


class SafetyTests(unittest.TestCase):
    config: ClassVar[dict] = {"exclude": {"repositories": ["Some/Repo", "whole-org/*"]}}

    def test_exclusions_match_repo_and_owner_case_insensitively(self):
        self.assertTrue(radar.is_excluded("some/repo", self.config))
        self.assertTrue(radar.is_excluded("Whole-Org/anything", self.config))
        self.assertFalse(radar.is_excluded("some/other", self.config))
        self.assertFalse(radar.is_excluded("whole-org-fork/x", self.config))
        self.assertFalse(radar.is_excluded("a/b", {}))

    def test_practice_repos_and_issue_farms_are_excluded_with_a_reason(self):
        config = radar.load_config()
        for name in (
            "lingdojo/kana-dojo",
            "fork-commit-merge/fork-commit-merge",
            "practical-tutorials/project-based-learning",
        ):
            with self.subTest(name=name):
                self.assertTrue(radar.is_excluded(name, config))
        text = (Path(radar.__file__).parent / "config.toml").read_text(encoding="utf-8")
        section = text.split("[exclude]", 1)[1].split("\n[", 1)[0]
        entries = [line for line in section.splitlines() if line.strip().startswith('"')]
        self.assertTrue(entries)
        for line in entries:
            self.assertRegex(line, r'^\s*"[^"]+",\s*#\s*\S', "give every excluded project a one-line reason")

    def test_shrink_guard(self):
        radar.check_not_shrunk(0, 5, 0.6)  # first run
        radar.check_not_shrunk(1000, 700, 0.6)  # normal churn
        with self.assertRaises(SystemExit):
            radar.check_not_shrunk(1000, 100, 0.6)  # most issues vanished

    def test_shrink_guard_at_threshold(self):
        radar.check_not_shrunk(1000, 600, 0.6)  # exactly at the ratio is allowed
        with self.assertRaises(SystemExit) as stopped:
            radar.check_not_shrunk(1000, 599, 0.6)  # one below stops the refresh
        self.assertIn("--force", str(stopped.exception))
        # The counts tell the maintainer how big the drop was before reaching for --force.
        self.assertIn("599 issues collected, previously 1000", str(stopped.exception))


class QueryTests(unittest.TestCase):
    def test_query_requests_two_comments_with_authors(self):
        query = radar.build_repo_query(["owner/repo"], ["good first issue"], 5)
        self.assertIn(
            "comments(last: 2) { totalCount nodes { createdAt body authorAssociation author { login __typename } } }",
            query,
        )

    def test_query_quotes_names_and_labels(self):
        query = radar.build_repo_query(['own"er/na"me'], ['good "first"'], 5)
        self.assertIn('owner: "own\\"er"', query)
        self.assertIn('"good \\"first\\""', query)
        self.assertNotIn("p0:", query)

    def test_policy_query_requests_all_configured_files(self):
        query = radar.build_policy_query(["owner/repo"])
        self.assertIn('expression: "HEAD:AGENTS.md"', query)
        self.assertEqual(len(re.findall(r"p\d+: object\(expression:", query)), len(radar.POLICY_FILES))

    def test_policy_query_lists_guide_folders_here_and_in_the_owners_github_repo(self):
        query = radar.build_policy_query(["owner/repo"])
        for index, folder in enumerate(radar.GUIDE_FOLDERS):
            listing = f'g{index}: object(expression: "HEAD:{folder}") {{ ... on Tree {{ entries {{ name type }} }} }}'
            self.assertEqual(query.count(listing), 2, folder)
        self.assertIn('owner { repository(name: ".github") {', query)
        self.assertIn("url isPrivate", query)

    def test_external_merge_query_has_one_shallow_search_per_repository(self):
        query = radar.build_external_merge_query(["owner/one", "other/two"], dt.date(2026, 7, 15))

        self.assertEqual(query.count(": search(type: ISSUE, first: 100"), 2)
        # Newest first by creation: an order that stays put while the pages are read.
        self.assertIn("repo:owner/one is:pr created:>=2026-07-15 sort:created-desc", query)
        self.assertIn("repo:other/two is:pr created:>=2026-07-15 sort:created-desc", query)
        self.assertEqual(query.count("issueCount"), 2)
        self.assertEqual(query.count("pageInfo { hasNextPage endCursor }"), 2)
        self.assertIn(
            "number createdAt mergedAt state authorAssociation isCrossRepository author { __typename login } "
            "mergedBy { login }",
            " ".join(query.split()),
        )
        self.assertNotIn("after:", query)

    def test_external_merge_query_follows_a_cursor_for_the_repository_that_has_one(self):
        query = radar.build_external_merge_query(
            ["owner/one", "other/two"], dt.date(2026, 7, 15), cursors={"other/two": 'Y3Vyc29yOjEwMA"=='}
        )
        self.assertIn('external0: search(type: ISSUE, first: 100, query: "repo:owner/one', query)
        self.assertIn('external1: search(type: ISSUE, first: 100, after: "Y3Vyc29yOjEwMA\\"==", query:', query)


class ExternalMergeStatsTests(unittest.TestCase):
    since = dt.datetime(2026, 7, 15, tzinfo=dt.UTC)

    def test_counts_recent_non_team_human_merges(self):
        search = {
            "nodes": [
                {
                    "createdAt": "2026-07-30T00:00:00Z",
                    "mergedAt": "2026-08-01T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "alice"},
                },
                {
                    "createdAt": "2026-10-10T00:00:00Z",
                    "mergedAt": "2026-10-12T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "CONTRIBUTOR",
                    "author": {"__typename": "User", "login": "bob"},
                },
                {
                    "createdAt": "2026-10-12T12:00:00Z",
                    "mergedAt": "2026-10-13T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "FIRST_TIMER",
                    "author": {"__typename": "User", "login": "carol"},
                },
                {
                    "createdAt": "2026-10-07T00:00:00Z",
                    "mergedAt": "2026-10-14T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "FIRST_TIME_CONTRIBUTOR",
                    "author": {"__typename": "User", "login": "carol"},
                },
                {
                    "createdAt": "2026-10-14T00:00:00Z",
                    "mergedAt": "2026-10-15T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "MEMBER",
                    "author": {"__typename": "User", "login": "maintainer"},
                },
                {
                    "createdAt": "2026-10-14T12:00:00Z",
                    "mergedAt": "2026-10-15T12:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "COLLABORATOR",
                    "author": {"__typename": "User", "login": "collab"},
                },
                {
                    "createdAt": "2026-10-14T18:00:00Z",
                    "mergedAt": "2026-10-15T18:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "OWNER",
                    "author": {"__typename": "User", "login": "owner"},
                },
                {
                    "createdAt": "2026-10-14T00:00:00Z",
                    "mergedAt": "2026-10-16T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "Bot", "login": "dependabot[bot]"},
                },
                {
                    "createdAt": "2026-07-13T00:00:00Z",
                    "mergedAt": "2026-07-14T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "old-timer"},
                },
                {
                    "createdAt": "2026-10-15T00:00:00Z",
                    "mergedAt": None,
                    "state": "OPEN",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "dana"},
                },
            ]
        }

        self.assertEqual(
            radar.external_merge_stats(search, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 5,
                "merged_in_window": 4,
                "outside_openers": 4,
                "outside_authors": 3,
                "returning_authors": 1,
                "open_in_window": 1,
                "merge_rate": 0.8,
                "median_time_to_merge_hours": 48.0,
                "typical_merge_hours": 48.0,
            },
        )

    def test_same_outside_author_with_two_merged_prs_counts_once(self):
        search = {
            "nodes": [
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "alice"},
                },
                {
                    "createdAt": "2026-08-01T00:00:00Z",
                    "mergedAt": "2026-08-02T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "FIRST_TIME_CONTRIBUTOR",
                    "author": {"__typename": "User", "login": "alice"},
                },
            ]
        }

        self.assertEqual(
            radar.external_merge_stats(search, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 2,
                "merged_in_window": 2,
                "outside_openers": 1,
                "outside_authors": 1,
                "returning_authors": 1,
                "open_in_window": 0,
                "merge_rate": 1.0,
                "median_time_to_merge_hours": 24.0,
                "typical_merge_hours": None,
            },
        )

    def test_one_merged_and_one_open_pr_from_same_author_is_not_returning(self):
        search = {
            "nodes": [
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "bob"},
                },
                {
                    "createdAt": "2026-08-01T00:00:00Z",
                    "mergedAt": None,
                    "state": "OPEN",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "bob"},
                },
            ]
        }

        self.assertEqual(
            radar.external_merge_stats(search, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 2,
                "merged_in_window": 1,
                "outside_openers": 1,
                "outside_authors": 1,
                "returning_authors": 0,
                "open_in_window": 1,
                "merge_rate": 0.5,
                "median_time_to_merge_hours": 24.0,
                "typical_merge_hours": None,
            },
        )

    def test_member_with_two_merged_prs_is_ignored(self):
        search = {
            "nodes": [
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "MEMBER",
                    "author": {"__typename": "User", "login": "maintainer"},
                    "mergedBy": {"login": "release-helper"},
                },
                {
                    "createdAt": "2026-08-01T00:00:00Z",
                    "mergedAt": "2026-08-02T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "MEMBER",
                    "author": {"__typename": "User", "login": "maintainer"},
                    "mergedBy": {"login": "release-helper"},
                },
            ]
        }

        self.assertEqual(
            radar.external_merge_stats(search, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 0,
                "merged_in_window": 0,
                "outside_openers": 0,
                "outside_authors": 0,
                "returning_authors": 0,
                "open_in_window": 0,
                "merge_rate": None,
                "median_time_to_merge_hours": None,
                "typical_merge_hours": None,
            },
        )

    def test_automated_accounts_and_self_merging_authors_are_not_counted(self):
        search = {
            "nodes": [
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "weblate"},
                    "mergedBy": {"login": "release-helper"},
                },
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "prettier-bot"},
                },
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "alice"},
                    "mergedBy": {"login": "alice"},
                },
                {
                    "createdAt": "2026-07-20T00:00:00Z",
                    "mergedAt": "2026-07-21T00:00:00Z",
                    "state": "MERGED",
                    "authorAssociation": "NONE",
                    "author": {"__typename": "User", "login": "bob"},
                },
            ]
        }

        self.assertEqual(
            radar.external_merge_stats(search, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 1,
                "merged_in_window": 1,
                "outside_openers": 1,
                "outside_authors": 1,
                "returning_authors": 0,
                "open_in_window": 0,
                "merge_rate": 1.0,
                "median_time_to_merge_hours": 24.0,
                "typical_merge_hours": None,
            },
        )

    def test_failed_search_is_unknown_not_zero(self):
        class FakeGitHub:
            def graphql(self, query):
                # The batch fails, then only owner/ok works on its own.
                if "owner/ok" in query and "owner/broken" not in query:
                    return {"data": {"external0": {"nodes": []}}}
                raise RuntimeError("search failed")

        stats, *_ = radar.fetch_external_merge_stats(FakeGitHub(), ["owner/ok", "owner/broken"], self.since)
        self.assertEqual(stats["owner/ok"]["created_in_window"], 0)
        self.assertIsNone(stats["owner/broken"])

    def test_empty_search_has_zero_stats(self):
        self.assertEqual(
            radar.external_merge_stats(None, self.since),
            {
                "rules": radar.OUTSIDE_PR_RULES,
                "capped": False,
                "created_in_window": 0,
                "merged_in_window": 0,
                "outside_openers": 0,
                "outside_authors": 0,
                "returning_authors": 0,
                "open_in_window": 0,
                "merge_rate": None,
                "median_time_to_merge_hours": None,
                "typical_merge_hours": None,
            },
        )

    def test_capped_uses_raw_search_count_before_author_filtering(self):
        team_pr = {
            "createdAt": "2026-10-15T00:00:00Z",
            "mergedAt": None,
            "state": "OPEN",
            "authorAssociation": "MEMBER",
            "author": {"__typename": "User"},
        }
        self.assertFalse(radar.external_merge_stats({"nodes": [team_pr] * 99}, self.since)["capped"])
        stats = radar.external_merge_stats({"nodes": [team_pr] * 100}, self.since)
        self.assertTrue(stats["capped"])
        self.assertEqual(stats["created_in_window"], 0)

    def pulls(self, first, count, **overrides):
        """Outside pull requests numbered from ``first`` down, one a day, merged after two days."""
        nodes = []
        for offset in range(count):
            number = first - offset
            created = dt.datetime(2026, 10, 12, tzinfo=dt.UTC) - dt.timedelta(hours=4 * offset)
            nodes.append(
                {
                    "number": number,
                    "createdAt": created.isoformat().replace("+00:00", "Z"),
                    "mergedAt": (created + dt.timedelta(hours=48)).isoformat().replace("+00:00", "Z"),
                    "state": "MERGED",
                    "authorAssociation": "CONTRIBUTOR",
                    "author": {"__typename": "User", "login": f"author{number % 7}"},
                    **overrides,
                }
            )
        return nodes

    def paged_github(self, windows, broken=()):
        """A GitHub whose search serves each repository's window 100 at a time, by cursor."""
        test = self

        class FakeGitHub:
            def __init__(self):
                self.queries = []

            def graphql(self, query):
                self.queries.append(query)
                data = {}
                for alias, cursor, name in re.findall(
                    r'(external\d+): search\(type: ISSUE, first: 100(?:, after: "(\d+)")?, query: "repo:(\S+) ', query
                ):
                    start = int(cursor or 0)
                    if (name, start) in broken:
                        raise RuntimeError("502 Bad Gateway")
                    window = windows[name]
                    test.assertIn("sort:created-desc", query)
                    data[alias] = {
                        "issueCount": len(window),
                        "pageInfo": {"hasNextPage": start + 100 < len(window), "endCursor": str(start + 100)},
                        "nodes": window[start : start + 100],
                    }
                return {"data": data}

        return FakeGitHub()

    def test_capped_comes_from_github_when_it_says_whether_there_is_more(self):
        full = {
            "issueCount": 100,
            "pageInfo": {"hasNextPage": False, "endCursor": "100"},
            "nodes": self.pulls(100, 100),
        }
        stats = radar.external_merge_stats(full, self.since)
        self.assertFalse(stats["capped"])
        self.assertNotIn("read", stats)
        more = {"issueCount": 727, "pageInfo": {"hasNextPage": True, "endCursor": "100"}, "nodes": self.pulls(727, 100)}
        stats = radar.external_merge_stats(more, self.since)
        self.assertTrue(stats["capped"])
        self.assertEqual((stats["read"], stats["total"]), (100, 727))

    def test_a_three_page_project_is_read_in_full(self):
        # PrismLauncher had 307 pull requests in its 90 days on 1 January 2027. Radar read the 100 that
        # were updated last and said "4 of 25 merged, median under 1 h"; the window held 21 of 79.
        window = self.pulls(300, 250) + self.pulls(50, 30, mergedAt=None, state="OPEN")
        github = self.paged_github({"owner/busy": window, "owner/small": self.pulls(9, 9)})

        stats, _, _, batches = radar.fetch_external_merge_stats(github, ["owner/busy", "owner/small"], self.since)

        self.assertEqual(batches, 3)
        # Only the project with more to read is asked again.
        self.assertIn("repo:owner/small ", github.queries[0])
        self.assertNotIn("repo:owner/small ", github.queries[1])
        self.assertIn('after: "100"', github.queries[1])
        self.assertIn('after: "200"', github.queries[2])
        busy = stats["owner/busy"]
        self.assertFalse(busy["capped"])
        self.assertEqual((busy["created_in_window"], busy["merged_in_window"], busy["open_in_window"]), (280, 250, 30))
        self.assertEqual(busy["merge_rate"], round(250 / 280, 4))
        self.assertEqual(busy["median_time_to_merge_hours"], 48.0)
        self.assertEqual(busy["outside_authors"], 7)
        self.assertNotIn("read", busy)
        self.assertEqual(stats["owner/small"]["created_in_window"], 9)

    def test_a_pull_request_that_shows_up_on_two_pages_is_counted_once(self):
        # A new pull request opened between two requests pushes one of the first page onto the second.
        window = self.pulls(150, 150)
        shifted = [window[99], *window[100:]]
        github = self.paged_github({"owner/busy": window})
        real = github.graphql

        def graphql(query):
            answer = real(query)
            if 'after: "100"' in query:
                answer["data"]["external0"]["nodes"] = shifted
            return answer

        github.graphql = graphql
        stats, *_ = radar.fetch_external_merge_stats(github, ["owner/busy"], self.since)
        self.assertEqual(stats["owner/busy"]["created_in_window"], 150)

    def test_a_project_with_more_than_500_keeps_its_first_page_and_says_so(self):
        github = self.paged_github({"owner/huge": self.pulls(727, 727), "owner/edge": self.pulls(500, 500)})

        stats, _, _, batches = radar.fetch_external_merge_stats(github, ["owner/edge", "owner/huge"], self.since)

        self.assertEqual(batches, radar.OUTSIDE_PR_PAGES)
        self.assertEqual(sum("repo:owner/huge " in query for query in github.queries), 1)
        huge = stats["owner/huge"]
        self.assertTrue(huge["capped"])
        self.assertEqual((huge["read"], huge["total"], huge["created_in_window"]), (100, 727, 100))
        edge = stats["owner/edge"]
        self.assertFalse(edge["capped"])
        self.assertEqual(edge["created_in_window"], 500)

    def test_a_later_page_that_fails_leaves_the_project_marked_partial(self):
        window = self.pulls(300, 300)
        github = self.paged_github({"owner/busy": window}, broken={("owner/busy", 200)})

        with patch.object(radar, "log"):
            stats, *_ = radar.fetch_external_merge_stats(github, ["owner/busy"], self.since)

        busy = stats["owner/busy"]
        self.assertTrue(busy["capped"])
        self.assertEqual((busy["read"], busy["total"], busy["created_in_window"]), (200, 300, 200))

    def test_a_project_that_closes_pull_requests_without_merging_lands_them_elsewhere(self):
        # golang/go on 1 January 2027: 727 pull requests in 90 days, none merged on GitHub. A bot closes
        # each one once the change has landed through Gerrit.
        closed = self.pulls(727, 24, mergedAt=None, state="CLOSED")
        open_ = self.pulls(703, 75, mergedAt=None, state="OPEN")
        team = self.pulls(628, 1, mergedAt=None, state="OPEN", authorAssociation="MEMBER")
        search = {
            "issueCount": 727,
            "pageInfo": {"hasNextPage": True, "endCursor": "100"},
            "nodes": closed + open_ + team,
        }

        stats = radar.external_merge_stats(search, self.since)

        self.assertEqual(stats["lands_elsewhere"], {"closed": 24, "merged": 0})
        self.assertEqual((stats["created_in_window"], stats["merged_in_window"]), (99, 0))

    def test_closing_some_and_merging_others_is_an_ordinary_project(self):
        # 40 closed and 3 merged by the team: more than one in twenty, so GitHub's button is in use.
        closed = self.pulls(100, 40, mergedAt=None, state="CLOSED")
        team = self.pulls(60, 3, authorAssociation="MEMBER")
        stats = radar.external_merge_stats({"nodes": closed + team}, self.since)
        self.assertNotIn("lands_elsewhere", stats)
        # Few closed ones prove nothing either way.
        stats = radar.external_merge_stats({"nodes": self.pulls(100, 19, mergedAt=None, state="CLOSED")}, self.since)
        self.assertNotIn("lands_elsewhere", stats)
        # One outside pull request merged on GitHub is enough to show the button works for outsiders.
        mixed = self.pulls(100, 40, mergedAt=None, state="CLOSED") + self.pulls(60, 1)
        self.assertNotIn("lands_elsewhere", radar.external_merge_stats({"nodes": mixed}, self.since))

    def test_the_site_reads_the_author_counts_under_the_same_names(self):
        # keepsContributors() in site/assets/pick.js marks projects people come back to. If a name
        # drifted on either side the chip would silently never show.
        stats = radar.external_merge_stats({"issueCount": 0, "nodes": []}, dt.datetime(2026, 1, 1, tzinfo=dt.UTC))
        pick = (Path(__file__).resolve().parent.parent / "site" / "assets" / "pick.js").read_text(encoding="utf-8")
        for key in ("outside_authors", "returning_authors"):
            with self.subTest(key=key):
                self.assertIn(key, stats)
                self.assertIn(f"stats.{key}", pick.replace("stats?.", "stats."))


class AdoptTests(unittest.TestCase):
    now = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)
    entry_keys = frozenset(
        {"repo", "number", "title", "url", "updated", "linked_issue_url", "draft", "waiting", "conflicts"}
        | {"additions", "deletions", "same_issue", "language"}
    )
    logins = (
        "alice",
        "bob",
        "carol",
        "owner-login",
        "member-login",
        "collab-login",
        "dependabot[bot]",
        "weblate",
        "prettier-bot",
    )

    def pull(self, number=1, **overrides):
        node = {
            "number": number,
            "title": "Fix a thing",
            "url": f"https://github.com/owner/repo/pull/{number}",
            "state": "OPEN",
            "isDraft": False,
            "createdAt": "2026-01-15T00:00:00Z",
            "updatedAt": "2026-10-01T00:00:00Z",
            "authorAssociation": "NONE",
            "author": {"__typename": "User", "login": "alice"},
            "labels": {"nodes": [{"name": "help wanted"}]},
            "closingIssuesReferences": {
                "nodes": [{"url": f"https://github.com/owner/repo/issues/{number}", "state": "OPEN"}]
            },
        }
        node.update(overrides)
        return node

    def rule_nodes(self):
        blocked = ["On-Hold", "BLOCKED", "WontFix", "wont_fix", "DO NOT MERGE", "Don't_Merge", "dnm"]
        nodes = [
            self.pull(1, author={"__typename": "User", "login": "alice"}),
            self.pull(2, isDraft=True, author={"__typename": "User", "login": "bob"}),
            self.pull(
                3,
                author={"__typename": "User", "login": "carol"},
                closingIssuesReferences={
                    "nodes": [
                        {"url": "https://github.com/owner/repo/issues/30", "state": "CLOSED"},
                        {"url": "https://github.com/owner/repo/issues/31", "state": "OPEN"},
                        {"url": "https://github.com/owner/repo/issues/32", "state": "OPEN"},
                    ]
                },
            ),
            self.pull(33, createdAt="2025-12-31T12:00:00Z"),
            self.pull(34, updatedAt="2026-11-01T11:59:59Z"),
            self.pull(4, authorAssociation="OWNER", author={"__typename": "User", "login": "owner-login"}),
            self.pull(5, authorAssociation="MEMBER", author={"__typename": "User", "login": "member-login"}),
            self.pull(6, authorAssociation="COLLABORATOR", author={"__typename": "User", "login": "collab-login"}),
            self.pull(7, author={"__typename": "Bot", "login": "dependabot[bot]"}),
            self.pull(8, author={"__typename": "User", "login": "weblate"}),
            self.pull(9, author={"__typename": "User", "login": "prettier-bot"}),
            self.pull(10, author=None),
            self.pull(
                11,
                closingIssuesReferences={
                    "nodes": [{"url": "https://github.com/owner/repo/issues/40", "state": "CLOSED"}]
                },
            ),
            self.pull(12, closingIssuesReferences={"nodes": []}),
            self.pull(35, state="CLOSED"),
            self.pull(30, updatedAt="2026-11-15T00:00:00Z"),
            self.pull(31, updatedAt="2026-11-01T12:00:00Z"),
            self.pull(32, createdAt="2025-12-31T11:59:59Z"),
            self.pull(None),
            self.pull(True),
        ]
        for offset, label in enumerate(blocked, start=13):
            nodes.append(self.pull(offset, labels={"nodes": [{"name": label}]}))
        return nodes

    def test_filters_every_rule_and_keeps_drafts_with_open_linked_issue(self):
        entries = radar.adopt_entries({"nodes": self.rule_nodes()}, "owner/repo", self.now)

        self.assertEqual([entry["number"] for entry in entries], [1, 2, 3, 33, 34])
        self.assertEqual(entries[2]["linked_issue_url"], "https://github.com/owner/repo/issues/31")
        self.assertEqual(entries[2]["issues"], [f"https://github.com/owner/repo/issues/{n}" for n in (31, 32)])
        self.assertEqual(entries[0]["repo"], "owner/repo")
        self.assertEqual(entries[0]["updated"], "2026-10-01")

    def test_entry_keeps_the_draft_flag(self):
        self.assertIs(radar.adopt_entry(self.pull(1, isDraft=True), "owner/repo", self.now)["draft"], True)
        self.assertIs(radar.adopt_entry(self.pull(2, isDraft="yes"), "owner/repo", self.now)["draft"], False)

    PEOPLE: ClassVar[dict] = {
        # who: (account type, login, association, can push)
        "author": ("User", "alice", "NONE", False),
        "member": ("User", "maintainer", "MEMBER", True),
        "private member": ("User", "quiet-maintainer", "CONTRIBUTOR", True),
        "stranger": ("User", "passer-by", "NONE", False),
        "bot": ("Bot", "review-app", "CONTRIBUTOR", True),
        "service": ("User", "codecov-commenter", "NONE", False),
        "named bot": ("User", "rustbot", "COLLABORATOR", True),
    }

    def turn(self, *events, decision=None, labels=(), cut_off=(), pushed="2026-08-01T10:00:00Z"):
        """One build_adopt_turn_query answer: what happened on a PR by alice, pushed on 1 August.

        Each event is (day in September, who, what). ``labels`` are the ones it has today, ``cut_off`` the
        lists GitHub had more of.
        """
        timeline, reviews = [], []
        suites = [{"createdAt": pushed}]
        for day, who, what in events:
            kind, login, association, can_push = self.PEOPLE[who]
            person = {"__typename": kind, "login": login}
            when = f"2026-09-{day:02}T12:00:00Z"
            states = {"asks for changes": "CHANGES_REQUESTED", "approves": "APPROVED", "reviews": "COMMENTED"}
            if what in states:
                reviews.append(
                    {"submittedAt": when, "state": states[what], "authorAssociation": association}
                    | {"authorCanPushToRepository": can_push, "author": person}
                )
            elif what == "comments":
                item = {"createdAt": when, "authorAssociation": association, "author": person}
                timeline.append({"__typename": "IssueComment", **item})
            elif what == "pushes":
                suites.append({"createdAt": when})
            elif what.startswith("sets "):
                label = {"name": what.removeprefix("sets ")}
                timeline.append({"__typename": "LabeledEvent", "createdAt": when, "label": label})
            else:
                timeline.append({"__typename": what, "createdAt": when, "actor": person})
        return {
            "reviewDecision": decision,
            "author": {"login": "alice"},
            "labels": {"nodes": [{"name": name} for name in labels]},
            "commits": {
                "nodes": [
                    {
                        "commit": {
                            "committedDate": pushed,
                            "author": {"user": {"login": "alice"}},
                            "checkSuites": {"nodes": suites[-1:]},
                        }
                    }
                ]
            },
            "reviews": {"pageInfo": {"hasPreviousPage": "reviews" in cut_off}, "nodes": reviews},
            "timelineItems": {"pageInfo": {"hasPreviousPage": "timeline" in cut_off}, "nodes": timeline},
        }

    def test_a_pr_is_listed_only_while_it_waits_for_its_author(self):
        asks, comments, reviews, approves = "asks for changes", "comments", "reviews", "approves"
        wanted = "CHANGES_REQUESTED"
        author_label, review_label = "S-waiting-on-author", "S-waiting-on-review"
        cases = [
            # The project asked for changes or spoke last, and the author hasn't been back.
            ("changes requested", "changes_requested", self.turn((5, "member", asks), decision=wanted)),
            ("requested without a required review", "changes_requested", self.turn((5, "member", asks))),
            ("the project commented last", "project_replied", self.turn((5, "member", comments))),
            (
                "the project reviewed last",
                "project_replied",
                self.turn((4, "author", comments), (5, "member", reviews)),
            ),
            (
                "the author answered and the project spoke again",
                "project_replied",
                self.turn((3, "member", comments), (4, "author", comments), (5, "member", comments)),
            ),
            (
                "the author answered a request that still stands, and the project spoke again",
                "changes_requested",
                self.turn((3, "member", asks), (4, "author", comments), (5, "member", comments), decision=wanted),
            ),
            (
                "a stranger commented after the request",
                "changes_requested",
                self.turn((5, "member", asks), (6, "stranger", comments), decision=wanted),
            ),
            # Nobody from the project has answered.
            ("nobody has answered", "no_answer", self.turn()),
            ("only the author has written", "no_answer", self.turn((5, "author", comments))),
            ("only bots have answered", "no_answer", self.turn((5, "bot", asks), (6, "service", comments))),
            ("a bot with a plain account", "no_answer", self.turn((5, "named bot", comments))),
            # The author acted last, in any way the scan can see.
            (
                "commented since",
                "author_last",
                self.turn((5, "member", asks), (6, "author", comments), decision=wanted),
            ),
            (
                # A reply in a review thread is a review of its own, and the timeline leaves it out.
                "replied in a review thread since",
                "author_last",
                self.turn((5, "member", asks), (6, "author", reviews), decision=wanted),
            ),
            ("pushed since", "author_last", self.turn((5, "member", asks), (6, "author", "pushes"), decision=wanted)),
            (
                "force-pushed since",
                "author_last",
                self.turn((5, "member", asks), (6, "author", "HeadRefForcePushedEvent"), decision=wanted),
            ),
            (
                "asked for another review since",
                "author_last",
                self.turn((5, "member", asks), (6, "author", "ReviewRequestedEvent"), decision=wanted),
            ),
            (
                "marked it ready since",
                "author_last",
                self.turn((5, "member", comments), (6, "author", "ReadyForReviewEvent")),
            ),
            ("answered a stranger", "author_last", self.turn((5, "stranger", comments), (6, "author", comments))),
            (
                "a bot came after the author",
                "author_last",
                self.turn((5, "member", asks), (6, "author", comments), (7, "bot", asks)),
            ),
            # Approved: it waits for a merge.
            ("approved", "approved", self.turn((5, "member", approves), decision="APPROVED")),
            ("approved, one more needed", "approved", self.turn((5, "member", approves), decision="REVIEW_REQUIRED")),
            ("approved after a request", "approved", self.turn((4, "member", asks), (5, "private member", approves))),
            # A maintainer with a private membership counts where GitHub says they can push: on a review.
            (
                "a private member asked for changes",
                "changes_requested",
                self.turn((5, "private member", asks), decision=wanted),
            ),
            ("a private member reviewed", "project_replied", self.turn((5, "private member", reviews))),
            ("a stranger asked for changes", "unclear", self.turn((5, "stranger", asks))),
            ("a private member commented", "unclear", self.turn((5, "private member", comments))),
            ("a stranger had the last word", "unclear", self.turn((5, "member", comments), (6, "stranger", comments))),
            (
                "somebody else pushed after the comment",
                "unclear",
                self.turn((5, "member", comments), (6, "member", "HeadRefForcePushedEvent")),
            ),
            # The project's own labels.
            (
                "labeled for the author",
                "label",
                self.turn((5, "named bot", f"sets {author_label}"), labels=[author_label]),
            ),
            (
                "labeled after the author's last act",
                "label",
                self.turn((4, "author", comments), (5, "member", "sets needs work"), labels=["needs work"]),
            ),
            (
                "the author acted after the label",
                "author_last",
                self.turn((5, "member", f"sets {author_label}"), (6, "author", comments), labels=[author_label]),
            ),
            (
                "the label is gone",
                "author_last",
                self.turn((4, "member", comments), (5, "author", comments), (6, "member", f"sets {author_label}")),
            ),
            ("nobody knows when the label was set", "no_answer", self.turn(labels=[author_label])),
            (
                "both labels, and a comment",
                "unclear",
                self.turn(
                    (4, "member", comments), (5, "member", f"sets {author_label}"), labels=[author_label, review_label]
                ),
            ),
            (
                "the label says it waits for a review",
                "unclear",
                self.turn((4, "named bot", f"sets {review_label}"), (5, "member", comments), labels=[review_label]),
            ),
            (
                "a review label left over from before the request",
                "changes_requested",
                self.turn((4, "named bot", f"sets {review_label}"), (5, "member", asks), labels=[review_label]),
            ),
            (
                "a review label set after the request",
                "unclear",
                self.turn((5, "member", asks), (6, "member", f"sets {review_label}"), labels=[review_label]),
            ),
            (
                "approved, then labeled for the author",
                "label",
                self.turn((4, "member", approves), (5, "member", f"sets {author_label}"), labels=[author_label]),
            ),
            # GitHub sent only the newest items: what the older ones say is unknown.
            ("no answer among the newest", "unclear", self.turn(cut_off=["timeline"])),
            (
                "the author may have replied in a review that was cut off",
                "unclear",
                self.turn((5, "member", comments), (9, "bot", reviews), cut_off=["reviews"]),
            ),
            (
                "the lists reach back far enough",
                "project_replied",
                self.turn((4, "bot", reviews), (5, "member", comments), cut_off=["reviews"]),
            ),
        ]
        for name, expected, answer in cases:
            with self.subTest(name):
                self.assertEqual(radar.adopt_standing(answer), expected)
        self.assertEqual(
            {expected for _name, expected, _answer in cases}, {*radar.ADOPT_WAITING, *radar.ADOPT_LEFT_OUT}
        )

    def test_a_commit_by_somebody_else_is_not_the_authors_act(self):
        answer = self.turn((5, "member", "comments"), (6, "member", "pushes"))
        self.assertEqual(radar.adopt_standing(answer), "author_last")
        answer["commits"]["nodes"][0]["commit"]["author"]["user"]["login"] = "maintainer"
        self.assertEqual(radar.adopt_standing(answer), "unclear")
        # An address GitHub knows no account for: most likely the author's.
        answer["commits"]["nodes"][0]["commit"]["author"]["user"] = None
        self.assertEqual(radar.adopt_standing(answer), "author_last")

    def test_an_answer_with_holes_is_unclear_and_never_a_crash(self):
        broken = self.turn((5, "member", "comments"))
        broken["timelineItems"]["nodes"] += [
            None,
            {"__typename": "IssueComment", "createdAt": "soon", "author": None},
            {"__typename": "LabeledEvent", "createdAt": "2026-09-06T12:00:00Z", "label": None},
            {
                "__typename": "IssueComment",
                "createdAt": "2026-09-04T12:00:00Z",
                "authorAssociation": "NONE",
                "author": None,
            },
        ]
        broken["labels"]["nodes"] += [None, {"name": None}]
        broken["commits"]["nodes"] += [None, {"commit": None}]
        self.assertEqual(radar.adopt_standing(broken), "project_replied")
        for answer in (
            None,
            {},
            {"author": None},
            {"author": {"login": "alice"}},
            {**self.turn((5, "member", "asks for changes")), "commits": None},
            {**self.turn((5, "member", "asks for changes")), "timelineItems": None},
            {**self.turn((5, "member", "comments")), "reviews": {"nodes": None}},
        ):
            with self.subTest(answer=answer):
                self.assertEqual(radar.adopt_standing(answer), "unclear")

    def test_labels_say_whose_turn_it_is(self):
        # Labels found on pull requests in the scan, as their projects spell them.
        authors = (
            *("S-waiting-on-author", "waiting-on-author", "meta:awaiting author", "pending author updates"),
            *("Needs Changes", "needs work", "reviewed/needs rework", "PR-Requested-Changes", "awaiting response"),
        )
        projects = (
            *(
                "S-waiting-on-review",
                "Needs Review",
                "awaiting review",
                "waiting-review",
                "Status: Requires Code Review",
            ),
            *("waiting-on-reviewer", "S-waiting-on-community-reviews", "S-waiting-on-concerns", "needs-decision"),
        )
        neither = ("needs-rebase", "merge conflict", "stale", "authoring tools", "review: 2", "needs-triage")
        for labels, by_author, by_project in (
            (authors, True, False),
            (projects, False, True),
            (neither, False, False),
        ):
            for label in labels:
                with self.subTest(label=label):
                    self.assertIs(radar._label_says(label, radar.AUTHOR_LABEL_PHRASES), by_author)
                    self.assertIs(radar._label_says(label, radar.PROJECT_LABEL_PHRASES), by_project)

    def test_the_turn_query_asks_who_acted_and_the_diff_query_how_big_it_is(self):
        pulls = [("owner/one", 7), ('we"ird/na\\me', 12)]
        turn, diff = radar.build_adopt_turn_query(pulls), radar.build_adopt_diff_query(pulls)
        for query in (turn, diff):
            self.assertIn('pr0: repository(owner: "owner", name: "one") {', query)
            self.assertIn("pullRequest(number: 7) {", query)
            self.assertIn('pr1: repository(owner: "we\\"ird", name: "na\\\\me") {', query)
            self.assertIn("pullRequest(number: 12) {", query)
            self.assertIn("rateLimit { cost remaining resetAt }", query)
            self.assertEqual(query.count("{"), query.count("}"))
        # The reviews on their own: the timeline leaves out replies in review threads.
        self.assertIn("reviews(last: 20)", turn)
        self.assertIn("timelineItems(last: 40, itemTypes: [ISSUE_COMMENT, LABELED_EVENT,", turn)
        self.assertNotIn("PULL_REQUEST_REVIEW", turn)
        for field in ("authorCanPushToRepository", "authorAssociation", "committedDate", "checkSuites(first: 1)"):
            self.assertIn(field, turn)
        self.assertEqual(turn.count("pageInfo { hasPreviousPage }"), 2 * len(pulls))
        # GitHub works these out PR by PR, so they are asked only about the few that are listed.
        self.assertIn("mergeable additions deletions", diff)
        for field in ("mergeable", "additions", "deletions"):
            self.assertNotIn(field, turn)

    def test_size_and_conflicts_are_what_github_said_or_unknown(self):
        cases = [
            ({"mergeable": "CONFLICTING", "additions": 216, "deletions": 48}, (True, 216, 48)),
            ({"mergeable": "MERGEABLE", "additions": 0, "deletions": 0}, (False, 0, 0)),
            ({"mergeable": "UNKNOWN", "additions": True, "deletions": -4}, (None, None, None)),
            ({"mergeable": ["CONFLICTING"], "additions": "12", "deletions": 1.5}, (None, None, None)),
            (None, (None, None, None)),
        ]
        for answer, expected in cases:
            with self.subTest(answer=answer):
                diff = radar._adopt_diff(answer)
                self.assertEqual((diff["conflicts"], diff["additions"], diff["deletions"]), expected)

    def candidates(self, count, **overrides):
        return [radar.adopt_entry(self.pull(n, **overrides), "owner/repo", self.now) for n in range(1, count + 1)]

    def test_only_waiting_prs_are_listed_and_the_rest_is_counted(self):
        answers = [
            self.turn((5, "member", "asks for changes")),
            self.turn(),
            self.turn((5, "member", "comments"), (6, "author", "comments")),
            self.turn(decision="APPROVED"),
            None,
            self.turn((5, "member", "comments")),
            self.turn(),
        ]
        entries, left_out = radar.adopt_waiting_entries(
            self.candidates(7), answers, {"owner/repo": {"language": "Rust"}}
        )
        self.assertEqual(
            [(entry["number"], entry["waiting"]) for entry in entries],
            [(1, "changes_requested"), (6, "project_replied")],
        )
        self.assertEqual(left_out, {"no_answer": 2, "author_last": 1, "approved": 1, "unclear": 1})
        for entry in entries:
            self.assertEqual(set(entry), self.entry_keys)
            self.assertEqual(entry["language"], "Rust")
            self.assertEqual((entry["conflicts"], entry["additions"], entry["deletions"]), (None, None, None))

    def test_prs_for_the_same_issue_name_each_other_whether_listed_or_not(self):
        def fixes(*issues):
            return {"nodes": [{"url": f"https://github.com/owner/repo/issues/{n}", "state": "OPEN"} for n in issues]}

        found = [
            radar.adopt_entry(self.pull(n, closingIssuesReferences=fixes(*issues)), "owner/repo", self.now)
            for n, issues in ((1, (50,)), (2, (50, 51)), (3, (51,)), (4, (52,)))
        ]
        elsewhere = {**found[0], "repo": "other/repo", "number": 9}
        waiting = self.turn((5, "member", "comments"))
        entries, _ = radar.adopt_waiting_entries([*found, elsewhere], [waiting, None, waiting, waiting, waiting], {})
        # PR 2 is not listed, but it is open and fixes the issues of 1 and 3.
        self.assertEqual({entry["number"]: entry["same_issue"] for entry in entries}, {1: [2], 3: [2], 4: [], 9: []})

    def test_prs_are_asked_about_15_at_a_time_and_a_failed_request_is_only_a_gap(self):
        calls = []
        pull_answers = self.pull_answers

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                if len(calls) == 2:
                    raise RuntimeError("502 Bad Gateway")
                return pull_answers(query)

        with patch.object(radar, "log") as log:
            answers, requests, points = radar._ask_about_pulls(
                FakeGitHub(), self.candidates(40), radar.build_adopt_diff_query
            )
        self.assertEqual([query.count("pullRequest(number:") for query in calls], [15, 15, 10])
        self.assertEqual((requests, points), (3, 2))
        self.assertEqual(answers[0]["additions"], 10)
        self.assertEqual(answers[15:30], [None] * 15)
        self.assertEqual(answers[39]["additions"], 400)
        self.assertIn("no answer about 15 pull requests: 502 Bad Gateway", log.call_args_list[0].args[0])
        with patch.object(radar, "log"):
            self.assertEqual(radar._ask_about_pulls(FakeGitHub(), [], radar.build_adopt_diff_query), ([], 0, 0))

    # What a test scan says about a PR instead of the usual answer, by PR number.
    TURNS: ClassVar[dict] = {}

    def pull_answers(self, query):
        """Answer a turn or diff query. Every PR waits for its author and is 10 lines per PR number."""
        data = {}
        for index, number in enumerate(int(n) for n in re.findall(r"pullRequest\(number: (\d+)\)", query)):
            if "timelineItems" in query:
                turn = self.TURNS.get(number, self.turn((5, "member", "asks for changes")))
                data[f"pr{index}"] = {"pullRequest": turn}
            else:
                diff = {"mergeable": "MERGEABLE", "additions": number * 10, "deletions": number}
                data[f"pr{index}"] = {"pullRequest": diff}
        data["rateLimit"] = {"cost": 1, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"}
        return {"data": data}

    def test_blocking_label_normalization(self):
        self.assertEqual(radar.normalize_adopt_label("  Do-Not__Merge/X "), "do not merge x")
        self.assertEqual(radar.normalize_adopt_label("Won’t Fix"), "wont fix")
        for label in (
            "On-Hold",
            "status/BLOCKED",
            "WontFix",
            "wont-fix",
            "DO NOT MERGE",
            "Don't_Merge",
            "DNM",
            "won't fix",
            "Won’t Fix",
            "resolution: won't fix",
            "blocked-by-upstream",
            "status:on-hold",
            "Invalid",
            "currently not planned",
            "Potential Duplicate",
        ):
            with self.subTest(label=label):
                self.assertTrue(radar.is_blocking_adopt_label(label))
        for label in ("good first issue", "help wanted", "needs review", "unblocked", "dnmx", "holder"):
            with self.subTest(label=label):
                self.assertFalse(radar.is_blocking_adopt_label(label))

    def test_query_builder_searches_open_prs_and_requests_fields(self):
        query = radar.build_adopt_query(["owner/one", "other/two"], dt.date(2026, 11, 1), dt.date(2025, 12, 31))

        self.assertEqual(query.count(": search(type: ISSUE, first: 100"), 2)
        self.assertIn(
            "repo:owner/one is:pr is:open updated:<2026-11-01 created:>=2025-12-31 sort:updated-asc",
            query,
        )
        self.assertIn(
            "repo:other/two is:pr is:open updated:<2026-11-01 created:>=2025-12-31 sort:updated-asc",
            query,
        )
        for field in (
            "number title url state isDraft createdAt updatedAt authorAssociation",
            "author { __typename login }",
            "labels(first: 20) { nodes { name } }",
            "closingIssuesReferences(first: 10) { nodes { url state } }",
            "pageInfo { hasNextPage endCursor }",
            "rateLimit { cost remaining resetAt }",
        ):
            self.assertIn(field, query)
        # GitHub works these out per PR, and a search returns far more PRs than make the list (see
        # ADOPT_DETAIL_BATCH): in the search they made the whole scan about twenty times slower.
        for slow in ("reviewDecision", "additions", "deletions"):
            self.assertNotIn(slow, query)
        paged = radar.build_adopt_query(
            ["owner/one"],
            dt.date(2026, 11, 1),
            dt.date(2025, 12, 31),
            cursors={"owner/one": "CUR1"},
        )
        self.assertIn('after: "CUR1"', paged)

    def test_eligible_repositories_need_a_known_merge_rate_of_at_least_point_three(self):
        repositories = {
            "a/at-threshold": {"external_prs": {"merge_rate": 0.3}},
            "b/above": {"external_prs": {"merge_rate": 1.0}},
            "c/below": {"external_prs": {"merge_rate": 0.2999}},
            "d/unknown": {"external_prs": {"merge_rate": None}},
            "e/no-stats": {},
            "f/missing": {"external_prs": {}},
            "g/not-a-number": {"external_prs": {"merge_rate": False}},
        }
        self.assertEqual(radar.adopt_eligible_repositories(repositories), ["a/at-threshold", "b/above"])

    def test_batch_failure_retries_each_repo_and_sums_points(self):
        calls = []
        pull = self.pull

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                if "repo:owner/one" in query and "repo:owner/two" in query:
                    raise RuntimeError("batch failed")
                if "repo:owner/one" in query:
                    nodes = [pull(20)]
                    cost = 1
                else:
                    nodes = [pull(5), pull(3)]
                    cost = 2
                return {
                    "data": {
                        "adopt0": {
                            "nodes": nodes,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        },
                        "rateLimit": {"cost": cost, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"},
                    }
                }

        entries, _elapsed, _api, batches, points, successful = radar.fetch_adopt_pull_requests(
            FakeGitHub(), ["owner/one", "owner/two"], self.now
        )

        self.assertEqual(batches, 1)
        self.assertEqual(successful, 2)
        self.assertEqual(points, 3)
        self.assertEqual(len(calls), 3)
        self.assertIn("repo:owner/one", calls[0])
        self.assertIn("repo:owner/two", calls[0])
        self.assertEqual(
            [(entry["repo"], entry["number"]) for entry in entries],
            [("owner/one", 20), ("owner/two", 3), ("owner/two", 5)],
        )

    def test_fetch_batches_six_repositories_at_a_time(self):
        calls = []

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                count = query.count(": search(type: ISSUE, first: 100")
                data = {
                    f"adopt{index}": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                    }
                    for index in range(count)
                }
                data["rateLimit"] = {"cost": count, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"}
                return {"data": data}

        repos = [f"owner/r{index}" for index in range(7)]
        entries, _elapsed, _api, batches, points, successful = radar.fetch_adopt_pull_requests(
            FakeGitHub(), repos, self.now
        )

        self.assertEqual(entries, [])
        self.assertEqual(batches, 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].count(": search(type: ISSUE, first: 100"), 6)
        self.assertEqual(calls[1].count(": search(type: ISSUE, first: 100"), 1)
        self.assertEqual(points, 7)
        self.assertEqual(successful, 7)

    def test_pagination_follows_next_page_per_repository(self):
        calls = []
        pull = self.pull

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                if "after:" in query:
                    nodes = [pull(2)]
                    page_info = {"hasNextPage": False, "endCursor": None}
                    cost = 3
                else:
                    nodes = [pull(1)]
                    page_info = {"hasNextPage": True, "endCursor": "CUR1"}
                    cost = 2
                return {
                    "data": {
                        "adopt0": {"nodes": nodes, "pageInfo": page_info},
                        "rateLimit": {"cost": cost, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"},
                    }
                }

        entries, _elapsed, _api, batches, points, successful = radar.fetch_adopt_pull_requests(
            FakeGitHub(), ["owner/one"], self.now
        )

        self.assertEqual([entry["number"] for entry in entries], [1, 2])
        self.assertEqual(batches, 1)
        self.assertEqual(points, 5)
        self.assertEqual(successful, 1)
        self.assertEqual(len(calls), 2)
        self.assertIn('after: "CUR1"', calls[1])

    def test_adopt_writes_sorted_entries_and_never_author_logins(self):
        nodes = self.rule_nodes()
        repo_one_nodes, repo_two_nodes = nodes[::2], nodes[1::2]
        pull_answers = self.pull_answers
        self.TURNS = {3: self.turn(), 34: self.turn((5, "member", "comments"), (6, "author", "comments"))}

        class FakeGitHub:
            def graphql(self, query):
                if "pullRequest(number:" in query:
                    return pull_answers(query)
                return {
                    "data": {
                        "adopt0": {
                            "nodes": repo_one_nodes,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        },
                        "adopt1": {
                            "nodes": repo_two_nodes,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                        },
                        "rateLimit": {"cost": 4, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"},
                    }
                }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            issues_path = root / "issues.json"
            adopt_path = root / "adopt.json"
            radar.write_json(
                issues_path,
                {
                    "repositories": {
                        "owner/below": {"external_prs": {"merge_rate": 0.2}},
                        "owner/one": {"external_prs": {"merge_rate": 0.3}, "language": "Rust"},
                        "owner/two": {"external_prs": {"merge_rate": 0.8}},
                        "owner/unknown": {"external_prs": {"merge_rate": None}},
                    }
                },
            )
            with patch.object(radar, "log") as log:
                payload = radar.adopt(FakeGitHub(), now=self.now, issues_path=issues_path, adopt_path=adopt_path)
            self.assertIsNotNone(payload)
            raw = adopt_path.read_text(encoding="utf-8")
            written = json.loads(raw)

        self.assertEqual(written["generated_at"], "2026-12-31T12:00:00+00:00")
        pairs = [(entry["repo"], entry["number"]) for entry in written["pull_requests"]]
        self.assertEqual(pairs, sorted(pairs))
        self.assertEqual({entry["repo"] for entry in written["pull_requests"]}, {"owner/one", "owner/two"})
        # The project's language on the day of the scan, so /adopt/ can still group a pull request after
        # its project has left the listing.
        self.assertEqual(
            {entry["repo"]: entry["language"] for entry in written["pull_requests"]},
            {"owner/one": "Rust", "owner/two": None},
        )
        for entry in written["pull_requests"]:
            self.assertEqual(set(entry), self.entry_keys)
            self.assertEqual(entry["waiting"], "changes_requested")
            self.assertIs(entry["conflicts"], False)
            self.assertEqual(entry["additions"], entry["number"] * 10)
        # PR 3 was never answered and the author of 34 replied last: counted, not listed.
        self.assertEqual(sorted(number for _repo, number in pairs), [1, 2, 33])
        self.assertEqual(written["left_out"], {"no_answer": 1, "author_last": 1, "approved": 0, "unclear": 0})
        self.assertEqual(written["eligible_projects"], 2)
        for login in (*self.logins, "maintainer"):
            with self.subTest(login=login):
                self.assertNotIn(login, raw)
        summary = log.call_args_list[-1].args[0]
        self.assertIn("2 eligible repositories", summary)
        self.assertIn("1 batches", summary)
        self.assertIn("4 GraphQL points", summary)
        self.assertIn("3 entries written, left out: 1 no_answer, 1 author_last, 0 approved, 0 unclear", summary)
        self.assertIn("api ", summary)
        self.assertIn("elapsed ", summary)

    def test_all_requests_failed_keeps_existing_adopt_file(self):
        class FailingGitHub:
            def graphql(self, query):
                raise RuntimeError("offline")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            issues_path = root / "issues.json"
            adopt_path = root / "adopt.json"
            radar.write_json(
                issues_path,
                {"repositories": {"owner/one": {"external_prs": {"merge_rate": 0.5}}}},
            )
            existing = {"generated_at": "2026-12-30T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}
            radar.write_json(adopt_path, existing)
            with patch.object(radar, "log"):
                result = radar.adopt(FailingGitHub(), now=self.now, issues_path=issues_path, adopt_path=adopt_path)

            self.assertIsNone(result)
            self.assertEqual(radar.read_json(adopt_path, None), existing)

    def test_cli_adopt_dispatches_without_languages_config(self):
        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}),
            patch.object(radar, "GitHub") as github,
            patch.object(radar, "adopt") as adopt_command,
        ):
            self.assertEqual(radar.main(["adopt", "--languages", "Rust"]), 0)

        github.assert_called_once_with("test-token")
        adopt_command.assert_called_once_with(github.return_value, force=False)

    def test_cli_adopt_exits_1_when_the_scan_wrote_nothing(self):
        # refresh.yml keeps going (continue-on-error), but the step shows as failed instead of green.
        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}),
            patch.object(radar, "GitHub"),
            patch.object(radar, "adopt", return_value=None),
        ):
            self.assertEqual(radar.main(["adopt"]), 1)

    def test_cli_adopt_passes_force_on(self):
        with (
            patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}),
            patch.object(radar, "GitHub"),
            patch.object(radar, "adopt") as adopt_command,
        ):
            self.assertEqual(radar.main(["adopt", "--force"]), 0)
        self.assertIs(adopt_command.call_args.kwargs["force"], True)

    RATE_LIMITED: ClassVar[dict] = {
        "data": None,
        "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded for user ID 1."}],
    }

    def answer(self, query, cost=12):
        """A full answer to any adopt query: one stalled PR per repository asked for, then what it says about each."""
        if "pullRequest(number:" in query:
            return self.pull_answers(query)
        count = query.count(": search(type: ISSUE, first: 100")
        data = {
            f"adopt{index}": {"nodes": [self.pull(index + 1)], "pageInfo": {"hasNextPage": False, "endCursor": None}}
            for index in range(count)
        }
        data["rateLimit"] = {"cost": cost, "remaining": 100, "resetAt": "2026-12-31T13:00:00Z"}
        return {"data": data}

    def test_rate_limit_stops_the_scan_without_asking_again_for_each_repository(self):
        calls = []
        answer = self.answer
        limited = self.RATE_LIMITED

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                return answer(query) if len(calls) == 1 else limited

        repos = [f"owner/r{index:02d}" for index in range(18)]
        with self.assertRaises(radar.GraphQLRateLimited) as raised:
            radar.fetch_adopt_pull_requests(FakeGitHub(), repos, self.now)

        # The first batch of 6 worked, the second hit the limit: no single-repository retries, no third batch.
        self.assertEqual(len(calls), 2)
        self.assertEqual(str(raised.exception), "after 6 of 18 repositories")

    def test_rate_limit_on_a_later_page_stops_the_scan_too(self):
        calls = []
        pull = self.pull
        limited = self.RATE_LIMITED

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                if "after:" in query:
                    return limited
                return {
                    "data": {
                        "adopt0": {"nodes": [pull(1)], "pageInfo": {"hasNextPage": True, "endCursor": "CUR1"}},
                        "rateLimit": {"cost": 2, "remaining": 0, "resetAt": "2026-12-31T13:00:00Z"},
                    }
                }

        with self.assertRaises(radar.GraphQLRateLimited):
            radar.fetch_adopt_pull_requests(FakeGitHub(), ["owner/one"], self.now)
        self.assertEqual(len(calls), 2)

    def scan(self, github, repositories, existing=None, **options):
        """Run adopt() on a temporary issues.json; returns (result, what data/adopt.json holds afterwards)."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            issues_path, adopt_path = root / "issues.json", root / "adopt.json"
            radar.write_json(
                issues_path, {"repositories": {name: {"external_prs": {"merge_rate": 0.5}} for name in repositories}}
            )
            if existing is not None:
                radar.write_json(adopt_path, existing)
            with patch.object(radar, "log") as log:
                result = radar.adopt(github, now=self.now, issues_path=issues_path, adopt_path=adopt_path, **options)
            self.logged = [entry.args[0] for entry in log.call_args_list]
            return result, radar.read_json(adopt_path, None)

    def test_a_scan_cut_short_by_the_rate_limit_keeps_the_existing_file(self):
        # 54 of 60 repositories answered, which meets ADOPT_MIN_COVERAGE. A list cut off at the limit
        # would still look complete for a week, so it is never written.
        calls = []
        answer = self.answer
        limited = self.RATE_LIMITED

        class FakeGitHub:
            def graphql(self, query):
                calls.append(query)
                return answer(query) if len(calls) <= 9 else limited

        existing = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}
        result, written = self.scan(FakeGitHub(), [f"owner/r{index:02d}" for index in range(60)], existing)

        self.assertGreaterEqual(54, 60 * radar.ADOPT_MIN_COVERAGE)
        self.assertIsNone(result)
        self.assertEqual(written, existing)
        self.assertEqual(len(calls), 10)
        self.assertIn("the GraphQL rate limit ran out after 54 of 60 repositories", self.logged[-1])
        self.assertIn("keeping the existing data/adopt.json", self.logged[-1])

    def test_a_scan_that_reached_too_few_repositories_keeps_the_existing_file(self):
        answer = self.answer

        def github(failing):
            class FakeGitHub:
                def graphql(self, query):
                    # A whole batch fails first; asked again one by one, these repositories keep failing.
                    if any(f"repo:{name} " in query for name in failing):
                        raise RuntimeError("502 Bad Gateway")
                    return answer(query)

            return FakeGitHub()

        repos = [f"owner/r{index:02d}" for index in range(20)]
        existing = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}

        # 17 of 20 is under the 90% floor.
        result, written = self.scan(github(repos[:3]), repos, existing)
        self.assertIsNone(result)
        self.assertEqual(written, existing)
        self.assertIn("only 17 of 20 repositories could be scanned", self.logged[-1])

        # 18 of 20 is enough: two unreachable repositories don't hold back the other eighteen.
        result, written = self.scan(github(repos[:2]), repos, existing)
        self.assertEqual(written["generated_at"], "2026-12-31T12:00:00+00:00")
        self.assertEqual(len(result["pull_requests"]), 18)
        self.assertEqual(len(written["pull_requests"]), 18)

    EXISTING: ClassVar[dict] = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}

    def test_a_limit_while_asking_who_acted_last_keeps_the_existing_file(self):
        # Without these answers most PRs would be "unclear", and the short list would stay for a week.
        answer = self.answer
        limited = self.RATE_LIMITED

        class FakeGitHub:
            def graphql(self, query):
                return limited if "timelineItems" in query else answer(query)

        result, written = self.scan(FakeGitHub(), [f"owner/r{index:02d}" for index in range(12)], self.EXISTING)
        self.assertIsNone(result)
        self.assertEqual(written, self.EXISTING)
        self.assertIn("the GraphQL rate limit ran out after asking about 0 of 12 pull requests", self.logged[-1])

    def test_too_few_answers_about_who_acted_last_keep_the_existing_file(self):
        answer = self.answer

        def github(failing):
            class FakeGitHub:
                def graphql(self, query):
                    if "timelineItems" in query and f'name: "r{failing:03}"' in query:
                        raise RuntimeError("504 Gateway Timeout")
                    return answer(query)

            return FakeGitHub()

        repos = [f"owner/r{index:03d}" for index in range(152)]
        # 150 to 151 are the last request of 15. Without them 150 of 152 are answered, which is enough.
        result, written = self.scan(github(151), repos, self.EXISTING)
        self.assertEqual(len(written["pull_requests"]), 150)
        self.assertEqual(result["left_out"]["unclear"], 2)
        # One missing request of 15 out of 20 is not.
        result, written = self.scan(github(3), repos[:20], self.EXISTING)
        self.assertIsNone(result)
        self.assertEqual(written, self.EXISTING)
        self.assertIn("GitHub answered about only 5 of 20 pull requests", self.logged[-1])

    def test_half_an_answer_about_who_acted_last_is_none(self):
        # GitHub sends the rest with null in its place when a part of a query fails. Counted as answers, these would
        # all be "unclear" and an empty list would replace the old one.
        answer = self.answer

        def github(half, name, value):
            class FakeGitHub:
                def graphql(self, query):
                    found = answer(query)
                    if "timelineItems" in query:
                        for index in range(half):
                            pull = found["data"][f"pr{index}"]["pullRequest"]
                            found["data"][f"pr{index}"]["pullRequest"] = {**pull, name: value}
                    return found

            return FakeGitHub()

        repos = [f"owner/r{index:02d}" for index in range(10)]
        for name in ("reviews", "commits", "timelineItems"):
            for value in (None, {"nodes": None}):
                with self.subTest(name=name, value=value):
                    result, written = self.scan(github(2, name, value), repos, self.EXISTING)
                    self.assertIsNone(result)
                    self.assertEqual(written, self.EXISTING)
                    self.assertIn("GitHub answered about only 8 of 10 pull requests", self.logged[-1])
                    # Nine whole answers of ten are enough. The tenth PR stays out, as with no answer.
                    result, _written = self.scan(github(1, name, value), repos, self.EXISTING)
                    self.assertEqual(len(result["pull_requests"]), 9)
                    self.assertEqual(result["left_out"]["unclear"], 1)
        # An empty list is an answer: these six have a review and nothing else.
        nothing = {"pageInfo": {"hasPreviousPage": False}, "nodes": []}
        result, _written = self.scan(github(6, "timelineItems", nothing), repos, self.EXISTING)
        self.assertEqual(len(result["pull_requests"]), 10)

    def test_searches_that_find_nothing_at_all_keep_the_existing_file(self):
        answer = self.answer

        class FakeGitHub:
            def graphql(self, query):
                found = answer(query)
                for name in found["data"]:
                    if name.startswith("adopt"):
                        found["data"][name]["nodes"] = []
                return found

        for existing in (None, self.EXISTING):
            for force in (False, True):
                with self.subTest(existing=existing, force=force):
                    result, written = self.scan(FakeGitHub(), ["owner/one", "owner/two"], existing, force=force)
                    self.assertIsNone(result)
                    self.assertEqual(written, existing)
                    self.assertIn("the searches in 2 repositories found no quiet pull request", self.logged[-1])

    def test_conflicts_github_did_not_know_yet_are_asked_about_once_more(self):
        calls = []
        answer = self.answer

        class FakeGitHub:
            def graphql(self, query):
                found = answer(query)
                if "mergeable" in query:
                    calls.append(query.count("pullRequest(number:"))
                    if len(calls) == 1:
                        found["data"]["pr1"]["pullRequest"]["mergeable"] = "UNKNOWN"
                        found["data"]["pr2"]["pullRequest"]["mergeable"] = "UNKNOWN"
                    else:
                        found["data"]["pr0"]["pullRequest"]["mergeable"] = "CONFLICTING"
                        found["data"]["pr1"]["pullRequest"] = None
                return found

        result, _written = self.scan(FakeGitHub(), [f"owner/r{index}" for index in range(6)])
        self.assertEqual(calls, [6, 2])
        entries = result["pull_requests"]
        self.assertEqual([entry["conflicts"] for entry in entries], [False, True, None, False, False, False])
        # The second time, GitHub said nothing about the third one. What it said first stays.
        self.assertEqual(entries[2]["additions"], 30)

    def test_far_fewer_eligible_projects_than_last_time_keep_the_existing_file(self):
        # An issue refresh that ran out of budget before the merge rates: only 5 of the last 10 projects have one.
        github = self.budget_client(5000, 4_000_000_000)
        existing = {**self.EXISTING, "eligible_projects": 10}
        repos = [f"owner/r{index}" for index in range(10)]
        result, written = self.scan(github, repos[:5], existing)
        self.assertIsNone(result)
        self.assertEqual(written, existing)
        self.assertEqual(self.graphql_calls, 0)
        self.assertIn("only 5 repositories are eligible, 10 were at the last scan", self.logged[-1])

        # --force writes it anyway, and so does a drop like the ones that happen from day to day.
        self.assertEqual(self.scan(github, repos[:5], existing, force=True)[1]["eligible_projects"], 5)
        self.assertEqual(self.scan(github, repos[:6], existing)[1]["eligible_projects"], 6)
        # A file from before the number was kept, or an unreadable one, has nothing to compare with.
        for last in (self.EXISTING, {"eligible_projects": "ten"}, [10]):
            with self.subTest(last=last):
                self.assertEqual(self.scan(github, repos[:5], last)[1]["eligible_projects"], 5)

    def test_no_eligible_project_writes_no_empty_list(self):
        for existing in (None, self.EXISTING):
            with self.subTest(existing=existing):
                result, written = self.scan(self.budget_client(5000, 4_000_000_000), [], existing)
                self.assertIsNone(result)
                self.assertEqual(written, existing)
                self.assertIn("no repository has a known merge rate", self.logged[-1])

    def budget_client(self, remaining, reset_at, limit=5000):
        answer = self.answer
        test = self

        class FakeGitHub:
            def rate_limit(self):
                return {"resources": {"graphql": {"limit": limit, "remaining": remaining, "reset": reset_at}}}

            def graphql(self, query):
                test.graphql_calls += 1
                return answer(query)

        self.graphql_calls = 0
        return FakeGitHub()

    def test_waits_for_a_near_reset_when_the_budget_is_short(self):
        # 12 repositories are 2 batches, and about 24 PRs to ask about: 29 points. 10 are left, and the reset
        # is 4 minutes off.
        clock = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)
        reset = int((clock + dt.timedelta(minutes=4)).timestamp())
        with patch.object(radar, "now_utc", return_value=clock), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(self.budget_client(10, reset), [f"owner/r{index:02d}" for index in range(12)])

        sleep.assert_called_once_with(245)
        # Two searches, then one request for who acted last on the 12 PRs they found and one for their size.
        self.assertEqual(self.graphql_calls, 4)
        self.assertEqual(len(result["pull_requests"]), 12)
        self.assertEqual(written, result)
        self.assertEqual({entry["waiting"] for entry in written["pull_requests"]}, {"changes_requested"})
        self.assertEqual({entry["additions"] for entry in written["pull_requests"]}, {10, 20, 30, 40, 50, 60})
        self.assertTrue(any("waiting 245s" in line for line in self.logged), self.logged)

    def test_enough_budget_starts_at_once(self):
        with patch.object(radar.time, "sleep") as sleep:
            result, _written = self.scan(self.budget_client(29, 4_000_000_000), [f"owner/r{i:02d}" for i in range(12)])

        sleep.assert_not_called()
        self.assertEqual(len(result["pull_requests"]), 12)

    def test_a_short_budget_with_a_far_reset_leaves_the_scan_to_the_next_refresh(self):
        clock = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)
        reset = int((clock + dt.timedelta(minutes=40)).timestamp())
        existing = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}
        with patch.object(radar, "now_utc", return_value=clock), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(
                self.budget_client(10, reset), [f"owner/r{index:02d}" for index in range(12)], existing
            )

        sleep.assert_not_called()
        self.assertEqual(self.graphql_calls, 0)
        self.assertIsNone(result)
        self.assertEqual(written, existing)
        self.assertIn("resets in 40 minutes", self.logged[-2])
        self.assertIn("the next refresh scans again", self.logged[-1])

    def test_the_budget_it_asks_for_covers_a_full_scan(self):
        # What the full scan of 1 January 2027 cost, with 905 eligible repositories.
        with patch.object(radar, "wait_for_graphql_budget", return_value=False) as budget:
            self.scan(object(), [f"owner/r{index:03}" for index in range(905)])
        needed = budget.call_args.args[1]
        # Two PRs to ask about per repository, 15 at a time, on top of the searches.
        self.assertAlmostEqual(needed, 151 * 12 * 1.1 + 121)
        self.assertGreater(needed, 1_844 + 113)
        self.assertLess(needed, 2_300)

    def test_a_token_whose_hourly_limit_is_too_small_does_not_wait_for_a_reset(self):
        # The built-in Actions token (a fork with no RADAR_TOKEN): waiting for the reset would never be enough.
        clock = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)
        reset = int((clock + dt.timedelta(minutes=2)).timestamp())
        with patch.object(radar, "now_utc", return_value=clock), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(
                self.budget_client(15, reset, limit=20), [f"owner/r{index:02d}" for index in range(12)]
            )

        sleep.assert_not_called()
        self.assertEqual(self.graphql_calls, 0)
        self.assertIsNone(result)
        self.assertIsNone(written)
        self.assertIn("this token gets 20 an hour", self.logged[-2])

    def test_budget_is_unknown_when_github_does_not_say(self):
        class Silent:
            def rate_limit(self):
                raise RuntimeError("GET /rate_limit failed: 500")

        class Odd:
            def rate_limit(self):
                return {"resources": {"graphql": {"limit": 5000, "remaining": "many", "reset": None}}}

        class NoLimit:
            def rate_limit(self):
                return {"resources": {"graphql": {"remaining": 10, "reset": 1798799177}}}

        for client in (Silent(), Odd(), NoLimit(), object()):
            with self.subTest(client=type(client).__name__):
                self.assertIsNone(radar.graphql_budget(client))
                with patch.object(radar.time, "sleep") as sleep:
                    self.assertTrue(radar.wait_for_graphql_budget(client, 2000, radar.ScanPatience(900)))
                sleep.assert_not_called()

    def test_budget_reads_the_graphql_resource(self):
        remaining, reset_at, limit = radar.graphql_budget(self.budget_client(1234, 1798799177))
        self.assertEqual((remaining, limit), (1234, 5000))
        self.assertEqual(reset_at, dt.datetime(2027, 1, 1, 10, 26, 17, tzinfo=dt.UTC))

    CLOCK = dt.datetime(2026, 12, 31, 12, 0, tzinfo=dt.UTC)

    def limited_client(self, limited_calls, reset_in, *, remaining=5000, budget_reset_in=None):
        """A client whose answers number ``limited_calls`` say the budget is used up and resets in ``reset_in``.

        Like the real one, it remembers the reset time the last answer carried (GitHub.rate_limit_reset).
        /rate_limit shows ``remaining`` points and its own reset: GitHub keeps more than one count of the
        budget, so the one shown there can be full while the one that answers is empty.
        """
        answer = self.answer
        limited = self.RATE_LIMITED
        reset = (self.CLOCK + reset_in).timestamp()
        budget_reset = (self.CLOCK + (budget_reset_in or reset_in)).timestamp()
        test = self

        class FakeGitHub:
            rate_limit_reset = None

            def rate_limit(self):
                return {"resources": {"graphql": {"limit": 5000, "remaining": remaining, "reset": budget_reset}}}

            def graphql(self, query):
                test.graphql_calls += 1
                self.rate_limit_reset = reset
                return limited if test.graphql_calls in limited_calls else answer(query)

        self.graphql_calls = 0
        return FakeGitHub()

    def test_a_limit_reached_during_the_scan_waits_for_the_reset_the_answer_named(self):
        # /rate_limit promised 5,000 points, but the second search is answered "used up, back in 3 minutes".
        github = self.limited_client({2}, dt.timedelta(minutes=3))
        with patch.object(radar, "now_utc", return_value=self.CLOCK), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(github, [f"owner/r{index:02d}" for index in range(12)])

        sleep.assert_called_once_with(185)
        # Search, search (limited), the same search again, then who acted last and the sizes: nothing was skipped.
        self.assertEqual(self.graphql_calls, 5)
        self.assertEqual(len(result["pull_requests"]), 12)
        self.assertEqual(written, result)
        self.assertTrue(any("waiting 185s for the reset" in line for line in self.logged), self.logged)

    def test_a_limit_reached_while_asking_who_acted_last_is_waited_out_too(self):
        github = self.limited_client({3}, dt.timedelta(minutes=2))
        with patch.object(radar, "now_utc", return_value=self.CLOCK), patch.object(radar.time, "sleep") as sleep:
            result, _written = self.scan(github, [f"owner/r{index:02d}" for index in range(12)])

        sleep.assert_called_once_with(125)
        self.assertEqual(self.graphql_calls, 5)
        self.assertEqual({entry["additions"] for entry in result["pull_requests"]}, {10, 20, 30, 40, 50, 60})

    def test_a_reset_further_away_than_the_scan_may_wait_ends_it(self):
        github = self.limited_client({2}, dt.timedelta(minutes=40))
        existing = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}
        with patch.object(radar, "now_utc", return_value=self.CLOCK), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(github, [f"owner/r{index:02d}" for index in range(12)], existing)

        sleep.assert_not_called()
        self.assertEqual(self.graphql_calls, 2)
        self.assertIsNone(result)
        self.assertEqual(written, existing)
        self.assertIn("resets in 40 minutes, longer than the scan may still wait", self.logged[-2])
        self.assertIn("keeping the existing data/adopt.json", self.logged[-1])

    def test_the_waits_of_one_scan_add_up_to_fifteen_minutes_at_most(self):
        # 10 minutes before the first search, then the limit again with the reset 6 minutes off: 16 is too long.
        github = self.limited_client(
            {1}, dt.timedelta(minutes=6), remaining=10, budget_reset_in=dt.timedelta(minutes=10)
        )
        existing = {"generated_at": "2026-12-20T00:00:00+00:00", "pull_requests": [{"repo": "keep/me"}]}
        with patch.object(radar, "now_utc", return_value=self.CLOCK), patch.object(radar.time, "sleep") as sleep:
            result, written = self.scan(github, [f"owner/r{index:02d}" for index in range(12)], existing)

        sleep.assert_called_once_with(605)
        self.assertEqual(radar.ADOPT_MAX_WAIT_SECONDS, 900)
        self.assertEqual(self.graphql_calls, 1)
        self.assertIsNone(result)
        self.assertEqual(written, existing)

    def test_a_limit_that_outlasts_its_reset_time_gets_a_minute(self):
        # A secondary limit: the reset time in the answer has already passed and the limit still holds.
        github = self.limited_client({1}, dt.timedelta(seconds=-30))
        with patch.object(radar, "now_utc", return_value=self.CLOCK), patch.object(radar.time, "sleep") as sleep:
            result, _written = self.scan(github, [f"owner/r{index:02d}" for index in range(6)])

        sleep.assert_called_once_with(60.0)
        self.assertEqual(len(result["pull_requests"]), 6)

    def test_patience_counts_down_and_refuses_what_is_left_over(self):
        patience = radar.ScanPatience(100)
        with patch.object(radar.time, "sleep") as sleep:
            self.assertTrue(patience.wait(0))
            self.assertTrue(patience.wait(-5))
            self.assertTrue(patience.wait(60))
            self.assertFalse(patience.wait(41))
            self.assertTrue(patience.wait(40))
            self.assertFalse(patience.wait(0.5))
        self.assertEqual(sleep.call_args_list, [call(60), call(40)])

    def test_an_answer_without_a_reset_time_is_not_waited_for(self):
        for reset in (None, True, "soon", float("nan"), float("inf")):
            with self.subTest(reset=reset):
                client = type("Client", (), {"rate_limit_reset": reset})()
                with patch.object(radar.time, "sleep") as sleep:
                    self.assertFalse(radar.wait_for_graphql_reset(client, radar.ScanPatience(900)))
                sleep.assert_not_called()


class ScanFreshnessTests(unittest.TestCase):
    """--if-older-than-days: the weekly scans go by the age of their data, not by the clock."""

    NOW = dt.datetime(2027, 1, 4, 14, 19, tzinfo=dt.UTC)  # a Monday refresh that GitHub started 9 hours late

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "adopt.json"

    def write(self, text):
        self.path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")

    def stamped(self, generated_at):
        self.write({"generated_at": generated_at, "pull_requests": []})

    def test_age_comes_from_generated_at(self):
        for generated_at, days in (
            ("2027-01-04T14:19:00+00:00", 0.0),
            ("2027-01-03T14:19:00+00:00", 1.0),
            ("2026-12-28T15:27:05Z", 6.952719907407407),
            ("2026-12-29T02:19:00+12:00", 7.0),
            # No offset means UTC, like every timestamp the pipeline writes.
            ("2026-12-29T14:19:00", 6.0),
        ):
            with self.subTest(generated_at=generated_at):
                self.stamped(generated_at)
                self.assertAlmostEqual(radar.scan_age_days(self.path, self.NOW), days)

    def test_age_is_unknown_when_the_file_cannot_say(self):
        self.assertIsNone(radar.scan_age_days(self.path, self.NOW), "missing file")
        for label, content in (
            ("empty file", ""),
            ("not JSON", "{not json"),
            ("a list", [{"generated_at": "2027-01-03T00:00:00+00:00"}]),
            ("no timestamp", {"pull_requests": []}),
            ("timestamp is a number", {"generated_at": 1798761600}),
            ("timestamp is not a date", {"generated_at": "last Monday"}),
            # A clock that ran ahead, or a hand-edited file: a week of skipped scans is worse than one extra.
            ("stamped in the future", {"generated_at": "2027-01-04T14:19:01+00:00"}),
        ):
            with self.subTest(label):
                self.write(content)
                self.assertIsNone(radar.scan_age_days(self.path, self.NOW))
        self.path.write_bytes(b"\xff\xfe not utf-8")
        self.assertIsNone(radar.scan_age_days(self.path, self.NOW), "unreadable bytes")

    def fresh(self, max_age_days):
        with patch.object(radar, "log") as log:
            result = radar.scan_is_fresh("adopt", self.path, max_age_days, self.NOW)
        self.logged = log.call_args_list[-1].args[0] if log.call_args_list else ""
        return result

    def test_skips_only_while_the_data_is_newer_than_the_limit(self):
        for generated_at, fresh in (
            ("2027-01-04T13:00:00+00:00", True),  # the morning refresh already scanned today
            ("2026-12-29T14:19:01+00:00", True),  # one second short of 6 days
            ("2026-12-29T14:19:00+00:00", False),  # exactly 6 days
            ("2026-12-28T15:27:05+00:00", False),  # last Monday's run
            ("2026-01-04T00:00:00+00:00", False),
        ):
            with self.subTest(generated_at=generated_at):
                self.stamped(generated_at)
                self.assertIs(self.fresh(6), fresh)

    def test_says_why_it_skips_or_scans(self):
        self.stamped("2027-01-03T02:19:00+00:00")
        self.assertTrue(self.fresh(6))
        self.assertEqual(self.logged, "adopt: skipping, adopt.json is 1.5 days old and the scan runs every 6 days")

        self.stamped("2026-12-28T02:19:00+00:00")
        self.assertFalse(self.fresh(6))
        self.assertEqual(self.logged, "adopt: adopt.json is 7.5 days old, scanning")

        self.path.unlink()
        self.assertFalse(self.fresh(6))
        self.assertEqual(self.logged, "adopt: adopt.json is missing or has no usable generated_at, scanning")

    def test_scans_when_the_file_is_missing_unreadable_or_unstamped(self):
        self.assertFalse(self.fresh(6))
        for content in ("{not json", {"pull_requests": []}, {"generated_at": "2027-02-01T00:00:00+00:00"}):
            with self.subTest(content=content):
                self.write(content)
                self.assertFalse(self.fresh(6))

    def test_without_the_option_the_scan_always_runs(self):
        self.stamped("2027-01-04T14:00:00+00:00")
        self.assertFalse(self.fresh(None))
        self.assertEqual(self.logged, "")
        # 0 days: nothing is newer than that.
        self.assertFalse(self.fresh(0))

    def run_cli(self, command, *args, path_name, scan_name):
        with (
            patch.object(radar, path_name, self.path),
            patch.object(radar, "now_utc", return_value=self.NOW),
            patch.object(radar, "load_config", return_value={"languages": {"Python": "python"}}),
            patch.object(radar, "GitHub") as github,
            patch.object(radar, scan_name) as scan,
            patch.object(radar, "log"),
            patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}),
        ):
            code = radar.main([command, *args])
        return code, scan.call_count, github.call_count

    def test_cli_skips_both_scans_while_their_data_is_fresh(self):
        for command, path_name, scan_name in (
            ("adopt", "ADOPT_PATH", "adopt"),
            ("maintainer-wanted", "MAINTAINER_WANTED_PATH", "collect_maintainer_wanted"),
        ):
            names = {"path_name": path_name, "scan_name": scan_name}
            with self.subTest(command=command):
                # The same refresh, the same day: the second run leaves the file alone and needs no token.
                self.stamped("2027-01-04T02:00:00+00:00")
                self.assertEqual(self.run_cli(command, "--if-older-than-days", "6", **names), (0, 0, 0))
                # Six days on, or with no file at all, it scans.
                self.stamped("2026-12-28T15:27:05+00:00")
                self.assertEqual(self.run_cli(command, "--if-older-than-days", "6", **names), (0, 1, 1))
                self.path.unlink()
                self.assertEqual(self.run_cli(command, "--if-older-than-days", "6", **names), (0, 1, 1))
                # Without the option it always scans, however new the data is.
                self.stamped("2027-01-04T02:00:00+00:00")
                self.assertEqual(self.run_cli(command, **names), (0, 1, 1))

    def test_cli_rejects_a_negative_or_missing_number(self):
        for value in ("-1", "nan", "soon"):
            with self.subTest(value=value), patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as raised:
                radar.main(["adopt", "--if-older-than-days", value])
            self.assertEqual(raised.exception.code, 2)

    def test_a_failed_scan_is_tried_again_by_the_next_refresh(self):
        # adopt() leaves the file alone when it can't finish, so the timestamp stays old and the gate stays open.
        self.stamped("2026-12-20T00:00:00+00:00")
        issues = Path(self.temp.name) / "issues.json"
        radar.write_json(issues, {"repositories": {"owner/one": {"external_prs": {"merge_rate": 0.5}}}})

        class FailingGitHub:
            def graphql(self, query):
                raise RuntimeError("offline")

        with patch.object(radar, "log"):
            self.assertIsNone(radar.adopt(FailingGitHub(), now=self.NOW, issues_path=issues, adopt_path=self.path))
            self.assertFalse(radar.scan_is_fresh("adopt", self.path, 6, self.NOW))


class WeeklyScanWorkflowTests(unittest.TestCase):
    """refresh.yml runs the two weekly scans by the age of their data (#1085, #1086)."""

    SCANS: ClassVar[dict] = {
        "Find stalled outside pull requests": "python scripts/radar.py adopt --if-older-than-days 6 $FORCE",
        "Find projects asking for maintainers": "python scripts/radar.py maintainer-wanted --if-older-than-days 6",
    }

    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent
        workflow = (root / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
        steps = re.split(r"\n      - ", workflow)[1:]
        cls.names = [re.match(r"(?:name: )?(.*)", step).group(1) for step in steps]
        cls.steps = dict(zip(cls.names, steps, strict=True))
        # Comments explain the old clock check; only what the runner executes counts here.
        cls.code = {
            name: "\n".join(line for line in step.splitlines() if not line.lstrip().startswith("#"))
            for name, step in cls.steps.items()
        }

    def test_each_scan_is_one_command_gated_on_the_age_of_its_data(self):
        for name, command in self.SCANS.items():
            with self.subTest(step=name):
                self.assertIn(f"run: {command}\n", self.code[name] + "\n")

    def test_no_scan_looks_at_the_clock_or_the_event(self):
        # "Monday before 12:00 UTC" was checked at step time, an hour into a job GitHub starts hours late,
        # so most Mondays were skipped, and a manual run could never fill the page.
        for name in self.SCANS:
            with self.subTest(step=name):
                self.assertNotIn("date -u", self.code[name])
                self.assertNotIn("github.event_name", self.code[name])
                self.assertNotIn("schedule", self.code[name])

    def test_scans_run_on_every_full_refresh_and_never_block_it(self):
        for name in self.SCANS:
            with self.subTest(step=name):
                # Not on a test run with a language subset: its issues.json only has those projects.
                self.assertIn("if: ${{ steps.plan.outputs.mode == 'full' }}\n", self.code[name])
                self.assertIn("continue-on-error: true\n", self.code[name])
                self.assertRegex(self.code[name], r"timeout-minutes: \d+\n")
                self.assertIn("GITHUB_TOKEN: ${{ secrets.RADAR_TOKEN || github.token }}", self.code[name])

    def test_a_forced_refresh_forces_the_adopt_scan_too(self):
        # Without it a real drop in eligible projects would keep the old list for good.
        force = "          FORCE: ${{ inputs.force && '--force' || '' }}\n"
        self.assertIn(force, self.code["Find stalled outside pull requests"])
        self.assertIn(force, self.code["Collect issues"])

    def summary(self, files):
        """What the Python script of the Summary step prints with these files in data/."""
        script = textwrap.dedent(
            self.steps["Summary"].split("<<'PY' >> \"$GITHUB_STEP_SUMMARY\"\n")[1].split("PY\n")[0]
        )
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "data").mkdir()
            for name, text in files.items():
                (Path(tmp) / "data" / name).write_text(text, encoding="utf-8")
            run = subprocess.run([sys.executable, "-c", script], cwd=tmp, capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_the_summary_survives_a_scan_file_that_is_missing_or_broken(self):
        # The step runs before the commit: if it failed, the refreshed issues would be thrown away.
        issues = json.dumps({"issues": [1, 2], "repositories": {"a/b": {}}, "generated_at": "2027-01-01T00:00:00Z"})
        first = "**2** issues from **1** projects, generated 2027-01-01T00:00:00Z\n"
        scanned = "2026-12-28T00:00:00+00:00"
        good = {
            "adopt.json": json.dumps({"generated_at": scanned, "pull_requests": [1, 2, 3]}),
            "maintainer-wanted.json": json.dumps({"generated_at": scanned, "projects": [1]}),
        }
        self.assertEqual(
            self.summary({"issues.json": issues, **good}),
            f"{first}\n**3** stalled pull requests waiting for their author, scanned {scanned}\n"
            f"\n**1** projects asking for maintainers, scanned {scanned}\n",
        )
        for label, text in (("missing", None), ("cut off", '{"pull_req'), ("a list", "[]"), ("no rows", "{}")):
            with self.subTest(label):
                broken = {} if text is None else dict.fromkeys(good, text)
                said = self.summary({"issues.json": issues, **broken})
                self.assertTrue(said.startswith(first), said)
                self.assertIn("\nNo usable data/adopt.json: ", said)
                self.assertIn("\nNo usable data/maintainer-wanted.json: ", said)

    def test_the_adopt_step_outlasts_a_wait_for_the_rate_limit(self):
        minutes = int(re.search(r"timeout-minutes: (\d+)", self.code["Find stalled outside pull requests"]).group(1))
        # The longest wait, then the scan twice over: it took 12 and 14 minutes when it was measured, with the
        # pauses GitHub asked for.
        self.assertGreaterEqual(minutes * 60, radar.ADOPT_MAX_WAIT_SECONDS + 2 * 14 * 60)

    def test_scans_come_after_the_issue_refresh_and_before_the_commit(self):
        collect = self.names.index("Collect issues")
        commit = self.names.index("Commit updated data")
        render = self.names.index("Render the site from HEAD")
        for name in self.SCANS:
            with self.subTest(step=name):
                # After: the adopt scan reads this run's data/issues.json. Before: the commit picks up data/.
                self.assertLess(collect, self.names.index(name))
                self.assertLess(self.names.index(name), commit)
        # The deploy renders again after the commit, so the pages it ships read the new files.
        self.assertLess(commit, render)

    def test_the_commit_step_adds_the_data_folder_and_skips_test_runs(self):
        commit = self.code["Commit updated data"]
        self.assertIn("if: ${{ steps.plan.outputs.mode == 'full' }}", commit)
        # Both places: the normal commit, and the retry after a merge landed during the run.
        adds = re.findall(r"git add ([^\n]+)", commit)
        self.assertEqual(len(adds), 2)
        for paths in adds:
            self.assertIn("data", paths.split())
        self.assertIn('git checkout "$refresh" -- data', commit)
        for path in (radar.ADOPT_PATH, radar.MAINTAINER_WANTED_PATH):
            self.assertEqual(path.parent, radar.DATA_DIR)


class AdoptPageTests(unittest.TestCase):
    SCANNED = "2026-12-30T20:00:00+00:00"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(radar, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_data(self, name, payload):
        path = self.root / "data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
        return path

    def write_adopt(self, pulls, generated_at=SCANNED):
        return self.write_data("adopt.json", {"generated_at": generated_at, "pull_requests": pulls})

    def write_wanted(self, projects, generated_at=SCANNED):
        return self.write_data("maintainer-wanted.json", {"generated_at": generated_at, "projects": projects})

    def render(self, repositories, generated_at="2026-12-30T23:00:00+00:00", **options):
        count = radar.render_adopt_page(repositories, generated_at, **options)
        page = (self.root / "site" / "adopt" / "index.html").read_text(encoding="utf-8")
        return count, page

    def published(self, name):
        return json.loads((self.root / "site" / "data" / name).read_text(encoding="utf-8"))

    @staticmethod
    def pull(repo, number, **fields):
        return {
            "repo": repo,
            "number": number,
            "title": f"Fix {number}",
            "url": f"https://github.com/{repo}/pull/{number}",
            "updated": "2026-10-01",
            "linked_issue_url": f"https://github.com/{repo}/issues/{number + 100}",
            "draft": False,
            "waiting": "project_replied",
            "conflicts": None,
            "additions": None,
            "deletions": None,
            "same_issue": [],
            "language": None,
            **fields,
        }

    def test_caps_each_project_and_says_how_many_are_hidden(self):
        repositories = {"big/repo": {"language": "Go"}, "small/repo": {"language": "Go"}}
        pulls = [self.pull("big/repo", n, title=f"Big {n}", updated=f"2026-09-{n:02d}") for n in range(1, 8)]
        pulls.append(self.pull("small/repo", 1, title="Small one", updated="2026-09-20"))
        self.write_adopt(pulls)

        count, page = self.render(repositories)

        self.assertEqual(count, 6)
        self.assertIn("Big 5<", page)
        self.assertNotIn("Big 6<", page)
        self.assertIn("6 pull requests from 2 projects, checked ", page)
        self.assertIn(
            f"UTC</time>. Longest quiet first, up to 5 rows per project (2 more not shown). {self.REPLIED_NOTE}</p>",
            page,
        )
        self.assertIn('Go <span class="muted">6 pull requests in 2 projects</span>', page)
        # The project's longest-quiet pull request leads its row; the next four fold under it.
        self.assertEqual(page.count('<li class="irow adopt-row">'), 2)
        self.assertEqual(page.count("<details"), 1)
        fold_at = page.index("<summary>+4 more from this project</summary>")
        self.assertLess(page.index("Big 1<"), fold_at)
        self.assertLess(fold_at, page.index("Big 2<"))
        self.assertLess(page.index("Big 5<"), page.index("Small one"))
        self.assertIn(
            '<li class="adopt-rest">2 more not shown. They are among <a href="https://github.com/big/repo/pulls'
            '?q=is%3Apr+is%3Aopen+linked%3Aissue+sort%3Aupdated-asc">',
            page,
        )

    def test_a_project_that_left_radar_goes_with_the_next_render(self):
        self.write_adopt([self.pull("small/one", 1), self.pull("big/one", 2), self.pull("asked/out", 3)])
        source = {"kind": "topic", "topic": "looking-for-maintainer"}
        self.write_wanted([{"repo": name, "stars": 150, "source": source} for name in ("small/one", "big/one")])
        known = {"small/one": {"stars": 5, "added": "2026-12-30"}, "big/one": {"stars": 900, "added": "2026-12-30"}}
        config = {"discovery": {"floor_stars": 200}, "added": {}, "exclude": {"repositories": ["asked/*"]}}
        lines = self.write_data("added-projects.txt", "small/one\n")
        with (
            patch.object(radar, "KNOWN_PATH", self.write_data("known_repos.json", known)),
            patch.object(radar, "ADDED_PATH", lines),
        ):
            self.assertEqual(self.render({}, config=config)[0], 2)
            lines.write_text("# nobody\n", encoding="utf-8")
            count, page = self.render({}, config=config)
        self.assertEqual(count, 1)
        self.assertNotIn("small/one", page)
        self.assertNotIn("asked/out", page)
        self.assertEqual([row["repo"] for row in self.published("adopt.json")["pull_requests"]], ["big/one"])
        self.assertEqual([row["repo"] for row in self.published("maintainer-wanted.json")["projects"]], ["big/one"])

    def test_without_a_capped_project_nothing_is_called_hidden(self):
        self.write_adopt([self.pull("a/one", 1), self.pull("a/one", 2)])
        count, page = self.render({"a/one": {"language": "Go"}})
        self.assertEqual(count, 2)
        self.assertIn("2 pull requests from 1 project, checked ", page)
        self.assertIn(f"UTC</time>. Longest quiet first. {self.REPLIED_NOTE}</p>", page)
        self.assertNotIn("not shown", page)
        self.assertIn("<summary>+1 more from this project</summary>", page)

    def test_groups_by_language_with_other_last_and_links_each_row(self):
        repositories = {
            "a/py-one": {"language": "Python"},
            "b/py-two": {"language": "Python"},
            "c/go-one": {"language": "Go"},
            "d/unknown": {},
        }
        self.write_adopt(
            [
                self.pull("b/py-two", 2, title="Python second", updated="2026-12-25"),
                self.pull("d/unknown", 4, title="Other fix", updated="2026-10-15"),
                self.pull(
                    "a/py-one",
                    1,
                    title="Python first",
                    updated="2026-10-01",
                    linked_issue_url="https://github.com/a/py-one/issues/7264",
                ),
                self.pull("c/go-one", 3, title="Go fix", updated="2026-11-01"),
            ]
        )

        count, page = self.render(repositories)

        self.assertEqual(count, 4)
        python_at = page.index('id="lang-python"')
        go_at = page.index('id="lang-go"')
        other_at = page.index('id="lang-other"')
        self.assertLess(python_at, go_at)
        self.assertLess(go_at, other_at)
        self.assertIn("Python first", page[python_at:go_at])
        self.assertIn("Python second", page[python_at:go_at])
        self.assertIn("Go fix", page[go_at:other_at])
        self.assertIn("Other fix", page[other_at:])
        self.assertLess(page.index("Python first"), page.index("Python second"))
        self.assertIn(
            '<section class="board adopt-lang" id="lang-python" data-language="Python" '
            'aria-labelledby="lang-python-title">',
            page,
        )
        self.assertIn('Python <span class="muted">2 pull requests in 2 projects</span>', page)
        self.assertIn('Go <span class="muted">1 pull request in 1 project</span>', page)
        self.assertIn('<a href="https://github.com/a/py-one">a/py-one</a>', page)
        self.assertIn('<a href="https://github.com/a/py-one/pull/1">Python first</a>', page)
        self.assertIn('<a href="https://github.com/a/py-one/issues/7264">Issue #7264</a>', page)
        # The day itself, in the text: a tooltip doesn't reach touch or keyboard users.
        self.assertIn('<span class="adopt-quiet">quiet since <time datetime="2026-10-01">1 Oct</time></span>', page)
        self.assertIn('checked <time datetime="2026-12-30T20:00:00+00:00">30 Dec 2026, 20:00 UTC</time>.', page)
        self.assertNotIn("<table", page)
        self.assertNotIn("<style", page)

    def test_the_language_filter_lists_each_language_with_its_count(self):
        repositories = {"a/one": {"language": "Python"}, "b/two": {"language": "C++"}, "c/three": {}}
        self.write_adopt([self.pull("a/one", 1), self.pull("a/one", 2), self.pull("b/two", 3), self.pull("c/three", 4)])

        _, page = self.render(repositories)

        start = page.index('<select id="adopt-language" name="language">')
        options = re.findall(r"<option[^>]*>[^<]*</option>", page[start : page.index("</select>", start)])
        self.assertEqual(
            options,
            [
                '<option value="">All languages (4)</option>',
                '<option value="C++">C++ (1)</option>',
                '<option value="Python">Python (2)</option>',
                '<option value="Other">Other (1)</option>',
            ],
        )
        # In place from the first paint. Without JavaScript the style sheet hides it: every language is listed then.
        self.assertIn('<form class="board-controls">', page)
        self.assertIn('<p class="board-note adopt-none" id="adopt-none" role="status" hidden></p>', page)
        self.assertIn('id="lang-cpp" data-language="C++"', page)

    def test_one_language_needs_no_filter(self):
        self.write_adopt([self.pull("a/one", 1), self.pull("b/two", 2)])
        _, page = self.render({"a/one": {"language": "Go"}, "b/two": {"language": "Go"}})
        self.assertNotIn("<select", page)
        self.assertNotIn("board-controls", page)
        self.assertNotIn('id="adopt-none"', page)

    def test_a_row_says_why_it_is_listed_and_how_big_it_is(self):
        repositories = {name: {"language": "Go"} for name in ("a/draft", "b/changes", "c/labeled", "d/odd")}
        self.write_adopt(
            [
                self.pull("a/draft", 1, draft=True, conflicts=True, additions=1216, deletions=48),
                self.pull("b/changes", 2, waiting="changes_requested", conflicts=False, additions=1, deletions=0),
                self.pull("c/labeled", 3, waiting="label", additions=12),
                self.pull("d/odd", 4, draft="yes", conflicts="CONFLICTING", additions=-5, deletions=True),
            ]
        )

        _, page = self.render(repositories)

        parts = page.split('<li class="irow adopt-row">')[1:]
        rows = dict(zip(("changes", "labeled", "draft", "odd"), parts, strict=True))
        rows["odd"] = rows["odd"].split("</li>")[0]
        self.assertIn(
            '<div class="irow-side"><span class="irow-labels"><span class="tag">Project replied last</span>'
            '<span class="tag tag-expected">Draft</span><span class="tag tag-expected">Merge conflicts</span>'
            "</span></div>",
            rows["draft"],
        )
        self.assertIn(
            '<span><span class="visually-hidden">1,216 lines added, 48 removed</span>'
            '<span aria-hidden="true">+1,216 \u221248</span></span>',
            rows["draft"],
        )
        self.assertIn('<span class="irow-labels"><span class="tag">Changes requested</span></span>', rows["changes"])
        self.assertIn("1 line added, 0 removed", rows["changes"])
        self.assertIn(
            '<span class="irow-labels"><span class="tag">Labeled waiting for author</span></span>', rows["labeled"]
        )
        # One of the two numbers alone is not a size, and values of the wrong kind are not shown.
        self.assertNotIn("added", rows["labeled"])
        self.assertIn('<span class="irow-labels"><span class="tag">Project replied last</span></span>', rows["odd"])
        self.assertNotIn("added", rows["odd"])

    def test_every_row_has_a_reason_to_be_listed(self):
        # A file from before the scan asked whose turn it is has no reason on its rows. The page says of every
        # row that the project answered and the author didn't, so these stay off it until the next scan.
        old = self.pull("a/old", 1)
        del old["waiting"]
        self.write_adopt([old, self.pull("b/odd", 2, waiting="approved"), self.pull("c/kept", 3)])
        count, page = self.render({})
        self.assertEqual(count, 1)
        self.assertNotIn("a/old", page)
        self.assertNotIn("b/odd", page)
        self.assertEqual([row["repo"] for row in self.published("adopt.json")["pull_requests"]], ["c/kept"])

    def test_folded_rows_carry_their_own_tags(self):
        self.write_adopt(
            [
                self.pull("a/one", 1, updated="2026-09-01", waiting="label"),
                self.pull("a/one", 2, updated="2026-09-02", draft=True, waiting="changes_requested"),
            ]
        )
        _, page = self.render({"a/one": {"language": "Go"}})
        fold = page[page.index("<details") : page.index("</details>")]
        self.assertIn(
            '<span class="irow-labels"><span class="tag">Changes requested</span>'
            '<span class="tag tag-expected">Draft</span></span></p></li>',
            fold,
        )

    def test_pull_requests_for_the_same_issue_are_one_row_that_names_the_others(self):
        self.write_adopt(
            [
                self.pull("a/one", 1, title="First try", updated="2026-08-01", same_issue=[2, 9]),
                self.pull("a/one", 2, title="Second try", updated="2026-09-01", same_issue=[1, 9]),
                self.pull("a/one", 3, title="Something else", updated="2026-09-02"),
                # Another project's pull request 2 has nothing to do with it.
                self.pull("b/two", 2, title="Other project", same_issue=["3", True, -1, 4]),
            ]
        )
        count, page = self.render({name: {"language": "Go"} for name in ("a/one", "b/two")})
        self.assertEqual(count, 4)
        self.assertIn("First try", page)
        self.assertNotIn("Second try", page)
        # Number 9 is not on the list, but it was open for the same issue when Radar checked.
        self.assertIn(
            '<p class="meta adopt-same">Also open for the same issue: '
            '<a href="https://github.com/a/one/pull/2">#2</a>, <a href="https://github.com/a/one/pull/9">#9</a></p>',
            page,
        )
        self.assertIn("<summary>+1 more from this project</summary>", page)
        self.assertIn("Other project", page)
        self.assertIn('same issue: <a href="https://github.com/b/two/pull/4">#4</a></p>', page)
        self.assertEqual(page.count("adopt-same"), 2)

    def test_a_pull_request_that_fixes_both_issues_joins_two_rows(self):
        def row(number, *others):
            return {"number": number, "same_issue": list(others)}

        groups = radar.adopt_groups([row(1, 3), row(2, 3), row(3, 1, 2), row(4)])
        self.assertEqual([[other["number"] for other in group] for group in groups], [[1, 2, 3], [4]])
        self.assertEqual(groups[0][0]["same_issue"], [2, 3])

    def test_the_cap_counts_rows_and_the_numbers_count_pull_requests(self):
        pulls = [self.pull("a/one", n, title=f"Fix {n}.", updated=f"2026-09-{n:02d}") for n in range(1, 9)]
        pulls[1]["same_issue"], pulls[2]["same_issue"] = [3], [2]
        pulls[6]["same_issue"], pulls[7]["same_issue"] = [8], [7]
        self.write_adopt(pulls)
        count, page = self.render({"a/one": {"language": "Go"}})
        # Rows: 1, 2 with 3, 4, 5, 6. The sixth row, 7 with 8, is over the cap.
        self.assertEqual(count, 6)
        self.assertIn("6 pull requests from 1 project, checked ", page)
        self.assertIn("(2 more not shown)", page)
        self.assertIn("<summary>+4 more from this project</summary>", page)
        self.assertIn('<li class="adopt-rest">2 more not shown.', page)
        self.assertNotIn("Fix 7.", page)

    REPLIED_LINE = "In these, the project spoke last. Read the thread to see whose turn it is."
    REPLIED_NOTE = "Where the project only replied last, read the thread to see whose turn it is."

    def test_every_replied_row_comes_after_the_words_that_say_what_it_means(self):
        # The line between the lists misses two kinds of rows: a language that has nothing else, and the fold of a
        # project with a clear case. The note is above every language, whatever the filter shows.
        repositories = {"a/csharp": "C#", "b/go": "Go", "c/rust": "Rust"}
        pulls = [
            self.pull("a/csharp", 1),
            self.pull("b/go", 2, waiting="label"),
            self.pull("b/go", 3, title="In the fold"),
            self.pull("c/rust", 4, waiting="changes_requested"),
        ]
        listing = {name: {"language": language} for name, language in repositories.items()}
        self.write_adopt(pulls)
        _, page = self.render(listing)
        self.assertNotIn(self.REPLIED_LINE, page)
        self.assertEqual(page.count(self.REPLIED_NOTE), 1)
        self.assertLess(page.index(self.REPLIED_NOTE), page.index("data-language="))
        self.assertLess(page.index(self.REPLIED_NOTE), page.index("Project replied last"))

        # Without such a row there is nothing to explain.
        self.write_adopt([pulls[1], pulls[3]])
        _, page = self.render(listing)
        self.assertNotIn(self.REPLIED_NOTE, page)
        self.assertIn("UTC</time>. Longest quiet first.</p>", page)

    def test_requested_changes_and_labels_come_before_a_mere_reply(self):
        self.write_adopt(
            [
                self.pull("a/replied", 1, title="Replied oldest", updated="2026-02-01"),
                self.pull("b/label", 2, title="Labeled", updated="2026-08-01", waiting="label"),
                self.pull("c/both", 3, title="Both replied", updated="2026-03-01"),
                self.pull("c/both", 4, title="Both changes", updated="2026-07-01", waiting="changes_requested"),
                self.pull("d/replied", 5, title="Replied newest", updated="2026-09-01"),
                self.pull("e/changes", 6, title="Changes", updated="2026-06-01", waiting="changes_requested"),
            ]
        )
        names = ("a/replied", "b/label", "c/both", "d/replied", "e/changes")
        _, page = self.render({name: {"language": "Go"} for name in names})

        # Each kind longest quiet first. A project stays one row: what it also replied to is in its fold.
        titles = re.findall(r'<p class="irow-title"><a [^>]*>([^<]*)</a>', page[: page.index('id="maintainers"')])
        self.assertEqual(
            titles, ["Changes", "Both changes", "Both replied", "Labeled", "Replied oldest", "Replied newest"]
        )
        self.assertIn(f"UTC</time>. Requested changes and labels first. {self.REPLIED_NOTE}</p>", page)
        # One line between the two lists, and nothing but rows in them, so that they are counted right.
        self.assertEqual(page.count(self.REPLIED_LINE), 1)
        line = page.index(f'<p class="adopt-replied" id="lang-go-replied">{self.REPLIED_LINE}</p>')
        self.assertLess(page.index(">Labeled</a>"), line)
        self.assertLess(line, page.index('<ol class="irows" role="list" aria-labelledby="lang-go-replied">'))
        self.assertLess(line, page.index(">Replied oldest</a>"))
        lists = re.findall(r'<ol class="irows".*?</ol>', page, flags=re.DOTALL)
        self.assertEqual([len(re.findall(r"^        <li ", part, flags=re.MULTILINE)) for part in lists], [3, 2])
        self.assertEqual([part.count('<li class="irow adopt-row">') for part in lists], [3, 2])

    def test_the_line_is_only_in_a_language_that_has_both_kinds(self):
        # The filter shows one language at a time, so each section has to be right on its own.
        repositories = {"a/go": "Go", "b/go": "Go", "c/rust": "Rust", "d/c": "C"}
        self.write_adopt(
            [
                self.pull("a/go", 1, waiting="changes_requested"),
                self.pull("b/go", 2),
                self.pull("c/rust", 3),
                self.pull("d/c", 4, waiting="label"),
            ]
        )
        _, page = self.render({name: {"language": language} for name, language in repositories.items()})
        sections = {
            part[: part.index('"')]: part[: part.index("</section>")] for part in page.split('data-language="')[1:]
        }
        self.assertEqual(
            {language: section.count(self.REPLIED_LINE) for language, section in sections.items()},
            {"Go": 1, "Rust": 0, "C": 0},
        )
        self.assertEqual(
            {language: section.count("<ol ") for language, section in sections.items()}, {"Go": 2, "Rust": 1, "C": 1}
        )
        self.assertEqual(page.count('aria-labelledby="lang-go-replied"'), 1)

    def test_the_cap_keeps_the_clear_cases(self):
        pulls = [self.pull("a/one", n, title=f"Reply {n}.", updated=f"2026-03-{n:02d}") for n in range(1, 5)]
        pulls += [
            self.pull("a/one", n, title=f"Clear {n}.", updated=f"2026-09-{n:02d}", waiting=waiting)
            for n, waiting in ((5, "label"), (6, "changes_requested"), (7, "label"))
        ]
        self.write_adopt(pulls)
        count, page = self.render({"a/one": {"language": "Go"}})
        self.assertEqual(count, 5)
        self.assertEqual(
            re.findall(r">((?:Clear|Reply) \d)\.</a>", page), ["Clear 5", "Clear 6", "Clear 7", "Reply 1", "Reply 2"]
        )
        self.assertIn(
            "UTC</time>. Requested changes and labels first, up to 5 rows per project (2 more not shown). "
            f"{self.REPLIED_NOTE}</p>",
            page,
        )
        # One project, one row: there is no second list to put a line above.
        self.assertNotIn(self.REPLIED_LINE, page)

    def test_a_clear_case_leads_the_pull_requests_for_its_issue(self):
        self.write_adopt(
            [
                self.pull("a/one", 1, title="Older reply", updated="2026-03-01", same_issue=[2]),
                self.pull("a/one", 2, title="Clear", updated="2026-09-01", same_issue=[1], waiting="label"),
            ]
        )
        _, page = self.render({"a/one": {"language": "Go"}})
        self.assertIn(">Clear</a>", page)
        self.assertNotIn("Older reply", page)
        self.assertIn('same issue: <a href="https://github.com/a/one/pull/1">#1</a></p>', page)

    def test_an_issue_in_another_repository_is_named(self):
        self.write_adopt(
            [
                self.pull("a/one", 1, linked_issue_url="https://github.com/other/place/issues/12"),
                self.pull("B/Two", 2, linked_issue_url="https://github.com/b/two/issues/13"),
                self.pull("c/three", 3, linked_issue_url="https://example.com/c/three/issues/14"),
                self.pull("d/four", 4, linked_issue_url=None),
            ]
        )
        _, page = self.render({})
        self.assertIn('<a href="https://github.com/other/place/issues/12">Issue other/place#12</a>', page)
        self.assertIn('<a href="https://github.com/b/two/issues/13">Issue #13</a>', page)
        self.assertNotIn("example.com", page)
        self.assertEqual(page.count(">Issue "), 2)

    def test_a_project_row_links_to_its_radar_page_and_shows_its_stars(self):
        repositories = {"a/with-page": {"language": "Go", "stars": 105799}, "b/no-page": {"language": "Go", "stars": 0}}
        self.write_adopt([self.pull("a/with-page", 1), self.pull("b/no-page", 2)])
        _, page = self.render(repositories, project_pages={"a/with-page"})
        self.assertIn('<span><a href="../p/a/with-page/">a/with-page</a></span><span>105,799 stars</span>', page)
        self.assertIn(
            '<span><a href="https://github.com/b/no-page">b/no-page</a></span><span class="adopt-quiet"', page
        )

    def test_a_project_that_left_the_listing_keeps_the_language_the_scan_wrote_down(self):
        repositories = {"a/listed": {"language": "Python"}}
        self.write_adopt(
            [
                self.pull("a/listed", 1, language="Ruby"),
                self.pull("b/gone", 2, language="Rust"),
                self.pull("c/never-known", 3, language=" "),
            ]
        )
        _, page = self.render(repositories)
        self.assertNotIn("Ruby", page)
        self.assertIn("a/listed", page[page.index('id="lang-python"') : page.index('id="lang-rust"')])
        self.assertIn("b/gone", page[page.index('id="lang-rust"') : page.index('id="lang-other"')])
        self.assertIn("c/never-known", page[page.index('id="lang-other"') :])

    def test_long_titles_are_cut_and_backticks_become_code(self):
        long_title = "Support " + "very " * 30 + "long titles"
        self.write_adopt([self.pull("a/one", 1, title=long_title), self.pull("b/two", 2, title="Add `--quiet` flag")])
        _, page = self.render({})
        self.assertIn(f'<a href="https://github.com/a/one/pull/1" title="{long_title}">Support very', page)
        self.assertNotIn(f">{long_title}<", page)
        self.assertIn('<a href="https://github.com/b/two/pull/2">Add <code>--quiet</code> flag</a>', page)

    def test_rows_that_cannot_link_to_their_pull_request_are_left_out(self):
        self.write_adopt(
            [
                self.pull("evil/<b>repo</b>", 1, url="https://github.com/evil/repo/pull/1"),
                self.pull(
                    "ok/quote", 2, title="Quote", url='https://github.com/ok/quote/pull/2" onmouseover="alert(1)'
                ),
                self.pull("ok/script", 3, title="Script URL", url="javascript:alert(1)"),
                self.pull("ok/elsewhere", 4, title="Elsewhere", url="https://example.com/ok/elsewhere/pull/4"),
                self.pull("ok/untitled", 5, title="  "),
                self.pull("ok/number", 6, title=7),
                self.pull(None, 7),
                "not a row",
                self.pull("ok/kept", 8, title="Kept"),
            ]
        )

        count, page = self.render({})

        self.assertEqual(count, 1)
        self.assertIn('<a href="https://github.com/ok/kept/pull/8">Kept</a>', page)
        for gone in ("evil/", "ok/quote", "Script URL", "Elsewhere", "ok/untitled", "ok/number", "onmouseover"):
            self.assertNotIn(gone, page)
        self.assertNotIn('href="javascript:', page)
        self.assertNotIn("example.com", page)
        self.assertEqual([row["repo"] for row in self.published("adopt.json")["pull_requests"]], ["ok/kept"])

    def test_escapes_what_came_from_the_data(self):
        repositories = {"a/one": {"language": '<i>"Go"</i>', "stars": 7}}
        self.write_adopt(
            [
                self.pull(
                    "a/one",
                    1,
                    title='<script>alert("x")</script> <b>bold</b>',
                    linked_issue_url='https://github.com/a/one/issues/7" onclick="alert(1)',
                    updated="2026-10-01T00:00:00Z<b>",
                )
            ]
        )

        count, page = self.render(repositories)

        self.assertEqual(count, 1)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &lt;b&gt;bold&lt;/b&gt;", page)
        self.assertNotIn('<script>alert("x")</script>', page)
        self.assertNotIn("<b>", page)
        self.assertNotIn("onclick", page)
        self.assertNotIn("<i>", page)
        self.assertIn('data-language="&lt;i&gt;&quot;Go&quot;&lt;/i&gt;"', page)
        self.assertNotIn("issues/7", json.dumps(self.published("adopt.json")), "a stray issue link is not published")
        self.assertIn('&lt;i&gt;&quot;Go&quot;&lt;/i&gt; <span class="muted">1 pull request in 1 project</span>', page)
        # A date that isn't one is not shown, and a stray issue link is dropped.
        self.assertNotIn("adopt-quiet", page)
        self.assertNotIn(">Issue ", page)

    def test_a_language_cannot_break_out_of_the_filter(self):
        self.write_adopt([self.pull("a/one", 1), self.pull("b/two", 2)])
        _, page = self.render({"a/one": {"language": '"><script>alert(1)</script>'}, "b/two": {"language": "Go"}})
        self.assertIn(
            '<option value="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;">&quot;&gt;&lt;script&gt;alert(1)'
            "&lt;/script&gt; (1)</option>",
            page,
        )
        self.assertNotIn("<script>alert(1)", page)

    def test_the_page_says_what_was_left_out_and_why(self):
        left_out = {"no_answer": 1607, "author_last": 377, "approved": 61, "unclear": 1}
        scan = {"generated_at": self.SCANNED, "eligible_projects": 905, "left_out": left_out}
        self.write_data("adopt.json", {**scan, "pull_requests": [self.pull("a/one", 1)]})
        _, page = self.render({})
        self.assertIn(
            "It lists one when someone from the project asked for changes or spoke last and the author hasn't "
            "commented, reviewed or pushed since, or when the project's own label says it waits for the author. Left "
            "out this time: 1,607 that nobody from the project has answered, 377 where the author acted last, 61 "
            "approved and 1 where Radar can't tell.",
            page,
        )
        published = self.published("adopt.json")
        self.assertEqual({key: published[key] for key in scan}, scan)
        # Without all four counts there is no sentence about them.
        for odd in (None, {**left_out, "unclear": "many"}, {"no_answer": 4}, [1, 2, 3, 4]):
            with self.subTest(left_out=odd):
                self.write_data("adopt.json", {**scan, "left_out": odd, "pull_requests": [self.pull("a/one", 1)]})
                _, page = self.render({})
                self.assertNotIn("Left out", page)
                self.assertIsNone(self.published("adopt.json")["left_out"])

    def test_the_list_comes_first_and_the_author_is_asked_first(self):
        self.write_adopt([self.pull("a/one", 1), self.pull("b/two", 2)])
        for label, repositories in (
            ("with rows", {"a/one": {"language": "Go"}, "b/two": {"language": "C"}}),
            ("no data", None),
        ):
            with self.subTest(label=label):
                if repositories is None:
                    (self.root / "data" / "adopt.json").unlink()
                _, page = self.render(repositories or {})
                # The lede says it and links to the steps; on a phone they come after the list.
                lede = page[page.index('<p class="lede">') : page.index("</header>", page.index('<p class="lede">'))]
                self.assertIn(
                    "The project answered or marked them as waiting for the author, who hasn't been back for two "
                    'months or more. Read the thread first, then <a href="#ask">ask the author</a>.</p>',
                    lede,
                )
                ask = page.index('<aside class="adopt-ask" id="ask" aria-labelledby="ask-title">')
                self.assertLess(page.index('<a href="#maintainers">Projects asking for maintainers</a>'), ask)
                if repositories:
                    self.assertLess(page.index('id="adopt-language"'), page.index('<li class="irow adopt-row">'))
                    self.assertLess(page.rindex("github.com/b/two/pull/2"), ask)
                self.assertLess(ask, page.index('id="maintainers"'))
                self.assertIn("Read the whole thread.", page[ask:])
                self.assertIn(
                    '<p id="ask-comment">Hi, are you still working on this? If not, I&#x27;d like to pick it up '
                    "from your commits and keep you as co-author.</p>",
                    page[ask:],
                )
                self.assertIn('data-copy-from="ask-comment">Copy comment</button>', page)
                self.assertIn('<span class="visually-hidden" role="status" data-copy-status></span>', page)
                self.assertIn(
                    "<p>If one person has several pull requests here, ask once. Give them about a week. If they hand "
                    "it over or don't answer,",
                    page[ask:],
                )
                self.assertIn(
                    '<a href="../learn/keep-going/#taking-over-a-stalled-pull-request">Taking over a stalled pull '
                    "request</a>",
                    page,
                )

    def test_says_no_scan_has_finished_when_there_is_no_usable_file(self):
        repositories = {"a/py-one": {"language": "Python"}}
        cases = {
            "missing": None,
            "invalid": "{not json",
            "not an object": "[1, 2]",
            "no scan time": json.dumps({"pull_requests": []}),
            "scan time is not a time": json.dumps({"generated_at": "last Monday", "pull_requests": []}),
        }
        for label, payload in cases.items():
            with self.subTest(label=label):
                path = self.root / "data" / "adopt.json"
                if path.exists():
                    path.unlink()
                if payload is not None:
                    self.write_data("adopt.json", payload)

                count, page = self.render(repositories)

                self.assertEqual(count, 0)
                self.assertIn(
                    '<div class="empty-state"><p class="h3">No list yet</p><p>Radar has not finished a scan for '
                    "stalled pull requests. It tries on every full refresh until one completes.</p></div>",
                    page,
                )
                self.assertNotIn("Monday", page)
                self.assertNotIn("adopt-lang", page)
                self.assertNotIn("How the list is made", page)
                self.assertIn('content="Open pull requests that would close an open issue, by language. ', page)
                self.assertEqual(
                    self.published("adopt.json"),
                    {"generated_at": None, "eligible_projects": None, "left_out": None, "pull_requests": []},
                )

    def test_says_when_the_last_scan_ran_when_it_found_nothing(self):
        self.write_adopt([])
        count, page = self.render({})
        self.assertEqual(count, 0)
        self.assertIn(
            '<div class="empty-state"><p class="h3">No pull request to adopt right now</p><p>Radar last checked on '
            '<time datetime="2026-12-30T20:00:00+00:00">30 Dec 2026, 20:00 UTC</time> and found none that waits for '
            "its author. It checks again about once a week.</p></div>",
            page,
        )
        self.assertNotIn("No list yet</p><p>Radar has not finished a scan for stalled", page)
        published = self.published("adopt.json")
        self.assertEqual((published["generated_at"], published["pull_requests"]), (self.SCANNED, []))

    def test_lists_projects_asking_for_maintainers_under_the_pull_requests(self):
        self.write_adopt([self.pull("a/one", 1)])
        self.write_wanted(
            [
                {
                    "repo": "small/wiki",
                    "stars": 4225,
                    "language": "CSS",
                    "source": {
                        "kind": "issue",
                        "label": "looking for maintainers",
                        "title": "Looking for <maintainers>",
                        "url": "https://github.com/small/wiki/issues/336",
                    },
                    "last_push": "2026-12-11T08:30:00Z",
                },
                {
                    "repo": "big/cli",
                    "stars": 9923,
                    "language": "<b>Shell</b>",
                    "source": {"kind": "topic", "topic": "looking-for-maintainer"},
                    "last_push": "2026-06-02T10:00:00Z",
                },
                {
                    "repo": "bare/project",
                    "stars": 1,
                    "language": None,
                    "source": {"kind": "issue", "label": "maintainer wanted", "url": "https://github.com/x/y/issues/1"},
                    "last_push": "not a time",
                },
            ],
            generated_at="2026-12-29T06:00:00+00:00",
        )

        _, page = self.render({"a/one": {"language": "Go"}}, config={"maintainer_wanted": {"min_stars": 100}})

        section = page[page.index('<section class="wrap section adopt-wanted" id="maintainers"') :]
        self.assertLess(page.index("a/one"), page.index('id="maintainers"'))
        self.assertIn('<h2 class="h2" id="maintainers-title">Projects asking for maintainers</h2>', section)
        self.assertIn(
            "3 projects say they are looking for maintainers, through a topic on the repository or a labeled open "
            "issue. Each has 100 stars or more and had a push or a maintainer reply in the last year. Checked "
            '<time datetime="2026-12-29T06:00:00+00:00">29 Dec 2026, 06:00 UTC</time>.',
            section,
        )
        self.assertIn(
            "Read the issue or the README first to see what kind of help the project wants. If neither says, ask in "
            "an issue. Then offer something specific, like reviewing open pull requests or fixing a few bugs, before "
            "you ask for commit access.",
            section,
        )
        # Most stars first, whatever the order in the file.
        self.assertLess(section.index("big/cli"), section.index("small/wiki"))
        self.assertLess(section.index("small/wiki"), section.index("bare/project"))
        self.assertIn(
            '<p class="irow-title"><a href="https://github.com/big/cli">big/cli</a></p><p class="meta irow-meta">'
            "<span>&lt;b&gt;Shell&lt;/b&gt;</span><span>9,923 stars</span><span>topic looking-for-maintainer</span>"
            '<span>last push <time datetime="2026-06-02">2 Jun 2026</time></span></p>',
            section,
        )
        self.assertIn(
            "<span>CSS</span><span>4,225 stars</span><span>issue: "
            '<a href="https://github.com/small/wiki/issues/336">Looking for &lt;maintainers&gt;</a></span>',
            section,
        )
        # No language, one star, an issue without a title and a push time that isn't one.
        self.assertIn(
            '<a href="https://github.com/bare/project">bare/project</a></p><p class="meta irow-meta">'
            '<span>1 star</span><span>issue: <a href="https://github.com/x/y/issues/1">maintainer wanted</a></span>'
            "</p>",
            section,
        )
        self.assertIn('<a href="#maintainers">Projects asking for maintainers</a>', page)
        self.assertIn('Data: <a href="../data/maintainer-wanted.json">maintainer-wanted.json</a>', section)
        self.assertIn(" Plus 3 projects asking for maintainers.", page)
        self.assertEqual(
            self.published("maintainer-wanted.json"),
            {
                "generated_at": "2026-12-29T06:00:00+00:00",
                "projects": [
                    {
                        "repo": "big/cli",
                        "stars": 9923,
                        "language": "<b>Shell</b>",
                        "source": {"kind": "topic", "topic": "looking-for-maintainer"},
                        "last_push": "2026-06-02T10:00:00Z",
                    },
                    {
                        "repo": "small/wiki",
                        "stars": 4225,
                        "language": "CSS",
                        "source": {
                            "kind": "issue",
                            "label": "looking for maintainers",
                            "title": "Looking for <maintainers>",
                            "url": "https://github.com/small/wiki/issues/336",
                        },
                        "last_push": "2026-12-11T08:30:00Z",
                    },
                    {
                        "repo": "bare/project",
                        "stars": 1,
                        "language": None,
                        "source": {
                            "kind": "issue",
                            "label": "maintainer wanted",
                            "title": "",
                            "url": "https://github.com/x/y/issues/1",
                        },
                        "last_push": None,
                    },
                ],
            },
        )

    def test_a_project_without_proof_that_it_asks_is_left_out(self):
        topic = {"kind": "topic", "topic": "adopt-me"}
        self.write_wanted(
            [
                {"repo": "evil/<b>repo</b>", "stars": 900, "source": topic},
                {"repo": "no/source", "stars": 800},
                {"repo": "odd/topic", "stars": 700, "source": {"kind": "topic", "topic": '"><script>'}},
                {"repo": "odd/issue", "stars": 600, "source": {"kind": "issue", "url": "javascript:alert(1)"}},
                {"repo": "odd/kind", "stars": 500, "source": {"kind": "rumour", "topic": "adopt-me"}},
                "not a row",
                {"repo": "ok/kept", "stars": "many", "language": "Go", "source": topic, "last_push": "2026-06-02"},
            ]
        )
        _, page = self.render({})
        section = page[page.index('id="maintainers"') :]
        self.assertIn("1 project says it is looking for maintainers", section)
        self.assertEqual(section.count('<li class="irow adopt-row">'), 1)
        self.assertIn("<span>Go</span><span>0 stars</span><span>topic adopt-me</span>", section)
        for gone in ("evil/", "no/source", "odd/", "<script>", "javascript:"):
            self.assertNotIn(gone, section)
        self.assertEqual([row["repo"] for row in self.published("maintainer-wanted.json")["projects"]], ["ok/kept"])

    def test_the_maintainers_section_says_when_it_has_no_list(self):
        _, page = self.render({})
        section = page[page.index('id="maintainers"') :]
        self.assertIn('<h2 class="h2" id="maintainers-title">Projects asking for maintainers</h2>', section)
        self.assertIn(
            '<p class="h3">No list yet</p><p>Radar has not finished a scan for projects asking for maintainers. '
            "It tries on every full refresh until one completes.</p>",
            section,
        )
        self.assertNotIn("Plus ", page)
        self.assertEqual(self.published("maintainer-wanted.json"), {"generated_at": None, "projects": []})

        self.write_wanted([], generated_at="2026-12-29T06:00:00+00:00")
        _, page = self.render({})
        self.assertIn(
            '<p class="h3">No project is asking for maintainers right now</p><p>Radar last checked on '
            '<time datetime="2026-12-29T06:00:00+00:00">29 Dec 2026, 06:00 UTC</time> and found none. It checks '
            "again about once a week.</p>",
            page[page.index('id="maintainers"') :],
        )

    def test_publishes_every_checked_row_for_other_pages_to_read(self):
        repositories = {"big/repo": {"language": "Go"}}
        pulls = [self.pull("big/repo", n, additions=n, deletions=0, conflicts=False) for n in range(1, 9)]
        self.write_adopt(pulls)

        count, _ = self.render(repositories)

        published = self.published("adopt.json")
        self.assertEqual(count, 5)
        self.assertEqual(published["generated_at"], self.SCANNED)
        # The page folds and caps; the file carries all eight, with the language the page grouped them under.
        self.assertEqual([row["number"] for row in published["pull_requests"]], list(range(1, 9)))
        self.assertEqual(
            published["pull_requests"][0],
            {
                "repo": "big/repo",
                "number": 1,
                "title": "Fix 1",
                "url": "https://github.com/big/repo/pull/1",
                "updated": "2026-10-01",
                "linked_issue_url": "https://github.com/big/repo/issues/101",
                "draft": False,
                "waiting": "project_replied",
                "conflicts": False,
                "additions": 1,
                "deletions": 0,
                "same_issue": [],
                "language": "Go",
            },
        )

    def test_page_is_english_only_and_loads_its_stylesheet_and_script(self):
        self.write_adopt([self.pull("a/one", 1)])
        _, page = self.render({"a/one": {"language": "Go"}})
        # Without data-i18n-fragments a reader in another locale gets lang="de" on English text (i18n.js).
        self.assertIn('<html lang="en" data-i18n-fragments>', page)
        # chrome.py fills this block with the link to assets/css/adopt.css.
        self.assertIn("<!-- chrome:head css=adopt -->", page)
        self.assertIn('<script src="../assets/adopt.js" defer></script>', page)
        self.assertIn('<link rel="alternate" type="application/json" href="../data/adopt.json">', page)
        self.assertIn("<title>Stalled pull requests to adopt | Open Source Radar</title>", page)
        self.assertIn(
            '<meta name="description" content="1 open pull request that would close an open issue, by language. The '
            'project answered or marked it as waiting for the author, who hasn&#x27;t been back for two months.">',
            page,
        )
        self.assertIn("at least 30% of the pull requests outside contributors opened in the last 90 days", page)
        self.assertIn("had no activity for 60 days", page)

    def test_the_stylesheet_uses_tokens_and_the_script_is_committed(self):
        assets = Path(__file__).resolve().parent.parent / "site" / "assets"
        css = (assets / "css" / "adopt.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(")
        self.assertIn(".adopt-row", css)
        self.assertTrue((assets / "adopt.js").is_file())

    def test_no_class_or_id_looks_like_an_advert_to_an_ad_blocker(self):
        # Ad blockers hide elements by name: EasyList lists ".ad-row" and ".ad-comment" among thousands. A
        # page whose rows were called that would be blank for every visitor who runs one.
        self.write_adopt([self.pull("a/one", 1, conflicts=True, same_issue=[3]), self.pull("a/one", 2, draft=True)])
        self.write_wanted([{"repo": "b/two", "stars": 500, "source": {"kind": "topic", "topic": "adopt-me"}}])
        for label, repositories in (("one language", {"a/one": {"language": "Go"}}), ("two", {})):
            with self.subTest(label=label):
                if not repositories:
                    self.write_adopt([self.pull("a/one", 1, language="Go"), self.pull("c/three", 3, language="C")])
                _, page = self.render(repositories)
                names = re.findall(r'(?:class|id)="([^"]*)"', page)
                self.assertIn("irow adopt-row", names)
                self.assertEqual([name for name in names if re.search(r"(?:^| )ads?[-_]", name)], [])
        css = (Path(__file__).resolve().parent.parent / "site" / "assets" / "css" / "adopt.css").read_text("utf-8")
        self.assertNotRegex(css, r"[.#]ads?[-_]")


class DiscoveryTests(unittest.TestCase):
    config: ClassVar[dict] = {
        "discovery": {
            "min_stars": 500,
            "pushed_within_days": 60,
        }
    }

    def test_discovery_queries_quotes_language(self):
        queries = radar.discovery_queries("Rust", self.config, dt.date(2026, 10, 1))
        for query in queries:
            self.assertIn('language:"Rust"', query)

    def test_discovery_queries_has_min_stars(self):
        queries = radar.discovery_queries("Rust", self.config, dt.date(2026, 10, 1))
        for query in queries:
            self.assertIn("stars:>=500", query)

    def test_discovery_queries_has_pushed_date(self):
        queries = radar.discovery_queries("Rust", self.config, dt.date(2026, 10, 1))
        expected_date = (dt.date(2026, 10, 1) - dt.timedelta(days=60)).isoformat()
        for query in queries:
            self.assertIn(f"pushed:>={expected_date}", query)

    def test_discovery_queries_has_two_issue_qualifiers(self):
        queries = radar.discovery_queries("Rust", self.config, dt.date(2026, 10, 1))
        self.assertEqual(len(queries), 2)
        self.assertIn("good-first-issues:>=1", queries[0])
        self.assertIn("help-wanted-issues:>=1", queries[1])

    def test_discovery_queries_skip_archived_forks_and_private(self):
        queries = radar.discovery_queries("Rust", self.config, dt.date(2026, 10, 1))
        base = 'language:"Rust" stars:>=500 pushed:>=2026-08-02 archived:false fork:false is:public'
        self.assertEqual(queries, [f"{base} good-first-issues:>=1", f"{base} help-wanted-issues:>=1"])


class DiscoverTests(unittest.TestCase):
    def test_discover_ranks_caps_excludes_and_deduplicates_repositories(self):
        fixed_now = dt.datetime(2026, 10, 10, tzinfo=dt.UTC)
        search_results = [
            [
                {"full_name": "owner/sunny", "stargazers_count": 1213},
                {"full_name": "owner/shantan", "stargazers_count": 721},
                {"full_name": "owner/sai", "stargazers_count": 901},
                {"full_name": "owner/excluded", "stargazers_count": 700},
                {"full_name": "owner/below-cap", "stargazers_count": 600},
            ],
            [
                {"full_name": "owner/sai", "stargazers_count": 901},
            ],
        ]

        class FakeGitHub:
            def __init__(self):
                self.calls = []

            def search_repositories(self, query, page):
                self.calls.append((query, page))
                return {"items": search_results[len(self.calls) - 1]}

        github = FakeGitHub()
        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 2,
                "pages_per_query": 1,
            },
            "languages": {"Python": "python"},
            "exclude": {"repositories": ["owner/excluded"]},
        }

        with tempfile.TemporaryDirectory() as tmp:
            repos_path = Path(tmp) / "repos.json"
            with (
                patch.object(radar, "REPOS_PATH", repos_path),
                patch.object(radar, "now_utc", return_value=fixed_now),
            ):
                result = radar.discover(github, config)

            self.assertEqual(
                result,
                {
                    "discovered_at": "2026-10-10T00:00:00+00:00",
                    "repos": {
                        "owner/sunny": {"language": "Python", "stars": 1213},
                        "owner/sai": {"language": "Python", "stars": 901},
                        "owner/shantan": {"language": "Python", "stars": 721},
                    },
                },
            )
            self.assertEqual(list(result["repos"]), ["owner/sunny", "owner/sai", "owner/shantan"])
            self.assertEqual(json.loads(repos_path.read_text(encoding="utf-8")), result)
            self.assertEqual(len(github.calls), 2)
            self.assertEqual([page for _, page in github.calls], [1, 1])

    def test_discover_keeps_first_language_and_stops_on_short_page(self):
        class FakeGitHub:
            def __init__(self):
                self.calls = []

            def search_repositories(self, query, page):
                self.calls.append((query, page))
                return {"items": [{"full_name": "owner/both", "stargazers_count": 900}]}

        github = FakeGitHub()
        config = {
            "discovery": {"min_stars": 500, "pushed_within_days": 60, "repos_per_language": 5, "pages_per_query": 3},
            "languages": {"Python": "python", "Rust": "rust"},
            "exclude": {"repositories": []},
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "REPOS_PATH", Path(tmp) / "repos.json"):
            result = radar.discover(github, config)
        self.assertEqual(result["repos"], {"owner/both": {"language": "Python", "stars": 900}})
        # 2 languages x 2 queries, one page each because the first page had fewer than 100 items
        self.assertEqual(len(github.calls), 4)

    def test_discover_keeps_existing_repos_when_search_returns_nothing(self):
        class FakeGitHub:
            def search_repositories(self, query, page):
                return {"items": None} if "good-first" in query else {}

        config = {
            "discovery": {"min_stars": 500, "pushed_within_days": 60, "repos_per_language": 5, "pages_per_query": 2},
            "languages": {"Python": "python"},
            "exclude": {"repositories": []},
        }
        with tempfile.TemporaryDirectory() as tmp:
            repos_path = Path(tmp) / "repos.json"
            repos_path.write_text('{"repos": {"owner/kept": {}}}', encoding="utf-8")
            with patch.object(radar, "REPOS_PATH", repos_path):
                self.assertEqual(radar.discover(FakeGitHub(), config), {"repos": {"owner/kept": {}}})
                repos_path.unlink()
                with self.assertRaises(SystemExit):
                    radar.discover(FakeGitHub(), config)
            self.assertFalse(repos_path.exists())


class WiderDiscoverySettingsTests(unittest.TestCase):
    def test_missing_settings_switch_the_extra_searches_off(self):
        settings = radar.discovery_settings({"discovery": {"min_stars": 500}})
        self.assertEqual(settings["star_bands"], [])
        self.assertEqual(settings["new_issue_labels"], [])
        self.assertEqual(settings["keep_days"], 0)
        self.assertEqual(settings["max_repos"], 0)
        self.assertEqual(settings["floor_stars"], 500)

    def test_shipped_config_parses_and_stays_within_the_api_budget(self):
        settings = radar.discovery_settings(radar.load_config())
        self.assertTrue(settings["star_bands"])
        self.assertIn("good first issue", settings["new_issue_labels"])
        self.assertGreater(settings["keep_days"], settings["rest_days"])
        self.assertTrue(0 < settings["reserve_percent"] < 100)
        # About 1 GraphQL point per project checked, out of 5,000 an hour.
        self.assertTrue(0 < settings["max_repos"] <= 4000)
        # 30 searches a minute, so 300 is ten minutes at most.
        self.assertTrue(0 < settings["max_searches"] <= 300)

    def test_bad_values_stop_the_run_with_a_clear_message(self):
        for discovery in (
            {"star_bands": ["200-499"]},
            {"star_bands": "200..499"},
            {"new_issue_labels": ["good first issue", ""]},
            {"keep_days": -1},
            {"max_repos": "3000"},
            {"max_searches": True},
            {"reserve_percent": 101},
        ):
            with self.subTest(discovery=discovery), self.assertRaises(SystemExit) as raised:
                radar.discovery_settings({"discovery": {"min_stars": 500, **discovery}})
            self.assertIn("config.toml", str(raised.exception))


class StarBandTests(unittest.TestCase):
    bands: ClassVar[list] = ["200..499", "500..1999", "2000..9999", ">=10000"]

    def test_consecutive_runs_take_every_band_once(self):
        for first in (0, 1, 2, 3, 41):
            with self.subTest(first=first):
                picked = [radar.star_band_for_run(self.bands, run) for run in range(first, first + 4)]
                self.assertEqual(sorted(picked), sorted(self.bands))

    def test_no_bands_means_no_band_search(self):
        self.assertIsNone(radar.star_band_for_run([], 7))


class RunNumberTests(unittest.TestCase):
    """Each refresh gets the next number. The old slot came from the clock, and with GitHub starting the
    05:17 and 17:17 crons hours late, both daily runs landed after noon UTC and took the same band."""

    noon = dt.datetime(2026, 12, 25, 12, 15, tzinfo=dt.UTC)

    def test_counts_on_from_the_saved_number(self):
        self.assertEqual(radar.next_run(41, {"GITHUB_RUN_NUMBER": "900"}, self.noon), 42)

    def test_without_a_saved_number_uses_the_workflow_run_number(self):
        self.assertEqual(radar.next_run(None, {"GITHUB_RUN_NUMBER": "900"}, self.noon), 900)

    def test_local_run_without_either_falls_back_to_the_date(self):
        morning = dt.datetime(2026, 12, 25, 5, tzinfo=dt.UTC)
        self.assertEqual(radar.next_run(None, {}, self.noon), radar.next_run(None, {}, morning) + 1)

    def test_bad_saved_values_are_ignored(self):
        for value in (True, -3, "41", 4.5):
            with self.subTest(value=value):
                self.assertEqual(radar.next_run(value, {"GITHUB_RUN_NUMBER": "900"}, self.noon), 900)
        self.assertEqual(
            radar.next_run(None, {"GITHUB_RUN_NUMBER": "x"}, self.noon), radar.next_run(None, {}, self.noon)
        )

    def discover_runs(self, times, known=None, env=None):
        """discover() once per start time, sharing one data dir. Returns the band each run searched."""

        class FakeGitHub:
            def __init__(self):
                self.bands = []

            def search_repositories(self, query, page, sort="stars"):
                if sort == "updated":
                    band = re.search(r"stars:(\S+)", query).group(1)
                    if band not in self.bands:
                        self.bands.append(band)
                    return {"items": []}
                return {"items": [{"full_name": "big/top", "stargazers_count": 40000}]}

        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "star_bands": StarBandTests.bands,
                "keep_days": 14,
                "rest_days": 3,
            },
            "languages": {"Python": "python"},
            "exclude": {"repositories": []},
        }
        picked = []
        with tempfile.TemporaryDirectory() as tmp:
            known_path = Path(tmp) / "known_repos.json"
            if known is not None:
                known_path.write_text(json.dumps(known), encoding="utf-8")
            for when in times:
                github = FakeGitHub()
                with (
                    patch.multiple(
                        radar,
                        REPOS_PATH=Path(tmp) / "repos.json",
                        ISSUES_PATH=Path(tmp) / "issues.json",
                        KNOWN_PATH=known_path,
                    ),
                    patch.object(radar, "now_utc", return_value=when),
                    patch.dict(radar.os.environ, env or {}, clear=True),
                    patch.object(radar, "log"),
                ):
                    radar.discover(github, config)
                picked.extend(github.bands)
            saved = json.loads(known_path.read_text(encoding="utf-8"))
        return picked, saved

    # When the refresh really ran: GitHub started the cron 7+ hours late.
    delayed: ClassVar[list] = [
        dt.datetime(2026, 12, 24, 12, 28, tzinfo=dt.UTC),
        dt.datetime(2026, 12, 24, 21, 59, tzinfo=dt.UTC),
        dt.datetime(2026, 12, 25, 12, 15, tzinfo=dt.UTC),
        dt.datetime(2026, 12, 25, 13, 11, tzinfo=dt.UTC),  # a manual dispatch counts as a run too
    ]

    def test_four_late_runs_search_four_different_bands(self):
        picked, saved = self.discover_runs(self.delayed)
        self.assertEqual(len(picked), 4)
        self.assertEqual(sorted(picked), sorted(StarBandTests.bands))
        self.assertIsInstance(saved[radar.RUN_KEY], int)

    def test_a_workflow_run_number_starts_the_count_and_the_saved_number_carries_on(self):
        picked, saved = self.discover_runs(self.delayed[:2], env={"GITHUB_RUN_NUMBER": "602"})
        self.assertEqual(picked, [StarBandTests.bands[602 % 4], StarBandTests.bands[603 % 4]])
        self.assertEqual(saved[radar.RUN_KEY], 603)

    def test_a_known_repos_file_without_the_number_still_loads(self):
        old_file = {"owner/kept": {"language": "Go", "stars": 900, "checked": "2026-12-24", "listed": "2026-12-24"}}
        picked, saved = self.discover_runs(self.delayed[:1], known=old_file)
        self.assertEqual(len(picked), 1)
        self.assertEqual(saved["owner/kept"], old_file["owner/kept"])
        self.assertIn(radar.RUN_KEY, saved)

    def test_band_queries_swap_the_star_floor_for_the_band(self):
        config = {"discovery": {"min_stars": 500, "pushed_within_days": 60}}
        queries = radar.band_queries("Go", "200..499", config, dt.date(2026, 10, 1))
        self.assertEqual(len(queries), 2)
        for query in queries:
            self.assertIn("stars:200..499", query)
            self.assertNotIn("stars:>=500", query)
            self.assertIn('language:"Go"', query)

    def test_open_ended_band_covers_projects_past_the_top_of_the_list(self):
        config = {"discovery": {"min_stars": 500, "pushed_within_days": 60}}
        for query in radar.band_queries("TypeScript", ">=10000", config, dt.date(2026, 10, 1)):
            self.assertIn("stars:>=10000", query)
            self.assertNotIn("stars:>=500", query)

    def test_new_issue_query_lists_labels_and_window(self):
        query = radar.new_issue_query("C#", ["good first issue", "beginner"], 2, dt.date(2026, 12, 25))
        self.assertEqual(
            query,
            'label:"good first issue","beginner" is:issue is:open no:assignee archived:false '
            'created:>=2026-12-23 language:"C#"',
        )


class KnownReposTests(unittest.TestCase):
    previous_repos: ClassVar[dict] = {
        "discovered_at": "2026-12-20T05:20:00+00:00",
        "repos": {
            "owner/listed": {"language": "Go", "stars": 900},
            "owner/empty": {"language": "Go", "stars": 800},
        },
    }
    previous_issues: ClassVar[dict] = {
        "generated_at": "2026-12-20T05:50:00+00:00",
        "repositories": {"owner/listed": {"stars": 910, "pushed": "2026-12-19", "open_count": 3}},
    }

    def test_update_known_records_checked_and_listed_days(self):
        known = radar.update_known({}, self.previous_repos, self.previous_issues)
        self.assertEqual(
            known["owner/listed"],
            {
                "language": "Go",
                "stars": 910,
                "checked": "2026-12-20",
                "listed": "2026-12-20",
                "pushed": "2026-12-19",
                "open": 3,
            },
        )
        self.assertEqual(known["owner/empty"], {"language": "Go", "stars": 800, "checked": "2026-12-20"})

    def test_update_known_keeps_an_older_listed_day(self):
        known = {"owner/empty": {"language": "Go", "listed": "2026-12-12", "pushed": "2026-12-10"}}
        known = radar.update_known(known, self.previous_repos, self.previous_issues)
        self.assertEqual(known["owner/empty"]["listed"], "2026-12-12")
        self.assertEqual(known["owner/empty"]["checked"], "2026-12-20")

    def test_update_known_ignores_a_fetch_that_never_finished(self):
        stale = {**self.previous_issues, "generated_at": "2026-12-19T17:50:00+00:00"}
        self.assertEqual(radar.update_known({}, self.previous_repos, stale), {})
        self.assertEqual(radar.update_known({}, None, self.previous_issues), {})

    def test_update_known_skips_projects_that_did_not_answer_and_follows_renames(self):
        previous = {
            **self.previous_repos,
            "repos": {**self.previous_repos["repos"], "owner/failed": {"language": "Go", "stars": 700}},
            "fetched": {"owner/listed": "new-owner/listed", "owner/empty": "owner/empty"},
        }
        issues = {**self.previous_issues, "repositories": {"new-owner/listed": {"stars": 910, "pushed": "2026-12-19"}}}
        known = radar.update_known({"owner/listed": {"checked": "2026-12-01"}}, previous, issues)
        self.assertEqual(sorted(known), ["new-owner/listed", "owner/empty"])
        self.assertEqual(known["new-owner/listed"]["listed"], "2026-12-20")

    def test_load_known_survives_a_broken_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_repos.json"
            for text in ('{"owner/a": {"checked": "2026-12', "[]", "null", '"text"'):
                path.write_text(text, encoding="utf-8")
                with self.subTest(text=text), patch.object(radar, "log") as logged:
                    self.assertEqual(radar.load_known(path), {})
                    logged.assert_called_once()
            self.assertEqual(radar.load_known(Path(tmp) / "missing.json"), {})

    def test_load_known_leaves_out_the_run_number_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_repos.json"
            path.write_text(json.dumps({radar.RUN_KEY: 7, "owner/a": {"checked": "2026-12-20"}}), encoding="utf-8")
            with patch.object(radar, "log") as logged:
                self.assertEqual(radar.load_known(path), {"owner/a": {"checked": "2026-12-20"}})
            logged.assert_not_called()
            self.assertEqual(radar.saved_run(path), 7)
            self.assertIsNone(radar.saved_run(Path(tmp) / "missing.json"))
            path.write_text("[]", encoding="utf-8")
            self.assertIsNone(radar.saved_run(path))

    def test_load_known_drops_bad_entries_and_fields(self):
        payload = {
            "owner/good": {"language": "Go", "stars": 900, "checked": "2026-12-20", "extra": 1},
            "owner/null": None,
            "owner/list": [],
            "not-a-repo": {"checked": "2026-12-20"},
            "owner/bad-types": {"stars": "900", "checked": 20261220, "listed": True, "language": "Go"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_repos.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(radar, "log"):
                known = radar.load_known(path)
        self.assertEqual(
            known,
            {
                "owner/good": {"language": "Go", "stars": 900, "checked": "2026-12-20"},
                "owner/bad-types": {"language": "Go"},
            },
        )
        # And the rest of discovery copes with what is left.
        radar.select_repos(
            {},
            radar.forget_old(known, dt.date(2026, 12, 25)),
            {"discovery": {"pushed_within_days": 60}, "languages": {"Go": "go"}, "exclude": {}},
            {"keep_days": 14, "rest_days": 3, "max_repos": 0},
            dt.date(2026, 12, 25),
        )

    def test_forget_old_drops_entries_after_thirty_quiet_days(self):
        known = {
            "owner/old": {"checked": "2026-11-20"},
            "owner/listed-long-ago": {"checked": "2026-11-01", "listed": "2026-11-26"},
            "owner/recent": {"checked": "2026-12-20"},
        }
        kept = radar.forget_old(known, dt.date(2026, 12, 25))
        self.assertEqual(sorted(kept), ["owner/listed-long-ago", "owner/recent"])


class SelectReposTests(unittest.TestCase):
    today = dt.date(2026, 12, 25)
    config: ClassVar[dict] = {
        "discovery": {"pushed_within_days": 60},
        "languages": {"Go": "go", "Rust": "rust"},
        "exclude": {"repositories": ["owner/excluded"]},
    }

    def settings(self, **overrides):
        return {"keep_days": 14, "rest_days": 3, "max_repos": 0, **overrides}

    def test_projects_with_recent_issues_are_kept_even_when_search_misses_them(self):
        known = {
            "owner/kept": {"language": "Go", "stars": 300, "listed": "2026-12-15", "pushed": "2026-12-14"},
            "owner/expired": {"language": "Go", "stars": 300, "listed": "2026-12-10", "pushed": "2026-12-09"},
            "owner/inactive": {"language": "Go", "stars": 300, "listed": "2026-12-24", "pushed": "2026-09-01"},
            "owner/excluded": {"language": "Go", "stars": 300, "listed": "2026-12-24", "pushed": "2026-12-24"},
            "owner/other-language": {"language": "Lua", "stars": 300, "listed": "2026-12-24", "pushed": "2026-12-24"},
        }
        chosen, counts = radar.select_repos({}, known, self.config, self.settings(), self.today)
        self.assertEqual(chosen, {"owner/kept": {"language": "Go", "stars": 300, "source": "kept"}})
        self.assertEqual(counts["listed"], 1)

    def test_empty_projects_rest_unless_a_new_issue_shows_up(self):
        candidates = {
            "owner/resting": {"language": "Go", "stars": 5000},
            "owner/due": {"language": "Go", "stars": 4000},
            "owner/fresh": {"language": "Go", "stars": 3000, "source": "new-issue"},
        }
        known = {
            "owner/resting": {"checked": "2026-12-24"},
            "owner/due": {"checked": "2026-12-20"},
            "owner/fresh": {"checked": "2026-12-24"},
        }
        chosen, counts = radar.select_repos(candidates, known, self.config, self.settings(), self.today)
        self.assertEqual(list(chosen), ["owner/fresh", "owner/due"])
        self.assertEqual(counts["resting"], 1)
        self.assertEqual(counts["recheck"], 1)

    def test_cap_keeps_the_best_bets_first(self):
        candidates = {
            "owner/top-stars": {"language": "Go", "stars": 90000},
            "owner/recheck": {"language": "Go", "stars": 80000},
            "owner/new-issue": {"language": "Rust", "stars": 250, "source": "new-issue"},
            "owner/band": {"language": "Rust", "stars": 400, "source": "band"},
        }
        known = {
            "owner/top-stars": {"checked": "2026-12-24", "listed": "2026-12-24", "pushed": "2026-12-24"},
            "owner/recheck": {"checked": "2026-12-01"},
            "owner/listed": {"language": "Go", "stars": 600, "listed": "2026-12-20", "pushed": "2026-12-20"},
        }
        chosen, counts = radar.select_repos(candidates, known, self.config, self.settings(max_repos=4), self.today)
        # Of the two listed projects, the one that has gone longest without a check comes first.
        self.assertEqual(list(chosen), ["owner/new-issue", "owner/listed", "owner/top-stars", "owner/band"])
        self.assertEqual(counts["over_cap"], 1)
        self.assertEqual(counts["new"], 1)

    def test_rechecks_go_longest_unchecked_first_not_by_stars(self):
        candidates = {
            "owner/big": {"language": "Go", "stars": 90000},
            "owner/small": {"language": "Go", "stars": 300},
        }
        known = {"owner/big": {"checked": "2026-12-20"}, "owner/small": {"checked": "2026-12-10"}}
        chosen, _ = radar.select_repos(candidates, known, self.config, self.settings(max_repos=1), self.today)
        self.assertEqual(list(chosen), ["owner/small"])

    def test_listed_projects_with_more_issues_win_when_the_list_is_full(self):
        known = {
            "owner/many": {"language": "Go", "stars": 300, "listed": "2026-12-24", "pushed": "2026-12-24", "open": 9},
            "owner/few": {"language": "Go", "stars": 90000, "listed": "2026-12-24", "pushed": "2026-12-24", "open": 1},
        }
        chosen, _ = radar.select_repos({}, known, self.config, self.settings(max_repos=1), self.today)
        self.assertEqual(list(chosen), ["owner/many"])

    def test_reserve_keeps_room_for_new_and_rechecks_when_the_list_is_full(self):
        known = {
            f"owner/listed{n}": {"language": "Go", "stars": 1000, "listed": "2026-12-24", "pushed": "2026-12-24"}
            for n in range(10)
        }
        known.update({f"owner/due{n}": {"checked": "2026-12-01"} for n in range(5)})
        candidates = {f"owner/due{n}": {"language": "Go", "stars": 600} for n in range(5)}
        candidates["owner/band"] = {"language": "Go", "stars": 400, "source": "band"}
        settings = self.settings(max_repos=10, reserve_percent=30)
        _, counts = radar.select_repos(candidates, known, self.config, settings, self.today)
        self.assertEqual((counts["listed"], counts["new"], counts["recheck"]), (7, 1, 2))
        # With nothing new or due, listed projects get the whole cap back.
        _, counts = radar.select_repos({}, known, self.config, settings, self.today)
        self.assertEqual(counts["listed"], 10)

    def test_every_due_recheck_gets_a_turn_within_a_few_runs(self):
        # 40 listed projects, 100 empty ones all due at once, 60 new finds every run, room for 80.
        # Ranking new finds above rechecks would leave no room for rechecks at all.
        known = {
            f"owner/listed{n}": {
                "language": "Go",
                "stars": 5000 - n,
                "checked": "2026-12-20",
                "listed": "2026-12-20",
                "pushed": "2026-12-20",
            }
            for n in range(40)
        }
        due = {f"owner/empty{n}" for n in range(100)}
        known.update(
            {name: {"language": "Go", "stars": 200 + n, "checked": "2026-12-20"} for n, name in enumerate(due)}
        )
        settings = self.settings(max_repos=80, reserve_percent=30)
        rechecked: set[str] = set()
        now = dt.datetime(2026, 12, 25, 5, 17, tzinfo=dt.UTC)
        # 40 slots left per run, shared half and half with new finds: 20 rechecks a run, 5 runs for all 100.
        for run in range(5):
            today = now.date()
            candidates = {name: {"language": "Go", "stars": known[name]["stars"]} for name in due}
            candidates.update(
                {f"owner/band{run}-{n}": {"language": "Go", "stars": 9000, "source": "band"} for n in range(60)}
            )
            chosen, counts = radar.select_repos(candidates, known, self.config, settings, today)
            self.assertLessEqual(len(chosen), 80)
            self.assertEqual(counts["listed"], 40)
            # Fetch checks everything chosen; nothing new turns up listable.
            for name in chosen:
                entry = known.setdefault(name, {"language": "Go", "stars": 9000})
                entry["checked"] = today.isoformat()
                if "listed" in entry:
                    entry["listed"] = today.isoformat()
            rechecked |= due & set(chosen)
            now += dt.timedelta(hours=12)
        self.assertEqual(rechecked, due)


class NewIssueRepositoryFilterTests(unittest.TestCase):
    def setUp(self):
        self.today = dt.date(2026, 12, 25)
        self.config = {"discovery": {"pushed_within_days": 60}, "languages": {"Python": "python", "Go": "go"}}
        self.settings = {"floor_stars": 200}

    def test_issue_discovery_checks_repository_metadata(self):
        # Issue search cannot filter on repository metadata; even a freshly opened issue
        # must not bring an archived, stale, private or forked project into the radar.
        defaults = {
            "stargazerCount": 200,
            "pushedAt": "2026-10-26T00:00:00Z",
            "isArchived": False,
            "isFork": False,
            "isPrivate": False,
        }
        cases = {
            "owner/archived": {"isArchived": True},
            "owner/below-floor": {"stargazerCount": 199},
            "owner/fork": {"isFork": True},
            "owner/no-date": {"pushedAt": None},
            "owner/no-language": {"primaryLanguage": None},
            "owner/private": {"isPrivate": True},
            "owner/stale": {"pushedAt": "2026-10-25T23:59:59Z"},
            "owner/supported-language": {
                "primaryLanguage": {"name": "Go"},
                "nameWithOwner": "Owner/Supported-Language",
            },
            "owner/unsupported-language": {"primaryLanguage": {"name": "Rust"}, "stargazerCount": 201},
        }
        found = {name: "Python" for name in cases}
        found["owner/missing"] = "Python"
        data = {
            f"r{index}": {**defaults, "nameWithOwner": name, **cases[name]} if name in cases else None
            for index, name in enumerate(sorted(found))
        }
        github = Mock(spec=radar.GitHub)
        github.graphql.return_value = {"data": data}

        result = radar.check_new_repos(github, found, self.config, self.settings, self.today)

        self.assertEqual(
            result,
            {
                "owner/no-language": {"language": "Python", "stars": 200},
                "Owner/Supported-Language": {"language": "Go", "stars": 200},
                "owner/unsupported-language": {"language": "Python", "stars": 201},
            },
        )
        self.assertEqual(github.graphql.call_count, 1)

    def test_failed_repository_check_batch_does_not_drop_later_batches(self):
        found = {f"owner/repo{index:02d}": "Python" for index in range(51)}
        github = Mock(spec=radar.GitHub)
        github.graphql.side_effect = [
            RuntimeError("repository check failed"),
            {
                "data": {
                    "r0": {"nameWithOwner": "owner/repo50", "stargazerCount": 250, "pushedAt": "2026-12-25T00:00:00Z"}
                }
            },
        ]

        with patch.object(radar, "log") as logged:
            result = radar.check_new_repos(github, found, self.config, self.settings, self.today)

        self.assertEqual(result, {"owner/repo50": {"language": "Python", "stars": 250}})
        self.assertEqual([entry.args[0].count(": repository(") for entry in github.graphql.call_args_list], [50, 1])
        self.assertIn("skipping 50 new-issue projects", logged.call_args.args[0])

    def test_a_batch_that_comes_back_without_data_is_logged_and_skipped(self):
        # GraphQL answers a rate limit with HTTP 200, no data and an errors list.
        found = {"owner/repo": "Python"}
        github = Mock(spec=radar.GitHub)
        github.graphql.return_value = {
            "data": None,
            "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}],
        }

        with patch.object(radar, "log") as logged:
            result = radar.check_new_repos(github, found, self.config, self.settings, self.today)

        self.assertEqual(result, {})
        self.assertIn("skipping 1 new-issue projects", logged.call_args.args[0])
        self.assertIn("API rate limit exceeded", logged.call_args.args[0])


class WiderDiscoverTests(unittest.TestCase):
    """discover() with the extra searches on: results merge, and fetch gets one ranked list."""

    def run_discover(self, known, previous_repos, previous_issues):
        class FakeGitHub:
            def __init__(self):
                self.searches = []
                self.checked = []

            def search_repositories(self, query, page, sort="stars"):
                self.searches.append(("repositories", sort, query))
                if sort == "stars":
                    return {"items": [{"full_name": "big/top", "stargazers_count": 40000}]}
                return {
                    "items": [
                        {"full_name": "big/top", "stargazers_count": 40000},
                        {"full_name": "mid/band", "stargazers_count": 300},
                    ]
                }

            def search_issues(self, query, page):
                self.searches.append(("issues", "created", query))
                return {
                    "items": [
                        {"repository_url": "https://api.github.com/repos/small/fresh"},
                        {"repository_url": "https://api.github.com/repos/tiny/toy"},
                        {"repository_url": "https://api.github.com/repos/big/top"},
                    ]
                }

            def graphql(self, query):
                self.checked.append(query)
                repo = {"isArchived": False, "isFork": False, "isPrivate": False, "pushedAt": "2026-12-24T10:00:00Z"}
                return {
                    "data": {
                        "r0": {**repo, "nameWithOwner": "big/top", "stargazerCount": 40000},
                        "r1": {**repo, "nameWithOwner": "small/fresh", "stargazerCount": 250},
                        "r2": {**repo, "nameWithOwner": "tiny/toy", "stargazerCount": 12},
                    }
                }

        github = FakeGitHub()
        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "floor_stars": 200,
                "star_bands": ["200..499"],
                "new_issue_labels": ["good first issue"],
                "new_issue_pages": 1,
                "keep_days": 14,
                "rest_days": 3,
                "max_repos": 10,
                "max_searches": 50,
            },
            "languages": {"Python": "python"},
            "exclude": {"repositories": []},
        }
        with tempfile.TemporaryDirectory() as tmp:
            paths = {name: Path(tmp) / f"{name}.json" for name in ("repos", "issues", "known")}
            for name, payload in (("repos", previous_repos), ("issues", previous_issues), ("known", known)):
                if payload is not None:
                    paths[name].write_text(json.dumps(payload), encoding="utf-8")
            with (
                patch.object(radar, "REPOS_PATH", paths["repos"]),
                patch.object(radar, "ISSUES_PATH", paths["issues"]),
                patch.object(radar, "KNOWN_PATH", paths["known"]),
                patch.object(radar, "now_utc", return_value=dt.datetime(2026, 12, 25, 5, 17, tzinfo=dt.UTC)),
            ):
                result = radar.discover(github, config)
                saved_known = json.loads(paths["known"].read_text(encoding="utf-8"))
        return github, result, saved_known

    def test_new_issue_and_band_finds_join_the_top_by_stars_list(self):
        github, result, _ = self.run_discover({}, None, None)
        self.assertEqual(
            result["repos"],
            {
                "big/top": {"language": "Python", "stars": 40000, "source": "new-issue"},
                "small/fresh": {"language": "Python", "stars": 250, "source": "new-issue"},
                "mid/band": {"language": "Python", "stars": 300, "source": "band"},
            },
        )
        kinds = [(kind, sort) for kind, sort, _ in github.searches]
        # Bands run before the new-issue search, so a spent budget cuts the cheaper-to-lose one.
        self.assertEqual(kinds.index(("issues", "created")), len(kinds) - 1)
        self.assertEqual(kinds.count(("repositories", "stars")), 2)
        self.assertEqual(kinds.count(("issues", "created")), 1)
        self.assertEqual(kinds.count(("repositories", "updated")), 2)
        self.assertEqual(len(github.checked), 1)

    def test_last_run_results_carry_over_and_empty_projects_rest(self):
        previous_repos = {
            "discovered_at": "2026-12-24T17:17:00+00:00",
            "repos": {
                "old/listed": {"language": "Python", "stars": 700},
                "mid/band": {"language": "Python", "stars": 300},
            },
        }
        previous_issues = {
            "generated_at": "2026-12-24T17:50:00+00:00",
            "repositories": {"old/listed": {"stars": 700, "pushed": "2026-12-23"}},
        }
        _, result, known = self.run_discover({}, previous_repos, previous_issues)
        self.assertIn("old/listed", result["repos"])
        self.assertEqual(result["repos"]["old/listed"]["source"], "kept")
        self.assertNotIn("mid/band", result["repos"])
        self.assertEqual(known["mid/band"]["checked"], "2026-12-24")
        self.assertEqual(known["old/listed"]["listed"], "2026-12-24")

    def test_a_failing_extra_search_is_logged_and_skipped(self):
        class FlakyGitHub:
            def search_repositories(self, query, page, sort="stars"):
                if sort == "updated":
                    raise RuntimeError("GET search failed: 502")
                return {"items": [{"full_name": "big/top", "stargazers_count": 40000}]}

            def search_issues(self, query, page):
                raise RuntimeError("GET search failed: 502")

            def graphql(self, query):
                return {"data": {}}

        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "star_bands": ["200..499"],
                "new_issue_labels": ["good first issue"],
            },
            "languages": {"Python": "python"},
            "exclude": {"repositories": []},
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(radar, "REPOS_PATH", Path(tmp) / "repos.json"),
            patch.object(radar, "log") as logged,
        ):
            result = radar.discover(FlakyGitHub(), config)
        self.assertEqual(result["repos"], {"big/top": {"language": "Python", "stars": 40000}})
        messages = " ".join(str(entry.args[0]) for entry in logged.call_args_list)
        self.assertIn("star band search stopped early", messages)
        self.assertIn("new-issue search stopped early", messages)

    def test_nothing_selected_keeps_the_previous_list(self):
        # Everything found is resting and nothing is listed: fetch should not get an empty list.
        previous_repos = {
            "discovered_at": "2026-12-24T17:17:00+00:00",
            "repos": {"big/top": {"language": "Python", "stars": 40000}},
        }
        previous_issues = {"generated_at": "2026-12-24T17:50:00+00:00", "repositories": {}}

        class TopOnly:
            def search_repositories(self, query, page, sort="stars"):
                return {"items": [{"full_name": "big/top", "stargazers_count": 40000}]}

        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "keep_days": 14,
                "rest_days": 3,
            },
            "languages": {"Python": "python"},
            "exclude": {"repositories": []},
        }
        with tempfile.TemporaryDirectory() as tmp:
            repos_path = Path(tmp) / "repos.json"
            issues_path = Path(tmp) / "issues.json"
            repos_path.write_text(json.dumps(previous_repos), encoding="utf-8")
            issues_path.write_text(json.dumps(previous_issues), encoding="utf-8")
            with (
                patch.multiple(radar, REPOS_PATH=repos_path, ISSUES_PATH=issues_path, KNOWN_PATH=Path(tmp) / "k.json"),
                patch.object(radar, "now_utc", return_value=dt.datetime(2026, 12, 25, 5, 17, tzinfo=dt.UTC)),
            ):
                result = radar.discover(TopOnly(), config)
            self.assertEqual(result, previous_repos)
            self.assertEqual(json.loads(repos_path.read_text(encoding="utf-8")), previous_repos)

    def test_search_budget_stops_further_searches(self):
        class CountingGitHub:
            calls = 0

            def search_repositories(self, query, page, sort="stars"):
                CountingGitHub.calls += 1
                return {"items": [{"full_name": f"owner/r{CountingGitHub.calls}", "stargazers_count": 900}]}

        config = {
            "discovery": {
                "min_stars": 500,
                "pushed_within_days": 60,
                "repos_per_language": 10,
                "pages_per_query": 1,
                "star_bands": ["200..499"],
                "max_searches": 3,
            },
            "languages": {"Python": "python", "Go": "go"},
            "exclude": {"repositories": []},
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "REPOS_PATH", Path(tmp) / "repos.json"):
            result = radar.discover(CountingGitHub(), config)
        self.assertEqual(CountingGitHub.calls, 3)
        self.assertEqual(len(result["repos"]), 3)


class ChunkedTests(unittest.TestCase):
    def test_chunked_empty_list(self):
        self.assertEqual(list(radar.chunked([], 3)), [])

    def test_chunked_exact_multiple(self):
        self.assertEqual(list(radar.chunked([1, 2, 3, 4, 5, 6], 3)), [[1, 2, 3], [4, 5, 6]])

    def test_chunked_remainder(self):
        self.assertEqual(list(radar.chunked([1, 2, 3, 4, 5], 2)), [[1, 2], [3, 4], [5]])


class PageHeaderTests(unittest.TestCase):
    def test_extra_line_goes_under_the_subtitle(self):
        header = radar.page_header("Go issues", "Subtitle.", "2026-09-27T11:00:00+00:00", "[RSS feed](x.xml)")
        self.assertIn("Subtitle.\n\n[RSS feed](x.xml)\n\n> Updated", header)
        self.assertNotIn("\n\n\n", radar.page_header("Go issues", "Subtitle.", "2026-09-27T11:00:00+00:00"))

    def test_title_subtitle_date_and_extra_appear_in_the_header(self):
        header = radar.page_header(
            "Go issues",
            "Open issues for newcomers.",
            "2026-09-27T11:00:00+00:00",
            "[RSS feed](x.xml)",
        )

        self.assertIn("# Go issues", header)
        self.assertIn("Open issues for newcomers.", header)
        self.assertIn("Updated automatically on **2026-09-27 11:00 UTC**", header)
        self.assertIn("[RSS feed](x.xml)", header)


class GraphQLBatchFallbackTests(unittest.TestCase):
    def test_policy_fetch_retries_individually_and_keeps_failed_cache(self):
        class FakeGitHub:
            def __init__(self):
                self.queries = []

            def graphql(self, query):
                self.queries.append(query)
                if "r1: repository(" in query:
                    raise RuntimeError("batch query unavailable")
                if 'name: "first"' in query:
                    return {"data": {"r0": {"p0": {"text": "Contribution guide"}}}}
                raise RuntimeError("second repository unavailable")

        github = FakeGitHub()
        previous = {"ai": "disclose", "scanned_at": "2026-10-01T00:00:00Z"}
        policies = {"acme/second": previous.copy()}
        fixed_now = dt.datetime(2026, 10, 20, 12, tzinfo=dt.UTC)

        with patch.object(radar, "now_utc", return_value=fixed_now):
            _, _, batches = radar.fetch_policies(github, ["acme/first", "acme/second"], policies)

        self.assertEqual(batches, 1)
        self.assertEqual(len(github.queries), 3)  # failed batch, then two individual calls
        self.assertEqual(policies["acme/first"]["files"], ["CONTRIBUTING.md"])
        self.assertEqual(policies["acme/first"]["scanned_at"], fixed_now.isoformat(timespec="seconds"))
        self.assertEqual(policies["acme/second"], previous)  # unknown, not a clean policy

    def test_external_pr_fetch_retries_individually_and_marks_failure_unknown(self):
        merged_pull = {
            "createdAt": "2026-10-20T10:00:00Z",
            "mergedAt": "2026-10-21T10:00:00Z",
            "state": "MERGED",
            "authorAssociation": "NONE",
            "author": {"__typename": "User"},
        }

        class FakeGitHub:
            def __init__(self):
                self.queries = []

            def graphql(self, query):
                self.queries.append(query)
                if "external1: search(" in query:
                    raise RuntimeError("batch query unavailable")
                if "repo:acme/first " in query:
                    return {"data": {"external0": {"nodes": [merged_pull]}}}
                raise RuntimeError("second repository unavailable")

        github = FakeGitHub()
        since = dt.datetime(2026, 10, 15, tzinfo=dt.UTC)
        stats, _, _, batches = radar.fetch_external_merge_stats(github, ["acme/first", "acme/second"], since)

        self.assertEqual(batches, 1)
        self.assertEqual(len(github.queries), 3)  # failed batch, then two individual calls
        self.assertEqual(stats["acme/first"]["created_in_window"], 1)
        self.assertEqual(stats["acme/first"]["merged_in_window"], 1)
        self.assertEqual(stats["acme/first"]["median_time_to_merge_hours"], 24.0)
        self.assertIsNone(stats["acme/second"])  # unavailable is not zero contributions


class ContributingFetchTests(unittest.TestCase):
    def test_fetch_writes_guide_on_repository_from_refreshed_and_cached_policy(self):
        fixed_now = dt.datetime(2026, 10, 10, tzinfo=dt.UTC)
        cases = [
            ("refresh", {}, "CONTRIBUTING.md", True),
            (
                "cached",
                {
                    "files": ["docs/CONTRIBUTING.md"],
                    "guide": "https://github.com/owner/repo/blob/HEAD/docs/CONTRIBUTING.md",
                    "scanned_at": "2026-10-09T00:00:00+00:00",
                },
                "docs/CONTRIBUTING.md",
                False,
            ),
            # Scanned before Radar looked for guides by folder listing, so it's scanned again.
            ("legacy", {"files": [], "scanned_at": "2026-10-09T00:00:00+00:00"}, "CONTRIBUTING.md", True),
        ]
        for name, policy, expected, refresh in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                repos_path = root / "repos.json"
                policies_path = root / "policies.json"
                issues_path = root / "issues.json"
                site_data_path = root / "site" / "data" / "issues.json"
                repos_path.write_text(json.dumps({"repos": {"owner/repo": {"language": "Python"}}}), encoding="utf-8")
                if policy:
                    policies_path.write_text(json.dumps({"owner/repo": policy}), encoding="utf-8")
                graph_issue = {
                    "number": 1,
                    "title": "Task",
                    "url": "https://github.com/owner/repo/issues/1",
                    "createdAt": "2026-10-01T00:00:00Z",
                    "updatedAt": "2026-10-09T00:00:00Z",
                    "locked": False,
                    "comments": {"totalCount": 0, "nodes": []},
                    "assignees": {"totalCount": 0},
                    "labels": {"nodes": [{"name": "good first issue"}]},
                    "timelineItems": {"nodes": []},
                }
                graph_repo = {
                    "nameWithOwner": "owner/repo",
                    "url": "https://github.com/owner/repo",
                    "description": "An example",
                    "stargazerCount": 10,
                    "forkCount": 1,
                    "isArchived": False,
                    "pushedAt": "2026-10-08T00:00:00Z",
                    "primaryLanguage": {"name": "Python"},
                    "licenseInfo": {"spdxId": "MIT"},
                    "repositoryTopics": {"nodes": []},
                    "issues": {"nodes": [graph_issue]},
                    "p0": {"text": "Contribution steps"},
                    "p1": {"text": "Other steps"},
                }

                class FakeGitHub:
                    def __init__(self, response_repo):
                        self.response_repo = response_repo
                        self.queries = []

                    def graphql(self, query):
                        self.queries.append(query)
                        return {"data": {"r0": self.response_repo, "rateLimit": {"remaining": 4000}}}

                github = FakeGitHub(graph_repo)
                config = {
                    "issues": {
                        "updated_within_days": 180,
                        "claim_within_days": 21,
                        "per_repo": 5,
                        "max_per_page": 10,
                        "labels": ["good first issue"],
                    },
                    "languages": {"Python": "python"},
                    "policy": {"refresh_days": 7},
                    "topics": {},
                    "safety": {"min_ratio": 0.5},
                    "exclude": {"repositories": []},
                }
                with (
                    patch.multiple(
                        radar,
                        ROOT=root,
                        REPOS_PATH=repos_path,
                        POLICY_PATH=policies_path,
                        ISSUES_PATH=issues_path,
                        SITE_DATA_PATH=site_data_path,
                    ),
                    patch.object(radar, "now_utc", return_value=fixed_now),
                ):
                    result = radar.fetch(github, config, force=True)
                    radar.render(config)
                self.assertEqual(result["repositories"]["owner/repo"]["contributing"], expected)
                self.assertEqual(
                    json.loads(issues_path.read_text(encoding="utf-8"))["repositories"]["owner/repo"]["contributing"],
                    expected,
                )
                self.assertNotIn("contributing", result["issues"][0])
                site_data = json.loads(site_data_path.read_text(encoding="utf-8"))
                self.assertEqual(site_data["repositories"]["owner/repo"]["contributing"], expected)
                self.assertNotIn("contributing", site_data["issues"][0])
                self.assertEqual(any("HEAD:CONTRIBUTING.md" in query for query in github.queries), refresh)
                self.assertEqual(
                    result["repositories"]["owner/repo"]["guide"], f"https://github.com/owner/repo/blob/HEAD/{expected}"
                )


class MaintainerReplyFetchTests(unittest.TestCase):
    def test_fetch_and_render_preserve_reply_booleans_and_start_claim_history(self):
        comments = [
            {"totalCount": 1, "nodes": [comment("Happy to help", authorAssociation="OWNER")]},
            {"totalCount": 1, "nodes": [comment("I can reproduce it", authorAssociation="NONE")]},
            {"totalCount": 1, "nodes": [comment("No association")]},
            {"totalCount": 0, "nodes": []},
            {
                "totalCount": 2,
                "nodes": [
                    comment("Can I work on this?", createdAt="2026-10-03T00:00:00Z"),
                    comment("No need to ask, just open a PR.", createdAt="2026-10-04T00:00:00Z"),
                ],
            },
            {
                "totalCount": 2,
                "nodes": [
                    comment("Can I work on this?", createdAt="2026-09-21T00:00:00Z"),
                    comment("PRs welcome", createdAt="2026-10-04T00:00:00Z"),
                ],
            },
            {
                "totalCount": 3,
                "nodes": [
                    comment("Thanks", createdAt="2026-10-03T00:00:00Z"),
                    comment("PRs welcome", createdAt="2026-10-04T00:00:00Z"),
                ],
            },
        ]
        graph_issues = [
            issue(
                number=number,
                title=f"Task {number}",
                url=f"https://github.com/owner/repo/issues/{number}",
                createdAt="2026-09-01T00:00:00Z",
                updatedAt="2026-10-12T00:00:00Z",
                labels={"nodes": [{"name": "good first issue"}]},
                comments=nodes,
            )
            for number, nodes in enumerate(comments, start=1)
        ]
        graph_repo = {
            "nameWithOwner": "owner/repo",
            "url": "https://github.com/owner/repo",
            "description": "A small fixture",
            "stargazerCount": 10,
            "forkCount": 1,
            "pushedAt": "2026-10-12T00:00:00Z",
            "primaryLanguage": {"name": "Python"},
            "repositoryTopics": {"nodes": []},
            "issues": {"nodes": graph_issues},
        }

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo, "rateLimit": {"remaining": 4000}}}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos_path = root / "data" / "repos.json"
            issues_path = root / "data" / "issues.json"
            site_data_path = root / "site" / "data" / "issues.json"
            radar.write_json(repos_path, {"repos": {"owner/repo": {"language": "Python"}}})
            config = radar.load_config()
            with (
                patch.multiple(
                    radar,
                    ROOT=root,
                    REPOS_PATH=repos_path,
                    POLICY_PATH=root / "data" / "policies.json",
                    ISSUES_PATH=issues_path,
                    SITE_DATA_PATH=site_data_path,
                ),
                patch.object(radar, "now_utc", return_value=dt.datetime(2026, 10, 13, tzinfo=dt.UTC)),
            ):
                result = radar.fetch(FakeGitHub(), config, force=True)
                radar.render(config)

            for payload in (result, radar.read_json(issues_path, None), radar.read_json(site_data_path, None)):
                self.assertEqual(
                    [item["maintainer_replied"] for item in payload["issues"]],
                    [True, False, False, False, False, False, False],
                )
                # The main list retains both claims and the uncertain thread; the picker gets metadata.
                self.assertEqual([item["number"] for item in payload["issues"]], list(range(1, 8)))
                self.assertEqual(
                    [item["latest_claim_at"] for item in payload["issues"]],
                    [None, None, None, None, "2026-10-03T00:00:00Z", "2026-09-21T00:00:00Z", None],
                )
                self.assertEqual(
                    [item["claim_history_complete"] for item in payload["issues"]],
                    [True, True, True, True, True, True, False],
                )

    def test_fetch_skips_null_issue_nodes(self):
        # GraphQL sends null for issues it can't return; one of those used to crash the whole run.
        graph_repo = {
            "nameWithOwner": "owner/repo",
            "url": "https://github.com/owner/repo",
            "description": "",
            "stargazerCount": 300,
            "forkCount": 1,
            "pushedAt": "2026-10-12T00:00:00Z",
            "primaryLanguage": {"name": "Python"},
            "repositoryTopics": {"nodes": []},
            "issues": {
                "nodes": [
                    None,
                    issue(
                        url="https://github.com/owner/repo/issues/1",
                        createdAt="2026-09-01T00:00:00Z",
                        labels={"nodes": [{"name": "good first issue"}]},
                        comments={"totalCount": 0, "nodes": []},
                    ),
                ]
            },
        }

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo, "rateLimit": {"remaining": 4000}}}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repos_path = root / "data" / "repos.json"
            radar.write_json(repos_path, {"repos": {"owner/repo": {"language": "Python"}}})
            with (
                patch.multiple(
                    radar,
                    ROOT=root,
                    REPOS_PATH=repos_path,
                    POLICY_PATH=root / "data" / "policies.json",
                    ISSUES_PATH=root / "data" / "issues.json",
                ),
                patch.object(radar, "now_utc", return_value=dt.datetime(2026, 10, 13, tzinfo=dt.UTC)),
            ):
                result = radar.fetch(FakeGitHub(), radar.load_config(), force=True)
            saved = json.loads(repos_path.read_text(encoding="utf-8"))
        self.assertEqual(len(result["issues"]), 1)
        # Discovery reads this next run to know which projects were really checked.
        self.assertEqual(saved["fetched"], {"owner/repo": "owner/repo"})


def graph_issue(number, repo="owner/repo", **overrides):
    """One issue node as the fetch query returns it."""
    fields = {
        "number": number,
        "title": f"Task {number}",
        "url": f"https://github.com/{repo}/issues/{number}",
        "createdAt": "2026-10-01T00:00:00Z",
        "updatedAt": "2026-10-10T00:00:00Z",
        "labels": {"nodes": [{"name": "good first issue"}]},
        "comments": {"totalCount": 0, "nodes": []},
    }
    fields.update(overrides)
    return issue(**fields)


def graph_repo(name, issues, **overrides):
    base = {
        "nameWithOwner": name,
        "url": f"https://github.com/{name}",
        "description": "A project",
        "stargazerCount": 900,
        "forkCount": 10,
        "isArchived": False,
        "pushedAt": "2026-10-12T00:00:00Z",
        "primaryLanguage": {"name": "Python"},
        "licenseInfo": {"spdxId": "MIT"},
        "repositoryTopics": {"nodes": []},
        "issues": {"nodes": issues},
    }
    base.update(overrides)
    return base


def run_fetch(github, names):
    """fetch() against a fake GitHub in a temp dir; returns (result, saved repos.json)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repos_path = root / "data" / "repos.json"
        radar.write_json(repos_path, {"repos": {name: {"language": "Python"} for name in names}})
        with (
            patch.multiple(
                radar,
                ROOT=root,
                REPOS_PATH=repos_path,
                POLICY_PATH=root / "data" / "policies.json",
                ISSUES_PATH=root / "data" / "issues.json",
            ),
            patch.object(radar, "now_utc", return_value=dt.datetime(2026, 10, 13, tzinfo=dt.UTC)),
            patch.object(radar, "log"),
        ):
            result = radar.fetch(github, radar.load_config(), force=True)
        return result, json.loads(repos_path.read_text(encoding="utf-8"))


RESOURCE_LIMIT = {"type": "RESOURCE_LIMITS_EXCEEDED", "message": "Resource limits for this query exceeded."}


class TriageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "data" / "triage.json"
        self.enterContext(patch.multiple(radar, ROOT=self.root, TRIAGE_PATH=self.path))
        self.enterContext(patch.object(radar, "now_utc", return_value=dt.datetime(2026, 10, 12, tzinfo=dt.UTC)))
        self.config = radar.load_config()
        self.github = Mock()

    def request(self, number, label="needs-repro", **fields):
        return graph_issue(number, labels={"nodes": [{"name": label}]}, **fields)

    def collect(self, nodes, **extra):
        self.github.graphql.return_value = {"data": {"r0": graph_repo("owner/repo", nodes)}, **extra}
        radar.collect_triage(self.github, self.config, ["owner/repo"])
        return radar.read_json(self.path, {})["issues"]

    def test_fetches_open_issues_with_configured_labels_only(self):
        self.config["triage"]["labels"] = ["needs repro", "needs-repro"]
        items = self.collect([self.request(1, "Needs Repro"), self.request(2, "needs repro case"), graph_issue(3)])
        self.assertEqual([i["number"] for i in items], [1])
        query = self.github.graphql.call_args.args[0]
        self.assertIn("issues(states: OPEN", query)
        self.assertIn('labels: ["needs repro","needs-repro"]', query)

    def test_refresh_uses_the_projects_that_made_the_issue_list(self):
        self.github.graphql.return_value = {"data": {"r0": graph_repo("owner/repo", [self.request(1)])}}
        with (
            patch.object(radar, "GitHub", return_value=self.github),
            patch.object(radar, "fetch", return_value={"repositories": {"owner/repo": {}}}),
            patch.object(radar, "safe_daily_snapshot"),
        ):
            self.assertEqual(radar.main(["fetch"]), 0)
        self.github.graphql.assert_called_once()
        query = self.github.graphql.call_args.args[0]
        self.assertIn('r0: repository(owner: "owner", name: "repo")', query)
        self.assertNotIn("r1: repository(", query)
        self.assertEqual(radar.read_json(self.path, {})["issues"][0]["repo"], "owner/repo")

    def test_a_crash_in_the_scan_never_stops_the_refresh(self):
        self.path.parent.mkdir(parents=True)
        radar.write_json(self.path, {"generated_at": "2026-10-05T00:00:00+00:00", "issues": [{"repo": "owner/repo"}]})
        self.github.graphql.return_value = {"data": {"r0": {"unexpected": "shape"}}}
        with (
            patch.object(radar, "GitHub", return_value=self.github),
            patch.object(radar, "fetch", return_value={"repositories": {"owner/repo": {}}}),
            patch.object(radar, "safe_daily_snapshot") as snapshot,
        ):
            self.assertEqual(radar.main(["fetch"]), 0)
        snapshot.assert_called_once()
        self.assertEqual(radar.read_json(self.path, {})["issues"], [{"repo": "owner/repo"}])

    def test_cap_is_per_listed_project(self):
        self.config["triage"]["per_repo"] = 1
        self.github.graphql.return_value = {
            "data": {
                "r0": graph_repo("a/a", [self.request(1, repo="a/a"), self.request(2, repo="a/a")]),
                "r1": graph_repo("b/b", [self.request(3, repo="b/b")]),
            }
        }
        radar.collect_triage(self.github, self.config, ["b/b", "a/a"])
        self.assertIn("issues(states: OPEN, first: 1,", self.github.graphql.call_args.args[0])
        self.assertEqual([i["number"] for i in radar.read_json(self.path, {})["issues"]], [1, 3])

    def test_same_availability_as_other_issues(self):
        claim = comment("I'd like to work on this.", createdAt="2026-10-10T00:00:00Z")
        items = self.collect(
            [
                None,
                self.request(1, assignees={"totalCount": 1}),
                self.request(2, timelineItems={"nodes": [{"source": {"state": "OPEN"}}]}),
                self.request(3, timelineItems={"nodes": [{"subject": {"state": "MERGED"}}]}),
                self.request(4, comments={"totalCount": 1, "nodes": [claim]}),
                self.request(5, locked=True),
                self.request(6, author={"__typename": "Bot"}),
                self.request(7, updatedAt="2025-10-01T00:00:00Z"),
                self.request(8, timelineItems={"nodes": [{"source": {"state": "CLOSED"}}]}),
            ]
        )
        self.assertEqual([i["number"] for i in items], [8])

    def test_incomplete_after_retry_is_skipped_and_rate_limit_preserves_last_scan(self):
        error = {**RESOURCE_LIMIT, "path": ["r0", "issues", "nodes", 0, "timelineItems"]}
        items = self.collect([self.request(1), self.request(2)], errors=[error])
        self.assertEqual(self.github.graphql.call_count, 2)
        self.assertEqual([i["number"] for i in items], [2])
        self.assertEqual(self.collect([], errors=[{"type": "RATE_LIMITED"}]), items)

    def test_page_explains_reproduction_and_links_the_guide_without_claiming_a_beginner_label(self):
        repos = {"owner/repo": {"stars": 900}}
        page = self.root / "site" / "beginner" / "triage" / "index.html"
        self.assertEqual(radar.render_triage_page(repos, []), 0)
        self.collect([self.request(1, title="Missing <file>")])
        self.assertEqual(radar.render_triage_page(repos, []), 1)
        body = page.read_text(encoding="utf-8")
        self.assertIn("To reproduce a bug", body)
        self.assertIn('href="../../learn/why-contribute/"', body)
        self.assertIn("Missing &lt;file&gt;", body)
        self.assertNotIn("labeled for newcomers", body)
        self.assertNotIn("good first issue", body)
        self.assertEqual(radar.render_triage_page({}, []), 0)
        self.assertFalse(page.exists())


class PartialGraphQLDataTests(unittest.TestCase):
    """GitHub answers a heavy batch with HTTP 200, partial data and RESOURCE_LIMITS_EXCEEDED errors.
    The fields it gave up on come back null, which hid claim comments and linked pull requests."""

    claim = comment("I'd like to work on this.", createdAt="2026-10-10T00:00:00Z")

    def test_repositories_with_errors_are_fetched_again_on_their_own(self):
        full = graph_repo(
            "owner/b", [graph_issue(1, repo="owner/b", comments={"totalCount": 1, "nodes": [self.claim]})]
        )
        partial = graph_repo("owner/b", [graph_issue(1, repo="owner/b", comments={"totalCount": 1, "nodes": [None]})])

        class FakeGitHub:
            def __init__(self):
                self.queries = []

            def graphql(self, query):
                self.queries.append(query)
                if "r1: repository(" in query:
                    error = {**RESOURCE_LIMIT, "path": ["r1", "issues", "nodes", 0, "comments", "nodes", 0]}
                    return {"data": {"r0": graph_repo("owner/a", [graph_issue(1)]), "r1": partial}, "errors": [error]}
                return {"data": {"r0": full}}

        github = FakeGitHub()
        result, saved = run_fetch(github, ["owner/a", "owner/b"])
        issue_queries = [query for query in github.queries if "issues(states: OPEN" in query]
        self.assertEqual(len(issue_queries), 2)  # the batch, then owner/b alone
        self.assertIn('name: "b"', issue_queries[1])
        self.assertEqual([item["repo"] for item in result["issues"]], ["owner/a"])  # owner/b's issue is claimed
        self.assertEqual(saved["fetched"], {"owner/a": "owner/a", "owner/b": "owner/b"})

    def test_issues_still_incomplete_after_the_retry_are_skipped(self):
        nodes = [graph_issue(1, timelineItems={"nodes": [{"source": None}]}), graph_issue(2)]

        class FakeGitHub:
            def graphql(self, query):
                error = {**RESOURCE_LIMIT, "path": ["r0", "issues", "nodes", 0, "timelineItems", "nodes", 0, "source"]}
                return {"data": {"r0": graph_repo("owner/repo", nodes)}, "errors": [error]}

        result, _ = run_fetch(FakeGitHub(), ["owner/repo"])
        self.assertEqual([item["number"] for item in result["issues"]], [2])

    def test_a_repository_with_errors_outside_its_issues_is_skipped_and_not_marked_checked(self):
        class FakeGitHub:
            def graphql(self, query):
                broken = graph_repo("owner/repo", [graph_issue(1)], repositoryTopics=None)
                error = {**RESOURCE_LIMIT, "path": ["r0", "repositoryTopics"]}
                return {"data": {"r0": broken}, "errors": [error]}

        result, saved = run_fetch(FakeGitHub(), ["owner/repo"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(saved["fetched"], {})  # unknown, so discovery must not treat it as empty

    def test_errors_without_a_path_retry_the_whole_batch(self):
        class FakeGitHub:
            def __init__(self):
                self.queries = 0

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.queries += 1
                if "r1: repository(" in query:
                    return {"data": None, "errors": [{"message": "Something went wrong"}]}
                name = "owner/a" if 'name: "a"' in query else "owner/b"
                return {"data": {"r0": graph_repo(name, [graph_issue(1, repo=name)])}}

        github = FakeGitHub()
        result, _ = run_fetch(github, ["owner/a", "owner/b"])
        self.assertEqual(github.queries, 3)
        self.assertEqual(sorted(item["repo"] for item in result["issues"]), ["owner/a", "owner/b"])

    def test_graphql_errors_are_mapped_to_repositories_and_issue_positions(self):
        response = {
            "errors": [
                {**RESOURCE_LIMIT, "path": ["r1", "issues", "nodes", 4, "comments", "nodes", 1]},
                {**RESOURCE_LIMIT, "path": ["r1", "issues", "nodes", 7, "timelineItems"]},
                {**RESOURCE_LIMIT, "path": ["r2", "issues"]},
                {"message": "rate limit field", "path": ["rateLimit"]},
                {"type": "NOT_FOUND", "path": ["r0"], "message": "Could not resolve to a Repository"},
            ]
        }
        self.assertEqual(radar.graphql_gaps(response, 3), {1: {4, 7}, 2: None})
        self.assertEqual(radar.graphql_gaps({"errors": [{"message": "boom"}]}, 2), {0: None, 1: None})
        self.assertEqual(radar.graphql_gaps({"data": {}}, 2), {})

    def test_a_repository_level_error_wins_over_issue_errors_in_either_order(self):
        whole = {**RESOURCE_LIMIT, "path": ["r0", "repositoryTopics"]}
        one_issue = {**RESOURCE_LIMIT, "path": ["r0", "issues", "nodes", 3, "comments"]}
        for errors in ([whole, one_issue], [one_issue, whole]):
            with self.subTest(first=errors[0]["path"][1]):
                self.assertEqual(radar.graphql_gaps({"errors": errors}, 1), {0: None})

    def test_a_rate_limited_batch_is_not_asked_again_one_repository_at_a_time(self):
        names = [f"owner/repo{index}" for index in range(8)]  # two batches

        class FakeGitHub:
            def __init__(self, error):
                self.error = error
                self.issue_queries = 0

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.issue_queries += 1
                return {"data": None, "errors": [self.error]}

        for error in (
            {"type": "RATE_LIMITED", "message": "API rate limit already exceeded for user ID 1."},
            {"message": "You have exceeded a secondary rate limit. Please wait a few minutes before you try again."},
        ):
            with self.subTest(error=error["message"]):
                github = FakeGitHub(error)
                result, saved = run_fetch(github, names)
                self.assertEqual(github.issue_queries, 2)  # one per batch, as on main
                self.assertEqual(result["issues"], [])
                self.assertEqual(saved["fetched"], {})  # not checked, so discovery doesn't rest them

    def test_a_rate_limit_during_the_retries_stops_them(self):
        class FakeGitHub:
            def __init__(self):
                self.issue_queries = []

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.issue_queries.append(query)
                if "r1: repository(" in query:
                    errors = [{**RESOURCE_LIMIT, "path": [f"r{index}", "issues"]} for index in range(3)]
                    return {"data": {}, "errors": errors}
                return {"data": None, "errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]}

        github = FakeGitHub()
        result, saved = run_fetch(github, ["owner/a", "owner/b", "owner/c"])
        self.assertEqual(len(github.issue_queries), 2)  # the batch, then one retry that hit the limit
        self.assertEqual(result["issues"], [])
        self.assertEqual(saved["fetched"], {})

    def test_a_missing_repository_is_not_asked_for_again(self):
        class FakeGitHub:
            def __init__(self):
                self.issue_queries = 0

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.issue_queries += 1
                error = {
                    "type": "NOT_FOUND",
                    "path": ["r1"],
                    "message": "Could not resolve to a Repository with the name 'owner/gone'.",
                }
                return {
                    "data": {"r0": graph_repo("owner/a", [graph_issue(1, repo="owner/a")]), "r1": None},
                    "errors": [error],
                }

        github = FakeGitHub()
        result, saved = run_fetch(github, ["owner/a", "owner/gone"])
        self.assertEqual(github.issue_queries, 1)
        self.assertEqual([item["repo"] for item in result["issues"]], ["owner/a"])
        self.assertEqual(saved["fetched"], {"owner/a": "owner/a"})

    def test_a_partial_repository_whose_retry_fails_is_dropped(self):
        partial = graph_repo("owner/b", [graph_issue(1, repo="owner/b", comments={"totalCount": 1, "nodes": [None]})])

        class FakeGitHub:
            def __init__(self):
                self.issue_queries = 0

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.issue_queries += 1
                if "r1: repository(" in query:
                    error = {**RESOURCE_LIMIT, "path": ["r1", "issues", "nodes", 0, "comments", "nodes", 0]}
                    return {
                        "data": {"r0": graph_repo("owner/a", [graph_issue(1, repo="owner/a")]), "r1": partial},
                        "errors": [error],
                    }
                raise RuntimeError("POST graphql failed: 502")

        github = FakeGitHub()
        result, saved = run_fetch(github, ["owner/a", "owner/b"])
        self.assertEqual(github.issue_queries, 2)
        self.assertEqual([item["repo"] for item in result["issues"]], ["owner/a"])  # not owner/b's partial issue
        self.assertEqual(saved["fetched"], {"owner/a": "owner/a"})

    def test_a_failed_batch_is_asked_again_one_repository_at_a_time(self):
        class FakeGitHub:
            def __init__(self):
                self.issue_queries = 0

            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                self.issue_queries += 1
                if "r1: repository(" in query:
                    raise RuntimeError("POST graphql failed: 502")
                name = "owner/a" if 'name: "a"' in query else "owner/b"
                return {"data": {"r0": graph_repo(name, [graph_issue(1, repo=name)])}}

        github = FakeGitHub()
        result, saved = run_fetch(github, ["owner/a", "owner/b"])
        self.assertEqual(github.issue_queries, 3)  # the batch, then each repository alone
        self.assertEqual(sorted(item["repo"] for item in result["issues"]), ["owner/a", "owner/b"])
        self.assertEqual(saved["fetched"], {"owner/a": "owner/a", "owner/b": "owner/b"})


class ClaimFollowUpTests(unittest.TestCase):
    def claimed(self, *bodies):
        nodes = [
            comment(body, createdAt=f"2026-09-{10 + index:02d}T00:00:00Z", authorAssociation=association)
            for index, (body, association) in enumerate(bodies)
        ]
        return radar.recently_claimed(issue(comments={"nodes": nodes}), CLAIM_SINCE)

    def test_a_go_ahead_after_a_claim_keeps_the_claim(self):
        for reply in (
            "Go for it.",
            "Sure, go ahead @newcomer!",
            "@newcomer go for it!",
            "Assigned to you, thanks!",
            "It's all yours.",
            "Sounds good to me, thanks for taking this on.",
        ):
            with self.subTest(reply=reply):
                self.assertTrue(self.claimed(("Hi, I'd like to take this one.", "NONE"), (reply, "MEMBER")))

    def test_a_handover_from_another_contributor_keeps_the_claim(self):
        self.assertTrue(self.claimed(("Can I pick this up?", "NONE"), ("Go for it, I won't get to it.", "NONE")))

    def test_other_replies_after_a_claim_still_clear_it(self):
        for reply in (
            "No need to ask, just open a PR.",
            "We don't assign issues, anyone is welcome to send a PR.",
            "Please don't go ahead until we agree on the API.",
            "Please do not go ahead until the API is settled.",
            "Please don't go for it yet, we haven't agreed on the design.",
            "I haven't assigned you because we don't assign issues; just send a PR.",
            "Thanks! This is meant for people, not for bots.",
        ):
            with self.subTest(reply=reply):
                self.assertFalse(self.claimed(("I'd like to work on this.", "NONE"), (reply, "OWNER")))

    def test_a_go_ahead_with_nothing_before_it_is_not_a_claim(self):
        lone = [comment("Go for it!", authorAssociation="OWNER")]
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": lone}), CLAIM_SINCE))
        after_a_bot = [comment("I'd like to work on this.", author={"login": "stale[bot]"}), *lone]
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": after_a_bot}), CLAIM_SINCE))

    def test_a_no_after_a_claim_is_not_a_go_ahead(self):
        for reply in (
            "No, not yet. Go ahead once #12 lands.",
            "Please don't, it sounds good in theory but this module is going away.",
            "@newcomer no, that would be great later but not now.",
            "Not yet, sorry. Sounds good otherwise.",
        ):
            with self.subTest(reply=reply):
                self.assertFalse(self.claimed(("I'd like to work on this.", "NONE"), (reply, "OWNER")))

    def test_a_friendly_no_or_dont_in_a_go_ahead_still_counts(self):
        for reply in (
            "Go for it! Please don't hesitate to ask if you get stuck.",
            "No problem, go ahead!",
            "Sounds good. Please don't change the public API though.",
        ):
            with self.subTest(reply=reply):
                self.assertTrue(self.claimed(("Can I take this?", "NONE"), (reply, "OWNER")))

    def test_a_go_ahead_without_a_claim_before_it_is_not_a_claim(self):
        self.assertFalse(self.claimed(("Is this still a problem on main?", "NONE"), ("Go ahead and check.", "OWNER")))

    def test_an_old_go_ahead_has_expired(self):
        nodes = [
            comment("Can I work on this?", createdAt="2026-07-01T00:00:00Z"),
            comment("Go for it!", createdAt="2026-07-02T00:00:00Z", authorAssociation="OWNER"),
        ]
        self.assertFalse(radar.recently_claimed(issue(comments={"nodes": nodes}), CLAIM_SINCE))


class MoreClaimPhrasesTests(unittest.TestCase):
    def test_claims_seen_on_listed_issues(self):
        for body in (
            "Hi, I'm new to Rizin and would like to work on this. Is it still wanted?",
            "hello! i'm a new contributor and would like to work on this.",
            "Working on this one. Before I write code I'd like to check the direction.",
            "Working on it!",
            "I am still working on it and will report by the end of the year.",
            "I'm now working on this.",
            "I'd like to give this a try. I'd start by reusing TimeSeriesCallback.",
            "Hey, I'd like to give it a try.",
            "I'd like to implement this. I'd add an optional learning rate for the critic.",
            "Claimed 60 days ago with no PR, so I'm picking it up now and will send a PR.",
            "I've created a branch and started on this, just so others don't duplicate efforts.",
            "I have started working on this.",
            "Hi @maintainer, I'd like to be assigned this one, if it's still free.",
            "/assign",
            "Thanks!\n/assign",
            "I'm very interested in working on this. Could I take it on?",
            "Hi @Swati89923 , I'm working on this issue right now, will finish it and submit it.",
            "I'm working on this together with #4645, since both are in the dynamic patterns demo.",
            "Is this still up for grabs? I'm new to the repo and would love to take a shot at it.",
            "Working on this\nWill open a PR soon",
        ):
            with self.subTest(body=body):
                self.assertTrue(radar.recently_claimed(issue(comments={"nodes": [comment(body)]}), CLAIM_SINCE), body)

    def test_similar_sentences_that_are_not_claims(self):
        for body in (
            "Anyone who would like to work on this is welcome to open a PR.",
            "Would you like to work on this?",
            "We would like to work on this next quarter.",
            "I'm new here and would like to see this fixed.",
            "Working on this requires the new parser, so it is blocked.",
            "You could give it a try.",
            "Can someone give this a try on Windows?",
            "I started looking at the docs and got confused.",
            "/unassign",
            "Run /assign to get assigned automatically.",
            "I'm very interested in this issue.",
            "Hi! I just started on this project and I'm a bit lost, how do I run the tests?",
            "I've read the guide and started on this codebase last week.",
            "I'm working on this project for a client and hit the same error.",
            "I'm on Windows and would like to try this feature, but the installer fails.",
            "Nobody is working on this, feel free to open a PR.",
            "If you want it, just comment /assign",
        ):
            with self.subTest(body=body):
                self.assertFalse(radar.recently_claimed(issue(comments={"nodes": [comment(body)]}), CLAIM_SINCE), body)

    def test_long_odd_comments_are_quick(self):
        """Comment bodies are untrusted, so no pattern may backtrack badly on them."""
        for body in ("\n" * 65536 + "x", "\n " * 32768 + "x", "@" * 65536 + " go for it"):
            with self.subTest(body=body[:2]):
                started = time.perf_counter()
                text = radar.comment_text({"body": body})
                for pattern in (radar.CLAIM_PATTERN, radar.GO_AHEAD, radar.REFUSAL):
                    pattern.search(text)
                self.assertLess(time.perf_counter() - started, 1.0)


class NotATaskTests(unittest.TestCase):
    """Issues that carry a newcomer label but are not a task someone can pick up today."""

    def test_status_labels_that_mean_not_available(self):
        for label in (
            ":construction: work in progress",
            "Status: WIP",
            "status-in progress",
            "in progress",
            "blocked",
            "Blocked by dependency",
            "on-hold",
            "waiting",
            "waiting for feedback",
            "waiting-for-feedback",
            "Status: Waiting feedback",
            "Waiting for PM",
            "awaiting info",
            "needs-info",
            "triage/needs-info",
            "need more info",
            "status:need more info",
            "needs author reply",
            "needs: response",
            "status/need-feedback",
            "feature request: needs more info",
            "4 - need data",
            "more info needed",
            "status: info-needed",
            "wait on user",
            "agent-fix-inprogress",
            "hold",
            "wontfix",
            "won't fix",
            ":no_entry_sign: wontfix",
            "invalid",
            ":x: invalid",
            "duplicate",
            "tracking",
            "tracker",
            "tracking-issue",
            "Epic",
            "umbrella",
        ):
            with self.subTest(label=label):
                self.assertIsNotNone(radar.not_a_task("Fix the parser", ["help wanted", label]), label)

    def test_underscores_dashes_and_spaces_count_the_same(self):
        for label in ("needs_info", "in_progress", "wont_fix", "status_blocked", "on_hold", "Needs-Info"):
            with self.subTest(label=label):
                self.assertIsNotNone(radar.not_a_task("Fix the parser", ["help wanted", label]), label)
        self.assertEqual(radar.label_key("Status:_Waiting-for_feedback"), "status waiting for feedback")

    def test_labels_that_look_similar_but_keep_the_issue(self):
        for label in (
            "Maintainer: Not Planned",
            "currently not planned",
            "needs-triage",
            "status/awaiting-triage",
            "needs-repro",
            "needs reproduction",
            "needs-evidence",
            "priority/awaiting-more-evidence",
            "status: waiting for contributor",
            "awaiting-pr",
            "area/tracking",
            "progress",
            "development blocker",
            "not blocked",
            "O-support",
            "language support",
            "needs design",
            "meta",
            "kind:meta",
            "roadmap",
            "stale",
            "Team:Delivery (obsolete)",
            "blocker",
            "priority: high",
            "question",
            "discussion",
        ):
            with self.subTest(label=label):
                self.assertIsNone(radar.not_a_task("Fix the parser", ["good first issue", label]), label)

    def test_question_and_discussion_titles_without_a_work_label(self):
        for title in (
            "[Question] How do I see the app version?",
            "[Help] catch-all now needs an email worker, what do I do?",
            "[HELP] Cannot create folder on WebDAV behind a proxy",
            "[Support]: Cookie refresh behaviour",
            "[Discussion]: How do I delete an agent?",
            "[DISCUSSION] Inclusion in the default F-Droid repo",
            "Discussion: Should Multica be the unified SDLC standard?",
            "Question: is the v2 API stable?",
            "[讨论]: 数据库自动备份",
        ):
            with self.subTest(title=title):
                self.assertIsNotNone(radar.not_a_task(title, ["help wanted"]), title)
        self.assertIsNotNone(radar.not_a_task("Tablet not working on macOS", ["help wanted", "support request"]))

    def test_question_titles_with_a_work_label_stay(self):
        for title, labels in (
            ("[Discussion]: WebDAV max backups setting has no effect", ["bug", "help wanted", "discussion"]),
            ("[QUESTION]: Speed up converting numpy arrays to std::vector", ["enhancement", "help wanted"]),
            ("[Question] Add monitoring grouping", ["help wanted", "question", "new feature"]),
            ("[question] No tracing data when proxies are not instrumented", ["help wanted", "documentation"]),
            ("Audit log to a file", ["kind/support", "kind/bug", "help wanted"]),
        ):
            with self.subTest(title=title):
                self.assertIsNone(radar.not_a_task(title, labels), title)

    def test_tracker_titles(self):
        for title in (
            "[TRACKER] Community contributors tasks",
            "[Tracking] Add validity checks for licenses",
            "[Tracking Issue] Integration with the big data ecosystem",
            "Tracking issue: Rust gRPC",
            "Tracking Issue: Local Capture Mode",
            "Clang/LLVM tracking issue",
            "[Epic] Requested 3D formats",
            "[EPIC] Reduce duplication hotspots",
            "[Roadmap] Pairs and spread trading foundation",
            "[Roadmap P1] Add speaker diarization",
            "[Meta] Plugin API v2",
            "Meta: track the 2.0 migration",
            "META issue: flaky tests on Windows",
            "Hacktoberfest Umbrella Issue",
        ):
            with self.subTest(title=title):
                self.assertIsNotNone(radar.not_a_task(title, ["help wanted", "enhancement"]), title)

    def test_titles_that_stay(self):
        for title in (
            "[Help Wanted] Support Qdrant and Milvus backends",
            "[RFC]: Add C implementation for `@stdlib/stats/base/dists/beta/median`",
            "[FR] [Roadmap] Support 'OR' filtering in search",
            "[Proposal] DataFrame arithmetic API",
            "[idea] Docker 13/14: refuse a CUDA image with no GPU",
            "Add support for linking tracking issues in Jira",
            "Show the tracking issue link in the sidebar",
            "Questions page renders twice",
            "Crash when a meta issue link is opened from the sidebar",
            "Dual class testing meta issue",
            "Meta issue for 'failed to create symbolic link'",
            "Support Discussions in the GitHub importer",
            "kew roadmap: 'Project Joy'",
        ):
            with self.subTest(title=title):
                self.assertIsNone(radar.not_a_task(title, ["help wanted"]), title)

    def test_fetch_leaves_out_issues_that_are_not_tasks(self):
        nodes = [
            graph_issue(1, title="Fix the parser"),
            graph_issue(2, title="[Question] How do I configure X?"),
            graph_issue(3, title="Port the CLI", labels={"nodes": [{"name": "help wanted"}, {"name": "blocked"}]}),
        ]

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo("owner/repo", nodes)}}

        result, _ = run_fetch(FakeGitHub(), ["owner/repo"])
        self.assertEqual([item["number"] for item in result["issues"]], [1])
        self.assertEqual(result["repositories"]["owner/repo"]["open_count"], 1)


class LegacyProjectTests(unittest.TestCase):
    def test_descriptions_that_say_the_project_is_legacy(self):
        for description in (
            "(Legacy) Native version of Open Food Facts on Android - Coders & Decoders welcome",
            "[DEPRECATED] Use the new client instead",
            "Deprecated: moved to example/new",
            "UNMAINTAINED - see the fork",
            "This project is no longer maintained.",
            "A YAML parser. No longer maintained, use ruamel.",
            "This library is deprecated in favour of x.",
            "Project is no longer maintained, see the fork.",
            "This repository has been deprecated.",
        ):
            with self.subTest(description=description):
                self.assertTrue(radar.is_legacy_project(description), description)

    def test_descriptions_that_only_mention_those_words(self):
        for description in (
            "",
            "Find deprecated API usage in your codebase",
            "Run legacy DOS games in the browser",
            "Migrate legacy Java EE apps to Quarkus",
            "Detects unmaintained dependencies in your lockfile",
            "The new Open Food Facts mobile application for Android and iOS",
            "Legacy Fabric API for old Minecraft versions",
            "Drop-in replacement for libfoo, which is no longer maintained",
            "Maintained fork of oldlib, since the original is no longer supported.",
            "Python 2 support is deprecated; use 3.10 or newer",
            "Solutions for CMU 15-445. The C++/BusTub track is deprecated.",
        ):
            with self.subTest(description=description):
                self.assertFalse(radar.is_legacy_project(description), description)

    def test_fetch_skips_legacy_projects(self):
        class FakeGitHub:
            def graphql(self, query):
                repo = graph_repo("owner/repo", [graph_issue(1)], description="(Legacy) The old Android app")
                return {"data": {"r0": repo}}

        result, saved = run_fetch(FakeGitHub(), ["owner/repo"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(saved["fetched"], {"owner/repo": "owner/repo"})  # checked, nothing to list


class SessionPayloadTests(unittest.TestCase):
    def test_keeps_beginner_issues_and_only_the_fields_the_deal_reads(self):
        repositories = {
            "a/one": {
                "url": "https://github.com/a/one",
                "language": "Go",
                "contributing": "CONTRIBUTING.md",
                "description": "Left out",
                "stars": 40,
                "buckets": ["web"],
                "external_prs": {
                    "capped": False,
                    "created_in_window": 9,
                    "median_time_to_merge_hours": 20.5,
                    "merge_rate": 0.44,
                    "merged_in_window": 4,
                    "outside_authors": 6,
                    "rules": 2,
                },
                "policy": {"ai": "restricted", "ai_file": "AI.md", "cla": True, "dco": False},
            },
            "b/two": {"language": "Python", "contributing": None, "external_prs": None, "policy": {}},
            "c/three": {"language": "Rust", "contributing": None, "external_prs": None, "policy": {}},
        }
        issues = [
            {
                "repo": "a/one",
                "number": 7,
                "title": "Explain the config file",
                "url": "https://github.com/a/one/issues/7",
                "level": "beginner",
                "comments": 2,
                "created": "2026-12-01",
                "updated": "2026-12-20",
                "labels": ["good first issue", "kind/documentation", "docker", "Docs"],
                "maintainer_replied": True,
                "closed_pr": False,
                "kind": "docs",
                "latest_claim_at": None,
                "claim_history_complete": True,
            },
            {"repo": "b/two", "number": 8, "title": "Bigger job", "level": "help-wanted", "comments": 0, "labels": []},
            {
                "repo": "c/three",
                "number": 9,
                "title": "Add a test",
                "level": "beginner",
                "comments": 0,
                "created": "2026-12-30",
                "labels": ["good first issue"],
            },
        ]
        before = json.dumps([repositories, issues])

        slim = radar.session_payload("2026-12-31T00:00:00+00:00", repositories, issues)

        self.assertEqual(
            slim,
            {
                "generated_at": "2026-12-31T00:00:00+00:00",
                "repositories": {
                    "a/one": {
                        "language": "Go",
                        "contributing": "CONTRIBUTING.md",
                        "external_prs": {
                            "capped": False,
                            "created_in_window": 9,
                            "median_time_to_merge_hours": 20.5,
                            "merged_in_window": 4,
                            "outside_authors": 6,
                        },
                        "policy": {"ai": "restricted"},
                    },
                    # No outside-PR numbers and no detected rules: nothing to copy, and the page reads both as unknown.
                    "c/three": {"language": "Rust", "contributing": None, "policy": {}},
                },
                "issues": [
                    {
                        "repo": "a/one",
                        "number": 7,
                        "title": "Explain the config file",
                        "level": "beginner",
                        "comments": 2,
                        "created": "2026-12-01",
                        # Only the labels the docs rule matches: "docker" is not documentation work.
                        "labels": ["kind/documentation", "Docs"],
                        "maintainer_replied": True,
                        "closed_pr": False,
                    },
                    {
                        "repo": "c/three",
                        "number": 9,
                        "title": "Add a test",
                        "level": "beginner",
                        "comments": 0,
                        "created": "2026-12-30",
                    },
                ],
            },
        )
        # The full records are the ones every other page is built from, so they are left as they were.
        self.assertEqual(json.dumps([repositories, issues]), before)


class RenderSmokeTests(unittest.TestCase):
    def test_render_exits_with_fetch_hint_when_issues_file_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing_issues_path = Path(tmp) / "issues.json"
            config = {"issues": {"max_per_page": 10}, "languages": {}, "topics": {}}

            with (
                patch.object(radar, "ISSUES_PATH", missing_issues_path),
                self.assertRaisesRegex(SystemExit, "radar.py fetch"),
            ):
                radar.render(config)

    def test_render_writes_primary_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issues_path = root / "data" / "issues.json"
            site_data_path = root / "site" / "data" / "issues.json"
            issues_path.parent.mkdir(parents=True)
            issues_path.write_text(
                json.dumps(
                    {
                        "generated_at": "2026-09-27T12:00:00+00:00",
                        "repositories": {
                            "owner/repo": {
                                "url": "https://github.com/owner/repo",
                                "contributing": ".github/CONTRIBUTING.md",
                                "description": "A tiny fixture",
                                "stars": 10,
                                "open_count": 1,
                                "language": "Python",
                                "buckets": ["ai", "retired-topic"],
                                "policy": {},
                            },
                            "owner/go-repo": {
                                "url": "https://github.com/owner/go-repo",
                                "contributing": None,
                                "description": "Only help-wanted issues",
                                "stars": 5,
                                "open_count": 1,
                                "language": "Go",
                                "buckets": ["docs"],
                                "policy": {},
                            },
                        },
                        "issues": [
                            {
                                "repo": "owner/repo",
                                "level": "beginner",
                                "title": "Fix the fixture",
                                "url": "https://github.com/owner/repo/issues/1",
                                "comments": 0,
                                "created": "2026-09-27",
                                "updated": "2026-09-27",
                            },
                            {
                                "repo": "owner/go-repo",
                                "level": "help-wanted",
                                "title": "Refactor the parser",
                                "url": "https://github.com/owner/go-repo/issues/2",
                                "comments": 0,
                                "created": "2026-09-26",
                                "updated": "2026-09-26",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            original_paths = (radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH)
            radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH = root, issues_path, site_data_path
            config = {
                "issues": {"max_per_page": 10},
                "languages": {"Python": "python", "Go": "go", "Dart": "dart"},
                "topics": {
                    "ai": {"title": "AI", "keywords": ["ai"]},
                    "docs": {"title": "Documentation", "keywords": ["docs"]},
                    "games": {"title": "Games", "keywords": ["game"]},
                },
            }

            config["added"] = {}
            lines = root / "added-projects.txt"
            lines.write_text("# top\nsmall/one\n", encoding="utf-8")
            try:
                with patch.object(radar, "ADDED_PATH", lines):
                    radar.render(config)
            finally:
                radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH = original_paths

            self.assertTrue((root / "issues" / "by-language" / "python.md").exists())
            # /contributor/ only needs the listed names, so render writes them next to issues.json.
            site_data = json.loads(site_data_path.read_text(encoding="utf-8"))
            listed = json.loads((root / "site" / "data" / "listed.json").read_text(encoding="utf-8"))
            self.assertEqual(listed["generated_at"], site_data["generated_at"])
            self.assertEqual(listed["repos"], sorted(site_data["repositories"]))
            self.assertIn("owner/go-repo", listed["repos"])
            # /add/ says of a project in the list that there is nothing to add, whether it is listed or not.
            self.assertEqual(listed["added"], ["small/one"])
            # Only a project with a free beginner issue has a page under /p/, and a chip may link to nothing
            # else: owner/go-repo is listed, but its one issue is help wanted.
            self.assertEqual(listed["pages"], ["owner/repo"])
            for folder in listed["pages"]:
                self.assertTrue((root / "site" / "p" / folder / "index.html").exists(), folder)
            self.assertFalse((root / "site" / "p" / "owner" / "go-repo").exists())
            # Page slug to the name /issues/ filters on, only for languages and topics with a listed issue:
            # Dart and Games are configured but have none, and /issues/ has no dropdown option for them.
            self.assertEqual(listed["languages"], {"python": "Python", "go": "Go"})
            self.assertEqual(listed["topics"], {"ai": "AI", "docs": "Documentation"})
            # /session/ deals beginner issues only, so its file leaves out the help-wanted issue and its project.
            session = json.loads((root / "site" / "data" / "session.json").read_text(encoding="utf-8"))
            self.assertEqual(session["generated_at"], site_data["generated_at"])
            self.assertEqual([issue["title"] for issue in session["issues"]], ["Fix the fixture"])
            self.assertEqual(
                session["repositories"],
                {"owner/repo": {"language": "Python", "contributing": ".github/CONTRIBUTING.md", "policy": {}}},
            )
            dart_page = (root / "issues" / "by-language" / "dart.md").read_text(encoding="utf-8")
            self.assertIn("No open Dart issues right now", dart_page)
            self.assertNotIn("**Legend:**", dart_page)
            self.assertIn("[all languages](../README.md#by-language)", dart_page)
            python_page = (root / "issues" / "by-language" / "python.md").read_text(encoding="utf-8")
            self.assertIn("**Legend:**", python_page)
            topic_page = (root / "issues" / "by-topic" / "ai.md").read_text(encoding="utf-8")
            self.assertIn("**Legend:**", topic_page)
            self.assertTrue((root / "projects" / "README.md").exists())
            self.assertTrue((root / "site" / "feeds" / "python.xml").exists())
            for rel in ("python/index.html", "topic/ai/index.html"):
                with self.subTest(beginner_page=rel):
                    page = (root / "site" / "beginner" / rel).read_text(encoding="utf-8")
                    self.assertRegex(
                        page,
                        r'<ol class="irows issue-links" role="list">\s*<li class="irow">.*?<p class="irow-title">'
                        r'<a href="https://github\.com/owner/repo/issues/1">',
                    )

            generated_pages = sorted((root / "site").rglob("*.html"))
            self.assertGreater(len(generated_pages), 3)
            for page in generated_pages:
                with self.subTest(page=page.relative_to(root).as_posix()):
                    match = re.search(r"<title>(.*?)</title>", page.read_text(encoding="utf-8"))
                    self.assertIsNotNone(match)
                    # The home page leads with the name; every other page ends with it.
                    title = match.group(1)
                    self.assertTrue(
                        title.endswith(" | Open Source Radar") or title.startswith("Open Source Radar: "), title
                    )
            self.assertTrue((root / "issues" / "by-topic" / "ai.md").exists())
            site_data = json.loads(site_data_path.read_text(encoding="utf-8"))
            self.assertEqual(site_data["repositories"]["owner/repo"]["contributing"], ".github/CONTRIBUTING.md")
            self.assertIsNone(site_data["repositories"]["owner/go-repo"]["contributing"])
            self.assertTrue(all("contributing" not in item for item in site_data["issues"]))
            self.assertEqual(
                [issue["title"] for issue in site_data["issues"]], ["Fix the fixture", "Refactor the parser"]
            )
            # Go has no beginner issues, so its (empty) feed is not linked from the site.
            self.assertEqual(site_data["language_slugs"], {"Python": "python"})

            # Docs has no beginner issues and retired-topic is not configured, so only AI is linked.
            self.assertEqual(site_data["topic_feed_slugs"], ["ai"])

            # Every page with a share image asks for the large card, so links don't show a tiny thumbnail.
            pages = sorted((root / "site").rglob("*.html")) + sorted(
                (Path(__file__).parent.parent / "site").glob("*/index.html")
            )
            self.assertIn(root / "site" / "beginner" / "index.html", pages)
            for page in pages:
                text = page.read_text(encoding="utf-8")
                if 'property="og:image"' in text:
                    self.assertIn('<meta name="twitter:card" content="summary_large_image">', text, page)


class LanguageFeedTests(unittest.TestCase):
    def test_render_language_feeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)

            try:
                repositories = {
                    "owner/repo": {"language": "Python", "stars": 12345},
                    "owner/js-repo": {"language": "JavaScript", "stars": 900},
                    "owner/erlang-repo": {"language": "Erlang", "stars": 500},
                }
                issues = [
                    {
                        "repo": "owner/repo",
                        "level": "beginner",
                        "title": "Issue <with> & special chars",
                        "url": "https://github.com/owner/repo/issues/1",
                        "created": "2026-09-20",
                        "labels": ["good first issue", "docs & examples"],
                    },
                    {
                        "repo": "owner/js-repo",
                        "level": "beginner",
                        "title": "JavaScript issue",
                        "url": "https://github.com/owner/js-repo/issues/1",
                        "created": "2026-09-21",
                    },
                ]

                radar.render_language_feeds(
                    {
                        "Python": "python",
                        "JavaScript": "javascript",
                        "Erlang": "erlang",
                    },
                    repositories,
                    issues,
                    "2026-10-04T12:00:00+00:00",
                    {"topics": {}},
                )

                feed = Path(tmp) / "site" / "feeds" / "python.xml"
                self.assertTrue(feed.exists())

                root = ET.parse(feed).getroot()
                atom_link = root.find(f"./channel/{{{radar.ATOM_NAMESPACE}}}link")
                self.assertIsNotNone(atom_link)
                self.assertEqual(
                    atom_link.attrib,
                    {
                        "href": "https://radar.tanbirramim.com/feeds/python.xml",
                        "rel": "self",
                        "type": "application/rss+xml",
                    },
                )
                items = root.findall("./channel/item")

                self.assertEqual(len(items), 1)
                self.assertEqual(items[0].findtext("title"), "Issue <with> & special chars")
                self.assertEqual(
                    items[0].findtext("guid"),
                    "https://github.com/owner/repo/issues/1",
                )
                self.assertEqual(
                    items[0].findtext("pubDate"),
                    "Sun, 20 Sep 2026 00:00:00 +0000",
                )
                self.assertEqual(root.findtext("./channel/language"), "en")
                self.assertEqual(
                    root.findtext("./channel/lastBuildDate"),
                    "Sun, 04 Oct 2026 12:00:00 +0000",
                )
                self.assertEqual(root.findtext("./channel/ttl"), "120")
                self.assertEqual(
                    items[0].findtext("description"),
                    "owner/repo · 12.3k stars · good first issue, docs & examples",
                )
                self.assertEqual(
                    [category.text for category in items[0].findall("category")],
                    ["good first issue", "docs & examples"],
                )

                # Feeds with issues link to their static beginner page; empty ones fall back to GitHub.
                self.assertEqual(
                    root.findtext("./channel/link"),
                    "https://radar.tanbirramim.com/beginner/python/",
                )
                erlang = ET.parse(Path(tmp) / "site" / "feeds" / "erlang.xml").getroot()
                self.assertEqual(
                    erlang.findtext("./channel/link"),
                    "https://github.com/TanbirRamim/open-source-radar/blob/main/issues/by-language/erlang.md",
                )

                # An issue without labels gets no trailing separator and no categories.
                js_item = ET.parse(Path(tmp) / "site" / "feeds" / "javascript.xml").getroot().find("./channel/item")
                self.assertEqual(js_item.findtext("description"), "owner/js-repo · 900 stars")
                self.assertEqual(js_item.findall("category"), [])

                index = Path(tmp) / "site" / "feeds" / "index.html"
                self.assertTrue(index.exists())

                index_html = index.read_text(encoding="utf-8")

                self.assertIn("<title>Beginner issue RSS feeds | Open Source Radar</title>", index_html)
                self.assertIn(
                    '<link rel="stylesheet" href="../assets/style.css">',
                    index_html,
                )
                self.assertIn("<!-- chrome:head --><!-- /chrome:head -->", index_html)
                # A shared /feeds/ link gets a real preview, not just the page title.
                feed_count = index_html.count('rel="alternate" type="application/rss+xml"')
                self.assertGreater(feed_count, 0)
                self.assertIn('<link rel="canonical" href="https://radar.tanbirramim.com/feeds/">', index_html)
                self.assertIn(
                    f'<meta property="og:description" content="{feed_count} RSS feeds of beginner-friendly',
                    index_html,
                )
                self.assertIn(
                    '<meta property="og:url" content="https://radar.tanbirramim.com/feeds/">',
                    index_html,
                )
                self.assertIn('<meta name="twitter:card" content="summary_large_image">', index_html)
                # The index shows the same build time as the feeds' lastBuildDate.
                # The time carries the full generated_at, so it is machine readable like the rest of the site.
                self.assertIn(
                    '<p>Updated <time datetime="2026-10-04T12:00:00+00:00">4 Oct 2026, 12:00 UTC</time>.</p>',
                    index_html,
                )
                # Languages with beginner issues get a link with a count.
                self.assertIn('<li><a href="python.xml">Python (1)</a></li>', index_html)
                self.assertIn('<li><a href="javascript.xml">JavaScript (1)</a></li>', index_html)

                # Erlang has no beginner issues, so it must not appear in the index...
                self.assertNotIn("erlang.xml", index_html)

                # ...but its RSS feed is still written so existing subscribers don't 404.
                erlang_feed = Path(tmp) / "site" / "feeds" / "erlang.xml"
                self.assertTrue(erlang_feed.exists())

                # Feeds with beginner issues get an autodiscovery link in the <head>.
                alternate = '<link rel="alternate" type="application/rss+xml"'
                self.assertIn(f'{alternate} title="Python beginner issues" href="python.xml">', index_html)
                self.assertIn(f'{alternate} title="JavaScript beginner issues" href="javascript.xml">', index_html)
                # Erlang has no beginner issues, so no autodiscovery link.
                self.assertNotIn('title="Erlang beginner issues"', index_html)

            finally:
                radar.ROOT = original_root

    def test_autodiscovery_escapes_titles(self):
        """Titles from config.toml must be HTML-escaped."""
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)

            try:
                repositories = {
                    "owner/repo": {"language": "Python & More", "stars": 100},
                }
                issues = [
                    {
                        "repo": "owner/repo",
                        "level": "beginner",
                        "title": "Issue",
                        "url": "https://github.com/owner/repo/issues/1",
                        "created": "2026-09-20",
                    },
                ]
                radar.render_language_feeds(
                    {"Python & More": "python-more"},
                    repositories,
                    issues,
                    "2026-10-04T12:00:00+00:00",
                    {"topics": {}},
                )

                index_html = (Path(tmp) / "site" / "feeds" / "index.html").read_text(encoding="utf-8")
                self.assertIn('title="Python &amp; More beginner issues"', index_html)
                self.assertNotIn('title="Python & More', index_html)

            finally:
                radar.ROOT = original_root

    def test_all_languages_feed_and_home_autodiscovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                repositories = {
                    "owner/py": {"language": "Python", "stars": 10},
                    "owner/js": {"language": "JavaScript", "stars": 20},
                }
                issues = [
                    {
                        "repo": "owner/py",
                        "level": "beginner",
                        "title": "Old",
                        "url": "https://github.com/owner/py/issues/1",
                        "created": "2026-09-20",
                    },
                    {
                        "repo": "owner/js",
                        "level": "beginner",
                        "title": "New",
                        "url": "https://github.com/owner/js/issues/2",
                        "created": "2026-09-22",
                    },
                    {
                        "repo": "owner/js",
                        "level": "intermediate",
                        "title": "Skip",
                        "url": "https://github.com/owner/js/issues/3",
                        "created": "2026-09-23",
                    },
                ]
                radar.render_language_feeds(
                    {"Python": "python", "JavaScript": "javascript"},
                    repositories,
                    issues,
                    "2026-10-04T12:00:00+00:00",
                    {"topics": {}},
                )
                feeds = Path(tmp) / "site" / "feeds"
                root = ET.parse(feeds / "all.xml").getroot()
                self.assertEqual([i.findtext("title") for i in root.findall("./channel/item")], ["New", "Old"])
                self.assertEqual(root.findtext("./channel/link"), radar.SITE_URL)
                self.assertEqual(root.findtext("./channel/language"), "en")
                self.assertEqual(root.findtext("./channel/ttl"), "120")
                self.assertEqual(ET.parse(feeds / "javascript.xml").getroot().findtext("./channel/ttl"), "120")
                index = (feeds / "index.html").read_text(encoding="utf-8")
                self.assertIn('<a href="all.xml">All beginner issues</a>, every language.', index)
                # all.xml holds the newest FEED_ITEMS, so the page says so instead of promising every issue.
                self.assertIn(f"each feed holds the newest {radar.FEED_ITEMS}", index)
                self.assertIn('href="all.xml"', index.split("</head>")[0])
            finally:
                radar.ROOT = original_root
        # The issue list (committed, so this holds before a render) links the feed from its <head>.
        issues = (Path(__file__).resolve().parent.parent / "site" / "issues" / "index.html").read_text(encoding="utf-8")
        self.assertIn('type="application/rss+xml"', issues.split("</head>")[0])
        self.assertIn('href="../feeds/all.xml"', issues)

    def test_render_topic_feeds_in_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                repositories = {
                    "owner/repo": {"language": "Python", "stars": 100, "buckets": ["ai-ml"]},
                }
                issues = [
                    {
                        "repo": "owner/repo",
                        "level": "beginner",
                        "title": "ML issue",
                        "url": "https://github.com/owner/repo/issues/1",
                        "created": "2026-09-20",
                    },
                ]
                config = {
                    "topics": {
                        "ai-ml": {"title": "AI and machine learning"},
                        "web": {"title": "Web development"},
                    },
                }
                radar.render_language_feeds(
                    {"Python": "python"},
                    repositories,
                    issues,
                    "2026-10-04T12:00:00+00:00",
                    config,
                )

                topics_dir = Path(tmp) / "site" / "feeds" / "topics"
                self.assertTrue((topics_dir / "ai-ml.xml").exists())
                self.assertTrue((topics_dir / "web.xml").exists())

                index_html = (Path(tmp) / "site" / "feeds" / "index.html").read_text(encoding="utf-8")
                self.assertIn(
                    'href="topics/ai-ml.xml">AI and machine learning (1)',
                    index_html,
                )
                self.assertNotIn("topics/web.xml", index_html)
                self.assertIn("<h2>Feeds by language</h2>", index_html)
                self.assertIn("<h2>Feeds by topic</h2>", index_html)

                # Topic feeds share the language feed structure but point at their own URLs.
                channel = ET.parse(topics_dir / "ai-ml.xml").getroot().find("channel")
                self.assertEqual(channel.findtext("title"), "AI and machine learning beginner issues")
                self.assertEqual(
                    channel.find(f"{{{radar.ATOM_NAMESPACE}}}link").get("href"),
                    "https://radar.tanbirramim.com/feeds/topics/ai-ml.xml",
                )
                self.assertEqual(
                    channel.findtext("link"),
                    "https://radar.tanbirramim.com/beginner/topic/ai-ml/",
                )
                self.assertEqual(channel.findtext("language"), "en")
                self.assertEqual(channel.findtext("lastBuildDate"), "Sun, 04 Oct 2026 12:00:00 +0000")
                self.assertEqual(channel.findtext("ttl"), "120")
                self.assertEqual(channel.findtext("item/description"), "owner/repo · 100 stars")
            finally:
                radar.ROOT = original_root

    def test_render_language_feeds_preserves_odd_issue_titles(self):
        title = 'Fix <b>bold</b> & "quotes" 🚀'
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                radar.render_language_feeds(
                    {"Python": "python"},
                    {"owner/repo": {"language": "Python", "stars": 42}},
                    [
                        {
                            "repo": "owner/repo",
                            "level": "beginner",
                            "title": title,
                            "url": "https://github.com/owner/repo/issues/2",
                            "created": "2026-10-15",
                        }
                    ],
                    "2026-10-15T12:00:00+00:00",
                    {"topics": {}},
                )
                feed_path = Path(tmp) / "site" / "feeds" / "python.xml"
                root = ET.parse(feed_path).getroot()
                items = root.findall("./channel/item")
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0].findtext("title"), title)
            finally:
                radar.ROOT = original_root


class StaleScriptHarness:
    """Runs the shared stale-check page script in node against a fake page and clock."""

    def stale_script(self, index_html: str) -> str:
        match = re.search(r'<script id="stale-check">(.*?)</script>', index_html, re.DOTALL)
        self.assertIsNotNone(match, "the stale check script is missing from the page")
        return match.group(1)

    def run_stale_script(self, index_html: str, now_ms: int) -> list[str]:
        """Run the page script in node with a fake page and a browser clock set to now_ms."""
        script = self.stale_script(index_html)
        main = index_html.split("<main", 1)[1]
        datetime_attr = re.search(r'<time datetime="([^"]*)"', main).group(1)
        harness = (
            "const added = [];"
            f"const time = {{ getAttribute: () => {json.dumps(datetime_attr)}, "
            "parentNode: { append: (...parts) => added.push(...parts.map((part) => part.textContent || part)) } };"
            "const document = { querySelector: () => time, createElement: () => ({}) };"
            f"Date = {{ parse: Date.parse, now: () => {now_ms} }};"
            f"{script}\nconsole.log(JSON.stringify(added));"
        )
        result = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
        return json.loads(result.stdout)


class FeedIndexStaleNoteTests(StaleScriptHarness, unittest.TestCase):
    """The feed index is static, so a script in the page compares its build time with the browser's now."""

    GENERATED_AT = "2026-10-04T12:00:00+00:00"
    HOUR_MS = 60 * 60 * 1000
    DAY_MS = 24 * HOUR_MS

    def render_index(self, generated_at=GENERATED_AT) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                radar.render_language_feeds({"Python": "python"}, {}, [], generated_at, {"topics": {}})
                return (Path(tmp) / "site" / "feeds" / "index.html").read_text(encoding="utf-8")
            finally:
                radar.ROOT = original_root

    def generated_ms(self) -> int:
        return int(dt.datetime.fromisoformat(self.GENERATED_AT).timestamp() * 1000)

    def test_index_is_the_same_for_the_same_generated_at(self):
        self.assertEqual(self.render_index(), self.render_index())

    def test_index_leaves_the_star_and_way_back_to_the_shared_chrome(self):
        # The header (with the star count, stamped at deploy) and the footer replace the old closing line.
        with patch.object(radar, "RADAR_STARS", 1234):
            index_html = self.render_index()
        self.assertNotIn("star-link", index_html)
        self.assertNotIn("Back to Open Source Radar", index_html)
        main = index_html.split('<main class="wrap" id="main">', 1)[1].split("</main>", 1)[0]
        self.assertTrue(main.rstrip().endswith("<!-- chrome:next kind=feeds --><!-- /chrome:next -->"))
        self.assertIn("<!-- chrome:footer --><!-- /chrome:footer -->", index_html)

    def test_script_reads_the_limit_and_note_from_the_constants(self):
        script = self.stale_script(self.render_index())
        self.assertIn(f"var staleAfterMs = {radar.STALE_AFTER_HOURS} * 60 * 60 * 1000;", script)
        self.assertIn(json.dumps(radar.STALE_NOTE), script)
        self.assertEqual(radar.STALE_AFTER_HOURS, 6)
        self.assertEqual(radar.STALE_NOTE, "This data may be out of date.")

    def test_limit_and_note_match_the_main_site_footer(self):
        # The main site keeps its own copy in app.js and i18n.js, so a change to one must reach the other.
        assets = Path(__file__).resolve().parent.parent / "site" / "assets"
        app_js = (assets / "app.js").read_text(encoding="utf-8")
        i18n_js = (assets / "i18n.js").read_text(encoding="utf-8")
        self.assertIn(f"const STALE_AFTER_MS = {radar.STALE_AFTER_HOURS} * 60 * 60 * 1000;", app_js)
        english_notes = re.findall(r'"footer\.stale": ("[^"]*")', i18n_js)
        self.assertIn(json.dumps(radar.STALE_NOTE), english_notes)

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_fresh_data_gets_no_warning(self):
        index_html = self.render_index()
        built = self.generated_ms()
        self.assertEqual(self.run_stale_script(index_html, built), [])
        self.assertEqual(self.run_stale_script(index_html, built + 3 * self.HOUR_MS), [])

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_exactly_six_hours_old_gets_no_warning(self):
        self.assertEqual(self.run_stale_script(self.render_index(), self.generated_ms() + 6 * self.HOUR_MS), [])

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_more_than_six_hours_old_gets_a_warning(self):
        index_html = self.render_index()
        built = self.generated_ms()
        self.assertEqual(self.run_stale_script(index_html, built + 6 * self.HOUR_MS + 1), [" ", radar.STALE_NOTE])
        self.assertEqual(self.run_stale_script(index_html, built + 10 * self.DAY_MS), [" ", radar.STALE_NOTE])


class UpdateReadmeStatsTests(unittest.TestCase):
    def _run(
        self,
        readme_text=None,
        language_rows=(),
        topic_rows=(),
        issue_count=100,
        repo_count=10,
        beginner_count=5,
        generated_at="2026-10-11T12:00:00+00:00",
    ):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            readme = root / "README.md"
            if readme_text is not None:
                readme.write_text(readme_text, encoding="utf-8")
            numbers = {
                **radar.headline_numbers({}, [], generated_at),
                "issues": issue_count,
                "projects": repo_count,
                "beginner": beginner_count,
                "beginner_projects": repo_count // 2,
            }
            with patch.object(radar, "ROOT", root):
                radar.update_readme_stats(numbers, list(language_rows), list(topic_rows))
            self.last_readme_exists = readme.exists()
            self.last_dir_contents = list(root.iterdir())
            return readme.read_text(encoding="utf-8") if readme.exists() else None

    def test_update_readme_stats_replaces_only_marked_block_and_formats_counts(self):
        header = "# Open Source Radar\n\nIntroductory overview.\n\n"
        footer = "\n\n## Next Steps\nAdditional guidelines.\n"
        old_block = "<!-- RADAR:STATS:START -->\nold stats that should be replaced\n<!-- RADAR:STATS:END -->"
        updated = self._run(
            f"{header}{old_block}{footer}",
            language_rows=[("Python", "python", 150, 0, 0)],
            topic_rows=[("Command Line", "cli", 80, 0, 0)],
            issue_count=3321,
            repo_count=42,
            beginner_count=500,
        )
        self.assertEqual(updated.count("<!-- RADAR:STATS:START -->"), 1)
        self.assertEqual(updated.count("<!-- RADAR:STATS:END -->"), 1)
        self.assertTrue(updated.startswith(header))
        self.assertTrue(updated.endswith(footer))
        expected_block = (
            "<!-- RADAR:STATS:START -->\n"
            "**500** free beginner issues in **21** projects. Counting help wanted too, **3,321** open, unclaimed "
            "issues in **42** projects. Checked 11 Oct 2026, 12:00 UTC.\n\n"
            "**All open issues by language (beginner and help wanted):** "
            "[Python](issues/by-language/python.md) (150) · "
            "[all languages](issues/README.md#by-language)\n\n"
            "**By topic:** [Command Line](issues/by-topic/cli.md) (80)\n"
            "<!-- RADAR:STATS:END -->"
        )
        self.assertEqual(updated, f"{header}{expected_block}{footer}")

    def test_scope_block_carries_the_picture_and_the_headline(self):
        updated = self._run(
            "# Radar\n\n<!-- RADAR:SCOPE:START -->\nold\n<!-- RADAR:SCOPE:END -->\n\nRest.\n",
            issue_count=3321,
            repo_count=42,
            beginner_count=500,
        )
        self.assertTrue(updated.startswith("# Radar\n\n<!-- RADAR:SCOPE:START -->\n<a href="))
        self.assertIn('<source media="(prefers-color-scheme: dark)" srcset="site/scope-dark.svg">', updated)
        self.assertIn(
            '<img src="site/scope.svg" width="880" alt="The Radar scope: one dot for each of the 500 free', updated
        )
        self.assertIn("**500** free beginner issues in **21** projects · checked 11 Oct 2026, 12:00 UTC\n", updated)
        self.assertTrue(updated.endswith("<!-- RADAR:SCOPE:END -->\n\nRest.\n"))
        self.assertNotIn("old", updated)

    def test_language_list_capped_at_twelve(self):
        rows = [(f"Lang-{i:02d}", f"lang-{i:02d}", 100 - i, 0, 0) for i in range(15)]
        updated = self._run(
            "<!-- RADAR:STATS:START -->\n<!-- RADAR:STATS:END -->",
            language_rows=rows,
            topic_rows=[("Topic-One", "topic-one", 10, 0, 0)],
        )
        for i in range(12):
            self.assertIn(f"[Lang-{i:02d}](", updated)
        for i in range(12, 15):
            self.assertNotIn(f"[Lang-{i:02d}](", updated)
        self.assertIn("[all languages](issues/README.md#by-language)", updated)

    def test_topics_list_includes_all_entries(self):
        rows = [(f"Topic-{i:02d}", f"topic-{i:02d}", 50 - i, 0, 0) for i in range(15)]
        updated = self._run(
            "<!-- RADAR:STATS:START -->\n<!-- RADAR:STATS:END -->",
            topic_rows=rows,
        )
        for i in range(15):
            self.assertIn(f"[Topic-{i:02d}](", updated)

    def test_missing_readme_is_no_op(self):
        self.assertIsNone(self._run(readme_text=None))
        self.assertFalse(self.last_readme_exists)
        self.assertEqual(self.last_dir_contents, [])

    def test_readme_without_markers_is_left_unchanged(self):
        text = "# Open Source Radar\n\nNo stats block here.\n"
        self.assertEqual(self._run(text, language_rows=[("Python", "python", 1, 0, 0)]), text)

    def test_names_with_backslash_do_not_fail_regex_replacement(self):
        updated = self._run(
            "<!-- RADAR:STATS:START -->\n<!-- RADAR:STATS:END -->",
            language_rows=[(r"C\Sharp", "csharp", 10, 0, 0)],
            topic_rows=[(r"Back\slash", "backslash", 5, 0, 0)],
        )
        self.assertIn(r"[C\Sharp](issues/by-language/csharp.md) (10)", updated)
        self.assertIn(r"[Back\slash](issues/by-topic/backslash.md) (5)", updated)


class ContributingPathsInSyncTests(unittest.TestCase):
    def test_site_allowlist_matches_pipeline(self):
        app = (Path(__file__).resolve().parent.parent / "site" / "assets" / "app.js").read_text(encoding="utf-8")
        block = re.search(r"CONTRIBUTING_PATHS = new Set\(\[(.*?)\]\)", app, re.DOTALL)
        self.assertIsNotNone(block)
        self.assertEqual(re.findall(r'"([^"]+)"', block.group(1)), radar.CONTRIBUTING_FILES)


class HelperTests(unittest.TestCase):
    def test_iso_to_datetime_parses_z_suffix_as_utc(self):
        parsed = radar.iso_to_datetime("2026-10-12T08:30:00Z")
        self.assertEqual(parsed, dt.datetime(2026, 10, 12, 8, 30, tzinfo=dt.UTC))
        self.assertEqual(parsed.utcoffset(), dt.timedelta(0))

    def test_iso_to_datetime_keeps_non_utc_offset(self):
        parsed = radar.iso_to_datetime("2026-10-12T10:30:00+02:00")
        self.assertEqual(parsed.utcoffset(), dt.timedelta(hours=2))
        self.assertEqual(parsed.astimezone(dt.UTC), dt.datetime(2026, 10, 12, 8, 30, tzinfo=dt.UTC))

    def test_iso_to_datetime_accepts_explicit_zero_offset(self):
        parsed = radar.iso_to_datetime("2026-10-12T08:30:00+00:00")
        self.assertEqual(parsed, dt.datetime(2026, 10, 12, 8, 30, tzinfo=dt.UTC))
        self.assertEqual(parsed.utcoffset(), dt.timedelta(0))

    def test_gql_string_wraps_plain_value_in_quotes(self):
        self.assertEqual(radar.gql_string("owner"), '"owner"')
        self.assertEqual(radar.gql_string("good first issue"), '"good first issue"')

    def test_gql_string_escapes_quotes_backslashes_and_newlines(self):
        cases = [
            ('own"er', '"own\\"er"'),
            ("a\\b", '"a\\\\b"'),
            ("line1\nline2", '"line1\\nline2"'),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(radar.gql_string(raw), expected)
                self.assertEqual(json.loads(expected), raw)

    def test_gql_string_escapes_non_ascii_as_unicode_escapes(self):
        # json.dumps defaults to ensure_ascii=True, so labels with emoji must survive the trip
        # as \uXXXX escapes rather than raw characters.
        literal = radar.gql_string("good first issue 🙌")
        self.assertEqual(literal, '"good first issue \\ud83d\\ude4c"')
        self.assertNotIn("🙌", literal)
        self.assertIn("\\u", literal)
        self.assertEqual(json.loads(literal), "good first issue 🙌")

    def test_build_repo_query_escapes_names_and_labels(self):
        # gql_string is only useful if the query builder actually uses it everywhere.
        query = radar.build_repo_query(['own/re"po'], ['say "hi"', "line\nbreak"], 5)
        self.assertIn('repository(owner: "own", name: "re\\"po")', query)
        self.assertIn('labels: ["say \\"hi\\"","line\\nbreak"]', query)
        self.assertNotIn("line\nbreak", query)

    def test_last_commit_date_extracts_iso_date_from_default_branch(self):
        repo = {"defaultBranchRef": {"target": {"committedDate": "2026-10-12T08:30:00Z"}}}
        self.assertEqual(radar.last_commit_date(repo), "2026-10-12")

    def test_last_commit_date_returns_none_when_missing_or_empty(self):
        cases = [
            {},
            {"defaultBranchRef": None},
            {"defaultBranchRef": {}},
            {"defaultBranchRef": {"target": None}},
            {"defaultBranchRef": {"target": {}}},
            {"defaultBranchRef": {"target": {"committedDate": None}}},
            {"defaultBranchRef": {"target": {"committedDate": ""}}},
        ]
        for repo in cases:
            with self.subTest(repo=repo):
                self.assertIsNone(radar.last_commit_date(repo))

    def test_build_repo_query_asks_for_the_last_commit_date(self):
        # Without this field last_commit_date() quietly returns None for every repository.
        query = radar.build_repo_query(["owner/repo"], ["good first issue"], 5)
        self.assertRegex(query, r"defaultBranchRef\s*{\s*target\s*{\s*\.\.\. on Commit\s*{\s*committedDate\b")

    def test_select_languages_matches_config_names_ignoring_case(self):
        languages = {"Python": "python", "C++": "cpp", "Go": "go"}
        selected, unknown = radar.select_languages(languages, "python,CPP")
        self.assertEqual(selected, {"Python": "python", "C++": "cpp"})
        self.assertEqual(unknown, [])

    def test_select_languages_matches_slugs_ignoring_case(self):
        languages = {"C#": "csharp", "R": "r"}
        selected, unknown = radar.select_languages(languages, "CSHARP,r")
        self.assertEqual(selected, {"C#": "csharp", "R": "r"})
        self.assertEqual(unknown, [])

    def test_select_languages_reports_unknown_entries_and_skips_blanks(self):
        languages = {"Python": "python"}
        selected, unknown = radar.select_languages(languages, " python , , brainfuck ")
        self.assertEqual(selected, {"Python": "python"})
        self.assertEqual(unknown, ["brainfuck"])

    def test_select_languages_keeps_config_order(self):
        languages = {"Python": "python", "Go": "go", "Rust": "rust"}
        selected, _ = radar.select_languages(languages, "rust,python")
        self.assertEqual(list(selected), ["Python", "Rust"])

    def test_month_label_rejects_invalid_month(self):
        for month in ("2026-13", "2026-00"):
            with self.subTest(month=month), self.assertRaises(ValueError):
                radar.month_label(month)

    def test_archive_skips_invalid_snapshot_entries(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            archive = Path(tmp) / radar.STATS_ARCHIVE_DIR
            archive.mkdir(parents=True)
            for name in ("2026-11.json", "2026-13.json", "2026-00.json", "0000-01.json"):
                (archive / name).write_text("{}", encoding="utf-8")
            (archive / "2026-12.json").mkdir()
            self.assertEqual(radar.stats_archive_months(), ["2026-11"])


class LanguageCliValidationTests(unittest.TestCase):
    def test_unknown_languages_fail_before_pipeline_stages(self):
        for command in ("discover", "fetch", "render", "all"):
            for selection in ("Pyhton", "Python,Pyhton"):
                with self.subTest(command=command, selection=selection):
                    config = {"languages": {"Python": "python", "C++": "cpp"}}
                    with (
                        patch.object(radar, "load_config", return_value=config),
                        patch.object(radar, "GitHub") as github,
                        patch.object(radar, "discover") as discover,
                        patch.object(radar, "fetch") as fetch,
                        patch.object(radar, "render") as render,
                        patch("sys.stderr", new_callable=io.StringIO) as stderr,
                    ):
                        with self.assertRaises(SystemExit) as raised:
                            radar.main([command, "--languages", selection])
                        self.assertEqual(raised.exception.code, 2)
                        self.assertIn("Pyhton", stderr.getvalue())
                        self.assertIn("Python, C++", stderr.getvalue())
                        github.assert_not_called()
                        discover.assert_not_called()
                        fetch.assert_not_called()
                        render.assert_not_called()

    def test_case_insensitive_names_and_slugs_still_render(self):
        config = {"languages": {"Python": "python", "C++": "cpp", "Go": "go"}}
        with (
            patch.object(radar, "load_config", return_value=config),
            patch.object(radar, "render") as render,
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
        ):
            self.assertEqual(radar.main(["render", "--languages", "python,CPP"]), 0)
            self.assertEqual(config["languages"], {"Python": "python", "C++": "cpp"})
            render.assert_called_once_with(config)
            self.assertEqual(stderr.getvalue(), "")


class LanguageQuickstartsInSyncTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_solidity_is_a_tracked_language(self):
        config = radar.load_config()
        self.assertEqual(config["languages"].get("Solidity"), "solidity")

    def _quickstarts(self):
        return sorted(p.name for p in (self.ROOT / "languages").glob("*.md") if p.name != "README.md")

    def test_readme_states_the_number_of_quickstarts(self):
        readme = (self.ROOT / "README.md").read_text(encoding="utf-8")
        match = re.search(r"quickstarts for (\d+) languages", readme)
        self.assertIsNotNone(match, "README.md no longer says 'quickstarts for N languages'")
        self.assertEqual(int(match.group(1)), len(self._quickstarts()))

    def test_every_quickstart_is_linked_from_languages_readme(self):
        index = (self.ROOT / "languages" / "README.md").read_text(encoding="utf-8")
        linked = set(re.findall(r"\]\(([^)#/]+\.md)\)", index))
        self.assertEqual(sorted(set(self._quickstarts()) - linked), [])

    def test_every_quickstart_has_the_expected_structure(self):
        for name in self._quickstarts():
            with self.subTest(quickstart=name):
                text = (self.ROOT / "languages" / name).read_text(encoding="utf-8")
                lines = [line.strip() for line in text.splitlines()]
                first = lines[0]
                last = lines[-1]
                self.assertRegex(
                    first,
                    r"^# .*[Qq]uickstart$",
                    f"{name} should start with a '# <Name> quickstart' heading",
                )
                for section in ("## Setup", "## Common commands", "## Before you push"):
                    # Match whole lines so "### Setup" or prose mentioning it doesn't count.
                    self.assertIn(section, lines, f"{name} is missing a '{section}' section")
                self.assertIn(
                    "Back to [all languages](README.md)",
                    last,
                    f"{name} should end with the 'Back to [all languages](README.md)' footer",
                )


class GuideGlossaryTranslationTests(unittest.TestCase):
    def test_translated_glossaries_define_the_same_terms(self):
        # Terms stay in English in every translation, so the bold first cells should match exactly.
        guide_dir = Path(__file__).resolve().parent.parent / "guide"

        def terms(path):
            # Escaped markdown like in #344 (fixed in #345) matches no rows here, so this catches that too.
            return re.findall(r"^\| \*\*(.+?)\*\* \|", path.read_text(encoding="utf-8"), re.MULTILINE)

        english = terms(guide_dir / "glossary.md")
        self.assertTrue(english)
        for glossary in sorted(guide_dir.glob("*/glossary.md")):
            with self.subTest(glossary=glossary.parent.name):
                self.assertEqual(terms(glossary), english)


def _faq_question_count(text: str) -> int:
    """Count the "### " question headings in a FAQ, skipping fenced code blocks."""
    count = 0
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        elif not in_fence and re.match(r"^###\s", line):
            count += 1
    return count


class GuideFAQTranslationTests(unittest.TestCase):
    """Translated FAQs shouldn't fall behind the English one (#939)."""

    # Translations that are known to be missing answers. The test fails when one catches up,
    # so the set gets trimmed in the same PR that adds the missing answers.
    FAQ_BEHIND = frozenset({"ar", "bn", "es", "hi", "id", "it", "pt-BR", "vi"})

    def test_translated_faqs_do_not_fall_behind_english(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        english = _faq_question_count((guide_dir / "faq.md").read_text(encoding="utf-8"))
        for faq in sorted(guide_dir.glob("*/faq.md")):
            lang = faq.parent.name
            count = _faq_question_count(faq.read_text(encoding="utf-8"))
            with self.subTest(language=lang):
                if lang in self.FAQ_BEHIND:
                    self.assertLess(
                        count,
                        english,
                        f"guide/{lang}/faq.md has caught up ({count} questions). Remove {lang} from FAQ_BEHIND.",
                    )
                else:
                    self.assertGreaterEqual(
                        count,
                        english,
                        f"guide/{lang}/faq.md has {count} questions, English has {english}. Translate the new answers"
                        f" or add {lang} to FAQ_BEHIND.",
                    )

    def test_the_count_skips_headings_inside_code_blocks(self):
        text = "### One?\n\nAnswer.\n\n```markdown\n### Not a question\n```\n\n### Two?\n#### A sub-heading\n"
        self.assertEqual(_faq_question_count(text), 2)


class GuideTranslationLinkTests(unittest.TestCase):
    """Links between chapters should stay in the same language when possible."""

    def test_translated_chapters_prefer_available_translations(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        folders = [d for d in guide_dir.iterdir() if d.is_dir()]
        self.assertTrue(folders, "No guide translations were found.")
        for folder in folders:
            # Every page counts (chapters, README, glossary, FAQ), and so do
            # links with an #anchor: ../07-communication.md#asking-for-help
            # should point at the translated chapter once it exists.
            for chapter in sorted(folder.glob("*.md")):
                with self.subTest(chapter=f"{folder.name}/{chapter.name}"):
                    text = chapter.read_text(encoding="utf-8")
                    for target in re.findall(r"\]\(\.\./([\w-]+\.md)(?:#[^)\s]*)?\)", text):
                        if target == chapter.name:  # Link back to this page's English original.
                            continue
                        self.assertFalse(
                            (folder / target).exists(),
                            f"links to ../{target} but {folder.name}/{target} exists",
                        )


def _github_heading_slug(heading: str) -> str:
    """Convert a Markdown heading into a GitHub anchor slug."""
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading).replace("`", "")
    chars = []
    for ch in plain.strip().lower():
        if ch == " ":
            chars.append("-")
        elif ch in ("-", "_") or unicodedata.category(ch)[0] in ("L", "M", "N"):
            chars.append(ch)
    return "".join(chars)


def _markdown_heading_slugs(path: Path) -> set[str]:
    """Return all GitHub anchor slugs generated for headings in a Markdown file."""
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        # A closing "#" run only counts when space-separated, so "## C#" keeps its "#".
        match = re.match(r"^#{1,6}\s+(.*?)(?:\s+#+)?\s*$", line)
        if not match:
            continue
        base = _github_heading_slug(match.group(1))
        idx = counts.get(base, 0)
        counts[base] = idx + 1
        slugs.add(base if idx == 0 else f"{base}-{idx}")
    return slugs


class GuideAnchorLinkTests(unittest.TestCase):
    """Every #anchor in guide links must match a real heading in the target file (#938)."""

    def test_github_slug_supports_ascii_and_unicode(self):
        self.assertEqual(_github_heading_slug("1. Fork and clone"), "1-fork-and-clone")
        self.assertEqual(_github_heading_slug("Claiming an issue?"), "claiming-an-issue")
        self.assertEqual(_github_heading_slug("هل يعمل عليها أحد بالفعل؟"), "هل-يعمل-عليها-أحد-بالفعل")
        self.assertEqual(_github_heading_slug("क्या आप इसे पूरा कर सकते हैं?"), "क्या-आप-इसे-पूरा-कर-सकते-हैं")

    def test_heading_slugs_keep_trailing_hash_and_number_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "page.md"
            page.write_text("## C#\n\n## Setup ##\n\n## Setup\n\n```\n## Not a heading\n```\n", encoding="utf-8")
            self.assertEqual(_markdown_heading_slugs(page), {"c", "setup", "setup-1"})

    def test_guide_anchor_links_match_target_headings(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        pages = sorted(guide_dir.rglob("*.md"))
        self.assertTrue(pages, "No guide Markdown files were found.")
        heading_cache: dict[Path, set[str]] = {}
        checked = 0
        for page in pages:
            lines = []
            in_fence = False
            for line in page.read_text(encoding="utf-8").splitlines():
                if line.lstrip().startswith(("```", "~~~")):
                    in_fence = not in_fence
                    continue
                if not in_fence:
                    lines.append(line)
            body = "\n".join(lines)
            for target, fragment in re.findall(r"\]\((?!https?://|mailto:)([^)#\s]*)#([^)\s]+)\)", body):
                checked += 1
                dest = (page.parent / target).resolve() if target else page.resolve()
                with self.subTest(source=str(page.relative_to(guide_dir)), target=target, anchor=fragment):
                    self.assertTrue(dest.exists(), f"anchor link target {target!r} does not exist")
                    if dest not in heading_cache:
                        heading_cache[dest] = _markdown_heading_slugs(dest)
                    self.assertIn(
                        unquote(fragment),
                        heading_cache[dest],
                        f"#{fragment} not found in {dest.name}",
                    )
        self.assertGreater(checked, 0, "Expected at least one #anchor link in guide/")


class SiteStylesheetTests(unittest.TestCase):
    """The site stylesheet only uses CSS variables it defines (#316 fixed a stray --line)."""

    def test_every_css_variable_used_is_defined(self):
        css = (Path(__file__).resolve().parent.parent / "site" / "assets" / "style.css").read_text(encoding="utf-8")
        used = set(re.findall(r"var\((--[\w-]+)", css))
        defined = set(re.findall(r"(--[\w-]+)\s*:", css))
        # Set per element in style="" by the page renderers: the timeline's bar start, end and layer,
        # its today line (scripts/pages/timeline.py) and a language's colour dot (scripts/pages/home.py).
        defined |= {"--s", "--e", "--z", "--t", "--today", "--dot"}
        self.assertEqual(sorted(used - defined), [])


class StartHereLiveRegionTests(unittest.TestCase):
    """The start-here empty message sits inside the live region, so screen readers hear it."""

    def test_start_empty_is_announced(self):
        html = (Path(__file__).resolve().parent.parent / "site" / "issues" / "index.html").read_text(encoding="utf-8")
        block = re.search(r'<div class="start-picks"([^>]*)>(.*?)</div>', html, re.S)
        self.assertIsNotNone(block)
        self.assertIn('aria-live="polite"', block.group(1))
        self.assertIn('id="start-list"', block.group(2))
        self.assertIn('id="start-empty"', block.group(2))
        self.assertNotIn("aria-live", block.group(2))


class GuideChapterNavigationTests(unittest.TestCase):
    """Tests that every numbered guide chapter ends with a valid navigation link."""

    def test_every_chapter_ends_with_navigation_link(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        chapters = sorted(guide_dir.glob("[0-9][0-9]-*.md"))

        self.assertTrue(chapters, "No numbered guide chapters were found.")

        for chapter in chapters:
            with self.subTest(chapter=chapter.name):
                lines = chapter.read_text(encoding="utf-8").splitlines()
                non_empty_lines = [line.strip() for line in lines if line.strip()]

                self.assertTrue(
                    non_empty_lines,
                    f"{chapter.name} is empty.",
                )

                last_line = non_empty_lines[-1]

                # Only the final chapter may end with the index link; every other one needs Next.
                expected_start = "Back to the [guide index]" if chapter == chapters[-1] else "Next: ["
                self.assertTrue(
                    last_line.startswith(expected_start),
                    f"{chapter.name} should end with a line starting {expected_start!r}.",
                )

                if last_line.startswith("Next: ["):
                    match = re.search(r"\]\(([^)]+)\)", last_line)

                    self.assertIsNotNone(
                        match,
                        f"{chapter.name} has a malformed Next link.",
                    )

                    target = match.group(1)
                    target_path = (chapter.parent / target).resolve()

                    chapter_number = int(chapter.name[:2])
                    expected_next = f"{chapter_number + 1:02d}-"

                    self.assertTrue(target_path.exists(), f"{chapter.name} links to missing {target}.")
                    self.assertTrue(
                        target_path.name.startswith(expected_next),
                        f"{chapter.name} should link to chapter {chapter_number + 1:02d}, but links to {target}.",
                    )

    def test_translated_pages_are_listed_in_their_language_readme(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        # A translated page only helps readers if the language index links to it,
        # not to the English original.
        for readme in sorted(guide_dir.glob("*/README.md")):
            index = readme.read_text(encoding="utf-8")
            lang = readme.parent.name
            for page in sorted(readme.parent.glob("*.md")):
                if page.name == "README.md":
                    continue
                with self.subTest(page=f"{lang}/{page.name}"):
                    self.assertIn(
                        f"]({page.name})",
                        index,
                        f"\n\nguide/{lang}/{page.name} is translated but guide/{lang}/README.md doesn't link to it. "
                        f"Point its row in the table at ]({page.name}) (no ../) so readers find it.\n",
                    )

    def test_translated_chapters_link_to_the_next_chapter_number(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        # The nav line of a translated chapter should point at chapter N+1 (local or ../ English),
        # and the last chapter should only go back to the index.
        last = max(int(p.name[:2]) for p in guide_dir.glob("[0-9][0-9]-*.md"))
        for chapter in sorted(guide_dir.glob("*/[0-9][0-9]-*.md")):
            lines = [line for line in chapter.read_text(encoding="utf-8").splitlines() if line.strip()]
            number = int(chapter.name[:2])
            targets = [int(t) for t in re.findall(r"\]\((?:\.\./)?([0-9][0-9])-[\w-]+\.md\)", lines[-1])]
            with self.subTest(chapter=f"{chapter.parent.name}/{chapter.name}"):
                if number == last:
                    self.assertTrue(all(t < number for t in targets), "the last chapter has no next link")
                else:
                    self.assertIn(number + 1, targets, f"the last line should link to chapter {number + 1:02d}")

    def test_translated_links_have_no_stale_english_marker(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        # Once a page is translated, its link drops the ../ and the "(English)" note with it.
        for page in sorted(guide_dir.glob("*/*.md")):
            text = page.read_text(encoding="utf-8")
            for target, note in re.findall(r"\]\((?!\.\./|https?:)([^)#\s]+\.md)\) \(([^)]*)\)", text):
                with self.subTest(page=f"{page.parent.name}/{page.name}", target=target):
                    self.fail(f"{target} is translated, drop the ({note}) after its link")

    def test_translated_chapters_link_their_own_index(self):
        guide_dir = Path(__file__).resolve().parent.parent / "guide"
        # A translated chapter's "back to the index" line should stay in its language
        # and point at issues/README.md, not the English guide or the repo root.
        wrong = {(guide_dir / "README.md").resolve(), (guide_dir.parent / "README.md").resolve()}
        for chapter in sorted(guide_dir.glob("*/[0-9][0-9]-*.md")):
            text = chapter.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)#\s]*README\.md)\)", text):
                with self.subTest(chapter=f"{chapter.parent.name}/{chapter.name}", target=target):
                    resolved = (chapter.parent / target).resolve()
                    self.assertNotIn(resolved, wrong, msg=index_link_hint(chapter, target, guide_dir))

    def test_index_link_hint_tells_contributor_the_fix(self):
        guide_dir = Path("/repo/guide")
        hint = index_link_hint(guide_dir / "bn" / "09-keep-going.md", "../README.md", guide_dir)
        self.assertIn("guide/bn/09-keep-going.md", hint)
        self.assertIn("](../README.md)", hint)
        self.assertIn("English guide index", hint)
        self.assertIn("](README.md)", hint)
        root_hint = index_link_hint(guide_dir / "bn" / "09-keep-going.md", "../../README.md", guide_dir)
        self.assertIn("repo root README", root_hint)


def index_link_hint(chapter, target, guide_dir):
    """Explain a wrong index link in a translated chapter in contributor-friendly words."""
    lang = chapter.parent.name
    english_index = (guide_dir / "README.md").resolve()
    where = "English guide index" if (chapter.parent / target).resolve() == english_index else "repo root README"
    return (
        f"\n\nguide/{lang}/{chapter.name} links to ]({target}), which is the {where}. "
        f"Translated chapters should point back to their own language's index, guide/{lang}/README.md. "
        f"Change the link to ](README.md) and this check will pass.\n"
    )


class FeedControlCharTests(unittest.TestCase):
    def test_control_chars_in_title_and_labels_keep_feed_parseable(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                repositories = {"owner/repo": {"language": "Python", "stars": 10, "buckets": []}}
                issues = [
                    {
                        "repo": "owner/repo",
                        "level": "beginner",
                        "title": "Fix\x0b tab\tand \x1bescape",
                        "url": "https://github.com/owner/repo/issues/1",
                        "created": "2026-11-20",
                        "labels": ["good\x08 first issue"],
                    }
                ]
                radar.render_language_feeds(
                    {"Python": "python"}, repositories, issues, "2026-11-29T12:00:00+00:00", {"topics": {}}
                )
                root = ET.parse(Path(tmp) / "site" / "feeds" / "python.xml").getroot()
                item = root.find("./channel/item")
                self.assertEqual(item.findtext("title"), "Fix tab and escape")
                self.assertEqual(item.findtext("category"), "good first issue")
            finally:
                radar.ROOT = original_root


class TopicRssFeedTests(unittest.TestCase):
    def test_topic_feed_urls_and_items(self):
        fake_issue = {
            "title": "Fix something",
            "url": "https://github.com/owner/repo/issues/42",
            "repo": "owner/repo",
            "created": "2026-10-01T12:00:00+00:00",
            "labels": ["good first issue"],
        }
        fake_repos = {
            "owner/repo": {"stars": 120},
        }
        tree = radar._build_rss_tree(
            title="DevOps",
            slug="devops",
            items=[fake_issue],
            repositories=fake_repos,
            generated_at="2026-10-02T00:00:00+00:00",
            feed_url_prefix="topics/",
            page_url_segment="by-topic",
        )
        channel = tree.find("channel")
        self.assertIsNotNone(channel)

        atom_link = channel.find(f"{{{radar.ATOM_NAMESPACE}}}link")
        self.assertIsNotNone(atom_link)
        self.assertTrue(atom_link.attrib["href"].endswith("feeds/topics/devops.xml"))
        self.assertEqual(atom_link.attrib.get("rel"), "self")

        channel_link = channel.find("link")
        self.assertIsNotNone(channel_link)
        self.assertEqual(
            channel_link.text,
            "https://github.com/TanbirRamim/open-source-radar/blob/main/issues/by-topic/devops.md",
        )

        item = channel.find("item")
        self.assertIsNotNone(item)
        self.assertEqual(item.find("title").text, "Fix something")
        self.assertEqual(item.find("link").text, "https://github.com/owner/repo/issues/42")

    def test_rss_feed_drops_leading_emoji_shortcodes(self):
        fake_issues = [
            {
                "title": ":memo: Fix docs",
                "url": "https://github.com/owner/repo/issues/1",
                "repo": "owner/repo",
                "created": "2026-10-01T12:00:00+00:00",
                "labels": ["good first issue"],
            },
            {
                "title": ":bug:",
                "url": "https://github.com/owner/repo/issues/2",
                "repo": "owner/repo",
                "created": "2026-10-01T11:00:00+00:00",
                "labels": ["good first issue"],
            },
        ]
        fake_repos = {"owner/repo": {"stars": 120}}
        tree = radar._build_rss_tree(
            title="Python",
            slug="python",
            items=fake_issues,
            repositories=fake_repos,
            generated_at="2026-10-02T00:00:00+00:00",
            feed_url_prefix="",
            page_url_segment="by-language",
        )
        titles = [item.find("title").text for item in tree.findall("./channel/item")]
        self.assertEqual(titles, ["Fix docs", ":bug:"])

    def test_rss_title_control_char_between_words_becomes_a_space(self):
        issue = {
            "title": ":memo: Fix\x0bdocs",
            "url": "https://github.com/owner/repo/issues/3",
            "repo": "owner/repo",
            "created": "2026-10-01T12:00:00+00:00",
            "labels": [],
        }
        tree = radar._build_rss_tree(
            title="Python",
            slug="python",
            items=[issue],
            repositories={"owner/repo": {"stars": 1}},
            generated_at="2026-10-02T00:00:00+00:00",
            feed_url_prefix="",
            page_url_segment="by-language",
        )
        self.assertEqual(tree.find("./channel/item/title").text, "Fix docs")

    def test_language_feed_has_no_topics_prefix(self):
        tree = radar._build_rss_tree(
            title="Python",
            slug="python",
            items=[],
            repositories={},
            generated_at="2026-10-02T00:00:00+00:00",
            feed_url_prefix="",
            page_url_segment="by-language",
        )
        channel = tree.find("channel")
        href = channel.find(f"{{{radar.ATOM_NAMESPACE}}}link").attrib["href"]
        self.assertTrue(href.endswith("/feeds/python.xml"))
        self.assertNotIn("topics/", href)
        self.assertIn("/by-language/python.md", channel.find("link").text)


class DigestPageTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest.mock import patch

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(radar, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_week(self, date, title):
        import json

        folder = self.root / "data" / "digests"
        folder.mkdir(parents=True, exist_ok=True)

        payload = {
            "date": date,
            "issues": [
                {
                    "repo": "example/project",
                    "number": 42,
                    "title": title,
                    "url": "https://github.com/example/project/issues/42",
                    "language": "Python",
                    "labels": ["good first issue"],
                }
            ],
        }

        (folder / f"{date}.json").write_text(json.dumps(payload), encoding="utf-8")

    def render_digest(self):
        import xml.etree.ElementTree as ET

        radar.render_digest("2026-12-26T12:00:00Z")

        page = (self.root / "site" / "digest" / "index.html").read_text(encoding="utf-8")

        feed = ET.parse(self.root / "site" / "feeds" / "digest.xml")

        return page, feed

    def test_empty_digest(self):
        page, feed = self.render_digest()

        self.assertIn("No weekly digests yet", page)
        # English only. Without the attribute i18n.js would set lang="de" on it for a German visitor.
        self.assertIn('<html lang="en" data-i18n-fragments>', page)
        self.assertEqual(feed.findall("./channel/item"), [])

    def test_single_week(self):
        self.write_week("2026-12-21", "Fix documentation")
        page, feed = self.render_digest()

        self.assertIn("Fix documentation", page)
        self.assertIn("example/project", page)
        self.assertIn("Python", page)
        self.assertIn("good first issue", page)
        self.assertEqual(len(feed.findall("./channel/item")), 1)

    def test_multiple_weeks_newest_first(self):
        self.write_week("2026-12-07", "Older issue")
        self.write_week("2026-12-21", "Newest issue")
        self.write_week("2026-12-14", "Middle issue")

        page, feed = self.render_digest()

        self.assertLess(page.index("Newest issue"), page.index("Middle issue"))
        self.assertLess(page.index("Middle issue"), page.index("Older issue"))

        titles = [item.findtext("title") for item in feed.findall("./channel/item")]

        self.assertEqual(
            titles,
            [
                "Beginner issues for the week of 2026-12-21",
                "Beginner issues for the week of 2026-12-14",
                "Beginner issues for the week of 2026-12-07",
            ],
        )

    def test_empty_digest_stays_out_of_search(self):
        page, _feed = self.render_digest()
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertNotIn("application/ld+json", page)

    def test_digest_with_weeks_is_indexed_and_joined_to_the_site(self):
        import json

        self.write_week("2026-12-21", "Fix documentation")
        page, _feed = self.render_digest()
        self.assertNotIn("noindex", page)
        raw = page.split('<script type="application/ld+json">')[1].split("</script>")[0]
        graph = json.loads(raw)["@graph"]
        node = next(item for item in graph if item.get("@type") == "CollectionPage")
        self.assertEqual(node["url"], radar.SITE_URL + "digest/")
        self.assertEqual(node["dateModified"], "2026-12-21")
        self.assertEqual(node["isPartOf"], {"@id": radar.page_common.WEBSITE["@id"]})

    def test_load_digests_is_newest_first(self):
        self.write_week("2026-12-07", "Older")
        self.write_week("2026-12-21", "Newer")
        self.assertEqual([date for date, _issues in radar.load_digests()], ["2026-12-21", "2026-12-07"])

    def test_html_escaping(self):
        self.write_week("2026-12-21", "<b>Fix & improve</b>")
        page, _feed = self.render_digest()

        self.assertIn("&lt;b&gt;Fix &amp; improve&lt;/b&gt;", page)
        self.assertNotIn("<b>Fix & improve</b>", page)


if __name__ == "__main__":
    unittest.main()


class SitemapTests(unittest.TestCase):
    def test_lists_only_written_kind_pages_in_sitemap_and_llms(self):
        repositories = {"a/b": {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "kind": kind,
                "created": "2026-11-07",
                "title": f"{kind} task {number}",
                "url": f"https://github.com/a/b/issues/{kind}-{number}",
            }
            for kind, count in (("docs", 6), ("design", 4))
            for number in range(count)
        ]
        generated = "2026-11-08T10:00:00Z"
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            kinds = radar.render_kind_pages(repositories, issues, generated)
            radar.render_sitemap([], generated, kind_slugs=kinds)
            root = ET.parse(Path(tmp) / "site" / "sitemap.xml").getroot()
            locs = [el.text for el in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
            radar.render_llms_txt({}, {}, radar.headline_numbers(repositories, issues, generated), kind_pages=kinds)
            for name in ("llms.txt", "llms-full.txt"):
                text = (Path(tmp) / "site" / name).read_text(encoding="utf-8")
                self.assertIn("## Beginner issues by kind of work", text)
                self.assertIn(f"- [Documentation]({radar.SITE_URL}beginner/docs/): 6 beginner issues", text)
                self.assertNotIn(f"{radar.SITE_URL}beginner/design/", text)
        self.assertIn(radar.SITE_URL + "beginner/", locs)
        self.assertIn(radar.SITE_URL + "beginner/docs/", locs)
        self.assertNotIn(radar.SITE_URL + "beginner/design/", locs)

    def test_lists_home_feeds_and_language_searches(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap(["C++", "Python"], "2026-11-06T10:00:00Z")
            root = ET.parse(Path(tmp) / "site" / "sitemap.xml").getroot()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("s:url/s:loc", ns)]
        self.assertEqual(
            locs,
            [
                radar.SITE_URL,
                radar.SITE_URL + "issues/",
                radar.SITE_URL + "first-pr/",
                radar.SITE_URL + "for-you/",
                radar.SITE_URL + "badge/",
                radar.SITE_URL + "feeds/",
                radar.SITE_URL + "adopt/",
                radar.SITE_URL + "issues/?language=C%2B%2B&level=beginner",
                radar.SITE_URL + "issues/?language=Python&level=beginner",
            ],
        )
        self.assertEqual({el.text for el in root.findall("s:url/s:lastmod", ns)}, {"2026-11-06"})

    def test_lists_adopt_page_in_sitemap_and_llms(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap([], "2026-11-06T10:00:00Z")
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-11-06T10:00:00Z"))
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
            llms = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
            full = (Path(tmp) / "site" / "llms-full.txt").read_text(encoding="utf-8")
        self.assertIn(f"<loc>{radar.SITE_URL}adopt/</loc>", sitemap)
        self.assertIn(
            f"- [Stalled pull requests]({radar.SITE_URL}adopt/): open pull requests from outside contributors that "
            "would close an open issue and that the project answered or marked as waiting for the author, who hasn't "
            "been back for two months or more, grouped by language, with a comment to ask the author first; the same "
            "page lists projects asking for maintainers\n",
            llms,
        )
        self.assertIn(
            f"- [adopt.json]({radar.SITE_URL}data/adopt.json) and "
            f"[maintainer-wanted.json]({radar.SITE_URL}data/maintainer-wanted.json): the stalled pull requests and "
            "the projects asking for maintainers listed on /adopt/, checked about once a week\n",
            llms,
        )
        self.assertIn(f"]({radar.SITE_URL}adopt/)", full)

    def test_lists_the_hub_pages_that_were_built(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap(["Go"], "2026-11-06T10:00:00Z", hub_pages=["events", "stories"])
            root = ET.parse(Path(tmp) / "site" / "sitemap.xml").getroot()
        locs = [el.text for el in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertIn(radar.SITE_URL + "events/", locs)
        self.assertIn(radar.SITE_URL + "stories/", locs)
        self.assertNotIn(radar.SITE_URL + "learn/", locs)

    def test_lists_the_contributor_page_only_once_it_shows_merged_prs(self):
        # Same rule as the footer link (chrome.py): the page goes into the sitemap and llms.txt once its
        # <main> carries data-contributor-ready, which the lookup PR (#966) adds.
        numbers = radar.headline_numbers({}, [], "2026-12-13T08:30:00Z")
        for ready in (False, True):
            with (
                self.subTest(ready=ready),
                tempfile.TemporaryDirectory() as tmp,
                patch.object(radar, "ROOT", Path(tmp)),
            ):
                page = Path(tmp) / "site" / "contributor" / "index.html"
                page.parent.mkdir(parents=True)
                page.write_text(f"<main{' data-contributor-ready' if ready else ''}></main>", encoding="utf-8")
                ready_now = radar.contributor_page_ready()
                radar.render_sitemap([], "2026-11-06T10:00:00Z", contributor=ready_now)
                sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
                radar.render_llms_txt({}, {}, numbers, contributor=ready_now)
                text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
                self.assertEqual(ready_now, ready)
                self.assertEqual(f"<loc>{radar.SITE_URL}contributor/</loc>" in sitemap, ready)
                self.assertEqual(f"- [Open source CV]({radar.SITE_URL}contributor/): " in text, ready)
                # Crawlers read this file: it names the page, not the address of anybody's.
                self.assertNotIn("?u=", text)

    def test_writes_llms_txt_with_pages_and_data_url(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt(
                {"python": "Python", "cpp": "C++"},
                {"web": "Web development"},
                {
                    **radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"),
                    "beginner": 50,
                    "beginner_projects": 12,
                    "issues": 120,
                    "projects": 40,
                },
                language_counts={"python": 42, "cpp": 1},
                topic_counts={"web": 15},
            )
            text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Open Source Radar\n\n> "))
        self.assertIn(
            "50 free beginner issues in 12 projects. Counting help wanted too, 120 open, unclaimed issues in 40 "
            "projects. Checked 13 Dec 2026, 08:30 UTC.",
            text,
        )
        self.assertIn("https://radar.tanbirramim.com/data/issues.json", text)
        self.assertIn("- [C++](https://radar.tanbirramim.com/beginner/cpp/): 1 beginner issue", text)
        self.assertIn("- [Python](https://radar.tanbirramim.com/beginner/python/): 42 beginner issues", text)
        self.assertLess(text.index("[C++]"), text.index("[Python]"))
        self.assertIn(
            "- [Web development](https://radar.tanbirramim.com/beginner/topic/web/): 15 beginner issues",
            text,
        )
        self.assertIn("unclaimed only if nobody is assigned", text)
        self.assertIn("- [Issues for you](https://radar.tanbirramim.com/for-you/): ", text)
        self.assertLess(text.index("first-pr/"), text.index("for-you/"))

    def test_for_you_page_is_a_real_page_with_its_own_title(self):
        # The sitemap and llms.txt point at site/for-you/, so the committed page has to exist
        # and follow the same head conventions as the other hand-written pages.
        page = (Path(__file__).parent.parent / "site" / "for-you" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r"<title[^>]*>[^<]+ \| Open Source Radar</title>")
        self.assertIn('<link rel="canonical" href="https://radar.tanbirramim.com/for-you/">', page)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', page)
        self.assertNotIn("fonts.googleapis.com", page)  # fonts are self-hosted

    def test_beginner_page_counts_skip_help_wanted_and_unknown_repos(self):
        repositories = {"a/b": {"language": "Go", "buckets": ["web"]}, "c/d": {"language": "Rust", "buckets": []}}
        issues = [
            {"repo": "a/b", "level": "beginner"},
            {"repo": "a/b", "level": "beginner"},
            {"repo": "a/b", "level": "help-wanted"},
            {"repo": "c/d", "level": "beginner"},
            {"repo": "gone/repo", "level": "beginner"},
        ]
        languages, topics = radar.beginner_page_counts(
            {"go": "Go", "rust": "Rust"}, {"web": "Web development"}, repositories, issues
        )
        self.assertEqual(languages, {"go": 2, "rust": 1})
        self.assertEqual(topics, {"web": 2})

    def test_llms_txt_counts_match_the_beginner_hub(self):
        repositories = {"a/b": {"language": "Go", "buckets": ["web"]}}
        issues = [{"repo": "a/b", "level": "beginner"}] * 3 + [{"repo": "a/b", "level": "help-wanted"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub({"go": "Go"}, {"web": "Web"}, repositories, issues, "2026-12-13T08:30:00Z")
            languages, topics = radar.beginner_page_counts({"go": "Go"}, {"web": "Web"}, repositories, issues)
            radar.render_llms_txt(
                {"go": "Go"},
                {"web": "Web"},
                radar.headline_numbers(repositories, issues, "2026-12-13T08:30:00Z"),
                language_counts=languages,
                topic_counts=topics,
            )
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
            text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertIn('Go <span class="muted">3 issues</span>', hub)
        self.assertIn("beginner/go/): 3 beginner issues", text)
        self.assertIn("beginner/topic/web/): 3 beginner issues", text)

    def test_llms_txt_skips_empty_page_sections(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"))
            text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertNotIn("## Beginner issues by", text)

    def test_llms_txt_says_who_radar_is_for_and_answers_common_questions(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt(
                {}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"), programs=True, welcoming=True
            )
            text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        who = text[text.index("## Who it's for") : text.index("## Questions people ask")]
        for audience in (
            "New to open source",
            "A few merged pull requests",
            "Looking for a program",
            "Not only code",
            "Maintainers",
            "Teachers and clubs",
        ):
            self.assertIn(f"- {audience}: ", who)
        for page in ("first-pr/", "for-you/", "programs/", "welcoming/", "badge/", "issues/?signal=docs"):
            self.assertIn(f"]({radar.SITE_URL}{page})", text)
        questions = text[text.index("## Questions people ask") : text.index("## Main pages")]
        self.assertIn("GSoC and Outreachy deadlines?", questions)
        self.assertIn("first pull request merged. What next?", questions)
        self.assertIn(f"]({radar.SITE_URL}adopt/) whose author hasn't come back after the project answered", questions)
        self.assertIn("without writing code?", questions)
        # Both sections come before the page list, so pages added to "Main pages" don't touch them.
        self.assertLess(text.index("## Who it's for"), text.index("## Main pages"))
        self.assertIn("GSoC and Outreachy deadlines?", questions)
        self.assertIn("merge newcomers' pull requests fast?", questions)
        self.assertIn("welcomeness score", who)

    def test_llms_txt_only_links_programs_and_welcoming_when_those_pages_exist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"))
            neither = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"), programs=True)
            programs_only = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"), welcoming=True)
            welcoming_only = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertNotIn("programs", neither)
        self.assertNotIn("deadlines", neither)
        self.assertNotIn(f"{radar.SITE_URL}welcoming/", neither)
        self.assertNotIn("welcomeness", neither)
        self.assertIn("- Maintainers: a [README badge]", neither)
        self.assertIn(f"]({radar.SITE_URL}programs/)", programs_only)
        self.assertNotIn(f"{radar.SITE_URL}welcoming/", programs_only)
        self.assertIn(f"]({radar.SITE_URL}welcoming/)", welcoming_only)
        self.assertNotIn("programs", welcoming_only)

    def test_llms_txt_states_the_discovery_rules_from_config(self):
        discovery = {"min_stars": 500, "floor_stars": 123, "pushed_within_days": 45}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"), discovery=discovery)
            text = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("at least 123 stars, commits in the last 45 days", text)

    def test_llms_txt_lists_stats_page_only_when_stats_exist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"), stats=True)
            with_stats = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-13T08:30:00Z"))
            without_stats = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertIn(f"- [Stats]({radar.SITE_URL}stats/):", with_stats)
        self.assertIn(f"- [stats.json]({radar.SITE_URL}stats/stats.json):", with_stats)
        self.assertLess(with_stats.index("## Main pages"), with_stats.index("- [Stats]"))
        self.assertLess(with_stats.index("## Data"), with_stats.index("- [stats.json]"))
        self.assertNotIn("stats/", without_stats)

    def test_writes_robots_txt_pointing_at_the_sitemap(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap([], "2026-11-06T10:00:00Z")
            lines = (Path(tmp) / "site" / "robots.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["User-agent: *", "Allow: /"])
        self.assertIn("Sitemap: https://radar.tanbirramim.com/sitemap.xml", lines)


class TopicPageTests(unittest.TestCase):
    def test_sitemap_skips_search_urls_for_languages_with_a_static_page(self):
        slugs = {"C++": "cpp", "Python": "python", "Elm": "elm"}
        self.assertEqual(radar.query_only_languages({"C++", "Python", "Elm"}, slugs, ["cpp", "python"]), ["Elm"])
        self.assertEqual(radar.query_only_languages({"Odd"}, slugs, ["cpp"]), ["Odd"])

    def test_writes_topic_page_with_topic_links_and_sitemap_entry(self):
        import tempfile

        repositories = {"a/b": {"language": "Go", "buckets": ["web"]}, "c/d": {"language": "Go", "buckets": ["ai-ml"]}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-01",
                "title": "Fix form",
                "url": "https://github.com/a/b/issues/1",
            },
            {
                "repo": "c/d",
                "level": "help-wanted",
                "created": "2026-11-02",
                "title": "Hard one",
                "url": "https://github.com/c/d/issues/2",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            slugs = radar.render_topic_pages(
                {"web": "Web", "ai-ml": "AI & ML"}, repositories, issues, "2026-11-08T10:00:00Z"
            )
            page = (Path(tmp) / "site" / "beginner" / "topic" / "web" / "index.html").read_text(encoding="utf-8")
            self.assertFalse((Path(tmp) / "site" / "beginner" / "topic" / "ai-ml").exists())
            radar.render_sitemap([], "2026-11-08T10:00:00Z", (), slugs)
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertEqual(slugs, ["web"])
        self.assertIn("<h1>Beginner Web issues</h1>", page)
        self.assertIn("<title>Web good first issues: 1 unclaimed | Open Source Radar</title>", page)
        self.assertIn('href="https://radar.tanbirramim.com/beginner/topic/web/"', page)
        self.assertIn('href="../../../feeds/topics/web.xml"', page)
        self.assertIn('href="../../../assets/style.css"', page)
        # Relative, so the link works on the custom domain and under a github.io project folder.
        self.assertIn(
            '<a href="../../../issues/?topic=web&amp;level=beginner">Filter these on the issue list</a>', page
        )
        self.assertNotIn("Hard one", page)
        self.assertIn("<loc>https://radar.tanbirramim.com/beginner/topic/web/</loc>", sitemap)


class StatsPageTests(unittest.TestCase):
    def test_stats_page_counts_languages_ages_and_welcoming_projects(self):
        import tempfile

        ext = {"created_in_window": 20, "merged_in_window": 18, "merge_rate": 0.9, "median_time_to_merge_hours": 30.0}
        repositories = {
            "a/b": {"language": "Go", "external_prs": ext},
            "c/d": {"language": "Rust", "external_prs": {**ext, "created_in_window": 3}},
            "e/f": {"language": "Go", "external_prs": {**ext, "merge_rate": 0.5, "median_time_to_merge_hours": 100}},
            "g/h": {"language": "C", "external_prs": {**ext, "merge_rate": 0.1, "median_time_to_merge_hours": 0.2}},
        }
        issues = [
            {"repo": "a/b", "level": "beginner", "created": "2026-11-01", "maintainer_replied": True},
            {"repo": "a/b", "level": "beginner", "created": "2026-01-01"},
            {"repo": "e/f", "level": "beginner", "created": "2026-10-30"},
            {"repo": "c/d", "level": "beginner", "created": "2026-11-07"},
            {"repo": "c/d", "level": "help-wanted", "created": "2020-01-01"},
            {"repo": "g/h", "level": "beginner", "created": "2026-11-08"},
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-11-08T10:00:00Z"))
            page = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
            snapshot = json.loads((Path(tmp) / "site" / "stats" / "stats.json").read_text(encoding="utf-8"))
            radar.render_sitemap([], "2026-11-08T10:00:00Z", stats=True)
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("State of beginner issues, November 2026", page)
        self.assertIn("5 free beginner issues (open, nobody assigned) in 3 languages.", page)
        # The dial's caption does not repeat the total the lede just gave.
        self.assertIn('<p class="scope-sum">One dot for each issue.', page)
        self.assertIn("A maintainer has replied on 20% of them.", page)
        self.assertIn("<tr><td>Go</td><td>3</td><td>9 days</td><td>2</td></tr>", page)
        self.assertLess(page.index(">a/b</a>"), page.index(">e/f</a>"))
        self.assertNotIn(">c/d</a>", page)
        self.assertIn("<td>90% of 20</td><td>30 h</td><td>2</td>", page)
        self.assertIn("<td>4 days</td>", page)
        self.assertIn("<td>under 1 h</td>", page)
        self.assertIn("<loc>https://radar.tanbirramim.com/stats/</loc>", sitemap)
        self.assertIn('<h2 id="languages">', page)
        self.assertIn('href="#welcoming-projects"', page)
        self.assertIn('<time datetime="2026-11-08T10:00:00Z">8 Nov 2026, 10:00 UTC</time>', page)
        self.assertIn('content="5 free beginner issues in 3 languages. Half are older than', page)
        self.assertIn("Most are in Go.", page)
        self.assertEqual(page.count("<table>"), page.count('<div class="table-scroll"><table>'))
        self.assertEqual(page.count("</table></div>"), 2)
        self.assertIn('<link rel="alternate" type="application/json" href="stats.json">', page)
        self.assertEqual(snapshot["beginner_issues"], 5)
        self.assertEqual(snapshot["languages"], 3)
        self.assertEqual(snapshot["maintainer_replied_share"], 0.2)
        self.assertEqual(
            snapshot["by_language"][0], {"language": "Go", "issues": 3, "median_age_days": 9, "opened_last_30_days": 2}
        )
        self.assertEqual([p["repo"] for p in snapshot["welcoming_projects"]], ["a/b", "e/f", "g/h"])

    def test_returns_top_twenty_projects_with_repeat_contributors(self):
        ext = {
            "created_in_window": 100,
            "merge_rate": 0.9,
            "median_time_to_merge_hours": 30.0,
            "outside_authors": 25,
        }
        repositories = {
            f"rank/repo-{i:02}": {
                "language": "Go",
                "external_prs": {**ext, "returning_authors": i},
            }
            for i in range(1, 23)
        }
        repositories.update(
            {
                "below/minimum": {
                    "language": "Rust",
                    "external_prs": {**ext, "returning_authors": 3, "outside_authors": 5, "created_in_window": 9},
                },
                "old/data": {"language": "C", "external_prs": ext},
                "no/regulars": {"language": "Python", "external_prs": {**ext, "returning_authors": 0}},
                "tie/alpha": {
                    "language": None,
                    "external_prs": {**ext, "returning_authors": 22, "median_time_to_merge_hours": 0.5},
                },
                "tie/beta": {
                    "language": "Rust",
                    "external_prs": {**ext, "returning_authors": 22, "median_time_to_merge_hours": 96},
                },
            }
        )
        # The stats can help someone with a few PRs even when a project has no free beginner issue.
        issues = [{"repo": "rank/repo-01", "level": "beginner", "created": "2026-11-01"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-11-08T10:00:00Z"))
            page = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
            snapshot = json.loads((Path(tmp) / "site" / "stats" / "stats.json").read_text(encoding="utf-8"))

        self.assertLess(page.index('id="welcoming-projects"'), page.index('id="returning-projects"'))
        section = page.split('id="returning-projects"', 1)[1].split("</table>", 1)[0]
        self.assertIn('href="#returning-projects"', section)
        self.assertIn("<th>Language</th><th>Returning / outside authors</th><th>Median time to merge</th>", section)
        self.assertEqual(section.count("<tr>"), 21)
        self.assertIn("<td>Go</td><td>22 / 25</td><td>30 h</td>", section)
        self.assertIn("<td>Other</td><td>22 / 25</td><td>under 1 h</td>", section)
        self.assertIn("<td>Rust</td><td>22 / 25</td><td>4 days</td>", section)
        order = [row["repo"] for row in snapshot["returning_projects"]]
        self.assertEqual(order[:3], ["rank/repo-22", "tie/alpha", "tie/beta"])
        self.assertEqual(order[3:], [f"rank/repo-{i:02}" for i in range(21, 4, -1)])
        self.assertNotIn("below/minimum", section)
        self.assertNotIn("old/data", section)
        self.assertNotIn("no/regulars", section)
        self.assertNotIn("rank/repo-04", section)

    def test_returning_projects_break_ties_by_share_then_name(self):
        repositories = {
            name: {
                "language": "Python",
                "external_prs": {
                    "created_in_window": 100,
                    "returning_authors": returning,
                    "outside_authors": outside,
                    "median_time_to_merge_hours": 24.0,
                },
            }
            for name, returning, outside in [
                ("a/lower-share", 14, 31),
                ("z/higher-share", 14, 18),
                ("y/same-share", 14, 18),
                ("m/more-authors", 15, 40),
                ("b/all-returned", 13, 13),
            ]
        }
        self.assertEqual(
            [row["repo"] for row in radar.stats_returning_projects(repositories)],
            ["m/more-authors", "y/same-share", "z/higher-share", "a/lower-share", "b/all-returned"],
        )

    def test_no_page_without_beginner_issues(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertFalse(radar.render_stats_page({}, [], "2026-11-08T10:00:00Z"))
            self.assertFalse((Path(tmp) / "site" / "stats").exists())


class StatsAgeHintTests(unittest.TestCase):
    def test_the_hint_runs_against_the_last_updated_time(self):
        repositories = {"a/b": {"language": "Go", "external_prs": {}}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-01"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, issues, "2026-11-08T10:00:00Z")
            page = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="age-hint"', page)
        first = re.search(r'<main.*?<time datetime="([^"]+)"', page, re.DOTALL)
        self.assertEqual(first.group(1), "2026-11-08T10:00:00Z")

    def test_monthly_snapshots_have_no_hint(self):
        # an archive is "kept as it was"; "(23 days ago)" after its Taken date would only add noise
        repositories = {"a/b": {"language": "Go", "external_prs": {}}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-01"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, issues, "2026-11-08T10:00:00Z")
            self.assertEqual(list(radar.render_stats_archive()), ["2026-11"])
            archive = (Path(tmp) / "site" / "stats" / "2026-11" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Taken <time", archive)
        self.assertNotIn('id="age-hint"', archive)


class StatsArchiveTests(unittest.TestCase):
    def test_month_label_formats_year_boundaries(self):
        for month, expected in (("2026-01", "January 2026"), ("2026-12", "December 2026")):
            with self.subTest(month=month):
                self.assertEqual(radar.month_label(month), expected)

    def test_archives_link_to_existing_previous_and_next_months(self):
        repositories = {"a/b": {"language": "Go", "external_prs": {}}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-10-01"}]
        months = ("2026-10", "2026-11", "2026-12")
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            for month in months:
                radar.render_stats_page(repositories, issues, f"{month}-03T10:00:00Z")
            radar.render_stats_archive()
            pages = {
                month: (Path(tmp) / "site" / "stats" / month / "index.html").read_text(encoding="utf-8")
                for month in months
            }

        self.assertIn('<a href="../2026-11/" rel="next">November 2026 →</a>', pages["2026-10"])
        self.assertNotIn('href="../2026-09/"', pages["2026-10"])
        self.assertIn('<a href="../2026-10/" rel="prev">← October 2026</a>', pages["2026-11"])
        self.assertIn('<a href="../2026-12/" rel="next">December 2026 →</a>', pages["2026-11"])
        self.assertIn('<a href="../2026-11/" rel="prev">← November 2026</a>', pages["2026-12"])
        self.assertNotIn('href="../2027-01/"', pages["2026-12"])

    def test_single_archive_month_has_no_empty_navigation(self):
        repositories = {"a/b": {"language": "Go", "external_prs": {}}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-10-01"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, issues, "2026-10-03T10:00:00Z")
            radar.render_stats_archive()
            page = (Path(tmp) / "site" / "stats" / "2026-10" / "index.html").read_text(encoding="utf-8")

        self.assertNotIn("Monthly archive navigation", page)
        self.assertNotIn('rel="prev"', page)
        self.assertNotIn('rel="next"', page)

    def test_archive_compares_january_with_december_of_the_year_before(self):
        repositories = {"a/b": {"language": "Go"}}
        december = [{"repo": "a/b", "level": "beginner", "created": "2026-12-01"}]
        january = [*december, {"repo": "a/b", "level": "beginner", "created": "2027-01-02"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, december, "2026-12-03T10:00:00Z")
            radar.render_stats_page(repositories, january, "2027-01-03T10:00:00Z")
            months = radar.render_stats_archive()
            page = (Path(tmp) / "site" / "stats" / "2027-01" / "index.html").read_text(encoding="utf-8")
            latest = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(list(months), ["2026-12", "2027-01"])
        self.assertIn("State of beginner issues, January 2027", page)
        self.assertIn("2 free beginner issues (+1 since December 2026)", page)
        self.assertIn('Taken <time datetime="2027-01-03T10:00:00Z">3 Jan 2027, 10:00 UTC</time>.', page)
        self.assertLess(latest.index("2027-01/"), latest.index("2026-12/"))

    def test_month_is_written_once_and_compared_with_the_month_before(self):
        import tempfile

        repositories = {"a/b": {"language": "Go"}}
        october = [{"repo": "a/b", "level": "beginner", "created": "2026-10-01"}]
        november = [*october, {"repo": "a/b", "level": "beginner", "created": "2026-11-02"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, october, "2026-10-03T10:00:00Z")
            radar.render_stats_page(repositories, november, "2026-11-03T10:00:00Z")
            # a later scan in the same month must not replace the archived one
            radar.render_stats_page(repositories, november + october, "2026-11-20T10:00:00Z")
            months = radar.render_stats_archive()
            archived = json.loads((Path(tmp) / "data" / "stats" / "2026-11.json").read_text(encoding="utf-8"))
            page = (Path(tmp) / "site" / "stats" / "2026-11" / "index.html").read_text(encoding="utf-8")
            latest = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
            # month archives are shared too, so each one needs the large card next to its share image
            for month in months:
                month_page = (Path(tmp) / "site" / "stats" / month / "index.html").read_text(encoding="utf-8")
                self.assertIn('property="og:image"', month_page, month)
                self.assertIn('<meta name="twitter:card" content="summary_large_image">', month_page, month)
            radar.render_sitemap([], "2026-11-20T10:00:00Z", stats=True, stats_months=months)
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertEqual(list(months), ["2026-10", "2026-11"])
        self.assertEqual(archived["beginner_issues"], 2)
        self.assertEqual(archived["url"], "https://radar.tanbirramim.com/stats/2026-11/")
        self.assertIn("State of beginner issues, November 2026", page)
        self.assertIn("2 free beginner issues (+1 since October 2026)", page)
        # the stamp is the first scan of the month, not the later one that left the archive alone
        self.assertIn('Taken <time datetime="2026-11-03T10:00:00Z">3 Nov 2026, 10:00 UTC</time>.', page)
        self.assertNotIn("2026-11-20", page)
        self.assertIn('rel="canonical" href="https://radar.tanbirramim.com/stats/2026-11/"', page)
        self.assertIn('<li><a href="2026-11/">November 2026</a></li>', latest)
        self.assertLess(latest.index("2026-11/"), latest.index("2026-10/"))
        self.assertIn("<loc>https://radar.tanbirramim.com/stats/2026-10/</loc>", sitemap)

    def test_sitemap_dates_an_archived_month_from_its_snapshot(self):
        repositories = {"a/b": {"language": "Go"}}
        october = [{"repo": "a/b", "level": "beginner", "created": "2026-10-01"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_stats_page(repositories, october, "2026-10-03T10:00:00Z")
            # A later run in the same month must not move October's date: the first snapshot is kept.
            radar.render_stats_page(repositories, october, "2026-10-25T10:00:00Z")
            radar.render_stats_page(repositories, october, "2026-11-02T23:30:00+00:00")
            months = radar.render_stats_archive()
            radar.render_sitemap([], "2026-11-20T10:00:00Z", stats=True, stats_months=months)
            root = ET.parse(Path(tmp) / "site" / "sitemap.xml").getroot()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        lastmods = {url.find("s:loc", ns).text: url.find("s:lastmod", ns).text for url in root.findall("s:url", ns)}
        # A finished month keeps the day its snapshot was taken, not the day of this run.
        self.assertEqual(lastmods[f"{radar.SITE_URL}stats/2026-10/"], "2026-10-03")
        self.assertEqual(lastmods[f"{radar.SITE_URL}stats/2026-11/"], "2026-11-02")
        self.assertEqual(months, {"2026-10": "2026-10-03", "2026-11": "2026-11-02"})
        # Everything that does change on a run keeps the run date.
        self.assertEqual(lastmods[radar.SITE_URL], "2026-11-20")
        self.assertEqual(lastmods[f"{radar.SITE_URL}stats/"], "2026-11-20")

    def test_stats_archive_months_returns_empty_when_directory_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertEqual(radar.stats_archive_months(), [])

    def test_stats_archive_months_returns_sorted_json_month_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / radar.STATS_ARCHIVE_DIR
            archive.mkdir(parents=True)

            for filename in [
                "2026-11.json",
                "2026-09.json",
                "README.md",
                "notes.json",
                "2026-1.json",
                "abcd-ef.json",
            ]:
                (archive / filename).touch()

            with patch.object(radar, "ROOT", Path(tmp)):
                self.assertEqual(
                    radar.stats_archive_months(),
                    ["2026-09", "2026-11"],
                )

    def test_save_stats_snapshot_keeps_the_first_snapshot_of_a_month(self):
        first = {"generated_at": "2026-11-03T10:00:00Z", "beginner_issues": 2}
        later = {"generated_at": "2026-11-20T10:00:00Z", "beginner_issues": 9}
        december = {"generated_at": "2026-12-01T10:00:00Z", "beginner_issues": 5}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            path = Path(tmp) / radar.STATS_ARCHIVE_DIR / "2026-11.json"
            self.assertEqual(radar.save_stats_snapshot(first), ["2026-11"])
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                {**first, "url": "https://radar.tanbirramim.com/stats/2026-11/"},
            )
            saved = path.read_text(encoding="utf-8")
            # the archive is committed, so keep it diff-friendly and leave the caller's dict alone
            self.assertTrue(saved.startswith('{\n  "generated_at"') and saved.endswith("}\n"))
            self.assertNotIn("url", first)
            # a second save in the same month, with different numbers, leaves the file alone
            self.assertEqual(radar.save_stats_snapshot(later), ["2026-11"])
            self.assertEqual(path.read_text(encoding="utf-8"), saved)
            # the next month is added to the returned list, oldest first
            self.assertEqual(radar.save_stats_snapshot(december), ["2026-11", "2026-12"])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["beginner_issues"], 2)


class SectionHeadingTests(unittest.TestCase):
    def test_heading_links_its_anchor_and_escapes_the_text(self):
        heading = radar.section_heading("cpp", "C & C++")
        self.assertIn('<h2 id="cpp">C &amp; C++ ', heading)
        self.assertIn('href="#cpp"', heading)
        self.assertIn('aria-label="Link to the C &amp; C++ section"', heading)

    def test_quotes_in_the_text_cannot_break_out_of_the_aria_label(self):
        heading = radar.section_heading("quotes", 'Say "hi"')
        self.assertIn('aria-label="Link to the Say &quot;hi&quot; section"', heading)
        self.assertNotIn('"hi"', heading)
        self.assertEqual(heading.count("&quot;"), 4)  # twice in the label, twice in the visible text


class BeginnerAgeHintTests(unittest.TestCase):
    """Beginner pages carry the feed index's age hint, and it reads the Updated time."""

    GENERATED_AT = "2026-11-30T10:00:00+00:00"

    def fixtures(self):
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-20", "title": "T", "url": "https://x/a"}]
        return issues, {"a/b": {"language": "Python", "buckets": []}}

    def first_time_in_main(self, page: str) -> str:
        match = re.search(r'<main.*?<time datetime="([^"]+)"', page, re.DOTALL)
        self.assertIsNotNone(match, "no <time> in main")
        return match.group(1)

    def render(self) -> tuple[str, str]:
        issues, repos = self.fixtures()
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar._write_beginner_page("beginner/python/", "Python", issues, None, "python.xml", self.GENERATED_AT)
            radar.render_beginner_hub({"python": "Python"}, {}, repos, issues, self.GENERATED_AT)
            root = Path(tmp) / "site" / "beginner"
            return (
                (root / "python" / "index.html").read_text(encoding="utf-8"),
                (root / "index.html").read_text(encoding="utf-8"),
            )

    def test_the_hint_runs_against_the_updated_time(self):
        page, hub = self.render()
        for html_text, label in ((page, "language page"), (hub, "hub")):
            self.assertIn('id="age-hint"', html_text, label)
            self.assertEqual(self.first_time_in_main(html_text), self.GENERATED_AT, label)

    def test_documentation_issues_link(self):
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-20",
                "title": "Improve docs",
                "url": "https://github.com/a/b/issues/1",
                "labels": ["documentation"],
            }
        ]

        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar._write_beginner_page(
                "beginner/python/",
                "Python",
                issues,
                {"language": "python"},
                None,
                self.GENERATED_AT,
            )

            page = (Path(tmp) / "site" / "beginner" / "python" / "index.html").read_text(encoding="utf-8")

        self.assertIn("1 documentation issue</a>", page)
        self.assertIn('<a href="../../issues/?language=python&amp;signal=docs">1 documentation issue</a>', page)

    def test_docs_label_matching_follows_pick_js(self):
        for label in ("documentation", "docs", "Docs", "kind/documentation", "type: docs", "area/doc"):
            self.assertTrue(radar._is_docs_issue({"labels": [label]}), label)
        for label in ("docker", "docstring", "good first issue", "dockerfile"):
            self.assertFalse(radar._is_docs_issue({"labels": [label]}), label)
        self.assertFalse(radar._is_docs_issue({}))

    def _page(self, labels_per_issue, live_params):
        issues = [
            {
                "repo": f"a/b{i}",
                "level": "beginner",
                "created": "2026-11-20",
                "title": f"Issue {i}",
                "url": f"https://github.com/a/b/issues/{i}",
                "labels": labels,
            }
            for i, labels in enumerate(labels_per_issue)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar._write_beginner_page("beginner/go/", "Go", issues, live_params, None, self.GENERATED_AT)
            return (Path(tmp) / "site" / "beginner" / "go" / "index.html").read_text(encoding="utf-8")

    def test_documentation_link_plural_and_absent(self):
        page = self._page([["docs"], ["kind/documentation"], ["docker"]], {"language": "go"})
        self.assertIn("2 documentation issues</a>", page)
        page = self._page([["docker"], ["docstring"]], {"language": "go"})
        self.assertNotIn("signal=docs", page)
        # No live filter for the page (GSoC style): no docs link either.
        page = self._page([["docs"]], {})
        self.assertNotIn("documentation issue", page)


class BeginnerHubTests(unittest.TestCase):
    def test_kind_pages_require_five_beginner_issues_and_hub_links_only_written_pages(self):
        repositories = {"a/b": {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "kind": kind,
                "labels": ["documentation"] if kind == "docs" else [],
                "created": "2026-11-07",
                "title": f"{kind} task {number}",
                "url": f"https://github.com/a/b/issues/{kind}-{number}",
            }
            for kind, count in (("docs", 5), ("tests", 6), ("translation", 4), ("code", 6))
            for number in range(count)
        ]
        issues += [{**issues[0], "kind": "translation", "level": "help-wanted", "title": "Not a beginner issue"}]
        generated = "2026-11-08T10:00:00Z"
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            beginner = Path(tmp) / "site" / "beginner"
            kinds = radar.render_kind_pages(repositories, issues, generated)
            self.assertEqual(kinds, {"docs": 5, "tests": 6})
            self.assertFalse((beginner / "translation" / "index.html").exists())
            self.assertFalse((beginner / "code" / "index.html").exists())
            docs = (beginner / "docs" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Beginner documentation issues", docs)
            self.assertNotIn("signal=docs", docs)
            tests = (beginner / "tests" / "index.html").read_text(encoding="utf-8")
            self.assertIn("Beginner testing issues", tests)
            self.assertIn("Testing good first issues", tests)
            self.assertIn('href="../../issues/?kind=docs&amp;level=beginner"', docs)
            self.assertIn("docs task 4", docs)
            self.assertNotIn("translation task", docs)
            self.assertIn('href="../tests/"', docs)
            self.assertNotIn('href="../translation/"', docs)
            radar.render_beginner_hub({}, {}, repositories, issues, generated, kind_pages=kinds)
            hub = (beginner / "index.html").read_text(encoding="utf-8")
            self.assertIn('href="../session/"', hub)
            self.assertIn('href="https://github.com/TanbirRamim/open-source-radar/blob/main/docs/session-kit.md"', hub)
            self.assertIn("Not only code", hub)
            self.assertIn('<a href="docs/">Documentation <span class="muted">5 issues</span></a>', hub)
            self.assertIn('<a href="tests/">Testing <span class="muted">6 issues</span></a>', hub)
            self.assertNotIn('href="translation/"', hub)
            # When a kind falls below the minimum on a later render its old page disappears.
            fewer = [issue for issue in issues if issue["title"] != "docs task 4"]
            kinds = radar.render_kind_pages(repositories, fewer, generated)
            self.assertEqual(kinds, {"tests": 6})
            self.assertFalse((beginner / "docs" / "index.html").exists())
            radar.render_beginner_hub({}, {}, repositories, fewer, generated, kind_pages=kinds)
            self.assertNotIn('href="docs/"', (beginner / "index.html").read_text(encoding="utf-8"))

    def test_kind_heading_and_docs_link_do_not_change_language_or_topic_pages(self):
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "kind": "translation",
                "labels": ["translation", "documentation"],
                "created": "2026-11-07",
                "title": "Translate the guide",
                "url": "https://github.com/a/b/issues/1",
            }
        ]
        cases = (
            ("beginner/translation/", "Translation", {"kind": "translation"}, "translation", False),
            ("beginner/go/", "Go", {"language": "go"}, "Go", True),
            ("beginner/topic/web/", "Web", {"topic": "web"}, "Web", True),
        )
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            for rel, label, params, heading, docs_link in cases:
                with self.subTest(rel=rel):
                    radar._write_beginner_page(rel, label, issues, params, None, "2026-11-08T10:00:00Z")
                    page = (Path(tmp) / "site" / rel / "index.html").read_text(encoding="utf-8")
                    self.assertIn(f"<h1>Beginner {heading} issues</h1>", page)
                    self.assertEqual("signal=docs" in page, docs_link)

    def test_render_connects_written_kind_pages_to_the_hub_sitemap_and_llms(self):
        repo = "owner/repo"
        payload = {
            "generated_at": "2026-11-08T10:00:00Z",
            "repositories": {
                repo: {
                    "url": f"https://github.com/{repo}",
                    "description": "A tiny fixture",
                    "stars": 10,
                    "open_count": 9,
                    "language": "Go",
                    "buckets": [],
                    "policy": {},
                }
            },
            "issues": [
                {
                    "repo": repo,
                    "level": "beginner",
                    "kind": kind,
                    "created": "2026-11-07",
                    "updated": "2026-11-07",
                    "title": f"{kind} task {number}",
                    "url": f"https://github.com/{repo}/issues/{number}",
                    "comments": 0,
                }
                for kind, numbers in (("docs", range(1, 6)), ("translation", range(6, 10)))
                for number in numbers
            ],
        }
        config = {"issues": {"max_per_page": 20}, "languages": {"Go": "go"}, "topics": {}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_path = root / "data" / "issues.json"
            data_path.parent.mkdir()
            data_path.write_text(json.dumps(payload), encoding="utf-8")
            site = root / "site"
            with patch.multiple(radar, ROOT=root, ISSUES_PATH=data_path, SITE_DATA_PATH=site / "data" / "issues.json"):
                radar.render(config)
            self.assertTrue((site / "beginner" / "docs" / "index.html").is_file())
            self.assertFalse((site / "beginner" / "translation" / "index.html").exists())
            hub = (site / "beginner" / "index.html").read_text(encoding="utf-8")
            sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
            llms = (site / "llms.txt").read_text(encoding="utf-8")
            self.assertIn('href="docs/"', hub)
            self.assertNotIn('href="translation/"', hub)
            for text in (sitemap, llms):
                self.assertIn(f"{radar.SITE_URL}beginner/docs/", text)
                self.assertNotIn(f"{radar.SITE_URL}beginner/translation/", text)

    def test_empty_beginner_page_is_not_written(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            written = radar._write_beginner_page("beginner/go/", "Go", [], None, None, "2026-11-08T10:00:00Z")
            page = Path(tmp) / "site" / "beginner" / "go" / "index.html"
            self.assertFalse(written)
            self.assertFalse(page.exists())
            self.assertFalse(page.parent.exists())

    def test_beginner_pages_load_i18n_for_the_release_notes_link(self):
        issue = {"repo": "a/b", "level": "beginner", "created": "2026-11-07", "title": "Fix it", "url": "https://x/1"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar._write_beginner_page("beginner/go/", "Go", [issue], None, None, "2026-11-08T10:00:00Z")
            radar._write_beginner_page("beginner/topic/web/", "Web", [issue], None, None, "2026-11-08T10:00:00Z")
            radar.render_beginner_hub(
                {"go": "Go"}, {}, {"a/b": {"language": "Go", "buckets": []}}, [issue], "2026-11-08T10:00:00Z"
            )
            for page in ("beginner/index.html", "beginner/go/index.html", "beginner/topic/web/index.html"):
                with self.subTest(page=page):
                    text = (Path(tmp) / "site" / page).read_text(encoding="utf-8")
                    self.assertIn('<html lang="en" data-i18n-fragments>', text)
                    # i18n.js, site.js and the release notes link now come from the shared chrome.
                    self.assertIn("<!-- chrome:head --><!-- /chrome:head -->", text)
                    self.assertIn("<!-- chrome:footer --><!-- /chrome:footer -->", text)
                    self.assertNotIn(radar.radar_releases_link(), text)

    def test_language_with_only_help_wanted_issues_gets_no_page_or_sibling_link(self):
        repositories = {"a/b": {"language": "Go", "buckets": []}, "c/d": {"language": "Rust", "buckets": []}}
        issue = {
            "repo": "a/b",
            "level": "beginner",
            "created": "2026-11-07",
            "title": "Fix it",
            "url": "https://github.com/a/b/issues/1",
        }
        issues = [issue, {**issue, "repo": "c/d", "level": "help-wanted", "url": "https://github.com/c/d/issues/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            written = radar.render_language_pages(
                {"Go": "go", "Rust": "rust"}, repositories, issues, "2026-11-08T10:00:00Z"
            )
            beginner = Path(tmp) / "site" / "beginner"
            self.assertEqual(written, ["go"])
            self.assertFalse((beginner / "rust").exists())
            self.assertNotIn('href="../rust/"', (beginner / "go" / "index.html").read_text(encoding="utf-8"))

    def test_hub_links_every_page_with_counts_and_is_in_sitemap(self):
        import tempfile

        repositories = {"a/b": {"language": "Go", "buckets": ["web"]}, "c/d": {"language": "C++", "buckets": []}}
        issues = [
            {"repo": "a/b", "level": "beginner"},
            {"repo": "a/b", "level": "beginner"},
            {"repo": "c/d", "level": "beginner"},
            {"repo": "c/d", "level": "help-wanted"},
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub(
                {"go": "Go", "cpp": "C++"}, {"web": "Web development"}, repositories, issues, "2026-11-08T10:00:00Z"
            )
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
            radar.render_sitemap([], "2026-11-08T10:00:00Z", ["go"], ["web"])
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn('<a href="go/">Go <span class="muted">2 issues</span></a>', hub)
        self.assertIn("<title>Good first issues by language: 3 unclaimed | Open Source Radar</title>", hub)
        # The answer comes first: the headline figures, then the languages with the most.
        self.assertIn('<p class="lede" id="answer">3 free beginner issues in 2 projects, checked ', hub)
        self.assertIn("The most are in Go (2) and C++ (1).", hub)
        self.assertIn('<a href="cpp/">C++ <span class="muted">1 issue</span></a>', hub)
        self.assertIn('<a href="topic/web/">Web development <span class="muted">2 issues</span></a>', hub)
        self.assertLess(hub.index('href="cpp/"'), hub.index('href="go/"'))
        self.assertIn('<link rel="icon" href="../assets/icon.svg" type="image/svg+xml">', hub)
        self.assertIn("<loc>https://radar.tanbirramim.com/beginner/</loc>", sitemap)
        self.assertIn("<loc>https://radar.tanbirramim.com/for-you/</loc>", sitemap)
        # The hero link row is gone: the shared header and footer link For you, feeds and stats.
        self.assertNotIn("Search everything on the live site", hub)
        self.assertIn('How to take one: <a href="../first-pr/">Your first PR, step by step</a>', hub)
        self.assertIn("<!-- chrome:next kind=beginner-hub --><!-- /chrome:next -->", hub)

    def test_beginner_hub_headings_have_anchor_links(self):
        import re
        import tempfile

        fresh = {
            "repo": "a/b",
            "level": "beginner",
            "created": "2026-11-07",
            "title": "Fresh <one>",
            "url": "https://github.com/a/b/issues/1",
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub(
                {"go": "Go"},
                {"web": "Web development"},
                {"a/b": {"language": "Go", "buckets": ["web"]}},
                [fresh],
                "2026-11-08T10:00:00Z",
                gsoc_count=1,
            )
            page = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
        ids = re.findall(r'id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)), ids)
        fragments = re.findall(r'href="#([^"]+)"', page)
        self.assertLessEqual({"new", "languages", "topics", "gsoc"}, set(fragments))
        self.assertLessEqual(set(fragments), set(ids), "every # link needs a matching id")
        self.assertIn('<h2 id="gsoc">Google Summer of Code <a class="anchor" href="#gsoc"', page)
        self.assertIn('aria-label="Link to the By language section"', page)

    def test_new_this_week_lists_recent_beginner_issues(self):
        import tempfile

        repositories = {"a/b": {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-07",
                "title": "Fresh <one>",
                "url": "https://github.com/a/b/issues/1",
            },
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-06",
                "title": ":sparkles: Use `--json` output",
                "url": "https://github.com/a/b/issues/4",
            },
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-10-20",
                "title": "Old one",
                "url": "https://github.com/a/b/issues/2",
            },
            {
                "repo": "a/b",
                "level": "help-wanted",
                "created": "2026-11-07",
                "title": "Hard one",
                "url": "https://github.com/a/b/issues/3",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub({"go": "Go"}, {}, repositories, issues, "2026-11-08T10:00:00Z")
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<h2 id="new">New this week <a class="anchor" href="#new"', hub)
        self.assertIn("Fresh &lt;one&gt;", hub)
        self.assertNotIn("Old one", hub)
        self.assertNotIn("Hard one", hub)
        # Same title treatment as the language pages: no leading shortcode, backtick spans as code.
        self.assertIn(">Use <code>--json</code> output</a>", hub)
        self.assertNotIn(":sparkles:", hub)
        # The hub's stamp is a <time> like the language and topic pages it links to.
        self.assertIn('Updated <time datetime="2026-11-08T10:00:00Z">8 Nov 2026, 10:00 UTC</time>.</p>', hub)
        # The project's own page on Radar, so every project page is linked from the beginner pages.
        self.assertIn('<a href="../p/a/b/">a/b</a>, opened', hub)

    def test_new_this_week_repo_link_is_escaped(self):
        repo = 'a/"b<x>'
        repositories = {repo: {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": repo,
                "level": "beginner",
                "created": "2026-11-07",
                "title": "Fresh",
                "url": "https://github.com/a/b/issues/1",
            }
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub({"go": "Go"}, {}, repositories, issues, "2026-11-08T10:00:00Z")
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="https://github.com/a/&quot;b&lt;x&gt;">a/&quot;b&lt;x&gt;</a>, opened', hub)
        self.assertNotIn("<x>", hub)

    def test_repo_link_matches_across_pages(self):
        self.assertEqual(radar.repo_link("a/b"), '<a href="https://github.com/a/b">a/b</a>')

    def test_new_this_week_caps_issues_per_repo(self):
        repositories = {"a/b": {"language": "Go", "buckets": []}, "c/d": {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-07",
                "title": f"Busy {n}",
                "url": f"https://github.com/a/b/issues/{n}",
            }
            for n in range(5)
        ] + [
            {
                "repo": "c/d",
                "level": "beginner",
                "created": "2026-11-02",
                "title": "Quiet one",
                "url": "https://github.com/c/d/issues/1",
            }
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub({"go": "Go"}, {}, repositories, issues, "2026-11-08T10:00:00Z")
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(hub.count("Busy "), radar.NEW_THIS_WEEK_PER_REPO)
        self.assertIn("Quiet one", hub)

    def test_no_hub_without_pages(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_beginner_hub({}, {}, {}, [], "2026-11-08T10:00:00Z")
            self.assertFalse((Path(tmp) / "site" / "beginner" / "index.html").exists())


class BeginnerStaleNoteTests(StaleScriptHarness, unittest.TestCase):
    """Beginner pages and the hub reuse the feed index's stale check, so they warn at the same age."""

    GENERATED_AT = "2026-10-04T12:00:00+00:00"
    HOUR_MS = 60 * 60 * 1000
    DAY_MS = 24 * HOUR_MS

    def render_pages(self):
        issue = {
            "repo": "a/b",
            "level": "beginner",
            "created": "2026-10-03",
            "title": "Fix it",
            "url": "https://github.com/a/b/issues/1",
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar._write_beginner_page("beginner/go/", "Go", [issue], None, None, self.GENERATED_AT)
            radar.render_beginner_hub(
                {"go": "Go"}, {}, {"a/b": {"language": "Go", "buckets": []}}, [issue], self.GENERATED_AT
            )
            return {
                name: (Path(tmp) / "site" / path).read_text(encoding="utf-8")
                for name, path in (("page", "beginner/go/index.html"), ("hub", "beginner/index.html"))
            }

    def test_pages_use_the_shared_script_and_updated_comes_first(self):
        shared = "\n".join(radar.STALE_NOTE_SCRIPT[1:-1])
        for name, page in self.render_pages().items():
            with self.subTest(page=name):
                self.assertEqual(page.count('<script id="stale-check">'), 1)
                self.assertIn(shared, page)
                main = page.split("<main", 1)[1]
                first_time = re.search(r'<time datetime="([^"]*)"', main)
                self.assertEqual(first_time.group(1), self.GENERATED_AT, "Updated must be the first time in main")

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_warning_only_after_six_hours(self):
        built = int(dt.datetime.fromisoformat(self.GENERATED_AT).timestamp() * 1000)
        limit = radar.STALE_AFTER_HOURS * self.HOUR_MS
        for name, page in self.render_pages().items():
            with self.subTest(page=name):
                self.assertEqual(self.run_stale_script(page, built), [])
                self.assertEqual(self.run_stale_script(page, built + limit), [])
                self.assertEqual(self.run_stale_script(page, built + limit + 1), [" ", radar.STALE_NOTE])


class LanguagePageTests(unittest.TestCase):
    def test_language_pages_link_the_quickstart_when_there_is_one(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}, "c/d": {"language": "Go", "buckets": []}}
        issues = [
            {"repo": r, "level": "beginner", "created": "2026-11-20", "title": "T", "url": f"https://x/{r}"}
            for r in repositories
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            (Path(tmp) / "languages").mkdir()
            (Path(tmp) / "languages" / "rust.md").write_text("# Rust\n", encoding="utf-8")
            radar.render_language_pages({"Rust": "rust", "Go": "go"}, repositories, issues, "2026-11-30T10:00:00Z")
            rust = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
            go = (Path(tmp) / "site" / "beginner" / "go" / "index.html").read_text(encoding="utf-8")
        self.assertIn(
            '<a href="https://github.com/TanbirRamim/open-source-radar/blob/main/languages/rust.md">'
            "Rust quickstart</a>",
            rust,
        )
        self.assertNotIn("quickstart", go)

    def test_backtick_spans_in_titles_render_as_code(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        titles = ["Adopt `absl::InlinedVector` for `Vec<T>`", "Stray ` backtick & <tag>"]
        issues = [
            {"repo": "a/b", "level": "beginner", "created": "2026-11-20", "title": t, "url": f"https://x/{n}"}
            for n, t in enumerate(titles)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        self.assertIn(">Adopt <code>absl::InlinedVector</code> for <code>Vec&lt;T&gt;</code></a>", page)
        self.assertIn(">Stray ` backtick &amp; &lt;tag&gt;</a>", page)
        self.assertEqual(radar._title_html("a `b"), "a `b")
        self.assertEqual(radar._title_html("`x` and `y"), "<code>x</code> and `y")

    def test_lede_counts_issues_with_no_comments_yet(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {"repo": "a/b", "level": "beginner", "created": "2026-10-01", "title": f"T{n}", "url": f"https://x/{n}"}
            | ({} if comments is None else {"comments": comments})
            for n, comments in enumerate([0, None, 3, 1])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
            for issue in issues:
                issue["comments"] = 2
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            busy = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        self.assertIn("in 1 active Rust project, 2 with no comments yet. Updated", page)
        self.assertIn("in 1 active Rust project. Updated", busy)
        self.assertNotIn("no comments yet.", busy)

    def test_recent_issues_say_their_age_and_fold_under_their_project(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {"repo": "a/b", "level": "beginner", "created": created, "title": title, "url": f"https://x/{n}"}
            for n, (created, title) in enumerate([("2026-11-28", "Fresh one"), ("2026-11-10", "Old one")])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        rows = {line for line in page.splitlines() if 'class="irow-title"' in line}
        fresh = next(row for row in rows if "Fresh one" in row)
        old = next(row for row in rows if "Old one" in row)
        # The age says how new it is ("opened 2 days ago"); there is no separate "new" pill any more.
        self.assertNotIn("new-tag", page)
        self.assertIn("+1 more from this project", page)
        self.assertIn("in 1 active Rust project, 2 with no comments yet, 1 opened in the last 7 days. Updated", page)
        self.assertIn('opened <time datetime="2026-11-28" title="2026-11-28">2 days ago</time>', fresh)
        self.assertIn('opened <time datetime="2026-11-10" title="2026-11-10">2 weeks ago</time>', old)

    def test_the_updated_stamp_is_a_time_element(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": ["cli"]}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-20", "title": "T", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-12-01T08:32:13+00:00")
            radar.render_topic_pages({"cli": "CLI tools"}, repositories, issues, "2026-12-01T08:32:13+00:00")
            rust = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
            cli = (Path(tmp) / "site" / "beginner" / "topic" / "cli" / "index.html").read_text(encoding="utf-8")
        stamp = '. Updated <time datetime="2026-12-01T08:32:13+00:00">1 Dec 2026, 08:32 UTC</time>.</p>'
        self.assertIn(stamp, rust)
        self.assertIn(stamp, cli)

    def test_pages_link_sibling_languages_and_topics(self):
        import tempfile

        repositories = {
            "a/b": {"language": "Rust", "buckets": ["cli"]},
            "c/d": {"language": "Go", "buckets": ["web"]},
        }
        issues = [
            {"repo": r, "level": "beginner", "created": "2026-11-20", "title": "T", "url": f"https://x/{r}"}
            for r in repositories
        ]
        languages = {"Rust": "rust", "Go": "go", "C#": "csharp"}
        topics = {"cli": "CLI tools", "web": "Web", "empty": "Empty"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages(languages, repositories, issues, "2026-11-30T10:00:00Z")
            radar.render_topic_pages(topics, repositories, issues, "2026-11-30T10:00:00Z")
            rust = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
            cli = (Path(tmp) / "site" / "beginner" / "topic" / "cli" / "index.html").read_text(encoding="utf-8")
        self.assertIn('aria-label="Other languages"><p>Other languages: <a href="../go/">Go (1)</a></p></nav>', rust)
        self.assertNotIn("csharp", rust)  # no page for a language without issues
        self.assertIn('aria-label="Other topics"><p>Other topics: <a href="../web/">Web (1)</a></p></nav>', cli)

    def test_sibling_links_sort_like_the_hub(self):
        import tempfile

        names = {"Clojure": "clojure", "CSS": "css", "C": "c", "Rust": "rust"}
        repositories = {f"o/{s}": {"language": n, "buckets": [s]} for n, s in names.items()}
        issues = [
            {"repo": r, "level": "beginner", "created": "2026-11-20", "title": "T", "url": f"https://x/{r}"}
            for r in repositories
        ]
        topics = {"clojure": "alpha", "css": "Beta", "c": "zeta", "rust": "Gamma"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages(names, repositories, issues, "2026-11-30T10:00:00Z")
            radar.render_topic_pages(topics, repositories, issues, "2026-11-30T10:00:00Z")
            rust = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
            c = (Path(tmp) / "site" / "beginner" / "topic" / "c" / "index.html").read_text(encoding="utf-8")
        self.assertLess(rust.index(">C (1)<"), rust.index(">Clojure (1)<"))
        self.assertLess(rust.index(">Clojure (1)<"), rust.index(">CSS (1)<"))
        self.assertLess(c.index(">alpha (1)<"), c.index(">Beta (1)<"))
        self.assertLess(c.index(">Beta (1)<"), c.index(">Gamma (1)<"))

    def test_rows_show_comment_count(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-20",
                "title": t,
                "url": f"https://x/{n}",
                "comments": c,
            }
            for n, (t, c) in enumerate([("Quiet", 0), ("Single", 1), ("Busy", 7)])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        rows = {t: next(line for line in page.splitlines() if f">{t}</a>" in line) for t in ("Quiet", "Single", "Busy")}
        self.assertIn("</time></span><span>no comments yet</span>", rows["Quiet"])
        self.assertIn("</time></span><span>1 comment</span>", rows["Single"])
        self.assertIn("</time></span><span>7 comments</span>", rows["Busy"])
        self.assertIn(
            '<p class="meta irow-meta"><span><a href="../../p/a/b/">a/b</a></span><span>opened', rows["Quiet"]
        )

    def test_rows_show_repo_stars(self):
        import tempfile

        repositories = {
            "a/b": {"language": "Rust", "buckets": [], "stars": 28140},
            "c/d": {"language": "Rust", "buckets": []},
        }
        issues = [
            {
                "repo": repo,
                "title": title,
                "url": f"https://github.com/{repo}/issues/{n}",
                "level": "beginner",
                "created": "2026-11-20",
                "updated": "2026-11-29",
                "comments": 0,
            }
            for n, (repo, title) in enumerate([("a/b", "Starred"), ("c/d", "Unknown")])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        rows = {t: next(line for line in page.splitlines() if f">{t}</a>" in line) for t in ("Starred", "Unknown")}
        self.assertIn(">a/b</a></span><span>28.1k stars</span><span>opened <time", rows["Starred"])
        self.assertIn(">c/d</a></span><span>opened <time", rows["Unknown"])

    def test_truncated_page_says_how_many_are_shown(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}

        def render(count):
            issues = [
                {"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": f"T{n}", "url": f"https://x/{n}"}
                for n in range(count)
            ]
            with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
                radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
                return (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")

        page = render(radar.LANGUAGE_PAGE_LIMIT + 13)
        self.assertIn(f"Showing the newest {radar.LANGUAGE_PAGE_LIMIT} of {radar.LANGUAGE_PAGE_LIMIT + 13}.", page)
        live = '<a href="../../issues/?language=Rust&amp;level=beginner">'
        self.assertIn(f"{live}See all {radar.LANGUAGE_PAGE_LIMIT + 13} on the issue list</a>", page)
        self.assertLess(page.index("</ul>"), page.index("Showing the newest"))
        self.assertNotIn("Showing the newest", render(3))

    def test_skip_link_is_first_in_body_and_targets_main(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        body = page.split("<body>", 1)[1].lstrip()
        self.assertTrue(body.startswith('<a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>'))
        self.assertIn("<!-- chrome:header section=issues --><!-- /chrome:header -->", body.split("<main", 1)[0])
        self.assertIn('<main class="wrap" id="main">', page)

    def test_static_pages_carry_theme_color_and_manifest(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">', page)
        self.assertIn('<meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">', page)
        # The manifest link comes with the shared head block (scripts/chrome.py head_html).
        self.assertIn("<!-- chrome:head --><!-- /chrome:head -->", page)
        self.assertIn('<link rel="manifest" href="../../manifest.webmanifest">', "\n".join(chrome.head_html("../../")))

    def test_static_pages_describe_the_share_image(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        # The declared size has to be the real size of assets/og.png, on these pages and the home page.
        header = (radar.ROOT / "site" / "assets" / "og.png").read_bytes()[16:24]
        width, height = int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big")
        home = (radar.ROOT / "site" / "issues" / "index.html").read_text(encoding="utf-8")
        for html in (page, home):
            self.assertIn(f'<meta property="og:image:width" content="{width}">', html)
            self.assertIn(f'<meta property="og:image:height" content="{height}">', html)
        self.assertIn('<meta property="og:image:alt" content="The Radar scope:', page)
        self.assertLess(page.index('property="og:image"'), page.index("og:image:width"))

    def test_breadcrumb_links_back_above_the_list(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        crumbs = next(line for line in page.splitlines() if 'class="crumbs"' in line)
        self.assertLess(page.index('class="crumbs"'), page.index('<ol class="irows issue-links" role="list">'))
        self.assertIn('<a href="../../">Open Source Radar</a>', crumbs)
        self.assertIn('<a href="../../beginner/">Beginner issues</a>', crumbs)
        self.assertIn('<span aria-current="page">Rust</span>', crumbs)
        self.assertIn('"position":2,"name":"Beginner issues"', page)

    def test_beginner_row_time_has_title_with_created_date(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-28", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<time datetime="2026-11-28" title="2026-11-28">', page)

    def test_topic_page_rows_show_the_opened_date_on_hover(self):
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": ["cli"]}}
        issues = [{"repo": "a/b", "level": "beginner", "created": "2026-11-10", "title": "One", "url": "https://x/1"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_topic_pages({"cli": "CLI tools"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "topic" / "cli" / "index.html").read_text(encoding="utf-8")
        self.assertIn('opened <time datetime="2026-11-10" title="2026-11-10">2 weeks ago</time></span>', page)

    def test_lede_counts_recent_issues_past_the_row_limit(self):
        import re
        import tempfile

        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        limit = radar.LANGUAGE_PAGE_LIMIT
        dates = ["2026-11-29"] * 3 + ["2026-10-01"] * (limit - 3) + ["2026-11-28"] * 4
        issues = [
            {"repo": "a/b", "level": "beginner", "created": created, "title": f"Issue {n}", "url": f"https://x/{n}"}
            for n, created in enumerate(dates)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        # The lede counts every recent issue, also those past the row limit.
        lede = re.search(r", (\d+) opened in the last 7 days\.", page)
        self.assertIsNotNone(lede)
        self.assertEqual(int(lede.group(1)), 7)

    def test_long_titles_are_shortened_with_full_tooltip(self):
        import tempfile

        long = "Support <custom> renderers " + "and more options " * 12
        repositories = {"a/b": {"language": "Rust", "buckets": []}}
        issues = [
            {"repo": "a/b", "level": "beginner", "created": "2026-11-20", "title": title, "url": f"https://x/{n}"}
            for n, title in enumerate([long, "Short one"])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_language_pages({"Rust": "rust"}, repositories, issues, "2026-11-30T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "rust" / "index.html").read_text(encoding="utf-8")
        rows = [line for line in page.splitlines() if 'class="irow-title"' in line]
        long_row = next(row for row in rows if "custom" in row)
        short_row = next(row for row in rows if "Short one" in row)
        shown = long_row.split('class="irow-title">', 1)[1].split('">', 1)[1].split("</a>", 1)[0]
        self.assertTrue(shown.endswith("…"))
        self.assertLessEqual(len(radar.html.unescape(shown)), radar.BEGINNER_TITLE_MAX)
        self.assertIn(f'title="{radar.html.escape(" ".join(long.split()), quote=True)}"', long_row)
        self.assertNotIn("title=", short_row.split("</a>", 1)[0])
        self.assertIn('"name":"Support \\u003ccustom> renderers and more', page)

    def test_age_words_reads_plainly(self):
        today = radar.dt.date(2026, 11, 30)
        cases = {
            "2026-11-30": "today",
            "2026-11-29": "yesterday",
            "2026-11-17": "13 days ago",
            "2026-11-16": "2 weeks ago",
            "2026-09-01": "3 months ago",
            "2025-12-01": "11 months ago",
            "2024-11-01": "2 years ago",
            "2026-12-02": "today",
        }
        for created, words in cases.items():
            self.assertEqual(radar._age_words(created, today), words, created)

    def test_writes_crawlable_page_and_sitemap_entry(self):
        import tempfile

        repositories = {"a/b": {"language": "C++", "buckets": []}, "c/d": {"language": "Go", "buckets": []}}
        issues = [
            {
                "repo": "a/b",
                "level": "beginner",
                "created": "2026-11-01",
                "title": "Fix <docs>",
                "url": "https://github.com/a/b/issues/1",
            },
            {
                "repo": "c/d",
                "level": "help-wanted",
                "created": "2026-11-02",
                "title": "Hard one",
                "url": "https://github.com/c/d/issues/2",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            slugs = radar.render_language_pages(
                {"C++": "cpp", "Go": "go"}, repositories, issues, "2026-11-06T10:00:00Z"
            )
            page = (Path(tmp) / "site" / "beginner" / "cpp" / "index.html").read_text(encoding="utf-8")
            self.assertFalse((Path(tmp) / "site" / "beginner" / "go").exists())
            radar.render_sitemap(["C++"], "2026-11-06T10:00:00Z", slugs)
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertEqual(slugs, ["cpp"])
        self.assertIn('<link rel="icon" href="../../assets/icon.svg" type="image/svg+xml">', page)
        self.assertIn("<title>C++ good first issues: 1 unclaimed | Open Source Radar</title>", page)
        # Link previews carry the live count and the day it was checked.
        self.assertIn('<meta property="og:title" content="1 free beginner issue in C++, checked 6 Nov">', page)
        self.assertIn('<link rel="canonical" href="https://radar.tanbirramim.com/beginner/cpp/">', page)
        self.assertIn('name="description" content="1 open, unclaimed good first issue from 1 active C++ project.', page)
        self.assertIn(
            'property="og:description" content="From 1 project, with 1 issue opened in the last 7 days.', page
        )
        self.assertIn("newcomers in 1 active C++ project, 1 with no comments yet, 1 opened in the last 7 days.", page)
        self.assertIn("Fix &lt;docs&gt;", page)
        self.assertNotIn("Hard one", page)
        graph = json.loads(page.split('<script type="application/ld+json">')[1].split("</script>")[0])["@graph"]
        data = graph[0]
        self.assertEqual(data["@type"], "CollectionPage")
        # Joined to the same site and maker nodes as every other page.
        self.assertEqual(data["isPartOf"], {"@id": radar.SITE_URL + "#website"})
        self.assertEqual({node["@type"] for node in graph[1:]}, {"WebSite", "Person"})
        self.assertEqual(data["mainEntity"]["numberOfItems"], 1)
        self.assertEqual(data["mainEntity"]["itemListElement"][0]["url"], "https://github.com/a/b/issues/1")
        self.assertEqual(data["mainEntity"]["itemListElement"][0]["name"], "Fix <docs>")
        self.assertEqual(data["breadcrumb"]["itemListElement"][-1]["item"], data["url"])
        self.assertIn("<loc>https://radar.tanbirramim.com/beginner/cpp/</loc>", sitemap)


class GsocPageTests(unittest.TestCase):
    def test_gsoc_page_lists_beginner_issues_from_configured_owners(self):
        import tempfile

        issues = [
            {"repo": "JuliaLang/julia", "level": "beginner", "created": "2026-11-07", "title": "Doc typo", "url": "u1"},
            {"repo": "julialang/x", "level": "help-wanted", "created": "2026-11-07", "title": "Hard", "url": "u2"},
            {"repo": "other/y", "level": "beginner", "created": "2026-11-07", "title": "Not GSoC", "url": "u3"},
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            count = radar.render_gsoc_page(["julialang"], issues, "2026-11-08T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "gsoc" / "index.html").read_text(encoding="utf-8")
            radar.render_beginner_hub({}, {}, {}, issues, "2026-11-08T10:00:00Z", gsoc_count=count)
            hub = (Path(tmp) / "site" / "beginner" / "index.html").read_text(encoding="utf-8")
            radar.render_sitemap([], "2026-11-08T10:00:00Z", gsoc=True)
            sitemap = (Path(tmp) / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertEqual(count, 1)
        self.assertIn("Doc typo", page)
        self.assertIn("1 open, unclaimed issue labeled for newcomers in 1 active", page)
        self.assertNotIn("Not GSoC", page)
        self.assertNotIn("Hard", page)
        self.assertNotIn("RSS feed", page)
        self.assertIn('<a href="../../">Open Source Radar</a>', page)
        self.assertIn('<span aria-current="page">Google Summer of Code</span></nav>', page)
        self.assertIn("<h1>Beginner Google Summer of Code issues</h1>", page)
        self.assertIn("good first issue from 1 active Google Summer of Code project.", page)
        self.assertIn('<a href="gsoc/">Projects from recent GSoC orgs <span class="muted">1 issue</span></a>', hub)
        self.assertIn("<loc>https://radar.tanbirramim.com/beginner/gsoc/</loc>", sitemap)
        self.assertIn(f"<loc>{radar.SITE_URL}beginner/</loc>", sitemap)

    def test_gsoc_page_names_its_orgs_by_issue_count(self):
        import tempfile

        issues = [
            {"repo": f"{repo}", "level": "beginner", "created": "2026-11-07", "title": f"T{n}", "url": f"u{n}"}
            for n, repo in enumerate(
                ["FreeCAD/FreeCAD", "apache/kyuubi", "apache/airflow", "freecad/x", "Apache/kafka", "zulip/zulip"]
            )
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_gsoc_page(["apache", "freecad", "zulip"], issues, "2026-11-08T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "gsoc" / "index.html").read_text(encoding="utf-8")
        self.assertIn(
            '<p class="muted">Orgs: '
            '<a href="https://github.com/apache">apache</a> (3) · '
            '<a href="https://github.com/FreeCAD">FreeCAD</a> (2) · '
            '<a href="https://github.com/zulip">zulip</a> (1)</p>',
            page,
        )
        self.assertLess(page.index('class="lede"'), page.index("Orgs: "))

    def test_gsoc_org_links_are_encoded_and_escaped(self):
        import tempfile

        issues = [{"repo": 'a"b&c/x', "level": "beginner", "created": "2026-11-07", "title": "T", "url": "u"}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_gsoc_page(['a"b&c'], issues, "2026-11-08T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "gsoc" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a href="https://github.com/a%22b%26c">a&quot;b&amp;c</a> (1)', page)

    def test_gsoc_page_has_no_live_site_links(self):
        issues = [
            {
                "repo": "julialang/julia",
                "level": "beginner",
                "created": "2026-11-07",
                "title": f"Issue {n}",
                "url": f"u{n}",
            }
            for n in range(radar.LANGUAGE_PAGE_LIMIT + 1)
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_gsoc_page(["julialang"], issues, "2026-11-08T10:00:00Z")
            page = (Path(tmp) / "site" / "beginner" / "gsoc" / "index.html").read_text(encoding="utf-8")
        total = radar.LANGUAGE_PAGE_LIMIT + 1
        self.assertNotIn('?level=beginner"', page)
        self.assertNotIn("Filter these on the live site", page)
        self.assertIn(f'<p class="muted">Showing the newest {radar.LANGUAGE_PAGE_LIMIT} of {total}.</p>', page)
        self.assertIn('<p><a class="guide-link" href="../../learn/">', page)
        self.assertIn("<!-- chrome:next kind=beginner-gsoc --><!-- /chrome:next -->", page)

    def test_no_gsoc_page_without_matches(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertEqual(radar.render_gsoc_page(["nobody"], [], "2026-11-08T10:00:00Z"), 0)
            self.assertFalse((Path(tmp) / "site" / "beginner" / "gsoc").exists())


class StatsSnapshotTests(unittest.TestCase):
    def test_language_recent_issue_counts_include_day_thirty(self):
        beginner = [{"repo": "example/project"} for _ in range(3)]
        by_language = {"Python": [29, 30, 31]}
        snapshot = radar.build_stats_snapshot(
            generated_at="2026-11-24T10:00:00Z",
            url="https://example.com/stats/",
            beginner=beginner,
            beginner_counts={"example/project": 3},
            by_language=by_language,
            median_age=30,
            fresh=2,
            replied=1,
            languages=list(by_language.items()),
            welcoming=[],
        )

        self.assertEqual(
            snapshot["by_language"],
            [{"language": "Python", "issues": 3, "median_age_days": 30, "opened_last_30_days": 2}],
        )
        self.assertEqual(snapshot["maintainer_replied_share"], 0.333)

    def test_monthly_snapshot_pages_group_thousands(self):
        def snapshot(month: str, issues: int, projects: int) -> dict:
            return {
                "generated_at": f"{month}-01T08:32:00Z",
                "beginner_issues": issues,
                "languages": 30,
                "projects": projects,
                "median_age_days": 1394,
                "opened_last_30_days": 1200,
                "maintainer_replied_share": 0.32,
                "by_language": [{"language": "Java", "issues": 1093, "median_age_days": 1394}],
                "welcoming_projects": [
                    {"repo": "a/b", "merge_rate": 0.5, "external_prs": 1500, "free_beginner_issues": 1001}
                ],
            }

        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            archive = Path(tmp) / radar.STATS_ARCHIVE_DIR
            archive.mkdir(parents=True)
            (archive / "2026-11.json").write_text(json.dumps(snapshot("2026-11", 2276, 532)), encoding="utf-8")
            (archive / "2026-12.json").write_text(json.dumps(snapshot("2026-12", 1184, 513)), encoding="utf-8")
            radar.render_stats_archive()
            page = (Path(tmp) / "site" / "stats" / "2026-12" / "index.html").read_text(encoding="utf-8")

        self.assertIn("1,184 free beginner issues (-1,092 since November 2026)", page)
        self.assertIn("Half were older than 1,394 days (+0 since November 2026). 1,200 were opened", page)
        # Table cells keep plain digits: tabular figures make a comma as wide as a digit.
        self.assertIn("<td>Java</td><td>1093</td><td>1394 days</td>", page)
        self.assertIn('content="1,184 free beginner issues in 30 languages', page)

    def test_returning_contributor_rows_saved_and_rendered_from_monthly_snapshot(self):
        ext = {
            "created_in_window": 10,
            "merge_rate": 0.8,
            "outside_authors": 4,
            "returning_authors": 3,
            "median_time_to_merge_hours": 16.0,
        }
        repositories = {
            "example/project": {"language": "Python", "external_prs": ext},
            "below/minimum": {
                "language": "Go",
                "external_prs": {**ext, "created_in_window": 9, "returning_authors": 4},
            },
            "old/data": {
                "language": "Rust",
                "external_prs": {"created_in_window": 90, "median_time_to_merge_hours": 0.5},
            },
        }
        issues = [{"repo": "example/project", "level": "beginner", "created": "2026-10-01"}]
        expected = [
            {
                "repo": "example/project",
                "language": "Python",
                "external_prs": 10,
                "returning_authors": 3,
                "outside_authors": 4,
                "median_time_to_merge_hours": 16.0,
            }
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-10-03T10:00:00Z"))
            old_path = Path(tmp) / radar.STATS_ARCHIVE_DIR / "2026-10.json"
            old_snapshot = json.loads(old_path.read_text(encoding="utf-8"))
            # Backwards compatibility: this field did not exist in older snapshots.
            old_snapshot.pop("returning_projects", None)
            old_path.write_text(json.dumps(old_snapshot), encoding="utf-8")

            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-11-03T10:00:00Z"))
            latest = json.loads((Path(tmp) / "site" / "stats" / "stats.json").read_text(encoding="utf-8"))
            saved = json.loads((Path(tmp) / radar.STATS_ARCHIVE_DIR / "2026-11.json").read_text(encoding="utf-8"))
            ext["returning_authors"] = 1
            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-11-20T10:00:00Z"))
            radar.render_stats_archive()
            older_page = (Path(tmp) / "site" / "stats" / "2026-10" / "index.html").read_text(encoding="utf-8")
            new_page = (Path(tmp) / "site" / "stats" / "2026-11" / "index.html").read_text(encoding="utf-8")

        self.assertEqual(latest["returning_projects"], expected)
        self.assertEqual(saved["returning_projects"], expected)
        self.assertNotIn('id="returning-projects"', older_page)
        self.assertIn('id="returning-projects"', new_page)
        self.assertIn("<td>Python</td><td>3 / 4</td><td>16 h</td>", new_page)
        self.assertNotIn("<td>1 / 4</td>", new_page)

    def test_render_counts_day_thirty_as_recent(self):
        # Ages 29, 30 and 31 days on 2026-11-24, so the top-level count goes through render_stats_page too.
        repositories = {"example/project": {"language": "Python"}}
        issues = [
            {"repo": "example/project", "level": "beginner", "created": created, "maintainer_replied": i == 0}
            for i, created in enumerate(["2026-10-26", "2026-10-25", "2026-10-24"])
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertTrue(radar.render_stats_page(repositories, issues, "2026-11-24T10:00:00Z"))
            snapshot = json.loads((Path(tmp) / "site" / "stats" / "stats.json").read_text(encoding="utf-8"))
        self.assertEqual(snapshot["opened_last_30_days"], 2)
        self.assertEqual(snapshot["median_age_days"], 30)
        self.assertEqual(snapshot["by_language"][0]["opened_last_30_days"], 2)
        self.assertEqual(snapshot["maintainer_replied_share"], 0.333)


class XmlTextTests(unittest.TestCase):
    def test_drops_characters_xml_forbids_and_keeps_whitespace(self):
        self.assertEqual(radar._xml_text("a\x00b\x0bc\x1fd\ufffee\uffff"), "abcde")
        self.assertEqual(radar._xml_text("line\nnext\ttab\r\n"), "line\nnext\ttab\r\n")

    def test_keeps_characters_outside_the_bmp_and_output_parses(self):
        import xml.etree.ElementTree as ET

        cleaned = radar._xml_text("fix \U0001f41b in caf\u00e9\x08")
        self.assertEqual(cleaned, "fix \U0001f41b in caf\u00e9")
        element = ET.Element("title")
        element.text = cleaned
        self.assertEqual(ET.fromstring(ET.tostring(element)).text, cleaned)


class QuickstartFileTests(unittest.TestCase):
    def test_plain_alias_and_missing_slug(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            languages = Path(tmp) / "languages"
            languages.mkdir()
            (languages / "python.md").write_text("# Python\n", encoding="utf-8")
            (languages / "html-css.md").write_text("# HTML\n", encoding="utf-8")

            self.assertEqual(radar._quickstart_file("python"), "python.md")
            self.assertEqual(radar._quickstart_file("css"), "html-css.md")
            self.assertIsNone(radar._quickstart_file("rust"))

    def test_alias_without_its_target_file_is_none(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            (Path(tmp) / "languages").mkdir()
            (Path(tmp) / "languages" / "css.md").write_text("# CSS\n", encoding="utf-8")

            # css maps to html-css.md, so a stray css.md must not be picked up.
            self.assertIsNone(radar._quickstart_file("css"))
            self.assertEqual(radar.quickstart_link("CSS", "css"), "")


class ReadmeFactsTests(unittest.TestCase):
    def test_readme_discovery_numbers_match_config(self):
        import tomllib

        root = Path(__file__).resolve().parent.parent
        config = tomllib.loads((root / "scripts" / "config.toml").read_text(encoding="utf-8"))
        readme = (root / "README.md").read_text(encoding="utf-8")
        discovery = config["discovery"]
        for phrase in (
            f"GitHub search in {len(config['languages'])} languages",
            f"commits in the last {discovery['pushed_within_days']} days",
            f"the most-starred projects ({discovery['min_stars']}+ stars)",
            f"projects with {discovery['floor_stars']}+ stars that opened an unassigned beginner issue",
            f"is checked again for {discovery['keep_days']} days",
            f"after {discovery['carry_days']} days without a scan of its own",
            f"sits out for {discovery['rest_days']} days",
            f"keeps {discovery['reserve_percent']}% of that for new projects and re-checks",
            f"checks at most {discovery['max_repos']:,} projects",
        ):
            self.assertIn(phrase, readme)
        for band in discovery["star_bands"]:
            if band.startswith(">="):
                self.assertIn(f"{int(band[2:]):,} and up", readme)
            else:
                low, high = (int(part) for part in band.split(".."))
                self.assertIn(f"{low:,} to {high:,}", readme)
        quickstarts = [p for p in (root / "languages").glob("*.md") if p.name != "README.md"]
        self.assertIn(f"[quickstarts for {len(quickstarts)} languages](languages/README.md)", readme)

    def test_contributing_claim_rules_match_claims_workflow(self):
        root = Path(__file__).resolve().parent.parent
        workflow = (root / ".github" / "workflows" / "claims.yml").read_text(encoding="utf-8")
        contributing = (root / "CONTRIBUTING.md").read_text(encoding="utf-8")
        max_claims = re.search(r'MAX_CLAIMS: "(\d+)"', workflow).group(1)
        stale_days = re.search(r'STALE_DAYS: "(\d+)"', workflow).group(1)
        self.assertIn(f"You can hold {max_claims} issues at a time", contributing)
        self.assertIn(f"no pull request or update for {stale_days} days frees up", contributing)

    def test_translated_readmes_are_linked_from_readme(self):
        root = Path(__file__).resolve().parent.parent
        readme = (root / "README.md").read_text(encoding="utf-8")
        translated = sorted(root.glob("README.*.md"))
        self.assertTrue(translated, "expected at least one translated README.*.md in the repo root")
        for path in translated:
            self.assertIn(f"]({path.name})", readme, f"{path.name} is not linked from README.md")

    def test_readme_lists_translations_on_one_line(self):
        root = Path(__file__).resolve().parent.parent
        readme = (root / "README.md").read_text(encoding="utf-8")
        lines = [line for line in readme.splitlines() if line.startswith("Read this in:")]
        self.assertEqual(len(lines), 1, "keep every translation on the single 'Read this in:' line")
        self.assertLess(readme.index(lines[0]), readme.index("</div>"), "the language line belongs in the first screen")
        for path in sorted(root.glob("README.*.md")):
            self.assertIn(f"]({path.name})", lines[0], f"{path.name} is missing from the 'Read this in:' line")

    def test_translated_readmes_link_back_and_resolve(self):
        root = Path(__file__).resolve().parent.parent
        for path in sorted(root.glob("README.*.md")):
            text = path.read_text(encoding="utf-8")
            self.assertIn("](README.md)", text, f"{path.name} does not link back to README.md")
            self.assertNotIn("RADAR:STATS", text, f"{path.name} copies the generated stats block")
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                rel = target.split("#", 1)[0]
                self.assertTrue((root / rel).exists(), f"{path.name} links to missing {target}")

    def test_translated_readmes_point_at_their_own_guide(self):
        # README.<lang>.md should send readers to guide/<lang>/ when that translation exists.
        root = Path(__file__).resolve().parent.parent
        for path in sorted(root.glob("README.*.md")):
            lang = path.name[len("README.") : -len(".md")]
            if (root / "guide" / lang / "README.md").exists():
                self.assertIn(
                    f"](guide/{lang}/README.md)",
                    path.read_text(encoding="utf-8"),
                    f"{path.name} should link guide/{lang}/README.md, not the English guide",
                )

    def test_translated_readmes_that_promise_a_site_switch_have_a_locale(self):
        # README.de.md and README.tr.md tell readers the site switches language on its own.
        # Keep that true: the language needs a block in site/assets/i18n.js.
        root = Path(__file__).resolve().parent.parent
        i18n = (root / "site" / "assets" / "i18n.js").read_text(encoding="utf-8")
        locales = set(re.findall(r"^    ([a-z]{2}(?:-[A-Z]{2})?): \{", i18n, re.MULTILINE))
        # Every other locale is its own file, site/assets/i18n/<code>.js, loaded only for its readers.
        locales |= {path.stem for path in (root / "site" / "assets" / "i18n").glob("*.js")}
        self.assertIn("en", locales)
        for lang in ("de", "tr"):
            self.assertTrue((root / f"README.{lang}.md").exists(), f"README.{lang}.md is missing")
            self.assertIn(lang, locales, f"README.{lang}.md promises a {lang} site but i18n.js has no {lang} locale")

    def test_translated_readmes_mirror_the_first_screen(self):
        # Translations keep every external link and badge from the English first screen.
        root = Path(__file__).resolve().parent.parent
        readme = (root / "README.md").read_text(encoding="utf-8")
        english = set(re.findall(r"\]\((https://[^)\s]+)\)", readme[: readme.index("</div>")]))
        self.assertTrue(english)
        for path in sorted(root.glob("README.*.md")):
            text = path.read_text(encoding="utf-8")
            head = text[: text.index("</div>")]
            missing = english - set(re.findall(r"\]\((https://[^)\s]+)\)", head))
            self.assertFalse(missing, f"{path.name} first screen is missing {sorted(missing)}")


class RadarStarLinkTests(unittest.TestCase):
    ISSUE = MappingProxyType(
        {
            "repo": "a/b",
            "level": "beginner",
            "created": "2026-11-07",
            "title": "Fix it",
            "url": "https://github.com/a/b/issues/1",
        }
    )

    def test_fetch_radar_stars_reads_the_count_and_fails_soft(self):
        class Ok:
            def _request(self, method, url):
                assert url.endswith("/repos/TanbirRamim/open-source-radar")
                return {"stargazers_count": 66}

        class Broken:
            def _request(self, method, url):
                raise RuntimeError("GET failed: 502")

        self.assertEqual(radar.fetch_radar_stars(Ok()), 66)
        with patch.object(radar, "log"):
            self.assertIsNone(radar.fetch_radar_stars(Broken()))

    def test_link_shows_build_time_count_and_accessible_label(self):
        with patch.object(radar, "RADAR_STARS", 1234):
            link = radar.radar_star_link()
        self.assertIn('href="https://github.com/TanbirRamim/open-source-radar"', link)
        self.assertIn("Star on GitHub (1.2k)</a>", link)
        self.assertIn('aria-label="Star Open Source Radar on GitHub, 1234 stars"', link)

    def test_link_without_count_is_a_plain_link(self):
        with patch.object(radar, "RADAR_STARS", None):
            link = radar.radar_star_link()
        self.assertIn(">Star on GitHub</a>", link)
        self.assertNotIn("stars", link)

    def test_generated_pages_leave_the_star_link_to_the_shared_header(self):
        # The header's Star link carries the count (stamped at deploy by `radar.py chrome --stars`),
        # so generated pages no longer write their own star line.
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(radar, "ROOT", Path(tmp)),
            patch.object(radar, "RADAR_STARS", 66),
        ):
            radar._write_beginner_page("beginner/go/", "Go", [dict(self.ISSUE)], None, None, "2026-11-08T10:00:00Z")
            radar.render_beginner_hub(
                {"go": "Go"}, {}, {"a/b": {"language": "Go", "buckets": []}}, [dict(self.ISSUE)], "2026-11-08T10:00:00Z"
            )
            radar.render_stats_page({"a/b": {"language": "Go"}}, [dict(self.ISSUE)], "2026-11-08T10:00:00Z")
            radar.render_stats_archive()
            for page in (
                "beginner/go/index.html",
                "beginner/index.html",
                "stats/index.html",
                "stats/2026-11/index.html",
            ):
                text = (Path(tmp) / "site" / page).read_text(encoding="utf-8")
                self.assertNotIn('class="star-link"', text, page)
                self.assertRegex(text, r"<!-- chrome:header section=(issues|stats) --><!-- /chrome:header -->", page)
            chrome.stamp_site(Path(tmp) / "site", stars=1234)
            text = (Path(tmp) / "site" / "stats" / "index.html").read_text(encoding="utf-8")
            self.assertIn('<span class="repo-stars" id="repo-stars">1.2K</span>', text)

    def test_fetch_radar_stars_returns_none_for_missing_or_invalid_count(self):
        class Missing:
            def _request(self, method, url):
                return {}

        class Invalid:
            def _request(self, method, url):
                return {"stargazers_count": "unknown"}

        class Boolean:
            def _request(self, method, url):
                return {"stargazers_count": True}

        class Negative:
            def _request(self, method, url):
                return {"stargazers_count": -1}

        class Valid:
            def _request(self, method, url):
                return {"stargazers_count": 0}

        self.assertIsNone(radar.fetch_radar_stars(Missing()))
        self.assertIsNone(radar.fetch_radar_stars(Invalid()))
        self.assertIsNone(radar.fetch_radar_stars(Boolean()))
        self.assertIsNone(radar.fetch_radar_stars(Negative()))
        self.assertEqual(radar.fetch_radar_stars(Valid()), 0)

    def test_fetch_radar_stars_handles_attribute_error(self):
        class Broken:
            def _request(self, method, url):
                raise AttributeError("request unavailable")

        class NotADict:
            def _request(self, method, url):
                return ["not", "a", "repo"]

        with patch.object(radar, "log") as log:
            self.assertIsNone(radar.fetch_radar_stars(Broken()))
            self.assertIsNone(radar.fetch_radar_stars(NotADict()))
        self.assertEqual(log.call_count, 2)


class FeedIndexAgeHintTests(unittest.TestCase):
    """The feed index prints the date; the browser adds how old it is, and keeps it current."""

    GENERATED_AT = "2026-10-04T12:00:00+00:00"

    def render_index(self) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            original_root = radar.ROOT
            radar.ROOT = Path(tmp)
            try:
                radar.render_language_feeds({"Python": "python"}, {}, [], self.GENERATED_AT, {"topics": {}})
                return (Path(tmp) / "site" / "feeds" / "index.html").read_text(encoding="utf-8")
            finally:
                radar.ROOT = original_root

    def age_script(self, index_html: str) -> str:
        match = re.search(r'<script id="age-hint">(.*?)</script>', index_html, re.DOTALL)
        self.assertIsNotNone(match, "the age hint script is missing from the feed index")
        return match.group(1)

    def hint_at(self, now: str) -> list[str]:
        script = self.age_script(self.render_index())
        harness = (
            "const added = [];"
            'const time = { getAttribute: () => "2026-10-04T12:00:00+00:00",'
            " after: (part) => added.push(part.textContent) };"
            "const document = { querySelector: () => time,"
            ' createElement: () => ({ textContent: "", className: "" }) };'
            "const setInterval = () => {};"
            f"Date = {{ parse: Date.parse, now: () => Date.parse({json.dumps(now)}) }};"
            f"{script}\nconsole.log(JSON.stringify(added));"
        )
        result = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_the_age_is_appended_to_the_date_in_the_browser(self):
        self.assertEqual(self.hint_at("2026-10-04T17:00:00Z"), [" (5 hours ago)"])

    def test_the_wording_matches_the_site_footer(self):
        self.assertEqual(self.hint_at("2026-10-05T13:00:00Z"), [" (1 day ago)"])
        self.assertEqual(self.hint_at("2026-10-04T11:57:00Z"), [" (this minute)"])

    def test_a_clock_far_behind_gets_the_date_alone(self):
        self.assertEqual(self.hint_at("2026-10-04T11:49:00Z"), [""])
        self.assertEqual(self.hint_at("2020-01-01T00:00:00Z"), [""])

    def test_the_age_is_recomputed_so_an_open_tab_does_not_go_stale(self):
        self.assertIn("setInterval(write, 60000)", self.age_script(self.render_index()))


class IssueCheckLabelsInSyncTests(unittest.TestCase):
    """The badge page's newcomer check uses the same labels as the pipeline."""

    def test_the_js_labels_match_config_toml(self):
        script = (radar.ROOT / "site" / "assets" / "issue-check.js").read_text(encoding="utf-8")
        match = re.search(r"const NEWCOMER_LABELS = \[([\s\S]*?)\];", script)
        self.assertIsNotNone(match, "issue-check.js defines NEWCOMER_LABELS")
        js_labels = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(js_labels, radar.load_config()["issues"]["labels"])


class MaintainerWantedTests(unittest.TestCase):
    NOW = dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.UTC)
    SETTINGS: ClassVar[dict] = {
        "topics": ["maintainer-wanted", "looking-for-maintainer", "adopt-me"],
        "labels": [
            "maintainer wanted",
            "maintainers wanted",
            "looking for maintainer",
            "looking for maintainers",
        ],
        "min_stars": 100,
        "active_within_days": 365,
    }

    def topic_item(self, **overrides):
        item = {
            "full_name": "owner/alive",
            "stargazers_count": 250,
            "language": "Python",
            "archived": False,
            "pushed_at": "2026-11-01T00:00:00Z",
        }
        item.update(overrides)
        return item

    def issue_item(self, **overrides):
        item = {
            "repository_url": "https://api.github.com/repos/owner/alive",
            "html_url": "https://github.com/owner/alive/issues/7",
            "title": "Looking for maintainers",
            "number": 7,
            "updated_at": "2026-10-01T00:00:00Z",
            "labels": [{"name": "looking for maintainers"}],
        }
        item.update(overrides)
        return item

    def candidate(self, **overrides):
        item = {
            "repo": "owner/alive",
            "stars": 250,
            "language": "Python",
            "archived": False,
            "last_push": "2026-11-01T00:00:00Z",
            "maintainer_reply_at": None,
            "source": {"kind": "topic", "topic": "maintainer-wanted"},
        }
        item.update(overrides)
        return item

    def test_config_lists_the_working_topics_and_labels(self):
        settings = radar.maintainer_wanted_settings(radar.load_config())
        self.assertEqual(settings["topics"], self.SETTINGS["topics"])
        self.assertEqual(settings["labels"], self.SETTINGS["labels"])
        self.assertEqual(settings["min_stars"], 100)
        self.assertEqual(settings["active_within_days"], 365)

    def test_topic_search_query_and_parsing(self):
        self.assertEqual(
            radar.maintainer_wanted_topic_query("maintainer-wanted", 100),
            "topic:maintainer-wanted stars:>=100 archived:false",
        )
        parsed = radar.parse_maintainer_wanted_topic_item(self.topic_item(), "maintainer-wanted")
        self.assertEqual(
            parsed,
            {
                "repo": "owner/alive",
                "stars": 250,
                "language": "Python",
                "archived": False,
                "last_push": "2026-11-01T00:00:00Z",
                "maintainer_reply_at": None,
                "issue_number": None,
                "source": {"kind": "topic", "topic": "maintainer-wanted"},
            },
        )
        self.assertIsNone(radar.parse_maintainer_wanted_topic_item({"full_name": "nopath"}, "adopt-me"))

    def test_issue_label_search_query_and_parsing(self):
        self.assertEqual(
            radar.maintainer_wanted_label_query("looking for maintainers"),
            'is:issue is:open label:"looking for maintainers"',
        )
        parsed = radar.parse_maintainer_wanted_issue_item(self.issue_item(), "looking for maintainers")
        self.assertEqual(parsed["repo"], "owner/alive")
        self.assertEqual(parsed["issue_number"], 7)
        self.assertEqual(
            parsed["source"],
            {
                "kind": "issue",
                "label": "looking for maintainers",
                "title": "Looking for maintainers",
                "url": "https://github.com/owner/alive/issues/7",
                "updated_at": "2026-10-01T00:00:00Z",
            },
        )
        self.assertIsNone(
            radar.parse_maintainer_wanted_issue_item({"html_url": "https://github.com/x"}, "maintainers wanted")
        )

    def test_drops_repos_under_100_stars_archived_and_dead(self):
        kept = radar.select_maintainer_wanted_projects(
            [
                self.candidate(repo="owner/small", stars=99),
                self.candidate(repo="owner/archived", archived=True),
                self.candidate(
                    repo="owner/dead",
                    last_push="2024-01-01T00:00:00Z",
                    maintainer_reply_at="2024-06-01T00:00:00Z",
                ),
                self.candidate(repo="owner/alive"),
            ],
            self.NOW,
            self.SETTINGS,
        )
        self.assertEqual([item["repo"] for item in kept], ["owner/alive"])

    def test_keeps_old_push_when_a_maintainer_replied_in_the_last_year(self):
        kept = radar.select_maintainer_wanted_projects(
            [
                self.candidate(
                    repo="owner/replied",
                    last_push="2024-01-01T00:00:00Z",
                    maintainer_reply_at="2026-06-01T00:00:00Z",
                ),
                self.candidate(repo="owner/recent", last_push="2026-12-01T00:00:00Z"),
            ],
            self.NOW,
            self.SETTINGS,
        )
        self.assertEqual([item["repo"] for item in kept], ["owner/recent", "owner/replied"])

    def test_latest_maintainer_reply_comes_from_owner_member_or_collaborator(self):
        repo = {
            "issues": {
                "nodes": [
                    {
                        "comments": {
                            "nodes": [
                                {"createdAt": "2026-03-01T00:00:00Z", "authorAssociation": "NONE"},
                                {"createdAt": "2026-04-01T00:00:00Z", "authorAssociation": "CONTRIBUTOR"},
                                {"createdAt": "2026-05-01T00:00:00Z", "authorAssociation": "MEMBER"},
                            ]
                        }
                    }
                ]
            },
            "matchedIssue": {
                "comments": {"nodes": [{"createdAt": "2026-08-01T00:00:00Z", "authorAssociation": "OWNER"}]}
            },
        }
        self.assertEqual(radar.latest_maintainer_reply_at(repo), "2026-08-01T00:00:00Z")

    def test_deduplicates_topic_and_issue_matches_and_sorts_deterministically(self):
        topic = radar.parse_maintainer_wanted_topic_item(
            self.topic_item(full_name="zeta/project", stargazers_count=120), "maintainer-wanted"
        )
        issue = radar.parse_maintainer_wanted_issue_item(
            self.issue_item(
                repository_url="https://api.github.com/repos/zeta/project",
                html_url="https://github.com/zeta/project/issues/3",
                title="Need a maintainer",
                number=3,
            ),
            "maintainers wanted",
        )
        issue.update(
            {
                "stars": 120,
                "language": "Go",
                "archived": False,
                "last_push": "2026-10-02T00:00:00Z",
            }
        )
        topic["language"] = "Go"
        other = self.candidate(repo="alpha/project", stars=400, language="Rust")
        projects = radar.select_maintainer_wanted_projects([topic, issue, other], self.NOW, self.SETTINGS)
        self.assertEqual([item["repo"] for item in projects], ["alpha/project", "zeta/project"])
        self.assertEqual(projects[1]["source"]["kind"], "issue")
        self.assertEqual(projects[1]["source"]["url"], "https://github.com/zeta/project/issues/3")
        self.assertEqual(projects[1]["source"]["title"], "Need a maintainer")

    def test_json_output_schema_and_write(self):
        projects = radar.select_maintainer_wanted_projects([self.candidate()], self.NOW, self.SETTINGS)
        payload = radar.build_maintainer_wanted_payload(projects, "2026-12-30T12:00:00+00:00")
        self.assertEqual(set(payload), {"generated_at", "projects"})
        entry = payload["projects"][0]
        self.assertEqual(set(entry), {"repo", "stars", "language", "source", "last_push"})
        self.assertEqual(entry["repo"], "owner/alive")
        self.assertEqual(entry["stars"], 250)
        self.assertEqual(entry["language"], "Python")
        self.assertEqual(entry["last_push"], "2026-11-01T00:00:00Z")
        self.assertEqual(entry["source"], {"kind": "topic", "topic": "maintainer-wanted"})

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "maintainer-wanted.json"
            with patch.object(radar, "MAINTAINER_WANTED_PATH", path):
                radar.write_json(path, payload)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written, payload)
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.endswith("\n"))
            self.assertIn('\n  "generated_at":', text)

    def test_collect_uses_fixture_search_results_without_network(self):
        topic_hit = self.topic_item(full_name="owner/from-topic", stargazers_count=180)
        issue_hit = self.issue_item(
            repository_url="https://api.github.com/repos/owner/from-issue",
            html_url="https://github.com/owner/from-issue/issues/9",
            title="Maintainers wanted",
            number=9,
        )
        archived_hit = self.topic_item(full_name="owner/archived", archived=True, stargazers_count=500)

        class FakeGitHub:
            def search_repositories(self, query, page, sort="stars"):
                if page > 1:
                    return {"items": []}
                if "topic:maintainer-wanted" in query:
                    return {"items": [topic_hit, archived_hit]}
                return {"items": []}

            def search_issues(self, query, page):
                if page > 1:
                    return {"items": []}
                if 'label:"maintainers wanted"' in query:
                    return {"items": [issue_hit]}
                return {"items": []}

            def graphql(self, query):
                mapping = {
                    "owner/from-topic": {
                        "nameWithOwner": "owner/from-topic",
                        "stargazerCount": 180,
                        "isArchived": False,
                        "pushedAt": "2026-11-01T00:00:00Z",
                        "primaryLanguage": {"name": "Python"},
                        "issues": {"nodes": []},
                    },
                    "owner/archived": {
                        "nameWithOwner": "owner/archived",
                        "stargazerCount": 500,
                        "isArchived": True,
                        "pushedAt": "2026-11-01T00:00:00Z",
                        "primaryLanguage": {"name": "Python"},
                        "issues": {"nodes": []},
                    },
                    "owner/from-issue": {
                        "nameWithOwner": "owner/from-issue",
                        "stargazerCount": 300,
                        "isArchived": False,
                        "pushedAt": "2024-01-01T00:00:00Z",
                        "primaryLanguage": {"name": "Go"},
                        "issues": {"nodes": []},
                        "matchedIssue": {
                            "comments": {
                                "nodes": [{"createdAt": "2026-07-01T00:00:00Z", "authorAssociation": "COLLABORATOR"}]
                            }
                        },
                    },
                }
                data = {"rateLimit": {"remaining": 4000}}
                for line in query.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("r") and "repository(" in stripped:
                        alias = stripped.split(":", 1)[0]
                        owner = stripped.split('owner: "', 1)[1].split('"', 1)[0]
                        repo = stripped.split('name: "', 1)[1].split('"', 1)[0]
                        node = mapping.get(f"{owner}/{repo}")
                        if node:
                            data[alias] = node
                return {"data": data}

        config = {"maintainer_wanted": self.SETTINGS, "exclude": {"repositories": []}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "maintainer-wanted.json"
            with (
                patch.object(radar, "MAINTAINER_WANTED_PATH", path),
                patch.object(radar, "ROOT", Path(tmp)),
                patch.object(radar, "now_utc", return_value=self.NOW),
            ):
                payload = radar.collect_maintainer_wanted(FakeGitHub(), config)

        self.assertEqual([item["repo"] for item in payload["projects"]], ["owner/from-issue", "owner/from-topic"])
        self.assertEqual(payload["projects"][0]["source"]["kind"], "issue")
        self.assertEqual(payload["projects"][1]["source"], {"kind": "topic", "topic": "maintainer-wanted"})
        self.assertEqual(payload["generated_at"], "2026-12-30T12:00:00+00:00")

    def test_config_leaves_out_the_needs_maintainer_triage_label(self):
        labels = radar.maintainer_wanted_settings(radar.load_config())["labels"]
        self.assertIn("maintainers wanted", labels)
        self.assertNotIn("needs maintainer", labels)

    def test_collect_keeps_the_existing_file_when_github_knows_none_of_the_repositories(self):
        class FakeGitHub:
            def search_repositories(self, query, page, sort="stars"):
                return {"items": [topic_item(full_name="owner/gone")] if page == 1 else []}

            def search_issues(self, query, page):
                return {"items": []}

            def graphql(self, query):
                return {"data": {"r0": None}}

        topic_item = self.topic_item
        config = {"maintainer_wanted": self.SETTINGS, "exclude": {"repositories": []}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "maintainer-wanted.json"
            radar.write_json(path, {"projects": [{"repo": "owner/kept"}]})
            with (
                patch.object(radar, "MAINTAINER_WANTED_PATH", path),
                patch.object(radar, "ROOT", Path(tmp)),
                patch.object(radar, "now_utc", return_value=self.NOW),
                patch.object(radar, "log"),
            ):
                self.assertIsNone(radar.collect_maintainer_wanted(FakeGitHub(), config))
            self.assertEqual(radar.read_json(path, None), {"projects": [{"repo": "owner/kept"}]})

    def test_collect_keeps_the_existing_file_when_github_does_not_finish_a_search(self):
        # A search that runs out of time answers 200 with what it found so far, which can be nothing.
        found = {"items": [self.topic_item(full_name="owner/alive")]}
        cut_off = {
            "one topic": ("topic:", {"items": [], "incomplete_results": True}),
            "one topic, with a hit": ("topic:", {**found, "incomplete_results": True}),
            "one label": ("label:", {"items": [], "incomplete_results": True}),
        }
        alive = {
            "stargazerCount": 250,
            "isArchived": False,
            "pushedAt": "2026-11-01T00:00:00Z",
            "primaryLanguage": {"name": "Python"},
            "issues": {"nodes": []},
        }
        previous = {"generated_at": "2026-12-23T12:00:00+00:00", "projects": [{"repo": "owner/kept"}]}
        config = {"maintainer_wanted": self.SETTINGS, "exclude": {"repositories": []}}

        def collect(kind, answer):
            class FakeGitHub:
                def __init__(self):
                    self.searches = 0

                def search(self, query, usual):
                    # Only the first search of its kind is cut off. The others finish.
                    self.searches += kind in query
                    return answer if kind in query and self.searches == 1 else usual

                def search_repositories(self, query, page, sort="stars"):
                    return self.search(query, {**found, "incomplete_results": False})

                def search_issues(self, query, page):
                    return self.search(query, {"items": [], "incomplete_results": False})

                def graphql(self, query):
                    return {"data": {"r0": alive}}

            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "maintainer-wanted.json"
                radar.write_json(path, previous)
                with (
                    patch.object(radar, "MAINTAINER_WANTED_PATH", path),
                    patch.object(radar, "ROOT", Path(tmp)),
                    patch.object(radar, "now_utc", return_value=self.NOW),
                    patch.object(radar, "log") as log,
                ):
                    payload = radar.collect_maintainer_wanted(FakeGitHub(), config)
                return payload, radar.read_json(path, None), log.call_args_list[-1].args[0]

        for label, (kind, answer) in cut_off.items():
            with self.subTest(label):
                payload, written, logged = collect(kind, answer)
                self.assertIsNone(payload)
                self.assertEqual(written, previous)
                self.assertIn("maintainer-wanted: GitHub did not finish these searches: ", logged)
                self.assertIn(kind, logged)
                self.assertIn("; keeping the existing file", logged)
        payload, written, _logged = collect("no search", None)
        self.assertEqual([project["repo"] for project in payload["projects"]], ["owner/alive"])
        self.assertEqual(written, payload)

    def test_collect_keeps_the_existing_file_when_every_repository_check_fails(self):
        class FailingGitHub:
            def search_repositories(self, query, page, sort="stars"):
                return {
                    "items": [
                        {"full_name": "owner/alive", "stargazers_count": 250, "pushed_at": "2026-11-01T00:00:00Z"}
                    ]
                }

            def search_issues(self, query, page):
                return {"items": []}

            def graphql(self, query):
                raise RuntimeError("API rate limit exceeded")

        previous = {"generated_at": "2026-12-23T12:00:00+00:00", "projects": [{"repo": "owner/kept"}]}
        config = {"maintainer_wanted": self.SETTINGS, "exclude": {"repositories": []}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "maintainer-wanted.json"
            radar.write_json(path, previous)
            with (
                patch.object(radar, "MAINTAINER_WANTED_PATH", path),
                patch.object(radar, "ROOT", Path(tmp)),
                patch.object(radar, "now_utc", return_value=self.NOW),
            ):
                payload = radar.collect_maintainer_wanted(FailingGitHub(), config)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), previous)
        self.assertIsNone(payload)

    def test_collect_keeps_the_existing_file_when_one_repository_check_fails(self):
        # 25 projects are checked 20 at a time. The first request answers and the second one fails: a list
        # of 20 would look whole and stay for a week, so nothing is written and the next refresh scans again.
        hits = [self.topic_item(full_name=f"owner/p{number:02}") for number in range(25)]
        failures = {
            "the request fails": RuntimeError("502 Bad Gateway"),
            "GitHub answers with the rate limit": {
                "data": None,
                "errors": [{"type": "RATE_LIMITED", "message": "wait"}],
            },
        }
        previous = {"generated_at": "2026-12-23T12:00:00+00:00", "projects": [{"repo": "owner/kept"}]}
        config = {"maintainer_wanted": self.SETTINGS, "exclude": {"repositories": []}}
        for label, failure in failures.items():
            for had_file in (True, False):
                calls = []

                class FakeGitHub:
                    def search_repositories(self, query, page, sort="stars"):
                        return {"items": hits if "topic:maintainer-wanted" in query and page == 1 else []}

                    def search_issues(self, query, page):
                        return {"items": []}

                    def graphql(self, query, calls=calls, failure=failure):
                        calls.append(query)
                        if len(calls) > 1:
                            if isinstance(failure, Exception):
                                raise failure
                            return failure
                        alive = {
                            "stargazerCount": 250,
                            "isArchived": False,
                            "pushedAt": "2026-11-01T00:00:00Z",
                            "primaryLanguage": {"name": "Python"},
                            "issues": {"nodes": []},
                        }
                        return {"data": {f"r{index}": dict(alive) for index in range(query.count("repository("))}}

                with self.subTest(label, had_file=had_file), tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "maintainer-wanted.json"
                    if had_file:
                        radar.write_json(path, previous)
                    with (
                        patch.object(radar, "MAINTAINER_WANTED_PATH", path),
                        patch.object(radar, "ROOT", Path(tmp)),
                        patch.object(radar, "now_utc", return_value=self.NOW),
                        patch.object(radar, "log") as log,
                    ):
                        payload = radar.collect_maintainer_wanted(FakeGitHub(), config)
                    self.assertEqual(len(calls), 2)
                    self.assertIsNone(payload)
                    if had_file:
                        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), previous)
                    else:
                        self.assertFalse(path.exists())
                    self.assertIn(
                        "maintainer-wanted: the check of 5 of 25 repositories failed; keeping the existing file",
                        [args.args[0] for args in log.call_args_list],
                    )

    def test_cli_runs_the_maintainer_wanted_subcommand(self):
        with (
            patch.object(radar, "load_config", return_value={"languages": {"Python": "python"}}),
            patch.object(radar, "GitHub") as github,
            patch.object(radar, "collect_maintainer_wanted") as collect,
            patch.dict("os.environ", {"GITHUB_TOKEN": "test-token"}),
        ):
            self.assertEqual(radar.main(["maintainer-wanted"]), 0)
            github.assert_called_once_with("test-token")
            collect.assert_called_once()
            # It kept the old file: the step shows up as failed, like the adopt step does.
            collect.return_value = None
            self.assertEqual(radar.main(["maintainer-wanted"]), 1)


class RateLimitedTests(unittest.TestCase):
    def test_spots_primary_and_secondary_limits(self):
        for error in (
            {"type": "RATE_LIMITED"},
            {"message": "You have exceeded a secondary rate limit."},
            # The type alone decides, even on an error tied to a field.
            {"type": "RATE_LIMITED", "path": ["r0", "issues"]},
        ):
            with self.subTest(error=error):
                self.assertTrue(radar.rate_limited({"errors": [error]}))
        # One rate limit among unrelated errors is enough.
        self.assertTrue(radar.rate_limited({"errors": [{"type": "NOT_FOUND"}, "noise", {"type": "RATE_LIMITED"}]}))

    def test_ignores_other_errors_and_malformed_entries(self):
        for response in (
            {},
            {"errors": None},
            {"errors": ["rate limit"]},
            {"errors": [{"type": "NOT_FOUND", "message": None}]},
            # An error with a path is about one field, not the whole request.
            {"errors": [{"path": ["repository"], "message": "rate limit"}]},
        ):
            with self.subTest(response=response):
                self.assertFalse(radar.rate_limited(response))
