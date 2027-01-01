"""Projects that their owners added to Radar: the list in added-projects.txt and what a project on it needs.

Radar's searches start at 200 stars. An owner of a smaller project adds it by hand instead: one line,
``owner/repo``, in added-projects.txt. This module reads that file and judges one project. Three places use
it and have to agree, so the rules and the sentences are here once:

* ``radar.py`` (discover) checks every project in the file on every full refresh,
* ``check_added.py`` answers a pull request that changes the file,
* ``/add/`` (pages/add.py, assets/add.js) answers in the browser before there is a pull request. The page
  carries SENTENCES and the limits as JSON.

scripts/added_test_cases.json has one list of cases that the page, the check and the scan are all tested with.

Nothing in here talks to GitHub. Everything that comes from the file or from GitHub is data.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FILE_NAME = "added-projects.txt"
# The same pattern as in assets/add.js, badge.js and issue-check.js.
NAME = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
MAX_PROJECTS = 500

# What is fine and what is missing, by condition. {name}s are filled in by sentence(). Plain text: each place
# escapes it for where it goes. The page shows both, the pull request check only what is missing. Two of them
# go on with a link: radar.listing_links().
SENTENCES: dict[str, dict[str, str]] = {
    "excluded": {
        "missing": "Radar leaves this project out on purpose. The reason is in the list:",
    },
    "archived": {
        "fine": "It is public and not archived.",
        "missing": "The repository is archived, so nobody can work on its issues. Unarchive it first.",
    },
    "fork": {
        "missing": "It is a fork. Radar lists the original project, where the issues and the pull requests belong.",
    },
    "legacy": {
        "missing": "Its description says the project is no longer maintained. If that is out of date, change the "
        "description on GitHub.",
    },
    "issues_off": {
        "missing": "Issues are switched off in the repository's settings. Turn them on, so there is something to list.",
    },
    "pulls_off": {
        "missing": "Pull requests are switched off in the repository's settings, so a newcomer can't send a fix. "
        "Turn them on.",
    },
    "pulls_team": {
        "missing": "Only the project's own team can open pull requests, so a newcomer can't finish an issue. Open "
        "them to everyone in the repository's settings.",
    },
    "pushed": {
        "fine": "The last push was on {date}. Radar wants one in the last {days} days.",
        "missing": "The last push was on {date}. Radar wants one in the last {days} days, so your next one fixes this.",
    },
    "license": {
        "fine": "GitHub recognizes its open source license ({license}).",
        "missing": 'GitHub finds no open source license. Add one as a file called LICENSE. In GitHub\'s "Add file" '
        "form, that name brings up a license picker.",
    },
    "license_unknown": {
        "fine": "GitHub can't name its license. That's fine, but make sure it is an open source one.",
    },
    "language": {
        "fine": "GitHub says it is mostly {language}, which Radar covers.",
        "missing": "GitHub says it is mostly {language}. Radar sorts projects by language and doesn't cover that one "
        "yet.",
    },
    "language_none": {
        "missing": "GitHub sees no programming language in it. Radar sorts projects by language, so it can't list "
        "this one yet.",
    },
    "labels": {
        "missing": "No open issue has a label like `good first issue` or `help wanted` yet. Add one and it shows up "
        "on the next refresh.",
    },
    "free": {
        "fine": "It has {issues} that could be listed.",
        "missing": "No labeled issue is free right now: {reasons}. The next free one shows up on the refresh after it.",
    },
    # Only the page says this one: it stops reading after a few issues, and the check reads them all.
    "part": {
        "missing": "No free issue so far: {reasons}. This page stops there. {more} could be free, and the check of the "
        "pull request looks at those too.",
    },
}
# What keeps a labeled issue off the list, as counted in the "free" sentence: one issue, several.
REASONS: dict[str, tuple[str, str]] = {
    "assigned": ("is assigned", "are assigned"),
    "linked_pr": ("has a pull request", "have a pull request"),
    "claimed": ("is claimed in its comments", "are claimed in their comments"),
    "done": ("is done, by its comments", "are done, by their comments"),
    "stale": ("had no activity for {days} days", "had no activity for {days} days"),
    "locked": ("is locked", "are locked"),
    "bot": ("was opened by a bot", "were opened by a bot"),
    "wait": ("is on hold, by its comments", "are on hold, by their comments"),
    "task": (
        "is not a task to pick up (a tracker, a question, blocked or in progress)",
        "are not tasks to pick up (trackers, questions, blocked or in progress)",
    ),
}


# ---- The file ------------------------------------------------------------------------------------


@dataclass
class Listing:
    """added-projects.txt, read line by line. Line numbers count from 1, like an editor's."""

    # (line, owner/repo) of every usable line, in the order of the file. The first of two equal ones stays.
    projects: list[tuple[int, str]] = field(default_factory=list)
    # (line, text) of every line that is not owner/repo.
    wrong: list[tuple[int, str]] = field(default_factory=list)
    # (line, owner/repo, line of the first one).
    twice: list[tuple[int, str, int]] = field(default_factory=list)
    # (line, text) of every comment line.
    comments: list[tuple[int, str]] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        return [name for _, name in self.projects]


