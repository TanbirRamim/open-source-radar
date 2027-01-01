"""Tests for the rules that decide what Radar lists: python -m unittest discover scripts

The threads in listing_threads_test_cases.json were on Radar's list on 1 January 2027. Roles, days, labels
and linked pull requests are real; what people wrote is reworded around the phrase a rule reacts to. The
sentences below are made up, or reworded from threads like those.
"""

import datetime as dt
import json
import time
import unittest
import unittest.mock
from pathlib import Path

import radar
from test_radar import comment, graph_issue, graph_repo, issue, run_fetch

SAVED = json.loads((Path(__file__).parent / "listing_threads_test_cases.json").read_text(encoding="utf-8"))
READ = radar.iso_to_datetime(SAVED["read_at"])
UPDATED_SINCE = READ - dt.timedelta(days=180)
CLAIMED_SINCE = READ - dt.timedelta(days=21)


def saved_node(case):
    """The GraphQL issue node a saved case stands for."""
    comments = [
        {
            "createdAt": row[0],
            "authorAssociation": row[1],
            "author": {"login": row[2], "__typename": row[4] if len(row) > 4 else "User"},
            "body": row[3],
        }
        for row in case["comments"]
    ]
    node = {
        "number": int(case["issue"].rsplit("#", 1)[1]),
        "locked": False,
        "updatedAt": comments[-1]["createdAt"],
        "assignees": {"totalCount": 0},
        "author": {"login": "reporter", "__typename": "User"},
        "timelineItems": {
            "nodes": [{"source": {"number": number, "state": state}} for number, state in case.get("linked_pulls", [])]
        },
        "comments": {"totalCount": case["comment_count"], "nodes": comments},
    }
    if case.get("looked_up"):
        node["pulls"] = {
            **radar.linked_pulls(node),
            **{int(number): state for number, state in case["looked_up"].items()},
        }
    return node


def saved(name):
    return next(case for case in SAVED["cases"] if case["issue"] == name)


def verdict(node):
    """What the pipeline says about a thread: a reason from why_unavailable(), "wait" or "free"."""
    reason = radar.why_unavailable(node, UPDATED_SINCE, CLAIMED_SINCE)
    if not reason and radar.told_to_wait(node, UPDATED_SINCE):
        reason = "wait"
    return reason or "free"


def said(body, who="asker", role="NONE", day="2026-12-20"):
    """One comment of a thread, by default from somebody outside the project."""
    return comment(
        body,
        createdAt=f"{day}T12:00:00Z",
        authorAssociation=role,
        author={"login": who, "__typename": "User"},
    )


def thread(*comments, **overrides):
    """An open, unassigned issue with these comments, active at the read."""
    return issue(
        updatedAt="2026-12-30T00:00:00Z",
        comments={"totalCount": len(comments), "nodes": list(comments)},
        **overrides,
    )


class SavedThreadTests(unittest.TestCase):
    def test_each_saved_thread_gets_the_verdict_a_reader_gave_it(self):
        self.assertGreaterEqual(len(SAVED["cases"]), 20)
        for case in SAVED["cases"]:
            with self.subTest(issue=case["issue"], shows=case["shows"]):
                self.assertEqual(verdict(saved_node(case)), case["expect"])

    def test_no_saved_thread_points_at_a_person(self):
        allowed = ("contributor-", "maintainer-", "gopherbot", "github-actions", "stdlib-bot")
        for case in SAVED["cases"]:
            for row in case["comments"]:
                self.assertTrue(row[2].startswith(allowed), f"{case['issue']}: {row[2]}")
                # The day is enough for the rules; the second would name the comment.
                self.assertTrue(row[0].endswith(":00:00Z"), f"{case['issue']}: {row[0]}")

    def test_the_fix_named_in_a_comment_counts_only_when_github_says_it_was_merged(self):
        case = saved("grafana/mimir#10295")
        node = saved_node(case)
        self.assertEqual(radar.says_done(node, UPDATED_SINCE)["merged"], True)
        # The same comment before the lookup, or with a pull request that was closed instead: no verdict.
        del node["pulls"]
        self.assertEqual(verdict(node), "free")
        node["pulls"] = {11074: "CLOSED"}
        self.assertEqual(verdict(node), "free")

    def test_a_hold_on_a_help_wanted_issue_marks_the_row_instead_of_dropping_it(self):
        case = saved("mlflow/mlflow#16892")
        node = saved_node(case)
        self.assertIsNone(radar.why_unavailable(node, UPDATED_SINCE, CLAIMED_SINCE))
        row = radar.issue_row({**node, "title": "Task"}, {"labels": case["labels"]}, READ, UPDATED_SINCE)
        self.assertIs(row["wait"], True)
        self.assertEqual(row["level"], "help-wanted")


