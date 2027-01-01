"""What a run of the refresh workflow decides (scripts/refresh.py): the mode, the live taken list, the deploy.

The schedule has a slot every half hour and GitHub starts them when it likes, so every decision here is made
from the age of the data at a fixed "now", never from which slot the run happens to be.
"""

from __future__ import annotations

import datetime as dt
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import radar
import refresh

SCANNED = "2026-12-20T05:17:00+00:00"
WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def at(hour, minute=0, day=20):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=dt.UTC)


def stamp(hour, minute=0, day=20):
    return at(hour, minute, day).isoformat(timespec="seconds")


def mode(now, scanned_at=SCANNED, checked_at=None, **options):
    return refresh.decide(now, scanned_at, checked_at, **options)[0]


def workflow_step(name, workflow="refresh.yml"):
    """The text of one named step of a workflow."""
    steps = re.split(r"\n      - ", (WORKFLOWS / workflow).read_text(encoding="utf-8"))
    (step,) = [step for step in steps if step.startswith(f"name: {name}\n")]
    return step


def zulu(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def jobs_of(mode, started, minutes, conclusion="failure", extra=()):
    """The jobs of one run as the GitHub API lists them. ``mode`` "" is a run that never got to the decision."""
    ran = {"Set up job", "Decide what this run does", refresh.MODE_STEPS.get(mode), *extra}
    names = ("Set up job", "Decide what this run does", *refresh.MODE_STEPS.values(), refresh.OVERDUE_STEP)
    return [
        {
            "name": "refresh",
            "status": "completed",
            "conclusion": conclusion,
            "started_at": zulu(started),
            "completed_at": zulu(started + dt.timedelta(minutes=minutes)),
            "steps": [
                {"name": name, "status": "completed", "conclusion": "success" if name in ran else "skipped"}
                for name in names
            ],
        }
    ]


def failed(mode, started, minutes=14, conclusion="failure"):
    return refresh.FailedRun(mode, started, started + dt.timedelta(minutes=minutes), conclusion)


class DecideTests(unittest.TestCase):
    def test_a_fresh_scan_needs_nothing_for_fifty_minutes(self):
        self.assertEqual(mode(at(5, 20)), "skip")
        self.assertEqual(mode(at(6, 6)), "skip")
        self.assertEqual(mode(at(6, 7)), "recheck")

    def test_the_recheck_clock_starts_again_at_every_check(self):
        self.assertEqual(mode(at(8, 0), checked_at=stamp(7, 37)), "skip")
        self.assertEqual(mode(at(8, 26), checked_at=stamp(7, 37)), "skip")
        self.assertEqual(mode(at(8, 27), checked_at=stamp(7, 37)), "recheck")

    def test_a_full_refresh_is_due_eight_hours_after_the_last_one(self):
        self.assertEqual(mode(at(13, 16), checked_at=stamp(13, 7)), "skip")
        self.assertEqual(mode(at(13, 17), checked_at=stamp(13, 7)), "full")
        # A check a minute ago does not put a due full refresh off.
        self.assertEqual(mode(at(19, 0), checked_at=stamp(18, 59)), "full")

    def test_a_day_of_half_hour_slots_holds_three_full_refreshes_at_most(self):
        # Every slot runs on time. A full refresh takes 90 minutes, and up to 160 when the weekly scans are in it.
        # It stamps the scan 15 minutes before it ends, and its own recheck 5 minutes before.
        for minutes in (90, 160):
            now = at(0, 7)
            end = now + dt.timedelta(days=3)
            scanned, checked = stamp(20, 0, day=19), stamp(23, 37, day=19)
            full_days, rechecks, oldest = [], 0, dt.timedelta(0)
            while now < end:
                step = mode(now, scanned, checked)
                last = dt.datetime.fromisoformat(checked)
                if step == "full":
                    done = now + dt.timedelta(minutes=minutes)
                    full_days.append(now.date())
                    scanned = (done - dt.timedelta(minutes=15)).isoformat(timespec="seconds")
                    checked = (done - dt.timedelta(minutes=5)).isoformat(timespec="seconds")
                    oldest = max(oldest, done - last)
                    # One slot waits for it to end and the others are dropped (the workflow's concurrency).
                    now = done
                    continue
                if step == "recheck":
                    rechecks += 1
                    checked = now.isoformat(timespec="seconds")
                    oldest = max(oldest, now + dt.timedelta(minutes=15) - last)
                now += dt.timedelta(minutes=30)
            with self.subTest(minutes=minutes):
                self.assertIn(len(full_days), (7, 8))
                for day in set(full_days):
                    self.assertLessEqual(full_days.count(day), 3, day)
                # Between full refreshes the list is checked about once an hour.
                self.assertGreaterEqual(rechecks, 3 * 15)
                # No recheck runs during a full refresh, and the page still never says that the data may be
                # out of date (STALE_AFTER_MS in app.js, 6 hours).
                self.assertLess(oldest, dt.timedelta(hours=5))

    def test_a_late_or_dropped_slot_only_moves_the_work_to_the_next_one(self):
        # GitHub skipped every slot between 06:07 and 11:37: the first run after the gap rechecks.
        self.assertEqual(mode(at(11, 37), checked_at=stamp(6, 7)), "recheck")
        # It skipped a whole night: the first run after it is a full refresh, whatever the clock says.
        self.assertEqual(mode(at(3, 52, day=21), checked_at=stamp(14, 7)), "full")

    def test_data_without_a_usable_scan_time_gets_a_full_refresh(self):
        for scanned in (None, "", "yesterday", "2026-12-20T05:17:00", 5, stamp(12, 0, day=25)):
            with self.subTest(scanned):
                self.assertEqual(mode(at(6), scanned), "full")

    def test_a_check_time_that_cannot_be_trusted_counts_as_no_check(self):
        for checked in ("soon", stamp(23, 0), 7):
            with self.subTest(checked):
                self.assertEqual(mode(at(6, 30), checked_at=checked), "recheck")

    def test_the_run_inputs_force_either_mode(self):
        self.assertEqual(mode(at(5, 20), requested="full"), "full")
        self.assertEqual(mode(at(5, 20), requested="recheck"), "recheck")
        self.assertEqual(mode(at(19, 0), requested="recheck"), "recheck")
        # "auto" and the empty input of a scheduled run both decide by age.
        self.assertEqual(mode(at(5, 20), requested="auto"), "skip")
        self.assertEqual(mode(at(5, 20), requested=""), "skip")

    def test_a_language_subset_is_a_test_run_whatever_else_is_asked(self):
        self.assertEqual(mode(at(5, 20), languages="Rust,Go"), "test")
        self.assertEqual(mode(at(5, 20), languages="Rust", requested="recheck"), "test")
        self.assertEqual(mode(at(5, 20), languages="  "), "skip")

    def test_a_due_full_refresh_waits_for_the_budget_it_needs(self):
        due = at(14, 0)
        self.assertEqual(mode(due, checked_at=stamp(13, 40), points_left=3000), "full")
        self.assertEqual(mode(due, checked_at=stamp(13, 40), points_left=2999), "skip")
        self.assertEqual(mode(due, checked_at=stamp(13, 7), points_left=2999), "recheck")
        self.assertIn(
            "needs 3,000 GraphQL points and the token has 2,999",
            refresh.decide(due, SCANNED, None, points_left=2999)[1],
        )
        # Not knowing the budget holds nothing back, and a run asked for by hand is not held back either.
        self.assertEqual(mode(due, points_left=None), "full")
        self.assertEqual(mode(due, points_left=10, requested="full"), "full")

    def test_a_full_refresh_that_failed_waits_four_hours_and_rechecks_go_on(self):
        # However early it failed: real ones stopped after 25 to 52 minutes.
        for minutes in (1, 26, 52, 89):
            runs = [failed("full", at(13, 37), minutes)]
            with self.subTest(minutes):
                self.assertEqual(mode(at(15, 7), checked_at=stamp(14, 50), failed=runs), "skip")
                self.assertEqual(mode(at(15, 37), checked_at=stamp(14, 37), failed=runs), "recheck")
                self.assertEqual(mode(at(17, 7), checked_at=stamp(16, 7), failed=runs), "recheck")
                self.assertEqual(mode(at(17, 37), checked_at=stamp(17, 7), failed=runs), "full")
        why = refresh.decide(at(15, 7), SCANNED, stamp(14, 50), failed=runs)[1]
        self.assertIn("a full refresh is due, but the last one failed, so the next try is after 17:37 UTC", why)
        # The same when it was cancelled, and when the data has no scan time to go by.
        self.assertEqual(
            mode(at(15, 37), checked_at=stamp(14, 37), failed=[failed("full", at(13, 37), conclusion="cancelled")]),
            "recheck",
        )
        self.assertEqual(mode(at(15, 7), None, failed=runs), "skip")
        self.assertEqual(mode(at(17, 37), None, failed=runs), "full")

    def test_two_rechecks_that_failed_pause_rechecks_and_never_a_full_refresh(self):
        runs = [failed("recheck", at(11, 7)), failed("recheck", at(11, 37))]
        self.assertEqual(
            refresh.decide(at(12, 7), SCANNED, stamp(10, 7), failed=runs),
            ("skip", "the last rechecks failed, so the next try is after 13:51 UTC"),
        )
        # Nor does a site that is behind get another try before that.
        self.assertEqual(mode(at(12, 7), checked_at=stamp(11, 50), site_behind=True, failed=runs), "recheck")
        self.assertEqual(mode(at(12, 7), site_behind=True, failed=runs), "skip")
        # The full refresh is due at 13:17 and starts, pause or not.
        self.assertEqual(mode(at(13, 37), checked_at=stamp(10, 7), failed=runs), "full")
        # A run by hand is not held back by either kind.
        runs.append(failed("full", at(11, 50)))
        for asked in ("full", "recheck"):
            self.assertEqual(mode(at(12, 7), failed=runs, requested=asked), asked)
        self.assertEqual(mode(at(12, 7), failed=runs, languages="Rust"), "test")

    def test_a_site_behind_the_committed_data_is_published_at_once(self):
        self.assertEqual(mode(at(5, 30), site_behind=True), "recheck")
        self.assertEqual(mode(at(5, 30), site_behind=False), "skip")

    def test_the_reason_reads_as_a_sentence(self):
        self.assertEqual(refresh.decide(at(14, 0), SCANNED, None)[1], "the last full scan is 8.7 hours old")
        self.assertEqual(
            refresh.decide(at(7, 0), SCANNED, stamp(6, 7))[1], "the list was last checked against GitHub 53 minutes ago"
        )
        self.assertEqual(
            refresh.decide(at(6, 30), SCANNED, stamp(6, 7))[1],
            "nothing is due, the last check was 23 minutes ago and the last full scan 73 minutes ago",
        )


class FailedRunTests(unittest.TestCase):
    """What an earlier run was, read from its jobs. The run itself has no mode, and its start is the time it was
    created, before it waited behind another one."""

    now = at(15, 0)

    def listed(self, *runs):
        """Runs and their jobs the way GitHub gives them, and the failed ones refresh.py finds in them.

        Each run: (conclusion, created, jobs).
        """
        found = [
            {
                "id": number,
                "status": "completed",
                "conclusion": conclusion,
                "created_at": zulu(created),
                "run_started_at": zulu(created),
                "updated_at": jobs[0]["completed_at"] if jobs else zulu(created + dt.timedelta(minutes=30)),
            }
            for number, (conclusion, created, jobs) in enumerate(runs)
        ]
        self.asked = []

        def read_jobs(number):
            self.asked.append(number)
            return runs[number][2]

        return refresh.failed_runs(found, self.now, read_jobs)

    def test_the_mode_and_the_times_come_from_the_job_that_did_the_work(self):
        # Created at 13:07, it waited 24 minutes behind another run.
        found = self.listed(("failure", at(13, 7), jobs_of("recheck", at(13, 31), 47)))
        self.assertEqual(found, [refresh.FailedRun("recheck", at(13, 31), at(14, 18), "failure")])
        found = self.listed(("failure", at(13, 7), jobs_of("full", at(13, 7), 26)))
        self.assertEqual(found, [refresh.FailedRun("full", at(13, 7), at(13, 33), "failure")])
        found = self.listed(("cancelled", at(13, 7), jobs_of("full", at(13, 7), 80, "cancelled")))
        self.assertEqual([(run.mode, run.conclusion) for run in found], [("full", "cancelled")])

    def test_what_is_no_failed_full_refresh_and_no_failed_recheck(self):
        runs = (
            ("success", at(14, 7), jobs_of("full", at(14, 7), 20, "success")),
            # Replaced by a newer one while it waited: no job, or one without steps.
            ("cancelled", at(14, 7), []),
            (
                "cancelled",
                at(14, 7),
                [{"name": "refresh", "conclusion": "cancelled", "completed_at": zulu(at(14, 20))}],
            ),
            # Stopped before the decision, a test run on a language subset.
            ("failure", at(14, 7), jobs_of("", at(14, 7), 1)),
            # Too long ago.
            ("failure", at(0, 37), jobs_of("full", at(0, 37), 80)),
        )
        self.assertEqual(self.listed(*runs), [])
        # The jobs are only asked for when a run ended badly, and lately.
        self.assertEqual(self.asked, [1, 2, 3])

    def test_a_good_recheck_that_ended_red_to_be_seen_is_told_apart(self):
        found = self.listed(
            ("failure", at(3, 7), jobs_of("recheck", at(3, 7), 14, extra=(refresh.OVERDUE_STEP,))),
            ("failure", at(14, 7), jobs_of("recheck", at(14, 7), 14, extra=(refresh.OVERDUE_STEP,))),
        )
        self.assertEqual([run.mode for run in found], ["overdue", "overdue"])
        # It holds nothing back, and one in twelve hours is enough.
        self.assertIsNone(refresh.full_waits_until(found, self.now))
        self.assertIsNone(refresh.recheck_waits_until(found, self.now, at(2, 0)))
        self.assertTrue(refresh.said_lately(found[:1], at(15, 6)))
        self.assertFalse(refresh.said_lately(found[:1], at(15, 7)))
        self.assertFalse(refresh.said_lately([failed("recheck", at(14, 7)), failed("full", at(14, 7))], self.now))
        # It is still in sight for as long as it counts.
        self.assertGreaterEqual(refresh.LOOK_BACK, refresh.OVERDUE_AGAIN)

    def test_answers_that_make_no_sense_are_left_out(self):
        good = jobs_of("full", at(13, 7), 26)
        broken = (
            None,
            "text",
            ["text"],
            [{**good[0], "steps": None}],
            [{**good[0], "steps": ["text"]}],
            [{**good[0], "started_at": None}],
            [{**good[0], "completed_at": "soon"}],
        )
        run = {"id": 1, "status": "completed", "conclusion": "failure", "updated_at": zulu(at(13, 33))}
        with patch.object(refresh, "log"):
            for jobs in broken:
                with self.subTest(jobs):
                    self.assertEqual(refresh.failed_runs([run], self.now, lambda number, jobs=jobs: jobs), [])
            for other in (None, "text", {}, {**run, "updated_at": "soon"}, {**run, "status": "in_progress"}):
                with self.subTest(other):
                    self.assertEqual(refresh.failed_runs([other], self.now, lambda number: good), [])

            # Jobs that can't be read hide only their own run.
            def read_jobs(number):
                if number == 1:
                    raise URLError("timed out")
                return good

            found = refresh.failed_runs([run, {**run, "id": 2}], self.now, read_jobs)
        self.assertEqual([item.mode for item in found], ["full"])

    def test_the_next_full_refresh_waits_four_hours_from_the_start_of_the_latest_that_failed(self):
        runs = [failed("full", at(11, 30)), failed("full", at(13, 37)), failed("full", at(12, 0))]
        self.assertEqual(refresh.full_waits_until(runs, self.now), at(17, 37))
        self.assertIsNone(refresh.full_waits_until(runs, at(17, 37)))
        # Failed rechecks don't matter, however many and however long.
        rechecks = [failed("recheck", at(13, 7), 95), failed("recheck", at(14, 7), 95)]
        self.assertIsNone(refresh.full_waits_until(rechecks, self.now))
        self.assertIsNone(refresh.full_waits_until([], self.now))

    def test_a_failed_full_refresh_of_more_than_four_hours_still_leaves_two_hours_for_rechecks(self):
        # At the job limit GitHub cancels it. Its four hours were over before it ended.
        for minutes, conclusion in ((241, "failure"), (330, "cancelled")):
            run = failed("full", at(8, 0), minutes, conclusion)
            until = run.ended + dt.timedelta(hours=2)
            with self.subTest(minutes):
                self.assertEqual(refresh.full_waits_until([run], run.ended), until)
                self.assertIsNone(refresh.full_waits_until([run], until))
                self.assertEqual(mode(run.ended, stamp(0, 0), stamp(7, 0), failed=[run]), "recheck")
        # Up to two hours the four from the start are the later ones.
        self.assertEqual(refresh.full_waits_until([failed("full", at(13, 0), 120)], self.now), at(17, 0))
        self.assertEqual(refresh.full_waits_until([failed("full", at(12, 0), 121)], self.now), at(16, 1))

    def test_rechecks_pause_two_hours_after_the_second_failure_since_the_last_check(self):
        last = at(12, 50)
        two = [failed("recheck", at(14, 7)), failed("recheck", at(13, 37))]
        self.assertEqual(refresh.recheck_waits_until(two, self.now, last), at(16, 21))
        self.assertIsNone(refresh.recheck_waits_until(two, at(16, 21), last))
        self.assertIsNone(refresh.recheck_waits_until(two[:1], self.now, last))
        # A check that arrived after the first failure clears it. It may be the work of a run that failed later.
        self.assertIsNone(refresh.recheck_waits_until(two, self.now, at(13, 52)))
        self.assertIsNone(refresh.recheck_waits_until(two, self.now, at(14, 12)))
        # Not counted: a full refresh that failed, and a recheck somebody cancelled.
        for other in (failed("full", at(13, 37)), failed("recheck", at(13, 37), conclusion="cancelled")):
            with self.subTest(other):
                self.assertIsNone(refresh.recheck_waits_until([two[0], other], self.now, last))


class TimelineTests(unittest.TestCase):
    """A week of half-hour slots, each run deciding from the ones before it as GitHub would list them.

    One run at a time: a slot that comes while another run works waits for it, and a newer one replaces it. So
    the run that follows was created before it began to work, sometimes long before.
    """

    DAYS = 7

    def simulate(self, full=(80, "success"), recheck=(14, "success"), points=5000):
        """``full`` and ``recheck``: the minutes each run of that kind takes and how it ends. Under 1,000
        points a recheck ends well and keeps the old list, as radar.recheck() does."""
        start = now = at(0, 7)
        scanned = start - dt.timedelta(hours=9)
        checked, runs, jobs, log = scanned, [], {}, []
        slots = [start + dt.timedelta(minutes=30 * number) for number in range(self.DAYS * 48)]
        while slots:
            waiting = [slot for slot in slots if slot <= now]
            slot = waiting[-1] if waiting else slots[0]
            slots = [later for later in slots if later > slot]
            now = max(now, slot)
            earlier = refresh.failed_runs(runs, now, lambda number, jobs=jobs: jobs[number])
            asks = refresh.full_is_due(now, scanned.isoformat()) and refresh.full_waits_until(earlier, now) is None
            left = points if asks else None
            step = mode(now, scanned.isoformat(), checked.isoformat(), points_left=left, failed=earlier)
            minutes, conclusion = {"full": full, "recheck": recheck, "skip": (1, "success")}[step]
            end, extra = now + dt.timedelta(minutes=minutes), ()
            late = step == "recheck" and refresh.overdue(now, scanned.isoformat(), left)
            if conclusion == "success" and late and not refresh.said_lately(earlier, now):
                conclusion, extra = "failure", (refresh.OVERDUE_STEP,)
            if (conclusion == "success" or extra) and points >= radar.RECHECK_MIN_POINTS:
                checked = {"full": end - dt.timedelta(minutes=5), "recheck": now}.get(step, checked)
                scanned = end - dt.timedelta(minutes=20) if step == "full" else scanned
            number = len(log)
            jobs[number] = jobs_of(step, now, minutes, conclusion, extra)
            runs.append(
                {
                    "id": number,
                    "status": "completed",
                    "conclusion": conclusion,
                    "run_started_at": zulu(slot),
                    "updated_at": zulu(end),
                }
            )
            log.append((step, conclusion))
            now = end
        counts = {}
        for what in log:
            counts[what] = counts.get(what, 0) + 1
        return {key: round(count / self.DAYS, 1) for key, count in counts.items()}

    def test_a_healthy_week(self):
        a_day = self.simulate()
        self.assertEqual({step for step, _ in a_day}, {"full", "recheck", "skip"})
        self.assertTrue(2 <= a_day["full", "success"] <= 3, a_day)
        self.assertGreaterEqual(a_day["recheck", "success"], 15)

    def test_scans_that_keep_failing_leave_the_rechecks_alone(self):
        for minutes in (1, 5, 26, 45, 52, 61, 89):
            a_day = self.simulate(full=(minutes, "failure"))
            with self.subTest(minutes):
                self.assertLessEqual(a_day["full", "failure"], 6)
                self.assertGreaterEqual(a_day["recheck", "success"], 14)
        # Longer than the four hours the next one waits, up to the job limit, where GitHub cancels it.
        for minutes, conclusion in ((241, "failure"), (330, "failure"), (330, "cancelled")):
            a_day = self.simulate(full=(minutes, conclusion))
            with self.subTest(minutes, conclusion=conclusion):
                self.assertLessEqual(a_day["full", conclusion], 4)
                self.assertGreaterEqual(a_day["recheck", "success"], 6)

    def test_rechecks_that_keep_failing_leave_the_full_refresh_alone(self):
        # 47 minutes and more: three deploys that hang for ten minutes each.
        for minutes in (1, 14, 32, 47, 55, 75):
            a_day = self.simulate(recheck=(minutes, "failure"))
            with self.subTest(minutes):
                self.assertGreaterEqual(a_day["full", "success"], 2)
                self.assertLessEqual(a_day["recheck", "failure"], 12)

    def test_a_broken_main_does_not_turn_every_slot_red(self):
        a_day = self.simulate(full=(1, "failure"), recheck=(1, "failure"))
        self.assertLessEqual(a_day["full", "failure"] + a_day["recheck", "failure"], 16)

    def test_too_few_points_at_every_slot_are_seen_and_rechecks_go_on(self):
        # With 900 no list arrives either, so there is a recheck at every slot.
        for points in (2900, 900):
            a_day = self.simulate(points=points)
            with self.subTest(points):
                self.assertNotIn(("full", "success"), a_day)
                # Two mails a day at most, and a red run does not pause the next recheck.
                self.assertTrue(1 <= a_day["recheck", "failure"] <= 2, a_day)
                self.assertGreater(a_day["recheck", "success"], 20)


class Folder(unittest.TestCase):
    """A data folder with three listed issues, and radar pointed at it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        issues = [{"repo": "owner/repo", "number": number} for number in (1, 2, 3)]
        radar.write_json(
            self.root / "data" / "issues.json", {"generated_at": SCANNED, "repositories": {}, "issues": issues}
        )
        for target, value in (
            ("ISSUES_PATH", self.root / "data" / "issues.json"),
            ("SITE_DATA_PATH", self.root / "site" / "data" / "issues.json"),
            ("now_utc", lambda: at(9, 30)),
        ):
            patcher = patch.object(radar, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(refresh, "log")
        self.log = patcher.start()
        self.addCleanup(patcher.stop)

    def taken(self, checked_at, keys=("owner/repo#2",), based_on=SCANNED):
        return {
            "based_on": based_on,
            "checked_at": checked_at,
            "taken": {key: {"reason": "pr", "since": checked_at} for key in keys},
        }

    def local(self):
        path = self.root / "data" / "taken.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def logged(self):
        return " | ".join(str(entry.args[0]) for entry in self.log.call_args_list)

    @staticmethod
    def serving(payload):
        """An opener for a live site that answers every request with ``payload`` (or raises it)."""
        requests = []

        def opener(request):
            requests.append(request.full_url)
            if isinstance(payload, Exception):
                raise payload
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
            return io.BytesIO(body)

        opener.requests = requests
        return opener


class PullTests(Folder):
    def test_a_newer_live_list_for_the_same_scan_replaces_the_one_in_the_checkout(self):
        radar.write_json(self.root / "data" / "taken.json", self.taken(stamp(6, 0), keys=()))
        live = self.taken(stamp(9, 7), keys=("owner/repo#1", "owner/repo#3"))
        opener = self.serving(live)
        result = refresh.pull(opener=opener, stamp="run 42")
        self.assertEqual(result, {"used": True, "site_behind": False})
        self.assertEqual(self.local(), live)
        # From the live site, past the CDN cache, and nowhere else.
        self.assertEqual(opener.requests, ["https://radar.tanbirramim.com/data/taken.json?nocache=run%2042"])

    def test_it_is_used_when_the_checkout_has_no_list_at_all(self):
        live = self.taken(stamp(9, 7))
        self.assertTrue(refresh.pull(opener=self.serving(live))["used"])
        self.assertEqual(self.local(), live)

    def test_an_older_live_list_does_not_replace_a_newer_one(self):
        mine = self.taken(stamp(9, 20), keys=("owner/repo#1",))
        radar.write_json(self.root / "data" / "taken.json", mine)
        result = refresh.pull(opener=self.serving(self.taken(stamp(9, 7))))
        self.assertEqual(result, {"used": False, "site_behind": False})
        self.assertEqual(self.local(), mine)

    def test_a_list_made_from_an_older_scan_is_refused_and_says_the_site_is_behind(self):
        old = self.taken("2026-12-19T20:07:00+00:00", based_on="2026-12-19T17:17:00+00:00")
        result = refresh.pull(opener=self.serving(old))
        self.assertEqual(result, {"used": False, "site_behind": True})
        self.assertIsNone(self.local())
        self.assertIn("not using the live list, it was made from the scan of", self.logged())

    def test_a_list_that_fails_the_strict_check_is_refused_whole(self):
        good = self.taken(stamp(9, 7))
        bad = {
            "an issue that is not listed": {
                **good,
                "taken": {**good["taken"], "other/repo#9": good["taken"]["owner/repo#2"]},
            },
            "a reason nobody knows": {**good, "taken": {"owner/repo#2": {"reason": "hidden", "since": stamp(9, 7)}}},
            "a check in the future": self.taken(stamp(11, 0)),
            "an extra field": {**good, "note": "x"},
            "not an object": ["owner/repo#2"],
            "a scan that cannot be told": {**good, "based_on": "later"},
        }
        for name, live in bad.items():
            with self.subTest(name):
                self.assertEqual(refresh.pull(opener=self.serving(live)), {"used": False, "site_behind": False})
                self.assertIsNone(self.local())

    def test_a_site_that_cannot_be_read_changes_nothing_and_never_raises(self):
        mine = self.taken(stamp(6, 0), keys=())
        radar.write_json(self.root / "data" / "taken.json", mine)
        url = "https://radar.tanbirramim.com/data/taken.json"
        failures = (
            HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"")),
            HTTPError(url, 500, "Server Error", {}, io.BytesIO(b"")),
            URLError("timed out"),
            TimeoutError("timed out"),
            # An answer that stops half way, and one that is not HTTP. Neither is an OSError.
            http.client.IncompleteRead(b'{"based_on":'),
            http.client.BadStatusLine("hello"),
            b'{"based_on": "2026-12-20T05:17',
            b"<html>not json</html>",
            b"[" * 200_000,
            b" " * (refresh.MAX_BYTES + 1),
        )
        for failure in failures:
            with self.subTest(failure if isinstance(failure, Exception) else failure[:20]):
                self.assertEqual(refresh.pull(opener=self.serving(failure)), {"used": False, "site_behind": False})
                self.assertEqual(self.local(), mine)

    def test_without_issue_data_there_is_nothing_to_match(self):
        (self.root / "data" / "issues.json").unlink()
        opener = self.serving(self.taken(stamp(9, 7)))
        self.assertEqual(refresh.pull(opener=opener), {"used": False, "site_behind": False})
        self.assertEqual(opener.requests, [])


class PublishTests(unittest.TestCase):
    def test_who_deploys(self):
        cases = {
            ("full", "true", "false"): True,
            ("full", "false", "false"): True,  # the recheck before the commit was skipped: the scan still goes out
            ("full", "", ""): True,
            ("recheck", "true", "false"): True,
            ("recheck", "false", "false"): False,
            ("recheck", "", "false"): False,  # the recheck step died before it could say
            ("recheck", "false", "true"): True,
            ("skip", "", "true"): False,
            ("test", "", ""): False,
        }
        for (mode_, rechecked, behind), expected in cases.items():
            with self.subTest(mode=mode_, rechecked=rechecked, behind=behind):
                self.assertEqual(refresh.publish_decision(mode_, rechecked, behind)[0], expected)


class LiveTests(Folder):
    def wait(self, rendered, answers, wait=300):
        """Run wait_until_live against a site that gives ``answers`` in turn; returns (result, requests, slept)."""
        slept = []
        clock = [0.0]
        queue = list(answers)
        requests = []

        def opener(request):
            requests.append(request.full_url)
            answer = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(json.dumps(answer).encode("utf-8"))

        def sleep(seconds):
            slept.append(seconds)
            clock[0] += seconds

        result = refresh.wait_until_live(rendered, wait, opener=opener, sleep=sleep, clock=lambda: clock[0], stamp="42")
        return result, requests, slept

    def test_it_is_live_when_the_site_serves_the_same_scan_and_check(self):
        mine = self.taken(stamp(9, 7))
        self.assertTrue(refresh.is_live(mine, dict(mine)))
        self.assertFalse(refresh.is_live(mine, self.taken(stamp(8, 7))))
        self.assertFalse(refresh.is_live(mine, self.taken(stamp(9, 7), based_on="2026-12-19T17:17:00+00:00")))
        for nothing in (None, [], {}, "x"):
            self.assertFalse(refresh.is_live(mine, nothing))
            self.assertFalse(refresh.is_live(nothing, mine))
        # pages.yml renders the committed list: the same scan is enough then.
        self.assertTrue(refresh.is_live(mine, self.taken(stamp(8, 7)), same_check=False))
        self.assertFalse(
            refresh.is_live(mine, self.taken(stamp(9, 7), based_on="2026-12-19T17:17:00+00:00"), same_check=False)
        )

    def test_it_waits_for_the_deploy_to_show_and_asks_past_the_cache_each_time(self):
        mine = self.taken(stamp(9, 7))
        before = self.taken(stamp(8, 7))
        result, requests, slept = self.wait(mine, [before, URLError("reset"), before, mine])
        self.assertTrue(result)
        self.assertEqual(slept, [30, 30, 30])
        self.assertEqual(len(set(requests)), 4)
        self.assertTrue(all("nocache=42-" in url for url in requests))

    def test_it_gives_up_when_the_time_is_over(self):
        result, requests, slept = self.wait(self.taken(stamp(9, 7)), [self.taken(stamp(8, 7))], wait=90)
        self.assertFalse(result)
        self.assertEqual((len(requests), slept), (4, [30, 30, 30]))

    def test_which_attempt_worked(self):
        self.assertEqual(refresh.deploy_attempt(["success", "skipped", "skipped"]), 1)
        self.assertEqual(refresh.deploy_attempt(["failure", "success", "skipped"]), 2)
        self.assertEqual(refresh.deploy_attempt(["failure", "failure", "success"]), 3)
        self.assertIsNone(refresh.deploy_attempt(["failure", "failure", "failure"]))
        self.assertIsNone(refresh.deploy_attempt([]))

    def run_live(self, attempts, handed_over, live, rendered=True):
        if rendered:
            radar.write_json(self.root / "site" / "data" / "taken.json", self.taken(stamp(9, 7)))
        waits = []
        self.compared = []

        def wait_until_live(rendered_list, wait, **options):
            waits.append((wait, options["same_check"]))
            self.compared.append(rendered_list)
            return live

        with (
            patch.object(refresh, "wait_until_live", wait_until_live),
            patch.object(refresh, "print", create=True),
            patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.root / "summary.md")}),
        ):
            code = refresh.main(["live", "--attempts", attempts, "--handed-over", handed_over])
        return code, waits, (self.root / "summary.md").read_text(encoding="utf-8")

    def test_a_deploy_that_worked_is_checked_on_the_live_site(self):
        code, waits, text = self.run_live("failure,success,skipped", "skipped", live=True)
        self.assertEqual((code, waits), (0, [(300, True)]))
        self.assertIn("Deploy: attempt 2 of 3 succeeded.", text)
        self.assertIn(f"Live: the site serves the list checked {stamp(9, 7)}.", text)
        code, _, text = self.run_live("success,skipped,skipped", "skipped", live=False)
        self.assertEqual(code, 1)
        self.assertIn("is **not** serving this run's data after 300 seconds", text)

    def test_after_three_failed_deploys_the_run_waits_for_pages_yml_to_publish_the_commit(self):
        code, waits, text = self.run_live("failure,failure,failure", "success", live=True)
        # Longer, and only the scan has to match: pages.yml renders the committed list.
        self.assertEqual((code, waits), (0, [(900, False)]))
        self.assertIn(
            "no attempt succeeded (failure, failure, failure). pages.yml was started to publish what is committed.",
            text,
        )
        code, _, _ = self.run_live("failure,failure,failure", "success", live=False)
        self.assertEqual(code, 1)

    def test_a_step_that_failed_before_the_deploy_is_handed_over_too(self):
        # The upload or the render failed: no deploy step ran, and there may be no rendered list at all.
        # pages.yml then has to publish the committed scan.
        code, waits, text = self.run_live("skipped,skipped,skipped", "success", live=True, rendered=False)
        self.assertEqual((code, waits), (0, [(900, False)]))
        self.assertEqual(self.compared, [{"based_on": SCANNED, "checked_at": SCANNED}])
        self.assertIn("no attempt succeeded (skipped, skipped, skipped). pages.yml was started", text)

    def test_after_three_failed_deploys_with_nothing_to_hand_over_the_run_fails_at_once(self):
        code, waits, text = self.run_live("failure,failure,failure", "skipped", live=True)
        self.assertEqual((code, waits), (1, []))
        self.assertIn("Nothing new was committed, so the next run simply checks again.", text)
        code, waits, text = self.run_live("failure,failure,failure", "failure", live=True)
        self.assertEqual((code, waits), (1, []))
        self.assertIn("pages.yml could not be started either. Run the Deploy website workflow by hand.", text)


class PlanCommandTests(Folder):
    def plan(self, argv, live, env=None, now=None, points=4000, runs=None, jobs=None, limit=5000):
        output = self.root / "output.txt"
        output.write_text("", encoding="utf-8")
        calls = []

        def read_url_json(url, **options):
            calls.append(url)
            if "api.github.com" in url:
                if runs is None:
                    raise URLError("no network")
                if url.endswith("/jobs"):
                    return {"jobs": jobs[int(url.split("/")[-2])]}
                return {"workflow_runs": runs}
            if isinstance(live, Exception):
                raise live
            return live

        def points_left(github):
            calls.append("points")
            if isinstance(points, Exception):
                raise points
            return points, limit

        # Every variable the command reads is set here: on a runner most of them exist for real.
        settings = {
            "GITHUB_OUTPUT": str(output),
            "GITHUB_STEP_SUMMARY": "",
            "GITHUB_TOKEN": "test-token",
            "ACTIONS_TOKEN": "",
            "GITHUB_RUN_ID": "42",
            "GITHUB_REPOSITORY": "",
            refresh.SWITCH: "",
            **(env or {}),
        }
        with (
            patch.object(refresh, "read_url_json", read_url_json),
            patch.object(radar, "graphql_points", points_left),
            patch.object(radar, "now_utc", return_value=now or at(9, 30)),
            patch.dict(os.environ, settings),
        ):
            self.assertEqual(refresh.main(["plan", *argv]), 0)
        return dict(line.split("=", 1) for line in output.read_text(encoding="utf-8").splitlines()), calls

    def test_a_scheduled_run_reads_the_live_list_first_and_decides_from_it(self):
        outputs, calls = self.plan(["--mode", ""], self.taken(stamp(9, 7)))
        # Checked 23 minutes ago, as the live site says: nothing to do. The checkout alone would say 4 hours.
        self.assertEqual(outputs, {"mode": "skip", "rechecks": "on", "site_behind": "false", "overdue": ""})
        self.assertEqual(calls, ["https://radar.tanbirramim.com/data/taken.json?nocache=42"])
        # Deciding leaves the checkout alone: the pipeline's tests run next, on the committed data.
        self.assertIsNone(self.local())

    def test_when_the_live_list_cannot_be_read_the_run_rechecks(self):
        outputs, _ = self.plan([], URLError("timed out"))
        self.assertEqual(outputs, {"mode": "recheck", "rechecks": "on", "site_behind": "false", "overdue": ""})

    def test_a_site_still_on_the_previous_scan_is_reported(self):
        radar.write_json(self.root / "data" / "taken.json", self.taken(stamp(9, 20), keys=()))
        old = self.taken("2026-12-19T20:07:00+00:00", based_on="2026-12-19T17:17:00+00:00")
        outputs, _ = self.plan(["--mode", "auto"], old)
        self.assertEqual(outputs, {"mode": "recheck", "rechecks": "on", "site_behind": "true", "overdue": ""})

    def test_a_due_full_refresh_checks_the_earlier_runs_and_the_budget(self):
        live = self.taken(stamp(13, 7))
        runs_url = "https://api.github.com/repos/owner/radar/actions/workflows/refresh.yml/runs?per_page=40"
        outputs, calls = self.plan([], live, now=at(14, 0), env={"GITHUB_REPOSITORY": "owner/radar"}, runs=[])
        self.assertEqual(outputs["mode"], "full")
        self.assertEqual(calls[1:], [runs_url, "points"])
        outputs, _ = self.plan([], live, now=at(14, 0), points=1200)
        self.assertEqual(outputs["mode"], "recheck")
        # It failed after 26 minutes. Its mode is in its jobs, and the points are not even asked for.
        run = {"id": 7, "status": "completed", "conclusion": "failure", "updated_at": "2026-12-20T13:03:00Z"}
        outputs, calls = self.plan(
            [],
            live,
            now=at(14, 10),
            runs=[run],
            jobs={7: jobs_of("full", at(12, 37), 26)},
            env={"GITHUB_REPOSITORY": "owner/radar"},
        )
        self.assertEqual(outputs["mode"], "recheck")
        self.assertEqual(calls[1:], [runs_url, "https://api.github.com/repos/owner/radar/actions/runs/7/jobs"])
        # Neither check may stop the refresh when it cannot be made.
        outputs, _ = self.plan([], live, now=at(14, 0), points=RuntimeError("502"), env={"GITHUB_REPOSITORY": "o/r"})
        self.assertEqual(outputs["mode"], "full")

    def test_a_token_that_never_has_the_points_does_not_hold_the_full_refresh_back(self):
        # Without RADAR_TOKEN the workflow's built-in token gets 1,000 points an hour. Waiting for 3,000
        # would end in no full refresh ever again, and green runs all the way.
        live = self.taken(stamp(13, 40))
        self.assertEqual(self.plan([], live, now=at(14, 0), points=999, limit=5000)[0]["mode"], "skip")
        self.assertEqual(self.plan([], live, now=at(14, 0), points=999, limit=None)[0]["mode"], "skip")
        self.assertEqual(self.plan([], live, now=at(14, 0), points=999, limit=1000)[0]["mode"], "full")
        self.assertIn("this token gets 1,000 GraphQL points an hour", self.logged())

    def test_a_full_refresh_overdue_for_lack_of_points_is_said_out_loud(self):
        # Due at 13:17. Twelve hours later the run still rechecks, and its last step ends it red.
        day = {"day": 21}
        live = self.taken(stamp(0, 7, **day))
        page = self.root / "summary.md"
        github = {"env": {"GITHUB_REPOSITORY": "owner/radar", "GITHUB_STEP_SUMMARY": str(page)}, "runs": []}
        outputs, _ = self.plan([], live, now=at(1, 7, **day), points=2900, **github)
        self.assertEqual((outputs["mode"], outputs["overdue"]), ("recheck", ""))
        outputs, _ = self.plan([], live, now=at(1, 17, **day), points=2900, **github)
        self.assertEqual(outputs["mode"], "recheck")
        self.assertEqual(
            outputs["overdue"],
            "The last full scan is 20.0 hours old. A new one needs 3,000 GraphQL points and the token has 2,900 "
            "left. Find out what else uses the points of this token's account.",
        )
        self.assertTrue(page.read_text(encoding="utf-8").endswith("the points of this token's account.\n\n"))
        # A slot with nothing to do stays green, and so does one that can start the full refresh after all.
        outputs, _ = self.plan([], self.taken(stamp(1, 7, **day)), now=at(1, 37, **day), points=2900, **github)
        self.assertEqual((outputs["mode"], outputs["overdue"]), ("skip", ""))
        outputs, _ = self.plan([], live, now=at(1, 37, **day), points=3000, **github)
        self.assertEqual((outputs["mode"], outputs["overdue"]), ("full", ""))
        # The run of 1:17 ended red for it. For twelve hours the next ones only say it on their summary page.
        said = {
            **github,
            "runs": [{"id": 7, "status": "completed", "conclusion": "failure", "updated_at": "2026-12-21T01:31:00Z"}],
            "jobs": {7: jobs_of("recheck", at(1, 17, **day), 14, extra=(refresh.OVERDUE_STEP,))},
        }
        for now, red in ((at(2, 17, **day), False), (at(13, 16, **day), False), (at(13, 17, **day), True)):
            page.write_text("", encoding="utf-8")
            outputs, _ = self.plan([], live, now=now, points=2900, **said)
            with self.subTest(now):
                self.assertEqual((outputs["mode"], outputs["overdue"] != ""), ("recheck", red))
                text = page.read_text(encoding="utf-8")
                self.assertIn("A new one needs 3,000 GraphQL points and the token has 2,900 left.", text)
                self.assertEqual("This run stays green: one in 12 hours ends red for it." in text, not red)
        # Without the earlier runs nobody knows whether it has been said, so the next run that reads them says it.
        outputs, _ = self.plan([], live, now=at(2, 17, **day), points=2900, **{**github, "runs": None})
        self.assertEqual((outputs["mode"], outputs["overdue"]), ("recheck", ""))

    def test_the_repository_variable_switches_off_the_rechecks_and_nothing_else(self):
        page = self.root / "summary.md"
        live = self.taken(stamp(8, 7))

        def plan(switch, now, *argv, points=5000):
            page.write_text("", encoding="utf-8")
            env = {refresh.SWITCH: switch, "GITHUB_STEP_SUMMARY": str(page), "GITHUB_REPOSITORY": "owner/radar"}
            outputs, _ = self.plan(argv, live, now=now, env=env, runs=[], points=points)
            return outputs, page.read_text(encoding="utf-8")

        unknown = 'RADAR_RECHECK has a value Radar does not know, so rechecks stay on. Use "off".'
        for switch, known in (("", True), ("on", True), ("TRUE", True), ("disabled", False), ("of", False)):
            with self.subTest(switch):
                outputs, text = plan(switch, at(9, 30))
                self.assertEqual((outputs["mode"], outputs["rechecks"]), ("recheck", "on"))
                self.assertNotIn("switched off", text)
                self.assertEqual(unknown in text, not known)
        for switch in ("off", " OFF ", "false", "0", "No"):
            with self.subTest(switch):
                outputs, text = plan(switch, at(9, 30))
                self.assertEqual(outputs, {"mode": "skip", "rechecks": "off", "site_behind": "false", "overdue": ""})
                self.assertIn("**skip**: rechecks are switched off by the repository variable RADAR_RECHECK.", text)
                self.assertNotIn(unknown, text)
        # A full refresh goes on, and its summary says that it does without the recheck at its end.
        outputs, text = plan("off", at(13, 17))
        self.assertEqual((outputs["mode"], outputs["rechecks"]), ("full", "off"))
        self.assertIn("RADAR_RECHECK: this run publishes the scan as it is.", text)
        self.assertNotIn("switched off", plan("", at(13, 17))[1])
        # By hand a recheck still works, to see whether it can be switched on again.
        self.assertEqual(plan("off", at(9, 30), "--mode", "recheck")[0]["mode"], "recheck")
        # Too few points for the full refresh are still said out loud.
        outputs, _ = plan("off", at(2, 0, day=21), points=2900)
        self.assertEqual(outputs["mode"], "skip")
        self.assertIn("The last full scan is 20.7 hours old.", outputs["overdue"])

    def test_two_failed_rechecks_pause_the_next_one(self):
        runs = [
            {"id": number, "status": "completed", "conclusion": "failure", "updated_at": f"2026-12-20T{ended}:00Z"}
            for number, ended in ((7, "11:51"), (6, "11:21"))
        ]
        jobs = {7: jobs_of("recheck", at(11, 37), 14), 6: jobs_of("recheck", at(11, 7), 14)}
        env = {"GITHUB_REPOSITORY": "owner/radar"}
        outputs, _ = self.plan([], self.taken(stamp(10, 7)), now=at(12, 7), runs=runs, jobs=jobs, env=env)
        self.assertEqual(outputs["mode"], "skip")
        self.assertIn("the last rechecks failed, so the next try is after 13:51 UTC", self.logged())
        # The live site has a newer check than both: whatever turned them red, the list is fine.
        outputs, _ = self.plan([], self.taken(stamp(11, 40)), now=at(12, 37), runs=runs, jobs=jobs, env=env)
        self.assertEqual(outputs["mode"], "recheck")
        # Runs and jobs are read with the workflow's own token when there is one.
        tokens = []

        def read_url_json(url, token="", **options):
            tokens.append(token)
            return {"jobs": jobs[7]} if url.endswith("/jobs") else {"workflow_runs": runs[:1]}

        with (
            patch.object(refresh, "read_live_taken", return_value=(None, False)),
            patch.object(refresh, "read_url_json", read_url_json),
            patch.object(radar, "graphql_points", return_value=(4000, 5000)),
            patch.object(radar, "now_utc", return_value=at(12, 7)),
            patch.dict(os.environ, {**env, "GITHUB_TOKEN": "pat", "ACTIONS_TOKEN": "workflow", "GITHUB_OUTPUT": ""}),
            patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}),
        ):
            refresh.main(["plan"])
        self.assertEqual(tokens, ["workflow", "workflow"])

    def test_a_forced_mode_and_a_test_run_do_not_ask_for_the_budget(self):
        outputs, calls = self.plan(["--mode", "full"], self.taken(stamp(9, 7)))
        self.assertEqual(outputs["mode"], "full")
        self.assertEqual(len(calls), 1)
        outputs, calls = self.plan(["--languages", "Rust"], self.taken(stamp(9, 7)))
        # A test run leaves the live site alone altogether.
        self.assertEqual((outputs["mode"], calls), ("test", []))

    def test_the_publish_command_writes_the_answer_for_the_workflow(self):
        output = self.root / "output.txt"
        with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(self.root / "s.md")}):
            self.assertEqual(
                refresh.main(["publish", "--mode", "recheck", "--rechecked", "true", "--site-behind", "false"]), 0
            )
            self.assertEqual(refresh.main(["publish", "--mode", "recheck", "--rechecked", "false"]), 0)
        self.assertEqual(output.read_text(encoding="utf-8"), "go=true\ngo=false\n")
        text = (self.root / "s.md").read_text(encoding="utf-8")
        self.assertIn("**0** of the listed issues are taken, last checked against GitHub", text)
        self.assertIn("Deploying: no, the recheck kept the previous list, and the site already shows it.", text)


class WorkflowTests(unittest.TestCase):
    """What refresh.yml has to keep for the rules in refresh.py to hold."""

    def test_a_schedule_runs_here_and_not_in_a_fork(self):
        job = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
        # An event without the repository in it (then the value is empty) still runs, so a payload GitHub
        # changes can't stop the refresh here.
        self.assertIn("    if: ${{ github.event_name != 'schedule' || !github.event.repository.fork }}\n", job)

    def test_one_run_at_a_time_and_none_is_cut_off(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        self.assertIn("\nconcurrency:\n  group: refresh\n  cancel-in-progress: false\n", text)

    def test_the_job_limit_leaves_room_for_the_longest_healthy_run(self):
        # A 90 minute scan, every step that has a limit at that limit, three deploy attempts of ten minutes
        # with their pauses, and the wait for pages.yml. Cut off in between, committed data would not go live.
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        job, *steps = (int(minutes) for minutes in re.findall(r"timeout-minutes: (\d+)", text))
        self.assertGreater(job, 90 + sum(steps) + 3 * 10 + 3 + 15)

    def test_the_steps_later_runs_tell_this_one_by(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        for kind, name in refresh.MODE_STEPS.items():
            self.assertIn(f"if: ${{{{ steps.plan.outputs.mode == '{kind}' }}}}\n", workflow_step(name))
            # Right after the decision, before anything that can fail.
            self.assertLess(text.index(f"- name: {name}\n"), text.index("- name: Test the pipeline\n"))
        # The last step of all. It runs only when every step before it went well, and ends the run red.
        last = workflow_step(refresh.OVERDUE_STEP)
        self.assertTrue(text.endswith(last))
        self.assertIn("if: ${{ steps.plan.outputs.overdue != '' }}\n", last)
        self.assertTrue(last.endswith("exit 1\n"))
        self.assertNotIn("continue-on-error", last)
        # Reading the steps of earlier runs needs this permission.
        self.assertIn("\n      actions: write\n", text)

    def test_the_switch_reaches_the_decision_and_the_recheck_of_a_full_refresh(self):
        plan = workflow_step("Decide what this run does")
        self.assertIn(f"{refresh.SWITCH}: ${{{{ vars.{refresh.SWITCH} }}}}\n", plan)
        step = workflow_step("Check the listed issues again")
        self.assertIn(
            "if: ${{ steps.plan.outputs.mode == 'recheck' || "
            "(steps.plan.outputs.mode == 'full' && steps.plan.outputs.rechecks == 'on') }}\n",
            step,
        )

    def test_only_its_own_input_lifts_the_limit_of_a_recheck(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        step = workflow_step("Check the listed issues again")
        self.assertIn("${{ inputs.hide_any_number && '--hide-any-number' || '' }}", step)
        self.assertIn("run: python scripts/radar.py recheck $HIDE_ANY_NUMBER\n", step)
        self.assertNotIn("inputs.force", step)
        self.assertEqual(text.count("inputs.hide_any_number"), 1)

    def test_a_run_that_waited_starts_from_main_as_it_is_now(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        self.assertIn("run: git pull --ff-only\n", workflow_step("Start from the tip of the branch"))
        self.assertLess(text.index("uses: actions/checkout"), text.index("- name: Start from the tip of the branch"))
        self.assertLess(text.index("- name: Start from the tip of the branch"), text.index("refresh.py plan"))

    def test_a_recheck_deploys_the_code_main_has_when_it_deploys(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        step = workflow_step("Catch up with main")
        self.assertIn("steps.publish.outputs.go == 'true' && steps.plan.outputs.mode == 'recheck'", step)
        self.assertIn("run: git pull --ff-only ||", step)
        # Before the last render, or the pages would still be made by the older code.
        self.assertLess(text.index("- name: Catch up with main"), text.index("- name: Render the site from HEAD"))

    # The workflow runs on Linux. On a Windows runner "bash" can be the one of an empty WSL.
    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "needs bash on Linux or macOS")
    def test_a_merge_during_the_deploy_is_handed_to_pages_yml(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        step = workflow_step("Hand over to pages.yml if main moved")
        self.assertIn("steps.publish.outputs.go == 'true' && steps.handover.outcome != 'success'", step)
        self.assertLess(text.index("- id: deploy3"), text.index("- name: Hand over to pages.yml if main moved"))
        # Run the script of the step with git and gh stood in for.
        script = re.sub(r"(?m)^ {10}", "", re.split(r"run: \|\n", step)[1].split("\n      #")[0])
        for head, tip, expected in (("aaa", "aaa", ""), ("aaa", "bbb", "gh workflow run pages.yml --ref main\n")):
            fakes = (
                f'git() {{ case "$*" in "rev-parse HEAD") echo {head};; "rev-parse FETCH_HEAD") echo {tip};; esac; }}\n'
                'gh() { echo "gh $*"; }\n'
            )
            done = subprocess.run(
                ["bash", "-e", "-c", fakes + script],
                capture_output=True,
                text=True,
                check=True,
                env={"PATH": os.environ["PATH"], "GITHUB_REF_NAME": "main"},
            )
            said = [line for line in done.stdout.splitlines(keepends=True) if line.startswith("gh ")]
            with self.subTest(tip=tip):
                self.assertEqual("".join(said), expected)

    def test_a_merge_deploy_and_the_digest_start_from_the_list_of_the_live_site(self):
        for workflow, then in (
            ("pages.yml", "scripts/radar.py render"),
            ("weekly-digest.yml", "scripts/weekly_digest.py\n"),
        ):
            with self.subTest(workflow):
                text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
                step = workflow_step("Use the taken list of the live site", workflow)
                self.assertRegex(step, r"\n        run: python3? scripts/refresh\.py pull$")
                self.assertLess(text.index("scripts/refresh.py pull"), text.rindex(then))

    def test_a_merge_that_changes_what_a_page_is_made_from_is_deployed(self):
        block = re.search(r"    paths:\n((?:      - .*\n)+)", (WORKFLOWS / "pages.yml").read_text(encoding="utf-8"))
        patterns = re.findall(r'- "(.*)"', block.group(1))

        def deploys(path):
            # As GitHub reads the list: ** crosses folders, * does not, and the last line that fits decides.
            answer = False
            for pattern in patterns:
                parts = re.split(r"(\*\*|\*)", pattern.lstrip("!"))
                expression = "".join({"**": ".*", "*": "[^/]*"}.get(part) or re.escape(part) for part in parts)
                if re.fullmatch(expression, path):
                    answer = not pattern.startswith("!")
            return answer

        root = WORKFLOWS.parent.parent
        made_from = [
            *(path for path in root.glob("scripts/*.py") if not path.name.startswith("test_")),
            *root.glob("scripts/pages/*.py"),
            *root.glob("data/**/*.json"),
            *root.glob("guide/*.md"),
            root / "scripts" / "config.toml",
            root / "site" / "assets" / "app.js",
        ]
        self.assertGreater(len(made_from), 40)
        for path in made_from:
            name = path.relative_to(root).as_posix()
            with self.subTest(name):
                self.assertTrue(deploys(name))
        for name in (
            "scripts/test_radar.py",
            "scripts/site_home.test.mjs",
            "README.md",
            "docs/data.md",
            "issues/README.md",
        ):
            with self.subTest(name):
                self.assertFalse(deploys(name))

    def test_only_a_full_refresh_commits(self):
        self.assertIn("if: ${{ steps.plan.outputs.mode == 'full' }}\n", workflow_step("Commit updated data"))
        pushes = [
            line for line in (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8").splitlines() if "git push" in line
        ]
        self.assertEqual(len(pushes), 1)

    def test_three_deploy_attempts_then_pages_yml_then_a_look_at_the_live_site(self):
        text = (WORKFLOWS / "refresh.yml").read_text(encoding="utf-8")
        attempts = re.findall(r"- id: (deploy\d?)\n(.*?)(?=\n      (?:- |#))", text, re.DOTALL)
        self.assertEqual([name for name, _ in attempts], ["deploy", "deploy2", "deploy3"])
        for _, step in attempts:
            # Without it the first failure ends the job and the later attempts never start.
            self.assertIn("continue-on-error: true", step)
        last_resort = workflow_step("Last resort, start pages.yml")
        for name in ("deploy", "deploy2", "deploy3"):
            self.assertIn(f"steps.{name}.outcome != 'success'", last_resort)
            self.assertIn(f"steps.{name}.outcome", workflow_step("Check that the site serves this run's data"))
        # Steps before the deploy can fail too, and committed data then still has to go out.
        self.assertIn("!cancelled()", last_resort)
        self.assertIn("run: gh workflow run pages.yml", last_resort)
        self.assertLess(text.index("Last resort, start pages.yml"), text.index("Check that the site serves"))


class FeedTtlScheduleTests(unittest.TestCase):
    def test_a_reader_that_waits_one_ttl_finds_a_newer_check(self):
        # A recheck is due refresh.RECHECK_AFTER after the last one and then waits for the next cron slot at
        # most. The ttl covers that, and stays well under the gap between two full scans, which bring the
        # new issues a feed is read for.
        workflow = WORKFLOWS / "refresh.yml"
        match = re.search(r'cron:\s*"([\d,]+) \* \* \* \*"', workflow.read_text(encoding="utf-8"))
        self.assertIsNotNone(match, "refresh.yml cron changed shape, update FEED_TTL_MINUTES too")
        minutes = sorted(int(minute) for minute in match.group(1).split(","))
        slot_gap = max((b - a) % 60 or 60 for a, b in zip(minutes, minutes[1:] + minutes[:1], strict=True))
        ttl = dt.timedelta(minutes=radar.FEED_TTL_MINUTES)
        self.assertGreaterEqual(ttl, refresh.RECHECK_AFTER + dt.timedelta(minutes=slot_gap))
        self.assertLessEqual(ttl, refresh.FULL_AFTER / 2)
        self.assertEqual(radar.FEED_TTL_MINUTES, 120)


if __name__ == "__main__":
    unittest.main()
