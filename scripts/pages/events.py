"""/events/: conferences, sprints and online sessions where newcomers can meet a project.

Data: data/events.json. Each entry carries its source ``url``, the day it was ``checked`` and a
``status`` of "confirmed" (the official page shows the dates) or "expected" (last year's dates, not
announced yet, with ``expected_basis`` saying why). Regular online calls also carry a ``schedule``:
the published rule in a form we can compute (weekly, every other week, the nth weekday of the month,
every N days from a listed date, or a list of dates), with a wall-clock time and its time zone.

This module writes:

- site/events/index.html: this week (calls worked out from their rules, in UTC; assets/events.js
  shows them in the reader's own time zone), every regular call, a dot map with the reader's time
  zone and the night side, and the year month by month with filters.
- site/data/events.json: the events still ahead on the scan day, each call with ``schedule_text``
  and, when its rule can be worked out, its ``next`` start times in UTC (for the home page and anyone
  else reusing the data).
- site/feeds/events.ics: every dated event in one calendar, and site/feeds/events/<id>.ics: one file
  per event or call, so a weekly meeting doesn't flood the full calendar.

Nothing that has ended is rendered: past dates are dropped against the scan day here, and
assets/site.js and assets/events.js hide rows whose day has passed on the reader's own clock.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import re
import urllib.parse
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import common
from .common import ICON_ARROW, MONTHS, WEEKDAYS, day, day_range, esc, iso, num

SLUG = "events"
TITLE = "Events and sessions"
LEDE = "Conferences, sprints and online calls where you can meet the people behind a project."

UTC = dt.UTC
CALENDAR_URL = f"{common.SITE_URL}feeds/events.ics"
PAGE_URL = f"{common.SITE_URL}events/"
UID_SUFFIX = "@events.open-source-radar"
SUGGEST_URL = f"{common.REPO_URL}/issues/new?template=idea.yml&title=" + urllib.parse.quote("Event: ")
# How far ahead calls are worked out: the page shows one week (two are rendered, so a page built this
# morning still has tonight's calls), the calendar files three months or so.
WEEK_DAYS = 7
STRIP_DAYS = 14
ICS_DAYS = 120
# Calls don't publish how long they run; calendars need an end, so a call is blocked as one hour.
CALL_MINUTES = 60
# Months open when the page loads; the rest are folded so a phone doesn't get a page miles long.
OPEN_MONTHS = 2

MONTH_NAMES = tuple(calendar.month_name)[1:]
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAY_INDEX = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
NTH = {1: "First", 2: "Second", 3: "Third", 4: "Fourth", -1: "Last"}
EVERY_DAYS = {7: "Every week", 14: "Every two weeks", 21: "Every three weeks", 28: "Every four weeks"}

KIND_LABEL = {
    "conference": "Conference",
    "sprint": "Sprint",
    "hackathon": "Hackathon",
    "month-long": "Month-long",
    "online-session": "Online day",
}
# The filter merges sprints and hackathons: both are "come and build things together".
KIND_FILTER = {"conference": "conference", "sprint": "build", "hackathon": "build", "month-long": "month"}
KIND_FILTER_LABEL = {
    "conference": "Conferences",
    "build": "Sprints and hackathons",
    "month": "Month-long events",
    "day": "Online days",
}
REGIONS = ("Europe", "North America", "Latin America", "Africa", "India", "Asia-Pacific", "Global")
REGION_LABEL = {"Global": "Worldwide"}

# Key dates inside an event (data/events.json ``key_dates``), named for a reader.
KEY_DATE_LABEL = {
    "masterclasses_djangogirls": "Masterclasses and Django Girls",
    "conference": "Conference",
    "main_conference": "Main conference",
    "tutorials": "Tutorials",
    "sprints": "Sprints",
    "registration_opens": "Registration opens",
    "last_day_to_register": "Last day to register",
    "final_submission": "Final submission",
    "debcamp": "DebCamp",
    "debconf": "DebConf",
    "application_deadline": "Applications close",
    "applications": "Applications",
    "projects_announced": "Projects announced",
    "work": "Work period",
    "results": "Results",
    "mentee_applications": "Mentee applications",
    "selection": "Selection",
    "term": "Term",
    "orgs_announced": "Organisations announced",
    "contributor_applications": "Contributor applications",
    "community_bonding": "Community bonding",
    "starts": "Starts",
}

# City centres (longitude, latitude) for the map, named as data/events.json writes them.
CITY = {
    "Asahikawa": (142.37, 43.77),
    "Bangkok": (100.50, 13.75),
    "Barcelona": (2.17, 41.39),
    "Bellingham": (-122.48, 48.75),
    "Bengaluru": (77.59, 12.97),
    "Berlin": (13.40, 52.52),
    "Bologna": (11.34, 44.49),
    "Bolzano": (11.35, 46.50),
    "Brisbane": (153.03, -27.47),
    "Brussels": (4.35, 50.85),
    "Buenos Aires": (-58.38, -34.60),
    "Chemnitz": (12.92, 50.83),
    "Edinburgh": (-3.19, 55.95),
    "Foz do Iguacu": (-54.59, -25.55),
    "Ghent": (3.72, 51.05),
    "Glasgow": (-4.25, 55.86),
    "Heidelberg": (8.67, 49.40),
    "Innsbruck": (11.40, 47.27),
    "Lagos": (3.38, 6.52),
    "Linkoping": (15.62, 58.41),
    "Long Beach": (-118.19, 33.77),
    "Madrid": (-3.70, 40.42),
    "Malaga": (-4.42, 36.72),
    "Mangalore (NITK Surathkal)": (74.79, 13.01),
    "Miyazaki": (131.42, 31.91),
    "Nairobi": (36.82, -1.29),
    "New Orleans": (-90.07, 29.95),
    "Orlando": (-81.38, 28.54),
    "Pasadena": (-118.14, 34.15),
    "Pilsen": (13.38, 49.75),
    "Portland": (-122.68, 45.52),
    "Prague": (14.42, 50.08),
    "Punta Cana": (-68.37, 18.58),
    "Raleigh": (-78.64, 35.78),
    "Riverside": (-117.40, 33.95),
    "Santiago": (-70.67, -33.45),
    "Seoul": (126.98, 37.57),
    "Shanghai": (121.47, 31.23),
    "Taipei": (121.56, 25.03),
    "Tirana": (19.82, 41.33),
    "Tokyo": (139.69, 35.69),
    "Utrecht": (5.12, 52.09),
    "Valencia": (-0.38, 39.47),
    "Vancouver": (-123.12, 49.28),
    "Yokohama": (139.64, 35.44),
}
CITY_NAME = {"Linkoping": "Linköping", "Foz do Iguacu": "Foz do Iguaçu", "Mangalore (NITK Surathkal)": "Mangaluru"}

ICON_CALENDAR = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
    '<rect x="2.5" y="3.5" width="11" height="10" rx="1.5"/><path d="M2.5 6.5h11M5.5 2v3M10.5 2v3"/></svg>'
)
ICON_CHECK = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="m3.5 8.5 3 3 6-7"/></svg>'
)
ICON_FILTER = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
    '<path d="M2.5 4h11M4.5 8h7M6.5 12h3"/></svg>'
)
ICON_CHEVRON = (
    '<svg class="icon ev-chevron" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
    '<path d="m4 6 4 4 4-4"/></svg>'
)


# ---- Time zones -------------------------------------------------------------------------------
# The calls in the data use five zones. Their daylight saving rules are written out here so the
# render gives the same times on every machine (Windows has no time zone database for zoneinfo).
# scripts/test_events_page.py checks them against zoneinfo where it is available.

ZONES = {
    "UTC": (0, 0, None, "UTC"),
    "Europe/Berlin": (60, 120, "eu", "Berlin time"),
    "America/New_York": (-300, -240, "us", "New York time"),
    "America/Chicago": (-360, -300, "us", "Chicago time"),
    "America/Los_Angeles": (-480, -420, "us", "Los Angeles time"),
}


def nth_weekday(year: int, month: int, weekday: int, nth: int) -> dt.date:
    """The nth weekday (0 is Monday) of a month; nth -1 is the last one."""
    if nth > 0:
        first = dt.date(year, month, 1)
        return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))
    last = dt.date(year, month, calendar.monthrange(year, month)[1])
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def to_utc(day_: dt.date, hhmm: str, tz: str) -> dt.datetime:
    """A wall-clock time in one of ZONES as an aware UTC datetime."""
    hour, minute = (int(part) for part in hhmm.split(":"))
    wall = dt.datetime(day_.year, day_.month, day_.day, hour, minute)
    std, dst, rule, _ = ZONES[tz]
    offset = std
    if rule == "us":
        # Second Sunday in March, 02:00 local, to the first Sunday in November, 02:00 local.
        begin = dt.datetime.combine(nth_weekday(wall.year, 3, 6, 2), dt.time(2))
        end = dt.datetime.combine(nth_weekday(wall.year, 11, 6, 1), dt.time(2))
        offset = dst if begin <= wall < end else std
    elif rule == "eu":
        # Last Sunday in March, 01:00 UTC, to the last Sunday in October, 01:00 UTC.
        begin = dt.datetime.combine(nth_weekday(wall.year, 3, 6, -1), dt.time(1))
        end = dt.datetime.combine(nth_weekday(wall.year, 10, 6, -1), dt.time(1))
        guess = wall - dt.timedelta(minutes=std)
        offset = dst if begin <= guess < end else std
    return (wall - dt.timedelta(minutes=offset)).replace(tzinfo=UTC)


def zone_label(tz: str) -> str:
    return ZONES[tz][3]


def utc_iso(value: dt.datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


# ---- Schedules --------------------------------------------------------------------------------


def parse_slot_dates(slot: dict[str, Any]) -> list[tuple[dt.date, dt.date, str | None]]:
    """(first day, last day, "HH:MM" or None) for each entry of a ``dates`` list."""
    out = []
    for value in slot.get("dates", []):
        if "/" in value:
            first, last = (dt.date.fromisoformat(part) for part in value.split("/"))
            out.append((first, last, None))
        elif "T" in value:
            first = dt.date.fromisoformat(value[:10])
            out.append((first, first, value[11:16]))
        else:
            first = dt.date.fromisoformat(value)
            out.append((first, first, slot.get("time")))
    return out


def computable(slot: dict[str, Any]) -> bool:
    """Whether the slot names real days: a list of dates, or a rule with a time and an anchor."""
    if slot.get("dates"):
        return True
    if not slot.get("time"):
        return False
    return bool(slot.get("weekly") or slot.get("monthly") or (slot.get("every_days") and slot.get("anchor")))


def slot_days(slot: dict[str, Any], first: dt.date, last: dt.date) -> list[tuple[dt.date, dt.date, str | None]]:
    """The days the slot meets between ``first`` and ``last`` (inclusive), in the slot's own zone."""
    lo = max(first, iso(slot.get("from")) or first)
    hi = min(last, iso(slot.get("until")) or last)
    if lo > hi or not computable(slot):
        return []
    time = slot.get("time")
    if slot.get("dates"):
        return [(a, b, t) for a, b, t in parse_slot_dates(slot) if b >= lo and a <= hi]
    days: list[dt.date] = []
    if slot.get("weekly"):
        weekday = WEEKDAY_INDEX[slot["weekly"]]
        cursor = lo + dt.timedelta(days=(weekday - lo.weekday()) % 7)
        while cursor <= hi:
            days.append(cursor)
            cursor += dt.timedelta(days=7)
    elif slot.get("monthly"):
        rule = slot["monthly"]
        every = int(rule.get("every", 1))
        base = iso(slot.get("from")) or lo
        year, month = lo.year, lo.month
        while dt.date(year, month, 1) <= hi:
            if ((year - base.year) * 12 + month - base.month) % every == 0:
                found = nth_weekday(year, month, WEEKDAY_INDEX[rule["weekday"]], int(rule["nth"]))
                if lo <= found <= hi:
                    days.append(found)
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    elif slot.get("every_days"):
        step = int(slot["every_days"])
        cursor = dt.date.fromisoformat(slot["anchor"])
        if cursor < lo:
            cursor += dt.timedelta(days=-(-(lo - cursor).days // step) * step)
        while cursor <= hi:
            days.append(cursor)
            cursor += dt.timedelta(days=step)
    return [(d, d, time) for d in days]


def occurrences(event: dict[str, Any], start: dt.datetime, days: int) -> list[dict[str, Any]]:
    """The meetings of an event's calls from ``start`` (aware) for ``days`` days, soonest first.

    Timed calls give ``at``/``end`` in UTC; calls listed by day only (a themed week, a livestream
    whose time the page doesn't give) give ``day``/``last``. A call still running at ``start`` counts.
    """
    out = []
    horizon = start + dt.timedelta(days=days)
    first, last = start.date() - dt.timedelta(days=1), horizon.date() + dt.timedelta(days=1)
    for slot in event.get("schedule") or []:
        for day_first, day_last, time in slot_days(slot, first, last):
            base = {"label": slot.get("label", ""), "tz": slot.get("tz", "")}
            if time and slot.get("tz"):
                at = to_utc(day_first, time, slot["tz"])
                end = at + dt.timedelta(minutes=CALL_MINUTES)
                if end > start and at < horizon:
                    out.append({**base, "at": at, "end": end, "wall": time, "local_day": day_first})
            elif day_last >= start.date() and day_first <= horizon.date():
                out.append({**base, "day": day_first, "last": day_last})
    out.sort(key=lambda o: (o.get("at") or dt.datetime.combine(o["day"], dt.time(), UTC), o["label"]))
    return out


def rule_words(slot: dict[str, Any]) -> str:
    if slot.get("weekly"):
        return f"Every {DAY_NAMES[WEEKDAY_INDEX[slot['weekly']]]}"
    if slot.get("fortnightly"):
        return f"Every other {DAY_NAMES[WEEKDAY_INDEX[slot['fortnightly']]]}"
    if slot.get("monthly"):
        rule = slot["monthly"]
        name = f"{NTH[int(rule['nth'])]} {DAY_NAMES[WEEKDAY_INDEX[rule['weekday']]]}"
        return f"{name} of every other month" if int(rule.get("every", 1)) == 2 else f"{name} of each month"
    if slot.get("every_days"):
        weekday = DAY_NAMES[dt.date.fromisoformat(slot["anchor"]).weekday()]
        every = EVERY_DAYS.get(int(slot["every_days"]), f"Every {slot['every_days']} days")
        return f"{every} on {weekday}"
    if slot.get("dates"):
        return "On dates the project lists"
    return ""


def schedule_text(event: dict[str, Any]) -> str:
    """The meeting rule in plain words ('Third Tuesday of each month'), or the data's own text."""
    rules: list[str] = []
    for slot in event.get("schedule") or []:
        words = rule_words(slot)
        if words and words not in rules:
            rules.append(words)
    return "; ".join(rules) if rules else event.get("recurrence", "")


def slot_reference(slot: dict[str, Any], today: dt.date) -> dt.datetime | None:
    """A real start time for a slot, to show its time in the reader's zone: the next meeting if it
    can be worked out, else the next day of the right weekday (for 'every other Tuesday')."""
    if not slot.get("time") or not slot.get("tz"):
        return None
    found = slot_days(slot, today, today + dt.timedelta(days=400))
    if found:
        day_first, _, time = found[0]
        return to_utc(day_first, time or slot["time"], slot["tz"])
    weekday = slot.get("weekly") or slot.get("fortnightly")
    if weekday:
        target = today + dt.timedelta(days=(WEEKDAY_INDEX[weekday] - today.weekday()) % 7)
        return to_utc(target, slot["time"], slot["tz"])
    return None


# ---- Which events are still ahead -------------------------------------------------------------


def month_bounds(value: str | None) -> tuple[dt.date, dt.date] | None:
    if not value or not re.fullmatch(r"\d{4}-\d{2}", value):
        return None
    year, month = int(value[:4]), int(value[5:7])
    if not 1 <= month <= 12:
        return None
    return dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1])


