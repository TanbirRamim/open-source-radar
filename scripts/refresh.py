"""What one run of the refresh workflow does (.github/workflows/refresh.yml), decided here and tested.

GitHub starts scheduled runs hours late and drops some, so the workflow has a slot every half hour and each
run asks this script what is due. The answer comes from the age of the data, never from the clock:

    python scripts/refresh.py plan      # first step: a full refresh, a recheck of the listed issues, or nothing
    python scripts/refresh.py pull      # bring the taken list the live site was built with into data/
    python scripts/refresh.py publish   # after the work: is there something new to deploy
    python scripts/refresh.py live      # after the deploy: is this run's data what the site serves

A full refresh searches GitHub again and commits the result. A recheck (``radar.py recheck``) only looks the
listed issues up again and commits nothing: its list, data/taken.json, is deployed with the site, and the
next run and the deploy after a merge (pages.yml) read it back from the live site with ``pull``. The list is
used only when it was made from the scan in the checkout and passes radar.taken_problem.

Standard library only, like the rest of the pipeline.
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import radar
from pages.common import SITE_URL

# A full refresh when the last one is this old. Two of them are then more than 8 hours apart, which is at
# most three data commits on main in a day.
FULL_AFTER = dt.timedelta(hours=8)
# A recheck when the list was last looked at this long ago. With a slot every 30 minutes that is one an hour.
RECHECK_AFTER = dt.timedelta(minutes=50)
# A full refresh costs about 2,720 GraphQL points and the recheck before its commit about 250. Started with
# less, its last batches would hit the rate limit and the projects in them would get no scan. It runs for
# an hour or more, so the hourly limit starts afresh on the way.
FULL_MIN_POINTS = 3000
# Too few points at every slot would hold the full refresh back for ever, with green runs all the way. Once it
# is this long overdue, a recheck run ends red after its work, so that somebody looks at the token. Every red
# run is a mail to the owner, so the ones after it stay green for OVERDUE_AGAIN and say it on their summary page.
OVERDUE_AFTER = dt.timedelta(hours=12)
OVERDUE_AGAIN = dt.timedelta(hours=12)
# After a full refresh that failed, however early, the next one waits this long, counted from its start, and
# rechecks go on. A fault that repeats then costs one long run every few hours and not one at every slot. One
# that took longer than that itself still leaves FULL_PAUSE after its end, or no recheck would get a turn.
FULL_COOLDOWN = dt.timedelta(hours=4)
FULL_PAUSE = dt.timedelta(hours=2)
# After two rechecks in a row that failed, the schedule tries the next one only this long after the latest. It
# never holds a full refresh back: that one may well work, and it makes a new list of its own.
RECHECK_PAUSE = dt.timedelta(hours=2)
# How far back failed runs are looked at: far enough to find the last one that said OVERDUE_STEP. That is also
# longer than FULL_COOLDOWN and a full refresh, and than two pauses.
LOOK_BACK = OVERDUE_AGAIN
# How an earlier run is told apart: refresh.yml has one step with each of these names, and a run goes through
# the one for its mode right after the decision. The jobs of a run list the steps that ran. They also carry the
# time the work began; the run itself has only the time it was created, before it waited behind another one.
MODE_STEPS = {"full": "This run is a full refresh", "recheck": "This run is a recheck"}
# The last step of a run that did its work and ends red only to be seen (OVERDUE_AFTER). Not a failed recheck.
OVERDUE_STEP = "Fail if the full refresh is long overdue"
# The repository variable that switches the rechecks off: the hourly ones, and the one at the end of a full
# refresh, which then publishes the scan as it is. Not set means on, and so does a value that is in neither list.
SWITCH = "RADAR_RECHECK"
SWITCH_OFF = ("off", "false", "0", "no")
SWITCH_ON = ("", "on", "true", "1", "yes")
# A time stamp a little ahead of this machine's clock is clock skew; further ahead it is not a time to trust.
CLOCK_SKEW = dt.timedelta(minutes=10)
TIMEOUT = 30
# The live taken list is a few kilobytes. Anything far bigger is not that file.
MAX_BYTES = 2_000_000
API = "https://api.github.com"
WORKFLOW = "refresh.yml"

Fetch = Callable[[Any], Any]


class FailedRun(NamedTuple):
    """An earlier run that ended badly, with the times its job really started and ended.

    ``mode`` is "full" or "recheck" for one that failed or was cancelled, and "overdue" for a recheck that did
    all its work and ended red only to be seen (OVERDUE_STEP).
    """

    mode: str
    started: dt.datetime
    ended: dt.datetime
    conclusion: str


def log(message: str) -> None:
    print(f"[refresh] {message}", file=sys.stderr, flush=True)


def summary(line: str) -> None:
    """One line on the run's summary page (no-op outside GitHub Actions)."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{line}\n\n")