def sort_key(name: str) -> tuple[str, str]:
    """Alphabetical by owner, then by repository, whatever the capitals. assets/add.js sorts the same way."""
    owner, _, repo = name.lower().partition("/")
    return owner, repo


def valid_name(text: str) -> bool:
    return bool(NAME.fullmatch(text)) and text.split("/")[1] not in (".", "..")


def parse(text: str) -> Listing:
    """Read the list. Empty lines and lines that start with # are skipped. Nothing here is an error for a
    refresh: what can't be read is in ``wrong``, and only the pull request check fails for it."""
    listing = Listing()
    first: dict[str, int] = {}
    # Only real line ends: str.splitlines() would also split at characters an editor shows inside a line.
    for number, raw in enumerate(re.split(r"\r\n|\r|\n", text.removeprefix("\ufeff")), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            listing.comments.append((number, line))
            continue
        if not valid_name(line):
            listing.wrong.append((number, line))
        elif line.lower() in first:
            listing.twice.append((number, line, first[line.lower()]))
        else:
            first[line.lower()] = number
            listing.projects.append((number, line))
    return listing


def read(path: Path) -> Listing:
    """The list in a file. A missing or unreadable file is an empty list: the refresh goes on without it."""
    try:
        return parse(path.read_bytes().decode("utf-8", errors="replace"))
    except OSError:
        return Listing()


def suggested_name(line: str) -> str | None:
    """The owner/repo somebody probably meant: a pasted GitHub address, a ".git", a comma or a note behind it."""
    text = re.sub(r"^[\s*\-\"'`]+", "", line)
    text = re.sub(r"^(?:git@github\.com:|(?:https?://)?(?:www\.)?github\.com/)", "", text, flags=re.IGNORECASE)
    match = NAME.match(text)
    if not match:
        return None
    name = match[0].rstrip(".")
    name = name[:-4] if name.lower().endswith(".git") else name
    return name if valid_name(name) else None


def place(names: Iterable[str], name: str) -> tuple[str | None, str | None]:
    """The two neighbors of ``name`` in the sorted list, None at an end."""
    others = sorted((other for other in names if other.lower() != name.lower()), key=sort_key)
    before = [other for other in others if sort_key(other) < sort_key(name)]
    after = others[len(before) :]
    return (before[-1] if before else None), (after[0] if after else None)


def misplaced(listing: Listing, only: Iterable[str]) -> list[str]:
    """Which of the names in ``only`` are not where the alphabet puts them, next to the lines around them."""
    wanted = {name.lower() for name in only}
    names = listing.names
    found = []
    for index, name in enumerate(names):
        if name.lower() not in wanted:
            continue
        before = names[index - 1] if index else None
        after = names[index + 1] if index + 1 < len(names) else None
        if (before and sort_key(before) > sort_key(name)) or (after and sort_key(after) < sort_key(name)):
            found.append(name)
    return found


# ---- One project ---------------------------------------------------------------------------------


def max_projects(config: Mapping[str, Any]) -> int:
    """[added] max_projects in config.toml. A value that makes no sense falls back to MAX_PROJECTS."""
    section = config.get("added")
    value = section.get("max_projects") if isinstance(section, Mapping) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else MAX_PROJECTS


def turn(names: list[str], limit: int, run: int) -> list[str]:
    """The names a run looks at when there are more than ``limit``: the next ``limit`` of them, all around the
    list. So each one gets its turn, and lines that fit nothing can't keep the others waiting."""
    if len(names) <= limit:
        return names
    start = run * limit % len(names)
    return (names + names)[start : start + limit]


def day(value: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def words(day: dt.date) -> str:
    return f"{day.day} {day.strftime('%B')} {day.year}"


def judge(
    repo: Mapping[str, Any],
    config: Mapping[str, Any],
    today: dt.date,
    *,
    excluded: bool,
    team_first: bool,
    legacy: bool,
) -> list[tuple[str, bool, dict[str, str]]]:
    """Every condition for a project that GitHub showed, as (key of SENTENCES, met, values for the sentence).

    ``repo`` has the GraphQL fields of radar.build_added_query(). The issues are not part of it: a project
    without a free issue is in order, it just has nothing to list today.
    """
    window = config["discovery"]["pushed_within_days"]
    answers: list[tuple[str, bool, dict[str, str]]] = []
    if excluded:
        answers.append(("excluded", False, {}))
    answers.append(("archived", not repo.get("isArchived"), {}))
    for key, wrong in (
        ("fork", repo.get("isFork") is True),
        ("legacy", legacy),
        ("issues_off", repo.get("hasIssuesEnabled") is False),
        ("pulls_off", repo.get("hasPullRequestsEnabled") is False),
        ("pulls_team", repo.get("pullRequestCreationPolicy") == "COLLABORATORS_ONLY" and not team_first),
    ):
        if wrong:
            answers.append((key, False, {}))
    pushed = day(repo.get("pushedAt"))
    answers.append(
        (
            "pushed",
            pushed is not None and pushed >= today - dt.timedelta(days=window),
            {"date": words(pushed) if pushed else "an unknown day", "days": str(window)},
        )
    )
    found = repo.get("licenseInfo")
    license_id = (found or {}).get("spdxId")
    if found and license_id in (None, "NOASSERTION"):
        answers.append(("license_unknown", True, {}))
    else:
        answers.append(("license", bool(license_id), {"license": str(license_id or "")}))
    language = (repo.get("primaryLanguage") or {}).get("name")
    if language:
        answers.append(("language", language in config["languages"], {"language": str(language)}))
    else:
        answers.append(("language_none", False, {}))
    return answers


def sentence(key: str, met: bool, values: Mapping[str, str]) -> str:
    """The plain sentence for one answer, or "" for a condition that is only worth a word when it is not met."""
    text = SENTENCES[key].get("fine" if met else "missing", "")
    # One pass, so that a {date} inside a value from GitHub stays what it is.
    return re.sub(r"\{(\w+)\}", lambda match: str(values.get(match[1], match[0])), text)


def reason_words(reasons: Mapping[str, int], stale_days: int) -> str:
    """{"assigned": 2, "linked_pr": 1} as "2 are assigned, 1 has a pull request", most first."""
    parts = []
    for key, count in sorted(reasons.items(), key=lambda item: (-item[1], item[0])):
        one, many = REASONS.get(key, REASONS["task"])
        parts.append(f"{count} {(one if count == 1 else many).replace('{days}', str(stale_days))}")
    return ", ".join(parts)