def last_day(event: dict[str, Any]) -> dt.date | None:
    """The last day an event can still be on: its end, else the end of its expected month."""
    _, end = common.event_dates(event)
    if end:
        return end
    bounds = month_bounds(event.get("month"))
    return bounds[1] if bounds else None


def is_call(event: dict[str, Any]) -> bool:
    """A regular online call: an online session with a rule and no single date or month."""
    return event.get("kind") == "online-session" and not event.get("start") and not event.get("month")


def upcoming(events: Iterable[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """Events not over before ``today`` (their end, or the end of their expected month)."""
    kept = []
    for event in events:
        ends = last_day(event)
        if ends is not None and ends < today:
            continue
        kept.append(event)
    return kept


def site_events(ctx: common.Context) -> list[dict[str, Any]]:
    """The events still ahead on the scan day, in the order the data lists them."""
    return upcoming(ctx.data("events", []) or [], ctx.today)


def scan_time(ctx: common.Context) -> dt.datetime:
    value = dt.datetime.fromisoformat(ctx.generated_at.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# ---- Small formatters -------------------------------------------------------------------------


def city_name(event: dict[str, Any]) -> str:
    return CITY_NAME.get(event.get("city") or "", event.get("city") or "")


def place(event: dict[str, Any]) -> str:
    where = ", ".join(p for p in (city_name(event), event.get("country")) if p)
    if not where:
        if event.get("online"):
            return "Online"
        # "Many cities" only for events that really happen in many places (multi_city in the data);
        # a single venue that isn't announced yet says so.
        if event.get("multi_city"):
            return "Many cities and online" if event.get("hybrid") else "Many cities"
        return "Online, venue not announced yet" if event.get("hybrid") else "Place not announced yet"
    return f"{where} and online" if event.get("hybrid") else where


def host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.removeprefix("www.")


def long_day(value: dt.date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def region_slug(region: str) -> str:
    return re.sub(r"[^a-z]+", "-", region.lower()).strip("-")


def event_format(event: dict[str, Any]) -> str:
    if event.get("hybrid"):
        return "hybrid"
    return "online" if event.get("online") else "in-person"


def filter_kind(event: dict[str, Any]) -> str:
    return KIND_FILTER.get(event.get("kind", ""), "day")


def when_text(event: dict[str, Any]) -> str:
    start, end = common.event_dates(event)
    if start:
        return day_range(start, end)
    bounds = month_bounds(event.get("month"))
    if bounds:
        return f"{MONTH_NAMES[bounds[0].month - 1]}, expected"
    return "date not announced"


def countdown(start: dt.date, end: dt.date, today: dt.date) -> str:
    """Static text for the scan day; assets/events.js says it again on the reader's clock."""
    if start <= today <= end:
        return "On now"
    days = (start - today).days
    if days == 1:
        return "tomorrow"
    if days < 21:
        return f"in {days} days"
    if days < 60:
        return f"in {round(days / 7)} weeks"
    return f"in {round(days / 30)} months"


def keyed(key: str, text: str, tag: str = "span", attrs: str = "", **values: Any) -> str:
    """An element whose English text matches assets/i18n/pages/events.js, numbers filled from data."""
    extra = ""
    if values:
        extra = f" data-i18n-values='{esc(json.dumps({k: str(v) for k, v in values.items()}))}'"
    return f'<{tag}{attrs} data-i18n="{key}"{extra}>{esc(text)}</{tag}>'


def plural(n: int, one: str, many: str) -> str:
    return f"{num(n)} {one if n == 1 else many}"


# ---- Page parts -------------------------------------------------------------------------------


def head(counts: dict[str, int], checked: str, answer: str = "") -> list[str]:
    webcal = "webcal://" + CALENDAR_URL.removeprefix("https://")
    google = "https://calendar.google.com/calendar/r?" + urllib.parse.urlencode({"cid": webcal})
    lede = (
        f"{num(counts['dated'])} conferences, sprints and other dated events, and {num(counts['calls'])} regular "
        "online calls where you can meet the people behind a project. We opened every official page: "
        f"{num(counts['confirmed'])} show their dates, {num(counts['expected'])} are expected from last year "
        "and say so."
    )
    values = {k: num(counts[k]) for k in ("dated", "calls", "confirmed", "expected")}
    sep = ' <span aria-hidden="true">·</span> '
    return [
        '    <header class="page-head wrap ev-head">',
        f'      <h1 class="page-title"><span data-i18n="events.title">{esc(TITLE)}</span> '
        '<span class="muted" data-i18n="events.titleMore">around the world</span></h1>',
        "      " + keyed("events.ledeCounts", lede, "p", ' class="lede"', **values),
        # English in every locale for now (no string key), and it says so with lang.
        *([f'      <p class="ev-answer" id="answer" lang="en">{esc(answer)}</p>'] if answer else []),
        '      <div class="ev-actions">',
        f'        <p class="ev-subscribe">{ICON_CALENDAR}'
        + keyed("events.subscribe", "Every dated event in your calendar:")
        + f' <a href="{esc(webcal)}" data-i18n="events.subscribeApple">Apple or Outlook</a>{sep}'
        + f'<a href="{esc(google)}" data-i18n="events.subscribeGoogle">Google Calendar</a>{sep}'
        + '<a href="../feeds/events.ics" download data-i18n="events.subscribeFile">.ics file</a></p>',
        f'        <a class="arrow-link" href="{esc(SUGGEST_URL)}"><span data-i18n="events.suggest">Suggest an event'
        f"</span>{ICON_ARROW}</a>",
        "      </div>",
        f'      <p class="note ev-checked">Every event links its official page, checked on or after '
        f'<time datetime="{esc(checked)}">{esc(long_day(dt.date.fromisoformat(checked)))}</time>. '
        "Expected means last year's dates, not announced yet.</p>",
        "    </header>",
    ]


def call_time_html(occ: dict[str, Any]) -> str:
    """The time and day of a timed call in UTC; assets/events.js puts them in the reader's zone."""
    at = occ["at"]
    day_text = f"{WEEKDAYS[at.weekday()]} {at.day} {MONTHS[at.month - 1]}"
    return (
        f'<p class="wk-when"><time class="wk-time" datetime="{utc_iso(at)}" data-local="time">{at:%H:%M}</time>'
        '<span class="wk-zone" data-local-zone>UTC</span></p>'
        f'<p class="meta wk-day"><time datetime="{utc_iso(at)}" data-local="day">{day_text}</time></p>'
    )


def week_items(events: list[dict[str, Any]], now: dt.datetime, days: int = STRIP_DAYS) -> list[dict[str, Any]]:
    """Calls and dated events in the next ``days`` days, soonest first."""
    items = []
    today = now.date()
    for event in events:
        if event.get("schedule"):
            items += [{"event": event, "occ": occ} for occ in occurrences(event, now, days)]
        elif not is_call(event):
            start, end = common.event_dates(event)
            if start and end and end >= today and start <= today + dt.timedelta(days=days):
                items.append({"event": event, "occ": {"day": start, "last": end, "label": "", "tz": ""}})

    def key(item: dict[str, Any]) -> tuple[dt.datetime, str]:
        occ = item["occ"]
        return occ.get("at") or dt.datetime.combine(max(occ["day"], today), dt.time(), UTC), item["event"]["name"]

    items.sort(key=key)
    # A themed week listed both as a call's date and as its own event shows once, as the event.
    dated = {(i["occ"]["day"], i["occ"]["last"]) for i in items if not i["event"].get("schedule")}
    return [
        i for i in items if not (i["event"].get("schedule") and (i["occ"].get("day"), i["occ"].get("last")) in dated)
    ]


def this_week(events: list[dict[str, Any]], now: dt.datetime) -> list[str]:
    items = week_items(events, now)
    week_end = now + dt.timedelta(days=WEEK_DAYS)
    rows = []
    shown = 0
    for item in items:
        event, occ = item["event"], item["occ"]
        if occ.get("at"):
            when = call_time_html(occ)
            attrs = f' data-at="{utc_iso(occ["at"])}" data-end="{utc_iso(occ["end"])}"'
            inside = occ["at"] < week_end
        else:
            first, last = occ["day"], occ["last"]
            weekdays = WEEKDAYS[first.weekday()] + (f" to {WEEKDAYS[last.weekday()]}" if last != first else "")
            when = (
                f'<p class="wk-when"><span class="wk-time wk-allday">{esc(day_range(first, last))}</span></p>'
                f'<p class="meta wk-day">{esc(weekdays)}</p>'
            )
            attrs = f' data-day="{first.isoformat()}" data-last="{last.isoformat()}"'
            inside = first <= week_end.date()
        shown += inside
        label = f" ({occ['label']})" if occ.get("label") else ""
        expected = (
            ' <span class="tag tag-expected" data-i18n="events.expected">Expected</span>'
            if event.get("status") == "expected"
            else ""
        )
        rule = schedule_text(event) if event.get("schedule") else KIND_LABEL.get(event.get("kind", ""), "")
        if occ.get("at") and occ["tz"] != "UTC":
            # The organisers' own clock, so a reader can check it against the project page.
            rule += f", {occ['wall']} {zone_label(occ['tz'])}"
        ics = (
            f'<a class="wk-ics icon-button" href="../feeds/events/{esc(event["id"])}.ics" download '
            f'aria-label="Add {esc(event["name"])} to your calendar" title="Add to calendar">{ICON_CALENDAR}</a>'
        )
        rows.append(
            f'<li class="wk-row"{attrs}{"" if inside else " hidden"}>'
            f'<div class="wk-clock">{when}</div>'
            f'<div class="wk-main"><p class="wk-name"><a href="{esc(event["url"])}">{esc(event["name"])}{esc(label)}'
            f'</a>{expected} <span class="tag tag-now" data-now hidden data-i18n="events.onNow">On now</span></p>'
            f'<p class="meta wk-where">{esc(place(event))} <span aria-hidden="true">·</span> {esc(rule)}</p></div>'
            f"{ics}</li>"
        )
    later = next(
        (i for i in items if (i["occ"]["at"] >= week_end if i["occ"].get("at") else i["occ"]["day"] > week_end.date())),
        None,
    )
    empty = "Nothing is on in the next seven days."
    if later:
        empty += f" The next one is {later['event']['name']}."
    return [
        '    <section class="wrap section ev-week" id="this-week" aria-labelledby="week-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="week-title"><span data-i18n="events.weekTitle1">This week.</span> '
        '<span class="muted" data-i18n="events.weekTitle2">Calls you can join from home, and anything that starts '
        "in the next seven days.</span></h2>",
        "      </div>",
        '      <p class="meta ev-tz" data-tz-line><span data-i18n="events.tzStatic">Times are in UTC.</span></p>',
        f'      <ol class="wk-list" role="list" data-week>{"".join(rows)}</ol>',
        f'      <p class="empty-state wk-empty" data-week-empty{"" if not shown else " hidden"}>{esc(empty)}</p>',
        '      <p class="note" data-i18n="events.weekNote">Call dates are worked out from each project\'s published '
        "schedule. Volunteers sometimes move or skip a call, especially around holidays, so open the project's page "
        "before you join.</p>",
        "    </section>",
    ]


def calls_list(events: list[dict[str, Any]], today: dt.date) -> list[str]:
    calls = sorted((e for e in events if is_call(e)), key=lambda e: not e.get("beginner_friendly"))
    start = dt.datetime.combine(today, dt.time(), UTC)
    rows = []
    for event in calls:
        times = []
        for slot in event.get("schedule") or []:
            if not slot.get("time") or not slot.get("tz"):
                continue
            ref = slot_reference(slot, today)
            label = f"{slot['label']}: " if slot.get("label") else ""
            local = (
                f' <time class="call-local" datetime="{utc_iso(ref)}" data-local="weekday-time" hidden></time>'
                if ref
                else ""
            )
            times.append(f"<li>{esc(label)}<span>{esc(slot['time'])} {esc(zone_label(slot['tz']))}</span>{local}</li>")
        nxt = ""
        found = occurrences(event, start, 400)
        if found:
            first = found[0].get("local_day") or found[0].get("day")
            nxt = f'<p class="meta call-next">Next: <time datetime="{first.isoformat()}">{esc(day(first))}</time></p>'
        elif any(s.get("until") for s in event.get("schedule") or []):
            nxt = '<p class="meta call-next">The listed dates have ended; check the project\'s calendar.</p>'
        status = (
            ' <span class="tag tag-expected" data-i18n="events.expected">Expected</span>'
            if event.get("status") == "expected"
            else ""
        )
        notes = [n for n in (event.get("expected_basis"), event.get("note")) if n]
        ics = (
            f'<a href="../feeds/events/{esc(event["id"])}.ics" download>Add to calendar</a>'
            ' <span aria-hidden="true">·</span> '
            if found
            else ""
        )
        rows.append(
            f'<li class="call" id="ev-{esc(event["id"])}">'
            f'<h3 class="h4 call-name"><a href="{esc(event["url"])}">{esc(event["name"])}</a>{status}</h3>'
            f'<p class="call-rule">{esc(schedule_text(event))}</p>'
            + (f'<ul class="call-times meta" role="list">{"".join(times)}</ul>' if times else "")
            + nxt
            + f'<p class="call-why">{esc(event.get("contributor_angle", ""))}</p>'
            + "".join(f'<p class="call-note">{esc(n)}</p>' for n in notes)
            + f'<p class="meta call-source">{ics}<a href="{esc(event["url"])}">{esc(host(event["url"]))}</a> '
            f"checked {esc(day(dt.date.fromisoformat(event['checked']), year=True))}</p></li>"
        )
    newcomer = sum(1 for e in calls if e.get("beginner_friendly"))
    return [
        '    <section class="wrap ev-calls" aria-labelledby="calls-title">',
        '      <details class="fold calls-fold" id="calls">',
        '        <summary><span class="fold-title" id="calls-title">'
        f"{plural(len(calls), 'regular call', 'regular calls')}</span>"
        f'<span class="meta">{num(newcomer)} welcome newcomers</span>{ICON_CHEVRON}</summary>',
        f'        <ol class="calls" role="list">{"".join(rows)}</ol>',
        "      </details>",
        "    </section>",
    ]


# ---- Map --------------------------------------------------------------------------------------


def load_map() -> dict[str, Any]:
    return json.loads(Path(__file__).with_name("world_dots.json").read_text(encoding="utf-8"))


def to_xy(lon: float, lat: float, step: float, top: float) -> tuple[float, float]:
    return (lon + 180) / step - 0.5, (top - lat) / step - 0.5


def first_day_key(event: dict[str, Any]) -> str:
    return event.get("start") or (event.get("month") or "9999-12") + "-99"


def map_pins(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """In-person events by city, with nearby cities merged into one pin so Europe doesn't pile up."""
    by_city: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        if event.get("city") in CITY and not is_call(event):
            by_city[event["city"]].append(event)
    cities = sorted(by_city.items(), key=lambda kv: (min(first_day_key(e) for e in kv[1]), kv[0]))
    clusters: list[dict[str, Any]] = []
    radius = 4.2  # degrees: Brussels, Ghent and Utrecht share a pin, Berlin and Prague don't
    for city, evs in cities:
        lon, lat = CITY[city]
        for cluster in clusters:
            if abs(cluster["lon"] - lon) < radius and abs(cluster["lat"] - lat) < radius * 0.75:
                cluster["cities"].append(city)
                cluster["events"].extend(evs)
                break
        else:
            clusters.append({"lon": lon, "lat": lat, "cities": [city], "events": list(evs)})
    for cluster in clusters:
        cluster["events"].sort(key=lambda e: (first_day_key(e), e["name"]))
        cluster["expected"] = all(e.get("status") == "expected" for e in cluster["events"])
        # The pin goes when its last event ends; an undated event keeps it (no data-until at all).
        ends = [last_day(e) for e in cluster["events"]]
        cluster["until"] = max(ends).isoformat() if ends and all(ends) else ""
    return clusters


def world_map(events: list[dict[str, Any]], today: dt.date) -> list[str]:
    data = load_map()
    cols, rows, step, top = data["cols"], data["rows"], data["step"], data["lat_top"]
    clusters = map_pins(events)
    bands = []
    for zone in range(-12, 13):
        x0, _ = to_xy(max(zone * 15 - 7.5, -180), 0, step, top)
        x1, _ = to_xy(min(zone * 15 + 7.5, 180), 0, step, top)
        bands.append(
            f'<rect class="band{" alt" if zone % 2 else ""}" data-zone="{zone}" x="{x0 + 0.5:.2f}" y="-1" '
            f'width="{x1 - x0:.2f}" height="{rows + 1}"/>'
        )
    # Labels for pins with a dated event in the next six months, soonest first, skipping overlaps.
    soon = (today + dt.timedelta(days=183)).isoformat()
    labels = []
    # Every pin is an obstacle, so a label never covers another city's dot.
    placed = []
    for cluster in clusters:
        px, py = to_xy(cluster["lon"], cluster["lat"], step, top)
        placed.append((px - 1.5, py - 1.5, px + 1.5, py + 1.5))
    for cluster in sorted(clusters, key=lambda c: first_day_key(c["events"][0])):
        first = cluster["events"][0]
        if not first.get("start") or first["start"] > soon or len(labels) >= 14:
            continue
        x, y = to_xy(cluster["lon"], cluster["lat"], step, top)
        text = CITY_NAME.get(cluster["cities"][0], cluster["cities"][0])
        if len(cluster["cities"]) > 1:
            text += f" +{len(cluster['cities']) - 1}"
        width = 1.02 * len(text) + 0.6
        right = (x + 1.9, y - 1.2, x + 1.9 + width, y + 1.2)
        left = (x - 1.9 - width, y - 1.2, x - 1.9, y + 1.2)
        box = next(
            (
                b
                for b in ((right, left) if right[2] <= cols else (left,))
                if not any(not (b[2] < o[0] or b[0] > o[2] or b[3] < o[1] or b[1] > o[3]) for o in placed)
            ),
            None,
        )
        if box is None:
            continue
        placed.append(box)
        start_side = box[0] > x
        until_attr = f' data-until="{cluster["until"]}"' if cluster.get("until") else ""
        labels.append(
            f'<text class="pin-label" x="{box[0] if start_side else box[2]:.2f}" y="{y + 0.62:.2f}" '
            f'text-anchor="{"start" if start_side else "end"}"{until_attr}>{esc(text)}</text>'
        )
    pins = []
    for cluster in clusters:
        x, y = to_xy(cluster["lon"], cluster["lat"], step, top)
        evs = cluster["events"]
        cities = ", ".join(CITY_NAME.get(c, c) for c in cluster["cities"])
        names = "; ".join(f"{e['name']}, {when_text(e)}" for e in evs)
        size = 1.0 if len(evs) == 1 else 1.3 if len(evs) < 4 else 1.6
        until_attr = f' data-until="{cluster["until"]}"' if cluster.get("until") else ""
        count = f'<text class="pin-count" y="0.5">{len(evs)}</text>' if len(evs) > 1 else ""
        # A pin with several events shows their count, so its name starts with it (WCAG 2.5.3, label in name).
        label = f"{len(evs)} events in {cities}: {names}" if len(evs) > 1 else f"{cities}: {names}"
        tip = json.dumps(
            {"title": cities, "rows": [[e["name"], when_text(e), e.get("status", ""), e["id"]] for e in evs]},
            ensure_ascii=False,
        )
        pins.append(
            f'<a class="pin{" is-expected" if cluster["expected"] else ""}" href="#ev-{esc(evs[0]["id"])}" '
            f'aria-label="{esc(label)}" data-tip="{esc(tip)}"{until_attr} '
            f'transform="translate({x:.2f} {y:.2f})">'
            f'<circle class="pin-hit" r="2.6"/><circle class="pin-dot" r="{size}"/>{count}</a>'
        )
    hours = "".join(
        f'<span data-hour="{zone}" style="left:{(to_xy(zone * 15, 0, step, top)[0] + 1) / (cols + 1) * 100:.3f}%">'
        "</span>"
        for zone in range(-11, 12)
    )
    in_person = sum(len(c["events"]) for c in clusters)
    return [
        '      <figure class="ev-map">',
        '        <div class="ev-map-frame">',
        # Every pin is a link and every event is in the lists below too, so the keyboard can pass the map at once.
        '          <a class="ev-skip" href="#regions-title" data-i18n="events.skipMap">Skip the map</a>',
        f'          <svg class="ev-map-svg" viewBox="-1 -1 {cols + 1} {rows + 1}" role="group" '
        f'aria-label="World map with {in_person} in-person events, the time zones and the night side">',
        f'            <g class="bands" aria-hidden="true">{"".join(bands)}</g>',
        f'            <path class="land" d="{data["d"]}" aria-hidden="true"/>',
        '            <path class="night" data-night d="M0 0" aria-hidden="true"/>',
        f'            <g class="labels" aria-hidden="true">{"".join(labels)}</g>',
        f'            <g class="pins">{"".join(pins)}</g>',
        "          </svg>",
        f'          <div class="ev-hours" aria-hidden="true" data-hours hidden>{hours}</div>',
        '          <div class="ev-tip" id="ev-tip" hidden></div>',
        "        </div>",
        '        <figcaption class="ev-map-key meta">'
        '<span><i class="key-dot" aria-hidden="true"></i><span data-i18n="events.keyConfirmed">Dates confirmed</span>'
        "</span>"
        '<span><i class="key-dot is-expected" aria-hidden="true"></i><span data-i18n="events.keyExpected">Expected'
        "</span></span>"
        '<span data-zone-key hidden><i class="key-zone" aria-hidden="true"></i>'
        '<span data-i18n="events.keyZone">Your time zone</span></span>'
        '<span data-night-key hidden><i class="key-night" aria-hidden="true"></i>'
        '<span data-i18n="events.keyNight">Night right now</span></span>'
        '<span class="key-hours" data-hours-key hidden data-i18n="events.keyHours">Numbers under the map: the hour '
        "it is now in each zone</span>"
        '<span data-i18n="events.keyMap">Map: Natural Earth, public domain</span></figcaption>',
        "      </figure>",
    ]


def regions_list(events: list[dict[str, Any]]) -> list[str]:
    items = []
    for region in REGIONS:
        evs = [e for e in events if e.get("region") == region and not is_call(e)]
        if not evs:
            continue
        dated = sorted((e for e in evs if e.get("start") and e.get("status") == "confirmed"), key=lambda e: e["start"])
        detail = ""
        if dated:
            nxt = dated[0]
            start, end = common.event_dates(nxt)
            where = city_name(nxt) or ("Online" if nxt.get("online") else "")
            detail = (
                f'<span class="reg-next"><span class="reg-next-name">{esc(nxt["name"])}</span>'
                f'<span class="meta">{esc(day_range(start, end))}{" · " + esc(where) if where else ""}</span></span>'
            )
        slug = region_slug(region)
        items.append(
            f'<li><a class="reg" href="?region={slug}#timeline" data-region-link="{slug}">'
            f'<span class="reg-head"><span class="reg-name">{esc(REGION_LABEL.get(region, region))}</span>'
            f'<span class="reg-count meta">{plural(len(evs), "event", "events")}</span></span>'
            f"{detail}{ICON_ARROW}</a></li>"
        )
    return [
        '      <h3 class="h4 regions-title" id="regions-title" data-i18n="events.regionsTitle">'
        "Next in each region</h3>",
        f'      <ul class="regions" role="list">{"".join(items)}</ul>',
    ]


def map_section(events: list[dict[str, Any]], today: dt.date) -> list[str]:
    return [
        '    <section class="wrap section ev-world" id="where" aria-labelledby="where-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="where-title"><span data-i18n="events.whereTitle1">Where people meet.</span> '
        '<span class="muted" data-i18n="events.whereTitle2">In-person events on the map, and the time of day '
        "around the world right now.</span></h2>",
        "      </div>",
        *world_map(events, today),
        *regions_list(events),
        "    </section>",
    ]


# ---- The year, month by month -----------------------------------------------------------------


def key_dates_text(event: dict[str, Any]) -> str:
    parts = []
    for name, value in (event.get("key_dates") or {}).items():
        label = KEY_DATE_LABEL.get(name, name.replace("_", " ").capitalize())
        if "/" in value:
            first, last = (dt.date.fromisoformat(v) for v in value.split("/"))
            parts.append(f"{label} {day_range(first, last)}")
        else:
            parts.append(f"{label} {day(dt.date.fromisoformat(value))}")
    return " · ".join(parts)


def event_row(event: dict[str, Any], today: dt.date) -> str:
    start, end = common.event_dates(event)
    bounds = month_bounds(event.get("month"))
    until = last_day(event)
    if start:
        date_html = (
            f'<p class="ev-date"><time datetime="{start.isoformat()}">{esc(day_range(start, end))}</time>'
            f"<span>{WEEKDAYS[start.weekday()]}</span></p>"
        )
    elif bounds:
        date_html = (
            f'<p class="ev-date is-expected"><span>{MONTHS[bounds[0].month - 1]}</span>'
            '<span data-i18n="events.dateNotYet">no dates yet</span></p>'
        )
    else:
        date_html = '<p class="ev-date is-expected"><span data-i18n="events.dateUnknown">not announced</span></p>'
    expected = event.get("status") == "expected"
    tags = [
        '<span class="tag tag-expected" data-i18n="events.expected">Expected</span>'
        if expected
        else f'<span class="tag tag-confirmed">{ICON_CHECK}<span data-i18n="events.confirmed">Confirmed</span></span>',
        f'<span class="tag">{esc(KIND_LABEL.get(event.get("kind", ""), "Event"))}</span>',
    ]
    if event.get("online") or event.get("hybrid"):
        tags.append(f'<span class="tag tag-online">{"Hybrid" if event.get("hybrid") else "Online"}</span>')
    if event.get("beginner_friendly"):
        tags.append('<span class="tag" data-i18n="events.beginnerTag">Good for beginners</span>')
    extra = []
    keys = key_dates_text(event)
    if keys:
        extra.append(f'<p class="meta ev-keys">{esc(keys)}</p>')
    if expected and event.get("expected_basis"):
        extra.append(
            '<p class="ev-basis"><span data-i18n="events.whyExpected">Why expected:</span> '
            f"{esc(event['expected_basis'])}</p>"
        )
    if event.get("note"):
        extra.append(f'<p class="ev-basis">{esc(event["note"])}</p>')
    count = ""
    if start and end:
        soon = " is-soon" if (start - today).days <= 14 else ""
        count = (
            f'<p class="ev-count{soon}"><span class="countdown" data-start="{start.isoformat()}" '
            f'data-end="{end.isoformat()}">{esc(countdown(start, end, today))}</span></p>'
        )
    ics = (
        f' <span aria-hidden="true">·</span> <a href="../feeds/events/{esc(event["id"])}.ics" download '
        f'aria-label="Add to calendar: {esc(event["name"])}">Add to calendar</a>'
        if start
        else ""
    )
    checked = dt.date.fromisoformat(event["checked"])
    anchor = start or (bounds[0] if bounds else None)
    attrs = (
        f' id="ev-{esc(event["id"])}" data-kind="{filter_kind(event)}" '
        f'data-region="{region_slug(event.get("region", ""))}" data-format="{event_format(event)}" '
        f'data-bf="{1 if event.get("beginner_friendly") else 0}"'
        + (f' data-start="{anchor.isoformat()}"' if anchor else "")
        + (f' data-until="{until.isoformat()}"' if until else "")
    )
    return (
        f'<li class="ev-row"{attrs}>{date_html}'
        f'<div class="ev-main"><h4 class="ev-name"><a href="{esc(event["url"])}">{esc(event["name"])}</a></h4>'
        f'<p class="meta ev-where">{esc(place(event))}</p>'
        f'<p class="ev-why">{esc(event.get("contributor_angle", ""))}</p>'
        + "".join(extra)
        + f'<p class="ev-tags">{"".join(tags)}</p>'
        f'<p class="meta ev-source"><a href="{esc(event["url"])}">{esc(host(event["url"]))}</a> checked '
        f"{esc(day(checked, year=True))}{ics}</p></div>"
        f"{count}</li>"
    )


def month_block(anchor: str, name: str, evs: list[dict[str, Any]], today: dt.date, is_open: bool) -> str:
    rows = "".join(event_row(e, today) for e in evs)
    return (
        f'      <details class="fold ev-month" id="{anchor}"{" open" if is_open else ""}>'
        f'<summary><h3 class="fold-title">{esc(name)}</h3><span class="meta ev-month-count" '
        f'data-total="{len(evs)}">{plural(len(evs), "event", "events")}</span>{ICON_CHEVRON}</summary>'
        f'<ol class="ev-rows" role="list">{rows}</ol></details>'
    )


def month_groups(events: list[dict[str, Any]], today: dt.date) -> list[tuple[str, str, list[dict[str, Any]]]]:
    """(anchor, heading, events) per month, soonest first, then the events without a date yet."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    undated = []
    this_month = dt.date(today.year, today.month, 1)
    for event in events:
        if is_call(event):
            continue
        start, _ = common.event_dates(event)
        if start:
            # Something that started before today and is still on goes under this month.
            groups[max(start, this_month).strftime("%Y-%m")].append(event)
        elif month_bounds(event.get("month")):
            groups[event["month"]].append(event)
        else:
            undated.append(event)
    out = []
    for month in sorted(groups):
        evs = sorted(
            groups[month], key=lambda e: (e.get("start") or "9999", e.get("status") != "confirmed", e["name"].lower())
        )
        out.append((f"m-{month}", f"{MONTH_NAMES[int(month[5:7]) - 1]} {month[:4]}", evs))
    if undated:
        out.append(("m-later", "Dates not announced yet", sorted(undated, key=lambda e: e["name"].lower())))
    return out


def timeline_section(events: list[dict[str, Any]], today: dt.date) -> list[str]:
    listed = [e for e in events if not is_call(e)]
    groups = month_groups(events, today)
    blocks = [month_block(a, n, evs, today, i < OPEN_MONTHS) for i, (a, n, evs) in enumerate(groups)]
    kinds = Counter(filter_kind(e) for e in listed)
    regions = Counter(e.get("region", "") for e in listed)
    kind_options = "".join(
        f'<option value="{k}">{esc(KIND_FILTER_LABEL[k])} ({kinds[k]})</option>'
        for k in ("conference", "build", "month", "day")
        if kinds[k]
    )
    region_options = "".join(
        f'<option value="{region_slug(r)}">{esc(REGION_LABEL.get(r, r))} ({regions[r]})</option>'
        for r in REGIONS
        if regions[r]
    )
    return [
        '    <section class="wrap section ev-year" id="timeline" aria-labelledby="year-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="year-title"><span data-i18n="events.yearTitle1">Month by month.</span> '
        '<span class="muted" data-i18n="events.yearTitle2">Conferences, sprints, hackathons and month-long events, '
        "soonest first.</span></h2>",
        "      </div>",
        '      <button type="button" class="btn btn-quiet btn-sm ev-filter-toggle" data-filter-toggle hidden '
        f'aria-expanded="false" aria-controls="ev-filters">{ICON_FILTER}<span data-i18n="events.filters">Filters</span>'
        '<span class="ev-active" data-active-count></span></button>',
        '      <form class="ev-filters" id="ev-filters" data-filters hidden aria-label="Filter events">',
        '        <div class="ev-filter ev-when"><span class="ev-filter-label" id="when-label" '
        'data-i18n="events.when">When</span>'
        '<div class="seg" role="group" aria-labelledby="when-label">'
        '<button type="button" data-range="" aria-pressed="true" data-i18n="events.whenAll">Any time</button>'
        '<button type="button" data-range="30" aria-pressed="false" data-i18n="events.when30">Next 30 days</button>'
        '<button type="button" data-range="90" aria-pressed="false" data-i18n="events.when90">Next 3 months</button>'
        "</div></div>",
        '        <label class="field ev-filter"><span data-i18n="events.kind">Kind</span>'
        f'<select name="kind"><option value="" data-i18n="events.kindAll">All kinds</option>{kind_options}'
        "</select></label>",
        '        <label class="field ev-filter"><span data-i18n="events.region">Region</span>'
        f'<select name="region"><option value="" data-i18n="events.regionAll">Everywhere</option>{region_options}'
        "</select></label>",
        '        <label class="field ev-filter"><span data-i18n="events.format">Format</span>'
        '<select name="format"><option value="" data-i18n="events.formatAll">Any format</option>'
        '<option value="in-person" data-i18n="events.formatPerson">In person</option>'
        '<option value="online" data-i18n="events.formatOnline">Online</option></select></label>',
        '        <label class="ev-check"><input type="checkbox" name="beginner"> '
        '<span data-i18n="events.beginnerOnly">Good for beginners</span></label>',
        "      </form>",
        f'      <p class="ev-showing" aria-live="polite" data-showing>{plural(len(listed), "event", "events")}, '
        "soonest first. Later months are folded: open one to see what is on.</p>",
        *blocks,
        '      <div class="empty-state ev-none" data-none hidden><p class="h3" data-i18n="events.noneTitle">'
        'Nothing matches these filters</p><p data-i18n="events.noneBody">Try another region or a longer time '
        'range.</p><button type="button" class="btn btn-quiet btn-sm" data-reset data-i18n="events.reset">'
        "Clear filters</button></div>",
        "    </section>",
    ]


# ---- How to get the most out of an event ------------------------------------------------------

TIPS = (
    (
        "events.tipSprintsTitle",
        "Stay for the sprints",
        "events.tipSprints",
        "Many conferences end with sprint days, where maintainers work through issues with newcomers. Some are "
        "open without a conference ticket. Set the project up on your laptop the night before, so the day goes to "
        "code, not installs.",
    ),
    (
        "events.tipNewcomerTitle",
        "Use the newcomer track",
        "events.tipNewcomer",
        "Orientation calls and office hours are there for the basic questions. Bring one, like how to run the "
        "tests or which label to start with. Just listening on your first call is fine.",
    ),
    (
        "events.tipCfpTitle",
        "Answer a call for proposals",
        "events.tipCfp",
        "Talks are not only for experts. A short talk on your first contribution, what confused you and what "
        "helped, is useful to the next newcomer. Look for help for first-time speakers on the proposals page.",
    ),
    (
        "events.tipFollowTitle",
        "Follow up within a week",
        "events.tipFollow",
        "Note who you met and which issue you looked at, then comment on it while the talk is fresh. "
        '"We met at the sprint" gives a busy maintainer the context they need.',
    ),
)


def tips_section() -> list[str]:
    items = "".join(
        f'<li class="tip"><h3 class="h4" data-i18n="{tk}">{esc(title)}</h3><p data-i18n="{bk}">{esc(body)}</p></li>'
        for tk, title, bk, body in TIPS
    )
    return [
        '    <section class="wrap section ev-tips" id="tips" aria-labelledby="tips-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="tips-title"><span data-i18n="events.tipsTitle1">Go as a contributor.</span> '
        '<span class="muted" data-i18n="events.tipsTitle2">A few habits that turn a ticket or a call link into '
        "your first merged change.</span></h2>",
        "      </div>",
        f'      <ol class="tips" role="list">{items}</ol>',
        '      <p class="tips-more"><a class="arrow-link" href="../first-pr/"><span data-i18n="events.tipsFirstPr">'
        f"Get ready with the first PR checklist</span>{ICON_ARROW}</a>"
        '<a class="arrow-link" href="../programs/"><span data-i18n="events.tipsPrograms">Programs that mentor or '
        f"pay you</span>{ICON_ARROW}</a></p>",
        "    </section>",
    ]


# ---- Calendar files ---------------------------------------------------------------------------

ICS_LINE_OCTETS = 75


def ics_escape(text: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11), the same way as radar.py's programs calendar."""
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def ics_fold(line: str) -> str:
    """Fold a content line at 75 octets (RFC 5545 3.1), never inside a UTF-8 character."""
    out: list[str] = []
    current, size = "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > ICS_LINE_OCTETS:
            out.append(current)
            current, size = " ", 1
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out)


def ics_text(lines: list[str]) -> str:
    return "\r\n".join(ics_fold(line) for line in lines) + "\r\n"


def ics_head(name: str, description: str) -> list[str]:
    return [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Open Source Radar//Events and sessions//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{ics_escape(name)}",
        f"X-WR-CALDESC:{ics_escape(description)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]


def ics_description(event: dict[str, Any], extra: Iterable[str] = ()) -> str:
    lines = [event.get("contributor_angle", ""), *extra]
    if event.get("status") == "expected" and event.get("expected_basis"):
        lines.append(f"Expected, not announced yet: {event['expected_basis']}")
    if event.get("note"):
        lines.append(event["note"])
    lines += [f"Source: {event['url']} (checked {event['checked']})", f"More: {PAGE_URL}#ev-{event['id']}"]
    return "\n".join(line for line in lines if line)


def event_vevents(event: dict[str, Any], now: dt.datetime) -> list[str]:
    """VEVENT lines: one all-day entry for a dated event, or each meeting in the next ICS_DAYS for a call."""
    stamp = event["checked"].replace("-", "") + "T000000Z"
    expected = event.get("status") == "expected"
    status = "TENTATIVE" if expected else "CONFIRMED"
    if event.get("schedule"):
        lines: list[str] = []
        for occ in occurrences(event, now, ICS_DAYS):
            label = f" ({occ['label']})" if occ.get("label") else ""
            summary = f"{event['name']}{label}" + (" (expected)" if expected else "")
            if occ.get("at"):
                uid = f"{event['id']}-{occ['at']:%Y%m%dT%H%M}{UID_SUFFIX}"
                when = [f"DTSTART:{occ['at']:%Y%m%dT%H%M%SZ}", f"DTEND:{occ['end']:%Y%m%dT%H%M%SZ}"]
                extra = [
                    f"{schedule_text(event)}, {occ['wall']} {zone_label(occ['tz'])}. The project doesn't say how "
                    "long the call runs, so it is blocked as one hour."
                ]
            else:
                uid = f"{event['id']}-{occ['day']:%Y%m%d}{UID_SUFFIX}"
                when = [
                    f"DTSTART;VALUE=DATE:{occ['day']:%Y%m%d}",
                    f"DTEND;VALUE=DATE:{occ['last'] + dt.timedelta(days=1):%Y%m%d}",
                ]
                extra = [schedule_text(event)]
            lines += [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{stamp}",
                *when,
                f"SUMMARY:{ics_escape(summary)}",
                f"DESCRIPTION:{ics_escape(ics_description(event, extra))}",
                f"URL:{event['url']}",
                f"STATUS:{status}",
                "END:VEVENT",
            ]
        return lines
    start, end = common.event_dates(event)
    if not start or not end:
        return []
    location = "" if event.get("online") and not event.get("city") else place(event)
    return [
        "BEGIN:VEVENT",
        f"UID:{event['id']}{UID_SUFFIX}",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
        # All-day ends are exclusive, so a one-day event ends the next day.
        f"DTEND;VALUE=DATE:{end + dt.timedelta(days=1):%Y%m%d}",
        f"SUMMARY:{ics_escape(event['name'] + (' (expected dates)' if expected else ''))}",
        f"DESCRIPTION:{ics_escape(ics_description(event, [key_dates_text(event)]))}",
        *([f"LOCATION:{ics_escape(location)}"] if location else []),
        f"URL:{event['url']}",
        f"STATUS:{status}",
        "TRANSP:TRANSPARENT",
        f"CATEGORIES:{ics_escape(KIND_LABEL.get(event.get('kind', ''), 'Event'))}",
        "END:VEVENT",
    ]


def write_calendars(ctx: common.Context, events: list[dict[str, Any]], now: dt.datetime) -> list[str]:
    """site/feeds/events.ics (every dated event) and site/feeds/events/<id>.ics; returns the ids written."""
    feeds = ctx.site / "feeds"
    folder = feeds / "events"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.ics"):
        old.unlink()
    written = []
    every: list[str] = []
    for event in sorted(events, key=lambda e: e["id"]):
        lines = event_vevents(event, now)
        if not lines:
            continue
        if not is_call(event):
            every += lines
        own = ics_head(event["name"], f"{event['name']}, from Open Source Radar: {PAGE_URL}")
        (folder / f"{event['id']}.ics").write_bytes(ics_text([*own, *lines, "END:VCALENDAR"]).encode("utf-8"))
        written.append(event["id"])
    full = ics_head(
        "Open source events",
        "Conferences, sprints, hackathons and month-long events for open source contributors, each checked on "
        f"its official page. Regular calls have a calendar file each on {PAGE_URL}",
    )
    (feeds / "events.ics").write_bytes(ics_text([*full, *every, "END:VCALENDAR"]).encode("utf-8"))
    return written


# ---- For other pages (home) and the browser ---------------------------------------------------


def next_meeting(event: dict[str, Any], now: dt.datetime) -> dict[str, Any] | None:
    """The next meeting of a call from ``now``, or None when its rule can't be worked out."""
    found = occurrences(event, now, 400)
    return found[0] if found else None


def session_line(event: dict[str, Any], now: dt.datetime) -> str:
    """Plain text for a call on another page: 'Next Tue 19 Jan, 08:30 UTC · Third Tuesday of each month'."""
    rule = schedule_text(event).split(";")[0]
    occ = next_meeting(event, now)
    if occ and occ.get("at"):
        at = occ["at"]
        return f"Next {WEEKDAYS[at.weekday()]} {at.day} {MONTHS[at.month - 1]}, {at:%H:%M} UTC · {rule}"
    if occ:
        return f"Next {day(occ['day'])} · {rule}"
    return rule


def browser_data(events: list[dict[str, Any]], now: dt.datetime) -> list[dict[str, Any]]:
    out = []
    for event in events:
        item = dict(event)
        if event.get("schedule") or event.get("recurrence"):
            item["schedule_text"] = schedule_text(event)
        if event.get("schedule"):
            item["next"] = [
                utc_iso(o["at"]) if o.get("at") else o["day"].isoformat() for o in occurrences(event, now, 60)[:6]
            ]
        out.append(item)
    return out


def counts_for(events: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "dated": sum(1 for e in events if not is_call(e)),
        "calls": sum(1 for e in events if is_call(e)),
        "confirmed": sum(1 for e in events if e.get("status") == "confirmed"),
        "expected": sum(1 for e in events if e.get("status") == "expected"),
    }


# ---- Structured data and the answer at the top ---------------------------------------------------


def event_node(event: dict[str, Any]) -> dict[str, Any] | None:
    """A schema.org Event for one confirmed, dated event; None for anything Radar would have to guess.

    Expected events (last year's dates) and regular calls are left out, and so are venues: the data has the
    city and country, so that is what the address says. Month-long programs (GSoC, LFX, Season of KDE,
    24 Pull Requests) are left out too: their dates are an application window or a term, not an event, and
    some are inferred. They stay on the page and on /programs/.
    """
    start, end = common.event_dates(event)
    if (
        event.get("status") != "confirmed"
        or start is None
        or is_call(event)
        or event.get("multi_city")
        or event.get("kind") == "month-long"
    ):
        return None
    online, hybrid = bool(event.get("online")), bool(event.get("hybrid"))
    places: list[dict[str, Any]] = []
    if not online:
        address = {"@type": "PostalAddress"}
        if event.get("city"):
            address["addressLocality"] = city_name(event)
        if event.get("country"):
            address["addressCountry"] = event["country"]
        if len(address) == 1:
            return None
        places.append({"@type": "Place", "name": place(event).removesuffix(" and online"), "address": address})
    if online or hybrid:
        places.append({"@type": "VirtualLocation", "url": event["url"]})
    mode = "Mixed" if hybrid else "Online" if online else "Offline"
    node: dict[str, Any] = {
        "@type": "Event",
        # The row on the page has id="ev-<id>", so the @id is also a working link.
        "@id": f"{common.SITE_URL}{SLUG}/#ev-{event['id']}",
        "name": event["name"],
        "startDate": start.isoformat(),
        "endDate": (end or start).isoformat(),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": f"https://schema.org/{mode}EventAttendanceMode",
        "location": places[0] if len(places) == 1 else places,
        "url": event["url"],
    }
    if event.get("contributor_angle"):
        node["description"] = event["contributor_angle"]
    return node


def event_nodes(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    nodes = [node for node in (event_node(e) for e in events) if node]
    return sorted(nodes, key=lambda n: (n["startDate"], n["name"]))


def coming_up(events: list[dict[str, Any]], today: dt.date, count: int = 3) -> str:
    """'Coming up: FOSDEM 2027 in Brussels, Belgium from 30 Jan 2027, ...', confirmed dates only."""
    picks = []
    for event in events:
        start, _ = common.event_dates(event)
        if event.get("status") != "confirmed" or start is None or start < today or is_call(event):
            continue
        picks.append((start, event))
    picks.sort(key=lambda pair: (pair[0], pair[1]["name"]))
    if not picks:
        return ""
    bits = []
    for start, event in picks[:count]:
        where = place(event)
        where = "online" if where == "Online" else f"in {where}"
        bits.append(f"{event['name']} {where}, from {long_day(start)}")
    return "Coming up, with dates on the official page: " + "; ".join(bits) + "."


def render(ctx: common.Context) -> bool:
    events = site_events(ctx)
    now = scan_time(ctx)
    ctx.write_site_data("events", browser_data(events, now))
    write_calendars(ctx, events, now)
    counts = counts_for(events)
    if events:
        content = [
            *head(counts, min(e["checked"] for e in events), coming_up(events, ctx.today)),
            f"    <!-- content:{SLUG} -->",
            *this_week(events, now),
            *calls_list(events, ctx.today),
            *map_section(events, ctx.today),
            *timeline_section(events, ctx.today),
        ]
    else:
        # Every listed event has ended (or the data is missing): say so plainly, keep the advice.
        content = [
            *common.page_head(TITLE, LEDE, title_key="events.title"),
            f"    <!-- content:{SLUG} -->",
            '    <section class="wrap section ev-none-yet" aria-labelledby="none-yet-title">',
            '      <div class="empty-state"><p class="h3" id="none-yet-title" data-i18n="events.noneYetTitle">No '
            'events are listed right now</p><p data-i18n="events.noneYetBody">Everything we had checked has '
            "ended. New dates are added as soon as the official pages announce them.</p></div>",
            "    </section>",
        ]
    body = [*content, *tips_section(), f"    <!-- /content:{SLUG} -->"]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title="Open source events and online sessions for new contributors",
            description=f"{counts['dated']} open source events and {counts['calls']} regular online calls for new "
            "contributors, each checked on its official page, with times in your own time zone.",
            body=body,
            section="events",
            next_kind="events",
            css="events",
            i18n="events",
            scripts=["events.js"],
            head_extra=[
                '<link rel="alternate" type="text/calendar" title="Open source events" href="../feeds/events.ics">'
            ],
            page_type="CollectionPage",
            breadcrumbs=[("Open Source Radar", common.SITE_URL), ("Events", f"{common.SITE_URL}{SLUG}/")],
            ld_nodes=event_nodes(events),
            **preview(events, counts, ctx.today),
        ),
    )
    return True


def preview(events: list[dict[str, Any]], counts: dict[str, int], today: dt.date) -> dict[str, str]:
    """Link preview text with live numbers: how many events and calls, the next one, and when they were checked."""
    if not events:
        return {}
    dated = sorted(
        (start, e["name"]) for e in events if not is_call(e) for start, _ in [common.event_dates(e)] if start
    )
    upcoming = [(start, name) for start, name in dated if start >= today]
    # The oldest check, like the page head: "checked 24 Dec" must hold for every event counted.
    days = sorted(e["checked"] for e in events if e.get("checked"))
    checked = common.day(dt.date.fromisoformat(days[0])) if days else ""
    title = f"{num(counts['dated'])} open source events and {num(counts['calls'])} online calls for contributors"
    if checked:
        title += f", checked {checked}"
    description = (
        f"Next: {upcoming[0][1]}, {common.day(upcoming[0][0], year=True)}. " if upcoming else ""
    ) + "Each event links its official page, with times in your own time zone."
    return {"og_title": title, "og_description": description}