def parse_time(value: Any) -> dt.datetime | None:
    """An ISO timestamp with a time zone as a datetime, else None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def age_words(age: dt.timedelta) -> str:
    """'40 minutes' or '7.5 hours', for the log and the run summary."""
    minutes = max(0, int(age.total_seconds() // 60))
    if minutes < 120:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    return f"{minutes / 60:.1f} hours"


def full_is_due(now: dt.datetime, scanned_at: Any) -> bool:
    """True when the scan in the checkout is old enough for a new one, or has no usable time at all."""
    scanned = parse_time(scanned_at)
    return scanned is None or scanned > now + CLOCK_SKEW or now - scanned >= FULL_AFTER


def decide(
    now: dt.datetime,
    scanned_at: Any,
    checked_at: Any,
    *,
    requested: str = "auto",
    languages: str = "",
    site_behind: bool = False,
    points_left: int | None = None,
    failed: Iterable[FailedRun] = (),
    rechecks: bool = True,
) -> tuple[str, str]:
    """What this run does, and why in a sentence: "full", "recheck", "skip" or "test".

    ``scanned_at`` is ``generated_at`` of data/issues.json and ``checked_at`` the time of the last recheck.
    ``requested`` is the workflow's mode input; anything but "full" and "recheck" means decide by age, as a
    scheduled run does. ``languages`` marks a test run on a language subset, which collects and stops.
    ``site_behind``: the live site still shows an older scan than the committed one, so a deploy went
    missing. ``points_left``, ``failed`` (see failed_runs) and ``rechecks`` (False when SWITCH says so) can
    only hold work back, never start it. A run asked for by hand is never held back.
    """
    if languages.strip():
        return "test", "a test run on a language subset, which does not commit or deploy"
    if requested in ("full", "recheck"):
        return requested, "asked for in the run's inputs"
    failed = list(failed)
    scanned = parse_time(scanned_at)
    usable = scanned is not None and scanned <= now + CLOCK_SKEW
    held = ""
    if full_is_due(now, scanned_at):
        again = full_waits_until(failed, now)
        if again is not None:
            held = f"; a full refresh is due, but the last one failed, so the next try is after {again:%H:%M} UTC"
        elif usable and points_left is not None and points_left < FULL_MIN_POINTS:
            held = (
                f"; a full refresh is due, but it needs {FULL_MIN_POINTS:,} GraphQL points and the token has "
                f"{points_left:,} left"
            )
        elif usable:
            return "full", f"the last full scan is {age_words(now - scanned)} old"
        else:
            return "full", "data/issues.json has no usable scan time"
    if not usable:
        return "skip", f"data/issues.json has no usable scan time{held}"
    if not rechecks:
        return "skip", f"rechecks are switched off by the repository variable {SWITCH}{held}"
    checked = parse_time(checked_at)
    last = max(scanned, checked) if checked is not None and checked <= now + CLOCK_SKEW else scanned
    if now - last >= RECHECK_AFTER:
        why = f"the list was last checked against GitHub {age_words(now - last)} ago"
    elif site_behind:
        why = "the live site shows an older scan than the committed data"
    else:
        return (
            "skip",
            f"nothing is due, the last check was {age_words(now - last)} ago and the last full scan "
            f"{age_words(now - scanned)} ago{held}",
        )
    again = recheck_waits_until(failed, now, last)
    if again is not None:
        return "skip", f"the last rechecks failed, so the next try is after {again:%H:%M} UTC{held}"
    return "recheck", f"{why}{held}"


def overdue(now: dt.datetime, scanned_at: Any, points_left: int | None) -> str:
    """What to say when too few GraphQL points have held the full refresh back for OVERDUE_AFTER, else ""."""
    scanned = parse_time(scanned_at)
    if points_left is None or points_left >= FULL_MIN_POINTS or scanned is None:
        return ""
    age = now - scanned
    if age < FULL_AFTER + OVERDUE_AFTER:
        return ""
    return (
        f"The last full scan is {age_words(age)} old. A new one needs {FULL_MIN_POINTS:,} GraphQL points and the "
        f"token has {points_left:,} left. Find out what else uses the points of this token's account."
    )


def said_lately(failed: Iterable[FailedRun], now: dt.datetime) -> bool:
    """Whether a run already ended red for an overdue full refresh in the last OVERDUE_AGAIN.

    The time of the last check can't tell. With very few points left a recheck keeps the old list, so that
    time stands still, and every run would look like the first one.
    """
    return any(run.mode == "overdue" and now - run.started < OVERDUE_AGAIN for run in failed)


def failed_run(jobs: Iterable[Any]) -> FailedRun | None:
    """What a run that did not succeed was, from its jobs as the GitHub API lists them.

    None for a run that never got to work (replaced while it waited, or stopped before the decision), and for
    a test run.
    """
    for job in jobs:
        if not isinstance(job, dict):
            continue
        ran = {
            step.get("name")
            for step in job.get("steps") or []
            if isinstance(step, dict) and step.get("conclusion") not in (None, "skipped")
        }
        mode = next((mode for mode, name in MODE_STEPS.items() if name in ran), None)
        if OVERDUE_STEP in ran:
            mode = "overdue"
        started, ended = parse_time(job.get("started_at")), parse_time(job.get("completed_at"))
        if mode is not None and started is not None and ended is not None:
            return FailedRun(mode, started, ended, str(job.get("conclusion")))
    return None


def failed_runs(runs: Iterable[Any], now: dt.datetime, read_jobs: Callable[[Any], Iterable[Any]]) -> list[FailedRun]:
    """The full refreshes and rechecks that ended badly in the last LOOK_BACK.

    ``runs`` are workflow runs as the GitHub API lists them, and ``read_jobs`` gets the jobs of one by its id.
    It is asked only for a run that ended badly. One whose jobs can't be read is left out.
    """
    found = []
    for run in runs:
        if not isinstance(run, dict) or run.get("status") != "completed":
            continue
        ended = parse_time(run.get("updated_at"))
        if run.get("conclusion") in ("success", "skipped") or ended is None or now - ended > LOOK_BACK:
            continue
        try:
            earlier = failed_run(read_jobs(run.get("id")))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            log(f"plan: could not read the jobs of run {run.get('id')}: {error}")
            continue
        if earlier is not None:
            found.append(earlier)
    return found


def full_waits_until(failed: Iterable[FailedRun], now: dt.datetime) -> dt.datetime | None:
    """Until when the next full refresh waits after one that failed or was cancelled; None when it need not."""
    waits = (max(run.started + FULL_COOLDOWN, run.ended + FULL_PAUSE) for run in failed if run.mode == "full")
    until = max(waits, default=now)
    return until if until > now else None


def recheck_waits_until(failed: Iterable[FailedRun], now: dt.datetime, last_check: dt.datetime) -> dt.datetime | None:
    """Until when the next recheck waits; None when it need not.

    Two that failed since ``last_check``, the newest check the data or the live site shows, are not a blip.
    One alone is tried again at the next slot. Only a check that arrived clears the count: a run that found
    nothing due leaves no trace here. Cancelled rechecks do not count, a person did that.
    """
    ends = sorted(
        run.ended
        for run in failed
        if run.mode == "recheck" and run.conclusion != "cancelled" and run.started > last_check
    )
    if len(ends) < 2:
        return None
    until = ends[-1] + RECHECK_PAUSE
    return until if until > now else None


def read_url_json(url: str, *, token: str = "", opener: Fetch | None = None) -> Any:
    """GET a JSON document. Raises OSError or ValueError when it can't be read, parsed or is far too big, and
    for nothing else: an answer that stops half way is to every caller a document that is not there."""
    request = urllib.request.Request(url, headers={"User-Agent": radar.USER_AGENT, "Accept": "application/json"})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    opener = opener or (lambda target: urllib.request.urlopen(target, timeout=TIMEOUT))
    try:
        with opener(request) as response:
            body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError(f"more than {MAX_BYTES:,} bytes")
        return json.loads(body.decode("utf-8"))
    except (http.client.HTTPException, RecursionError) as error:
        # A chunked body that was cut off, a line that is not HTTP, brackets nested without end.
        raise ValueError(f"not a whole answer ({type(error).__name__})") from error


def live_taken_url(stamp: str = "") -> str:
    """Where the live site serves its taken list. The query string gets past the Pages CDN's 10-minute cache."""
    return f"{SITE_URL}data/taken.json?nocache={urllib.parse.quote(stamp or str(int(time.time())), safe='')}"


