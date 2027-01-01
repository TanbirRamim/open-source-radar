"""The programs timeline: one row per program, its windows as bars on a month scale, a line for today.

Used in full on /programs/ and compact on the home page. Solid bars are confirmed dates; dashed
outlines are expected ones (last year's timeline, not announced yet). Every bar has a text
equivalent for screen readers, and below 720px the bars give way to the next date as text.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from .common import MONTHS, day, day_range, esc, iso

KIND_CLASS = {"apply": "apply", "event": "event", "opens": "opens", "info": "info"}
WORDS = {"apply": "applications", "event": "event", "opens": "opens", "info": "milestone"}


def _add_months(value: dt.date, months: int) -> dt.date:
    year, month = divmod(value.month - 1 + months, 12)
    return dt.date(value.year + year, month + 1, 1)


def window(today: dt.date, months: int) -> tuple[dt.date, dt.date]:
    start = dt.date(today.year, today.month, 1)
    return start, _add_months(start, months)


def _pct(value: dt.date, start: dt.date, end: dt.date) -> float:
    span = (end - start).days
    return max(0.0, min(100.0, (value - start).days / span * 100))


def next_milestone(program: dict[str, Any], today: dt.date) -> tuple[str, dt.date, str] | None:
    """(what, day, status) for the next thing to act on: a window closing, else one opening, else a start."""
    closing, opening, starting = [], [], []
    for entry in program.get("dates", []):
        start, end = iso(entry.get("start")), iso(entry.get("end"))
        if start is None:
            continue
        status = entry.get("status", "confirmed")
        kind = entry.get("type")
        if kind == "apply":
            last = end or start
            if start <= today <= last or (end is None and today <= start):
                closing.append(("closes", last, status))
            elif start > today:
                opening.append(("opens", start, status))
        elif kind == "opens" and start >= today:
            opening.append(("opens", start, status))
        elif kind == "event" and start >= today:
            starting.append(("starts", start, status))
    for group in (closing, opening, starting):
        if group:
            return min(group, key=lambda item: item[1])
    return None


def rows_for(programs: list[dict[str, Any]], today: dt.date, months: int) -> list[dict[str, Any]]:
    start, end = window(today, months)
    rows = []
    for program in programs:
        bars = []
        for entry in program.get("dates", []):
            kind = entry.get("type")
            if kind not in KIND_CLASS:
                continue
            first = iso(entry.get("start"))
            if first is None:
                continue
            last = iso(entry.get("end")) or first
            if last < start or first >= end:
                continue
            bars.append({"entry": entry, "kind": kind, "first": first, "last": last})
        nxt = next_milestone(program, today)
        if not bars or nxt is None:
            continue
        rows.append({"program": program, "bars": bars, "next": nxt})
    rows.sort(key=lambda row: (row["next"][1], row["program"]["name"].lower()))
    return rows


def gantt_html(
    programs: list[dict[str, Any]],
    today: dt.date,
    *,
    months: int = 12,
    limit: int | None = None,
    href_prefix: str = "#",
    caption_id: str = "timeline-title",
    indent: str = "    ",
) -> list[str]:
    """The timeline as HTML lines. ``href_prefix`` + program id links each name ("#" on /programs/)."""
    start, end = window(today, months)
    rows = rows_for(programs, today, months)
    if limit:
        rows = rows[:limit]
    if not rows:
        return []
    scale = []
    for index in range(months):
        month = _add_months(start, index)
        # The year on January, and on the first month unless January follows straight after ("Dec 2026"
        # next to "Jan 2027" runs together). A short window (the home page) leaves the year out.
        with_year = months > 6 and (month.month == 1 or (index == 0 and month.month != 12))
        label = MONTHS[month.month - 1] + (f" {month.year}" if with_year else "")
        scale.append(f'<span style="--s:{_pct(month, start, end):.3f}%">{esc(label)}</span>')
    out = [
        f'<div class="gantt" role="group" aria-labelledby="{esc(caption_id)}" '
        f'style="--today:{_pct(today, start, end):.3f}%;--t:{_pct(today, start, end) / 100:.4f}">',
        '  <div class="gantt-head" aria-hidden="true">',
        '    <span class="gantt-corner"></span>',
        f'    <div class="gantt-scale">{"".join(scale)}<i class="gantt-today-label">Today</i></div>',
        '    <span class="gantt-corner"></span>',
        "  </div>",
        '  <ol class="gantt-rows" role="list">',
    ]
    for row in rows:
        program = row["program"]
        name = program["name"] + (f" {program['edition']}" if program.get("edition") else "")
        what, when, status = row["next"]
        days = (when - today).days
        soon = " is-soon" if what == "closes" and days <= 14 else ""
        extra = []
        if program.get("paid"):
            extra.append("paid")
        bars = []
        lengths = [bar["last"] - bar["first"] for bar in row["bars"]]
        for bar, length in zip(row["bars"], lengths, strict=True):
            entry = bar["entry"]
            left = _pct(bar["first"], start, end)
            right = _pct(bar["last"] + dt.timedelta(days=1), start, end)
            expected = entry.get("status") == "expected"
            cls = f"bar bar-{KIND_CLASS[bar['kind']]}{' is-expected' if expected else ''}"
            when_text = day_range(bar["first"], bar["last"] if bar["last"] != bar["first"] else None)
            text = f"{entry.get('label', WORDS[bar['kind']])}: {when_text}{', expected' if expected else ''}"
            # Shorter bars are drawn on top, so a one-day deadline shows inside a longer window. The
            # order in the page stays the order of the dates, which is what a screen reader follows.
            layer = sum(other > length for other in lengths)
            bars.append(
                f'<span class="{cls}" style="--s:{left:.3f}%;--e:{right:.3f}%;--z:{layer}" title="{esc(text)}">'
                f'<span class="visually-hidden">{esc(text)}</span></span>'
            )
        status_tag = ' <span class="tag tag-expected">Expected</span>' if status == "expected" else ""
        out += [
            f'    <li class="gantt-row" data-until="{when.isoformat()}">',
            f'      <a class="gantt-name" href="{esc(href_prefix)}{esc(program["id"])}">{esc(name)}'
            + (f' <span class="gantt-paid">{esc(", ".join(extra))}</span>' if extra else "")
            + "</a>",
            f'      <div class="gantt-track">{"".join(bars)}</div>',
            f'      <p class="gantt-next{soon}"><span class="gantt-what">{esc(what)} {esc(day(when))}</span>'
            f'{status_tag} <time class="countdown" datetime="{when.isoformat()}" data-countdown="{esc(what)}">'
            f"{esc(_in_days(days))}</time></p>",
            "    </li>",
        ]
    out += [
        "  </ol>",
        "</div>",
    ]
    return [f"{indent}{line}" for line in out]


def _in_days(days: int) -> str:
    if days <= 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 60:
        return f"in {days} days"
    if days < 120:
        return f"in {days // 7} weeks"
    return f"in {days // 30} months"
