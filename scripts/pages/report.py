"""/report/2026/: State of beginner issues 2026, the yearly edition.

Built from the current scan (data/issues.json), the monthly snapshots (data/stats/<YYYY-MM>.json) and the
daily snapshots of how long beginner issues stay free (data/snapshots/daily/, from radar.py
record_daily_snapshot()). Every number is computed here at render time.

While the scan day is still in the edition's year, each render recomputes the numbers and keeps them in
data/reports/<year>.json (committed by the refresh, like the monthly snapshots). Once the year is over,
the page is rendered from that file, so the edition stays as it was on the last scan of the year.

Each finding has a chart (inline SVG, drawn with percentages so the labels keep their size on a phone),
a table view, a CSV file next to the page, and Download PNG and Copy link buttons (assets/report.js).
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import statistics
from typing import Any

from . import common
from .common import ICON_ARROW, esc, num

YEAR = 2026
SLUG = f"report/{YEAR}"
TITLE = f"State of beginner issues {YEAR}"
# The day the first edition went live (#1035, merged 2026-12-26 04:35 UTC). The page re-renders with every deploy
# while the year lasts, so datePublished stays fixed and dateModified follows the scan.
PUBLISHED = dt.date(2026, 12, 26)
# Projects need at least this many outside pull requests in 90 days to count in the merge-speed chart.
# Same as STATS_MIN_EXTERNAL_PRS in radar.py.
MIN_OUTSIDE_PRS = 10
AGE_BUCKETS = (
    ("Under a month", 0, 30),
    ("1 to 6 months", 31, 182),
    ("6 to 12 months", 183, 365),
    ("1 to 2 years", 366, 730),
    ("2 to 5 years", 731, 1826),
    ("Over 5 years", 1827, None),
)
MERGE_BUCKETS = (
    ("Under a day", 0, 24),
    ("1 to 7 days", 24, 24 * 7),
    ("1 to 4 weeks", 24 * 7, 24 * 28),
    ("Over 4 weeks", 24 * 28, None),
)
LANGUAGES_SHOWN = 10
# The daily measurement is reported once it has this many days and this many issues seen leaving.
MIN_DAYS_FOR_FREE_TIME = 28
MIN_LEFT_FOR_FREE_TIME = 100


def pct(part: int, whole: int) -> int:
    return round(100 * part / whole) if whole else 0


def _age(issue: dict[str, Any], today: dt.date) -> int | None:
    try:
        return (today - dt.date.fromisoformat(issue["created"])).days
    except (KeyError, TypeError, ValueError):
        return None


def monthly_snapshots(ctx: common.Context) -> list[dict[str, Any]]:
    folder = ctx.root / "data" / "stats"
    out = []
    for path in sorted(folder.glob(f"{YEAR}-[0-9][0-9].json")) if folder.is_dir() else []:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("beginner_issues"), int):
            out.append({"month": path.stem, **data})
    return out


def count(value: Any) -> int:
    """A count from a snapshot file, 0 when it isn't a whole number (a hand-edited or broken file)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def daily_snapshots(ctx: common.Context) -> list[dict[str, Any]]:
    """The daily files that read cleanly. A broken one is left out, it never stops the render."""
    folder = ctx.root / "data" / "snapshots" / "daily"
    out = []
    for path in sorted(folder.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].json")) if folder.is_dir() else []:
        try:
            dt.date.fromisoformat(path.stem)
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("day") == path.stem:
            out.append(data)
    return out


def number_word(n: int) -> str:
    """2 -> 'two' up to nine, then figures."""
    words = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    return words[n] if 0 <= n < len(words) else num(n)


def age_span(days: int) -> str:
    """547 -> 'about 18 months', 40 -> '40 days', 900 -> 'about 2 years'. For headlines; the text keeps days."""
    if days < 60:
        return f"{num(days)} days"
    if days < 730:
        return f"about {round(days / 30.4375)} months"
    return f"about {round(days / 365.25)} years"


