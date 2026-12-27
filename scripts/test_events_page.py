"""Tests for /events/ (scripts/pages/events.py) and the data it is built from (data/events.json).

The page promises that every event links its official page with the day it was checked, that dates
are real and either confirmed or honestly expected, that call times are worked out correctly from
each project's rule, and that nothing that has already ended is shown.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from pages import common
from pages import events as page

ROOT = Path(__file__).resolve().parents[1]
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
RULES = ("weekly", "fortnightly", "monthly", "every_days", "dates")


def load_events() -> list[dict]:
    return json.loads((ROOT / "data" / "events.json").read_text(encoding="utf-8"))


def real_day(value: object) -> bool:
    if not isinstance(value, str) or not DAY.match(value):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def problems(event: dict) -> list[str]:
    """Why an entry can't be published: no source, no check date, or a date that isn't a real day."""
    found = []
    url = event.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        found.append("no https url")
    if not real_day(event.get("checked")):
        found.append("no valid checked date")
    for key in ("start", "end"):
        if key in event and not real_day(event[key]):
            found.append(f"invalid {key}")
    if real_day(event.get("start")) and real_day(event.get("end")) and event["end"] < event["start"]:
        found.append("ends before it starts")
    if "month" in event and not page.month_bounds(event["month"]):
        found.append("invalid month")
    if event.get("status") not in ("confirmed", "expected"):
        found.append("status is not confirmed or expected")
    for slot in event.get("schedule") or []:
        rules = [rule for rule in RULES if slot.get(rule)]
        if len(rules) != 1:
            found.append(f"schedule slot needs exactly one rule, has {rules}")
        if slot.get("time") and not TIME.match(slot["time"]):
            found.append(f"invalid time {slot['time']}")
        if slot.get("time") and slot.get("tz") not in page.ZONES:
            found.append(f"time zone {slot.get('tz')} is not in events.ZONES")
        for key in ("from", "until", "anchor"):
            if key in slot and not real_day(slot[key]):
                found.append(f"invalid {key}")
        for name in (slot.get("weekly"), slot.get("fortnightly"), (slot.get("monthly") or {}).get("weekday")):
            if name and name not in page.WEEKDAY_INDEX:
                found.append(f"unknown weekday {name}")
        if slot.get("every_days") and not slot.get("anchor"):
            found.append("every_days needs an anchor day")
        for value in slot.get("dates") or []:
            parts = value.split("/") if "/" in value else [value[:10]]
            if not all(real_day(p) for p in parts) or ("T" in value and not TIME.match(value[11:])):
                found.append(f"invalid date {value}")
    return found


class EventsDataRulesTest(unittest.TestCase):
    def test_every_event_has_a_source_a_check_date_and_real_dates(self) -> None:
        for event in load_events():
            with self.subTest(event=event.get("id")):
                self.assertEqual(problems(event), [])

    def test_the_check_catches_missing_and_broken_fields(self) -> None:
        good = {"id": "x", "url": "https://example.org/", "checked": "2026-12-26", "status": "confirmed"}
        self.assertEqual(problems(good), [])
        self.assertIn("no https url", problems({**good, "url": ""}))
        self.assertIn("no https url", problems({k: v for k, v in good.items() if k != "url"}))
        self.assertIn("no valid checked date", problems({k: v for k, v in good.items() if k != "checked"}))
        self.assertIn("no valid checked date", problems({**good, "checked": "2026-02-30"}))
        self.assertIn("invalid start", problems({**good, "start": "2027-13-01"}))
        self.assertIn("ends before it starts", problems({**good, "start": "2027-02-02", "end": "2027-02-01"}))
        self.assertIn("invalid month", problems({**good, "month": "2027-14"}))
        self.assertIn("status is not confirmed or expected", problems({**good, "status": "maybe"}))
        bad_slot = {**good, "schedule": [{"weekly": "wed", "time": "25:00", "tz": "Mars/Base"}]}
        self.assertTrue(any("invalid time" in p for p in problems(bad_slot)))
        self.assertTrue(any("time zone" in p for p in problems(bad_slot)))

    def test_every_city_on_the_map_has_coordinates(self) -> None:
        for event in load_events():
            if event.get("city") and not event.get("online"):
                self.assertIn(event["city"], page.CITY, event["id"])


class PlaceTest(unittest.TestCase):
    def test_a_missing_city_is_said_plainly(self) -> None:
        self.assertEqual(page.place({"online": True}), "Online")
        self.assertEqual(page.place({"multi_city": True}), "Many cities")
        self.assertEqual(page.place({}), "Place not announced yet")
        self.assertEqual(page.place({"hybrid": True}), "Online, venue not announced yet")
        self.assertEqual(page.place({"city": "Brussels", "country": "Belgium"}), "Brussels, Belgium")

    def test_dated_events_that_run_for_weeks_have_an_end(self) -> None:
        events = json.loads((Path(__file__).resolve().parent.parent / "data" / "events.json").read_text("utf-8"))
        djangonaut = next(e for e in events if e["id"] == "djangonaut-space-session-8")
        self.assertEqual(djangonaut.get("end"), "2027-05-16")


class TimeZoneTest(unittest.TestCase):
    def test_daylight_saving_rules_match_zoneinfo(self) -> None:
        try:
            from zoneinfo import ZoneInfo

            zones = {tz: ZoneInfo(tz) for tz in page.ZONES if tz != "UTC"}
        except Exception:  # Windows without tzdata: nothing to compare the hand-written rules with
            self.skipTest("no time zone database here")
        day = dt.date(2026, 12, 1)
        while day < dt.date(2028, 12, 31):
            for tz, info in zones.items():
                for hhmm in ("07:00", "12:00", "19:00"):
                    hour, minute = map(int, hhmm.split(":"))
                    expected = dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=info).astimezone(page.UTC)
                    self.assertEqual(page.to_utc(day, hhmm, tz), expected, f"{tz} {day} {hhmm}")
            day += dt.timedelta(days=3)

    def test_known_offsets(self) -> None:
        self.assertEqual(page.to_utc(dt.date(2027, 1, 20), "19:00", "Europe/Berlin").hour, 18)
        self.assertEqual(page.to_utc(dt.date(2027, 7, 21), "19:00", "Europe/Berlin").hour, 17)
        self.assertEqual(page.to_utc(dt.date(2027, 1, 19), "08:30", "America/Los_Angeles").hour, 16)
        self.assertEqual(page.to_utc(dt.date(2027, 3, 16), "08:30", "America/Los_Angeles").hour, 15)


class ScheduleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.events = {event["id"]: event for event in load_events()}
        self.start = dt.datetime(2026, 12, 26, tzinfo=page.UTC)

    def first(self, event_id: str, days: int = 120) -> dict:
        return page.occurrences(self.events[event_id], self.start, days)[0]

    def test_monthly_rules(self) -> None:
        # EMEA follows CET (10:30 in Berlin is 09:30 UTC in January), AMER follows PT.
        nco = page.occurrences(self.events["k8s-nco"], self.start, 40)
        self.assertEqual([page.utc_iso(o["at"]) for o in nco], ["2027-01-19T09:30Z", "2027-01-19T16:30Z"])
        self.assertEqual(page.utc_iso(self.first("pandas-new-contributor")["at"]), "2027-01-20T18:00Z")
        # First Tuesday of every other month, counted from October 2026 for the Americas session.
        self.assertEqual(page.utc_iso(self.first("matplotlib-new-contributors")["at"]), "2027-02-02T17:00Z")

    def test_every_n_days_and_weekly(self) -> None:
        self.assertEqual(page.utc_iso(self.first("matplotlib-docs-meeting")["at"]), "2027-01-08T17:00Z")
        later = page.occurrences(self.events["matplotlib-docs-meeting"], self.start, 30)
        self.assertEqual([o["at"].day for o in later], [8, 22])
        self.assertEqual(page.utc_iso(self.first("wordpress-core-dev-chat")["at"]), "2026-12-30T15:00Z")
        self.assertEqual(page.utc_iso(self.first("networkx-community-call")["at"]), "2026-12-31T17:00Z")

    def test_listed_dates_and_ended_series(self) -> None:
        docs = page.occurrences(self.events["python-docs-community"], self.start, 120)
        self.assertEqual([page.utc_iso(o["at"]) for o in docs][:2], ["2027-01-05T17:00Z", "2027-02-02T20:00Z"])
        self.assertEqual(page.utc_iso(self.first("ropensci-coworking")["at"]), "2027-01-19T17:00Z")
        # The NumPy series ends on 1 Jan 2027 and the next meeting would be after it: no made-up date.
        self.assertEqual(page.occurrences(self.events["numpy-newcomers-hour"], self.start, 120), [])
        # Every other week with no known start day can't be pinned to dates either.
        self.assertEqual(page.occurrences(self.events["openssf-best-practices-wg"], self.start, 60), [])

    def test_rules_read_as_plain_words(self) -> None:
        self.assertEqual(page.schedule_text(self.events["k8s-nco"]), "Third Tuesday of each month")
        self.assertEqual(page.schedule_text(self.events["wordpress-core-dev-chat"]), "Every Wednesday")
        self.assertEqual(page.schedule_text(self.events["openssf-best-practices-wg"]), "Every other Tuesday")
        self.assertEqual(page.schedule_text(self.events["matplotlib-docs-meeting"]), "Every two weeks on Friday")
        self.assertEqual(
            page.session_line(self.events["pandas-new-contributor"], self.start),
            "Next Wed 20 Jan, 18:00 UTC · Third Wednesday of each month",
        )


def sample_events() -> list[dict]:
    base = {"kind": "conference", "region": "Europe", "online": False, "hybrid": False, "beginner_friendly": True}
    base |= {"beginner_reason": "", "contributor_angle": "Meet maintainers.", "checked": "2026-12-26"}
    return [
        {
            **base,
            "id": "past-conf",
            "name": "Past Conf",
            "url": "https://past.example/",
            "status": "confirmed",
            "start": "2027-01-10",
            "end": "2027-01-12",
            "city": "Berlin",
            "country": "Germany",
        },
        {
            **base,
            "id": "past-month",
            "name": "Past Month Camp",
            "url": "https://pastmonth.example/",
            "status": "expected",
            "month": "2027-01",
            "expected_basis": "Held in January 2026.",
        },
        {
            **base,
            "id": "on-now",
            "name": "Running Fest",
            "url": "https://running.example/",
            "status": "confirmed",
            "start": "2027-01-30",
            "end": "2027-02-03",
            "city": "Brussels",
            "country": "Belgium",
        },
        {
            **base,
            "id": "future-conf",
            "name": "Future Conf",
            "url": "https://future.example/",
            "status": "confirmed",
            "start": "2027-03-04",
            "end": "2027-03-05",
            "city": "Prague",
            "country": "Czechia",
        },
        {
            **base,
            "id": "weekly-call",
            "name": "Weekly Newcomer Call",
            "url": "https://call.example/",
            "status": "confirmed",
            "kind": "online-session",
            "region": "Global",
            "online": True,
            "recurrence": "Weekly, Wednesday 15:00 UTC",
            "schedule": [{"weekly": "wed", "time": "15:00", "tz": "UTC"}],
        },
    ]


class RenderTest(unittest.TestCase):
    """Render /events/ from sample data on a chosen scan day and read what came out."""

    def render(self, items: list[dict], generated_at: str) -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "data").mkdir()
        (root / "data" / "events.json").write_text(json.dumps(items), encoding="utf-8")
        ctx = common.Context(root=root, generated_at=generated_at)
        self.assertTrue(page.render(ctx))
        return root

    def test_past_events_are_not_rendered_anywhere(self) -> None:
        root = self.render(sample_events(), "2027-02-01T06:00:00+00:00")
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        data = json.loads((root / "site" / "data" / "events.json").read_text(encoding="utf-8"))
        full = (root / "site" / "feeds" / "events.ics").read_text(encoding="utf-8")
        for gone in ("past-conf", "past-month"):
            self.assertNotIn(gone, html)
            self.assertNotIn(gone, full)
            self.assertNotIn(gone, [e["id"] for e in data])
            self.assertFalse((root / "site" / "feeds" / "events" / f"{gone}.ics").exists())
        for kept in ("on-now", "future-conf", "weekly-call"):
            self.assertIn(f'id="ev-{kept}"', html)
        self.assertIn(">On now<", html)
        for until in re.findall(r'data-until="(\d{4}-\d{2}-\d{2})"', html):
            self.assertGreaterEqual(until, "2027-02-01")

    def test_with_every_event_over_the_page_says_so(self) -> None:
        root = self.render(sample_events()[:2], "2027-06-01T06:00:00+00:00")
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        self.assertIn("No events are listed right now", html)
        self.assertNotIn("past-conf", html)
        self.assertEqual(json.loads((root / "site" / "data" / "events.json").read_text(encoding="utf-8")), [])

    def test_the_real_data_renders_nothing_that_ended(self) -> None:
        scan = json.loads((ROOT / "data" / "issues.json").read_text(encoding="utf-8"))["generated_at"]
        root = self.render(load_events(), scan)
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        for until in re.findall(r'data-until="(\d{4}-\d{2}-\d{2})"', html):
            self.assertGreaterEqual(until, scan[:10])
        for start in re.findall(r'data-at="([^"]+)"', html):
            self.assertGreaterEqual(start[:10], scan[:10])
        ids = set(re.findall(r'id="ev-([a-z0-9-]+)"', html))
        for event in load_events():
            ends = page.last_day(event)
            if ends and ends < dt.date.fromisoformat(scan[:10]):
                self.assertNotIn(event["id"], ids)

    def test_this_week_lists_calls_and_confirmed_and_expected_are_labelled(self) -> None:
        root = self.render(sample_events(), "2027-02-01T06:00:00+00:00")
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        week = html.split("data-week>")[1].split("</ol>")[0]
        self.assertIn('data-at="2027-02-03T15:00Z"', week)
        self.assertIn("Running Fest", week)
        self.assertIn('class="tag tag-confirmed"', html)
        expected = copy.deepcopy(sample_events())
        expected[3] |= {"status": "expected", "expected_basis": "Same week as last year."}
        html = (self.render(expected, "2027-02-01T06:00:00+00:00") / "site" / "events" / "index.html").read_text()
        self.assertIn("Why expected:</span> Same week as last year.", html)

    def test_month_list_folds_after_the_first_months(self) -> None:
        root = self.render(load_events(), "2026-12-25T22:54:25+00:00")
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        months = re.findall(r'<details class="fold ev-month" id="(m-[^"]+)"( open)?>', html)
        self.assertGreater(len(months), 6)
        self.assertEqual([bool(o) for _, o in months[: page.OPEN_MONTHS + 1]], [True] * page.OPEN_MONTHS + [False])

    def test_calendars_are_valid_ics(self) -> None:
        root = self.render(sample_events(), "2027-02-01T06:00:00+00:00")
        feeds = root / "site" / "feeds"
        files = [feeds / "events.ics", *sorted((feeds / "events").glob("*.ics"))]
        self.assertEqual({f.stem for f in files[1:]}, {"on-now", "future-conf", "weekly-call"})
        for path in files:
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"), path)
            self.assertTrue(raw.endswith(b"END:VCALENDAR\r\n"), path)
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), path)
            for line in raw.split(b"\r\n"):
                self.assertLessEqual(len(line), 75, line)
            text = raw.decode("utf-8")
            self.assertEqual(text.count("BEGIN:VEVENT"), text.count("END:VEVENT"))
        full = (feeds / "events.ics").read_bytes().decode("utf-8")
        self.assertIn("UID:future-conf@events.open-source-radar", full)
        self.assertIn("DTSTART;VALUE=DATE:20270304\r\nDTEND;VALUE=DATE:20270306", full)
        self.assertNotIn("Weekly Newcomer Call", full, "weekly calls stay out of the full calendar")
        call = (feeds / "events" / "weekly-call.ics").read_bytes().decode("utf-8")
        self.assertIn("DTSTART:20270203T150000Z\r\nDTEND:20270203T160000Z", call)

    def test_copy_has_no_em_dash_and_no_placeholder(self) -> None:
        root = self.render(load_events(), "2026-12-25T22:54:25+00:00")
        html = (root / "site" / "events" / "index.html").read_text(encoding="utf-8")
        text = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style|svg)\b.*?</\1>", " ", html, flags=re.S))
        self.assertNotIn("—", text)
        self.assertNotRegex(text, r"(?i)\b(todo|lorem ipsum|tbd|content goes here)\b")
        self.assertNotRegex(text, r"\{[a-z]+\}")
        strings = (ROOT / "site" / "assets" / "i18n" / "pages" / "events.js").read_text(encoding="utf-8")
        for key in set(re.findall(r'"(events\.[A-Za-z0-9]+)":', strings)):
            self.assertNotRegex(text, rf"(?<![\w.]){re.escape(key)}(?![\w.])", "a raw string key is showing")


if __name__ == "__main__":
    unittest.main()