def read_live_taken(
    generated_at: Any, issues: Iterable[Any], *, opener: Fetch | None = None, stamp: str = ""
) -> tuple[dict[str, Any] | None, bool]:
    """The taken list the live site was built with, when it fits the scan stamped ``generated_at``.

    Returns (the list, or None when it can't be read or fails radar.taken_problem; whether the live list is
    from an older scan than this one, which means the site is behind the committed data). Never raises for
    anything the network or the live file does.
    """
    url = live_taken_url(stamp)
    try:
        live = read_url_json(url, opener=opener)
    except (OSError, ValueError) as error:
        log(f"could not read {url} ({error})")
        return None, False
    problem = radar.taken_problem(live, generated_at, {radar.issue_key(issue) for issue in issues})
    if problem is None:
        return live, False
    based_on = parse_time(live.get("based_on")) if isinstance(live, dict) else None
    scanned = parse_time(generated_at)
    log(f"not using the live list, {problem}")
    return None, based_on is not None and scanned is not None and based_on < scanned


def pull(*, opener: Fetch | None = None, stamp: str = "") -> dict[str, Any]:
    """Bring the taken list the live site was built with into data/taken.json, when it is usable and newer.

    Returns {"used": whether the file was replaced, "site_behind": whether the live list is from an older
    scan than the checkout}. The committed list, or none, is always good enough to render with, so a live
    list that can't be read or trusted changes nothing.
    """
    result = {"used": False, "site_behind": False}
    payload = radar.read_json(radar.ISSUES_PATH, None)
    if not payload:
        log("pull: there is no data/issues.json to match a list against")
        return result
    generated_at, issues = payload["generated_at"], payload["issues"]
    live, result["site_behind"] = read_live_taken(generated_at, issues, opener=opener, stamp=stamp)
    if live is None:
        log("pull: rendering with the list in the checkout")
        return result
    local = radar.read_taken(generated_at, issues)
    if parse_time(live["checked_at"]) > parse_time(local["checked_at"]):
        radar.write_json(radar.taken_path(), live)
        result["used"] = True
        log(f"pull: using the live list, checked {live['checked_at']}, {len(live['taken']):,} issues taken")
    else:
        log(f"pull: the list in the checkout (checked {local['checked_at']}) is as new as the live one")
    return result


