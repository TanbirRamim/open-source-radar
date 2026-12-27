"""Refresh data/community.json: the people who build Radar and how their pull requests fare.

Run by .github/workflows/refresh.yml after the issue scan, before the data commit. It reads three public
lists from the GitHub API for this repository and nothing else:

- contributors (GitHub accounts with commits on the default branch, with their avatar),
- closed pull requests (to count merged ones from outside the project and how long they took),
- open issues labelled "good first issue" (for the "help build Radar" list).

No profile details beyond the login and avatar are read: no names, no locations, no emails. The
hand-checked ``photo`` list (accounts whose avatar is a photo, for the home page crowd) and the
``about`` text are carried over from the previous file.

If the API cannot be reached the previous file stays as it is and the script exits 0, so a hiccup
never blocks the issue refresh.

    GITHUB_TOKEN=... python3 scripts/community.py [--dry-run]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys
import urllib.parse
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "data" / "community.json"
REPO = "TanbirRamim/open-source-radar"
OWNER = "TanbirRamim"
API = "https://api.github.com"
# How many recent merges and open good first issues to keep; the page shows a week's worth and a few.
RECENT_MERGED = 40
GOOD_FIRST = 20
MAX_PAGES = 40


def is_bot(user: dict[str, Any] | None) -> bool:
    if not user:
        return True
    return user.get("type") == "Bot" or str(user.get("login", "")).endswith("[bot]")


def parse_time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def contributors_from(api_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """People with commits, most commits first, bots left out."""
    people = [
        {"login": row["login"], "contributions": int(row["contributions"]), "avatar": row["avatar_url"]}
        for row in api_rows
        if row.get("login") and not is_bot(row) and int(row.get("contributions") or 0) > 0
    ]
    people.sort(key=lambda person: (-person["contributions"], person["login"].lower()))
    return people


def outside_merged(pulls: list[dict[str, Any]], owner: str = OWNER) -> list[dict[str, Any]]:
    """Merged pull requests whose author is neither the owner nor a bot, newest merge first."""
    merged = []
    for pull in pulls:
        user = pull.get("user") or {}
        if not pull.get("merged_at") or is_bot(user) or user.get("login") == owner:
            continue
        merged.append(
            {
                "number": int(pull["number"]),
                "title": " ".join(str(pull.get("title", "")).split()),
                "login": user["login"],
                "created_at": pull["created_at"],
                "merged_at": pull["merged_at"],
            }
        )
    merged.sort(key=lambda pull: (pull["merged_at"], pull["number"]), reverse=True)
    return merged


def months_between(first: str, last: str) -> list[str]:
    year, month = int(first[:4]), int(first[5:7])
    end = (int(last[:4]), int(last[5:7]))
    out = []
    while (year, month) <= end:
        out.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def percentile(values: list[float], share: float) -> float:
    """Linear interpolation between the closest ranks (the same as numpy's default)."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * share
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def stats_from(merged: list[dict[str, Any]], as_of: str) -> dict[str, Any]:
    """Figures for the community page, all computed from the merged outside pull requests."""
    if not merged:
        return {"as_of": as_of, "outside_contributors": 0, "outside_merged_prs": 0}
    hours = [(parse_time(p["merged_at"]) - parse_time(p["created_at"])).total_seconds() / 3600 for p in merged]
    oldest_first = sorted(merged, key=lambda p: p["merged_at"])
    first, last = oldest_first[0]["merged_at"][:10], oldest_first[-1]["merged_at"][:10]
    months = months_between(first, max(last, as_of))
    per_month = dict.fromkeys(months, 0)
    new_per_month = dict.fromkeys(months, 0)
    seen: set[str] = set()
    for pull in oldest_first:
        month = pull["merged_at"][:7]
        per_month[month] += 1
        if pull["login"] not in seen:
            seen.add(pull["login"])
            new_per_month[month] += 1
    return {
        "source": f"GitHub API, merged pull requests on {REPO}; outside = author is not the owner or a bot",
        "as_of": as_of,
        "outside_contributors": len(seen),
        "outside_merged_prs": len(merged),
        "median_merge_minutes": round(statistics.median(hours) * 60),
        "p75_merge_hours": round(percentile(hours, 0.75), 1),
        "p90_merge_hours": round(percentile(hours, 0.9), 1),
        "share_merged_within_24h": round(sum(1 for h in hours if h <= 24) / len(hours), 3),
        "first_merge": first,
        "last_merge": last,
        "outside_merged_prs_per_month": per_month,
        "new_outside_contributors_per_month": new_per_month,
    }


def good_first_from(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Open good first issues in Radar, free ones first, then newest first."""
    out = []
    for issue in issues:
        if "pull_request" in issue or issue.get("state", "open") != "open":
            continue
        out.append(
            {
                "number": int(issue["number"]),
                "title": " ".join(str(issue.get("title", "")).split()),
                "labels": sorted(
                    label["name"] for label in issue.get("labels", []) if label.get("name") != "good first issue"
                ),
                "claimed": bool(issue.get("assignees") or issue.get("assignee")),
                "created_at": issue["created_at"],
            }
        )
    # Free first; inside each group the newest first.
    free = sorted((i for i in out if not i["claimed"]), key=lambda i: i["created_at"], reverse=True)
    taken = sorted((i for i in out if i["claimed"]), key=lambda i: i["created_at"], reverse=True)
    return (free + taken)[:GOOD_FIRST]


def build(
    previous: dict[str, Any],
    contributors: list[dict[str, Any]],
    pulls: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    today: dt.date,
) -> dict[str, Any]:
    """The new community.json from the API lists, keeping the hand-made parts of ``previous``."""
    people = contributors_from(contributors)
    merged = outside_merged(pulls, previous.get("owner", OWNER))
    logins = {person["login"] for person in people}
    return {
        "about": previous.get("about", ""),
        "source": f"{API}/repos/{REPO}/contributors",
        "checked": today.isoformat(),
        "owner": previous.get("owner", OWNER),
        "repo": f"https://github.com/{REPO}",
        # Keep only accounts that are still contributors; the list itself is checked by eye.
        "photo": [login for login in previous.get("photo", []) if login in logins],
        "contributors": people,
        "stats": stats_from(merged, today.isoformat()),
        "recent_merged": [
            {key: pull[key] for key in ("number", "title", "login", "merged_at")} for pull in merged[:RECENT_MERGED]
        ],
        "good_first_issues": good_first_from(issues),
    }


# ---- Network ---------------------------------------------------------------------------------


def fetch_all(client: Any, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode({**params, "per_page": 100, "page": page})
        batch = client._request("GET", f"{API}/repos/{REPO}/{path}?{query}")
        if not isinstance(batch, list):
            raise RuntimeError(f"{path}: unexpected answer")
        rows.extend(batch)
        if len(batch) < 100:
            return rows
    return rows


def fetch(client: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    contributors = fetch_all(client, "contributors", {})
    pulls = fetch_all(client, "pulls", {"state": "closed", "sort": "created", "direction": "desc"})
    issues = fetch_all(client, "issues", {"state": "open", "labels": "good first issue"})
    return contributors, pulls, issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print a summary, do not write the file")
    args = parser.parse_args(argv)
    previous = json.loads(PATH.read_text(encoding="utf-8")) if PATH.is_file() else {}
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("community: GITHUB_TOKEN is not set, keeping the current data/community.json", file=sys.stderr)
        return 0
    from radar import GitHub

    try:
        contributors, pulls, issues = fetch(GitHub(token))
        payload = build(previous, contributors, pulls, issues, dt.datetime.now(dt.UTC).date())
    except Exception as error:
        print(f"community: {error}; keeping the current data/community.json", file=sys.stderr)
        return 0
    if not payload["contributors"]:
        print("community: the API returned no contributors, keeping the current file", file=sys.stderr)
        return 0
    stats = payload["stats"]
    print(
        f"community: {len(payload['contributors'])} contributors, {stats['outside_merged_prs']} outside PRs merged "
        f"from {stats['outside_contributors']} people, median {stats.get('median_merge_minutes')} min, "
        f"{len(payload['good_first_issues'])} good first issues"
    )
    if not args.dry_run:
        PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