def compute(ctx: common.Context) -> dict[str, Any] | None:
    """Every number on the page, from the scan and the snapshots. None when there are no beginner issues."""
    repos = ctx.repositories
    beginner = common.free_beginner_issues(repos, ctx.issues)
    dated = [(i, a) for i in beginner if (a := _age(i, ctx.today)) is not None]
    if not dated:
        return None
    ages = [a for _, a in dated]
    projects = sorted({i["repo"] for i in beginner})

    age_rows = []
    reply_rows = []
    for label, low, high in AGE_BUCKETS:
        group = [i for i, a in dated if a >= low and (high is None or a <= high)]
        age_rows.append([label, len(group)])
        replied = sum(bool(i.get("maintainer_replied")) for i in group)
        reply_rows.append([label, pct(replied, len(group)), replied, len(group)])

    by_language: dict[str, int] = {}
    for issue in beginner:
        language = repos[issue["repo"]].get("language") or "Other"
        by_language[language] = by_language.get(language, 0) + 1
    languages = sorted(by_language.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    language_rows = [[name, total] for name, total in languages[:LANGUAGES_SHOWN]]
    rest = sum(total for _, total in languages[LANGUAGES_SHOWN:])

    busy = []
    for name in projects:
        stats = repos[name].get("external_prs") or {}
        hours = stats.get("median_time_to_merge_hours")
        if (stats.get("created_in_window") or 0) >= MIN_OUTSIDE_PRS and hours is not None:
            busy.append((hours, stats.get("merge_rate")))
    merge_rows = [
        [label, sum(1 for h, _ in busy if h >= low and (high is None or h < high))]
        for label, low, high in MERGE_BUCKETS
    ]
    # A fast median says nothing about how many get merged: it is over the merged pull requests only.
    week_low_rate = sum(1 for h, rate in busy if h < 24 * 7 and isinstance(rate, (int, float)) and rate < 0.5)

    def share(test: Any) -> list[int]:
        count = sum(1 for name in projects if test(repos[name]))
        return [pct(count, len(projects)), count]

    rule_rows = [
        ["Has a contributing guide", *share(lambda r: bool(r.get("guide")))],
        [
            "Says something about AI use",
            *share(lambda r: (r.get("policy") or {}).get("ai") in ("restricted", "disclose", "policy")),
        ],
        ["Asks for a CLA", *share(lambda r: bool((r.get("policy") or {}).get("cla")))],
        ["Asks for a DCO sign-off", *share(lambda r: bool((r.get("policy") or {}).get("dco")))],
        ["Restricts AI use", *share(lambda r: (r.get("policy") or {}).get("ai") == "restricted")],
    ]

    months = [
        {
            "month": snap["month"],
            "beginner_issues": snap.get("beginner_issues"),
            "projects": snap.get("projects"),
            "median_age_days": snap.get("median_age_days"),
            "opened_last_30_days": snap.get("opened_last_30_days"),
            "maintainer_replied_pct": round(100 * snap["maintainer_replied_share"])
            if isinstance(snap.get("maintainer_replied_share"), (int, float))
            else None,
        }
        for snap in monthly_snapshots(ctx)
    ]

    days = [d for d in daily_snapshots(ctx) if str(d.get("day", "")).startswith(f"{YEAR}-")]
    left_hours = [h for d in days if isinstance(d.get("left_hours"), list) for h in d["left_hours"] if count(h) == h]
    daily = {
        "days": len(days),
        "first_day": days[0]["day"] if days else None,
        "became_free": sum(count(d.get("became_free")) for d in days),
        "left": sum(count(d.get("left")) for d in days),
        "measured": len(left_hours),
        "median_hours": statistics.median(left_hours) if left_hours else None,
    }

    replied = sum(bool(i.get("maintainer_replied")) for i in beginner)
    config = ctx.config or {}
    # The two figures the headline quotes come from radar.headline_numbers(), like every other page.
    headline = ctx.headline or {}
    return {
        "year": YEAR,
        "generated_at": ctx.generated_at,
        "issues": headline.get("beginner", len(beginner)),
        "projects": headline.get("beginner_projects", len(projects)),
        "languages": len(by_language),
        "median_age_days": round(statistics.median(ages)),
        "older_than_year": sum(1 for a in ages if a > 365),
        "opened_last_30_days": sum(1 for a in ages if a <= 30),
        "replied": replied,
        "ages": age_rows,
        "replies": reply_rows,
        "languages_top": language_rows,
        "languages_rest": rest,
        "merge": merge_rows,
        "busy_projects": len(busy),
        "week_low_merge_rate": week_low_rate,
        "rules": rule_rows,
        "months": months,
        "daily": daily,
        # The scan rules behind these numbers (scripts/config.toml), for the method section.
        "rules_used": {
            "pushed_within_days": (config.get("discovery") or {}).get("pushed_within_days"),
            "updated_within_days": (config.get("issues") or {}).get("updated_within_days"),
            "claim_within_days": (config.get("issues") or {}).get("claim_within_days"),
            "policy_refresh_days": (config.get("policy") or {}).get("refresh_days"),
        },
    }


# ---- Charts --------------------------------------------------------------------------------------

ROW_H = 48


def bar_chart(
    chart_id: str, title: str, rows: list[tuple[str, float, str, str]], *, unit_max: float | None = None
) -> list[str]:
    """Horizontal bars, one row per (label, value, shown value, tooltip). Geometry is in percent of the
    width, so the 15px labels stay 15px on a phone. The value sits just past the end of its bar."""
    top = unit_max or max((value for _, value, _, _ in rows), default=0) or 1
    height = ROW_H * len(rows) + 4
    out = [
        f'        <svg class="rp-svg" width="100%" height="{height}" role="img" aria-labelledby="{chart_id}-title">',
        f'          <line class="rp-axis" x1="0.5" x2="0.5" y1="21" y2="{height - 6}"/>',
    ]
    for index, (label, value, shown, tip) in enumerate(rows):
        y = index * ROW_H
        other = label.endswith("other languages")
        width = round(78 * value / top, 2)
        out += [
            '          <g class="rp-row">',
            f"            <title>{esc(tip)}</title>",
            f'            <rect class="rp-hit" x="0" y="{y}" width="100%" height="{ROW_H}"/>',
            f'            <text class="rp-label" x="0" y="{y + 14}">{esc(label)}</text>',
            f'            <rect class="rp-bar{" is-other" if other else ""}" x="1" y="{y + 23}" width="{width}%" '
            'height="14" rx="3"/>',
            f'            <text class="rp-value" x="{width}%" dx="10" y="{y + 35}">{esc(shown)}</text>',
            "          </g>",
        ]
    out.append("        </svg>")
    return out


def table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{esc(num(c) if isinstance(c, int) else c)}</td>" for c in row) + "</tr>" for row in rows
    )
    return [
        '        <details class="rp-table">',
        "          <summary>Show as a table</summary>",
        f'          <div class="table-scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>',
        "        </details>",
    ]