def publish_decision(mode: str, rechecked: str, site_behind: str) -> tuple[bool, str]:
    """Whether this run deploys, and why. ``rechecked`` is the output of ``radar.py recheck``."""
    if mode == "full":
        return True, "a full refresh always deploys what it committed"
    if mode != "recheck":
        return False, f"a {mode} run deploys nothing"
    if rechecked == "true":
        return True, "the recheck wrote a new list"
    if site_behind == "true":
        return True, "the recheck kept the previous list, but the live site is behind the committed data"
    return False, "the recheck kept the previous list, and the site already shows it"


def deploy_attempt(outcomes: list[str]) -> int | None:
    """Which deploy attempt succeeded (1, 2, ...), given the outcome of each step; None when none did."""
    return next((number for number, outcome in enumerate(outcomes, 1) if outcome.strip() == "success"), None)


def is_live(rendered: Any, live: Any, *, same_check: bool = True) -> bool:
    """True when the live site serves the taken list this run rendered: same scan and, unless
    ``same_check`` is off, same check. Off is for a deploy by pages.yml, which renders the committed list."""
    return (
        isinstance(rendered, dict)
        and isinstance(live, dict)
        and isinstance(rendered.get("based_on"), str)
        and rendered.get("based_on") == live.get("based_on")
        and (not same_check or rendered.get("checked_at") == live.get("checked_at"))
    )


