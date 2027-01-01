#!/usr/bin/env python3
"""List programs in data/programs.json whose dates need a human to re-check them.

An entry needs a re-check when it was last checked more than 120 days ago, when every one of its
dates has passed (so the next round's dates should go in), or when an expected date starts within 14
days or is running and nobody read the official page in the last 7 days. Each finding comes with an
issue title and body, ready to open as a "good first issue":

    python3 scripts/check_programs.py           # plain list
    python3 scripts/check_programs.py --json    # one JSON object per entry, for scripts
    python3 scripts/check_programs.py --today 2027-05-01   # what will need checking on that day

Exits 0 either way; it reports, it doesn't fail the build.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Any

import radar

# An expected date this close is one people plan by, so it should be confirmed or corrected by now.
EXPECTED_SOON_DAYS = 14
# Unless somebody read the official page this recently and it still said nothing.
EXPECTED_RECHECK_DAYS = 7


def expected_dates_due(program: dict[str, Any], today: dt.date) -> list[str]:
    """The expected dates that start within EXPECTED_SOON_DAYS or are running, as "label (1 to 31 Jan 2027)"."""
    if (today - dt.date.fromisoformat(program["checked"])).days <= EXPECTED_RECHECK_DAYS:
        return []
    due = []
    for entry in program["dates"]:
        days = (dt.date.fromisoformat(entry["start"]) - today).days
        running = days <= 0 and radar.date_state(entry, today) == "open"
        if entry["status"] == "expected" and (running or 0 <= days <= EXPECTED_SOON_DAYS):
            due.append(f"{entry['label']} ({radar.program_date_range(entry)})")
    return due


def find_problems(programs: list[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """Entries to re-check, sorted by id, each with the issue title, a reason and a body."""
    found = []
    for program in sorted(programs, key=lambda entry: entry["id"]):
        reasons = []
        age = (today - dt.date.fromisoformat(program["checked"])).days
        if radar.program_is_stale(program, today):
            reasons.append(f"checked {age} days ago (more than {radar.PROGRAM_STALE_DAYS})")
        if radar.program_dates_passed(program, today):
            reasons.append("every date has passed, so the next round's dates are missing")
        due = expected_dates_due(program, today)
        if due:
            reasons.append(f"still marked expected, and close: {', '.join(due)}")
        if not reasons:
            continue
        title = f"Re-check {radar.program_title(program)} dates"
        why = "; ".join(reasons)
        body = "\n".join(
            [
                f"The {program['name']} entry in `data/programs.json` needs a fresh look: {why}.",
                "",
                "### What to do",
                "",
                f"- Read the official page: {program['source']}",
                "- Update `dates`. Mark a date `confirmed` only if the official page states it for this round;"
                " otherwise keep it `expected` and say in `dates_note` which round it follows.",
                "- If the program stopped, say so in the issue and we'll remove it.",
                f"- Set `checked` to the day you read the page (today it would be {today.isoformat()}).",
                "",
                "### Done when",
                "",
                "- [ ] The dates match the official page, and the PR links it",
                "- [ ] `python3 -m unittest discover scripts` passes",
                "",
                'How the file works: the "Keeping programs current" section of CONTRIBUTING.md.',
            ]
        )
        found.append(
            {
                "id": program["id"],
                "title": title,
                "why": why,
                "checked": program["checked"],
                "source": program["source"],
                "body": body,
            }
        )
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print one JSON object per line")
    parser.add_argument("--today", type=dt.date.fromisoformat, default=None, help="pretend today is this date")
    parser.add_argument("--file", type=Path, default=radar.ROOT / "data" / "programs.json")
    args = parser.parse_args(argv)
    today = args.today or dt.datetime.now(dt.UTC).date()
    programs = radar.load_programs(args.file)
    found = find_problems(programs, today)
    if args.json:
        for item in found:
            print(json.dumps(item, ensure_ascii=False))
        return 0
    if not found:
        print(
            f"All {len(programs)} programs were checked in the last {radar.PROGRAM_STALE_DAYS} days, "
            f"and no expected date within {EXPECTED_SOON_DAYS} days needs a look."
        )
        return 0
    print(f"{len(found)} of {len(programs)} programs need a re-check:")
    for item in found:
        print(f"- {item['title']}: {item['why']}. Source: {item['source']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