def csv_text(headers: list[str], rows: list[list[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue()


def finding(
    chart_id: str,
    heading: str,
    text: str,
    chart: list[str],
    headers: list[str],
    rows: list[list[Any]],
    source: str,
) -> list[str]:
    return [
        f'    <section class="wrap section rp-finding" id="{chart_id}" aria-labelledby="{chart_id}-title">',
        f'      <h2 class="h2 rp-title" id="{chart_id}-title">{esc(heading)}</h2>',
        f'      <p class="rp-text">{text}</p>',
        '      <figure class="rp-figure">',
        *chart,
        f'        <figcaption class="note">{esc(source)}</figcaption>',
        "      </figure>",
        *table(headers, rows),
        '      <div class="rp-actions">',
        f'        <button type="button" class="btn btn-quiet btn-sm" data-png="{chart_id}" hidden>Download '
        "PNG</button>",
        f'        <a class="btn btn-quiet btn-sm" href="{chart_id}.csv" download>Download CSV</a>',
        f'        <button type="button" class="btn btn-quiet btn-sm" data-link="{chart_id}" hidden>Copy link</button>',
        f'        <span class="rp-status note" id="{chart_id}-status" aria-live="polite"></span>',
        "      </div>",
        "    </section>",
    ]


def _lower(label: str) -> str:
    return label[0].lower() + label[1:]


def build(ctx: common.Context, data: dict[str, Any]) -> tuple[list[str], dict[str, Any], dict[str, str]]:
    """The page body, the chart data for report.js and the CSV files."""
    checked = common.day(common.iso(data["generated_at"][:10]) or ctx.today, year=True)
    source = f"Open Source Radar, scan of {checked}."
    issues, projects = data["issues"], data["projects"]
    charts: dict[str, Any] = {}
    files: dict[str, str] = {}
    body: list[str] = []

    def add(
        chart_id: str,
        heading: str,
        text: str,
        rows: list[tuple[str, float, str, str]],
        headers: list[str],
        table_rows: list[list[Any]],
        *,
        unit_max: float | None = None,
        unit: str = "",
    ) -> None:
        charts[chart_id] = {
            "title": heading,
            "rows": [[label, value, shown] for label, value, shown, _ in rows],
            "max": unit_max,
            "unit": unit,
            "source": source,
        }
        files[f"{chart_id}.csv"] = csv_text(headers, table_rows)
        body.extend(
            finding(
                chart_id,
                heading,
                text,
                bar_chart(chart_id, heading, rows, unit_max=unit_max),
                headers,
                table_rows,
                source,
            )
        )

    # 1. Age
    older = pct(data["older_than_year"], issues)
    add(
        "age",
        f"Half of the free beginner issues are {age_span(data['median_age_days'])} old or more",
        f"Radar found <b>{num(issues)}</b> beginner issues that nobody has taken, in {num(projects)} projects. "
        f"The median age is {num(data['median_age_days'])} days. {older}% of them were opened more than a year "
        f"ago, and {num(data['opened_last_30_days'])} in the last 30 days. "
        "An old issue can still be a good one, but read the comments first: the code may have moved on.",
        [
            (label, count, num(count), f"{label}: {num(count)} issues ({pct(count, issues)}%)")
            for label, count in data["ages"]
        ],
        ["Age", "Free beginner issues"],
        [[label, count] for label, count in data["ages"]],
    )

    # 2. Languages
    top_name, top_count = data["languages_top"][0]
    rows = [(name, count, num(count), f"{name}: {num(count)} issues") for name, count in data["languages_top"]]
    table_rows = [[name, count] for name, count in data["languages_top"]]
    if data["languages_rest"]:
        rest_label = f"{num(data['languages'] - len(data['languages_top']))} other languages"
        rows.append(
            (
                rest_label,
                data["languages_rest"],
                num(data["languages_rest"]),
                f"{rest_label}: {num(data['languages_rest'])} issues",
            )
        )
        table_rows.append([rest_label, data["languages_rest"]])
    add(
        "languages",
        f"{top_name} has the most free beginner issues",
        f"{num(top_count)} of the {num(issues)} are in {esc(top_name)} projects, out of {num(data['languages'])} "
        "languages in all. "
        "The count follows how many projects Radar scans per language, so read it as where to look, not as which "
        "language needs help most.",
        rows,
        ["Language", "Free beginner issues"],
        table_rows,
    )

    # 3. Replies
    replies = [row for row in data["replies"] if row[3]]
    low = min(replies, key=lambda r: (r[1], r[0]))
    high = max(replies, key=lambda r: (r[1], r[0]))
    add(
        "replies",
        f"A maintainer has replied on {pct(data['replied'], issues)}% of free beginner issues",
        f"It changes with age: {low[1]}% of issues {_lower(low[0])} old have a reply from someone on the "
        f"project team, against {high[1]}% of issues {_lower(high[0])} old. An issue with a reply is one "
        "where you know someone is reading.",
        [
            (label, share, f"{share}%", f"{label}: {num(replied)} of {num(total)} with a maintainer reply")
            for label, share, replied, total in replies
        ],
        ["Age", "Share with a maintainer reply (%)", "With a reply", "Issues"],
        [list(row) for row in replies],
        unit_max=100,
        unit="%",
    )

    # 4. Merge speed
    busy = data["busy_projects"]
    if busy:
        within_week = data["merge"][0][1] + data["merge"][1][1]
        low_rate = data.get("week_low_merge_rate")
        caveat = (
            f" A quick median doesn't mean most get merged: in {num(low_rate)} of those {num(within_week)} "
            "projects, fewer than half of the outside pull requests had been merged when Radar checked."
            if isinstance(low_rate, int) and low_rate
            else ""
        )
        add(
            "merge-speed",
            f"In {num(within_week)} of {num(busy)} busy projects, a merged outside pull request typically lands "
            "within a week",
            f"These are the projects with free beginner issues that got at least {MIN_OUTSIDE_PRS} pull requests "
            "from people outside the team in the last 90 days. The chart groups them by the median time it took "
            f"to merge the ones that were merged. In {num(data['merge'][0][1])} projects that median is under a "
            f"day.{caveat}",
            [(label, count, num(count), f"{label}: {num(count)} projects") for label, count in data["merge"]],
            ["Median time to merge a merged outside pull request", "Projects"],
            [[label, count] for label, count in data["merge"]],
        )

    # 5. Rules
    rules = data["rules"]
    add(
        "rules",
        f"{rules[0][1]}% have a contributing guide, {rules[1][1]}% say something about AI",
        f"Radar looked at the {num(projects)} projects with free beginner issues. It reads each project's "
        "contributing files for a CLA, a DCO sign-off and an AI policy, so you know before you start. "
        f"{rules[2][1]}% ask for a CLA and {rules[3][1]}% for a DCO sign-off.",
        [
            (label, share, f"{share}%", f"{label}: {num(count)} of {num(projects)} projects")
            for label, share, count in rules
        ],
        ["Rule", "Share of projects (%)", "Projects"],
        [[label, share, count] for label, share, count in rules],
        unit_max=100,
        unit="%",
    )
    return body, charts, files


def month_name(month: str) -> str:
    """'2026-11' -> 'Nov 2026'."""
    return common.day(dt.date.fromisoformat(f"{month}-01"), year=True).split(" ", 1)[1]


def months_section(data: dict[str, Any]) -> tuple[list[str], str]:
    months = data["months"]
    if not months:
        return [], ""
    headers = [
        "Month",
        "Free beginner issues",
        "Projects",
        "Median age (days)",
        "Opened in last 30 days",
        "Maintainer replied (%)",
    ]
    rows = [
        [
            month_name(m["month"]),
            m["beginner_issues"],
            m["projects"],
            m["median_age_days"],
            m["opened_last_30_days"],
            m["maintainer_replied_pct"],
        ]
        for m in months
    ]
    # The scan this edition is built on, so the table ends on the numbers at the top of the page.
    scanned = common.iso(str(data.get("generated_at") or "")[:10])
    if scanned:
        rows.append(
            [
                f"{common.day(scanned, year=True)} (this report)",
                data["issues"],
                data["projects"],
                data["median_age_days"],
                data["opened_last_30_days"],
                pct(data["replied"], data["issues"]),
            ]
        )
    note = ""
    first_projects = months[0]["projects"] or 0
    if first_projects and data["projects"] > first_projects:
        # The latest scan is not a kept month, but it is the number at the top of this page.
        note = (
            f" The last row is the scan this edition is built on: {num(data['projects'])} projects against "
            f"{num(first_projects)} in {rows[0][0]}. Radar adds projects as it finds them, so a bigger count says "
            "more about Radar's list than about open source."
        )
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    body_rows = "".join(
        "<tr>"
        + "".join(f"<td>{'' if c is None else esc(num(c) if isinstance(c, int) else c)}</td>" for c in row)
        + "</tr>"
        for row in rows
    )
    return [
        '    <section class="wrap section rp-finding" id="months" aria-labelledby="months-title">',
        '      <h2 class="h2 rp-title" id="months-title">Month by month</h2>',
        '      <p class="rp-text">Radar keeps the first scan of each month as it was, starting with '
        f"{esc(rows[0][0])}. "
        f"These are the {number_word(len(months))} it kept in {YEAR}.{esc(note)}</p>"
        if len(months) > 1
        else '      <p class="rp-text">Radar keeps the first scan of each month as it was, starting with '
        f"{esc(rows[0][0])}."
        f"{esc(note)}</p>",
        '      <div class="table-scroll '
        f'rp-months"><table><thead><tr>{head}</tr></thead><tbody>{body_rows}</tbody></table></div>',
        '      <div class="rp-actions">',
        '        <a class="btn btn-quiet btn-sm" href="months.csv" download>Download CSV</a>',
        '        <button type="button" class="btn btn-quiet btn-sm" data-link="months" hidden>Copy link</button>',
        '        <span class="rp-status note" id="months-status" aria-live="polite"></span>',
        "      </div>",
        "    </section>",
    ], csv_text(headers, rows)


def rule_days(ctx: common.Context, data: dict[str, Any], key: str, section: str, default: int) -> int:
    """A scan rule in days: as kept with the edition, else from scripts/config.toml, else Radar's default."""
    value = (data.get("rules_used") or {}).get(key)
    if not isinstance(value, int):
        value = ((ctx.config or {}).get(section) or {}).get(key)
    return value if isinstance(value, int) and value > 0 else default


def span_words(days: int) -> str:
    """180 -> 'six months', 60 -> 'two months', 21 -> 'three weeks', 7 -> 'a week', 10 -> '10 days'."""
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 9: "nine", 12: "twelve"}
    if days % 30 == 0 or days in (182, 183, 365):
        months = 12 if days >= 360 else days // 30
        return "a month" if months == 1 else f"{words.get(months, str(months))} months"
    if days % 7 == 0:
        weeks = days // 7
        return "a week" if weeks == 1 else f"{words.get(weeks, str(weeks))} weeks"
    return "a day" if days == 1 else f"{days} days"


def free_time_note(data: dict[str, Any]) -> str:
    """One paragraph for the method section on the daily measurement of how long an issue stays free."""
    link = '<a href="https://github.com/TanbirRamim/open-source-radar/tree/main/data/snapshots">data/snapshots</a>'
    daily = data["daily"]
    if not (daily["days"] and daily["first_day"]):
        return (
            "This edition can't say how long a beginner issue stays free, only how old the free ones are. Radar "
            f"starts writing that down with the next refresh, one small file a day in {link}."
        )
    first = common.day(dt.date.fromisoformat(daily["first_day"]), year=True)
    days = f"{num(daily['days'])} day{'s' if daily['days'] != 1 else ''}"
    text = (
        f"Since {esc(first)}, Radar writes down when each beginner issue turns up on the list and when it leaves "
        f"it, one small file a day in {link}. Issues that age out and projects that join or leave are counted "
        "apart. "
    )
    if (
        daily["days"] >= MIN_DAYS_FOR_FREE_TIME
        and daily["measured"] >= MIN_LEFT_FOR_FREE_TIME
        and daily["median_hours"] is not None
    ):
        hours = daily["median_hours"]
        words = f"{round(hours)} hours" if hours < 48 else f"{round(hours / 24)} days"
        return text + (
            f"Over {days}, of the {num(daily['measured'])} issues seen both arriving and leaving, half were free "
            f"for less than {words}."
        )
    return text + f"This edition had {days} of it, too few to say how long an issue stays free, so it doesn't."


def method_section(ctx: common.Context, data: dict[str, Any]) -> list[str]:
    pushed = span_words(rule_days(ctx, data, "pushed_within_days", "discovery", 60))
    claim = span_words(rule_days(ctx, data, "claim_within_days", "issues", 21))
    stale = span_words(rule_days(ctx, data, "updated_within_days", "issues", 180))
    policy = span_words(rule_days(ctx, data, "policy_refresh_days", "policy", 7))
    return [
        '    <section class="wrap section rp-method" id="method" aria-labelledby="method-title">',
        '      <h2 class="h2" id="method-title">How this was counted</h2>',
        '      <div class="rp-method-text">',
        "        <p>A free beginner issue is an open issue with a newcomer label (good first issue and similar) that "
        "has nobody assigned, no open or merged pull request linked to it, no comment in the last "
        f"{claim} from someone claiming it, and some activity in the last {stale}. It comes from a project "
        f"with a push in the last {pushed}.</p>",
        "        <p>Ages count days from when the issue was opened to the day of the scan. A maintainer reply is a "
        "comment from an owner, member or collaborator of the project. Merge times are the median over the pull "
        "requests that were merged, out of the last 100 at most from authors outside the team, opened in the last "
        "90 days. Rules come from "
        f"the project's contributing files and are read again when they are more than {policy} old.</p>",
        f"        <p>{free_time_note(data)}</p>",
        "        <p>Radar is one scanner with its own list of projects, not a census of GitHub. The numbers say what "
        "a newcomer using Radar would find, which is the question this report is about.</p>",
        "      </div>",
        "    </section>",
    ]


def frozen_path(ctx: common.Context) -> Any:
    return ctx.root / "data" / "reports" / f"{YEAR}.json"


def edition_data(ctx: common.Context) -> dict[str, Any] | None:
    """The numbers for the page: live during the year, then frozen as of the last scan of the year. The first
    scan of the next year can still carry a day of this one (ctx.scanned_at), and it changes nothing here."""
    path = frozen_path(ctx)
    scanned_in = int((ctx.scanned_at or ctx.generated_at)[:4])
    if ctx.today.year == YEAR == scanned_in:
        data = compute(ctx)
        if data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        return data
    if max(ctx.today.year, scanned_in) > YEAR and path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
    return None


def will_render(root: Any, today: dt.date) -> bool:
    """Whether a render on ``today`` writes the edition (given free beginner issues during the year)."""
    return today.year == YEAR or (today.year > YEAR and (root / "data" / "reports" / f"{YEAR}.json").is_file())


def summary_lines(data: dict[str, Any]) -> list[str]:
    """The report's main findings as plain sentences (llms-full.txt), from the edition's own numbers.

    Worded so it never reads as the live headline ("N free beginner issues in M projects"): once the year
    is over the edition is frozen while the headline moves on.
    """
    issues = data.get("issues") or 0
    if not issues:
        return []
    checked = common.iso(str(data.get("generated_at", ""))[:10])
    when = f" on {common.day(checked, year=True)}" if checked else ""
    older = pct(data.get("older_than_year") or 0, issues)
    lines = [
        f"- {num(issues)} free beginner issues counted in {num(data.get('projects') or 0)} projects{when}. The "
        f"median one was {num(data.get('median_age_days') or 0)} days old; {older}% "
        f"were opened more than a year before, {num(data.get('opened_last_30_days') or 0)} in the last 30 days.",
        f"- A maintainer had replied on {pct(data.get('replied') or 0, issues)}% of them.",
    ]
    top = data.get("languages_top") or []
    if len(top) >= 3:
        lines.append("- The most were in " + ", ".join(f"{name} ({num(count)})" for name, count in top[:3]) + ".")
    merge = dict((label, count) for label, count in data.get("merge") or [])
    busy = data.get("busy_projects") or 0
    if busy and merge:
        week = merge.get("Under a day", 0) + merge.get("1 to 7 days", 0)
        lines.append(
            f"- In {num(week)} of {num(busy)} busy projects (at least {MIN_OUTSIDE_PRS} outside pull requests in 90 "
            "days), the median merged pull request from someone outside the team was merged within a week, in "
            f"{num(merge.get('Under a day', 0))} of them within a day."
        )
    rules = [(label, share) for label, share, _ in data.get("rules") or []]
    if rules:
        lines.append("- Project rules: " + "; ".join(f"{label}: {share}%" for label, share in rules) + ".")
    return lines


def report_extra(data: dict[str, Any]) -> dict[str, Any]:
    """The Report node's own fields: headline, dates, image and the data it is built on."""
    page_url = f"{common.SITE_URL}{SLUG}/"
    return {
        "headline": TITLE,
        "datePublished": PUBLISHED.isoformat(),
        "dateModified": data["generated_at"],
        "image": f"{common.SITE_URL}assets/og.png",
        "isBasedOn": {"@id": f"{page_url}#data"},
        "about": "Good first issues and beginner issues in open source projects on GitHub",
    }


def report_dataset(data: dict[str, Any], files: list[str]) -> dict[str, Any]:
    """The report's numbers as a Dataset, with each chart's CSV as a download. Only files written this run."""
    page_url = f"{common.SITE_URL}{SLUG}/"
    first = data["months"][0]["month"] if data.get("months") else data["generated_at"][:7]
    return {
        "@type": "Dataset",
        "@id": f"{page_url}#data",
        "name": f"{TITLE}: data",
        "description": (
            f"The numbers behind {TITLE}: free beginner issues on Open Source Radar by age, language, maintainer "
            "replies, merge speed of outside pull requests and project rules, from Radar's own scans of public "
            "GitHub data."
        ),
        "url": page_url,
        "license": common.WEBSITE["license"],
        "isAccessibleForFree": True,
        "creator": {"@id": common.MAKER["@id"]},
        "publisher": {"@id": common.MAKER["@id"]},
        "datePublished": PUBLISHED.isoformat(),
        "dateModified": data["generated_at"],
        "temporalCoverage": f"{first}/{data['generated_at'][:10]}",
        "keywords": ["good first issue", "open source", "GitHub issues", "new contributors"],
        "distribution": [
            {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": f"{page_url}{name}"} for name in files
        ],
    }


def render(ctx: common.Context) -> bool:
    data = edition_data(ctx)
    if not data:
        return False
    checked = common.iso(data["generated_at"][:10]) or ctx.today
    findings, charts, files = build(ctx, data)
    kept = (
        f" and the monthly snapshots Radar kept from {month_name(data['months'][0]['month'])} on"
        if data.get("months")
        else ""
    )
    months, months_csv = months_section(data)
    if months_csv:
        files["months.csv"] = months_csv
    lede = (
        f"What a newcomer finds on Radar at the end of {YEAR}: {num(data['issues'])} beginner issues nobody has "
        f"taken, in {num(data['projects'])} projects. How old they are, where they are, who answers, and how fast "
        "outside pull requests get merged."
    )
    summary_items = "".join(
        f'<li><a href="#{chart_id}">{esc(chart["title"])}</a></li>' for chart_id, chart in charts.items()
    )
    body = [
        '    <header class="page-head wrap rp-head">',
        f'      <h1 class="page-title">{esc(TITLE)}</h1>',
        f'      <p class="lede">{esc(lede)}</p>',
        f'      <p class="note">From the scan of <time datetime="{esc(data["generated_at"])}">'
        f"{common.day(checked, year=True)}</time>{kept}. This is the first yearly edition. "
        '<a href="#method">How this was counted</a>.</p>',
        f'      <p class="note rp-byline">By <a href="{common.MAKER_URL}" rel="author">Tanbir Ramim</a>, who makes '
        f'Radar. Published <time datetime="{PUBLISHED.isoformat()}">{common.day(PUBLISHED, year=True)}</time>.</p>',
        "    </header>",
        '    <nav class="wrap rp-short" aria-labelledby="rp-short-title">',
        '      <h2 class="h3" id="rp-short-title">The short version</h2>',
        f'      <ol class="rp-short-list">{summary_items}</ol>',
        "    </nav>",
        *findings,
        *months,
        *method_section(ctx, data),
        '    <section class="wrap section rp-data" aria-labelledby="rp-data-title">',
        '      <h2 class="h3" id="rp-data-title">Use the data</h2>',
        '      <p class="soft">Each chart has its CSV above. The full scan is <a href="../../data/issues.json">'
        'issues.json</a>, and the monthly numbers are on <a href="../../stats/">the stats '
        "page</a>. "
        "Quote what you like, and link back so people can check.</p>",
        f'      <p><a class="arrow-link" href="../../stats/">Beginner issue statistics{ICON_ARROW}</a></p>',
        "    </section>",
        '    <script type="application/json" id="rp-data">'
        + json.dumps(
            {"site": common.SITE_URL + SLUG + "/", "charts": charts}, ensure_ascii=False, separators=(",", ":")
        ).replace("</", "<\\/")
        + "</script>",
    ]
    description = (
        f"{num(data['issues'])} free beginner issues in {num(data['projects'])} projects: their age, languages, "
        "maintainer replies, merge speed and rules, from Radar's own scans."
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=description,
            body=body,
            section="stats",
            next_kind="report",
            css="report",
            scripts=("report.js",),
            html_attrs="data-i18n-fragments",
            page_type="Report",
            authored=True,
            breadcrumbs=[
                ("Open Source Radar", common.SITE_URL),
                ("Stats", f"{common.SITE_URL}stats/"),
                (TITLE, f"{common.SITE_URL}{SLUG}/"),
            ],
            page_extra=report_extra(data),
            ld_nodes=[report_dataset(data, sorted(files))],
        ),
    )
    for name, text in files.items():
        (ctx.site / SLUG / name).write_text(text, encoding="utf-8")
    return True