def wait_until_live(
    rendered: Any,
    wait: float,
    *,
    opener: Fetch | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    stamp: str = "",
    pause: float = 30,
    same_check: bool = True,
) -> bool:
    """Read the live taken list every ``pause`` seconds until it is the rendered one or ``wait`` seconds pass."""
    deadline = clock() + wait
    attempt = 0
    while True:
        attempt += 1
        try:
            live = read_url_json(live_taken_url(f"{stamp}-{attempt}"), opener=opener)
            if is_live(rendered, live, same_check=same_check):
                return True
        except (OSError, ValueError) as error:
            log(f"live: attempt {attempt} could not read the live list: {error}")
        if clock() + pause > deadline:
            return False
        sleep(pause)


def run_stamp() -> str:
    return os.environ.get("GITHUB_RUN_ID", "") or str(int(time.time()))


def plan_command(args: argparse.Namespace) -> int:
    """Decide the mode. Reads the live list but leaves the checkout alone, so the tests that run next still
    see the committed data; ``pull`` installs the list afterwards."""
    now = radar.now_utc()
    token = os.environ.get("GITHUB_TOKEN", "")
    site_behind = False
    points_left = None
    failed: list[FailedRun] = []
    history = False
    scanned_at = checked_at = None
    by_age = not args.languages.strip() and args.mode not in ("full", "recheck")
    switch = os.environ.get(SWITCH, "").strip().casefold()
    rechecks = switch not in SWITCH_OFF
    payload = radar.read_json(radar.ISSUES_PATH, None)
    if payload:
        scanned_at = payload.get("generated_at")
        checked_at = radar.read_taken(scanned_at, payload["issues"])["checked_at"]
        if not args.languages.strip():
            live, site_behind = read_live_taken(scanned_at, payload["issues"], stamp=run_stamp())
            if live is not None and (
                parse_time(checked_at) is None or parse_time(live["checked_at"]) > parse_time(checked_at)
            ):
                checked_at = live["checked_at"]
    if by_age:
        # Neither of these is worth failing the run for: without them the run decides by age alone.
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if repo:
            actions = f"{API}/repos/{repo}/actions"
            read = partial(read_url_json, token=os.environ.get("ACTIONS_TOKEN", "") or token)
            try:
                listed = read(f"{actions}/workflows/{WORKFLOW}/runs?per_page=40")
                failed = failed_runs(
                    listed.get("workflow_runs") or [],
                    now,
                    lambda run: read(f"{actions}/runs/{int(run)}/jobs").get("jobs") or [],
                )
                history = True
            except (OSError, ValueError, AttributeError) as error:
                log(f"plan: could not read the earlier runs: {error}")
        if token and full_is_due(now, scanned_at) and full_waits_until(failed, now) is None:
            try:
                points_left, limit = radar.graphql_points(radar.GitHub(token))
            except RuntimeError as error:
                log(f"plan: could not read the GraphQL budget: {error}")
            else:
                if limit is not None and limit < FULL_MIN_POINTS:
                    # The workflow's built-in token, when there is no RADAR_TOKEN: it never has that many,
                    # so waiting for them would stop the full refresh for good. It runs, and takes hours.
                    log(f"plan: this token gets {limit:,} GraphQL points an hour, so a full refresh will take hours")
                    points_left = None
    mode, why = decide(
        now,
        scanned_at,
        checked_at,
        requested=args.mode,
        languages=args.languages,
        site_behind=site_behind,
        points_left=points_left,
        failed=failed,
        rechecks=rechecks,
    )
    radar.github_output("mode", mode)
    radar.github_output("rechecks", "on" if rechecks else "off")
    radar.github_output("site_behind", "true" if site_behind else "false")
    late = overdue(now, scanned_at, points_left) if mode == "recheck" or not rechecks else ""
    # Without the earlier runs this one can't know whether it has been said. The next one says it then.
    red = bool(late) and history and not said_lately(failed, now)
    radar.github_output("overdue", late if red else "")
    log(f"plan: {mode}, {why}")
    summary(f"**{mode}**: {why}.")
    if mode == "full" and not rechecks:
        summary(f"Rechecks are switched off by the repository variable {SWITCH}: this run publishes the scan as it is.")
    if rechecks and switch not in SWITCH_ON:
        note = f'The repository variable {SWITCH} has a value Radar does not know, so rechecks stay on. Use "off".'
        log(f"plan: {note}")
        summary(note)
    if late:
        again = OVERDUE_AGAIN.total_seconds() / 3600
        summary(late if red else f"{late} This run stays green: one in {again:.0f} hours ends red for it.")
    return 0