class ClaimStandsTests(unittest.TestCase):
    """A claim is live until its holder gives it back or somebody says that nobody holds the issue."""

    ask = said("Can I take this one? I'd open a PR this week.")

    def claimed(self, *comments):
        return radar.recently_claimed(thread(*comments), CLAIMED_SINCE)

    def test_a_go_ahead_counts_from_the_day_it_was_given(self):
        # Asked five weeks before the read, answered one week before it: the answer gives the issue away.
        asked = said("Can I work on this?", day="2026-11-25")
        yes = said("Sounds good, thanks for picking it up.", who="helper", role="CONTRIBUTOR", day="2026-12-24")
        self.assertFalse(self.claimed(asked))
        self.assertEqual(radar.live_claim(thread(asked, yes), CLAIMED_SINCE), yes)
        # The same words after a comment that asked for nothing give nobody the issue.
        self.assertFalse(self.claimed(said("It also fails on Windows.", day="2026-11-25"), yes))

    def test_thanks_guidance_and_a_second_asker_leave_the_claim_standing(self):
        for later in (
            said("Thanks 👍", who="lead", role="MEMBER", day="2026-12-22"),
            said("The tests should stay fast in CI, please.", who="lead", role="MEMBER"),
            said("Is this still available? I could look at it next week.", who="second", day="2026-12-29"),
            said("Good to know, then I'll look at the other one.", who="second"),
            said("Any update on this?", who="reporter", day="2026-12-30"),
        ):
            with self.subTest(later=later["body"]):
                self.assertTrue(self.claimed(self.ask, later))

    def test_many_later_comments_do_not_wear_a_claim_out(self):
        chatter = [said(f"Note {n}", who="lead", role="MEMBER", day="2026-12-21") for n in range(8)]
        self.assertTrue(self.claimed(self.ask, *chatter))

    def test_the_holder_gives_it_back(self):
        for words in (
            "This doesn't work out for me, so I'll leave it for someone else.",
            "My employer won't let me sign the CLA, so I'm releasing this issue for somebody else.",
            "This takes longer than I have, so I'll unassign myself.",
            "Sorry, no time after all. Someone else please.",
            "/unclaim",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(self.ask, said(words, day="2026-12-22")))

    def test_only_the_holder_can_give_it_back(self):
        other = said("I'll leave it for someone else.", who="second", day="2026-12-22")
        self.assertTrue(self.claimed(self.ask, other))

    def test_the_project_saying_that_nobody_holds_it_ends_the_claim(self):
        for words in (
            "We don't assign @asker. Just open a PR and ping me there.",
            "No need to ask, just open a PR.",
            "We keep this one to welcome new people, it is not for robots.",
            "If you only need an issue to fix, I ask you not to work on this.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(self.ask, said(words, who="lead", role="MEMBER", day="2026-12-22")))
                # GitHub reports a maintainer with a private membership as a contributor. A stranger has no say.
                self.assertFalse(self.claimed(self.ask, said(words, who="lead", role="CONTRIBUTOR", day="2026-12-22")))
                self.assertTrue(self.claimed(self.ask, said(words, who="second", day="2026-12-22")))

    def test_where_issues_cannot_be_claimed_a_request_before_or_after_holds_nothing(self):
        bot = {"login": "welcome-bot", "__typename": "User"}
        for words, role in (
            ("We don't assign issues. If you want to work on this, go ahead!", "MEMBER"),
            ("We typically do not assign issues to new people.", "CONTRIBUTOR"),
            ('**You cannot "claim" issues.** People often ask before they begin.', "BOT"),
            ("Thanks for your interest! We do not assign issues. Anyone is free to open a pull request.", "BOT"),
        ):
            rule = said(words, who="lead", role=role, day="2026-11-02")
            if role == "BOT":
                rule = comment(words, createdAt="2026-11-02T12:00:00Z", authorAssociation="CONTRIBUTOR", author=bot)
            with self.subTest(words=words):
                self.assertFalse(self.claimed(rule, self.ask))
                self.assertFalse(self.claimed(self.ask, {**rule, "createdAt": "2026-12-22T12:00:00Z"}))
                # The team working on it is another matter.
                self.assertTrue(self.claimed(rule, said("I'm working on this now.", who="lead", role="MEMBER")))
        # A stranger can't set such a rule.
        self.assertTrue(
            self.claimed(said("They don't say it, but we don't assign issues here.", who="second"), self.ask)
        )

    def test_a_word_about_one_issue_or_one_person_is_no_such_rule(self):
        for words in (
            "This issue cannot be claimed, as someone else is already working on it.",
            "I can't assign you, but you can take it.",
            "We don't assign this to you yet.",
            "You do not need to be assigned to an issue to open a pull request.",
            "The pages are not reserved for members.",
        ):
            bot = comment(words, createdAt="2026-12-10T12:00:00Z", author={"login": "helper[bot]", "__typename": "Bot"})
            with self.subTest(words=words):
                self.assertTrue(self.claimed(bot, self.ask))
                self.assertTrue(self.claimed(said(words, who="lead", role="MEMBER", day="2026-12-10"), self.ask))

    def test_a_bot_can_refuse_a_claim_but_ends_none_otherwise(self):
        def bot(words):
            return comment(
                words, createdAt="2026-12-21T12:00:00Z", author={"login": "github-actions", "__typename": "Bot"}
            )

        self.assertFalse(self.claimed(self.ask, bot("@asker This issue wasn't assigned to you: claim a child issue.")))
        self.assertTrue(self.claimed(self.ask, bot("Just open a PR when you are ready.")))

    def test_the_teams_own_wishes_and_offers_are_not_claims(self):
        for words in (
            "I'd like to add a dark theme. A designer would have to help, though.",
            "I'd love to take a break from the parser, so help is welcome.",
            "I'd like to fix this at some point, help welcome!",
            "I'd be happy to look into a PR if someone writes one.",
            "I can take this if nobody else does.",
            "I'll fix this when I have time.",
            "No idea yet if I will implement it.",
            "Not sure how I will handle this.",
            "I'll take this to the next meeting.",
            "I will take a look.",
            "I'm currently working on a new frontend, so some things have changed.",
        ):
            for role in ("OWNER", "MEMBER", "COLLABORATOR"):
                with self.subTest(words=words, role=role):
                    self.assertFalse(self.claimed(said(words, who="lead", role=role)))
                    history = radar.start_claim_history(thread(said(words, who="lead", role=role)), CLAIMED_SINCE)
                    self.assertIsNone(history["latest_claim_at"])

    def test_the_team_saying_that_it_is_on_it_is_a_claim(self):
        for words in (
            "I'm working on this.",
            "I'm already working on a fix.",
            "I'll take this one.",
            "I'll pick this up.",
            "Taking a look showed the cause. I'll fix it in the next days.",
            "I'm taking this over.",
            "I've started working on this.",
            "I've just opened a draft PR.",
            "On it!",
            "/assign",
            "/take",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.claimed(said(words, who="lead", role="MEMBER")))

    def test_an_offer_from_the_team_counts_once_the_team_accepts_it(self):
        offer = said("I'd be happy to take this on.", who="lead", role="COLLABORATOR")
        self.assertFalse(self.claimed(offer))
        self.assertTrue(self.claimed(offer, said("That would be great!", who="boss", role="MEMBER", day="2026-12-21")))
        self.assertFalse(self.claimed(offer, said("That would be great!", who="second", day="2026-12-21")))

    def test_a_maintainer_opens_a_claimed_issue_to_others(self):
        for words in (
            "@asker hasn't replied, so this is up for grabs again.",
            "No activity for two weeks, unassigning. This is open for anyone again.",
            "This is free again.",
            "Anyone can take this now.",
            "@asker is no longer working on this. Feel free to take it.",
            "Still available if someone else wants it.",
            "I've unassigned @asker, feel free to pick this up.",
            "Reopening this for other contributors.",
            "PRs welcome from anyone.",
            "@asker gave up on this, still looking for someone.",
            # Reworded from threads of the last years.
            "There was no pull request since, so I'm unassigning it to let someone else pick it up.",
            "/unassign @asker",
            "No feedback, unassigning.",
            "Unassigned @asker due to lack of activity.",
            "I've unassigned you, as nothing happened here for months.",
            "The old branch is gone, so this one is up for grabs again.",
            "The French half is open again, tell me when you begin.",
            "Our own roadmap is full, so this is available for anyone to work on.",
            "Anybody can work on it, the sooner the better.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(self.ask, said(words, who="lead", role="MEMBER", day="2026-12-22")))
                self.assertTrue(self.claimed(self.ask, said(words, who="second", day="2026-12-22")))

    def test_a_yes_to_the_person_who_just_asked_leaves_the_issue_with_them(self):
        for words in (
            # Reworded from two threads where the asker opened a pull request after this.
            "@first it looks like you are no longer working on this. @asker, please use the new API.",
            "The last try was years ago, so this one is up for grabs again. Thank you for offering!",
            "Yes, it's free again, go ahead.",
            "Yes, still up for grabs. All yours!",
            "@first is no longer working on this, so it's yours.",
            "Somebody gave up on this before, so please take it.",
            "This is open to anyone, so feel free to work on it.",
            "Anyone can work on this, go ahead!",
            "Sure, this is free again.",
            "Unassigned @first, assigned to you.",
            "@asker this is open for everyone again.",
        ):
            reply = said(words, who="lead", role="MEMBER", day="2026-12-21")
            with self.subTest(words=words):
                self.assertTrue(self.claimed(self.ask, reply))
                first = said("I'd like to work on this.", who="first", day="2026-12-12")
                self.assertTrue(self.claimed(first, self.ask, reply))

    def test_the_same_words_free_the_issue_when_nobody_just_asked(self):
        chat = said("Does this also happen on Windows?", who="second", day="2026-12-21")
        for words in (
            "The last try was years ago, so this one is up for grabs again. Thank you for offering!",
            "Yes, it's free again, go ahead.",
            "This is open to anyone, so feel free to work on it.",
            "Anyone can work on this, go ahead!",
        ):
            with self.subTest(words=words):
                reply = said(words, who="lead", role="MEMBER", day="2026-12-21")
                self.assertFalse(self.claimed(self.ask, chat, reply))

    def test_a_yes_has_to_come_soon_and_must_not_name_the_asker_as_gone(self):
        late = said("This is up for grabs again, feel free to take it.", who="lead", role="MEMBER", day="2026-12-28")
        self.assertFalse(self.claimed(self.ask, late))
        for words in (
            "@asker is no longer working on this. Feel free to take it.",
            "@asker I assume you are no longer on this, so it is up for grabs again. Go ahead, anyone!",
            "@asker I'm unassigning you, this is open to anyone again.",
            "/unassign asker",
            "/unassign asker\nThis is open to anyone again, go ahead.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(self.ask, said(words, who="lead", role="MEMBER", day="2026-12-21")))

    def test_a_strange_row_of_mentions_is_read_quickly(self):
        # Each "-" could belong to the name or to what follows it, and trying both took minutes.
        begun = time.perf_counter()
        self.assertIsNone(radar.SAYS_YES.search("@-" * 36))
        self.assertLess(time.perf_counter() - begun, 1)

    def test_a_late_removal_of_somebody_else_leaves_the_asker_alone(self):
        for words in ("I've unassigned @first, go ahead!", "/unassign first\nGo ahead!"):
            with self.subTest(words=words):
                late = said(words, who="lead", role="MEMBER", day="2026-12-28")
                self.assertTrue(self.claimed(self.ask, late))

    def test_a_bot_between_the_question_and_the_yes_changes_nothing(self):
        bot = said("Thanks for your comment!", who="helper[bot]", day="2026-12-20")
        bot["author"]["__typename"] = "Bot"
        reply = said("Yes, this is up for grabs again.", who="lead", role="MEMBER", day="2026-12-21")
        self.assertTrue(self.claimed(self.ask, bot, reply))

    def test_opening_it_after_the_second_asker_left_frees_it_from_the_first_too(self):
        second = said("I'd like to work on this.", who="second", day="2026-12-21")
        reply = said(
            "@second gave up on this, so it is up for grabs again.", who="lead", role="MEMBER", day="2026-12-22"
        )
        self.assertFalse(self.claimed(self.ask, second, reply))

    def test_a_deadline_takes_the_issue_from_nobody(self):
        words = "Please show a first version by Sunday, or this will be made available to others."
        self.assertTrue(self.claimed(self.ask, said(words, who="lead", role="MEMBER", day="2026-12-22")))

    def test_an_answer_to_the_claimer_opens_nothing(self):
        for words in (
            "Yes, it is still up for grabs, go ahead!",
            "Feel free to send a PR.",
            "PRs are always welcome!",
            "Is this free again, @asker?",
            "If it is up for grabs again I will say so here.",
            "Once this is open for everyone we'll announce it.",
            "I'll unassign you if nothing happens in a month.",
            "Please leave it unassigned for now.",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.claimed(self.ask, said(words, who="lead", role="MEMBER", day="2026-12-22")))

    def test_taking_the_issue_from_one_person_can_give_it_to_the_next(self):
        first = said("I'd like to work on this.", who="first", day="2026-12-12")
        move = said("I've unassigned @first, go ahead!", who="lead", role="MEMBER", day="2026-12-22")
        self.assertEqual(radar.live_claim(thread(first, self.ask, move), CLAIMED_SINCE), move)
        self.assertFalse(self.claimed(first, move))

    def test_a_request_that_was_turned_down_is_not_a_claim(self):
        for words in ("Not yet, the design is still open.", "Not yet, sorry. Go ahead when the design is agreed."):
            with self.subTest(words=words):
                refusal = said(words, who="lead", role="MEMBER", day="2026-12-22")
                self.assertFalse(self.claimed(self.ask, refusal))

    def test_everyday_replies_hand_nothing_over(self):
        for question, words in (
            ("Does this also happen on Windows?", "Please take this to Discord, we don't do support here."),
            ("Does this also happen on Windows?", "Please take this into account when you write the patch."),
            ("Can I use this with v2?", "Of course you can."),
            ("Is the number on the page right?", "Yes, take it with a grain of salt."),
            ("Is the number on the page right?", "Feel free to take this with a grain of salt."),
        ):
            with self.subTest(words=words):
                reply = said(words, who="lead", role="MEMBER", day="2026-12-22")
                self.assertFalse(self.claimed(said(question), reply))

    def test_a_maintainer_hands_the_issue_to_whoever_spoke_before(self):
        # The request has no claim wording of its own; the handover is what gives it away.
        offer = said("I have a patch for the stale status locally, if that helps.")
        for words in (
            "Good plan, feel free to move forward.",
            "@asker, feel free to pick it up. A test would be good.",
            "Thank you, it's yours!",
            "Sure, go ahead.",
            "Yes, take it!",
            "Of course you can take it.",
        ):
            with self.subTest(words=words):
                handover = said(words, who="lead", role="COLLABORATOR", day="2026-12-22")
                self.assertTrue(self.claimed(offer, handover))

    def test_handover_words_need_a_maintainer_and_somebody_else_before_them(self):
        offer = said("I have a patch for the stale status locally, if that helps.")
        stranger = said("Sure, go ahead.", who="second", day="2026-12-22")
        self.assertFalse(self.claimed(offer, stranger))
        # A maintainer answering their own comment hands nothing over.
        own = said("Go ahead and review when you can.", who="lead", role="MEMBER")
        self.assertFalse(self.claimed(said("Opened for tracking.", who="lead", role="MEMBER"), own))
        # "Go ahead and check" asks for a check, not for the work.
        check = said("Go ahead and check whether it still happens on main.", who="lead", role="MEMBER")
        self.assertFalse(self.claimed(offer, check))

    def test_a_claim_older_than_the_window_stays_lapsed_whatever_follows(self):
        old = said("I'd like to work on this.", day="2026-11-08")
        later = said("Thanks 👍", who="lead", role="MEMBER", day="2026-12-30")
        self.assertFalse(self.claimed(old, later))

    def test_bot_comments_neither_claim_nor_clear(self):
        stale = comment(
            "This issue has been automatically marked as stale.",
            createdAt="2026-12-28T00:00:00Z",
            author={"login": "stale[bot]", "__typename": "Bot"},
        )
        self.assertTrue(self.claimed(self.ask, stale))

    def test_live_claim_returns_the_comment_that_gave_the_issue_away(self):
        handover = said("Sure, go ahead.", who="lead", role="MEMBER", day="2026-12-22")
        found = radar.live_claim(thread(self.ask, handover, said("Thanks!", day="2026-12-23")), CLAIMED_SINCE)
        self.assertEqual(found["createdAt"], "2026-12-22T12:00:00Z")
        self.assertIsNone(radar.live_claim(thread(said("Looks like a bug to me.")), CLAIMED_SINCE))

    def test_new_claim_wordings_from_listed_threads(self):
        for words in (
            "I'd like to investigate the flicker and write a test for it.",
            "No pull request so far. i started investigating the header code.",
            "I'm picking this back up, the tests still pass.",
            "I've updated the CL, the new test covers empty names.",
            "Hello, I'd like to look into this issue.",
            "I'm definitely willing to take this on, evenings work best for me.",
            "/claim",
            "/attempt #12",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.claimed(said(words)))

    def test_a_command_ends_at_a_space_a_line_end_or_a_number(self):
        for words in (
            "/claim",
            "  /take  ",
            "Hello!\n/claim #12",
            "/attempt #12\nI have a plan.",
            "/claim I'd write the first section.",
            "/claim#12",
            "/take\r\n",
            ".take-issue",
            "@rustbot claim",
            "/assign @me",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.claimed(said(words)))
                self.assertTrue(self.claimed(said(words, who="lead", role="MEMBER")))
        for words in (
            "items.iter()\n.take(3)",
            "queue\n  .claim(job)",
            "These 404:\n/take/one\n/claim/123",
            "Log is at\n/attempt-1/log.txt",
            "Config:\n.claim.yml",
            "/assign-me.yml",
            "/claims",
            "@second claim that this is fixed is wrong",
            "Comment `/claim` to get it.",
            "> /claim\n\nDoes this work here?",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(said(words)))

    def test_fenced_code_says_nothing(self):
        for words in (
            "To claim it, comment:\n```\n/claim\n```",
            "Use:\n~~~\n/assign\n~~~\nand wait.",
            "```py\n@app claim\n```",
            "```\n# I'm working on this\n",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(said(words)))
        # What stands around the code counts, and three backticks within a line open no block.
        self.assertTrue(self.claimed(said("```\ntrace\n```\nI'd like to work on this.")))
        self.assertTrue(self.claimed(said("I'd like to work on this.\n```\ntrace\n```")))
        self.assertTrue(self.claimed(said("```trace```\nI'd like to work on this.")))

    def test_claims_in_ordinary_words(self):
        for words in (
            "I'd like to contribute to this issue and check the notebooks.",
            "Would love to contribute if you want.",
            "I think I can solve this issue.",
            "Hi, I'd like to finish the remaining item.",
            "/take",
            ".take",
            ".take-issue",
            "/assign-me",
            "@rustbot claim",
            "mind if I take a stab at this?",
            "Working on a fix, PR soon",
            "On it!",
            "PR incoming.",
            "I'd like to add a page about printing. Is that OK with you?",
            "Then I'd be happy to look into the export.",
            "I'm interested in contributing to this feature.",
            "I'd be glad to put together a small PR for it.",
            "If not, can I continue this work?",
            "Can I have this one?",
            "我来做这个",
            "我想试试这个 issue",
            "接单：今天开始",
            "认领这个任务",
            "Quiero trabajar en esto",
            "Posso pegar essa?",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.claimed(said(words)))

    def test_a_claim_in_chinese_works_like_any_other(self):
        ask = said("我来做这个", day="2026-11-25")
        yes = said("Sure thing!", who="lead", role="MEMBER", day="2026-12-22")
        self.assertEqual(radar.live_claim(thread(ask, yes), CLAIMED_SINCE), yes)
        recent = said("认领这个任务", day="2026-12-22")
        row = radar.start_claim_history(thread(recent), CLAIMED_SINCE)
        self.assertEqual(row["latest_claim_at"], "2026-12-22T12:00:00Z")

    def test_help_that_is_not_a_claim(self):
        for words in (
            "I'm happy to help with testing once there is a build.",
            "I can fix it by going back to 2.1.",
            "Please share the log so I can fix this.",
            "I'd like to add that it also fails on Windows.",
            "I'd like to add a read-only use case for kiosks.",
            "I'm interested in working on my own project",
            "I'd be happy to contribute my notes.",
            "I'd like to add more information: it fails on ARM.",
            "I'd love to contribute financially.",
            "Can I have this in the 1.x branch too?",
            "I can fix it locally with a patch.",
            "Somebody has this one already, so I'll work on a different one.",
            "See src/take.py and docs/claim.md",
            "Look at the settings page. On it the button overlaps the text.",
            "欢迎认领",
            "目前没人认领",
            "认领方式：请在下面留言",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(said(words)))

    def test_looking_for_another_issue_does_not_free_this_one(self):
        # The asker moved on because somebody in the team had it already.
        taken = said("A colleague of mine has this on the list.", who="lead", role="MEMBER", day="2026-12-21")
        later = said("Alright, then I'll look for another issue.", day="2026-12-21")
        self.assertTrue(self.claimed(self.ask, taken, later))

    def test_wordings_that_stay_free(self):
        for words in (
            "I'd like to contribute to a project like this some day.",
            "I just started on this project and I am reading the code.",
            "Go ahead and close this if it is not planned.",
            "Is anyone working on this?",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.claimed(said(words)))


class DoneRuleTests(unittest.TestCase):
    """A thread that says the work is finished, said by the team or backed by a merged pull request."""

    def done(self, *comments, pulls=None, **overrides):
        node = thread(*comments, **overrides)
        if pulls is not None:
            node["pulls"] = pulls
        return radar.done_elsewhere(node, UPDATED_SINCE)

    def test_the_team_saying_so_is_enough(self):
        for words, role in (
            ("This no longer reproduces on master.", "MEMBER"),
            ("Shipped in [v0.3.0](https://example.com/releases/v0.3.0).", "OWNER"),
            ("This was already implemented in #17, the docs just don't say so.", "OWNER"),
            ("I think this can be closed.", "COLLABORATOR"),
            ("This looks fixed on main.", "MEMBER"),
            ("Already fixed on `master`: the prop type accepts both.", "MEMBER"),
            ("The split is computed with 64-bit integers now. Suggest closing as fixed.", "MEMBER"),
        ):
            with self.subTest(words=words):
                self.assertTrue(self.done(said(words, who="lead", role=role)))

    def test_somebody_else_saying_so_needs_a_merged_pull_request(self):
        words = said("This seems to already be fixed on `main` by #91, there is a test for it too.")
        self.assertFalse(self.done(words))
        self.assertTrue(self.done(words, pulls={91: "MERGED"}))
        self.assertFalse(self.done(words, pulls={91: "OPEN"}))
        # The timeline is enough when the pull request is linked there.
        linked = {"nodes": [{"source": {"number": 91, "state": "MERGED"}}]}
        self.assertTrue(self.done(words, timelineItems=linked))

    def test_a_closed_pull_request_finished_nothing_even_when_the_team_names_it(self):
        words = said("Implemented in #92.", who="lead", role="MEMBER")
        self.assertFalse(self.done(words, pulls={92: "CLOSED"}))
        self.assertTrue(self.done(words, pulls={92: "MERGED"}))

    def test_part_of_the_work_is_not_the_work(self):
        for words in (
            "Shipped in v1.4.0: the new sidebar. Still open: using it with the keyboard.",
            "Phase one was released in v2.1. Leaving this open for the rest.",
            "This was partially fixed by #90, the Windows path is not yet covered.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.done(said(words, who="lead", role="OWNER"), pulls={90: "MERGED"}))

    def test_news_about_something_else_is_not_a_verdict_on_this_issue(self):
        for words in (
            "By the way, the `E42` crash on start has been fixed in #90.",
            "- The tooltip fix shipped in 3.2.1. This stays open until somebody has tried it on a tablet.",
            "Last week a student picked a task that was already fixed on main.",
            "Switch the log off when no longer needed, that saves space.",
            "The parser was fixed in #90, this one is about the lexer.",
            "This will be closed by #90.",
            "This is not fixed in 2.4.1.",
            "This will be fixed in 2.5.",
            "Closing as completed.",  # and yet the issue is open, so somebody opened it again
        ):
            with self.subTest(words=words):
                self.assertFalse(self.done(said(words, who="lead", role="OWNER"), pulls={90: "MERGED"}))

    def test_looking_ahead_or_inviting_people_is_not_a_verdict(self):
        for words in (
            "Once this is merged in #90 we can start on #45.",
            "This can be closed once somebody adds the tests.",
            "When this is implemented in v3.0 we should document it.",
            "It was resolved by #90, so go ahead!",
            "The API was missing. It landed in #90, so PRs are welcome.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.done(said(words, who="lead", role="MEMBER"), pulls={90: "MERGED"}))

    def test_a_link_to_another_repository_proves_nothing(self):
        here = "https://github.com/owner/repo/issues/1"
        for link, url, done in (
            ("https://github.com/owner/repo/pull/90", here, True),
            ("https://github.com/Owner/Repo/pull/90", here, True),
            ("https://github.com/other/lib/pull/90", here, False),
            ("https://github.com/owner/repo/pull/90", None, False),
        ):
            with self.subTest(link=link, url=url):
                node = said(f"This was fixed by {link}")
                self.assertEqual(self.done(node, pulls={90: "MERGED"}, url=url), done)

    def test_a_question_is_not_a_verdict(self):
        for words in (
            "I wonder if this was fixed by #90.",
            "Could you check whether this is fixed in 2.4.1?",
            "Unless this was already resolved in #90, I can take a look.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.done(said(words, who="lead", role="MEMBER"), pulls={90: "MERGED"}))

    def test_a_reply_that_it_is_still_broken_cancels_the_verdict(self):
        fixed = said("This was released with 5.0 last night.", who="lead", role="OWNER", day="2026-12-01")
        for reply in (
            "It still happens for me on 5.0.1, same steps.",
            "Not fixed here, the window still opens on the wrong screen.",
            "I'm still seeing this after the update.",
        ):
            with self.subTest(reply=reply):
                self.assertFalse(self.done(fixed, said(reply, who="reporter", day="2026-12-05")))
        # "If it still happens" asks; it does not say that it does. A remark by the speaker takes nothing back.
        self.assertTrue(self.done(fixed, said("If it still happens, please open a new issue.", who="second")))
        own_note = said("The old build was broken, 5.0 has it.", who="lead", role="OWNER", day="2026-12-02")
        self.assertTrue(self.done(fixed, own_note))

    def test_the_team_or_whoever_said_done_can_take_it_back(self):
        fixed = said("This has been fixed in v2.1.", who="lead", role="MEMBER", day="2026-12-14")
        for words in (
            "Reopening, the fix was reverted.",
            "The fix was reverted, so this is open again.",
            "Turns out this only covers Linux. PRs welcome for Windows.",
            "This is still needed for the old printers, feel free to take it.",
            "We had to roll that back. Up for grabs again.",
            "Actually this still happens on main.",
            "Help wanted for the Windows part.",
        ):
            for who in ("lead", "boss"):
                with self.subTest(words=words, who=who):
                    later = said(words, who=who, role="MEMBER", day="2026-12-15")
                    self.assertFalse(self.done(fixed, later))
        # The same from a stranger invites nobody, and a question or a condition takes nothing back.
        self.assertTrue(self.done(fixed, said("PRs welcome for Windows.", who="second", day="2026-12-15")))
        self.assertTrue(self.done(fixed, said("Was it reverted?", who="boss", role="MEMBER", day="2026-12-15")))
        later = said("If it is reverted we'll say so here.", who="lead", role="MEMBER", day="2026-12-15")
        self.assertTrue(self.done(fixed, later))

    def test_a_first_version_that_looks_for_testers_is_not_done(self):
        words = "Shipped in v1.4.0 for most printers. **Help wanted: testing** on a label printer."
        self.assertFalse(self.done(said(words, who="lead", role="OWNER")))

    def test_only_the_last_three_human_comments_inside_the_window_count(self):
        fixed = said("Fixed by #90.", who="lead", role="MEMBER", day="2026-12-01")
        chatter = [said(f"Note {n}", who="second", day="2026-12-10") for n in range(3)]
        self.assertFalse(self.done(fixed, *chatter, pulls={90: "MERGED"}))
        old = said("Fixed by #90.", who="lead", role="MEMBER", day="2026-05-01")
        self.assertFalse(self.done(old, pulls={90: "MERGED"}))

    def test_says_done_reports_who_said_it_and_what_backs_it(self):
        node = thread(said("Already fixed by #90.", who="second", day="2026-12-03"))
        node["pulls"] = {90: "MERGED"}
        self.assertEqual(
            radar.says_done(node, UPDATED_SINCE), {"at": "2026-12-03T12:00:00Z", "team": False, "merged": True}
        )
        self.assertIsNone(radar.says_done(thread(said("Looks good to me.")), UPDATED_SINCE))

    def test_the_numbers_to_look_up_are_the_ones_a_done_comment_names(self):
        node = thread(
            said("Related to #5, see also https://github.com/owner/repo/pull/6."),
            said("This was fixed by #7 and #8, not by https://github.com/other/lib/pull/9."),
            timelineItems={"nodes": [{"source": {"number": 8, "state": "MERGED"}}]},
        )
        self.assertEqual(radar.unknown_pull_numbers(node, UPDATED_SINCE), {7})
        text = "See #12, owner/repo#13 and https://github.com/owner/repo/pull/14 but not abc#15x"
        self.assertEqual(radar.pull_numbers(text, {"url": "https://github.com/owner/repo/issues/1"}), [12, 14])
        self.assertEqual(radar.pull_numbers(text, {"url": "https://github.com/owner/other/issues/1"}), [12])
        self.assertEqual(radar.pull_numbers(text), [12])


class WaitRuleTests(unittest.TestCase):
    """The project asking people not to start yet."""

    def waits(self, *comments):
        return radar.told_to_wait(thread(*comments), UPDATED_SINCE) is not None

    def test_the_project_asking_to_wait(self):
        for words, role in (
            ("The upstream release is missing, so you can't really pick this up.", "MEMBER"),
            ("The name of the option needs to be settled first.", "OWNER"),
            ("Please hold off on a pull request until we have seen the prototype.", "COLLABORATOR"),
            ("For now we are blocked on upstream, sorry.", "MEMBER"),
            ("We're waiting for https://github.com/other/lib/pull/31 to land.", "MEMBER"),
            ("The menu part is blocked on #31, sorry.", "OWNER"),
            ("For the menu you should wait till #31 is in.", "COLLABORATOR"),
        ):
            with self.subTest(words=words):
                self.assertTrue(self.waits(said(words, who="lead", role=role)))

    def test_a_stranger_cannot_put_an_issue_on_hold(self):
        for role in ("NONE", "FIRST_TIME_CONTRIBUTOR"):
            with self.subTest(role=role):
                self.assertFalse(self.waits(said("Please hold off, this is blocked on #85.", role=role)))

    def test_a_contributor_holds_a_beginner_issue_but_the_card_names_no_maintainer(self):
        # GitHub reports a maintainer with a private membership as a contributor.
        for words in (
            "Please hold off on a PR for now, this needs a decision first.",
            "For now we are blocked on upstream, sorry.",
            "There is a draft in #41, and we are waiting for changes to it.",
        ):
            with self.subTest(words=words):
                hold = said(words, who="helper", role="CONTRIBUTOR", day="2026-12-14")
                self.assertTrue(self.waits(hold))
                self.assertIsNone(radar.told_to_wait(thread(hold), UPDATED_SINCE, team_only=True))
                lift = "This is unblocked now, feel free to open a PR."
                self.assertFalse(self.waits(hold, said(lift, who="helper", role="CONTRIBUTOR", day="2026-12-15")))
                self.assertFalse(self.waits(hold, said(lift, who="lead", role="MEMBER", day="2026-12-15")))
                self.assertTrue(self.waits(hold, said(lift, who="second", role="CONTRIBUTOR", day="2026-12-15")))
        # An earlier request by the team still makes the note true.
        earlier = said("Please hold off for now.", who="lead", role="MEMBER", day="2026-12-13")
        self.assertIsNotNone(radar.told_to_wait(thread(earlier, hold), UPDATED_SINCE, team_only=True))
        # And a contributor who takes their own request back doesn't take back the team's.
        lift = said("This is unblocked now.", who="helper", role="CONTRIBUTOR", day="2026-12-15")
        self.assertTrue(self.waits(earlier, hold, lift))

    def test_a_contributor_asking_which_way_to_go_does_not_speak_for_the_project(self):
        words = "Which way would you prefer? I'd hold off on the parser, as a rewrite may come."
        self.assertFalse(self.waits(said(words, who="helper", role="CONTRIBUTOR")))

    def test_looking_for_people_or_stepping_back_is_not_a_hold(self):
        for words in (
            "I cannot work on this before summer, so somebody else is welcome to it.",
            "I'm still waiting for someone to send me a sample file.",
            "We're waiting for a volunteer, PRs welcome.",
            "This is no longer blocked by #12, go for it.",
            "This was blocked on #12 but that merged.",
            "Not blocked by #12.",
            "You don't need to hold off, just start.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.waits(said(words, who="lead", role="MEMBER")))

    def test_a_question_next_to_the_request_takes_nothing_away_from_it(self):
        words = "Could you share a prototype first? Please hold off on a pull request until we review it."
        self.assertTrue(self.waits(said(words, who="lead", role="MEMBER")))

    def test_an_invitation_with_an_order_to_work_in_is_not_a_hold(self):
        words = "Help is welcome here. Start after #31 lands, please."
        self.assertFalse(self.waits(said(words, who="lead", role="MEMBER")))

    def test_keeping_a_second_volunteer_off_a_claim_is_the_claim_rules_business(self):
        words = "This one is already assigned to @asker, so please hold off, or we get duplicate work."
        self.assertFalse(self.waits(said(words, who="lead", role="OWNER")))

    def test_questions_and_a_contributors_own_pause_do_not_count(self):
        for words in (
            "Is this blocked on #85?",
            "I'll hold off until you have answered.",
            "Happy to hold off if you prefer another approach.",
            "The door is blocked on this side until the lock is replaced.",
        ):
            with self.subTest(words=words):
                self.assertFalse(self.waits(said(words, who="lead", role="MEMBER")))

    hold = said("Please hold off on this, it is blocked on #12.", who="lead", role="MEMBER", day="2026-12-14")

    def test_the_team_lifts_the_wait(self):
        for words in (
            "This is unblocked now, feel free to open a PR.",
            "#12 is merged, so this is unblocked now.",
            "This is ready to be worked on now.",
            "This is ready for implementation.",
            "No longer blocked, PRs welcome!",
            "You can start on this now.",
            "This is up for grabs again.",
            "This is open for anyone again.",
            "Anyone can take this now.",
            "Good to go now.",
            "We reached consensus, go with option B. PRs welcome.",
            "The API has landed, happy to accept a PR.",
            "No need to wait any more.",
            "Feel free to send a PR.",
            "Feel free to work on this now.",
            "Feel free to pick this up.",
            "Go ahead!",
            "Still available, go for it.",
            # Reworded from threads of the last years.
            "No longer blocked. From today on it is ready to be picked.",
            "The new module brings what was missing, so this should be unblocked.",
            "The first try never got a reply, feel free to take over.",
            "This is still open to work on.",
            "PRs are always welcome!",
        ):
            for who in ("lead", "boss"):
                with self.subTest(words=words, who=who):
                    self.assertFalse(self.waits(self.hold, said(words, who=who, role="MEMBER", day="2026-12-15")))
            with self.subTest(words=words, who="a stranger"):
                self.assertTrue(self.waits(self.hold, said(words, who="second", day="2026-12-15")))

    def test_whoever_asked_to_wait_can_lift_it_whatever_their_role_is_now(self):
        later = said("This is unblocked now.", who="lead", role="NONE", day="2026-12-15")
        self.assertFalse(self.waits(self.hold, later))

    def test_plans_conditions_and_questions_lift_nothing(self):
        for words in (
            "Understood.",
            "Once this is unblocked I'll write here.",
            "Once #12 is merged, feel free to open a PR.",
            "Feel free to open a PR once #12 is merged.",
            "You can start as soon as #12 lands.",
            "This is not ready for implementation yet.",
            "It won't be ready for implementation this month.",
            "This will be unblocked by the next release.",
            "Is this unblocked now?",
            "If it is still up for grabs in May, I'll ask around.",
            "Feel free to open a discussion about it.",
            "Please take this to Discord.",
        ):
            with self.subTest(words=words):
                self.assertTrue(self.waits(self.hold, said(words, who="lead", role="MEMBER", day="2026-12-15")))

    def test_a_beginner_issue_on_hold_leaves_the_list_and_a_help_wanted_one_is_marked(self):
        hold = comment(
            "Please hold off for a week, we meet about it on Friday.",
            createdAt="2026-10-05T00:00:00Z",
            authorAssociation="MEMBER",
            author={"login": "lead", "__typename": "User"},
        )
        nodes = [
            graph_issue(1, comments={"totalCount": 1, "nodes": [hold]}),
            graph_issue(2, labels={"nodes": [{"name": "help wanted"}]}, comments={"totalCount": 1, "nodes": [hold]}),
            graph_issue(3),
        ]

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo("owner/repo", nodes)}}

        result, _ = run_fetch(FakeGitHub(), ["owner/repo"])
        rows = {row["number"]: row for row in result["issues"]}
        self.assertEqual(sorted(rows), [2, 3])
        self.assertIs(rows[2]["wait"], True)
        self.assertNotIn("wait", rows[3])


class WhyUnavailableTests(unittest.TestCase):
    def test_names_the_first_reason_that_applies(self):
        claim = said("I'd like to work on this.")
        cases = (
            ("locked", thread(locked=True)),
            ("bot", thread(author={"login": "renovate[bot]", "__typename": "Bot"})),
            ("assigned", thread(assignees={"totalCount": 1})),
            ("linked_pr", thread(timelineItems={"nodes": [{"source": {"number": 4, "state": "OPEN"}}]})),
            ("claimed", thread(claim)),
            ("done", thread(said("This can be closed.", who="lead", role="MEMBER"))),
            ("stale", issue(updatedAt="2026-01-01T00:00:00Z")),
        )
        for reason, node in cases:
            with self.subTest(reason=reason):
                self.assertEqual(radar.why_unavailable(node, UPDATED_SINCE, CLAIMED_SINCE), reason)
                self.assertFalse(radar.issue_is_available(node, UPDATED_SINCE, CLAIMED_SINCE))
        free = thread(said("Reproduced on main."))
        self.assertIsNone(radar.why_unavailable(free, UPDATED_SINCE, CLAIMED_SINCE))
        self.assertTrue(radar.issue_is_available(free, UPDATED_SINCE, CLAIMED_SINCE))

    def test_without_a_claim_cutoff_claims_are_not_judged(self):
        self.assertIsNone(radar.why_unavailable(thread(said("I'd like to work on this.")), UPDATED_SINCE))

    def test_the_rules_leave_the_issue_they_read_untouched(self):
        node = saved_node(saved("rizinorg/cutter#3269"))
        before = json.dumps(node, sort_keys=True)
        radar.why_unavailable(node, UPDATED_SINCE, CLAIMED_SINCE)
        radar.told_to_wait(node, UPDATED_SINCE)
        radar.closed_pulls(node)
        self.assertEqual(json.dumps(node, sort_keys=True), before)


class TitleRuleTests(unittest.TestCase):
    """Titles that are not tasks: asks for something else, forms nobody filled in, standing threads."""

    def test_titles_that_ask_for_something_other_than_a_change(self):
        for title in (
            "🌟🌟🌟🌟🌟 Reviews Wanted for Chrome and Firefox Stores ",
            "Release test: DipStick:   NanoVNA-FV2-RevC_DipStick-V2.1-t1",
        ):
            with self.subTest(title=title):
                self.assertEqual(radar.not_a_task(title, ["help wanted"]), "ask")

    def test_issue_forms_nobody_filled_in(self):
        for title in (
            "[Installer] Add CHANGE-ME",
            "[ACTION]",
            "[TRIGGER]",
            "[NEW SKILL] skill-name-here",
            "【需求收集】",
        ):
            with self.subTest(title=title):
                self.assertEqual(radar.not_a_task(title, ["good first issue"]), "form")

    def test_standing_threads_by_title(self):
        for title in (
            "⚠ Looking for contributors!",
            "🚨 Looking for maintainer(s)!",
            "Looking for co-maintainers!",
            "Looking for additional maintainers",
            "Looking for collaborators V2",
            "📣 Looking for Code Reviewers",
            "Seeking Collaborators to Participate in the Diverse Development of the RuleGo Project",
            "Wanted: Who is using Open Code Review? Please leave a comment!",
            "Wanted: who’s using go-zero? / 您在使用 go-zero 吗？",
            "Python Developer(s) Needed",
            "Report your benchmark results here!",
            "Please don't open issues about adding settings for very small behavior changes",
        ):
            with self.subTest(title=title):
                self.assertEqual(radar.not_a_task(title, ["help wanted"]), "standing")

    def test_a_beginner_label_on_a_very_long_thread_is_a_standing_thread(self):
        # activist-org/activist#23, "activist Outreach", 42 comments: people say hello, nobody finishes it.
        labels = ["help wanted", "good first issue", "question", "-priority-"]
        self.assertEqual(radar.not_a_task("activist Outreach 👋🚀", labels, 42), "standing")
        self.assertEqual(radar.not_a_task("Asciidoc Techdocs support", ["good first issue"], 74), "standing")
        self.assertIsNone(radar.not_a_task("Asciidoc Techdocs support", ["good first issue"], 39))
        # With a label that names the work it can be a list of small tasks (rust-lang/rust-analyzer#22140).
        labels = ["good first issue", "enhancement"]
        self.assertIsNone(radar.not_a_task("Migrate assists to the new editor", labels, 60))
        # A help wanted thread can be long and still be work.
        self.assertIsNone(radar.not_a_task("Japanese language resources", ["help wanted"], 364))
        # Without the count (an older caller) nothing changes.
        self.assertIsNone(radar.not_a_task("activist Outreach 👋🚀", ["good first issue"]))

    def test_titles_that_look_similar_but_are_work(self):
        for title in (
            '"Community rating" should display how many stars from how many reviews',
            "`tokenizers`: review its 10 test prompts",
            "Review 60 cameras where megapixels disagrees with max_width × max_height",
            "Compatibility reports wanted: run the self-test on your layer",
            "Consider adopting the Open Test Reporting format",
            "update HTTPProxy status reporting documentation",
            "[inputs.whois] Support RDAP lookup",
            "Looking for bad performance samples on Linux",
            "Call for contributions: audio (AudioOut, AudioIn, Ngs2 and codecs)",
            "Automated browser build without references to Node modules needed",
            "Help wanted: Native iOS / iPadOS viewer app",
            "[Feature Request] Determinant Function",
            "[hold] Add tear-out multi-window support to Rove Desktop",
            "Change cursor according to mode in SDL2 frontend",
            "Persist vi undo/redo, dot-repeat and changelist across sessions",
            "Jetway suggested when looking for path",
        ):
            with self.subTest(title=title):
                self.assertIsNone(radar.not_a_task(title, ["help wanted", "enhancement"]), title)

    def test_fetch_counts_the_comments_of_a_beginner_thread(self):
        long_thread = {"totalCount": 42, "nodes": [comment("Hello everybody!"), comment("Welcome!")]}
        nodes = [
            graph_issue(1, title="activist Outreach 👋🚀", comments=long_thread),
            graph_issue(2, title="Fix the date picker"),
        ]

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo("activist-org/activist", nodes)}}

        result, _ = run_fetch(FakeGitHub(), ["activist-org/activist"])
        self.assertEqual([row["number"] for row in result["issues"]], [2])


class ConfigListTests(unittest.TestCase):
    def test_single_issues_can_be_left_out_by_name(self):
        config = {"exclude": {"issues": ["Microsoft/MarkItDown#2386"]}}
        self.assertTrue(radar.is_excluded_issue("microsoft/markitdown", 2386, config))
        self.assertFalse(radar.is_excluded_issue("microsoft/markitdown", 2387, config))
        self.assertFalse(radar.is_excluded_issue("microsoft/markitdown", 2386, {}))

    def test_the_roll_call_for_agents_is_on_the_list(self):
        # microsoft/markitdown#2386, "Autonomous Agents, Unite!", 5 comments: nothing to fix, and no rule sees it.
        config = radar.load_config()
        self.assertTrue(radar.is_excluded_issue("microsoft/markitdown", 2386, config))
        self.assertIsNone(radar.not_a_task("Autonomous Agents, Unite!", ["good first issue"], 5))
        nodes = [graph_issue(2386, title="Autonomous Agents, Unite!"), graph_issue(2400, title="Fix the PDF reader")]

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": graph_repo("microsoft/markitdown", nodes)}}

        result, _ = run_fetch(FakeGitHub(), ["microsoft/markitdown"])
        self.assertEqual([row["number"] for row in result["issues"]], [2400])

    def test_the_bounty_board_is_left_out_with_its_reason_written_down(self):
        config = radar.load_config()
        self.assertTrue(radar.is_excluded("Scottcjn/rustchain-bounties", config))
        self.assertTrue(radar.is_excluded("scottcjn/Rustchain", config))
        text = radar.CONFIG_PATH.read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if '"Scottcjn/*"' in line)
        self.assertIn("#", line, "the entry says why")
        # No rule for the `bounty` label: that decision is the owner's.
        self.assertIsNone(radar.not_a_task("Add a retry to the uploader", ["good first issue", "bounty"]))

    def test_team_first_projects_are_named_in_the_config(self):
        config = radar.load_config()
        self.assertTrue(radar.joins_team_first("hackforla/Website", config))
        self.assertFalse(radar.joins_team_first("owner/repo", config))
        self.assertFalse(radar.joins_team_first("hackforla/website", {}))


class ClosedDoorTests(unittest.TestCase):
    """Projects whose GitHub settings take no pull request from outside the team."""

    def fetch(self, repos):
        answers = dict(repos)

        class FakeGitHub:
            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                names = [name for name in answers if f'name: "{name.split("/")[1]}"' in query]
                return {"data": {f"r{index}": answers[name] for index, name in enumerate(sorted(names))}}

        return run_fetch(FakeGitHub(), sorted(answers))[0]

    def test_reads_the_setting(self):
        self.assertEqual(radar.pull_request_access({}), "open")
        self.assertEqual(radar.pull_request_access({"pullRequestCreationPolicy": "ALL"}), "open")
        self.assertEqual(radar.pull_request_access({"pullRequestCreationPolicy": "COLLABORATORS_ONLY"}), "team")
        self.assertEqual(radar.pull_request_access({"hasPullRequestsEnabled": False}), "off")
        self.assertEqual(radar.pull_request_access({"hasPullRequestsEnabled": True}), "open")

    def test_the_scan_asks_for_it(self):
        query = radar.build_repo_query(["owner/repo"], ["good first issue"], 30)
        self.assertIn("hasPullRequestsEnabled pullRequestCreationPolicy", query)

    def test_the_scan_asks_which_pull_request_is_linked_and_from_where(self):
        query = radar.build_repo_query(["owner/repo"], ["good first issue"], 30)
        self.assertIn(
            "... on ConnectedEvent { isCrossRepository subject { ... on PullRequest { number state } } }", query
        )
        self.assertIn(
            "... on CrossReferencedEvent { isCrossRepository source { ... on PullRequest { number state } } }", query
        )

    def test_closed_projects_leave_the_list_and_are_counted(self):
        result = self.fetch(
            {
                "acme/open": graph_repo("acme/open", [graph_issue(1, repo="acme/open")]),
                "acme/team": graph_repo(
                    "acme/team",
                    [graph_issue(1, repo="acme/team"), graph_issue(2, repo="acme/team")],
                    pullRequestCreationPolicy="COLLABORATORS_ONLY",
                ),
                "acme/off": graph_repo("acme/off", [graph_issue(1, repo="acme/off")], hasPullRequestsEnabled=False),
                # A closed project with nothing to list is not counted as left out.
                "acme/quiet": graph_repo("acme/quiet", [], pullRequestCreationPolicy="COLLABORATORS_ONLY"),
            }
        )
        self.assertEqual(sorted(result["repositories"]), ["acme/open"])
        self.assertEqual([row["repo"] for row in result["issues"]], ["acme/open"])
        self.assertEqual(result["left_out"], {"closed_doors": {"projects": 2, "issues": 3}})
        self.assertNotIn("pr_access", result["repositories"]["acme/open"])

    def test_a_project_whose_guide_says_how_to_join_stays_and_is_marked(self):
        result = self.fetch(
            {
                "hackforla/website": graph_repo(
                    "hackforla/website",
                    [graph_issue(8853, repo="hackforla/website")],
                    pullRequestCreationPolicy="COLLABORATORS_ONLY",
                )
            }
        )
        self.assertEqual(result["repositories"]["hackforla/website"]["pr_access"], "team")
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["left_out"], {"closed_doors": {"projects": 0, "issues": 0}})

    def test_the_allow_list_does_not_mark_a_project_that_is_open(self):
        result = self.fetch(
            {"hackforla/website": graph_repo("hackforla/website", [graph_issue(1, repo="hackforla/website")])}
        )
        self.assertNotIn("pr_access", result["repositories"]["hackforla/website"])

    def test_left_out_sentence(self):
        sentence = radar.left_out_sentence({"closed_doors": {"projects": 34, "issues": 1083}})
        self.assertEqual(
            sentence,
            "Left out at this check: 34 projects that take no pull requests from outside their own team, "
            "with 1,083 issues.",
        )
        one = radar.left_out_sentence({"closed_doors": {"projects": 1, "issues": 1}})
        self.assertEqual(
            one,
            "Left out at this check: 1 project that takes no pull requests from outside its own team, with 1 issue.",
        )
        for missing in (None, {}, {"closed_doors": None}, {"closed_doors": {"projects": 0, "issues": 0}}, []):
            with self.subTest(missing=missing):
                self.assertEqual(radar.left_out_sentence(missing), "")


class RenamedRepositoryTests(unittest.TestCase):
    def test_two_tracked_names_that_answer_as_one_repository_are_listed_once(self):
        renamed = graph_repo("new/name", [graph_issue(1, repo="new/name"), graph_issue(2, repo="new/name")])

        class FakeGitHub:
            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                return {"data": {"r0": renamed, "r1": renamed}}

        result, saved_repos = run_fetch(FakeGitHub(), ["new/name", "old/name"])
        self.assertEqual([row["number"] for row in result["issues"]], [1, 2])
        self.assertEqual(result["repositories"]["new/name"]["open_count"], 2)
        self.assertEqual(saved_repos["fetched"], {"new/name": "new/name", "old/name": "new/name"})

    def test_a_renamed_project_with_closed_doors_is_counted_once(self):
        closed = graph_repo(
            "new/name", [graph_issue(1, repo="new/name")], pullRequestCreationPolicy="COLLABORATORS_ONLY"
        )

        class FakeGitHub:
            def graphql(self, query):
                if "issues(states: OPEN" not in query:
                    return {"data": {}}
                return {"data": {"r0": closed, "r1": closed}}

        result, _ = run_fetch(FakeGitHub(), ["new/name", "old/name"])
        self.assertEqual(result["left_out"], {"closed_doors": {"projects": 1, "issues": 1}})

    def test_a_project_excluded_under_its_new_name_stays_out(self):
        moved = graph_repo("Scottcjn/rustchain-bounties", [graph_issue(1, repo="Scottcjn/rustchain-bounties")])

        class FakeGitHub:
            def graphql(self, query):
                return {"data": {"r0": moved}}

        result, _ = run_fetch(FakeGitHub(), ["old-owner/bounties"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["repositories"], {})


class ThreadPassTests(unittest.TestCase):
    """The second look at issues that passed the core scan: ten comments by number, then the same rules."""

    def test_query_asks_for_the_latest_comments_by_number(self):
        query = radar.build_thread_query([("owner/one", 12), ("other/two", 7)])
        self.assertIn('t0: repository(owner: "owner", name: "one")', query)
        self.assertIn("issue(number: 12)", query)
        self.assertIn('t1: repository(owner: "other", name: "two")', query)
        self.assertIn(f"comments(last: {radar.THREAD_COMMENTS})", query)
        self.assertIn("createdAt body authorAssociation author { login __typename }", query)
        self.assertIn("rateLimit { cost remaining resetAt }", query)
        self.assertEqual(radar.THREAD_COMMENTS, 10)

    def test_lookup_query_groups_numbers_by_repository(self):
        query = radar.build_pull_lookup_query([("owner/one", 12), ("owner/one", 13), ("other/two", 7)])
        self.assertEqual(query.count("repository("), 2)
        self.assertIn("n12: issueOrPullRequest(number: 12) { ... on PullRequest { state } }", query)
        self.assertIn("n13: issueOrPullRequest(number: 13)", query)
        self.assertIn('look1: repository(owner: "other", name: "two") { n7: issueOrPullRequest(number: 7)', query)

    def test_pull_states_skip_issues_and_missing_numbers(self):
        # The shape GitHub gave on 1 January 2027 for a merged pull request, an issue and a number
        # that does not exist: the missing one is null and named in "errors", the rest still answer.
        class FakeGitHub:
            def graphql(self, query):
                return {
                    "data": {"look0": {"n12": {"state": "MERGED"}, "n13": {}, "n14": None}},
                    "errors": [{"type": "NOT_FOUND", "path": ["look0", "n14"]}],
                }

        states = radar.fetch_pull_states(FakeGitHub(), [("owner/one", 12), ("owner/one", 13), ("owner/one", 14)])
        self.assertEqual(states, {("owner/one", 12): "MERGED"})

    def test_a_failed_lookup_gives_no_states(self):
        class FakeGitHub:
            def graphql(self, query):
                raise RuntimeError("502")

        with unittest.mock.patch.object(radar, "log"):
            self.assertEqual(radar.fetch_pull_states(FakeGitHub(), [("owner/one", 12)]), {})

    def test_a_failed_batch_is_tried_in_halves_and_the_rest_is_kept(self):
        wanted = [("owner/repo", number) for number in range(1, 5)]

        class FakeGitHub:
            def __init__(self):
                self.sizes = []

            def graphql(self, query):
                size = query.count("issue(number:")
                self.sizes.append(size)
                if size == 4 or "issue(number: 3)" in query:
                    raise RuntimeError("timeout")
                numbers = [int(part.split(")")[0]) for part in query.split("issue(number: ")[1:]]
                return {
                    "data": {
                        f"t{index}": {"issue": {"comments": {"totalCount": 9, "nodes": [comment(f"about {number}")]}}}
                        for index, number in enumerate(numbers)
                    }
                }

        github = FakeGitHub()
        with unittest.mock.patch.object(radar, "log"):
            threads, _, requests = radar.fetch_threads(github, wanted)
        self.assertEqual(github.sizes, [4, 2, 2])
        self.assertEqual(requests, 3)
        self.assertEqual(sorted(threads), [("owner/repo", 1), ("owner/repo", 2)])
        self.assertEqual(threads[("owner/repo", 1)]["nodes"][0]["body"], "about 1")

    def github(self, threads=None, states=None, closing=None):
        """A GitHub that answers the thread pass and both lookups, and records what it was asked."""
        threads = threads or {}
        states = states or {}
        closing = closing or {}
        test = self

        class FakeGitHub:
            def __init__(self):
                self.thread_queries = []
                self.lookup_queries = []
                self.closing_queries = []

            def graphql(self, query):
                if "closingIssuesReferences" in query:
                    self.closing_queries.append(query)
                    numbers = [int(part.split(")")[0]) for part in query.split("pullRequest(number: ")[1:]]
                    return {"data": {"close0": {f"n{n}": closing.get(n) for n in numbers}}}
                if "issueOrPullRequest(" in query:
                    self.lookup_queries.append(query)
                    numbers = [int(part.split(")")[0]) for part in query.split("issueOrPullRequest(number: ")[1:]]
                    return {"data": {"look0": {f"n{n}": {"state": states[n]} if n in states else {} for n in numbers}}}
                test.assertIn("comments(last: 10)", query)
                self.thread_queries.append(query)
                numbers = [int(part.split(")")[0]) for part in query.split("issue(number: ")[1:]]
                return {
                    "data": {
                        f"t{index}": {"issue": {"comments": threads[number]}} if number in threads else None
                        for index, number in enumerate(numbers)
                    }
                }

        return FakeGitHub()

    def candidates(self, *issues):
        return {"owner/repo": [(node, {"labels": ["good first issue"], "number": node["number"]}) for node in issues]}

    def test_a_claim_hidden_behind_later_comments_is_found(self):
        # The core scan saw the last two comments: a hint and a thank-you. The claim is the fourth from the end.
        seen = [
            said("The parser lives in src/parse.rs.", who="lead", role="MEMBER", day="2026-12-22"),
            said("Thanks!", day="2026-12-23"),
        ]
        full = [
            said("I'd like to work on this.", day="2026-12-20"),
            said("Sure, go ahead.", who="lead", role="MEMBER", day="2026-12-21"),
            *seen,
        ]
        hidden = thread(*seen, number=1)
        hidden["comments"]["totalCount"] = 4
        short = thread(said("Reproduced on main."), number=2)
        candidates = self.candidates(hidden, short)
        github = self.github(threads={1: {"totalCount": 4, "nodes": full}})

        self.assertTrue(radar.issue_is_available(hidden, UPDATED_SINCE, CLAIMED_SINCE))
        report = radar.read_threads(github, candidates, UPDATED_SINCE, CLAIMED_SINCE)

        self.assertEqual([node["number"] for node, _ in candidates["owner/repo"]], [2])
        self.assertEqual(report["left_out"], {"claimed": 1})
        # Only the thread with more comments than the scan read is asked for.
        self.assertEqual((report["asked"], report["answered"], report["requests"]), (1, 1, 1))
        self.assertEqual(len(github.thread_queries), 1)
        self.assertNotIn("issue(number: 2)", github.thread_queries[0])

    def test_an_unanswered_thread_keeps_the_issue(self):
        node = thread(said("Thanks!"), said("Any news?"), number=1)
        node["comments"]["totalCount"] = 9
        candidates = self.candidates(node)
        report = radar.read_threads(self.github(), candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual([found["number"] for found, _ in candidates["owner/repo"]], [1])
        self.assertEqual((report["asked"], report["answered"], report["left_out"]), (1, 0, {}))

    def test_a_github_that_fails_takes_nothing_off_the_list(self):
        node = thread(said("Thanks!"), said("Any news?"), number=1)
        node["comments"]["totalCount"] = 9
        candidates = self.candidates(node)

        class Broken:
            def graphql(self, query):
                raise RuntimeError("502 Bad Gateway")

        with unittest.mock.patch.object(radar, "log"):
            report = radar.read_threads(Broken(), candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual(len(candidates["owner/repo"]), 1)
        self.assertEqual(report["left_out"], {})

    def test_numbers_named_by_done_comments_are_looked_up_once(self):
        fixed = thread(said("This seems to already be fixed on `main` by #91."), number=1)
        tried = thread(said("Implemented in #92."), number=2)
        candidates = self.candidates(fixed, tried)
        github = self.github(states={91: "MERGED", 92: "CLOSED"})

        report = radar.read_threads(github, candidates, UPDATED_SINCE, CLAIMED_SINCE)

        self.assertEqual(len(github.lookup_queries), 1)
        self.assertEqual((report["lookups"], report["requests"]), (2, 1))
        self.assertEqual(report["left_out"], {"done": 1})
        self.assertEqual([node["number"] for node, _ in candidates["owner/repo"]], [2])
        self.assertEqual(candidates["owner/repo"][0][0]["pulls"], {92: "CLOSED"})

    def test_no_lookup_is_sent_when_no_thread_names_a_number(self):
        candidates = self.candidates(thread(said("Reproduced on main."), number=1))
        github = self.github()
        report = radar.read_threads(github, candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual((github.thread_queries, github.lookup_queries, report["requests"]), ([], [], 0))

    @staticmethod
    def would_close(*issues, repo="owner/repo"):
        nodes = [{"number": number, "repository": {"nameWithOwner": repo}} for number in issues]
        return {"closingIssuesReferences": {"nodes": nodes}}

    @staticmethod
    def closed_links(*numbers, by_hand=()):
        nodes = [{"isCrossRepository": False, "source": {"number": n, "state": "CLOSED"}} for n in numbers]
        return {"nodes": [*nodes, *({"subject": {"number": n, "state": "CLOSED"}} for n in by_hand)]}

    def test_only_pull_requests_that_would_have_closed_the_issue_count_as_attempts(self):
        links = self.closed_links(11, 12, 13, 14, 15, 16, by_hand=(17,))
        node = thread(said("Reproduced on main."), number=1, timelineItems=links)
        github = self.github(
            closing={
                11: self.would_close(1),
                12: self.would_close(2, 1),
                13: self.would_close(2),  # for another issue
                14: self.would_close(1, repo="other/fork"),  # for #1 of another repository
                15: self.would_close(),  # only mentions this one
                # 16: no answer
            }
        )
        report = radar.read_threads(github, self.candidates(node), UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual(node["attempts"], {11, 12, 17})
        self.assertEqual(radar.closed_attempts(node), 3)
        self.assertEqual(len(github.closing_queries), 1)
        self.assertEqual(report["lookups"], 7)
        self.assertEqual(report["left_out"], {})

    def test_what_closed_pull_requests_were_for_is_asked_only_from_three_up(self):
        two = thread(said("Reproduced on main."), number=1, timelineItems=self.closed_links(11, 12))
        # Three closed pull requests, but the issue leaves the list, so nobody will see its card.
        ask = said("I'd like to work on this.")
        taken = thread(ask, number=2, timelineItems=self.closed_links(21, 22, 23))
        taken["comments"]["totalCount"] = 1
        github = self.github()
        candidates = self.candidates(two, taken)
        radar.read_threads(github, candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual(github.closing_queries, [])
        self.assertEqual([node["number"] for node, _ in candidates["owner/repo"]], [1])

    def test_a_failed_closing_lookup_gives_no_count_and_keeps_the_issue(self):
        node = thread(said("Reproduced on main."), number=1, timelineItems=self.closed_links(11, 12, 13))
        github = self.github()
        answer = github.graphql

        def fail(query):
            if "closingIssuesReferences" in query:
                raise RuntimeError("502")
            return answer(query)

        github.graphql = fail
        candidates = self.candidates(node)
        with unittest.mock.patch.object(radar, "log"):
            radar.read_threads(github, candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual(radar.closed_attempts(node), 0)
        self.assertEqual(len(candidates["owner/repo"]), 1)

    def test_closing_query_groups_pull_requests_by_repository(self):
        query = radar.build_closing_query([("owner/repo", 12), ("other/two", 7), ("owner/repo", 13)])
        self.assertIn('close0: repository(owner: "owner", name: "repo") { n12: pullRequest(number: 12)', query)
        self.assertIn("n13: pullRequest(number: 13)", query)
        self.assertIn('close1: repository(owner: "other", name: "two") { n7: pullRequest(number: 7)', query)
        self.assertIn("rateLimit", query)

    def test_a_project_left_with_no_issue_leaves_the_candidates(self):
        candidates = self.candidates(thread(said("This can be closed.", who="lead", role="OWNER"), number=1))
        radar.read_threads(self.github(), candidates, UPDATED_SINCE, CLAIMED_SINCE)
        self.assertEqual(candidates, {})

    def test_fetch_runs_the_pass_and_drops_a_project_left_empty(self):
        ask = comment("I'd like to work on this.", createdAt="2026-10-08T00:00:00Z")
        seen = [
            comment("The parser lives in src/parse.rs.", createdAt="2026-10-09T00:00:00Z", authorAssociation="MEMBER"),
            comment("Thanks!", createdAt="2026-10-10T00:00:00Z"),
        ]
        taken = graph_repo("acme/taken", [graph_issue(1, repo="acme/taken", comments={"totalCount": 3, "nodes": seen})])
        free = graph_repo("acme/free", [graph_issue(1, repo="acme/free")])

        class FakeGitHub:
            def graphql(self, query):
                if "comments(last: 10)" in query:
                    return {"data": {"t0": {"issue": {"comments": {"totalCount": 3, "nodes": [ask, *seen]}}}}}
                if "issues(states: OPEN" in query:
                    return {"data": {"r0": free, "r1": taken}}
                return {"data": {}}

        result, _ = run_fetch(FakeGitHub(), ["acme/free", "acme/taken"])
        self.assertEqual(sorted(result["repositories"]), ["acme/free"])
        self.assertEqual([row["repo"] for row in result["issues"]], ["acme/free"])

    def test_a_maintainer_reply_further_up_the_thread_is_seen(self):
        # The last two comments are from users; a member answered three comments earlier.
        users = [comment(f"Same here ({n}).", createdAt=f"2026-10-0{n}T00:00:00Z") for n in (5, 6)]
        reply = comment("Confirmed, a fix is welcome.", createdAt="2026-10-02T00:00:00Z", authorAssociation="MEMBER")

        class FakeGitHub:
            def __init__(self, deep):
                self.deep = deep

            def graphql(self, query):
                if "comments(last: 10)" in query:
                    if not self.deep:
                        raise RuntimeError("502 Bad Gateway")
                    return {"data": {"t0": {"issue": {"comments": {"totalCount": 5, "nodes": [reply, *users]}}}}}
                if "issues(states: OPEN" in query:
                    seen = {"totalCount": 5, "nodes": list(users)}
                    return {
                        "data": {"r0": graph_repo("acme/replied", [graph_issue(1, repo="acme/replied", comments=seen)])}
                    }
                return {"data": {}}

        result, _ = run_fetch(FakeGitHub(deep=True), ["acme/replied"])
        self.assertIs(result["issues"][0]["maintainer_replied"], True)
        # Without an answer from the thread pass the row says what the two comments show.
        with unittest.mock.patch.object(radar, "log"):
            result, _ = run_fetch(FakeGitHub(deep=False), ["acme/replied"])
        self.assertEqual(len(result["issues"]), 1)
        self.assertIs(result["issues"][0]["maintainer_replied"], False)


class IssueRowTests(unittest.TestCase):
    def row(self, node, labels=("good first issue",)):
        return radar.issue_row({"title": "Fix it", **node}, {"labels": list(labels)}, READ, UPDATED_SINCE)

    def closed(self, count):
        return {"nodes": [{"source": {"number": 100 + n, "state": "CLOSED"}} for n in range(count)]}

    def test_counts_the_pull_requests_that_were_closed_without_merging(self):
        self.assertEqual(len(radar.closed_pulls(thread(timelineItems=self.closed(7)))), 7)
        mixed = {
            "nodes": [
                {"source": {"number": 1, "state": "CLOSED"}},
                {"subject": {"number": 1, "state": "CLOSED"}},  # the same pull request, linked twice
                {"source": {"number": 2, "state": "MERGED"}},
                {"source": {"number": 3, "state": "CLOSED"}},
                {"source": {}},  # another issue mentions this one
                None,
            ]
        }
        self.assertEqual(radar.closed_pulls(thread(timelineItems=mixed)), {1, 3})

    def test_pull_requests_in_other_repositories_are_not_counted(self):
        # keploy/keploy#3649 on 1 January 2027: three closed pull requests, all of them in keploy/docs.
        # aquasecurity/trivy#828: two of its own, and one in an unrelated project that only mentions it.
        elsewhere = {"isCrossRepository": True, "source": {"number": 67, "state": "CLOSED"}}
        own = [{"isCrossRepository": False, "source": {"number": n, "state": "CLOSED"}} for n in (5001, 5002)]
        node = thread(timelineItems={"nodes": [*own, elsewhere]})
        self.assertEqual(radar.linked_pulls(node), {5001: "CLOSED", 5002: "CLOSED"})
        self.assertEqual(radar.closed_pulls(node), {5001, 5002})
        only_elsewhere = thread(timelineItems={"nodes": [elsewhere, elsewhere, elsewhere]})
        row = self.row(only_elsewhere)
        self.assertNotIn("closed_prs", row)
        # The older flag keeps its meaning: somebody tried, wherever that was.
        self.assertIs(row["closed_pr"], True)

    def test_a_number_from_another_repository_proves_nothing_about_this_one(self):
        # "#9" in a comment is this repository's #9, not the merged #9 of a fork that mentions the issue.
        fork = {"isCrossRepository": True, "source": {"number": 9, "state": "MERGED"}}
        node = thread(said("This was fixed by #9."), timelineItems={"nodes": [fork]})
        self.assertFalse(radar.done_elsewhere(node, UPDATED_SINCE))
        self.assertEqual(radar.unknown_pull_numbers(node, UPDATED_SINCE), {9})

    def test_the_count_is_written_from_three_attempts_up(self):
        none = self.row(thread())
        self.assertIs(none["closed_pr"], False)
        self.assertNotIn("closed_prs", none)
        for attempts in (set(), {1}, {1, 2}):
            with self.subTest(attempts=attempts):
                row = self.row({**thread(timelineItems=self.closed(7)), "attempts": attempts})
                self.assertIs(row["closed_pr"], True)
                self.assertNotIn("closed_prs", row)
        # Seven links that nobody could tell apart say nothing about how many people tried.
        self.assertNotIn("closed_prs", self.row(thread(timelineItems=self.closed(7))))
        self.assertEqual(self.row({**thread(timelineItems=self.closed(7)), "attempts": {1, 2, 5}})["closed_prs"], 3)

    def test_wait_is_written_only_when_a_maintainer_asked(self):
        hold = said("Please hold off for now, the plan may change.", who="lead", role="MEMBER")
        self.assertIs(self.row(thread(hold), labels=("help wanted",))["wait"], True)
        self.assertNotIn("wait", self.row(thread(said("Reproduced on main."))))
        # The card says "a maintainer", so a contributor's word is not enough for it.
        contributor = said("Please hold off for now, the plan may change.", who="helper", role="CONTRIBUTOR")
        self.assertNotIn("wait", self.row(thread(contributor), labels=("help wanted",)))

    def test_last_comment_is_the_newest_one_by_a_person(self):
        team = said("Thanks, confirmed.", who="lead", role="COLLABORATOR", day="2026-12-20")
        visitor = said("Could this be closed?", who="reader", role="CONTRIBUTOR", day="2026-12-24")
        robot = comment(
            "This issue is stale.",
            createdAt="2026-12-29T12:00:00Z",
            author={"login": "github-actions", "__typename": "Bot"},
        )
        row = self.row(thread(team, visitor, robot))
        self.assertEqual(row["last_comment"], {"at": "2026-12-24T12:00:00Z", "outside": True})
        for role in ("OWNER", "MEMBER", "COLLABORATOR"):
            with self.subTest(role=role):
                answer = said("On the list for 3.0.", who="lead", role=role, day="2026-12-28")
                row = self.row(thread(visitor, answer, robot))
                self.assertEqual(row["last_comment"], {"at": "2026-12-28T12:00:00Z", "outside": False})

    def test_last_comment_is_left_out_when_no_person_wrote(self):
        robot = comment("Labelled.", author={"login": "triage", "__typename": "Bot"})
        self.assertNotIn("last_comment", self.row(thread()))
        self.assertNotIn("last_comment", self.row(thread(robot)))

    def test_a_maintainer_reply_anywhere_in_the_ten_comments_counts(self):
        reply = said("Confirmed, thanks for the report.", who="lead", role="MEMBER", day="2026-12-01")
        later = [said(f"Same here ({n}).", who=f"user{n}", day="2026-12-02") for n in range(9)]
        self.assertIs(self.row(thread(reply, *later))["maintainer_replied"], True)
        self.assertIs(self.row(thread(*later))["maintainer_replied"], False)

    def test_claim_history_is_complete_when_ten_comments_reach_past_the_window(self):
        old = said("Reproduced.", day="2026-11-01")
        recent = [said(f"Note {n}", day="2026-12-20") for n in range(9)]
        node = thread(old, *recent)
        node["comments"]["totalCount"] = 40
        history = radar.start_claim_history(node, CLAIMED_SINCE)
        self.assertEqual(history, {"latest_claim_at": None, "claim_history_complete": True})
        # Ten comments that are all inside the window can hide an earlier claim.
        node = thread(*[said(f"Note {n}", day="2026-12-20") for n in range(10)])
        node["comments"]["totalCount"] = 40
        self.assertIs(radar.start_claim_history(node, CLAIMED_SINCE)["claim_history_complete"], False)


if __name__ == "__main__":
    unittest.main()