def pull_command(args: argparse.Namespace) -> int:
    pull(stamp=run_stamp())
    return 0


def publish_command(args: argparse.Namespace) -> int:
    go, why = publish_decision(args.mode, args.rechecked, args.site_behind)
    radar.github_output("go", "true" if go else "false")
    log(f"publish: {'yes' if go else 'no'}, {why}")
    payload = radar.read_json(radar.ISSUES_PATH, None)
    if payload and args.mode in ("full", "recheck"):
        taken = radar.read_taken(payload["generated_at"], payload["issues"])
        summary(
            f"**{len(taken['taken']):,}** of the listed issues are taken, last checked against GitHub "
            f"{taken['checked_at']} (scan of {payload['generated_at']})."
        )
    summary(f"Deploying: {'yes' if go else 'no'}, {why}.")
    return 0


def live_command(args: argparse.Namespace) -> int:
    outcomes = [outcome.strip() for outcome in args.attempts.split(",") if outcome.strip()]
    attempt = deploy_attempt(outcomes)
    handed_over = args.handed_over.strip()
    # "failure, failure, failure" after three tries; "skipped, ..." when a step before the deploy failed.
    tried = ", ".join(outcomes) or "none ran"
    if attempt is not None:
        wait = args.wait
        summary(f"Deploy: attempt {attempt} of {len(outcomes)} succeeded.")
    elif handed_over == "success":
        wait = args.wait_last_resort
        log(f"live: no deploy attempt succeeded ({tried}); waiting up to {wait:.0f} seconds for pages.yml")
        summary(f"Deploy: no attempt succeeded ({tried}). pages.yml was started to publish what is committed.")
    else:
        if handed_over == "failure":
            why = "pages.yml could not be started either. Run the Deploy website workflow by hand"
        else:
            why = "Nothing new was committed, so the next run simply checks again"
        print(f"::error::no deploy attempt succeeded ({tried}). {why}.", flush=True)
        summary(f"Deploy: no attempt succeeded ({tried}). {why}.")
        return 1
    rendered = radar.read_json(Path(args.rendered), None)
    if attempt is None and not isinstance(rendered, dict):
        # The render of this run failed too, so there is no rendered list to compare with. What pages.yml
        # has to publish is the committed scan.
        scanned_at = (radar.read_json(radar.ISSUES_PATH, None) or {}).get("generated_at")
        rendered = {"based_on": scanned_at, "checked_at": scanned_at}
    # pages.yml renders with the committed list, so after a hand-over only the scan has to match.
    if wait_until_live(rendered, wait, stamp=run_stamp(), same_check=attempt is not None):
        log(f"live: the site serves the list checked {rendered['checked_at']}")
        summary(f"Live: the site serves the list checked {rendered['checked_at']}.")
        return 0
    print(f"::error::{SITE_URL} is not serving this run's data after {wait:.0f} seconds", flush=True)
    summary(f"Live: {SITE_URL} is **not** serving this run's data after {wait:.0f} seconds.")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="decide what this run does; writes the outputs mode and site_behind")
    plan.add_argument("--mode", default="auto", help="the workflow's mode input: auto, full or recheck")
    plan.add_argument("--languages", default="", help="the workflow's languages input (a test run)")
    plan.set_defaults(run=plan_command)
    commands.add_parser("pull", help="use the taken list of the live site when it fits the checkout").set_defaults(
        run=pull_command
    )
    publish = commands.add_parser("publish", help="decide whether this run deploys; writes the output go")
    publish.add_argument("--mode", required=True)
    publish.add_argument("--rechecked", default="")
    publish.add_argument("--site-behind", default="")
    publish.set_defaults(run=publish_command)
    live = commands.add_parser("live", help="check that the site serves the data this run rendered")
    live.add_argument("--attempts", required=True, help="outcome of each deploy step, comma-separated")
    live.add_argument("--handed-over", default="", help="outcome of the step that starts pages.yml")
    live.add_argument("--wait", type=float, default=300, help="seconds to wait for the deploy to show")
    live.add_argument("--wait-last-resort", type=float, default=900, help="seconds to wait for pages.yml instead")
    live.add_argument("--rendered", default=str(radar.SITE_DATA_PATH.with_name("taken.json")))
    live.set_defaults(run=live_command)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
