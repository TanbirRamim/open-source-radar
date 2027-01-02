#!/usr/bin/env python3
"""Open Source Radar data pipeline.

Finds open, unclaimed, newcomer-friendly issues in popular and active GitHub
repositories, then renders them as Markdown pages (by language and by topic)
and as a JSON file for the website.

Only the Python standard library is used, so it runs anywhere Python 3.11+ is
available. Set GITHUB_TOKEN to a token with public read access.

    python scripts/radar.py discover   # find qualifying repositories
    python scripts/radar.py fetch      # collect issues and contribution policies
    python scripts/radar.py recheck    # look every listed issue up again, note the ones now taken
    python scripts/radar.py render     # write Markdown pages and site data
    python scripts/radar.py all        # discover, fetch and render, in order
    python scripts/radar.py maintainer-wanted  # projects asking for maintainers
    python scripts/radar.py adopt      # stalled outside PRs that wait for their author

The last two are weekly scans. ``--if-older-than-days N`` skips one while its data file is newer than
N days, so every full refresh can call both.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import http.client
import itertools
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

if sys.version_info < (3, 11):  # noqa: UP036
    raise ImportError(
        f"radar.py needs Python 3.11+ for tomllib, but this is {sys.version.split()[0]} at {sys.executable}. "
        "Run it with python3.11 or newer."
    )

import tomllib
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import added
import chrome
import pages
import scope
import team
from pages import common as page_common
from pages import projects as page_projects
from pages import report as page_report
from pages import timeline as page_timeline

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "scripts" / "config.toml"
# Projects their owners added themselves, one owner/repo per line (scripts/added.py).
ADDED_PATH = ROOT / added.FILE_NAME
DATA_DIR = ROOT / "data"
REPOS_PATH = DATA_DIR / "repos.json"
# Discovery memory: when each project was last checked and last had listable issues.
KNOWN_PATH = DATA_DIR / "known_repos.json"
POLICY_PATH = DATA_DIR / "policies.json"
ISSUES_PATH = DATA_DIR / "issues.json"
TRIAGE_PATH = DATA_DIR / "triage.json"
MAINTAINER_WANTED_PATH = DATA_DIR / "maintainer-wanted.json"
ADOPT_PATH = DATA_DIR / "adopt.json"
SITE_DATA_PATH = ROOT / "site" / "data" / "issues.json"
API = "https://api.github.com"
ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
USER_AGENT = "open-source-radar (+https://github.com/TanbirRamim/open-source-radar)"

# Files that describe how a project accepts contributions, in lookup order.
# Lookup order for the contributing guide. site/assets/app.js keeps the same list (tested).
CONTRIBUTING_FILES = ["CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md", "CONTRIBUTING.rst"]
POLICY_FILES = [
    *CONTRIBUTING_FILES,
    "AI_POLICY.md",
    ".github/AI_POLICY.md",
    "AGENTS.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/pull_request_template.md",
]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def log(message: str) -> None:
    print(f"[radar] {message}", file=sys.stderr, flush=True)


def warn(message: str) -> None:
    """A log line that GitHub Actions also shows at the top of the run."""
    log(message)
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::warning::{message}", flush=True)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def iso_to_datetime(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: Any, *, compact: bool = False) -> None:
    """Write JSON next to ``path`` and move it into place, so a job stopped halfway never leaves a cut file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(f".{path.name}.tmp")
    try:
        with unfinished.open("w", encoding="utf-8") as handle:
            if compact:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            else:
                json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)


def chunked(items: list[Any], size: int) -> Iterable[list[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def scan_age_days(path: Path, now: dt.datetime) -> float | None:
    """How old a scan's data file is, in days, going by its ``generated_at``.

    None when that can't be told: the file is missing or unreadable, isn't the JSON object a scan writes,
    has no valid timestamp, or is stamped in the future. None always means "scan again".
    """
    try:
        payload = read_json(path, None)
    except (OSError, ValueError):
        return None
    stamp = payload.get("generated_at") if isinstance(payload, Mapping) else None
    if not isinstance(stamp, str):
        return None
    try:
        generated = iso_to_datetime(stamp)
    except ValueError:
        return None
    if generated.tzinfo is None:
        generated = generated.replace(tzinfo=dt.UTC)
    age = (now - generated).total_seconds() / 86400
    return age if age >= 0 else None


def scan_is_fresh(name: str, path: Path, max_age_days: float | None, now: dt.datetime | None = None) -> bool:
    """``--if-older-than-days``: True, with a log line, when a scan's data is newer than that and can stay.

    The weekly scans are steps of the full refresh. GitHub starts that job hours late, at a different
    time every day, so a check for "Monday morning" skipped most weeks. The age of the data doesn't depend on
    when the job starts: the first refresh after the data turns N days old scans again, and so does a manual
    run. A failed scan leaves the file and its timestamp alone, so the next refresh tries again.
    """
    if max_age_days is None:
        return False
    age = scan_age_days(path, now or now_utc())
    if age is None:
        log(f"{name}: {path.name} is missing or has no usable generated_at, scanning")
        return False
    if age >= max_age_days:
        log(f"{name}: {path.name} is {age:.1f} days old, scanning")
        return False
    log(f"{name}: skipping, {path.name} is {age:.1f} days old and the scan runs every {max_age_days:g} days")
    return True


# --------------------------------------------------------------------------- #
# GitHub client with rate-limit handling
# --------------------------------------------------------------------------- #


# A request that never got an answer, or got half of one: the connection was refused, reset or timed out
# (all OSError, like urllib's URLError), the body stopped short (http.client.IncompleteRead), or what did
# arrive is not JSON. One of these in 434 batches used to end a whole refresh, so each is asked again.
DROPPED_CONNECTION = (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeDecodeError)


class GitHub:
    def __init__(self, token: str) -> None:
        if not token:
            raise SystemExit("GITHUB_TOKEN is not set.")
        self.token = token
        self.last_search = 0.0
        # When the rate limit behind the last answer resets, in epoch seconds, if the answer said. GitHub
        # reports a used-up GraphQL budget as a normal answer, so only this header says how long to wait.
        self.rate_limit_reset: float | None = None

    def _request(self, method: str, url: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(6):
            request = urllib.request.Request(url, data=data, method=method)
            request.add_header("Authorization", f"Bearer {self.token}")
            request.add_header("Accept", "application/vnd.github+json")
            request.add_header("User-Agent", USER_AGENT)
            request.add_header("X-GitHub-Api-Version", "2022-11-28")
            if data is not None:
                request.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    self.rate_limit_reset = self._reset_header(getattr(response, "headers", None))
                    return json.load(response)
            except urllib.error.HTTPError as error:
                try:
                    detail = error.read().decode(errors="replace")[:300]
                except DROPPED_CONNECTION:
                    detail = ""
                wait = self._rate_limit_wait(error, detail)
                if wait is not None and attempt < 5:
                    log(f"rate limited, waiting {wait:.0f}s")
                    time.sleep(wait)
                    continue
                if error.code >= 500 and attempt < 5:
                    time.sleep(2**attempt)
                    continue
                raise RuntimeError(f"{method} {url} failed: {error.code} {detail}") from error
            except DROPPED_CONNECTION as error:
                if attempt < 5:
                    time.sleep(2**attempt)
                    continue
                raise RuntimeError(f"{method} {url} failed: {error}") from error
        raise RuntimeError(f"{method} {url} failed after retries")

    @staticmethod
    def _reset_header(headers: Any) -> float | None:
        """X-RateLimit-Reset of an answer as epoch seconds, or None when it is missing or not a point in time."""
        try:
            reset = float(headers.get("X-RateLimit-Reset"))
        except (AttributeError, TypeError, ValueError):
            return None
        return reset if math.isfinite(reset) else None

    @staticmethod
    def _rate_limit_wait(error: urllib.error.HTTPError, detail: str = "") -> float | None:
        if error.code not in (403, 429):
            return None
        headers = error.headers
        if headers.get("Retry-After"):
            return float(headers["Retry-After"]) + 1
        if headers.get("X-RateLimit-Remaining") == "0" and headers.get("X-RateLimit-Reset"):
            return max(1.0, float(headers["X-RateLimit-Reset"]) - time.time() + 2)
        # Secondary rate limits come without reset headers. A plain 403 (bad token, no access)
        # is not a rate limit, so retrying it would only burn five minutes before failing.
        if error.code == 403 and "rate limit" not in detail.lower():
            return None
        return 60.0

    def _search(self, kind: str, query: str, page: int, sort: str) -> dict[str, Any]:
        # The search API allows 30 requests per minute for authenticated users.
        elapsed = time.time() - self.last_search
        if elapsed < 2.2:
            time.sleep(2.2 - elapsed)
        self.last_search = time.time()
        params = urllib.parse.urlencode({"q": query, "sort": sort, "order": "desc", "per_page": 100, "page": page})
        return self._request("GET", f"{API}/search/{kind}?{params}")

    def search_repositories(self, query: str, page: int, sort: str = "stars") -> dict[str, Any]:
        return self._search("repositories", query, page, sort)

    def search_issues(self, query: str, page: int) -> dict[str, Any]:
        return self._search("issues", query, page, "created")

    def graphql(self, query: str) -> dict[str, Any]:
        payload = self._request("POST", f"{API}/graphql", {"query": query})
        return payload

    def rate_limit(self) -> dict[str, Any]:
        """What is left of every rate limit, and when each resets. Asking does not count against any."""
        return self._request("GET", f"{API}/rate_limit")


# --------------------------------------------------------------------------- #
# Safety checks
# --------------------------------------------------------------------------- #


def is_excluded(full_name: str, config: dict[str, Any]) -> bool:
    """Maintainers can ask for their projects to be left out. Entries are `owner/repo` or `owner/*`."""
    name = full_name.lower()
    owner = name.split("/", 1)[0]
    for entry in config.get("exclude", {}).get("repositories", []):
        entry = entry.strip().lower()
        if entry == name or entry == f"{owner}/*":
            return True
    return False


def is_excluded_issue(full_name: str, number: int, config: dict[str, Any]) -> bool:
    """Single issues that are not tasks and that no rule catches. Entries are `owner/repo#123`."""
    key = f"{full_name}#{number}".lower()
    return any(entry.strip().lower() == key for entry in config.get("exclude", {}).get("issues", []))


def pull_request_access(repo: dict[str, Any]) -> str:
    """Who can open a pull request, from the repository's own GitHub settings.

    "off": pull requests are switched off. "team": only people with write access can open one.
    "open": anyone can, and also the answer when GitHub doesn't say.
    """
    if repo.get("hasPullRequestsEnabled") is False:
        return "off"
    if repo.get("pullRequestCreationPolicy") == "COLLABORATORS_ONLY":
        return "team"
    return "open"


def joins_team_first(full_name: str, config: dict[str, Any]) -> bool:
    """True for a team-only project whose guide says how a newcomer joins the team ([policy] team_first)."""
    name = full_name.lower()
    return any(entry.strip().lower() == name for entry in config.get("policy", {}).get("team_first", []))


def check_not_shrunk(expected: int, found: int, min_ratio: float) -> None:
    """Refuse to replace good data with a result that lost most issues, which usually means API
    errors or rate limiting rather than a real change. ``expected`` is how many of the issues in the last
    data belong to projects this scan had to find again (see fetch)."""
    if expected and found < expected * min_ratio:
        raise SystemExit(
            f"Refusing to overwrite data: {found} issues collected, previously {expected} in the projects this "
            f"scan had to check (below {min_ratio:.0%}). Re-run later, or pass --force if the drop is expected."
        )


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #


def discovery_queries(language: str, config: dict[str, Any], today: dt.date) -> list[str]:
    discovery = config["discovery"]
    pushed_since = today - dt.timedelta(days=discovery["pushed_within_days"])
    base = (
        f'language:"{language}" stars:>={discovery["min_stars"]} '
        f"pushed:>={pushed_since.isoformat()} archived:false fork:false is:public"
    )
    return [f"{base} good-first-issues:>=1", f"{base} help-wanted-issues:>=1"]


STAR_BAND = re.compile(r"^(\d+)\.\.(\d+)$|^>=(\d+)$")
# Entries in data/known_repos.json that saw no check and no listed issue for this long are dropped.
KNOWN_FORGET_DAYS = 30


def _setting_int(section: dict[str, Any], key: str, default: int) -> int:
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise SystemExit(f"config.toml: [discovery] {key} must be a whole number of 0 or more, got {value!r}")
    return value


def discovery_settings(config: dict[str, Any]) -> dict[str, Any]:
    """Read the wider-discovery settings. Every one is optional, and a missing one switches its
    feature off, so an older config keeps the plain top-by-stars discovery."""
    section = config.get("discovery", {})
    bands = section.get("star_bands", [])
    labels = section.get("new_issue_labels", [])
    if not isinstance(bands, list) or not all(isinstance(band, str) and STAR_BAND.match(band) for band in bands):
        raise SystemExit(f'config.toml: [discovery] star_bands must look like ["200..499", ">=10000"], got {bands!r}')
    if not isinstance(labels, list) or not all(isinstance(label, str) and label.strip() for label in labels):
        raise SystemExit(f"config.toml: [discovery] new_issue_labels must be a list of label names, got {labels!r}")
    if _setting_int(section, "reserve_percent", 0) > 100:
        raise SystemExit("config.toml: [discovery] reserve_percent must be between 0 and 100")
    return {
        "floor_stars": _setting_int(section, "floor_stars", section.get("min_stars", 0)),
        "star_bands": bands,
        "band_pages": _setting_int(section, "band_pages", 1),
        "new_issue_labels": labels,
        "new_issue_days": _setting_int(section, "new_issue_days", 2),
        "new_issue_pages": _setting_int(section, "new_issue_pages", 3),
        "keep_days": _setting_int(section, "keep_days", 0),
        "carry_days": _setting_int(section, "carry_days", 0),
        "rest_days": _setting_int(section, "rest_days", 0),
        "max_repos": _setting_int(section, "max_repos", 0),
        "reserve_percent": _setting_int(section, "reserve_percent", 0),
        "max_searches": _setting_int(section, "max_searches", 0),
    }


# data/known_repos.json keeps the number of the last refresh next to its per-project entries.
RUN_KEY = "_run"


def next_run(previous: Any, env: Mapping[str, str], now: dt.datetime) -> int:
    """The number of this refresh, which picks the star band and the language order. It goes up by
    one every run, scheduled or manual: the saved number plus one, else the workflow's
    GITHUB_RUN_NUMBER, else (a local run) a slot from the date, two a day. A slot from the clock
    alone gave both daily runs the same band once GitHub started the crons after noon UTC."""
    if isinstance(previous, int) and not isinstance(previous, bool) and previous >= 0:
        return previous + 1
    number = env.get("GITHUB_RUN_NUMBER", "")
    if number.isdigit():
        return int(number)
    return now.date().toordinal() * 2 + (1 if now.hour >= 12 else 0)


def saved_run(path: Path) -> int | None:
    """The run number saved in data/known_repos.json; None when the file is missing, broken or older."""
    try:
        known = read_json(path, {})
    except (OSError, ValueError):
        return None
    value = known.get(RUN_KEY) if isinstance(known, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def star_band_for_run(bands: list[str], run: int) -> str | None:
    return bands[run % len(bands)] if bands else None


def band_queries(language: str, band: str, config: dict[str, Any], today: dt.date) -> list[str]:
    """The usual discovery queries, limited to one star range instead of "the most stars"."""
    stars = f"stars:>={config['discovery']['min_stars']}"
    return [query.replace(stars, f"stars:{band}") for query in discovery_queries(language, config, today)]


def new_issue_query(language: str, labels: list[str], days: int, today: dt.date) -> str:
    """Recently opened, unassigned newcomer issues in one language. Projects show up here the day
    they post a beginner issue, however few stars they have compared to the top of the language."""
    since = today - dt.timedelta(days=days)
    label_list = ",".join(gql_string(label) for label in labels)
    return (
        f"label:{label_list} is:issue is:open no:assignee archived:false "
        f'created:>={since.isoformat()} language:"{language}"'
    )


def build_repo_check_query(repos: list[str]) -> str:
    parts = []
    for index, full_name in enumerate(repos):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"  r{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{\n"
            "    nameWithOwner stargazerCount isArchived isFork isPrivate pushedAt primaryLanguage { name }\n  }"
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def check_new_repos(
    github: GitHub, found: dict[str, str], config: dict[str, Any], settings: dict[str, Any], today: dt.date
) -> dict[str, dict[str, Any]]:
    """Apply the repository filters (stars, recent push, not archived, not a fork) to projects found
    through their issues, since issue search can't filter on those itself. `found` maps
    owner/repo to the language it was searched under."""
    pushed_since = today - dt.timedelta(days=config["discovery"]["pushed_within_days"])
    names = sorted(found)
    passed: dict[str, dict[str, Any]] = {}
    for batch in chunked(names, 50):
        try:
            response = github.graphql(build_repo_check_query(batch))
        except RuntimeError as error:
            log(f"skipping {len(batch)} new-issue projects, repository check failed: {error}")
            continue
        data = response.get("data") or {}
        if not data and response.get("errors"):
            # A rate limit or a server error comes back as 200 with no data; say so instead of
            # dropping the whole batch silently.
            message = (response.get("errors") or [{}])[0].get("message", "")
            log(f"skipping {len(batch)} new-issue projects, repository check returned no data: {message}")
            continue
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if not repo or repo.get("isArchived") or repo.get("isFork") or repo.get("isPrivate"):
                continue
            if repo["stargazerCount"] < settings["floor_stars"]:
                continue
            if not repo.get("pushedAt") or iso_to_datetime(repo["pushedAt"]).date() < pushed_since:
                continue
            primary = (repo.get("primaryLanguage") or {}).get("name")
            language = primary if primary in config["languages"] else found[name]
            passed[repo["nameWithOwner"]] = {"language": language, "stars": repo["stargazerCount"]}
    return passed


def build_added_query(repos: list[str]) -> str:
    """What added.judge() reads of each project in added-projects.txt, and the ages the pull request check shows."""
    parts = []
    for index, full_name in enumerate(repos):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"  r{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{\n"
            "    nameWithOwner description stargazerCount isArchived isFork isPrivate createdAt pushedAt\n"
            "    hasIssuesEnabled hasPullRequestsEnabled pullRequestCreationPolicy\n"
            "    primaryLanguage { name } licenseInfo { spdxId }\n"
            "    owner { __typename login ... on User { createdAt } ... on Organization { createdAt } }\n  }"
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def look_up_added(github: GitHub, names: list[str]) -> tuple[dict[str, dict[str, Any] | None], set[str]]:
    """What GitHub says about each name: its repository, or None when there is no public one. The second
    value holds the names it gave no answer for (a failed request, a rate limit), which says nothing about them."""
    found: dict[str, dict[str, Any] | None] = {}
    unanswered: set[str] = set()
    for batch in chunked(names, 50):
        try:
            response = github.graphql(build_added_query(batch))
        except RuntimeError as error:
            log(f"{added.FILE_NAME}: {len(batch)} projects not checked, the request failed: {error}")
            unanswered.update(batch)
            continue
        data = response.get("data") or {}
        gaps = dict.fromkeys(range(len(batch))) if rate_limited(response) else graphql_gaps(response, len(batch))
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if index in gaps or (not repo and not data):
                unanswered.add(name)
            else:
                # The token may see private projects of its owner. Nobody else does, so for Radar there is none.
                found[name] = repo if repo and not repo.get("isPrivate") else None
    return found, unanswered


def judge_added(repo: dict[str, Any], config: dict[str, Any], today: dt.date) -> list[tuple[str, bool, dict[str, str]]]:
    """added.judge() with the three answers that take a rule from this file."""
    name = repo["nameWithOwner"]
    return added.judge(
        repo,
        config,
        today,
        excluded=is_excluded(name, config),
        team_first=joins_team_first(name, config),
        legacy=is_legacy_project(repo.get("description")),
    )


def listing_rules(config: dict[str, Any]) -> dict[str, Any]:
    """The rules /add/ checks in the browser (assets/add.js), from the same places the pipeline reads them.

    The patterns are Python's, in the part of the syntax JavaScript reads the same way. Only what the comments
    of an issue say is missing here on purpose, and the page says so. Empty for a config without these sections
    (a test of another page): /add/ then isn't rendered.
    """
    issues, discovery, exclude = config.get("issues", {}), config.get("discovery", {}), config.get("exclude", {})
    if not {"labels", "updated_within_days"} <= issues.keys() or "pushed_within_days" not in discovery:
        return {}
    return {
        "labels": list(dict.fromkeys(label.lower() for label in issues["labels"])),
        "pushedDays": discovery["pushed_within_days"],
        "issueDays": issues["updated_within_days"],
        "perRepo": issues.get("per_repo", 30),
        "languages": list(config["languages"]),
        "excluded": [entry.strip().lower() for entry in exclude.get("repositories", [])],
        "excludedIssues": [entry.strip().lower() for entry in exclude.get("issues", [])],
        "teamFirst": [entry.strip().lower() for entry in config.get("policy", {}).get("team_first", [])],
        "scanners": sorted(SCANNER_ACCOUNTS),
        "longThread": STANDING_THREAD_COMMENTS,
        "patterns": {
            "legacy": LEGACY_DESCRIPTION.pattern,
            "waiting": WAITING_LABEL.pattern,
            "closed": f"^(?:{CLOSED_LABEL.pattern})$",
            "trackerLabel": f"^(?:{TRACKER_LABEL.pattern})$",
            "trackerTitle": TRACKER_TITLE.pattern,
            "support": f"^(?:{SUPPORT_LABEL.pattern})$",
            "work": WORK_LABEL.pattern,
            "question": QUESTION_TITLE.pattern,
            "ask": ASK_TITLE.pattern,
            "form": FORM_TITLE.pattern,
            "standing": STANDING_TITLE.pattern,
            "negation": NEGATION.pattern,
            "beginner": BEGINNER.pattern,
        },
        "sentences": added.SENTENCES,
        "reasons": added.REASONS,
        "links": listing_links(),
    }


def listing_links() -> dict[str, tuple[str, str]]:
    """The link, as (text, address), that goes on behind a sentence of added.SENTENCES."""
    lines = CONFIG_PATH.read_text(encoding="utf-8").splitlines()
    line = next((f"#L{number}" for number, text in enumerate(lines, start=1) if text.strip() == "[exclude]"), "")
    return {
        "excluded": ("[exclude] in scripts/config.toml", f"{RADAR_REPO_URL}/blob/main/scripts/config.toml{line}"),
        "language": ("Ask for the language in an issue", f"{RADAR_REPO_URL}/issues/new?template=idea.yml"),
    }


def added_projects(
    github: GitHub, config: dict[str, Any], known: Mapping[str, Any], today: dt.date, run: int = 0
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The projects of added-projects.txt that this run scans, and every one that may stay on the list.

    Each line is looked up on every full refresh, whatever its stars, and passes when added.judge() has nothing
    to object. A line that fits nothing is logged and left out; none of them ends a run. With more lines than
    [added] max_projects they take turns (added.turn()). Two kinds of project may stay listed without a scan
    now: one GitHub gave no answer for, and one that waits for its turn. Without an [added] section in
    config.toml the file is not read.
    """
    if "added" not in config:
        return {}, []
    listing = added.read(ADDED_PATH)
    if listing.wrong:
        lines = ", ".join(str(number) for number, _ in listing.wrong[:20])
        log(f"{added.FILE_NAME}: {len(listing.wrong)} lines are not owner/repo, skipped (line {lines})")
    limit = added.max_projects(config)
    names = added.turn(listing.names, limit, run)
    found, unanswered = look_up_added(github, names)
    by_lower = {name.lower(): name for name in known}
    fits: dict[str, dict[str, Any]] = {}
    asked = set(names)
    standing = [by_lower.get(name.lower(), name) for name in listing.names if name not in asked]
    skipped = 0
    for name in names:
        if name in unanswered:
            before = by_lower.get(name.lower(), name)
            entry = known.get(before) or {}
            standing.append(before)
            # It was fine at the last look, so the scan asks for it as usual.
            if entry.get("added") and entry.get("language") in config["languages"] and not is_excluded(before, config):
                fits[before] = {"language": entry["language"], "stars": entry.get("stars") or 0, "source": "added"}
            continue
        repo = found.get(name)
        if not repo:
            why = "no public project with this name"
        elif repo["nameWithOwner"].lower() != name.lower():
            why = f"it is called {repo['nameWithOwner']} now, so the line needs the new name"
        else:
            why = ", ".join(key for key, met, _ in judge_added(repo, config, today) if not met)
        if why:
            skipped += 1
            log(f"{added.FILE_NAME}: {name} skipped: {why}")
            continue
        full_name = repo["nameWithOwner"]
        standing.append(full_name)
        fits[full_name] = {
            "language": repo["primaryLanguage"]["name"],
            "stars": repo.get("stargazerCount") or 0,
            "source": "added",
        }
    if len(names) < len(listing.names):
        waiting = len(listing.names) - len(names)
        log(f"{added.FILE_NAME}: {waiting} projects over the limit of {limit} a run wait for their turn")
    log(
        f"added by their owners: {len(listing.names)} projects, {len(fits)} scanned, {skipped} skipped, "
        f"{len(unanswered)} without an answer"
    )
    return fits, standing


def needs_its_line(entry: Mapping[str, Any], settings: Mapping[str, Any]) -> bool:
    """True for a project that is on Radar only because of its line in added-projects.txt: the searches don't
    reach that far down. Once the line is gone, nothing that remembers listed projects may bring it back."""
    return bool(entry.get("added")) and (entry.get("stars") or 0) < settings["floor_stars"]


def taken_off(names: Iterable[str], config: dict[str, Any]) -> set[str]:
    """Which of these projects are in [exclude], or were here only by their line in added-projects.txt and lost it.
    For the pages whose data comes from a weekly scan: it may still hold such a project."""
    known = {name.lower(): entry for name, entry in load_known(KNOWN_PATH).items()}
    here = {name.lower() for name in added.read(ADDED_PATH).names} if "added" in config else set()
    settings = discovery_settings(config)
    return {
        name
        for name in names
        if is_excluded(name, config)
        or (name.lower() not in here and needs_its_line(known.get(name.lower()) or {}, settings))
    }


# "added": the day a project was last scanned because of its line in added-projects.txt.
KNOWN_FIELDS = {
    "language": str,
    "stars": int,
    "checked": str,
    "listed": str,
    "pushed": str,
    "open": int,
    "added": str,
}


def load_known(path: Path) -> dict[str, Any]:
    """Read data/known_repos.json. A broken file must not stop every later run (a failed run commits
    nothing, so it would never heal), and the state rebuilds from repos.json and issues.json anyway."""
    try:
        known = read_json(path, {})
    except (OSError, ValueError) as error:
        log(f"ignoring unreadable {path.name}: {error}")
        return {}
    if not isinstance(known, dict):
        log(f"ignoring {path.name}: expected an object, got {type(known).__name__}")
        return {}
    known = {name: entry for name, entry in known.items() if name != RUN_KEY}
    cleaned = {}
    for name, entry in known.items():
        if not isinstance(entry, dict) or name.count("/") != 1:
            continue
        cleaned[name] = {
            key: value
            for key, value in entry.items()
            if key in KNOWN_FIELDS and isinstance(value, KNOWN_FIELDS[key]) and not isinstance(value, bool)
        }
    if len(cleaned) < len(known):
        log(f"skipped {len(known) - len(cleaned)} malformed entries in {path.name}")
    return cleaned


def update_known(
    known: dict[str, Any], previous_repos: dict[str, Any] | None, previous_issues: dict[str, Any] | None
) -> dict[str, Any]:
    """Record what the last fetch saw: every project it got an answer for gets a `checked` date, the
    ones with listable issues also get a `listed` date. Skipped when the issue data predates the last
    discovery, which means that fetch never finished. A project that fetch kept on the list without a
    scan (see carry_over) gave no answer, so its dates stay those of its own last scan."""
    if not previous_repos or not previous_issues:
        return known
    discovered_at = previous_repos.get("discovered_at")
    generated_at = previous_issues.get("generated_at")
    if not discovered_at or not generated_at or iso_to_datetime(generated_at) < iso_to_datetime(discovered_at):
        return known
    day = generated_at[:10]
    listed = previous_issues.get("repositories") or {}
    tracked = previous_repos.get("repos") or {}
    # fetch records which projects answered, under their current name (repos get renamed). Older
    # files don't have it, so then every tracked project counts as checked.
    fetched = previous_repos.get("fetched")
    if not isinstance(fetched, dict):
        fetched = {name: name for name in tracked}
    for name, current in fetched.items():
        info = tracked.get(name) or {}
        entry = known.setdefault(current, {})
        if current != name:
            known.pop(name, None)
        entry["language"] = info.get("language") or entry.get("language")
        if isinstance(info.get("stars"), int):
            entry["stars"] = info["stars"]
        entry["checked"] = day
        if info.get("source") == "added":
            entry["added"] = day
        else:
            entry.pop("added", None)
        if current in listed:
            entry["listed"] = day
            entry["pushed"] = listed[current].get("pushed") or entry.get("pushed")
            entry["stars"] = listed[current].get("stars", entry.get("stars"))
            if isinstance(listed[current].get("open_count"), int):
                entry["open"] = listed[current]["open_count"]
    return known


def carried_projects(payload: Mapping[str, Any] | None) -> dict[str, str]:
    """The projects in the issue data that its scan did not get to, with the time of their own last scan.
    fetch() keeps them on the list (see carry_over) and marks each with ``scanned_at``."""
    repositories = (payload or {}).get("repositories")
    if not isinstance(repositories, dict):
        return {}
    return {
        name: repo["scanned_at"]
        for name, repo in repositories.items()
        if isinstance(repo, dict) and isinstance(repo.get("scanned_at"), str)
    }


def forget_old(known: dict[str, Any], today: dt.date) -> dict[str, Any]:
    cutoff = (today - dt.timedelta(days=KNOWN_FORGET_DAYS)).isoformat()
    return {
        name: entry
        for name, entry in known.items()
        if max(entry.get("checked") or "", entry.get("listed") or "") >= cutoff
    }


def _interleave(first: list[Any], second: list[Any]) -> list[Any]:
    merged = []
    for index in range(max(len(first), len(second))):
        merged.extend(group[index] for group in (first, second) if index < len(group))
    return merged


def select_repos(
    candidates: dict[str, dict[str, Any]],
    known: dict[str, Any],
    config: dict[str, Any],
    settings: dict[str, Any],
    today: dt.date,
    waiting: Mapping[str, str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """Choose which projects the fetch step checks, up to max_repos.

    0. projects with a beginner issue opened in the last few days (most stars first)
    1. projects that had listable issues within keep_days (so the list builds up between runs)
    2. projects never checked before (most stars first)
    3. projects whose last check found nothing, once they have rested for rest_days
    Tiers 2 and 3 take turns and get at least reserve_percent of the cap, so a growing list can't
    squeeze them out. Tier 3 goes longest-unchecked first, so whoever misses the cut this run is near
    the front next run. Tier 1 does the same: first the listed projects the last run left out
    (``waiting``, their names with the time of their last scan, see carried_projects()), longest ago
    first, then the rest by the day of their last check, and within a day by open issues, then stars.
    If the list outgrows its share, the projects scanned last with the fewest issues sit out, fetch()
    keeps their issues on the list, and they are first in line at the next run."""
    keep_since = (today - dt.timedelta(days=settings["keep_days"])).isoformat()
    rest_since = (today - dt.timedelta(days=settings["rest_days"])).isoformat()
    pushed_since = (today - dt.timedelta(days=config["discovery"]["pushed_within_days"])).isoformat()
    waiting = waiting or {}
    pool = dict(candidates)
    for name, entry in known.items():
        if name in pool or is_excluded(name, config) or entry.get("language") not in config["languages"]:
            continue
        if (entry.get("listed") or "") >= keep_since and (entry.get("pushed") or "") >= pushed_since:
            pool[name] = {"language": entry["language"], "stars": entry.get("stars") or 0, "source": "kept"}
    tiers: list[list[tuple[Any, ...]]] = [[], [], [], []]
    rested = 0
    for name, info in pool.items():
        entry = known.get(name) or {}
        stars = -(info.get("stars") or 0)
        checked = entry.get("checked") or ""
        if info.get("source") == "new-issue":
            tiers[0].append(("", stars, name))
        elif (entry.get("listed") or "") >= keep_since:
            turn = (0, waiting[name]) if name in waiting else (1, checked)
            tiers[1].append((*turn, -(entry.get("open") or 0), stars, name))
        elif not checked:
            tiers[2].append(("", stars, name))
        elif checked >= rest_since:
            rested += 1
        else:
            tiers[3].append((checked, stars, name))
    for tier in tiers:
        tier.sort()
    head = [(0, *item) for item in tiers[0]] + [(1, *item) for item in tiers[1]]
    tail = _interleave([(2, *item) for item in tiers[2]], [(3, *item) for item in tiers[3]])
    cap = settings["max_repos"] or len(head) + len(tail)
    reserve = min(len(tail), -(-cap * settings.get("reserve_percent", 0) // 100))
    head = head[: cap - reserve]
    chosen_items = head + tail[: cap - len(head)]
    chosen = {name: pool[name] for *_, name in chosen_items}
    counts = {"new-issue": 0, "listed": 0, "new": 0, "recheck": 0}
    for tier, *_ in chosen_items:
        counts[("new-issue", "listed", "new", "recheck")[tier]] += 1
    counts["resting"] = rested
    counts["over_cap"] = sum(len(tier) for tier in tiers) - len(chosen_items)
    # Listed projects the last run left out: how many get their scan now, and how many wait once more.
    counts["waited"] = sum(1 for name in waiting if name in chosen)
    counts["waiting"] = sum(1 for name in waiting if name in pool and name not in chosen)
    return chosen, counts


def discover(github: GitHub, config: dict[str, Any]) -> dict[str, Any]:
    now = now_utc()
    today = now.date()
    settings = discovery_settings(config)
    run = next_run(saved_run(KNOWN_PATH), os.environ, now)
    cap = config["discovery"]["repos_per_language"]
    pages = config["discovery"]["pages_per_query"]
    searches = 0

    def search(kind: str, query: str, page: int, **options: Any) -> list[dict[str, Any]] | None:
        """One search request, or None once the max_searches budget for this run is spent."""
        nonlocal searches
        if settings["max_searches"] and searches >= settings["max_searches"]:
            return None
        searches += 1
        if kind == "issues":
            result = github.search_issues(query, page)
        else:
            result = github.search_repositories(query, page, **options)
        # Search can answer with null or no items on secondary rate limits; treat it as an empty page.
        return (result or {}).get("items") or []

    repos: dict[str, dict[str, Any]] = {}
    for language in config["languages"]:
        found: dict[str, dict[str, Any]] = {}
        for query in discovery_queries(language, config, today):
            for page in range(1, pages + 1):
                items = search("repositories", query, page)
                for item in items or []:
                    found.setdefault(item["full_name"], {"stars": item["stargazers_count"]})
                if items is None or len(items) < 100:
                    break
        ranked = sorted(found.items(), key=lambda entry: entry[1]["stars"], reverse=True)[: cap * 2]
        for full_name, info in ranked:
            if is_excluded(full_name, config):
                continue
            repos.setdefault(full_name, {"language": language, "stars": info["stars"]})
        log(f"{language}: {len(ranked)} repositories")

    # The two extra searches are optional: if one fails after its retries, keep what was found so far.
    # One star range per run, most recently updated first, so each run looks past the usual top of the list.
    band = star_band_for_run(settings["star_bands"], run)
    if band:
        band_found = 0
        try:
            for language in config["languages"]:
                for query in band_queries(language, band, config, today):
                    for page in range(1, settings["band_pages"] + 1):
                        items = search("repositories", query, page, sort="updated")
                        for item in items or []:
                            if item["full_name"] not in repos and not is_excluded(item["full_name"], config):
                                repos[item["full_name"]] = {
                                    "language": language,
                                    "stars": item["stargazers_count"],
                                    "source": "band",
                                }
                                band_found += 1
                        if items is None or len(items) < 100:
                            break
        except RuntimeError as error:
            log(f"star band search stopped early: {error}")
        log(f"star band {band} (run {run}): {band_found} more repositories")

    # Projects that opened a beginner issue in the last few days, whatever their place in the star ranking.
    # The language order rotates per run, so a search budget that runs out doesn't always cut the same ones.
    if settings["new_issue_labels"]:
        found_by_issue: dict[str, str] = {}
        languages = list(config["languages"])
        offset = run % len(languages) if languages else 0
        try:
            for language in languages[offset:] + languages[:offset]:
                query = new_issue_query(language, settings["new_issue_labels"], settings["new_issue_days"], today)
                for page in range(1, settings["new_issue_pages"] + 1):
                    items = search("issues", query, page)
                    for item in items or []:
                        name = item.get("repository_url", "").split("/repos/", 1)[-1]
                        if name.count("/") == 1 and not is_excluded(name, config):
                            found_by_issue.setdefault(name, language)
                    if items is None or len(items) < 100:
                        break
        except RuntimeError as error:
            log(f"new-issue search stopped early: {error}")
        checked = check_new_repos(github, found_by_issue, config, settings, today)
        for name, info in checked.items():
            repos[name] = {**repos.get(name, info), "source": "new-issue"}
        log(f"new issues: {len(found_by_issue)} projects found, {len(checked)} pass the repository filters")
    if settings["max_searches"] and searches >= settings["max_searches"]:
        log(f"search budget of {settings['max_searches']} requests used up; later searches were skipped")

    known: dict[str, Any] = {}
    listed_before = None
    if settings["keep_days"]:
        listed_before = read_json(ISSUES_PATH, None)
        known = update_known(load_known(KNOWN_PATH), read_json(REPOS_PATH, None), listed_before)
        known = forget_old(known, today)
    # Projects their owners added are scanned every time, before the others get what is left of max_repos. So
    # they never wait for room, and a run stays as long as it is.
    placed, standing = added_projects(github, config, known, today, run)
    here = {name.lower() for name in placed}
    repos = {name: info for name, info in repos.items() if name.lower() not in here}

    if settings["keep_days"]:
        others = {
            name: entry
            for name, entry in known.items()
            if name.lower() not in here and not needs_its_line(entry, settings)
        }
        room = {**settings, "max_repos": settings["max_repos"] and max(1, settings["max_repos"] - len(placed))}
        repos, counts = select_repos(repos, others, config, room, today, carried_projects(listed_before))
        write_json(KNOWN_PATH, {**known, RUN_KEY: run}, compact=True)
        log(
            "selected {total} repositories: {new-issue} with new issues, {listed} listed recently, {new} new, "
            "{recheck} re-checked; {resting} resting, {over_cap} over the max_repos cap".format(
                total=len(repos), **counts
            )
        )
        if counts["waited"] or counts["waiting"]:
            log(
                f"{counts['waited']} listed projects the last run left out are scanned first; "
                f"{counts['waiting']} wait once more"
            )

    repos = {**placed, **repos}
    if not repos:
        # Every search came back empty (rate limit or API hiccup), or everything found is resting:
        # keep the previous list instead of wiping it.
        previous = read_json(REPOS_PATH, None)
        if previous:
            log("discovery found no repositories; keeping the existing data/repos.json")
            return previous
        raise SystemExit("discovery found no repositories and there is no data/repos.json to fall back on.")
    payload = {"discovered_at": now.isoformat(timespec="seconds"), "repos": repos}
    if "added" in config:
        payload["added"] = standing
    write_json(REPOS_PATH, payload)
    log(f"discovered {len(repos)} repositories in {searches} searches")
    return payload


# --------------------------------------------------------------------------- #
# Fetching issues and contribution policies
# --------------------------------------------------------------------------- #


def gql_string(value: str) -> str:
    return json.dumps(value)


def last_commit_date(repo: dict[str, Any]) -> str | None:
    """Date of the last commit on the default branch, from defaultBranchRef. None for an empty repository."""
    committed = (((repo.get("defaultBranchRef") or {}).get("target") or {}).get("committedDate")) or ""
    return committed[:10] or None


def build_repo_query(repos: list[str], labels: list[str], per_repo: int) -> str:
    label_list = "[" + ",".join(gql_string(label) for label in labels) + "]"
    parts = []
    for index, full_name in enumerate(repos):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"""  r{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{
    nameWithOwner url description stargazerCount forkCount isArchived pushedAt
    hasPullRequestsEnabled pullRequestCreationPolicy
    defaultBranchRef {{ target {{ ... on Commit {{ committedDate }} }} }}
    primaryLanguage {{ name }}
    licenseInfo {{ spdxId }}
    repositoryTopics(first: 20) {{ nodes {{ topic {{ name }} }} }}
    issues(states: OPEN, first: {per_repo}, orderBy: {{field: UPDATED_AT, direction: DESC}},
           filterBy: {{labels: {label_list}}}) {{
      nodes {{
        number title url createdAt updatedAt locked author {{ login __typename }}
        comments(last: 2) {{ totalCount nodes {{ createdAt body authorAssociation author {{ login __typename }} }} }}
        assignees {{ totalCount }}
        labels(first: 10) {{ nodes {{ name color }} }}
        timelineItems(itemTypes: [CONNECTED_EVENT, CROSS_REFERENCED_EVENT], last: 20) {{
          nodes {{
            ... on ConnectedEvent {{ isCrossRepository subject {{ ... on PullRequest {{ number state }} }} }}
            ... on CrossReferencedEvent {{ isCrossRepository source {{ ... on PullRequest {{ number state }} }} }}
          }}
        }}
      }}
    }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def graphql_gaps(response: dict[str, Any], count: int) -> dict[int, set[int] | None]:
    """Map GraphQL errors to the repositories (r0, r1, ...) of a batch they hit.

    GitHub answers a heavy batch with HTTP 200, partial data and errors such as
    RESOURCE_LIMITS_EXCEEDED; the fields it gave up on come back null, so a claim comment or
    a linked pull request silently goes missing. The value is the set of issue positions that
    are incomplete, or None when the repository itself is. An error without a path (a timeout)
    hits all. A repository GitHub can't find or won't show is just unavailable: asking again
    would get the same answer. Rate limits are not gaps either; see rate_limited().
    """
    gaps: dict[int, set[int] | None] = {}
    for error in response.get("errors") or []:
        path = error.get("path") or []
        if not path:
            return dict.fromkeys(range(count))
        match = re.fullmatch(r"r(\d+)", str(path[0]))
        if not match or int(match.group(1)) >= count:
            continue
        index = int(match.group(1))
        if len(path) == 1 and error.get("type") in ("NOT_FOUND", "FORBIDDEN"):
            continue
        if len(path) > 3 and path[1:3] == ["issues", "nodes"] and isinstance(path[3], int):
            positions = gaps.setdefault(index, set())
            if positions is not None:
                positions.add(path[3])
        else:
            gaps[index] = None
    return gaps


def rate_limited(response: dict[str, Any]) -> bool:
    """GitHub reports an exhausted GraphQL rate limit as HTTP 200 with a RATE_LIMITED error
    (a secondary limit can come the same way, with only the message saying so)."""
    return any(
        error.get("type") == "RATE_LIMITED"
        or (not error.get("path") and "rate limit" in str(error.get("message") or "").lower())
        for error in response.get("errors") or []
        if isinstance(error, dict)
    )


def fetch_repo_batch(
    github: GitHub, batch: list[str], labels: list[str], per_repo: int, batch_index: int
) -> tuple[dict[str, Any], dict[int, set[int]]]:
    """One batch of the issue query. Returns the response data and, per repository, the issue
    positions to skip because GitHub left parts of them out even when asked again. A rate-limited
    batch is skipped as a whole: asking again one repository at a time would only add requests."""
    try:
        response = github.graphql(build_repo_query(batch, labels, per_repo))
    except RuntimeError as error:
        log(f"batch {batch_index} failed, retrying one repository at a time: {error}")
        response, gaps = {}, dict.fromkeys(range(len(batch)))
    else:
        if rate_limited(response):
            log(f"batch {batch_index}: GraphQL rate limit reached, skipping its {len(batch)} repositories this run")
            return {}, {}
        gaps = graphql_gaps(response, len(batch))
        if gaps:
            message = (response.get("errors") or [{}])[0].get("message", "")
            log(f"batch {batch_index}: incomplete data for {len(gaps)} repositories ({message}), asking again")
    data = dict(response.get("data") or {})
    incomplete: dict[int, set[int]] = {}
    pending = sorted(gaps)
    for position, index in enumerate(pending):
        name = batch[index]
        try:
            single = github.graphql(build_repo_query([name], labels, per_repo))
        except RuntimeError as single_error:
            log(f"skipping {name}: {single_error}")
            data[f"r{index}"] = None
            continue
        if rate_limited(single):
            log(f"GraphQL rate limit reached, skipping {len(pending) - position} repositories of batch {batch_index}")
            for skipped in pending[position:]:
                data[f"r{skipped}"] = None
            break
        data[f"r{index}"] = (single.get("data") or {}).get("r0")
        missing = graphql_gaps(single, 1).get(0, set())
        if missing is None:
            log(f"skipping {name}: GitHub returned incomplete data")
            data[f"r{index}"] = None
        elif missing:
            log(f"{name}: skipping {len(missing)} issues GitHub returned incomplete")
            incomplete[index] = missing
    return data, incomplete


# Where GitHub looks for a contributing guide, in Radar's lookup order: the repository's root, .github
# and docs folders, then the same folders of the owner's public .github repository (its default guide).
GUIDE_FOLDERS = ["", ".github", "docs"]
GUIDE_NAME = re.compile(r"contributing(?:\.[a-z0-9]+)?", re.IGNORECASE)


def _guide_trees(indent: str) -> str:
    listing = "{ ... on Tree { entries { name type } } }"
    return "\n".join(
        f"{indent}g{index}: object(expression: {gql_string('HEAD:' + folder)}) {listing}"
        for index, folder in enumerate(GUIDE_FOLDERS)
    )


def build_policy_query(repos: list[str]) -> str:
    """Fetch contribution-policy files only for repositories that will be displayed.

    Besides the text of POLICY_FILES, it lists the folders a contributing guide can be in (see
    find_guide()), so a guide named contributing.md or CONTRIBUTING.adoc counts too.
    """
    parts = []
    for index, full_name in enumerate(repos):
        owner, name = full_name.split("/", 1)
        files = "\n".join(
            f"    p{file_index}: object(expression: {gql_string('HEAD:' + path)}) {{ ... on Blob {{ text }} }}"
            for file_index, path in enumerate(POLICY_FILES)
        )
        parts.append(
            f"""  r{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{
{files}
    url
{_guide_trees("    ")}
    owner {{ repository(name: ".github") {{
      url isPrivate
{_guide_trees("      ")}
    }} }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def _guide_in(repo: dict[str, Any] | None) -> str | None:
    """URL of the contributing guide in one repository's GUIDE_FOLDERS listings (g0, g1, ...), or None."""
    if not repo or not repo.get("url"):
        return None
    for index, folder in enumerate(GUIDE_FOLDERS):
        entries = (repo.get(f"g{index}") or {}).get("entries") or []
        names = sorted(
            (entry["name"] for entry in entries if entry.get("type") == "blob" and GUIDE_NAME.fullmatch(entry["name"])),
            key=lambda name: (name != "CONTRIBUTING.md", not name.lower().endswith(".md"), name),
        )
        if names:
            return f"{repo['url']}/blob/HEAD/{folder + '/' if folder else ''}{names[0]}"
    return None


def find_guide(repo: dict[str, Any], files: list[str] | None = None) -> str | None:
    """URL of the contributing guide GitHub would show for a repository, from a build_policy_query result.

    A guide Radar read the text of (``files``, from detect_policy) comes first, then any file named
    CONTRIBUTING, in any case and with any extension, in the root, .github or docs folder. Without one,
    GitHub shows the owner's default guide from its public .github repository, so that counts too.
    """
    path = contributing_guide(files)
    if path and repo.get("url"):
        return f"{repo['url']}/blob/HEAD/{path}"
    own = _guide_in(repo)
    if own:
        return own
    defaults = (repo.get("owner") or {}).get("repository")
    if defaults and defaults.get("isPrivate") is False:
        return _guide_in(defaults)
    return None


def build_external_merge_query(repos: list[str], since: dt.date, *, cursors: Mapping[str, str] | None = None) -> str:
    """Build one page of a recent PR search per repository in a GraphQL batch.

    Newest first by creation date: that order doesn't move while the pages are read, so following
    ``cursors`` (repository to endCursor) reads each pull request of the window once.
    """
    parts = []
    for index, full_name in enumerate(repos):
        search = f"repo:{full_name} is:pr created:>={since.isoformat()} sort:created-desc"
        cursor = (cursors or {}).get(full_name)
        after = f", after: {gql_string(cursor)}" if cursor else ""
        parts.append(
            f"""  external{index}: search(type: ISSUE, first: 100{after}, query: {gql_string(search)}) {{
    issueCount
    pageInfo {{ hasNextPage endCursor }}
    nodes {{
      ... on PullRequest {{
        number createdAt mergedAt state authorAssociation isCrossRepository author {{ __typename login }}
        mergedBy {{ login }}
      }}
    }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


# How far back build_adopt_turn_query() reads: the newest comments, pushes and labels, and the newest reviews. Bots
# fill some of these, so there are more than a conversation needs.
ADOPT_TIMELINE_ITEMS = 40
ADOPT_REVIEWS = 20
# The reviews are asked for on their own because the timeline leaves some out: an answer in a review thread is
# a review without a text of its own, and that is how many authors reply.
_ADOPT_TURN_FIELDS = f"""      reviewDecision author {{ login }}
      labels(first: 30) {{ nodes {{ name }} }}
      commits(last: 1) {{ nodes {{ commit {{
        committedDate author {{ user {{ login }} }} checkSuites(first: 1) {{ nodes {{ createdAt }} }}
      }} }} }}
      reviews(last: {ADOPT_REVIEWS}) {{
        pageInfo {{ hasPreviousPage }}
        nodes {{ submittedAt state authorAssociation authorCanPushToRepository author {{ __typename login }} }}
      }}
      timelineItems(last: {ADOPT_TIMELINE_ITEMS}, itemTypes: [ISSUE_COMMENT, LABELED_EVENT, HEAD_REF_FORCE_PUSHED_EVENT,
        REVIEW_REQUESTED_EVENT, READY_FOR_REVIEW_EVENT, REOPENED_EVENT]) {{
        pageInfo {{ hasPreviousPage }}
        nodes {{
          __typename
          ... on IssueComment {{ createdAt authorAssociation author {{ __typename login }} }}
          ... on LabeledEvent {{ createdAt label {{ name }} }}
          ... on HeadRefForcePushedEvent {{ createdAt actor {{ __typename login }} }}
          ... on ReviewRequestedEvent {{ createdAt actor {{ __typename login }} }}
          ... on ReadyForReviewEvent {{ createdAt actor {{ __typename login }} }}
          ... on ReopenedEvent {{ createdAt actor {{ __typename login }} }}
        }}
      }}
"""


def _adopt_pulls_query(pulls: list[tuple[str, int]], fields: str) -> str:
    """One ``pullRequest`` lookup per (repository, number) pair, answered as pr0, pr1 and so on."""
    parts = []
    for index, (full_name, number) in enumerate(pulls):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"  pr{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{\n"
            f"    pullRequest(number: {int(number)}) {{\n{fields}    }}\n"
            "  }"
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def build_adopt_turn_query(pulls: list[tuple[str, int]]) -> str:
    """Who did what on each pull request and when, for adopt_standing()."""
    return _adopt_pulls_query(pulls, _ADOPT_TURN_FIELDS)


def build_adopt_diff_query(pulls: list[tuple[str, int]]) -> str:
    """The size of each pull request and whether it merges."""
    return _adopt_pulls_query(pulls, "      mergeable additions deletions\n")


def build_adopt_query(
    repos: list[str],
    updated_before: dt.date,
    created_since: dt.date,
    *,
    cursors: Mapping[str, str] | None = None,
) -> str:
    """Build one open-PR search per repository for stalled external pull requests."""
    updated = (updated_before.date() if isinstance(updated_before, dt.datetime) else updated_before).isoformat()
    created = (created_since.date() if isinstance(created_since, dt.datetime) else created_since).isoformat()
    parts = []
    for index, full_name in enumerate(repos):
        search = f"repo:{full_name} is:pr is:open updated:<{updated} created:>={created} sort:updated-asc"
        cursor = (cursors or {}).get(full_name)
        after = f", after: {gql_string(cursor)}" if cursor else ""
        parts.append(
            f"""  adopt{index}: search(type: ISSUE, first: 100{after}, query: {gql_string(search)}) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{
      ... on PullRequest {{
        number title url state isDraft createdAt updatedAt authorAssociation
        author {{ __typename login }}
        labels(first: 20) {{ nodes {{ name }} }}
        closingIssuesReferences(first: 10) {{ nodes {{ url state }} }}
      }}
    }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


# Scanners that open issues from a plain user account instead of as a GitHub App.
SCANNER_ACCOUNTS = {"snyk-bot", "renovate-bot", "pyup-bot"}


def opened_by_bot(issue: dict[str, Any]) -> bool:
    """True for issues a GitHub App or a dependency or security scanner opened, like backstage's
    Snyk alerts. Project accounts that file real tasks (symfony's carsonbot, stdlib-bot) count as people."""
    author = issue.get("author") or {}
    login = (author.get("login") or "").lower()
    return author.get("__typename") == "Bot" or login.endswith("[bot]") or login in SCANNER_ACCOUNTS


# The core scan reads two comments per issue, for up to 180 issues a request; ten there would make
# answers fail. So the issues that passed it get a second, deeper look by number: the thread pass.
THREAD_COMMENTS = 10
THREAD_BATCH = 50
LOOKUP_BATCH = 90


def build_thread_query(batch: list[tuple[str, int]]) -> str:
    """Ask for the newest comments of issues, each named by repository and number."""
    parts = []
    for index, (full_name, number) in enumerate(batch):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"""  t{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{
    issue(number: {int(number)}) {{
      comments(last: {THREAD_COMMENTS}) {{
        totalCount nodes {{ createdAt body authorAssociation author {{ login __typename }} }}
      }}
    }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def fetch_threads(
    github: GitHub, wanted: list[tuple[str, int]]
) -> tuple[dict[tuple[str, int], dict[str, Any]], float, int]:
    """The newest comments of each (repository, issue number), with the time and requests it took.

    An issue GitHub gives no answer for is left out, and the caller keeps the two comments it has:
    a failed look must not take an issue off the list. A batch that fails is tried once more in halves.
    """
    threads: dict[tuple[str, int], dict[str, Any]] = {}
    started = time.perf_counter()
    requests = 0
    queue = [(batch, True) for batch in chunked(wanted, THREAD_BATCH)]
    while queue:
        batch, may_split = queue.pop(0)
        requests += 1
        try:
            data = github.graphql(build_thread_query(batch)).get("data") or {}
        except RuntimeError as error:
            if may_split and len(batch) > 1:
                log(f"thread batch of {len(batch)} failed, trying it in halves: {error}")
                half = len(batch) // 2
                queue[:0] = [(batch[:half], False), (batch[half:], False)]
            else:
                log(f"skipping {len(batch)} threads: {error}")
            continue
        for index, key in enumerate(batch):
            comments = ((data.get(f"t{index}") or {}).get("issue") or {}).get("comments")
            if comments and isinstance(comments.get("nodes"), list):
                threads[key] = comments
    return threads, time.perf_counter() - started, requests


def build_pull_lookup_query(batch: list[tuple[str, int]]) -> str:
    """Ask what the numbers named in threads are. Only pull requests answer with a state."""
    by_repo: dict[str, list[int]] = {}
    for full_name, number in batch:
        by_repo.setdefault(full_name, []).append(int(number))
    parts = []
    for index, (full_name, numbers) in enumerate(by_repo.items()):
        owner, name = full_name.split("/", 1)
        inner = " ".join(
            f"n{number}: issueOrPullRequest(number: {number}) {{ ... on PullRequest {{ state }} }}"
            for number in numbers
        )
        parts.append(f"  look{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{ {inner} }}")
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def fetch_pull_states(github: GitHub, wanted: list[tuple[str, int]]) -> dict[tuple[str, int], str]:
    """State (OPEN, CLOSED or MERGED) of each (repository, number) that is a pull request.

    Numbers that are issues, that don't exist or that GitHub didn't answer for are left out.
    """
    states: dict[tuple[str, int], str] = {}
    for batch in chunked(wanted, LOOKUP_BATCH):
        try:
            data = github.graphql(build_pull_lookup_query(batch)).get("data") or {}
        except RuntimeError as error:
            log(f"skipping {len(batch)} pull request lookups: {error}")
            continue
        repos = list(dict.fromkeys(full_name for full_name, _ in batch))
        for index, full_name in enumerate(repos):
            for alias, answer in (data.get(f"look{index}") or {}).items():
                if answer and answer.get("state"):
                    states[(full_name, int(alias[1:]))] = answer["state"]
    return states


def build_closing_query(batch: list[tuple[str, int]]) -> str:
    """Ask which issues each pull request would close when merged. GitHub still knows it for closed ones."""
    by_repo: dict[str, list[int]] = {}
    for full_name, number in batch:
        by_repo.setdefault(full_name, []).append(int(number))
    parts = []
    for index, (full_name, numbers) in enumerate(by_repo.items()):
        owner, name = full_name.split("/", 1)
        inner = " ".join(
            f"n{number}: pullRequest(number: {number}) "
            "{ closingIssuesReferences(first: 10) { nodes { number repository { nameWithOwner } } } }"
            for number in numbers
        )
        parts.append(f"  close{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{ {inner} }}")
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def fetch_closing_issues(github: GitHub, wanted: list[tuple[str, int]]) -> dict[tuple[str, int], set[int]]:
    """The issues of its own repository that each (repository, number) pull request would have closed.

    A pull request GitHub gives no answer for is left out.
    """
    closing: dict[tuple[str, int], set[int]] = {}
    for batch in chunked(wanted, LOOKUP_BATCH):
        try:
            data = github.graphql(build_closing_query(batch)).get("data") or {}
        except RuntimeError as error:
            log(f"skipping what {len(batch)} closed pull requests were for: {error}")
            continue
        repos = list(dict.fromkeys(full_name for full_name, _ in batch))
        for index, full_name in enumerate(repos):
            for alias, answer in (data.get(f"close{index}") or {}).items():
                if not answer:
                    continue
                nodes = (answer.get("closingIssuesReferences") or {}).get("nodes") or []
                closing[(full_name, int(alias[1:]))] = {
                    node["number"]
                    for node in nodes
                    if node and node["repository"]["nameWithOwner"].lower() == full_name.lower()
                }
    return closing


def linked_pr_states(issue: dict[str, Any]) -> list[str]:
    states = []
    for node in (issue.get("timelineItems") or {}).get("nodes") or []:
        if not node:
            continue
        pull = node.get("subject") or node.get("source") or {}
        if pull.get("state"):
            states.append(pull["state"])
    return states


def linked_pulls(issue: dict[str, Any]) -> dict[int, str]:
    """Number and state of each pull request of this repository that GitHub links to the issue.

    A pull request in a fork or in another project can mention the issue too. Its number means
    nothing here ("#12" in a comment is this repository's #12), so those are left out.
    """
    pulls = {}
    for node in (issue.get("timelineItems") or {}).get("nodes") or []:
        if not node or node.get("isCrossRepository"):
            continue
        pull = node.get("subject") or node.get("source") or {}
        if pull.get("number") and pull.get("state"):
            pulls[pull["number"]] = pull["state"]
    return pulls


# "this", but not "this project": "I just started on this project" is not a claim on the issue.
THIS_ISSUE = r"this(?! (?:project|repo|repository|code ?base|library|framework|package)\b)"
# Claim commands that project bots answer: "/claim", ".take-issue", "/attempt #12", "@rustbot claim". A command
# ends at a space, the end of the line or "#12", so the path /take/one and a pasted .take(3) are none.
CLAIM_COMMAND = (
    r"(?:^|\n)[ \t]*/assign(?:[ \t]+@me)?[ \t]*(?:\r?\n|$)|"
    r"(?:^|\n)[ \t]*[./](?:claim|take(?:-issue)?|assign-me|attempt)(?=\s|#[0-9]|$)|"
    r"(?:^|\n)[ \t]*@[\w-]+ claim[!.]?[ \t]*(?:\r?\n|$)"
)
CLAIM_PATTERN = re.compile(
    r"\b(?:can|could|may) i give (?:(?:it|this|the issue) a try|a try)\b|"
    r"\b(?:can|could|may) i (?:work on|take|pick up|tackle|handle|try)\b|"
    r"\bi(?:'d| would) (?:like|love) to (?:work on|take|pick up|tackle|try)\b|"
    r"\bi(?:'d| would) (?:like|love) to (?:give (?:this|it) a (?:try|go|shot)|implement (?:this|that|it))\b|"
    r"\bi(?:'m| am)\b[^.!?\n]{0,60}?\band would (?:like|love) to (?:work on|take|pick up|tackle)\b|"
    r"\bi(?:'ll| will| shall| want to| wanna| can) (?:work on|take|pick up|tackle|handle)\b"
    r"(?! (?:another|a different|something else)\b)|"
    rf"\bi(?:'m| am) (?:currently |still |now |already )?working on (?:{THIS_ISSUE}|it|a fix|the fix|a pr|a patch)\b|"
    r"(?:^|[\n.!?])[ \t]*working on (?:this|it)(?: one)?(?: now)?[ \t]*(?:[.!,:;]|\r?\n|$)|"
    rf"\bi(?:'ve| have)? (?:already |just )?started (?:working )?on (?:{THIS_ISSUE}|it|a pr|a fix)\b|"
    rf"\bi(?:'ve| have) [^.!?\n]{{0,60}}\band (?:have )?started (?:working )?on (?:{THIS_ISSUE}|it)\b|"
    r"\bi(?:'m| am) (?:now )?(?:picking|taking) (?:this|it) (?:up|on)\b|"
    rf"{CLAIM_COMMAND}|"
    r"\bi(?:'m| am) (?:very |really |also )?interested (?:to (?:work on|take|pick up|tackle|handle)|"
    r"in (?:working on|taking|picking up|tackling|handling)) (?:this|it|the issue)\b|"
    r"\bi(?:'d| would) be happy to (?:work on|take|pick up|tackle|handle) (?:this|it|the issue)\b|"
    r"\b(?:please )?assign me\b|"
    r"\b(?:please )?assign (?:this |it )?(?:issue )?to me\b|"
    r"\b(?:(?:can|could|may) i (?:please )?|"
    r"i(?:'d| would) (?:like|love|be happy) to (?:please )?|"
    r"i (?:want to|wanna) (?:please )?)(?:be|get) assigned"
    r"(?: (?:to (?:(?:work on|fix|tackle|handle|solve) )?|)"
    r"(?:(?:this |the )?issue|this(?: one)?|it)\b)?"
    r"(?:\s+please)?"
    r"(?:"
    r"\s*[\?\!\.,;:]|"
    r"\s+(?:and|if|so)\b|"
    r"\s*(?:\r?\n|$)"
    r")|"
    r"\blet me (?:work on|take|handle|try)\b|"
    r"\b(?:(?:can|could|may) i|i(?:'d| would) (?:like|love) to|i(?:'ll| will| can)) "
    r"(?:pick|take) (?:this|it) (?:up|on)\b|"
    r"\bi(?:'m| am) interested in (?:picking|taking) (?:this|it) (?:up|on)\b|"
    # Wordings the list above missed, each seen on a listed issue in the January 2027 audit:
    # "I'd like to fix this", "I'd love to take a look at it", "I'd like to claim this".
    r"\bi(?:'d| would) (?:like|love) to (?:contribute to|help (?:with|on|out with)|fix|solve|resolve|address|"
    r"investigate|look into|prototype|take(?: a (?:look|stab|crack|shot) at)?) "
    r"(?:this|it|that|the (?:issue|bug|fix))\b|"
    r"\bi(?:'d| would) (?:like|love) to (?:claim|investigate|prototype|contribute"
    r"(?! (?:(?:to )?(?:a|an|some|my) |financially\b|money\b)))\b|"
    r"\bi(?:'m| am) (?:definitely |more than |very |really )?(?:willing|happy|glad|keen|ready) to "
    r"(?:take (?:this|it)(?: one)?(?: on| up)?|work on (?:this|it)|pick (?:this|it) up)\b|"
    # Saying the work has begun or is about to: "I'll start working on it", "I've opened a PR".
    r"\bi(?:'ll| will| am going to|'m going to|'m gonna) (?:start|begin|be) (?:working|work) on\b|"
    r"\bi(?:'ll| will) (?:start|begin) (?:on )?(?:this|it|the implementation|implementing)\b|"
    r"\bi(?:'m| am) (?:now |just )?(?:starting|beginning) (?:on |with )?(?:this|it|the implementation|implementing)\b|"
    r"\bi(?:'m| am) (?:picking|taking) (?:this|it) back up\b|"
    r"\bi(?:'d| would) (?:like|love) to (?:pick|take) (?:this|the) (?:issue|one|bug) (?:up|on)\b|"
    r"\bi(?:'ve| have) (?:updated|uploaded|sent|mailed|pushed|opened|submitted|created|raised|prepared) "
    r"(?:the|a|an|my) (?:cl|pr|pull request|patch|fix|draft(?: pr)?)\b|"
    r"\bi(?:'ve| have)? (?:already |just )?started (?:investigating|implementing|looking into|digging into)\b|"
    r"\b(?:i(?:'m| am)|we(?:'re| are)) (?:also |still |now |already )?currently working on (?:this|it|its|the|a)\b|"
    r"\bi(?:'ll| will) (?:open|send|submit|raise|put up|file) (?:a|the) (?:pr|pull request|patch|fix|cl)\b|"
    # Plain requests: "I'd like to add a page about printing", "I'd like to finish the remaining item".
    r"\bi(?:'d| would) (?:like|love) to (?:"
    r"add(?! (?:that|some|more (?:info|information|details?|context)|"
    r"(?:an?|one|my|another)(?: [\w-]+){0,2} (?:use case|comment|question|point|data point))\b)|"
    r"finish|complete|continue|write|start(?! by)|"
    r"send (?:a|the)|help (?:fix|finish|implement|extend|resolve|close))\b|"
    r"(?:^|[\n.!?,])[ \t]*would (?:like|love) to (?:work on|contribute|fix|implement|"
    r"(?:take|pick) (?:this|it) (?:on|up)|give (?:this|it) a)\b|"
    # "I think I can solve this issue", but not "so I can fix it" or "I can fix it by going back to 2.1".
    r"(?<!so )(?<!that )\bi can (?:solve|fix|resolve|implement|help with|do(?! it)) (?:this|it)(?: one| issue| bug)?\b"
    r"(?! (?:by|because|with|when|if i|locally)\b)|"
    r"\b(?:can|could|may) i (?:fix|solve|implement|contribute|claim|continue|start (?:on|with|working on)) "
    r"(?:to |on |with )?(?:this|it|the (?:issue|ticket))\b|"
    r"\b(?:can|could|may) i have (?:this|it|the (?:issue|ticket))(?: one| issue)?(?=[ \t]*(?:[?.!,]|please\b|\r?\n|$))|"
    r"\bmind if i (?:take|work on|pick|try|give|tackle|fix|implement|open|send)\b|"
    # Offers: "I'd be happy to look into adding this", "I'm interested in contributing to this issue".
    r"\bi(?:'d| would|'m| am|'ll| will) (?:also |very |really |more than )?(?:be )?(?:more than |very |really )?"
    r"(?:happy|glad|keen|eager|excited|willing|interested) (?:to|in) (?:"
    r"look(?:ing)? into|implement(?:ing)?|fix(?:ing)?|solv(?:e|ing)|"
    r"work(?:ing)? on(?! (?:my|your|our|other|another|some)\b)|"
    r"try(?:ing)? (?:this|it|to (?:fix|implement|solve)|implementing|fixing)|"
    r"tak(?:e|ing) (?:this|it|on|a (?:first|stab))|"
    r"pick(?:ing)? (?:this|it)(?: one)? up|giv(?:e|ing) (?:this|it) a|"
    r"contribut(?:e|ing)(?= (?:to|a (?:fix|pr|patch|focused|small)|here|as|towards)\b|[.,!]|[ \t]*(?:\r?\n|$))|"
    r"add(?:ing)?(?! (?:my|this|it|that|to)\b)|"
    r"(?:open|submit|send|put up|put together|prepare|make|raise)(?:ing)? (?:a|an|the)(?: [\w-]+){0,2} "
    r"(?:pr|pull request|patch|fix|cl))\b|"
    # "Working on a fix, PR soon", "On it", "PR incoming".
    r"(?:^|[\n.!?])[ \t]*working on (?:a|the|my) (?:fix|pr|patch|solution)\b|"
    r"(?:^|[\n.!?])[ \t]*(?:i'm |i am )?on it(?=[ \t]*(?:[^\w \t]|$))|"
    r"\b(?:pr|pull request) (?:incoming|coming (?:soon|shortly)|shortly)\b|"
    # The same in Spanish and Portuguese, only with "this" after the verb.
    r"\b(?:me gustar.a|quiero|quisiera|puedo|podr.a) (?:trabajar en|encargarme de|tomar|resolver) est[aeo]\b|"
    r"\b(?:gostaria de|quero|queria|posso|vou) (?:trabalhar n|pegar |resolver |assumir )(?:isso|es[st][ae])\b",
    re.IGNORECASE,
)
# The same in Chinese: a comment that starts with "taking this" (接单, 认领), or "I'd like to do / try / fix".
# Apart from CLAIM_PATTERN because JavaScript reads that one too, and its \b knows ASCII letters only.
CLAIM_PATTERN_ZH = re.compile(
    r"(?:^|\n)[ \t#*]*(?:接单|认领(?!方式|说明|规则|流程|后|者|人))|"
    r"我(?:先)?(?:来|想|可以|愿意)(?:先|来)?"
    r"(?:认领|做|试|解决|处理|修复|实现|参与)"
)
# A reply that okays a claim ("Go for it", "Assigned to you") confirms it instead of clearing it.
GO_AHEAD = re.compile(
    r"(?<!n't )(?<!not )(?<!never )\b(?:go for it|go ahead|sure thing|assigned (?:this |it )?(?:to )?you)\b|"
    r"\ball yours\b|"
    r"\bsounds (?:good|great|ok|okay|fine)\b|"
    r"\bthat would be (?:great|awesome|amazing|wonderful)\b",
    re.IGNORECASE,
)
# ...unless the reply says no first: "No, not yet", "Not now, sorry", "Please don't, ...".
# The possessive quantifiers keep a comment of 60,000 "@" from taking minutes.
REFUSAL = re.compile(
    r"^[^\w@]*+(?:@\S++\s++)*+(?:(?:no|nope)\W+)?(?:not (?:yet|now)|please (?:don't|do not))\b(?! hesitate)|"
    r"\bbut not (?:yet|now)\b",
    re.IGNORECASE,
)
QUOTED_REPLY = re.compile(r"^ {0,3}>[^\n]*$|\n[ \t]*On .{0,120}wrote:.*", re.MULTILINE | re.DOTALL)
# A fenced code block is a program, a log or an example of a command, not something its writer says.
FENCED_CODE = re.compile(r"(?:^|\n)[ \t]*(```|~~~)(?![^\n]*```)[\s\S]*?(?:\n[ \t]*\1[^\n]*|$)")


def has_maintainer_reply(issue: dict[str, Any]) -> bool:
    """True when a fetched comment is from an owner, member or collaborator.

    The fetch reads the latest ten comments of a thread (two when the thread pass got no answer), so
    older replies can be missed.
    """
    nodes = (issue.get("comments") or {}).get("nodes") or []
    return any(node and node.get("authorAssociation") in ("OWNER", "MEMBER", "COLLABORATOR") for node in nodes)


def is_bot_comment(node: dict[str, Any]) -> bool:
    """True for comments from bots (stale/ping bots), which shouldn't clear a human's claim."""
    author = node.get("author") or {}
    login = (author.get("login") or "").lower()
    return author.get("__typename") == "Bot" or login.endswith("[bot]") or login.endswith("bot")


def comment_text(node: dict[str, Any]) -> str:
    """What a comment says in its writer's own words: without quoted replies and fenced code."""
    body = FENCED_CODE.sub("\n", QUOTED_REPLY.sub("", node.get("body") or ""))
    # Phone keyboards type curly apostrophes like U+2019; match them like straight ones.
    return body.replace("\u2019", "'")


# Somebody in the team describes work and offers help all day ("I'd like to add Spanish, but I don't speak
# it"), so from them only a command or a plain statement that they are on it counts: "I'm working on
# this", "I'll take this one". "I'll fix this when I have time" is no such statement.
_TEAM_NOT_NOW = (
    r"(?![^.!?\n]{0,80}\b(?:when|once|if|unless|after|until|later|some ?day|sometime|some point|eventually|"
    r"next (?:week|month|year|release)|in the future)\b)"
)
TEAM_CLAIM_PATTERN = re.compile(
    rf"{CLAIM_COMMAND}|"
    r"\bi(?:'m| am) (?:currently |still |now |already |actively )?working on "
    rf"(?:{THIS_ISSUE}|it|a fix|the fix|a pr|a patch)\b|"
    r"(?:^|[\n.!?])[ \t]*working on (?:this|it|a fix)(?: one)?(?: now)?[ \t]*(?:[.!,:;]|\r?\n|$)|"
    r"(?<!\bif )(?<!\bhow )(?<!\bwhether )\bi(?:'ll| will) "
    r"(?:(?:take|handle|tackle|fix|do|implement|work on|pick up|start on|start working on) "
    rf"(?:{THIS_ISSUE}|it)\b(?! (?:to|into|up with|with)\b)|pick (?:this|it)(?: one)? up\b){_TEAM_NOT_NOW}|"
    r"\bi(?:'m| am) (?:now )?(?:picking|taking) (?:this|it)(?: one)? (?:back )?(?:up|on|over)\b|"
    rf"\bi(?:'ve| have)? (?:already |just )?started (?:working )?on (?:{THIS_ISSUE}|it|a pr|a fix)\b|"
    r"\bi(?:'ve| have) (?:just )?(?:opened|submitted|pushed|sent|created|raised) (?:a|the|my) "
    r"(?:draft )?(?:pr|pull request|cl|patch|fix)\b|"
    r"(?:^|[\n.!?])[ \t]*(?:i'm |i am )?on it(?=[ \t]*(?:[^\w \t]|$))",
    re.IGNORECASE,
)
# "take it" and "take this" have many other meanings: "take this to Discord", "take it with a grain of salt".
_TAKE_IT = r"take (?:it|this)(?: one| issue)?(?: on| up| over)?(?=[ \t]*(?:[^\w \t]|$)| (?:and|if)\b)"
# A maintainer handing the issue to whoever spoke just before, in words that leave no doubt: "It's yours",
# "Sure, go ahead", "Feel free to pick this up". Unlike GO_AHEAD this needs no claim wording before it,
# so "sounds good" is not enough here, and neither is "go ahead and check" or "of course you can".
HANDOVER = re.compile(
    r"(?<!n't )(?<!not )(?<!never )\b(?:go for it|"
    r"go ahead(?! and (?:check|test|verify|see|confirm|reproduce|close|ask)\b)|"
    r"assigned (?:this |it )?(?:to )?you)\b|"
    r"\ball yours\b|"
    r"\b(?:it(?:'s| is)|this(?: one)? is|that(?:'s| is)) (?:all )?yours\b|\byours to take\b|"
    rf"\bfeel free to (?:{_TAKE_IT}|(?:work on|pick up|tackle|implement|grab|start on) (?:this|it|that)\b(?! up)|"
    r"pick (?:this|it|that)(?: one)? up|move forward|proceed)|"
    rf"\b(?:please|yes,?|sure,?|ok,?) (?:do )?(?:{_TAKE_IT}|proceed\b)|"
    r"\b(?:of course|sure),? you can (?:take|work on|pick|have|start|grab|tackle) (?:this|it|on (?:this|it)|working)\b",
    re.IGNORECASE,
)
# The claimer giving the issue back: "I'll leave it for someone else", "I'd like to withdraw my request".
WITHDRAW = re.compile(
    r"\bi(?:'ll| will|'m| am)? ?(?:leave|leaving) (?:it|this)(?: one| issue)?(?: open)? (?:for|to) "
    r"(?:someone|somebody|others|anyone|another)|"
    r"\bi(?:'m| am|'ll| will|'d like to| would like to| want to| need to| have to)? ?(?:\w+ly )?"
    r"(?:withdraw(?:ing)?|drop(?:ping)?|releas(?:e|ing)|giv(?:e|ing) up(?: on)?|step(?:ping)? (?:back|away) from|"
    r"unassign(?:ing)?|unclaim(?:ing)?) "
    r"(?:my (?:request|claim)|myself|this(?: one| issue| claim)?\b|the (?:issue|claim)|it\b)|"
    r"\b(?:free|open|available|up) for (?:anyone|someone|somebody|others)(?: else)? to (?:pick|take|grab)|"
    r"\b(?:someone|somebody|anyone) else (?:can|is welcome to|should|may|could) (?:take|pick|have)|"
    r"\bi (?:won't|will not|can't|cannot|don't think i can|am not able to|'m not able to|am unable to|'m unable to) "
    r"(?:be able to )?"
    r"(?:continue|finish|complete|work on (?:this|it)|take (?:this|it)|"
    r"open (?:a|the|an?other|a separate) (?:pr|pull request))|"
    r"\b(?:please )?unassign me\b|\bi(?:'m| am) stopping\b|"
    r"\bno (?:more )?time (?:after all|any ?more)\b|\bsomeone else,? please\b|"
    r"(?:^|\n)[ \t]*/(?:unclaim|unassign|unassign-me|remove-assignment)\b",
    re.IGNORECASE,
)
# The project saying that nobody holds issues there: "We don't assign issues", "You cannot claim issues". It
# is a rule of the project, so it counts wherever it stands in a thread, and many projects let a bot say
# it. "This issue can't be claimed, somebody is already on it" is about one issue and doesn't count.
NO_CLAIMING = re.compile(
    r"\b(?:we|i|the project|this project) (?:\w+ly )?(?:don't|do not|doesn't|does not|never|no longer) "
    r"(?:\w+ly |really |usually |actually )*assign (?!(?:you|this|it|that|the)\b|@)|"
    r"\byou (?:can't|cannot|can not) \W?claim\W? issues\b|"
    r"\bissues (?:can't|cannot|can not|are not|aren't|are never) (?:be )?(?:claimed|assigned|reserved)\b",
    re.IGNORECASE,
)
# A bot answering a claim with no: "This issue wasn't assigned to you: claim one of its child issues."
CLAIM_REFUSED = re.compile(r"\b(?:wasn't|was not|hasn't been|has not been) assigned to you\b", re.IGNORECASE)
# The project answering a claim with "nobody holds it" or "not now": "just open a PR", "please don't start yet".
NO_HOLD = re.compile(
    r"\b(?:we|i) (?:don't|do not|never|no longer) assign\b|\bno need to (?:ask|be assigned|wait|claim)\b|"
    r"\bjust (?:open|send|submit|file) (?:a|an|the) (?:pr|pull request|patch)\b|"
    r"\banyone (?:is welcome to|can) (?:send|open|submit) (?:a|an) (?:pr|pull request|patch)\b|"
    r"\bnot for (?:robots|agents|bots|ai)\b|"
    r"\bplease (?:don't|do not) (?:proceed|start|work on)\b|\bask you not to work on\b|"
    r"\b(?:isn't|is not|not) (?:available|ready)(?: right now| yet| for (?:contribution|implementation|work))",
    re.IGNORECASE,
)


# A maintainer opening a claimed issue to the next person: "up for grabs again", "I've unassigned @x",
# "anyone can take this". "Feel free to send a PR" is missing on purpose: after a request it is a yes.
OPEN_AGAIN = re.compile(
    r"\b(?:up for grabs|(?:open|free|available)(?: for (?:anyone|anybody|everyone|grabs|others))?) again\b|"
    r"\bany(?:one|body)(?: else)? (?:can|may|could|is (?:free|welcome) to) (?:now )?"
    r"(?:take|pick|grab|work on|claim|tackle|start) (?:this|it|on (?:this|it))\b|"
    r"\b(?:open|free|available) (?:for|to) (?:anyone|anybody|everyone|everybody|others|someone else|"
    r"other (?:contributors|people|volunteers))\b|"
    r"\b(?:let|for|so|so that) (?:someone|somebody|anyone|anybody) else "
    r"(?:to |can |could |may )?(?:pick|take|grab|work|try|have)\b|"
    r"\bif (?:someone|somebody|anyone|anybody) else (?:wants?|would like|is interested)\b|"
    r"\bunassigning\b|\bunassigned (?:@|you\b|them\b|myself\b|due to\b|because\b)|"
    r"(?:^|\n)[ \t]*/unassign\b|"
    r"\b(?:is|are) no longer (?:working on|looking at|assigned to) (?:this|it)\b|\b(?:gave|given) up on (?:this|it)\b|"
    r"\bstill looking for (?:someone|somebody|anyone|a (?:new )?(?:volunteer|contributor))\b|"
    r"\bre-?open(?:ing|ed)? (?:this |it )?(?:for|to) (?:other|new|anyone|everyone|others)\b|"
    r"\b(?:prs?|pull requests?|contributions?) (?:(?:are|is) )?(?:\w+ )?welcomed? from (?:anyone|anybody|everyone)\b",
    re.IGNORECASE,
)
# The one who lost the issue, when a maintainer says who: "I've unassigned @x", "@x is no longer working on this".
LOST_IT = re.compile(
    r"\bunassign(?:ed|ing)? @([\w-]+)|(?:^|\n)[ \t]*/unassign[ \t]+@?([\w-]+)|"
    r"@([\w-]+)[^.!?\n@]{0,40}? you(?:'re| are) no longer\b|"
    r"@([\w-]+),? (?:is no longer|is not|isn't|has not|hasn't|did not|didn't|does not|doesn't|has given up|gave up|"
    r"stopped|seems)\b",
    re.IGNORECASE,
)
# What makes a maintainer's reply a yes to the person who asked just before: it starts with one, or it thanks them.
SAYS_YES = re.compile(
    r"^[^\w@]*(?:@[\w-]+[^\w@-][^\w@]*)*(?:yes|yep|yeah|yup|sure|absolutely|of course)\b|"
    r"\bthank(?:s| you) for (?:getting involved|stepping (?:in|up)|offering|volunteering|helping|picking|taking|"
    r"(?:your|the) (?:interest|offer|help)|wanting)\b",
    re.IGNORECASE,
)
# How long after a request "it's up for grabs again, go ahead" still answers it.
ANSWER_DAYS = 7
# A maintainer saying the thing an issue waited for is there, or inviting people to start: "#12 is merged, so
# this is unblocked", "ready for implementation", "PRs welcome".
UNBLOCKED = re.compile(
    r"\bunblocked\b|\b(?:no longer|not) blocked\b(?! (?:only|just)\b)|"
    r"\b(?:is|it's|are|be|now) (?:now )?ready (?:to be (?:worked on|implemented|picked(?: up)?|started|taken)|"
    r"to (?:implement|pick up|start|work on)|for (?:implementation|work|contributions?|development|a pr|prs))\b|"
    r"\bgood to go\b|\bno (?:more )?need to (?:wait|hold off)\b|"
    r"\byou can (?:now )?(?:start|begin|proceed|go ahead|(?:work on|take|pick up) (?:this|it)|pick (?:this|it) up)\b|"
    r"\b(?:reached (?:a )?consensus|consensus (?:is |was |has been )?reached)\b|"
    r"\b(?:prs?|pull requests?|contributions?|patches) (?:(?:are|is|would be) )?(?:\w+ )?welcomed?\b|"
    r"\b(?:happy|glad) to (?:accept|review|merge|take) (?:a|an|any|prs?|pull requests?|contributions?|patches)\b|"
    r"\bfeel free to (?:(?:open|send|submit|raise|create|make|put up) (?:an? |the |your )?"
    r"(?:pr|pull request|patch|fix)|(?:take|pick|grab|work on|tackle|implement|start on) (?:this|it|that)\b|"
    r"start\b|take over\b)|"
    r"\b(?:still|is|it's) (?:still )?(?:available|up for grabs|open to work on)\b|\bgo (?:ahead|for it)\b",
    re.IGNORECASE,
)
# What turns either into the opposite or into a plan: "once this is unblocked", "if it is still up for grabs",
# "not ready for implementation"; and behind it, "feel free to open a PR once #12 is merged".
_ONLY_IF = re.compile(
    r"\b(?:once|when|after|until|till|before|as soon as|unless)\b[^.!?;\n]{0,90}$|"
    r"\b(?:if|whether) (?:it|this|that|the|there)\b[^.!?,;\n]{0,40}$|"
    r"(?:n't|\b(?:not|never|cannot))(?: \w+){0,2} $|\b(?:will|would|might|may)(?: \w+){0,2} be (?:made )?$",
    re.IGNORECASE,
)
_ONLY_LATER = re.compile(r"^[^.!?\n]{0,80}?\b(?:once|after|until|till|as soon as|when(?! you))\b", re.IGNORECASE)


def _states(pattern: re.Pattern[str], text: str) -> bool:
    """True when a comment says it as a fact: not as a question, a condition, a plan or a no."""
    for match in pattern.finditer(text):
        rest = text[match.end() :]
        end = re.search(r"[.!?\n]", rest)
        asks = end is not None and end.group(0) == "?"
        if not asks and not _ONLY_IF.search(_before(text, match)) and not _ONLY_LATER.search(rest):
            return True
    return False


def in_team(node: dict[str, Any]) -> bool:
    return node.get("authorAssociation") in TEAM_AUTHOR_ASSOCIATIONS


def speaks_for_project(node: dict[str, Any]) -> bool:
    """The team, and past contributors: GitHub reports a maintainer with a private membership as one."""
    return node.get("authorAssociation") not in ("NONE", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR", "MANNEQUIN")


def asks_for_it(text: str, team: bool = False) -> bool:
    """True when a comment (see comment_text) asks for the issue, offers to do it or says the work has begun.

    ``team`` says an owner, member or collaborator wrote it. From them only a command or a plain
    statement that they are on it counts (TEAM_CLAIM_PATTERN), not a wish or an offer.
    """
    if team:
        return bool(TEAM_CLAIM_PATTERN.search(text))
    return bool(CLAIM_PATTERN.search(text) or CLAIM_PATTERN_ZH.search(text))


def claims(node: dict[str, Any]) -> bool:
    return asks_for_it(comment_text(node), in_team(node))


def _login(node: dict[str, Any]) -> str:
    return ((node.get("author") or {}).get("login") or "").lower()


def live_claim(issue: dict[str, Any], claimed_since: dt.datetime) -> dict[str, Any] | None:
    """The newest comment since ``claimed_since`` that gives somebody the issue, if they still hold it.

    Three things give somebody the issue: asking for it (asks_for_it), a go-ahead right after such
    a request (GO_AHEAD), and a maintainer handing it to whoever spoke just before (HANDOVER).
    The holder keeps it until they give it back (WITHDRAW), until the request is turned down
    (REFUSAL), until the project says that nobody holds it (NO_HOLD) or until a maintainer opens it
    to the next person (OPEN_AGAIN). Every other later comment leaves the claim standing: thanks,
    guidance, a progress note or a second person asking are what a taken issue looks like.

    Where the project says anywhere in the thread that issues can't be claimed (NO_CLAIMING), only
    the team's own word that they are on it counts. Apart from that and from a claim it refuses, what
    a bot writes is skipped.
    """
    nodes = [node for node in (issue.get("comments") or {}).get("nodes") or [] if node]
    nobody_claims = any(
        (is_bot_comment(node) or speaks_for_project(node)) and NO_CLAIMING.search(comment_text(node)) for node in nodes
    )
    humans = [node for node in nodes if not is_bot_comment(node)]
    for index in range(len(humans) - 1, -1, -1):
        node = humans[index]
        if not node.get("createdAt") or iso_to_datetime(node["createdAt"]) < claimed_since:
            break
        previous = humans[index - 1] if index else None
        if claims(node):
            holder = node
        elif previous is not None and _gives_to_previous(node, previous):
            holder = previous
        else:
            continue
        if nobody_claims and not in_team(holder):
            continue
        before = node
        for later in nodes[nodes.index(node) + 1 :]:
            if _ends_claim(later, before, holder):
                break
            if not is_bot_comment(later):
                before = later
        else:
            return node
    return None


def _gives_to_previous(node: dict[str, Any], previous: dict[str, Any]) -> bool:
    """A go-ahead right after a request, or a maintainer handing the issue to whoever spoke before."""
    text = comment_text(node)
    if REFUSAL.search(text) or (in_team(node) and _opens_again(node, previous, previous)):
        return False
    if _login(previous) == _login(node):
        return False
    # An offer by somebody in the team counts once the team accepts it.
    if GO_AHEAD.search(text) and (claims(previous) or (in_team(node) and asks_for_it(comment_text(previous)))):
        return True
    return in_team(node) and bool(HANDOVER.search(text))


def _opens_again(node: dict[str, Any], previous: dict[str, Any] | None, holder: dict[str, Any]) -> bool:
    """True when a maintainer's comment takes the issue from ``holder`` and opens it to the next person.

    "I've unassigned @x, go ahead" takes it from @x and gives it to whoever asked. So does "it's up for
    grabs again, thanks for stepping in": said to somebody who asked just before, that is a yes.
    """
    text = comment_text(node)
    if not _states(OPEN_AGAIN, text):
        return False
    lost = {name.lower() for names in LOST_IT.findall(text) for name in names if name}
    if _login(holder) in lost:
        return True
    hands_over = HANDOVER.search(text) or GO_AHEAD.search(text)
    if previous is not None and _login(previous) == _login(holder) and _says_yes(node, previous, bool(hands_over)):
        return False
    return not lost or not hands_over


def _says_yes(node: dict[str, Any], previous: dict[str, Any], hands_over: bool) -> bool:
    """True when a comment answers the request right before it with a yes, and not with somebody's removal."""
    if not claims(previous) or not previous.get("createdAt") or not node.get("createdAt"):
        return False
    waited = iso_to_datetime(node["createdAt"]) - iso_to_datetime(previous["createdAt"])
    text = comment_text(node)
    named = f"@{_login(previous)}" in re.findall(r"@[\w-]+", text.lower()) and "unassign" not in text.lower()
    return waited <= dt.timedelta(days=ANSWER_DAYS) and bool(hands_over or named or SAYS_YES.search(text))


def _ends_claim(later: dict[str, Any], previous: dict[str, Any] | None, holder: dict[str, Any]) -> bool:
    """True when ``later`` takes the claim from ``holder``; ``previous`` is the human comment before it."""
    text = comment_text(later)
    if is_bot_comment(later):
        return bool(CLAIM_REFUSED.search(text))
    if REFUSAL.search(text) or (speaks_for_project(later) and NO_HOLD.search(text)):
        return True
    if in_team(later) and _opens_again(later, previous, holder):
        return True
    return _login(later) == _login(holder) and bool(WITHDRAW.search(text))


def recently_claimed(issue: dict[str, Any], claimed_since: dt.datetime) -> bool:
    """True when somebody was given the issue since ``claimed_since`` and still holds it.

    The rule reads every comment it is handed, so it sees as far as the thread does: two comments
    from the core query, ten after the thread pass. See live_claim() for what starts and ends a claim.
    """
    return live_claim(issue, claimed_since) is not None


# What a "done" sentence is about. "The tooltip fix shipped in 3.2.1" and "`ERR` was fixed in #430" are
# news about something else, so the words have to start the sentence or have the issue as their subject.
_ABOUT_THIS = (
    r"(?:(?:^|[\n.!?:;])[ \t*>]*(?:(?:already|confirmed|now|all) )?|"
    r"\b(?:this|it|(?:this|the) (?:issue|bug|problem|feature|request|proposal|one)(?: itself)?)"
    r"(?: (?!not\b|never\b|only\b|will\b|won't\b|would\b|until\b|once\b|when\b|if\b)\w+){0,4} )"
)
# A comment that says the work is finished: "already fixed by #12", "shipped in v2.1", "this can be closed".
# "Closing as completed" is left out: an issue that is open after those words was opened again.
DONE_PATTERN = re.compile(
    _ABOUT_THIS + r"(?:(?:fixed|resolved|addressed|implemented|solved|shipped|released|landed)\b"
    r"[^.!?\n]{0,60}?(?:#[0-9]+|https://github\.com/\S+/(?:pull/[0-9]|commit/[0-9a-f]{7})|\bv?[0-9]+\.[0-9]+(?:\.[0-9]+)?\b|"
    r"\bon `?(?:main|master|develop|dev|trunk|tip)\b)|"
    r"no longer (?:reproduces|reproducible|an issue|relevant|needed|applies)\b)|"
    r"\b(?:this|it|the issue|this issue) (?:can|could|may) (?:now |probably |likely )?be closed\b"
    r"(?! (?:once|when|after|if|as soon)\b)|"
    r"\bcan (?:this|we|it|this issue) be closed\b|\bplease close (?:this|it|the issue)\b|\bsafe to close\b|"
    r"\b(?:close|suggest closing) (?:this |it )?as (?:fixed|resolved|implemented|completed|done)\b|"
    r"\b(?:main|master)\W{0,2} no longer reproduces\b",
    re.IGNORECASE,
)
# The project asking people not to start yet: "please hold off", "blocked on #12", "we're waiting for
# upstream". "Blocked" and "waiting" need something to wait for (an issue, a link, upstream), so "the door is
# blocked on this side" and "we're waiting for someone to pick this up" don't count. "I can't work on this"
# is one person stepping back, so only "you can't". "Start after #12 lands" is left out on purpose:
# maintainers write it on issues they are inviting people to, as the order to work in.
_WAITS_FOR = r"(?:#[0-9]+|https?://|upstream\b|[\w-]+/[\w.-]+#[0-9]+)"
HOLD_PATTERN = re.compile(
    r"\bhold off\b|"
    rf"\bblocked (?:on|by|until|pending) {_WAITS_FOR}|"
    rf"\b(?:we're|we are|this is|it's|it is) (?:still |currently )?waiting (?:for|on) (?:changes\b|{_WAITS_FOR})|"
    r"\bnot (?:yet )?ready (?:for|to be) (?:implementation|implemented|work(?:ed on)?|picked up|contribution)|"
    rf"\b(?:you should|please) wait (?:(?:till|until)(?! (?:you|it is|it's|this is) )|for {_WAITS_FOR})|"
    r"\byou (?:really )?(?:can't|cannot) (?:really )?(?:pick (?:this|it)|work on (?:this|it))\b|"
    r"\bneeds to be settled first\b|\bno consensus\b|\b(?:isn't|is not) available right now\b",
    re.IGNORECASE,
)
# "I'll hold off until you answer" is a contributor pausing their own work, not the project asking. "No
# longer blocked by #12", "this was blocked on #12" and "no need to hold off" say the opposite.
OWN_PAUSE = re.compile(
    r"\b(?:i'll|i will|i can|we'll|happy to|glad to)\b[^.!?\n]{0,60}$|"
    r"(?:\b(?:not|no longer|no need to|never|was|were|used to be|previously)|n't)\b[^.!?,;\n]{0,25}$",
    re.IGNORECASE,
)
# "Already assigned to @x, so please hold off" keeps a second volunteer off somebody's claim. That is
# the claim rule's business, and it lapses with the claim instead of holding the issue for months.
HELD_FOR_SOMEONE = re.compile(
    r"\b(?:already|currently) (?:assigned|taken|claimed|reserved)\b|\bassigned to @|"
    r"\bduplicat(?:e|ing) (?:work|effort)",
    re.IGNORECASE,
)
# A "done" comment doesn't count when it says that only part is done, or invites people to the rest.
DONE_IN_PART = re.compile(
    r"\b(?:partly|partially|partial|largely|mostly|in part|part of (?:this|it|the)|(?:first|second|one) half|the rest|"
    r"remaining (?:work|items?|parts?|pieces?|tasks?|gaps?|steps?)|"
    r"(?:two|three|some|most) (?:items|of (?:this|these|them|it)))\b|"
    r"\bstill (?:no|not|open|missing|broken|an issue|wrong)\b|"
    r"\b(?:leav|keep)(?:e|ing) (?:this|it)(?: one| issue)? open\b|\b(?:stays?|remains?|remain) open\b|"
    r"\bgo ahead\b|\bup for grabs\b|\bready to be picked up\b|\bhelp wanted\b|"
    r"\b(?:prs?|pull requests?|contributions?) (?:are )?welcome\b|"
    r"\bfeel free to (?:take|work|pick|open|send|submit|start|grab|implement)\b|"
    r"\bnot (?:yet )?(?:ported|done|implemented|fixed|covered|supported)\b|\bneeds? a design decision\b",
    re.IGNORECASE,
)
# ...or when it asks ("whether this is fixed in 2.1") or looks ahead ("once this is merged, #45 can start").
DONE_IS_A_QUESTION = re.compile(
    r"\b(?:if|whether|unless|wondering)\b[^.!?\n]{0,90}$|"
    r"\b(?:once|when|after|until|before|as soon as)\b[^.!?,\n]{0,40}$",
    re.IGNORECASE,
)
# ...and not when somebody answers that the problem is still there.
DONE_DISPUTED = re.compile(
    r"\bstill (?:happen|occur|reproduc|broken|fail|wrong|an issue|not|present|exist|there)|"
    r"\bi(?:'m| am)? still (?:see|seeing|get|getting|have|having)\b|"
    r"\bnot (?:fixed|resolved|solved|working)\b|\b(?:doesn't|does not|didn't|did not) (?:work|fix|help)\b|"
    r"\b(?:wrong|broken|incorrect)\b|\bsame (?:issue|problem|bug|error)\b|\bre-?open",
    re.IGNORECASE,
)
# The team taking a "done" back later: "Reopening, the fix was reverted", "we had to roll that back".
DONE_UNDONE = re.compile(
    r"\breverted\b|\broll(?:ed|ing)? (?:(?:it|this|that) )?back\b|\bre-?open(?:ing|ed)?\b|"
    r"\bstill (?:happen|occur|reproduc|broken|fail|needed|wanted|an issue)|\bonly (?:covers|fixes|works)\b",
    re.IGNORECASE,
)
PULL_NUMBER = re.compile(r"(?<![\w/])#(\d{1,7})\b|github\.com/([\w.-]+/[\w.-]+)/pull/(\d{1,7})\b", re.IGNORECASE)
# How many of the newest human comments the "done" and "wait" rules read.
VERDICT_COMMENTS = 3


def _recent_humans(issue: dict[str, Any], since: dt.datetime, count: int = VERDICT_COMMENTS) -> list[dict[str, Any]]:
    nodes = [node for node in (issue.get("comments") or {}).get("nodes") or [] if node and not is_bot_comment(node)]
    return [node for node in nodes[-count:] if node.get("createdAt") and iso_to_datetime(node["createdAt"]) >= since]


def pull_numbers(text: str, issue: Mapping[str, Any] | None = None) -> list[int]:
    """The numbers of this repository a comment names, as "#12" or as a link to a pull request.

    A link to a pull request somewhere else names another project's #12, so it is left out. ``issue``
    says which repository "here" is, by its ``url``; without one every link is left out.
    """
    here = "/".join(((issue or {}).get("url") or "").split("/")[3:5]).lower()
    return list(
        dict.fromkeys(
            int(short or linked)
            for short, repo, linked in PULL_NUMBER.findall(text)
            if short or (here and repo.lower() == here)
        )
    )


def _before(text: str, match: re.Match[str]) -> str:
    """The words right before a match, as far back as the rules that read them look."""
    return text[max(0, match.start() - 160) : match.start()]


def _disputes(later: dict[str, Any], node: dict[str, Any]) -> bool:
    """True when a later comment says the work is not done after all.

    Anybody else can say the problem is still there; "if it still happens, ..." says no such thing.
    The team, and whoever said "done", can also take it back or invite people to the rest.
    """
    text = comment_text(later)
    same = _login(later) == _login(node)
    if not same and any(not DONE_IS_A_QUESTION.search(_before(text, match)) for match in DONE_DISPUTED.finditer(text)):
        return True
    return (same or in_team(later)) and any(
        _states(pattern, text) for pattern in (DONE_UNDONE, DONE_IN_PART, OPEN_AGAIN, UNBLOCKED)
    )


def says_done(issue: dict[str, Any], since: dt.datetime) -> dict[str, Any] | None:
    """The newest of the last three human comments since ``since`` that says the work is finished.

    Returns {"at", "team", "merged"}: when it was said, whether an owner, member or collaborator
    said it, and whether the comment names a merged pull request. ``issue["pulls"]`` maps the
    numbers a thread names to their state; the fetch fills it from the timeline and one lookup, and
    without it only the timeline counts. A comment doesn't count when it says only part is done,
    when it asks whether the issue can be closed, when somebody answers that the problem is still
    there, when the team takes it back, or when the pull requests its sentence names were all closed
    without merging.
    """
    states = issue.get("pulls") or linked_pulls(issue)
    recent = _recent_humans(issue, since)
    for index in range(len(recent) - 1, -1, -1):
        node = recent[index]
        text = comment_text(node)
        match = DONE_PATTERN.search(text)
        if not match or DONE_IN_PART.search(text) or DONE_IS_A_QUESTION.search(_before(text, match)):
            continue
        named = pull_numbers(match.group(0), issue)
        if named and all(states.get(number) == "CLOSED" for number in named):
            continue
        if any(_disputes(later, node) for later in recent[index + 1 :]):
            continue
        return {
            "at": node["createdAt"],
            "team": node.get("authorAssociation") in TEAM_AUTHOR_ASSOCIATIONS,
            "merged": any(states.get(number) == "MERGED" for number in pull_numbers(text, issue)),
        }
    return None


def done_elsewhere(issue: dict[str, Any], since: dt.datetime) -> bool:
    """True when the thread says the work is done and that can be trusted: the team said it, or the
    comment names a pull request that GitHub reports as merged."""
    verdict = says_done(issue, since)
    return bool(verdict and (verdict["team"] or verdict["merged"]))


def told_to_wait(issue: dict[str, Any], since: dt.datetime, *, team_only: bool = False) -> dict[str, Any] | None:
    """The newest of the last three human comments since ``since`` in which the project asks to wait.

    Owners, members, collaborators and past contributors count as the project: GitHub reports a
    maintainer with a private membership as a plain contributor. With ``team_only`` the contributors
    are left out, for the note that says "a maintainer asked". A contributor whose comment asks
    anything is asking the project, not speaking for it. Questions ("is this blocked on #12?"), the
    writer pausing their own work and "hold off, it is assigned to @x" (a claim, which
    recently_claimed() times out) don't count. The team, or whoever asked to wait, lifts it by
    saying later that the issue is unblocked, ready or open to anyone.
    """
    recent = _recent_humans(issue, since)
    for index in range(len(recent) - 1, -1, -1):
        node = recent[index]
        text = comment_text(node)
        if not in_team(node):
            contributor = node.get("authorAssociation") == "CONTRIBUTOR"
            if team_only or not contributor or re.search(r"\?(?=\s|$)", text):
                continue
        match = HOLD_PATTERN.search(text)
        if not match or OWN_PAUSE.search(_before(text, match)) or HELD_FOR_SOMEONE.search(text):
            continue
        rest = re.search(r"[.!?\n]", text[match.end() :])
        if rest and rest.group(0) == "?":
            continue
        lifted = any(
            (in_team(later) or _login(later) == _login(node)) and _lifts_wait(comment_text(later))
            for later in recent[index + 1 :]
        )
        if not lifted:
            return {"at": node["createdAt"]}
    return None


def _lifts_wait(text: str) -> bool:
    return any(_states(pattern, text) for pattern in (UNBLOCKED, OPEN_AGAIN, HANDOVER))


# A card says "3 earlier PRs for this were closed" from this many on (MANY_ATTEMPTS in site/assets/pick.js).
MANY_ATTEMPTS = 3


def closed_pulls(issue: dict[str, Any]) -> set[int]:
    """Pull requests of this repository that are linked to the issue and were closed without merging.

    A link can be a mere mention ("see #12"), so this is not yet how many people tried.
    """
    return {number for number, state in linked_pulls(issue).items() if state == "CLOSED"}


def closed_attempts(issue: dict[str, Any]) -> int:
    """How many of those pull requests would have closed the issue, had they been merged.

    read_threads() asks GitHub and leaves the answer under "attempts"; without an answer it is 0.
    """
    return len(issue.get("attempts") or ())


def unknown_pull_numbers(issue: dict[str, Any], since: dt.datetime) -> set[int]:
    """Numbers named by comments that may say the work is done, whose state the timeline doesn't give.

    The fetch asks GitHub what they are in one request, so says_done() can tell a merged pull
    request from an issue or from a try that was closed.
    """
    known = linked_pulls(issue)
    numbers: set[int] = set()
    for node in _recent_humans(issue, since):
        text = comment_text(node)
        if DONE_PATTERN.search(text):
            numbers.update(number for number in pull_numbers(text, issue) if number not in known)
    return numbers


def start_claim_history(issue: dict[str, Any], since: dt.datetime) -> dict[str, Any]:
    """The start picks use a stricter rule than the main list: any recent human claim counts.

    It reads the comments the fetch already has: two from the core scan, ten after the thread pass.
    If earlier comments could fall inside the window, the picker should leave the issue out rather
    than assume it is free.
    """
    comments = issue.get("comments") or {}
    nodes = comments.get("nodes") or []
    dated = [node for node in nodes if node and node.get("createdAt")]
    latest = next(
        (node["createdAt"] for node in reversed(dated) if not is_bot_comment(node) and claims(node)),
        None,
    )
    count = comments.get("totalCount")
    complete = len(dated) == len(nodes) and (
        len(nodes) == count
        or (
            len(nodes) >= 2
            and isinstance(count, int)
            and count > len(nodes)
            and iso_to_datetime(dated[0]["createdAt"]) < since
        )
    )
    return {"latest_claim_at": latest, "claim_history_complete": complete}


def why_unavailable(
    issue: dict[str, Any],
    updated_since: dt.datetime,
    claimed_since: dt.datetime | None = None,
) -> str | None:
    """Why an issue is not free to pick up, or None when it is.

    "locked", "bot" (a bot opened it), "assigned", "linked_pr" (an open or merged pull request is
    linked), "claimed" (somebody holds a claim), "done" (the thread says the work is finished) or
    "stale" (no activity for too long).

    Every rule reads only the issue it is given, so the same call judges the two comments of the core
    scan, the ten of the thread pass and a fresh answer for an issue that is already listed.
    """
    if issue.get("locked"):
        return "locked"
    if opened_by_bot(issue):
        return "bot"
    if (issue.get("assignees") or {}).get("totalCount", 0) > 0:
        return "assigned"
    if any(state in ("OPEN", "MERGED") for state in linked_pr_states(issue)):
        return "linked_pr"
    if claimed_since is not None and recently_claimed(issue, claimed_since):
        return "claimed"
    if done_elsewhere(issue, updated_since):
        return "done"
    if iso_to_datetime(issue["updatedAt"]) < updated_since:
        return "stale"
    return None


def issue_is_available(
    issue: dict[str, Any],
    updated_since: dt.datetime,
    claimed_since: dt.datetime | None = None,
) -> bool:
    """An issue is worth listing when a person opened it, nobody is assigned, no open or merged PR is
    linked, nobody holds a claim on it, the thread doesn't say the work is done, it is not
    locked, and it saw activity recently. why_unavailable() names the reason."""
    return why_unavailable(issue, updated_since, claimed_since) is None


def label_key(name: str) -> str:
    """'Status: Waiting-for-feedback' and ':construction: work in progress' become plain words."""
    text = re.sub(r":[a-z0-9_+-]+:", " ", name.lower().replace("\u2019", "'"))
    return " ".join(re.sub(r"(?:[^\w']|_)+", " ", text).split())


# Labels a maintainer uses to say an issue can't be picked up right now. Kept narrow on purpose:
# "needs triage", "not planned" (often "PRs welcome"), "question" and "discussion" stay listed.
WAITING_LABEL = re.compile(
    r"\b(?:wip|work in progress|in ?progress|on hold)\b|^hold$|(?<!not )\bblocked\b|"
    r"\bwait(?:ing)?\b(?! (?:for|on) (?:a )?(?:contributors?|prs?|pull requests?|volunteers?|help|someone))|"
    r"\bawaiting (?:info|information|feedback|response|reply|answer|author|user)\b|"
    r"\bneeds? (?:more )?(?:info|information|feedback|data|response|reply|answer|author (?:reply|feedback|response))\b|"
    r"\b(?:more )?info(?:rmation)? needed\b"
)
CLOSED_LABEL = re.compile(
    r"(?:(?:status|resolution|closed|r|s) )?"
    r"(?:wontfix|won't fix|wont fix|will not fix|invalid|duplicate|not a bug|works as intended|working as intended)"
)
TRACKER_LABEL = re.compile(r"(?:(?:type|kind|issue type) )?(?:tracking|tracker|tracking issue|epic|umbrella)")
SUPPORT_LABEL = re.compile(
    r"(?:(?:type|kind|t) )?(?:support|support request|support question|user support|help request)"
)
WORK_LABEL = re.compile(
    r"\b(?:bugs?|enhancements?|features?|feat|docs?|documentation|improvements?|refactor(?:ing)?|tests?|testing|"
    r"performance|perf|regression|crash|defect|security|accessibility|a11y|translations?|i18n|l10n)\b"
)
QUESTION_TITLE = re.compile(
    r"^\W*(?:[\[(【]\s*(?:question|help|support|discussion|讨论|求助|问题|提问|疑问)\s*[\])】]|"
    r"(?:question|discussion|support)\s*:)",
    re.IGNORECASE,
)
TRACKER_TITLE = re.compile(
    r"^\W*[\[(【]\s*"
    r"(?:tracker|tracking(?: issue)?|epic|roadmap(?: p\d)?|umbrella(?: issue)?|meta(?: issue)?)\s*[\])】]|"
    r"^\W*meta(?: issue)?\s*:|^\W*tracking issue\b|\btracking issue\s*$|\bumbrella issue\b",
    re.IGNORECASE,
)


# Titles that ask for something other than a change to the project: store reviews, a user's test report.
ASK_TITLE = re.compile(
    r"\b(?:reviews?|ratings?|stars?|upvotes?|testimonials?) (?:wanted|needed|requested)\b"
    r"(?=.*\b(?:stores?|marketplace|product hunt|chrome|firefox|trustpilot|g2)\b)|"
    r"^\W*(?:release test|test report|test results?|status (?:report|update)|"
    r"weekly (?:report|update|digest|sync)|meeting notes?)\s*:",
    re.IGNORECASE,
)
# An issue form nobody filled in: the title is only its tag ("[ACTION]") or still has the placeholder.
FORM_TITLE = re.compile(
    r"^\s*[\[(【][^\])】]{1,40}[\])】]\s*$|\b(?:change-?me|[a-z]+-name-here|your[- ]title[- ]here|title[- ]here)\b",
    re.IGNORECASE,
)
# Standing threads: a roll-call, a users list, a call for maintainers. People reply, nobody finishes them.
STANDING_TITLE = re.compile(
    r"\bwho(?:'s| is| are) using\b|\b(?:report|share|post) your\b.*\bhere\b|"
    r"\b(?:looking for|seeking) (?:new |additional |more )?"
    r"(?:contributors?|(?:co-?)?maintainers?|collaborators?|code reviewers?)\b|"
    r"\b(?:developers?|maintainers?)(?:\(s\))? (?:needed|wanted)\b|"
    r"\b(?:please )?(?:don't|do not) open (?:new )?issues\b",
    re.IGNORECASE,
)
# A beginner label on a thread this long, with no bug, feature or other work label next to it, marks a
# standing thread or a long argument, not a first task. With a work label it can be a list of small ones.
STANDING_THREAD_COMMENTS = 40


def not_a_task(title: str, labels: list[str], comments: int = 0) -> str | None:
    """Why an issue with a newcomer label is still not something to pick up, or None.

    Covers maintainer status labels (in progress, blocked, waiting for the reporter, won't fix,
    duplicate), trackers and epics, questions or support requests without a bug or feature label,
    titles that ask for something else or were never filled in, and standing threads: by title, or a
    beginner label without a work label on a thread of STANDING_THREAD_COMMENTS comments or more.
    """
    keys = [label_key(label) for label in labels]
    if any(WAITING_LABEL.search(key) for key in keys):
        return "waiting"
    if any(CLOSED_LABEL.fullmatch(key) for key in keys):
        return "closed"
    if any(TRACKER_LABEL.fullmatch(key) for key in keys) or TRACKER_TITLE.search(title):
        return "tracker"
    has_work_label = any(WORK_LABEL.search(key) for key in keys)
    if not has_work_label and (QUESTION_TITLE.search(title) or any(SUPPORT_LABEL.fullmatch(key) for key in keys)):
        return "question"
    plain = title.replace("\u2019", "'")
    if ASK_TITLE.search(plain):
        return "ask"
    if FORM_TITLE.search(plain):
        return "form"
    long_thread = comments >= STANDING_THREAD_COMMENTS and not has_work_label and difficulty(labels) == "beginner"
    if STANDING_TITLE.search(plain) or long_thread:
        return "standing"
    return None


LEGACY_DESCRIPTION = re.compile(
    r"^\W*[\[(]\s*(?:legacy|deprecated|unmaintained|obsolete|archived)\s*[\])]|"
    r"^\W*(?:legacy|deprecated|unmaintained|obsolete|archived)\s*[:!\-\u2013\u2014]|"
    r"(?:^|[.!]\s+)no longer (?:maintained|supported|developed)\b|"
    r"(?:^\W*|\bthis )(?:project|repo|repository|library|package|app|tool|plugin|extension|module|fork|code ?base) "
    r"(?:is|has been) (?:now )?(?:no longer (?:maintained|supported|developed)|unmaintained|deprecated)\b",
    re.IGNORECASE,
)


def is_legacy_project(description: str | None) -> bool:
    """True when the description says the project is legacy, deprecated or unmaintained."""
    return bool(LEGACY_DESCRIPTION.search(description or ""))


AI_TERMS = re.compile(
    r"\b(ai|llms?|large language models?|generative|genai|chatgpt|copilot|claude|codex|gemini|"
    r"machine[- ]generated|ai[- ](assisted|generated)|coding agents?|ai agents?|vibe[- ]?cod\w*)\b",
    re.IGNORECASE,
)
# Qualifiers that turn a ban into a disclosure or review rule.
AI_BAN_UNQUALIFIED = "".join(
    rf"(?<!{word} )" for word in ("undisclosed", "unreviewed", "unlabeled", "unlabelled", "unmarked", "untested")
)
AI_BAN_NO_CONDITION = (
    r"(?![^.\n]{0,60}\b(?:unless|that you (?:do not|don't|can't|cannot)|"
    r"without\s+(?:first\s+)?(?:review|test|disclos|understand|check|verif|label|mark)\w*)\b)"
)
# One character of a span that has not crossed "must be disclosed or" (and close variants), so
# "AI usage must be disclosed or the PR will be closed" stays a disclosure rule.
AI_BAN_NOT_PAST_DISCLOSURE = (
    r"(?:(?!\b(?:must|should|needs?\s+to|has\s+to)\s+be\s+(?:clearly\s+)?\**"
    r"(?:disclosed|labell?ed|marked)\b[* \t,;]*(?:\bor\b|\botherwise\b))[^.\n])"
)
AI_BAN_TERMS = re.compile(
    r"(not|never|n't)\s+(accept|allow|permit|welcome)\w*[^.\n]{0,80}\b(ai|llm|generat)|"
    r"\b(forbid|prohibit|ban)\w*[^.\n]{0,60}\b(ai|llm|generative)|"
    rf"\b(ai|llm)[- ]generated{AI_BAN_NOT_PAST_DISCLOSURE}{{0,60}}"
    r"\b(rejected|closed|not accepted|not allowed|banned)|"
    # The next three only count as bans when unqualified: "undisclosed AI contributions are
    # banned" or "don't submit AI code without reviewing it" ask for care, not abstinence.
    rf"{AI_BAN_UNQUALIFIED}\b(?:ai|llm)(?:[- ](?:generated|assisted|aided))?\s+contributions?\s+"
    rf"(?:are|is)\s+(?:strictly\s+)?(?:forbidden|prohibited|banned)\b{AI_BAN_NO_CONDITION}|"
    r"\b(?:do not|don't|never)\s+submit\s+(?:code|contributions?)\s+"
    rf"(?:written|generated|assisted)\s+by\s+(?:ai|llm)(?:[- ]powered)?\b{AI_BAN_NO_CONDITION}|"
    rf"{AI_BAN_UNQUALIFIED}\b(?:ai|llm)(?:/(?:ai|llm))?\s+usage{AI_BAN_NOT_PAST_DISCLOSURE}{{0,50}}\bwill\s+"
    rf"(?:typically\s+)?be\s+\*{{0,2}}(?:closed|rejected)\b{AI_BAN_NO_CONDITION}|"
    r"\b(ai agents?|agents?|llms?)\s+(are|is)\s+not\s+allowed|"
    r"\bnever\s+(create|open|submit)\s+(a\s+)?(pr|pull request)|"
    r"\b(do not|don't)\s+(vibe[- ]?code|use (ai|llms?) to (write|generate))",
    re.IGNORECASE,
)
# "Vulnerability disclosure" and "responsibly disclose it" are about security, not about AI, unless the sentence
# names AI as well: "responsibly disclose AI assistance" is a rule.
SAME_SENTENCE = r"(?:[^.\n]|\n(?!\s*\n)){0,120}"
AI_DISCLOSE_TERMS = re.compile(
    r"\b(?<!vulnerability\s)(?<!security\s)(?<!responsible\s)(?<!responsibly\s)(?<!coordinated\s)disclos\w*|"
    rf"\bdisclos\w*{SAME_SENTENCE}{AI_TERMS.pattern}|{AI_TERMS.pattern}{SAME_SENTENCE}\bdisclos\w*|"
    r"\b(assisted-by|co-authored-by:?\s*\w*\s*(ai|agent)|mention\w*[^.\n]{0,40}\b(ai|llm)|"
    r"identify themselves|must (state|indicate|note)[^.\n]{0,40}\b(ai|llm))",
    re.IGNORECASE,
)
CLA_TERMS = re.compile(r"\bCLA\b|contributor license agreement|cla-assistant|easycla", re.IGNORECASE)
DCO_TERMS = re.compile(r"\bDCO\b|developer certificate of origin|signed-off-by|git commit -s\b", re.IGNORECASE)


def detect_policy(files: dict[str, str]) -> dict[str, Any]:
    """Summarise contribution requirements from the text of a project's contribution files.

    The result is a hint for contributors, not a legal reading: the website always links to
    the source files and tells people to read them.
    """
    ai = "none"
    ai_file = None
    cla = dco = False
    for path, text in files.items():
        if not text:
            continue
        if CLA_TERMS.search(text):
            cla = True
        if DCO_TERMS.search(text):
            dco = True
        # AI_POLICY.md and AGENTS.md exist only to address AI use, so they need no keyword match.
        is_ai_file = path.endswith(("AI_POLICY.md", "AGENTS.md"))
        if not (is_ai_file or AI_TERMS.search(text)):
            continue
        if AI_BAN_TERMS.search(text):
            level = "restricted"
        elif AI_DISCLOSE_TERMS.search(text):
            level = "disclose"
        elif path.endswith("AI_POLICY.md") or re.search(
            r"\b(ai|llm)s?\b[^.\n]{0,80}\b(policy|guideline|rule)", text, re.IGNORECASE
        ):
            level = "policy"
        else:
            continue
        rank = {"none": 0, "policy": 1, "disclose": 2, "restricted": 3}
        if rank[level] > rank[ai]:
            ai, ai_file = level, path
    return {"ai": ai, "ai_file": ai_file, "cla": cla, "dco": dco, "files": sorted(p for p, t in files.items() if t)}


def contributing_guide(files: list[str] | None) -> str | None:
    """Choose a detected contributing guide in configured lookup order."""
    found = set(files or [])
    return next((path for path in CONTRIBUTING_FILES if path in found), None)


def topic_buckets(topics: list[str], config: dict[str, Any]) -> list[str]:
    buckets = []
    lowered = [topic.lower() for topic in topics]
    for slug, bucket in config["topics"].items():
        for keyword in bucket["keywords"]:
            if keyword.endswith("*"):
                stem = keyword[:-1]
                matched = any(stem in topic for topic in lowered)
            else:
                matched = keyword in lowered
            if matched:
                buckets.append(slug)
                break
    return buckets


NEGATION = re.compile(r"\b(not|no|non)\b")
BEGINNER = re.compile(r"first[- ]timers|good[- ]first|beginner|\beasy\b|(?<![\w-])starter\b")


# Only recognize complete sizing labels, not names such as "size-limit".
# This is independent of difficulty(): "E-easy" remains a beginner label.
ISSUE_SIZE_LABEL = re.compile(
    r"(?:size|effort|estimate|complexity|difficulty(?:\s+level)?)\s*(?:::|[:/-])\s*"
    r"(xs|s|small|low|easy|starter|trivial|m|med|medium|intermediate|modest|l|large|high|hard|advanced|expert|xl)"
    r"|E-(easy|medium|hard)"
    r"|S-(small)"
    r"|\[Size\]\s*(XS)"
    r"|(small|low|medium|large|high)\s+effort",
    re.IGNORECASE,
)
# A decoration after the value ("difficulty/starter 🚀") doesn't change the size.
_SIZE_LABEL_TAIL = re.compile(r"[^\w\]]+$")
ISSUE_SIZE_VALUES = {
    "xs": "small",
    "s": "small",
    "small": "small",
    "low": "small",
    "easy": "small",
    "starter": "small",
    "trivial": "small",
    "m": "medium",
    "med": "medium",
    "medium": "medium",
    "intermediate": "medium",
    "modest": "medium",
    "l": "large",
    "large": "large",
    "high": "large",
    "hard": "large",
    "advanced": "large",
    "expert": "large",
    "xl": "large",
}


def issue_size(labels: list[str]) -> str | None:
    """Infer an issue's size only when its recognized labels agree."""
    sizes = set()
    for label in labels:
        match = ISSUE_SIZE_LABEL.fullmatch(_SIZE_LABEL_TAIL.sub("", label).strip())
        if match:
            value = next(group for group in match.groups() if group is not None)
            sizes.add(ISSUE_SIZE_VALUES[value.lower()])
    return next(iter(sizes)) if len(sizes) == 1 else None


def difficulty(labels: list[str]) -> str:
    # Check each label on its own, so a negation like "not stale" can't cancel "good first issue".
    for label in labels:
        label = label.lower()
        if not NEGATION.search(label) and BEGINNER.search(label):
            return "beginner"
    return "help-wanted"


TEAM_AUTHOR_ASSOCIATIONS = team.ASSOCIATIONS


# Plain user accounts that open PRs for a service, not a person (Hosted Weblate's translation PRs).
AUTOMATED_USER_LOGINS = {"weblate"}


def is_automated_login(login: str) -> bool:
    """True for logins that look like a bot or a service account, even when GitHub calls them a User."""
    login = login.lower()
    return login.endswith("bot") or login.endswith("[bot]") or login in AUTOMATED_USER_LOGINS


# Which rules counted a project's outside PRs. 2 leaves out bots and people who merge their own PRs. 3
# leaves out everybody who showed write access (scripts/team.py) and adds typical_merge_hours and
# outside_openers. Bump it when the counting changes.
OUTSIDE_PR_RULES = 3
# Rules a welcomeness score may be built on. The scores stay on the site between a deploy and the time a
# project is counted again, so a file can hold both. Numbers counted under any other rules get no score
# until then.
SCORED_PR_RULES = {2, OUTSIDE_PR_RULES}


# Pages of 100 pull requests Radar reads per project: a window of up to 500 is read in full.
OUTSIDE_PR_PAGES = 5
OUTSIDE_PR_BATCH = 10
# A project that closes pull requests without merging them on GitHub, its own team's included, lands
# its changes some other way: Gerrit, a mirror of an internal repository, a bot that pushes the commit.
# From this many closed ones, with at most this share merged, its merge figures say nothing.
LANDS_ELSEWHERE_MIN_OUTSIDE = 3
LANDS_ELSEWHERE_MIN_CLOSED = 20
LANDS_ELSEWHERE_MAX_MERGED = 0.05


def external_merge_stats(
    search: dict[str, Any] | None, since: dt.datetime, *, lands_elsewhere: bool = False
) -> dict[str, Any]:
    """Summarise merge outcomes for recent PRs from human authors outside the repository team.

    scripts/team.py says who belongs to the team. Service accounts like weblate are left out too. Both
    would make a project look far more open than it is.

    ``typical_merge_hours`` is what the site shows: the median over people, each with the median of
    their own merged PRs, so one busy person can't set it. It is None with fewer than MIN_PEOPLE people.
    ``median_time_to_merge_hours`` is the median over PRs, for the welcomeness score.

    ``capped`` is true when the window holds more pull requests than were read. The counts are then a
    floor ("at least 12 merged") and nothing more: no rate, median or "none merged" may be stated from
    them. ``read`` and ``total`` say how many were read and how many the window holds.
    ``lands_elsewhere`` marks a project that closes pull requests without GitHub's merge button. The
    argument says so for a project in the config's list, where these figures alone can't show it.
    """
    nodes = (search or {}).get("nodes") or []
    # GitHub says whether it has more than was read. An answer without page info is one page of 100.
    page = (search or {}).get("pageInfo")
    capped = bool(page.get("hasNextPage")) if page else len(nodes) >= 100
    total = (search or {}).get("issueCount")
    inside = team.insiders(nodes)
    external_created = 0
    external_open = 0
    external_merged = []
    external_merge_hours = []
    openers: set[str] = set()
    hours_by_author: dict[str, list[float]] = {}
    for pull in nodes:
        if not pull or not pull.get("createdAt"):
            continue
        if (pull.get("author") or {}).get("__typename") != "User":
            continue
        created_at = iso_to_datetime(pull["createdAt"])
        if created_at < since:
            continue
        login = team.login(pull["author"])
        if team.is_team(pull, inside) or (login and is_automated_login(login)):
            continue
        external_created += 1
        if login:
            openers.add(login)
        if pull.get("state") == "OPEN":
            external_open += 1
        if not pull.get("mergedAt"):
            continue
        merged_at = iso_to_datetime(pull["mergedAt"])
        external_merged.append(merged_at)
        external_merge_hours.append((merged_at - created_at).total_seconds() / 3600)
        if login:
            hours_by_author.setdefault(login, []).append(external_merge_hours[-1])
    each_person = [statistics.median(hours) for hours in hours_by_author.values()]
    stats = {
        "rules": OUTSIDE_PR_RULES,
        "capped": capped,
        "created_in_window": external_created,
        "merged_in_window": len(external_merged),
        "outside_openers": len(openers),
        "outside_authors": len(hours_by_author),
        "returning_authors": sum(1 for hours in hours_by_author.values() if len(hours) >= 2),
        "open_in_window": external_open,
        "merge_rate": round(len(external_merged) / external_created, 4) if external_created else None,
        "median_time_to_merge_hours": round(statistics.median(external_merge_hours), 1)
        if external_merge_hours
        else None,
        "typical_merge_hours": round(statistics.median(each_person), 1)
        if len(each_person) >= page_common.MIN_PEOPLE
        else None,
    }
    if capped:
        # Every figure above then describes the pull requests read, not the 90 days.
        stats["read"] = len(nodes)
        if isinstance(total, int) and not isinstance(total, bool) and total > len(nodes):
            stats["total"] = total
    closed = sum(1 for pull in nodes if pull and pull.get("state") == "CLOSED" and not pull.get("mergedAt"))
    merged = sum(1 for pull in nodes if pull and pull.get("mergedAt"))
    if (
        external_created >= LANDS_ELSEWHERE_MIN_OUTSIDE
        and not external_merged
        and closed >= LANDS_ELSEWHERE_MIN_CLOSED
        and merged <= LANDS_ELSEWHERE_MAX_MERGED * closed
    ):
        stats["lands_elsewhere"] = {"closed": closed, "merged": merged}
    elif lands_elsewhere:
        stats["lands_elsewhere"] = True
    return stats


def _outside_pr_pages(github: GitHub, names: list[str], since: dt.date, cursors: Mapping[str, str] | None = None):
    """One page of the outside-PR search for each project, or None for a project GitHub didn't answer for.

    A request that fails is tried again one project at a time, so one bad project costs one answer.
    """
    try:
        data = github.graphql(build_external_merge_query(names, since, cursors=cursors)).get("data") or {}
        return {name: data.get(f"external{index}") for index, name in enumerate(names)}
    except RuntimeError as error:
        log(f"external PR batch failed, retrying one repository at a time: {error}")
    pages = {}
    for name in names:
        try:
            single = github.graphql(build_external_merge_query([name], since, cursors=cursors))
            pages[name] = (single.get("data") or {}).get("external0")
        except RuntimeError as single_error:
            log(f"skipping external PR activity for {name}: {single_error}")
            pages[name] = None
    return pages


def fetch_external_merge_stats(
    github: GitHub, repositories: list[str], since: dt.datetime, lands_elsewhere: Iterable[str] = ()
) -> tuple[dict[str, dict[str, Any]], float, float, int]:
    """Fetch activity only for repositories that survived the issue scan.

    The first page tells how many pull requests the window holds. Up to OUTSIDE_PR_PAGES * 100 the
    rest is read too, page after page, so the figures cover the whole window. Busier projects keep
    their first page and are marked capped, and so is a project whose later page failed.
    """
    started = time.perf_counter()
    api_seconds = 0.0
    batches = 0
    searches: dict[str, dict[str, Any] | None] = {}
    cursors: dict[str, str] = {}
    pending = list(repositories)
    for page_number in range(1, OUTSIDE_PR_PAGES + 1):
        following: list[str] = []
        for batch in chunked(pending, OUTSIDE_PR_BATCH):
            batches += 1
            request_started = time.perf_counter()
            pages = _outside_pr_pages(github, batch, since.date(), cursors if page_number > 1 else None)
            api_seconds += time.perf_counter() - request_started
            for name in batch:
                page = pages.get(name)
                if page_number == 1:
                    # A failed search is unknown, not "no outside PRs", so it stays None instead of zeros.
                    searches[name] = page and {**page, "nodes": list(page.get("nodes") or [])}
                    if not page:
                        continue
                elif page:
                    seen = {pull.get("number") for pull in searches[name]["nodes"] if pull}
                    searches[name]["nodes"] += [
                        pull for pull in page.get("nodes") or [] if pull and pull.get("number") not in seen
                    ]
                    searches[name]["pageInfo"] = page.get("pageInfo") or {}
                else:
                    # The rest of the window is unread: leave hasNextPage as the page before set it.
                    continue
                info = page.get("pageInfo") or {}
                count = page.get("issueCount")
                fits = isinstance(count, int) and count <= OUTSIDE_PR_PAGES * 100
                if info.get("hasNextPage") and info.get("endCursor") and fits:
                    cursors[name] = info["endCursor"]
                    following.append(name)
        pending = following
        if not pending:
            break
    listed = {name.strip().lower() for name in lands_elsewhere}
    stats = {
        name: external_merge_stats(search, since, lands_elsewhere=name.lower() in listed)
        if search is not None
        else None
        for name, search in searches.items()
    }
    for name, figures in stats.items():
        if figures and figures.get("lands_elsewhere") is True and merges_with_the_button(figures):
            warn(
                f"{name} is on the lands_elsewhere list, but merged {figures['merged_in_window']} of "
                f"{figures['created_in_window']} outside pull requests with GitHub's button. Check whether it still "
                "belongs there (scripts/config.toml)."
            )
    return stats, time.perf_counter() - started, api_seconds, batches


# A listed project that merges this share of its outside pull requests with the button needs a fresh look.
# Some on the list always merged a few, up to one in fifteen, and a warning at every refresh would be noise.
BUTTON_SHARE = 0.2


def merges_with_the_button(stats: Mapping[str, Any]) -> bool:
    """True when a project on the ``lands_elsewhere`` list may not belong there anymore."""
    merged = stats.get("merged_in_window") or 0
    return merged > 0 and merged >= BUTTON_SHARE * (stats.get("created_in_window") or 0)


# Stalled external PRs (#1085): open PRs from outside contributors that fix an open issue, wait for their
# author and have not been updated for two months. Radar only points people at the existing PR so they can
# ask the author first (see guide/09-keep-going.md). Author logins are never written to adopt.json.
ADOPT_BATCH_SIZE = 6
ADOPT_STALE_DAYS = 60
ADOPT_MAX_AGE_DAYS = 365
ADOPT_MIN_MERGE_RATE = 0.3
# What GitHub charges for one full batch: 6 searches of up to 100 PRs, each PR with its labels and linked
# issues. 151 batches cost 1,850 points when the scan was first measured (#1110).
ADOPT_BATCH_POINTS = 12
# The scan runs right after the issue refresh, on what that left of the same hourly GraphQL budget. If
# too little is left, or the budget runs out on the way, the scan waits for the reset. This is how long it
# may wait in total; when the reset is further away, the next refresh scans.
ADOPT_MAX_WAIT_SECONDS = 15 * 60
# A scan that reached fewer of the eligible repositories than this share is not written: the list would
# look complete, and it stays for a week.
ADOPT_MIN_COVERAGE = 0.9
# A scan that finds far fewer eligible repositories than the last one is not written either: after an issue
# refresh that lost its merge rates to the API limit, only a part of them has one, and the coverage above is
# measured against that part. From 10 to 31 December 2026 the number moved between 546 and 1,258 and never
# fell below 70% of the refresh before. The same share as [safety] min_ratio in config.toml; --force skips the check.
ADOPT_MIN_ELIGIBLE = 0.6
# The list is only for PRs that wait for their author, so after the searches the scan asks who acted last on
# each PR that passed adopt_entry(), and then how big the listed ones are and whether they merge. The searches
# return several times more PRs, and GitHub works these things out one PR at a time: asked for there, they made
# each batch around twenty times slower. One request for 15 PRs costs 1 point and takes about 3 seconds. 25 in
# one request came close to GitHub's limit of 10 seconds, and some got no answer.
ADOPT_DETAIL_BATCH = 15
# PRs to ask about, per eligible repository, for the estimate before the scan starts. The first full scan
# had 1.6, and about one in six of those was listed.
ADOPT_DETAILS_PER_REPOSITORY = 2
# Why a listed PR waits for its author, as adopt.json spells it: a reviewer's request for changes stands,
# someone from the project commented or reviewed last, or the project's own label says so.
ADOPT_WAITING = ("changes_requested", "project_replied", "label")
# Why a PR that passed adopt_entry() is not listed, as adopt.json counts it (see adopt_standing()).
ADOPT_LEFT_OUT = ("no_answer", "author_last", "approved", "unclear")


class GraphQLRateLimited(RuntimeError):
    """GitHub answered that the hourly GraphQL budget is used up."""


class ScanPatience:
    """How long one scan may still wait for GitHub's rate limit, counted over the whole scan."""

    def __init__(self, seconds: float) -> None:
        self.left = float(seconds)

    def wait(self, seconds: float) -> bool:
        """Sleep that long and return True, or return False at once when it is more than what is left."""
        if seconds > self.left:
            return False
        if seconds > 0:
            time.sleep(seconds)
            self.left -= seconds
        return True


# Phrases in a normalized label that mean a PR should not be adopted. They match whole words, so
# "status/blocked" and "on-hold" count but "unblocked" doesn't. Apostrophes are dropped first, so
# GitHub's common "won't fix" and "don't merge" spellings match too.
BLOCKING_LABEL_PHRASES = (
    *("on hold", "blocked", "wontfix", "wont fix", "do not merge", "dont merge", "dnm"),
    # The project doesn't want it, or has another one. Radar leaves out issues with these labels too.
    *("invalid", "not planned", "duplicate"),
)
_LABEL_SEPARATORS = re.compile(r"[-_/:]")


def normalize_adopt_label(name: str) -> str:
    """Lowercase a label, drop apostrophes, turn -, _, / and : into spaces, collapse whitespace."""
    text = name.lower().replace("'", "").replace("\u2019", "")
    return " ".join(_LABEL_SEPARATORS.sub(" ", text).split())


# The same for labels that say whose turn it is. "S-waiting-on-author" reads as "s waiting on author".
# A label about a rebase or a merge conflict is in neither list: bots set those, nobody asked anything.
_WAITING = ("waiting on", "waiting for", "awaiting", "pending")
AUTHOR_LABEL_PHRASES = (
    *(f"{wait} {what}" for wait in _WAITING for what in ("author", "contributor", "changes", "response")),
    "author action",
    "needs author",
    "needs changes",
    "needs work",
    "needs rework",
    "needs revision",
    "changes requested",
    "requested changes",
)
PROJECT_LABEL_PHRASES = (
    *(f"{wait} {what}" for wait in _WAITING for what in ("review", "reviewer", "reviewers", "community reviews")),
    *(f"{wait} {what}" for wait in _WAITING for what in ("maintainer", "maintainers", "team", "decision", "concerns")),
    "waiting review",
    "needs review",
    "needs decision",
    "ready for review",
    "code review",
    "review needed",
    "review requested",
    "review wanted",
    "ready to merge",
    "ready for merge",
)


def _label_says(name: str, phrases: Iterable[str]) -> bool:
    padded = f" {normalize_adopt_label(name)} "
    return any(f" {phrase} " in padded for phrase in phrases)


def is_blocking_adopt_label(name: str) -> bool:
    return _label_says(name, BLOCKING_LABEL_PHRASES)


def adopt_eligible_repositories(repositories: Mapping[str, Any]) -> list[str]:
    """Repositories with a known outside-PR merge rate of at least ADOPT_MIN_MERGE_RATE."""
    eligible = []
    for name, repo in repositories.items():
        stats = repo.get("external_prs") if isinstance(repo, Mapping) else None
        stats = stats if isinstance(stats, Mapping) else {}
        rate = stats.get("merge_rate")
        if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate >= ADOPT_MIN_MERGE_RATE:
            eligible.append(name)
    return sorted(eligible)


def adopt_entry(pull: Mapping[str, Any] | None, repo: str, now: dt.datetime) -> dict[str, Any] | None:
    """Return the adopt.json entry for one PR when every stalled-PR rule holds, else None."""
    if not pull or pull.get("state") != "OPEN":
        return None
    if pull.get("authorAssociation") in TEAM_AUTHOR_ASSOCIATIONS:
        return None
    author = pull.get("author")
    if not isinstance(author, Mapping) or author.get("__typename") != "User":
        return None
    if is_automated_login(author.get("login") or ""):
        return None
    issues = [node.get("url") for node in _nodes(pull.get("closingIssuesReferences")) if node.get("state") == "OPEN"]
    if not issues:
        return None
    label_nodes = (pull.get("labels") or {}).get("nodes") or []
    if any(is_blocking_adopt_label(str(node.get("name") or "")) for node in label_nodes if isinstance(node, Mapping)):
        return None
    number = pull.get("number")
    if not isinstance(number, int) or isinstance(number, bool):
        return None
    updated_raw = pull.get("updatedAt")
    created_raw = pull.get("createdAt")
    if not isinstance(updated_raw, str) or not isinstance(created_raw, str):
        return None
    try:
        updated_at = iso_to_datetime(updated_raw)
        created_at = iso_to_datetime(created_raw)
    except ValueError:
        return None
    if updated_at >= now - dt.timedelta(days=ADOPT_STALE_DAYS):
        return None
    if created_at < now - dt.timedelta(days=ADOPT_MAX_AGE_DAYS):
        return None
    return {
        "repo": repo,
        "number": number,
        "title": pull.get("title") or "",
        "url": pull.get("url") or "",
        "updated": updated_raw[:10],
        "linked_issue_url": issues[0],
        "draft": pull.get("isDraft") is True,
        # Every open issue it would close. Only for same_issue_numbers(); adopt() takes it out again.
        "issues": issues,
    }


def _line_count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


# Accounts of services that GitHub calls a User and is_automated_login() can't tell by their name.
ADOPT_SERVICE_ACCOUNTS = {"claassistant", "codecov-commenter", "coveralls", "moosebuild"}


def _adopt_time(value: Any) -> dt.datetime | None:
    try:
        return iso_to_datetime(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _nodes(connection: Any) -> list[Mapping[str, Any]]:
    """The nodes of a GraphQL connection that are there; GitHub sends null for the ones it couldn't read."""
    nodes = connection.get("nodes") if isinstance(connection, Mapping) else None
    return [node for node in nodes if isinstance(node, Mapping)] if isinstance(nodes, list) else []


def _adopt_acts(pull: Mapping[str, Any], author: str) -> list[tuple[dt.datetime, str, str]]:
    """What people did on a PR, as (when, who, what). Bots are left out.

    ``who`` is "author", "project" or "outside", and ``what`` is "said", "asked" (a review that requests
    changes), "approved" or "pushed". "project" is an owner, member or collaborator. A maintainer whose
    membership is private looks like anyone else there, but GitHub says for each review whether its author
    can push, so a review by someone who can is the project's too.
    """
    acts = []
    for node in _nodes(pull.get("commits")):
        commit = node.get("commit") or {}
        user = ((commit.get("author") or {}).get("user") or {}).get("login")
        who = "author" if user in (None, author) else "outside"
        # A commit can be days older than its push. The first check run on it starts with the push.
        times = [commit.get("committedDate"), *(suite.get("createdAt") for suite in _nodes(commit.get("checkSuites")))]
        acts += [(when, who, "pushed") for when in map(_adopt_time, times) if when]
    for item in [*_nodes(pull.get("timelineItems")), *_nodes(pull.get("reviews"))]:
        when = _adopt_time(item.get("submittedAt") or item.get("createdAt"))
        actor = item.get("author") or item.get("actor") or {}
        login = actor.get("login") or ""
        if when is None or item.get("__typename") == "LabeledEvent":
            continue
        if login == author:
            acts.append((when, "author", "said"))
        elif actor.get("__typename") == "Bot" or is_automated_login(login) or login.lower() in ADOPT_SERVICE_ACCOUNTS:
            continue
        elif item.get("__typename") == "HeadRefForcePushedEvent":
            acts.append((when, "outside", "pushed"))
        elif "authorAssociation" in item:
            team = item["authorAssociation"] in TEAM_AUTHOR_ASSOCIATIONS
            who = "project" if team or item.get("authorCanPushToRepository") is True else "outside"
            what = {"CHANGES_REQUESTED": "asked", "APPROVED": "approved"}.get(item.get("state") or "", "said")
            acts.append((when, who, what))
    return acts


def _adopt_known_since(pull: Mapping[str, Any]) -> dt.datetime:
    """From when on an answer holds everything that happened: what GitHub cut off is older than this."""
    since = dt.datetime.min.replace(tzinfo=dt.UTC)
    for name in ("timelineItems", "reviews"):
        connection = pull.get(name) or {}
        if (connection.get("pageInfo") or {}).get("hasPreviousPage") is False:
            continue
        times = [_adopt_time(item.get("submittedAt") or item.get("createdAt")) for item in _nodes(connection)]
        since = max(since, min((when for when in times if when), default=dt.datetime.max.replace(tzinfo=dt.UTC)))
    return since


def adopt_standing(pull: Mapping[str, Any] | None) -> str:
    """Whose turn it is on a stalled PR, from one build_adopt_turn_query answer.

    Returns one of ADOPT_WAITING when it waits for its author, else one of ADOPT_LEFT_OUT. It waits for the
    author when the project asked for changes or spoke last and the author has not commented, reviewed or
    pushed since, or when the project's own label says so and was set after the author's last act.

    Every case of doubt is "unclear" and stays off the list: a visitor who asks the author of a PR that waits
    for the project gets nobody further. So nobody but the project speaks for it. When somebody else had the
    last word after a plain comment, that may have been a maintainer with a private membership.
    """
    pull = pull if isinstance(pull, Mapping) else {}
    author = (pull.get("author") or {}).get("login")
    if not author:
        return "unclear"
    if pull.get("reviewDecision") == "APPROVED":
        return "approved"
    acts = _adopt_acts(pull, author)
    if not any(what == "pushed" for _when, _who, what in acts):
        return "unclear"  # Every PR has a commit, so GitHub left something out of this answer.
    never = dt.datetime.min.replace(tzinfo=dt.UTC)

    def last(who: str, *what: str) -> dt.datetime:
        return max((when for when, by, did in acts if by == who and (not what or did in what)), default=never)

    # When each of today's labels was last set. One without an event was set before all that GitHub sent.
    labeled = {node["name"]: never for node in _nodes(pull.get("labels")) if isinstance(node.get("name"), str)}
    for item in _nodes(pull.get("timelineItems")):
        name = (item.get("label") or {}).get("name")
        if item.get("__typename") == "LabeledEvent" and name in labeled:
            labeled[name] = max(labeled[name], _adopt_time(item.get("createdAt")) or never)
    project_label = [labeled[name] for name in labeled if _label_says(name, PROJECT_LABEL_PHRASES)]
    author_label = [labeled[name] for name in labeled if _label_says(name, AUTHOR_LABEL_PHRASES)]
    # A label that says it's the author's turn counts like a word from the project, unless another one disagrees.
    by_label = max(author_label, default=never) if not project_label else never

    acted, spoke, asked = last("author"), last("project"), last("project", "asked")
    word, outside, known_since = max(spoke, by_label), last("outside"), _adopt_known_since(pull)
    if word == never:
        if outside == never:
            return "no_answer" if known_since == never else "unclear"
        return "author_last" if acted > outside else "unclear"
    if acted >= word:
        return "author_last"
    if last("project", "approved") > max(acted, asked, by_label):
        return "approved"
    if word < known_since:
        return "unclear"
    if asked > acted:
        # A "needs review" label from before the request is a leftover. One set after it says the opposite.
        return "unclear" if max(project_label, default=never) > asked else "changes_requested"
    if by_label > acted:
        return "label"
    if project_label or outside > spoke:
        return "unclear"
    return "changes_requested" if pull.get("reviewDecision") == "CHANGES_REQUESTED" else "project_replied"


def _adopt_diff(pull: Mapping[str, Any] | None) -> dict[str, Any]:
    """Size and merge conflicts of a listed PR, from one build_adopt_diff_query answer. None is unknown."""
    pull = pull or {}
    return {
        "conflicts": {"CONFLICTING": True, "MERGEABLE": False}.get(str(pull.get("mergeable"))),
        "additions": _line_count(pull.get("additions")),
        "deletions": _line_count(pull.get("deletions")),
    }


def _ask_about_pulls(
    github: GitHub,
    entries: list[dict[str, Any]],
    build_query: Callable[[list[tuple[str, int]]], str],
    patience: ScanPatience | None = None,
) -> tuple[list[Mapping[str, Any] | None], int, float]:
    """One ``pullRequest`` answer per entry, or None where GitHub gave none: (answers, requests, points).

    Raises GraphQLRateLimited when the limit is reached and can't be waited out.
    """
    answers: list[Mapping[str, Any] | None] = []
    requests = 0
    points = 0.0
    for batch in chunked(entries, ADOPT_DETAIL_BATCH):
        requests += 1
        query = build_query([(entry["repo"], entry["number"]) for entry in batch])
        response, _seconds, error = _adopt_graphql(github, query, patience)
        if isinstance(error, GraphQLRateLimited):
            raise GraphQLRateLimited(f"after asking about {len(answers)} of {len(entries)} pull requests")
        if response is None:
            log(f"adopt: no answer about {len(batch)} pull requests: {error}")
        points += _adopt_response_cost(response)
        data = (response or {}).get("data")
        for index in range(len(batch)):
            repository = data.get(f"pr{index}") if isinstance(data, Mapping) else None
            pull = repository.get("pullRequest") if isinstance(repository, Mapping) else None
            answers.append(pull if isinstance(pull, Mapping) else None)
    return answers, requests, points


def _says_who_acted(answer: Mapping[str, Any] | None) -> bool:
    """False for no answer about a PR and for half of one. When a part of a query fails, GitHub sends the rest
    with null in its place, and without one of these lists nobody can tell who acted last."""
    lists = [(answer or {}).get(name) for name in ("commits", "reviews", "timelineItems")]
    return all(isinstance(part, Mapping) and isinstance(part.get("nodes"), list) for part in lists)


def same_issue_numbers(entries: list[dict[str, Any]]) -> dict[tuple[str, int], list[int]]:
    """For each PR, the other PRs of its project in this scan that would close one of the same open issues."""
    by_issue: dict[tuple[str, str], list[int]] = {}
    for entry in entries:
        for url in entry["issues"]:
            by_issue.setdefault((entry["repo"], url), []).append(entry["number"])
    return {
        (entry["repo"], entry["number"]): sorted(
            {number for url in entry["issues"] for number in by_issue[entry["repo"], url]} - {entry["number"]}
        )
        for entry in entries
    }


def adopt_entries(search: Mapping[str, Any] | None, repo: str, now: dt.datetime) -> list[dict[str, Any]]:
    entries = []
    for pull in (search or {}).get("nodes") or []:
        entry = adopt_entry(pull, repo, now)
        if entry is not None:
            entries.append(entry)
    return entries


def _adopt_graphql(
    github: GitHub, query: str, patience: ScanPatience | None = None
) -> tuple[dict[str, Any] | None, float, RuntimeError | None]:
    """One request of the adopt scan: (answer, seconds, error).

    When GitHub answers that the GraphQL budget is used up, this waits for the reset and asks again, as
    long as ``patience`` allows. Otherwise the error is GraphQLRateLimited.
    """
    started = time.perf_counter()
    while True:
        try:
            response = github.graphql(query)
        except RuntimeError as error:
            return None, time.perf_counter() - started, error
        if not rate_limited(response):
            return response, time.perf_counter() - started, None
        if patience is None or not wait_for_graphql_reset(github, patience):
            return None, time.perf_counter() - started, GraphQLRateLimited("GraphQL rate limit reached")


def _adopt_response_cost(response: Mapping[str, Any] | None) -> float:
    data = (response or {}).get("data")
    if not isinstance(data, Mapping):
        return 0
    rate = data.get("rateLimit")
    if not isinstance(rate, Mapping):
        return 0
    cost = rate.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return 0
    return cost


def fetch_adopt_pull_requests(
    github: GitHub,
    repositories: list[str],
    now: dt.datetime,
    patience: ScanPatience | None = None,
) -> tuple[list[dict[str, Any]], float, float, int, float, int]:
    """Scan eligible repositories in batches and return (entries, elapsed, api, batches, points, ok).

    Raises GraphQLRateLimited when GitHub says the budget is used up and the reset can't be waited for
    (see ``_adopt_graphql``). Asking again one repository at a time would only send hundreds more requests
    into the limit, and a list cut off there must not be written as if it were whole.
    """

    def stop_if_limited(error: RuntimeError | None, done: int) -> None:
        if isinstance(error, GraphQLRateLimited):
            raise GraphQLRateLimited(f"after {done} of {len(repositories)} repositories")

    started = time.perf_counter()
    api_seconds = 0.0
    batches = 0
    points = 0.0
    successful = 0
    # Search dates are whole days, and updated:<D leaves out everything updated on day D. Ask for
    # one more day so PRs updated earlier on the cutoff day are fetched; adopt_entry() then drops
    # any that are less than ADOPT_STALE_DAYS old.
    updated_before = (now - dt.timedelta(days=ADOPT_STALE_DAYS)).date() + dt.timedelta(days=1)
    created_since = (now - dt.timedelta(days=ADOPT_MAX_AGE_DAYS)).date()
    entries_by_repo: dict[str, list[dict[str, Any]]] = {}
    for batch in chunked(repositories, ADOPT_BATCH_SIZE):
        batches += 1
        response, seconds, error = _adopt_graphql(
            github, build_adopt_query(batch, updated_before, created_since), patience
        )
        api_seconds += seconds
        stop_if_limited(error, successful)
        searches: dict[str, Mapping[str, Any]] = {}
        if response is not None:
            points += _adopt_response_cost(response)
            data = response.get("data") or {}
            for index, name in enumerate(batch):
                search = data.get(f"adopt{index}") if isinstance(data, Mapping) else None
                if isinstance(search, Mapping):
                    searches[name] = search
                    successful += 1
        failed_batch = response is None or len(searches) < len(batch)
        if failed_batch:
            reason = error or "missing search result"
            log(f"adopt batch failed, retrying one repository at a time: {reason}")
            for name in batch:
                if name in searches:
                    continue
                single, seconds, single_error = _adopt_graphql(
                    github, build_adopt_query([name], updated_before, created_since), patience
                )
                api_seconds += seconds
                stop_if_limited(single_error, successful)
                if single is None:
                    log(f"skipping adopt scan for {name}: {single_error}")
                    continue
                points += _adopt_response_cost(single)
                search = (single.get("data") or {}).get("adopt0")
                if not isinstance(search, Mapping):
                    log(f"skipping adopt scan for {name}: missing search result")
                    continue
                searches[name] = search
                successful += 1
        for name in batch:
            search = searches.get(name)
            if search is None:
                continue
            page = search
            while True:
                entries_by_repo.setdefault(name, []).extend(adopt_entries(page, name, now))
                page_info = page.get("pageInfo") or {}
                cursor = page_info.get("endCursor")
                if not page_info.get("hasNextPage") or not cursor:
                    break
                next_response, seconds, next_error = _adopt_graphql(
                    github,
                    build_adopt_query([name], updated_before, created_since, cursors={name: cursor}),
                    patience,
                )
                api_seconds += seconds
                stop_if_limited(next_error, successful)
                if next_response is None:
                    log(f"skipping remaining adopt pages for {name}: {next_error}")
                    break
                points += _adopt_response_cost(next_response)
                next_search = (next_response.get("data") or {}).get("adopt0")
                if not isinstance(next_search, Mapping):
                    break
                page = next_search
    entries = [entry for name in sorted(entries_by_repo) for entry in entries_by_repo[name]]
    entries.sort(key=lambda entry: (entry["repo"], entry["number"]))
    return entries, time.perf_counter() - started, api_seconds, batches, points, successful


def graphql_budget(github: GitHub) -> tuple[float, dt.datetime, float] | None:
    """Points left of the hourly GraphQL limit, when it resets and how big it is. None when GitHub doesn't say."""
    try:
        resource = github.rate_limit()["resources"]["graphql"]
        reset_at = dt.datetime.fromtimestamp(float(resource["reset"]), dt.UTC)
        return float(resource["remaining"]), reset_at, float(resource["limit"])
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError, OSError, RuntimeError):
        return None


def wait_for_graphql_budget(github: GitHub, needed: float, patience: ScanPatience) -> bool:
    """True when a scan that costs ``needed`` points can start now.

    The issue refresh has just spent most of the hour's GraphQL budget on the same token. If what is left
    isn't enough, this waits for the reset when ``patience`` allows, and returns False when it is further
    off. Unknown (GitHub didn't say) counts as enough: the scan waits or stops by itself if the limit is
    reached after all.
    """
    budget = graphql_budget(github)
    if budget is None:
        return True
    remaining, reset_at, limit = budget
    if remaining >= needed:
        return True
    if limit < needed:
        # The built-in Actions token gets 1,000 points an hour: no reset makes the scan fit.
        log(f"adopt: the scan needs about {needed:g} GraphQL points and this token gets {limit:g} an hour")
        return False
    wait = (reset_at - now_utc()).total_seconds() + 5
    if wait > patience.left:
        log(
            f"adopt: {remaining:g} GraphQL points left, the scan needs about {needed:g}, and the limit "
            f"resets in {wait / 60:.0f} minutes"
        )
        return False
    if wait > 0:
        log(f"adopt: {remaining:g} GraphQL points left, the scan needs about {needed:g}; waiting {wait:.0f}s")
    return patience.wait(wait)


def wait_for_graphql_reset(github: GitHub, patience: ScanPatience) -> bool:
    """GitHub just answered that the GraphQL budget is used up: wait for the reset that answer named.

    GitHub keeps more than one count of the budget, and /rate_limit can show one that still has points
    while the one that answered is empty, so only the answer's own reset time will do. False when it named
    none, or when the reset is further away than the scan may still wait.
    """
    reset = getattr(github, "rate_limit_reset", None)
    if isinstance(reset, bool) or not isinstance(reset, (int, float)) or not math.isfinite(reset):
        return False
    # A reset that has passed while the limit still holds is a secondary limit. Give that a minute.
    wait = max(reset - now_utc().timestamp() + 5, 60.0)
    if wait > patience.left:
        log(
            f"adopt: the GraphQL rate limit is used up and resets in {wait / 60:.0f} minutes, "
            "longer than the scan may still wait"
        )
        return False
    log(f"adopt: the GraphQL rate limit is used up; waiting {wait:.0f}s for the reset")
    return patience.wait(wait)


def _repo_language(repositories: Mapping[str, Any], repo: str) -> str | None:
    """A listed project's language, or None when the project isn't listed or has none."""
    info = repositories.get(repo)
    language = info.get("language") if isinstance(info, Mapping) else None
    return language.strip() if isinstance(language, str) and language.strip() else None


def adopt(
    github: GitHub,
    *,
    now: dt.datetime | None = None,
    issues_path: Path = ISSUES_PATH,
    adopt_path: Path = ADOPT_PATH,
    force: bool = False,
) -> dict[str, Any] | None:
    """Find stalled external PRs that fix an open issue and wait for their author, and write data/adopt.json.

    Returns None, and leaves the existing file alone, when the list would not be whole: too few repositories
    were eligible, the GraphQL budget ran out, too many requests failed or got half an answer, or the searches
    found nothing at all. ``force`` writes the list even if far fewer repositories were eligible than last time.
    """

    def keep(reason: str) -> None:
        log(f"adopt: {reason}; keeping the existing data/adopt.json, the next refresh scans again")

    current = now or now_utc()
    payload = read_json(issues_path, {}) or {}
    repositories = payload.get("repositories") if isinstance(payload, Mapping) else None
    repositories = repositories if isinstance(repositories, Mapping) else {}
    eligible = adopt_eligible_repositories(repositories)
    before = last_eligible_count(adopt_path)
    if not eligible:
        # Never true of a whole issue refresh, and "checked, found none" would be wrong on the page.
        return keep("no repository has a known merge rate to go by")
    if before and len(eligible) < before * ADOPT_MIN_ELIGIBLE and not force:
        return keep(f"only {len(eligible)} repositories are eligible, {before} were at the last scan")
    # A tenth on top for repositories with more than one page of stalled PRs, then the details at 1 point a batch.
    searches = -(-len(eligible) // ADOPT_BATCH_SIZE) * ADOPT_BATCH_POINTS * 1.1
    needed = searches + math.ceil(len(eligible) * ADOPT_DETAILS_PER_REPOSITORY / ADOPT_DETAIL_BATCH)
    patience = ScanPatience(ADOPT_MAX_WAIT_SECONDS)
    if not wait_for_graphql_budget(github, needed, patience):
        return keep("not enough of the GraphQL budget is left")
    try:
        found, elapsed, api_seconds, batches, points, successful = fetch_adopt_pull_requests(
            github, eligible, current, patience
        )
        if successful < len(eligible) * ADOPT_MIN_COVERAGE:
            return keep(f"only {successful} of {len(eligible)} repositories could be scanned")
        if not found:
            # Never true of hundreds of projects, and "checked, found none" would be wrong on the page.
            return keep(f"the searches in {successful} repositories found no quiet pull request at all")
        started = time.perf_counter()
        answers, requests, detail_points = _ask_about_pulls(github, found, build_adopt_turn_query, patience)
        answers = [answer if _says_who_acted(answer) else None for answer in answers]
        answered = sum(answer is not None for answer in answers)
        if answered < len(found) * ADOPT_MIN_COVERAGE:
            return keep(f"GitHub answered about only {answered} of {len(found)} pull requests")
        entries, left_out = adopt_waiting_entries(found, answers, repositories)
        # GitHub starts working out whether a PR merges when somebody asks, and says "unknown" until it has.
        # So the ones it didn't know are asked about once more.
        for _round in range(2):
            unknown = [entry for entry in entries if entry["conflicts"] is None]
            diffs, more_requests, more_points = _ask_about_pulls(github, unknown, build_adopt_diff_query, patience)
            requests += more_requests
            detail_points += more_points
            for entry, diff in zip(unknown, diffs, strict=True):
                if diff is not None:
                    entry.update(_adopt_diff(diff))
    except GraphQLRateLimited as error:
        return keep(f"the GraphQL rate limit ran out {error}")
    log(
        f"adopt: who acted last on {answered} of {len(found)} pull requests and the size of {len(entries)}, "
        f"{requests} requests, {detail_points:g} GraphQL points, {time.perf_counter() - started:.1f}s"
    )
    result = {
        "generated_at": current.astimezone(dt.UTC).isoformat(timespec="seconds"),
        "eligible_projects": len(eligible),
        "left_out": left_out,
        "pull_requests": entries,
    }
    write_json(adopt_path, result)
    log(
        f"adopt: {len(eligible)} eligible repositories, {batches} batches, {points:g} GraphQL points, "
        f"api {api_seconds:.1f}s, elapsed {elapsed:.1f}s, {len(entries)} entries written, left out: "
        + ", ".join(f"{count} {reason}" for reason, count in left_out.items())
    )
    return result


def last_eligible_count(adopt_path: Path) -> int:
    """How many repositories the last written scan covered, or 0 when there is no scan that says."""
    try:
        last = read_json(adopt_path, {})
    except (OSError, ValueError):
        return 0
    return _line_count(last.get("eligible_projects")) or 0 if isinstance(last, Mapping) else 0


def adopt_waiting_entries(
    found: list[dict[str, Any]], answers: list[Mapping[str, Any] | None], repositories: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The PRs that wait for their author, as adopt.json lists them, and how many were left out and why."""
    same_issue = same_issue_numbers(found)
    left_out = dict.fromkeys(ADOPT_LEFT_OUT, 0)
    entries = []
    for entry, answer in zip(found, answers, strict=True):
        standing = adopt_standing(answer)
        if standing in left_out:
            left_out[standing] += 1
            continue
        entries.append(
            {
                **{key: value for key, value in entry.items() if key != "issues"},
                "waiting": standing,
                **_adopt_diff(None),
                "same_issue": same_issue[entry["repo"], entry["number"]],
                # The page groups by language. Written down here, a PR keeps its group after its project
                # leaves the list.
                "language": _repo_language(repositories, entry["repo"]),
            }
        )
    return entries, left_out


# Welcomeness score (#985): points per part, documented in README "How the welcomeness score works"
# and guide/faq.md. Keep the three in step; the site reads these weights from the data files.
WELCOME_WEIGHTS = {"merge_rate": 40, "merge_speed": 20, "replies": 15, "recent_commit": 15, "contributing": 10}
# Merge speed earns full points at this median or faster, none at WELCOME_SLOW_DAYS or slower.
WELCOME_FAST_DAYS = 3
WELCOME_SLOW_DAYS = 30
WELCOME_COMMIT_DAYS = 30
# Outside authors with a merged pull request a score needs. One or two is a regular, not a pattern.
WELCOME_MIN_AUTHORS = 3


def _welcome_points(weight: int, fraction: float) -> int:
    """Points for one part, rounded half up (Python's round() would make 7.5 into 8 but 2.5 into 2)."""
    return int(weight * min(max(fraction, 0.0), 1.0) + 0.5)


def welcome_gap(repo: dict[str, Any]) -> str | None:
    """Why a project has no welcomeness score, or None when it can have one.

    "no_data": the outside-PR search failed. "pending": the numbers were counted under rules that are
    not in SCORED_PR_RULES (data from an older refresh), so they may still include bots and maintainers,
    or none of 10 or more got merged and nobody counted how many people tried. Radar counts them again. "team":
    only the project's own team can open pull requests, so there are none from outside to measure.
    "lands_elsewhere": the project closes pull requests without GitHub's merge button, so what it merges
    can't be seen. "capped": the window holds more pull requests than Radar read, so a merge rate would
    be a guess. "few": under STATS_MIN_EXTERNAL_PRS
    outside PRs. "none_merged": none of them got merged, and a project that merges no outside PRs
    isn't welcoming, whatever else it does. "few_authors": every merged one came from fewer than
    WELCOME_MIN_AUTHORS people, which shows a regular without write access, not a welcome for
    newcomers. A missing score never means a low score.
    """
    stats = repo.get("external_prs")
    if not stats:
        return "no_data"
    if stats.get("rules") not in SCORED_PR_RULES:
        return "pending"
    if repo.get("pr_access") == "team":
        return "team"
    if stats.get("lands_elsewhere"):
        return "lands_elsewhere"
    if stats.get("capped"):
        return "capped"
    if (stats.get("created_in_window") or 0) < STATS_MIN_EXTERNAL_PRS:
        return "few"
    if not stats.get("merged_in_window"):
        return "none_merged" if "outside_openers" in stats else "pending"
    authors = stats.get("outside_authors")
    if isinstance(authors, int) and authors < WELCOME_MIN_AUTHORS:
        return "few_authors"
    return None


def welcomeness(repo: dict[str, Any], issues: list[dict[str, Any]], today: dt.date) -> dict[str, Any] | None:
    """How likely a project is to review and merge a newcomer's PR, as 0-100 points from five parts.

    ``issues`` are the project's listed issues; ``today`` is the date the data was collected.
    Returns None when welcome_gap() finds a reason the numbers can't carry a score.

    Merge speed is scaled by the merge rate: the median only describes the PRs that did get merged,
    so a project that merged 1 of 30 outside PRs within a day would otherwise earn every speed point.
    """
    if welcome_gap(repo):
        return None
    stats = repo["external_prs"]
    hours = stats.get("median_time_to_merge_hours")
    speed = 0.0
    if isinstance(hours, (int, float)):
        speed = (WELCOME_SLOW_DAYS - hours / 24) / (WELCOME_SLOW_DAYS - WELCOME_FAST_DAYS)
    replied = sum(1 for issue in issues if issue.get("maintainer_replied")) / len(issues) if issues else 0.0
    # The default branch's last commit, not pushedAt: a push to any branch (a bot's update branch on
    # a dormant project, say) would count as activity.
    committed = repo.get("committed")
    recent = bool(committed) and (today - dt.date.fromisoformat(committed[:10])).days <= WELCOME_COMMIT_DAYS
    merge_rate = stats.get("merge_rate") or 0.0
    fractions = {
        "merge_rate": merge_rate,
        "merge_speed": min(max(speed, 0.0), 1.0) * merge_rate,
        "replies": replied,
        "recent_commit": 1.0 if recent else 0.0,
        # Any guide GitHub would show for the project, including its owner's default one.
        "contributing": 1.0 if repo.get("guide") or repo.get("contributing") else 0.0,
    }
    parts = {name: _welcome_points(weight, fractions[name]) for name, weight in WELCOME_WEIGHTS.items()}
    return {"score": sum(parts.values()), "parts": parts}


def add_welcome_scores(repositories: dict[str, Any], issues: list[dict[str, Any]], generated_at: str) -> None:
    """Set repo["welcome"] on every repository, from its own listed issues and the collection date."""
    today = iso_to_datetime(generated_at).date()
    per_repo: dict[str, list[dict[str, Any]]] = {}
    for issue in issues:
        per_repo.setdefault(issue["repo"], []).append(issue)
    for name, repo in repositories.items():
        repo["welcome"] = welcomeness(repo, per_repo.get(name, []), today)


def policy_needs_refresh(policy: dict[str, Any] | None, refresh_before: dt.datetime) -> bool:
    """Treat missing or invalid cache timestamps as stale, not as fatal errors."""
    if not policy:
        return True
    # Scanned before Radar looked for guides beyond the fixed POLICY_FILES paths.
    if "guide" not in policy:
        return True
    scanned_at = policy.get("scanned_at")
    if not isinstance(scanned_at, str):
        return True
    try:
        scanned = iso_to_datetime(scanned_at)
    except ValueError:
        return True
    # A timestamp without timezone cannot safely be compared to a UTC cutoff.
    if scanned.tzinfo is None:
        return True
    return scanned < refresh_before


def fetch_policies(github: GitHub, repositories: list[str], policies: dict[str, Any]) -> tuple[float, float, int]:
    """Refresh policy files for displayed repositories whose cached scan is stale."""
    started = time.perf_counter()
    api_seconds = 0.0
    batches = 0
    for batch in chunked(repositories, 6):
        batches += 1
        request_started = time.perf_counter()
        try:
            response = github.graphql(build_policy_query(batch))
        except RuntimeError as error:
            log(f"policy batch failed, retrying one repository at a time: {error}")
            response = {"data": {}}
            for index, name in enumerate(batch):
                try:
                    single = github.graphql(build_policy_query([name]))
                    response["data"][f"r{index}"] = (single.get("data") or {}).get("r0")
                except RuntimeError as single_error:
                    log(f"skipping policy scan for {name}: {single_error}")
        api_seconds += time.perf_counter() - request_started
        data = response.get("data") or {}
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if not repo:
                continue
            texts = {path: (repo.get(f"p{i}") or {}).get("text") or "" for i, path in enumerate(POLICY_FILES)}
            policy = detect_policy(texts)
            policies[name] = {
                **policy,
                "guide": find_guide(repo, policy["files"]),
                "scanned_at": now_utc().isoformat(timespec="seconds"),
            }
    return time.perf_counter() - started, api_seconds, batches


RADAR_REPO_URL = "https://github.com/TanbirRamim/open-source-radar"
RADAR_RELEASES_URL = f"{RADAR_REPO_URL}/releases/latest"
# Star count of this repo, read from data/issues.json at render time and shown next to the
# "Star on GitHub" link on the static pages. None means a plain link without a number.
RADAR_STARS: int | None = None


def fetch_radar_stars(github: GitHub) -> int | None:
    """Star count of Radar itself, for the static star link. Best effort: None on any error."""
    try:
        count = github._request("GET", f"{API}/repos/TanbirRamim/open-source-radar").get("stargazers_count")
    except (RuntimeError, AttributeError) as error:
        log(f"could not read the Radar star count: {error}")
        return None
    # bool is an int subclass, so a stray `true` would otherwise render as "1 star".
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return None
    return count


def radar_star_link() -> str:
    """The quiet "Star on GitHub" link for static pages, with the build-time count when known."""
    count = f" ({format_stars(RADAR_STARS)})" if isinstance(RADAR_STARS, int) else ""
    label = f"Star Open Source Radar on GitHub{f', {RADAR_STARS} stars' if count else ''}"
    return (
        f'<a class="star-link" href="{RADAR_REPO_URL}" aria-label="{html.escape(label, quote=True)}">'
        f"Star on GitHub{count}</a>"
    )


def how_to_line(up: str) -> str:
    """The line under a beginner page's lede that says how to take one of the issues listed."""
    return f'      <p class="how-to">How to take one: <a href="{up}first-pr/">Your first PR, step by step</a></p>'


def radar_releases_link() -> str:
    """Release notes link for static pages, same text and i18n key as the home page footer."""
    return (
        f'<a href="{RADAR_RELEASES_URL}" data-i18n="footer.releases">'
        "What's new: release notes and contributor thanks</a>"
    )


def available_issues(
    repo: dict[str, Any],
    incomplete: set[int],
    updated_since: dt.datetime,
    claimed_since: dt.datetime,
) -> Iterable[tuple[dict[str, Any], dict[str, Any]]]:
    """Yield each available GraphQL node and the public fields both issue lists use."""
    # GitHub returns null nodes for hidden or deleted issues.
    for position, issue in enumerate((repo.get("issues") or {}).get("nodes") or []):
        if position in incomplete or not issue:
            continue
        if not issue_is_available(issue, updated_since, claimed_since):
            continue
        labels = [label["name"] for label in issue["labels"]["nodes"]]
        if not_a_task(issue["title"], labels, (issue.get("comments") or {}).get("totalCount") or 0):
            continue
        yield (
            issue,
            {
                "repo": repo["nameWithOwner"],
                "number": issue["number"],
                "title": issue["title"],
                "url": issue["url"],
                "labels": labels,
                "created": issue["createdAt"][:10],
                "updated": issue["updatedAt"][:10],
                "comments": issue["comments"]["totalCount"],
            },
        )


def collect_triage(github: GitHub, config: dict[str, Any], repositories: Iterable[str]) -> None:
    """Look for reproduction requests only in projects that made the current issue list."""
    labels = config["triage"]["labels"]
    wanted = {label.casefold() for label in labels}
    per_repo = config["triage"]["per_repo"]
    now = now_utc()
    updated_since = now - dt.timedelta(days=config["issues"]["updated_within_days"])
    claimed_since = now - dt.timedelta(days=config["issues"].get("claim_within_days", 21))
    names = sorted(repositories)
    issues = []
    answered = 0
    # With three matches per project, 30 projects still request half as many issues as a normal batch.
    for batch_index, batch in enumerate(chunked(names, 30)):
        data, incomplete = fetch_repo_batch(github, batch, labels, per_repo, batch_index)
        if not data:
            log("triage: rate limit reached, keeping the existing data/triage.json")
            return
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if not repo or repo["nameWithOwner"] != name or repo.get("isArchived"):
                continue
            answered += 1
            count = 0
            unread = incomplete.get(index, set())
            for _, item in available_issues(repo, unread, updated_since, claimed_since):
                if wanted.isdisjoint(label.casefold() for label in item["labels"]):
                    continue
                issues.append(item)
                count += 1
                if count == per_repo:
                    break
    if names and not answered:
        log("triage: no project answered, keeping the existing data/triage.json")
        return
    write_json(TRIAGE_PATH, {"generated_at": now.isoformat(timespec="seconds"), "issues": issues}, compact=True)
    log(f"triage: {len(issues)} requests from {answered} projects checked")


def look_up_named_pulls(
    github: GitHub, issues: Iterable[tuple[str, dict[str, Any]]], since: dt.datetime
) -> tuple[int, int]:
    """Fill ``issue["pulls"]`` of (repository, issue) pairs: what each number is that a "this is done"
    comment names, so says_done() can tell a merged pull request from a try that was closed. Returns how
    many numbers were looked up and how many requests that took."""
    named = [(name, issue, unknown_pull_numbers(issue, since)) for name, issue in issues]
    wanted = sorted({(name, number) for name, _, numbers in named for number in numbers})
    states = fetch_pull_states(github, wanted) if wanted else {}
    for name, issue, numbers in named:
        if numbers:
            issue["pulls"] = {
                **linked_pulls(issue),
                **{number: states[(name, number)] for number in numbers if (name, number) in states},
            }
    return len(wanted), len(list(chunked(wanted, LOOKUP_BATCH)))


def read_threads(
    github: GitHub,
    candidates: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]],
    updated_since: dt.datetime,
    claimed_since: dt.datetime,
) -> dict[str, Any]:
    """The thread pass: read deeper into the issues that passed the core scan, then judge them again.

    ``candidates`` maps a repository to its (GraphQL node, public fields) pairs and is changed in
    place. An issue with more comments than the core scan read gets its latest THREAD_COMMENTS, and
    every number a "this is done" comment names is looked up once, so the same pure rules can see a
    claim a later comment hid and tell a merged pull request from a try that was closed. An issue
    GitHub gives no answer for keeps what the core scan read.

    Returns what the pass did: threads asked for and answered, numbers looked up, issues left out by
    reason, requests and seconds.
    """
    started = time.perf_counter()
    wanted = [
        (name, issue["number"])
        for name, found in candidates.items()
        for issue, _ in found
        if ((issue.get("comments") or {}).get("totalCount") or 0)
        > len((issue.get("comments") or {}).get("nodes") or [])
    ]
    threads, _, requests = fetch_threads(github, wanted)
    for name, found in candidates.items():
        for issue, _ in found:
            deeper = threads.get((name, issue["number"]))
            if deeper:
                issue["comments"] = deeper
    lookups, lookup_requests = look_up_named_pulls(
        github, [(name, issue) for name, found in candidates.items() for issue, _ in found], updated_since
    )
    requests += lookup_requests
    left_out: dict[str, int] = {}
    for name in list(candidates):
        kept = []
        for issue, item in candidates[name]:
            reason = why_unavailable(issue, updated_since, claimed_since)
            # A beginner list promises something to start today, so a beginner issue on hold leaves it.
            # A help wanted one stays, marked: issue_row() sets "wait".
            if not reason and difficulty(item["labels"]) == "beginner" and told_to_wait(issue, updated_since):
                reason = "wait"
            if reason:
                left_out[reason] = left_out.get(reason, 0) + 1
            else:
                kept.append((issue, item))
        if kept:
            candidates[name] = kept
        else:
            del candidates[name]
    # Three or more linked pull requests were closed: ask which of them were for this issue. One that
    # somebody linked by hand (ConnectedEvent, with a "subject") was.
    tried = [
        (name, issue)
        for name, found in candidates.items()
        for issue, _ in found
        if len(closed_pulls(issue)) >= MANY_ATTEMPTS
    ]
    pulls = sorted({(name, number) for name, issue in tried for number in closed_pulls(issue)})
    closing = fetch_closing_issues(github, pulls) if pulls else {}
    requests += len(list(chunked(pulls, LOOKUP_BATCH)))
    for name, issue in tried:
        by_hand = {
            node["subject"].get("number") for node in issue["timelineItems"]["nodes"] if node and node.get("subject")
        }
        issue["attempts"] = {
            number
            for number in closed_pulls(issue)
            if number in by_hand or issue["number"] in closing.get((name, number), ())
        }
    return {
        "asked": len(wanted),
        "answered": len(threads),
        "lookups": lookups + len(pulls),
        "left_out": left_out,
        "requests": requests,
        "seconds": time.perf_counter() - started,
    }


def last_comment(issue: dict[str, Any]) -> dict[str, Any] | None:
    """When a person last commented on an issue, and whether they are outside the project's team.

    None when nobody did in the fetched comments; a bot's comment is not news about the work.
    """
    people = [node for node in issue["comments"]["nodes"] if node.get("createdAt") and not is_bot_comment(node)]
    if not people:
        return None
    latest = max(people, key=lambda node: node["createdAt"])
    return {"at": latest["createdAt"], "outside": latest.get("authorAssociation") not in TEAM_AUTHOR_ASSOCIATIONS}


def issue_row(
    issue: dict[str, Any], item: dict[str, Any], now: dt.datetime, updated_since: dt.datetime
) -> dict[str, Any]:
    """The public row of one listed issue: the fields of available_issues() plus what the thread says."""
    label_names = item["labels"]
    size = issue_size(label_names)
    attempts = closed_attempts(issue)
    last = last_comment(issue)
    return {
        **item,
        **({"size": size} if size is not None else {}),
        "level": difficulty(label_names),
        "kind": work_kind(label_names, issue["title"]),
        "maintainer_replied": has_maintainer_reply(issue),
        # The five start picks have their own fixed 21-day rule (see site/assets/pick.js).
        **start_claim_history(issue, now - dt.timedelta(days=21)),
        "closed_pr": "CLOSED" in linked_pr_states(issue),
        # The three below are written only when they say something, so many rows stay as short as before.
        **({"last_comment": last} if last else {}),
        **({"closed_prs": attempts} if attempts >= MANY_ATTEMPTS else {}),
        **({"wait": True} if told_to_wait(issue, updated_since, team_only=True) else {}),
    }


def carry_over(
    shown: Mapping[str, Any] | None,
    scanned: Iterable[str],
    config: dict[str, Any],
    now: dt.datetime,
    standing: Iterable[str] = (),
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The listed projects a scan did not get to, with their issues, so that they stay on the list.

    A scan checks at most max_repos projects, and more than that have listable issues, so every run some
    sit out (select_repos). Dropping them made about 550 projects leave the list and come back a run or
    two later, with their pages, cards and badges. They are carried from the data the scan replaces
    instead, each marked with ``scanned_at``, the time of its own last scan, and the recheck looks their
    issues up by number like every other.

    ``shown`` is the previous data as the site showed it (without_taken), so an issue a recheck found
    taken is not carried. ``scanned`` names every project this scan got an answer for, as asked and as
    GitHub calls it now: one that answered and had nothing to list is not carried. Nor is a project that
    was excluded since, that has not pushed inside the discovery window, or whose last scan is older
    than carry_days. A project that is here only because its owner added it has to be in ``standing``, the
    lines of added-projects.txt that still hold (added_projects()): an owner who deletes the line is off the
    list with the next scan.
    """
    settings = discovery_settings(config)
    days = settings["carry_days"]
    still_added = {name.lower() for name in standing}
    if not days or not shown:
        return {}, []
    scanned = set(scanned)
    oldest = now - dt.timedelta(days=days)
    window = config.get("discovery", {}).get("pushed_within_days")
    pushed_since = (now.date() - dt.timedelta(days=window)).isoformat() if window else ""
    carried: dict[str, Any] = {}
    for name, repo in shown["repositories"].items():
        if name in scanned or is_excluded(name, config) or (repo.get("pushed") or "") < pushed_since:
            continue
        if needs_its_line(repo, settings) and name.lower() not in still_added:
            continue
        scanned_at = repo.get("scanned_at") or shown["generated_at"]
        when = _aware_time(scanned_at)
        if when is not None and oldest <= when <= now:
            carried[name] = {**repo, "scanned_at": scanned_at}
    issues = [
        issue
        for issue in shown["issues"]
        if issue.get("repo") in carried and not is_excluded_issue(issue["repo"], issue["number"], config)
    ]
    with_issues = {issue["repo"] for issue in issues}
    return {name: repo for name, repo in carried.items() if name in with_issues}, issues


def fetch(github: GitHub, config: dict[str, Any], *, force: bool = False, carry: bool = True) -> dict[str, Any]:
    repos_payload = read_json(REPOS_PATH, None)
    if not repos_payload:
        raise SystemExit("data/repos.json is missing; run `radar.py discover` first.")
    tracked = repos_payload["repos"]
    policies = read_json(POLICY_PATH, {})
    refresh_before = now_utc() - dt.timedelta(days=config["policy"]["refresh_days"])
    updated_since = now_utc() - dt.timedelta(days=config["issues"]["updated_within_days"])
    claimed_since = now_utc() - dt.timedelta(days=config["issues"].get("claim_within_days", 21))
    external_since = now_utc() - dt.timedelta(days=config.get("external_contributions", {}).get("window_days", 90))
    labels = config["issues"]["labels"]
    per_repo = config["issues"]["per_repo"]

    repositories: dict[str, Any] = {}
    # Each listed project's (GraphQL node, public fields) pairs, until the thread pass has judged them.
    candidates: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    # Names GitHub answered with. After a rename two tracked names answer as one repository.
    seen: set[str] = set()
    closed_doors = {"projects": 0, "issues": 0}
    names = sorted(name for name in tracked if not is_excluded(name, config))
    # Which projects answered, and under which name; discovery reads it to know what was really checked.
    fetched: dict[str, str] = {}
    core_started = time.perf_counter()
    core_api_seconds = 0.0
    for batch_index, batch in enumerate(chunked(names, 6)):
        request_started = time.perf_counter()
        data, incomplete = fetch_repo_batch(github, batch, labels, per_repo, batch_index)
        core_api_seconds += time.perf_counter() - request_started
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if repo:
                fetched[name] = repo["nameWithOwner"]
            if not repo or repo.get("isArchived") or is_legacy_project(repo.get("description")):
                continue
            full_name = repo["nameWithOwner"]
            # List and count a renamed repository once, and leave it out when the exclude list names
            # it under its new name only.
            if full_name in seen or is_excluded(full_name, config):
                continue
            seen.add(full_name)
            topics = [node["topic"]["name"] for node in repo["repositoryTopics"]["nodes"]]
            available = [
                (issue, item)
                for issue, item in available_issues(repo, incomplete.get(index, set()), updated_since, claimed_since)
                if not is_excluded_issue(full_name, issue["number"], config)
            ]
            if not available:
                continue
            # A project that takes pull requests only from its own team has no issue a newcomer can
            # finish. The few whose guide says how to join the team stay, marked.
            access = pull_request_access(repo)
            team_first = access == "team" and joins_team_first(full_name, config)
            if access != "open" and not team_first:
                closed_doors["projects"] += 1
                closed_doors["issues"] += len(available)
                continue
            candidates[full_name] = available
            repositories[full_name] = {
                "url": repo["url"],
                "description": (repo.get("description") or "").strip(),
                "stars": repo["stargazerCount"],
                "forks": repo["forkCount"],
                "language": (repo.get("primaryLanguage") or {}).get("name") or tracked.get(name, {}).get("language"),
                "license": (repo.get("licenseInfo") or {}).get("spdxId"),
                "pushed": repo["pushedAt"][:10],
                "committed": last_commit_date(repo),
                "topics": topics,
                "buckets": topic_buckets(topics, config),
                **({"pr_access": "team"} if team_first else {}),
                **({"added": True} if (tracked.get(name) or {}).get("source") == "added" else {}),
            }
        rate = data.get("rateLimit") or {}
        if batch_index % 20 == 0:
            so_far = sum(len(found) for found in candidates.values())
            log(f"batch {batch_index}: {so_far} issues so far, graphql remaining {rate.get('remaining')}")

    core_elapsed = time.perf_counter() - core_started
    threads = read_threads(github, candidates, updated_since, claimed_since)
    now = now_utc()
    issues: list[dict[str, Any]] = []
    for full_name in list(repositories):
        found = candidates.get(full_name)
        if not found:
            # Every issue the core scan kept turned out to be taken or done.
            del repositories[full_name]
            continue
        issues.extend(issue_row(issue, item, now, updated_since) for issue, item in found)
        repositories[full_name]["open_count"] = len(found)
    policy_targets = [
        full_name for full_name in repositories if policy_needs_refresh(policies.get(full_name), refresh_before)
    ]
    policy_elapsed, policy_api_seconds, policy_batches = fetch_policies(github, policy_targets, policies)
    external_stats, external_elapsed, external_api_seconds, external_batches = fetch_external_merge_stats(
        github,
        sorted(repositories),
        external_since,
        config.get("external_contributions", {}).get("lands_elsewhere", []),
    )
    for full_name, repo in repositories.items():
        policy = policies.get(full_name, {})
        repo["policy"] = {key: policy.get(key) for key in ("ai", "ai_file", "cla", "dco")}
        repo["contributing"] = contributing_guide(policy.get("files"))
        repo["guide"] = policy.get("guide")
        repo["external_prs"] = external_stats[full_name]
    finished = now_utc()
    generated_at = finished.isoformat(timespec="seconds")
    previous = read_json(ISSUES_PATH, {}) or {}
    found, scanned_projects = len(issues), len(repositories)
    kept: dict[str, Any] = {}
    kept_issues: list[dict[str, Any]] = []
    shown = None
    if carry and previous.get("generated_at") and previous.get("repositories") and previous.get("issues"):
        shown = without_taken(previous, read_taken(previous["generated_at"], previous["issues"]))
        kept, kept_issues = carry_over(
            shown, {*fetched, *fetched.values()}, config, finished, repos_payload.get("added") or ()
        )
        repositories.update(kept)
        issues.extend(kept_issues)
    # What the guard below holds this scan to: the issues of the projects it asked about. The ones it had
    # no room for are no loss, and holding the scan to those too would refuse healthy runs once the listed
    # projects outgrow max_repos far enough (at about a quarter more than on 2027-01-01, replaying eight
    # real runs). A project that was asked and gave no answer is kept as well, and it counts in full, so
    # keeping projects can't hide a scan that lost most of its answers.
    expected = len(previous.get("issues") or []) - sum(1 for issue in kept_issues if issue["repo"] not in tracked)
    add_welcome_scores(repositories, issues, generated_at)

    log(
        f"timing core: {len(names)} repositories, {(len(names) + 5) // 6} batches, "
        f"api {core_api_seconds:.1f}s, elapsed {core_elapsed:.1f}s"
    )
    log(
        f"timing threads: {threads['asked']} asked, {threads['answered']} answered, "
        f"{threads['lookups']} numbers looked up, {threads['requests']} requests, elapsed {threads['seconds']:.1f}s"
    )
    log(
        "left out by the thread pass: "
        + (", ".join(f"{count} {reason}" for reason, count in sorted(threads["left_out"].items())) or "none")
    )
    log(
        f"left out, pull requests from the team only: {closed_doors['projects']} projects, "
        f"{closed_doors['issues']} issues"
    )
    log(
        f"timing policy: {len(policy_targets)} repositories, {policy_batches} batches, "
        f"api {policy_api_seconds:.1f}s, elapsed {policy_elapsed:.1f}s"
    )
    log(
        f"timing external PRs: {len(repositories)} repositories, {external_batches} batches, "
        f"api {external_api_seconds:.1f}s, elapsed {external_elapsed:.1f}s"
    )

    issues.sort(key=lambda item: (item["updated"], repositories[item["repo"]]["stars"]), reverse=True)
    if not force:
        check_not_shrunk(expected, found, config["safety"]["min_ratio"])
    payload = {
        "generated_at": generated_at,
        "repositories": repositories,
        "issues": issues,
        # Counted at this refresh, for the pages that say what Radar leaves out.
        "left_out": {"closed_doors": closed_doors},
    }
    if kept and shown:
        # When the issues that were kept were last looked up. Until the first recheck of this data, that
        # is when the list as a whole was last checked, and not the end of this scan (without_taken).
        payload["carried_checked_at"] = shown["checked_at"]
    radar_stars = fetch_radar_stars(github)
    if radar_stars is not None:
        payload["radar_stars"] = radar_stars
    write_json(POLICY_PATH, policies)
    write_json(REPOS_PATH, {**repos_payload, "fetched": fetched})
    write_json(ISSUES_PATH, payload, compact=True)
    # What the last recheck found taken belonged to the data this replaces.
    write_json(taken_path(), empty_taken(generated_at))
    log(f"collected {found} issues from {scanned_projects} repositories")
    if kept:
        log(
            f"kept {len(kept_issues)} issues of {len(kept)} listed projects this scan did not get to; "
            f"the list has {len(issues)} issues from {len(repositories)} projects"
        )
    return payload


# --------------------------------------------------------------------------- #
# Recheck: every listed issue looked up again by number, between full refreshes
# --------------------------------------------------------------------------- #

# A full refresh searches GitHub for an hour or more and 2,720 GraphQL points. It runs a few times a
# day, and an issue taken right after it stayed on the list until the next one. `radar.py recheck` asks for every
# listed issue by number instead (a few minutes, about 250 points) and writes data/taken.json: the issues
# that are no longer free, why, and when it looked. render leaves them out and prints that time as the
# last check. The 4 MB data/issues.json is not rewritten, and a full refresh starts the list empty again.
TAKEN_REASONS = ("pr", "closed", "assigned", "claimed", "gone", "other")
# Issues per query, then the sizes for asking again when GitHub leaves part of an answer out.
RECHECK_BATCH_SIZES = (50, 25, 5, 1)
# As many comments as the thread pass reads, or the recheck would judge a listed issue by less than the scan
# did, and an issue found taken by a claim would come back once people went on talking.
RECHECK_COMMENTS = THREAD_COMMENTS
# The token is shared with the full refresh and the weekly scans, so the recheck leaves them this much.
RECHECK_MIN_POINTS = 1000
# Issues GitHub gave no complete answer for are hidden until a later check answers for them. More than
# this share of the list and the answers are not trusted at all.
RECHECK_MAX_UNANSWERED = 0.01
RECHECK_MAX_FAILED_REQUESTS = 3


class RecheckStopped(Exception):
    """The recheck gave up before it had asked about every issue. The previous list stays as it is."""


def taken_path() -> Path:
    """data/taken.json, always in the folder of data/issues.json."""
    return ISSUES_PATH.with_name("taken.json")


def issue_key(issue: Mapping[str, Any]) -> str:
    """The name of a listed issue in data/taken.json: "owner/repo#123"."""
    return f"{issue.get('repo')}#{issue.get('number')}"


def empty_taken(generated_at: str) -> dict[str, Any]:
    """The list right after a full refresh: nothing is taken, and the last check is the scan itself."""
    return {"based_on": generated_at, "checked_at": generated_at, "taken": {}}


def _aware_time(value: Any) -> dt.datetime | None:
    """An ISO timestamp with a time zone as a datetime, else None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = iso_to_datetime(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def taken_problem(payload: Any, generated_at: str, keys: Iterable[str], now: dt.datetime | None = None) -> str | None:
    """What is wrong with a taken list for the issue data stamped ``generated_at``; None when it can be used.

    A list is good for one scan only (``based_on``), names only issues that scan listed, and gives each a
    reason this code knows and the time it was first seen taken. The hourly list comes back from the live
    site (scripts/refresh.py), so nothing in it is trusted until this passes.
    """
    if not isinstance(payload, dict) or set(payload) != {"based_on", "checked_at", "taken"}:
        return "it is not an object with based_on, checked_at and taken"
    if payload["based_on"] != generated_at:
        return f"it was made from the scan of {payload['based_on']!r}, and the issue data is from {generated_at!r}"
    scanned, checked = _aware_time(generated_at), _aware_time(payload["checked_at"])
    if scanned is None or checked is None:
        return f"checked_at is not a time: {payload['checked_at']!r}"
    if checked < scanned:
        return "checked_at is earlier than the scan it is based on"
    if checked > (now or now_utc()) + dt.timedelta(minutes=10):
        return f"checked_at is in the future: {payload['checked_at']!r}"
    taken = payload["taken"]
    if not isinstance(taken, dict):
        return "taken is not an object"
    listed = keys if isinstance(keys, (set, frozenset, dict)) else set(keys)
    for key, entry in taken.items():
        if key not in listed:
            return f"{key!r} is not a listed issue"
        if not isinstance(entry, dict) or set(entry) != {"reason", "since"} or entry["reason"] not in TAKEN_REASONS:
            return f"{key!r} has no reason this version knows"
        since = _aware_time(entry["since"])
        if since is None or since < scanned or since > checked:
            return f"{key!r} was first seen taken outside the time between the scan and the check"
    return None


def read_taken(generated_at: str, issues: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """The taken list for this issue data: data/taken.json when it fits, else an empty one.

    Entries for issues that are not listed are dropped; anything else wrong with the file sets it aside whole,
    with a log line, and the issue data is used as the scan left it.
    """
    path = taken_path()
    try:
        payload = read_json(path, None)
    except (OSError, ValueError) as error:
        log(f"ignoring unreadable {path.name}: {error}")
        return empty_taken(generated_at)
    if payload is None:
        return empty_taken(generated_at)
    keys = {issue_key(issue) for issue in issues}
    if isinstance(payload, dict) and isinstance(payload.get("taken"), dict):
        payload = {**payload, "taken": {key: entry for key, entry in payload["taken"].items() if key in keys}}
    problem = taken_problem(payload, generated_at, keys)
    if problem:
        log(f"ignoring {path.name}: {problem}")
        return empty_taken(generated_at)
    return payload


def without_taken(payload: dict[str, Any], taken: Mapping[str, Any]) -> dict[str, Any]:
    """The issue data as the site shows it, after the last recheck.

    Issues the recheck found taken are gone from ``issues``, a project that lost its last issue that way is
    gone from ``repositories``, and ``open_count`` counts what is left. ``checked_at`` is when the recheck
    looked, which is the scan time while there has been none. ``generated_at`` stays the scan time.

    A scan that kept projects it did not get to (carry_over) did not look at their issues, so until a
    recheck has, ``checked_at`` is the time those were last looked up (``carried_checked_at``, which
    stays out of what this returns): every issue on the list was checked then or later.
    """
    issues = payload["issues"]
    repositories = payload["repositories"]
    checked_at = taken["checked_at"]
    carried, scanned = _aware_time(payload.get("carried_checked_at")), _aware_time(payload.get("generated_at"))
    if carried and scanned and carried < scanned and checked_at == payload["generated_at"]:
        checked_at = payload["carried_checked_at"]
    gone = taken["taken"]
    if gone:
        before = _repo_counts(issues)
        issues = [issue for issue in issues if issue_key(issue) not in gone]
        left = _repo_counts(issues)
        kept = {}
        for name, repo in repositories.items():
            lost = before.get(name, 0) - left.get(name, 0)
            if lost and not left.get(name):
                continue
            if lost and isinstance(repo.get("open_count"), int):
                repo = {**repo, "open_count": repo["open_count"] - lost}
            kept[name] = repo
        repositories = kept
    rest = {key: value for key, value in payload.items() if key != "carried_checked_at"}
    return {**rest, "issues": issues, "repositories": repositories, "checked_at": checked_at}


def _repo_counts(issues: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for issue in issues:
        counts[issue["repo"]] = counts.get(issue["repo"], 0) + 1
    return counts


def last_looks(
    scanned: Mapping[str, Any], listed: Mapping[str, Any], scanned_at: str, checked_at: str
) -> dict[str, tuple[str, bool]]:
    """For the projects that are not on the list: the day Radar last looked at each one, and whether it
    found nothing to list that day. Keyed by lowercased name.

    A project's card and badge outlive its place on the list, and the card used to say "no open beginner
    issues, checked <the day of the render>" for a project no run had looked at that day. From the newest
    fact to the oldest: every listed issue was taken at the last recheck (``scanned`` is the data before
    the taken list, ``listed`` after it); the scan behind this data asked about the project and it had
    nothing to list (data/repos.json); an earlier scan did (data/known_repos.json, where a project whose
    last scan listed issues has ``listed`` on the day of ``checked``).
    """
    looks: dict[str, tuple[str, bool]] = {}
    for name, entry in load_known(ROOT / "data" / "known_repos.json").items():
        day = entry.get("checked")
        if day:
            looks[name.lower()] = (day[:10], (entry.get("listed") or "") < day)
    repos = read_json(ROOT / "data" / "repos.json", None)
    fetched = repos.get("fetched") if isinstance(repos, dict) else None
    discovered, scan = _aware_time((repos or {}).get("discovered_at")), _aware_time(scanned_at)
    # Like update_known(): issue data older than the discovery is from a fetch that never finished.
    if isinstance(fetched, dict) and discovered and scan and discovered <= scan:
        for name in {*fetched, *fetched.values()}:
            if isinstance(name, str):
                looks[name.lower()] = (scanned_at[:10], True)
    for name in scanned:
        looks[name.lower()] = (checked_at[:10], True)
    for name in listed:
        looks.pop(name.lower(), None)
    return looks


def read_listed() -> dict[str, Any] | None:
    """data/issues.json with the last recheck applied (see without_taken), or None when there is no data yet.
    For anything that picks issues to show people: the pages, the feeds, the weekly digest."""
    payload = read_json(ISSUES_PATH, None)
    if not payload:
        return None
    return without_taken(payload, read_taken(payload["generated_at"], payload["issues"]))


def build_issue_query(targets: list[tuple[str, int]], comments: int = RECHECK_COMMENTS) -> str:
    """Listed issues by number, as (repository, number) pairs: i0, i1, ... in the answer.

    Each issue comes with the fields build_repo_query asks for, so the same rules can judge it, plus what only
    matters for an issue that is already listed: its state, whether the project was archived, and the pull
    requests set to close it (an open one can sit outside the last 20 timeline events).
    """
    parts = []
    for index, (full_name, number) in enumerate(targets):
        owner, name = full_name.split("/", 1)
        parts.append(
            f"""  i{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{
    isArchived
    issue(number: {int(number)}) {{
      number title url state createdAt updatedAt locked author {{ login __typename }}
      comments(last: {int(comments)}) {{
        totalCount nodes {{ createdAt body authorAssociation author {{ login __typename }} }}
      }}
      assignees {{ totalCount }}
      labels(first: 20) {{ totalCount nodes {{ name color }} }}
      timelineItems(itemTypes: [CONNECTED_EVENT, CROSS_REFERENCED_EVENT], last: 20) {{
        nodes {{
          ... on ConnectedEvent {{ isCrossRepository subject {{ ... on PullRequest {{ number state }} }} }}
          ... on CrossReferencedEvent {{ isCrossRepository source {{ ... on PullRequest {{ number state }} }} }}
        }}
      }}
      closedByPullRequestsReferences(first: 5, includeClosedPrs: true) {{ nodes {{ state }} }}
    }}
  }}"""
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def recheck_gaps(response: dict[str, Any], count: int) -> tuple[set[int], set[int], set[int]]:
    """Sort the errors of a recheck answer by the issue (i0, i1, ...) they hit: (gone, refused, incomplete).

    Gone: GitHub can't find the issue or its repository (NOT_FOUND), which is an answer. Refused: it won't
    show the repository to this token (FORBIDDEN); asking again gets the same. Incomplete: it left part of
    the answer out (RESOURCE_LIMITS_EXCEEDED on a heavy batch), so a comment or a linked pull request may be
    missing and the issue is worth asking about again in a smaller batch. An error without a path, such as
    a timeout, hits every issue. Rate limits are not gaps; see rate_limited().
    """
    gone: set[int] = set()
    refused: set[int] = set()
    incomplete: set[int] = set()
    for error in response.get("errors") or []:
        path = (error.get("path") if isinstance(error, dict) else None) or []
        if not path:
            return set(), set(), set(range(count))
        match = re.fullmatch(r"i(\d+)", str(path[0]))
        if not match or int(match.group(1)) >= count:
            continue
        index = int(match.group(1))
        if error.get("type") == "NOT_FOUND" and path[1:] in ([], ["issue"]):
            gone.add(index)
        elif error.get("type") == "FORBIDDEN" and len(path) == 1:
            refused.add(index)
        else:
            incomplete.add(index)
    return gone - incomplete, refused - incomplete, incomplete


def recheck_batch(
    github: GitHub, targets: list[tuple[str, int]], budget: dict[str, Any]
) -> tuple[dict[tuple[str, int], Any], list[tuple[str, int]]]:
    """One recheck query. Returns the answers that are complete ({target: repository node, or None when the
    issue is gone}) and the targets to ask about again. A target in neither got no answer and won't get one."""
    response = github.graphql(build_issue_query(targets))
    if rate_limited(response):
        raise RecheckStopped("GitHub says the GraphQL rate limit is used up")
    data = response.get("data") or {}
    rate = data.get("rateLimit") or {}
    budget["requests"] = budget.get("requests", 0) + 1
    budget["spent"] = budget.get("spent", 0) + (rate.get("cost") or 0)
    if isinstance(rate.get("remaining"), int):
        budget["remaining"] = rate["remaining"]
    gone, refused, incomplete = recheck_gaps(response, len(targets))
    answers: dict[tuple[str, int], Any] = {}
    again = []
    for index, target in enumerate(targets):
        node = data.get(f"i{index}")
        if index in gone:
            answers[target] = None
        elif index in refused:
            continue
        elif index in incomplete or not isinstance(node, dict) or not isinstance(node.get("issue"), dict):
            again.append(target)
        else:
            answers[target] = node
    return answers, again


def recheck_issues(
    github: GitHub, targets: list[tuple[str, int]], budget: dict[str, Any]
) -> dict[tuple[str, int], Any]:
    """Ask about every target, in batches, and again in smaller batches where an answer came back partial.

    Returns what recheck_batch returns for each target GitHub answered for; a target that is missing got no
    complete answer even when asked alone. Raises RecheckStopped when the shared GraphQL budget runs low or
    GitHub stops answering, since half a check can't say when the whole list was last looked at.
    """
    answers: dict[tuple[str, int], Any] = {}
    pending = list(targets)
    for level, size in enumerate(RECHECK_BATCH_SIZES):
        again: list[tuple[str, int]] = []
        for batch in chunked(pending, size):
            remaining = budget.get("remaining")
            if isinstance(remaining, int) and remaining < RECHECK_MIN_POINTS:
                raise RecheckStopped(
                    f"{remaining:,} GraphQL points left, and under {RECHECK_MIN_POINTS:,} the rest belongs to "
                    "the full refresh that shares the token"
                )
            try:
                complete, partial = recheck_batch(github, batch, budget)
            except RuntimeError as error:
                budget["failed"] = budget.get("failed", 0) + 1
                if budget["failed"] >= RECHECK_MAX_FAILED_REQUESTS:
                    raise RecheckStopped(f"{budget['failed']} requests failed, the last with: {error}") from error
                log(f"recheck: a request for {len(batch)} issues failed, asking again in smaller batches: {error}")
                complete, partial = {}, batch
            answers.update(complete)
            again.extend(partial)
        if not again or level + 1 == len(RECHECK_BATCH_SIZES):
            break
        log(
            f"recheck: GitHub left {len(again)} answers incomplete at {size} issues a query, "
            f"asking again {RECHECK_BATCH_SIZES[level + 1]} at a time"
        )
        pending = again
    return answers


def taken_reason(
    answer: Mapping[str, Any] | None,
    labels: Iterable[str],
    updated_since: dt.datetime,
    claimed_since: dt.datetime,
) -> str | None:
    """Why a listed issue is not free any more, going by its recheck answer; None when it still is.

    The rules are the ones the full refresh lists by (why_unavailable, told_to_wait for a beginner issue,
    not_a_task, the newcomer labels), read from fresh data. The reason names the first that fails, most
    final first: the issue is gone, it is closed, an open or merged pull request is linked, someone is
    assigned, someone claimed it in a comment. "other" is the rest: a locked thread, an archived project, a
    thread that says the work is done or on hold, a newcomer label that was removed, no
    activity inside the listing window.
    """
    issue = (answer or {}).get("issue")
    if not isinstance(issue, dict):
        return "gone"
    if issue.get("state") != "OPEN":
        return "closed"
    closing = (issue.get("closedByPullRequestsReferences") or {}).get("nodes") or []
    pulls = [*linked_pr_states(issue), *(node.get("state") for node in closing if node)]
    if any(state in ("OPEN", "MERGED") for state in pulls):
        return "pr"
    if (issue.get("assignees") or {}).get("totalCount", 0) > 0:
        return "assigned"
    if recently_claimed(issue, claimed_since):
        return "claimed"
    label_data = issue.get("labels") or {}
    names = [node["name"] for node in label_data.get("nodes") or [] if node and node.get("name")]
    # With more labels than the query reads, the newcomer label may be one of the unread ones.
    all_read = not isinstance(label_data.get("totalCount"), int) or label_data["totalCount"] <= len(names)
    wanted = {label.casefold() for label in labels}
    if (
        (answer or {}).get("isArchived")
        or not issue_is_available(issue, updated_since, claimed_since)
        or not_a_task(issue.get("title") or "", names, (issue.get("comments") or {}).get("totalCount") or 0)
        or (difficulty(names) == "beginner" and told_to_wait(issue, updated_since))
        or (all_read and wanted.isdisjoint(name.casefold() for name in names))
    ):
        return "other"
    return None


def graphql_points(github: GitHub) -> tuple[int | None, int | None]:
    """(GraphQL points the token has left in this hour, points it gets an hour). Left is 0 when GitHub says
    they are used up, and either is None when it does not say. Asking costs one point at most."""
    response = github.graphql("query { rateLimit { limit remaining resetAt } }")
    if rate_limited(response):
        return 0, None
    rate = (response.get("data") or {}).get("rateLimit") or {}
    left, limit = (
        value if isinstance(value, int) and not isinstance(value, bool) else None
        for value in (rate.get("remaining"), rate.get("limit"))
    )
    return left, limit


def github_output(name: str, value: str) -> None:
    """Hand a value to the next workflow steps (no-op outside GitHub Actions, where GITHUB_OUTPUT is unset)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")


def recheck(github: GitHub, config: dict[str, Any], *, hide_any_number: bool = False) -> dict[str, Any] | None:
    """Look every listed issue up again and write data/taken.json. Returns the list written, or None when
    the previous one was kept: the GraphQL budget is low, GitHub is not answering, or the result is too odd
    to be a real change. ``hide_any_number`` believes even a result that leaves next to nothing on the list."""
    payload = read_json(ISSUES_PATH, None)
    if not payload:
        raise SystemExit("data/issues.json is missing; run `radar.py fetch` first.")
    generated_at = payload["generated_at"]
    listed: dict[str, tuple[str, int]] = {}
    for issue in payload["issues"]:
        repo, number = issue.get("repo"), issue.get("number")
        if isinstance(repo, str) and repo.count("/") == 1 and isinstance(number, int) and not isinstance(number, bool):
            listed.setdefault(issue_key(issue), (repo, number))
    previous = read_taken(generated_at, payload["issues"])
    started = time.perf_counter()
    now = now_utc()
    checked_at = now.isoformat(timespec="seconds")
    updated_since = now - dt.timedelta(days=config["issues"]["updated_within_days"])
    claimed_since = now - dt.timedelta(days=config["issues"].get("claim_within_days", 21))
    budget: dict[str, Any] = {}
    try:
        try:
            remaining, _ = graphql_points(github)
        except RuntimeError as error:
            raise RecheckStopped(f"GitHub did not answer: {error}") from error
        if remaining is None:
            raise RecheckStopped("GitHub did not say how many GraphQL points are left")
        budget["remaining"] = remaining
        answers = recheck_issues(github, list(listed.values()), budget)
        look_up_named_pulls(
            github, [(repo, answer["issue"]) for (repo, _), answer in answers.items() if answer], updated_since
        )
    except RecheckStopped as stopped:
        log(f"recheck: stopped early, {stopped}. Keeping the list checked {previous['checked_at']}")
        return None

    taken: dict[str, dict[str, str]] = {}
    reasons = dict.fromkeys(TAKEN_REASONS, 0)
    unanswered = 0
    for key, target in listed.items():
        before = previous["taken"].get(key)
        if target in answers:
            reason = taken_reason(answers[target], config["issues"]["labels"], updated_since, claimed_since)
        else:
            # No complete answer: not shown as free until a check can say so.
            unanswered += 1
            reason = before["reason"] if before else "other"
        if reason:
            taken[key] = {"reason": reason, "since": before["since"] if before else checked_at}
            reasons[reason] += 1
    spent = f"{budget.get('requests', 0)} requests, {budget.get('spent', 0)} GraphQL points"
    if unanswered > len(listed) * RECHECK_MAX_UNANSWERED:
        log(
            f"recheck: GitHub gave no complete answer for {unanswered:,} of {len(listed):,} issues ({spent}). "
            f"Keeping the list checked {previous['checked_at']}"
        )
        return None
    min_ratio = config.get("safety", {}).get("min_ratio", 0)
    if not hide_any_number and len(listed) - len(taken) < len(listed) * min_ratio:
        log(
            f"recheck: {len(taken):,} of {len(listed):,} issues look taken, which would leave under "
            f"{min_ratio:.0%} of the list ({spent}). Keeping the list checked {previous['checked_at']}; "
            "run again later, or pass --hide-any-number if the drop is real"
        )
        return None
    result = {"based_on": generated_at, "checked_at": checked_at, "taken": taken}
    write_json(taken_path(), result)
    counts = ", ".join(f"{reasons[reason]} {reason}" for reason in TAKEN_REASONS if reasons[reason])
    log(
        f"recheck: {len(taken):,} of {len(listed):,} listed issues are taken"
        + (f" ({counts})" if counts else "")
        + (f", {unanswered} of them because GitHub gave no complete answer" if unanswered else "")
        + f"; {spent}, {time.perf_counter() - started:.0f}s, {budget.get('remaining')} points left"
    )
    return result


# --------------------------------------------------------------------------- #
# Daily snapshot: how long a beginner issue stays free
# --------------------------------------------------------------------------- #

# Radar sees the free beginner issues at every full scan, so it can tell when one turns up and when it leaves
# the list. data/snapshots/free-beginner-issues.json remembers when each free issue was first seen;
# data/snapshots/daily/<day>.json counts, per day, the issues that turned up and the ones that left,
# with how many hours each was free. Both are committed by the refresh. The yearly report reads them.
SNAPSHOT_DIR = Path("data") / "snapshots"
FREE_STATE_PATH = SNAPSHOT_DIR / "free-beginner-issues.json"
DAILY_DIR = SNAPSHOT_DIR / "daily"
SCAN_STAMP = "%Y-%m-%dT%H:%MZ"


def _scan_stamp(value: dt.datetime) -> str:
    return value.astimezone(dt.UTC).strftime(SCAN_STAMP)


def _from_stamp(value: str) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(value, SCAN_STAMP).replace(tzinfo=dt.UTC)
    except (TypeError, ValueError):
        return None


def _empty_day(day: str) -> dict[str, Any]:
    return {
        "day": day,
        "scans": 0,
        "free": 0,
        # Free beginner issues in projects Radar already scanned that were not on the list before.
        "became_free": 0,
        # Issues that left the list while their project stayed: claimed, given a pull request, assigned,
        # closed or relabeled. Radar can't tell these apart from one scan.
        "left": 0,
        # Hours from the scan that first saw each of those issues free to the scan that saw it gone.
        "left_hours": [],
        # Left, but free since before recording started, so how long is unknown.
        "left_unknown_start": 0,
        # Not counted as taken: dropped because nobody touched them for issues.updated_within_days.
        "aged_out": 0,
        # Not counted at all: the whole project joined or left Radar's list.
        "project_added": 0,
        "project_dropped": 0,
    }


def _write_free_state(path: Path, state: dict[str, Any]) -> None:
    """One issue and one repository per line, so the commit of each full refresh stays a small diff."""
    issues = state["issues"]
    lines = [
        "{",
        f'"scan": {json.dumps(state["scan"])},',
        f'"started": {json.dumps(state["started"])},',
        '"repos": [',
        ",\n".join(json.dumps(name) for name in state["repos"]),
        "],",
        '"issues": {',
        ",\n".join(f"{json.dumps(key)}: {json.dumps(issues[key])}" for key in sorted(issues)),
        "}",
        "}",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def record_daily_snapshot(payload: dict[str, Any] | None, config: dict[str, Any], root: Path = ROOT) -> Path | None:
    """Count the beginner issues that turned up and left since the last scan, into today's daily file.

    Runs after every full fetch (never on a render), and skips a scan it has already counted, so running
    it twice on the same data changes nothing. Returns the daily file it wrote, or None.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("generated_at"), str):
        return None
    scanned = iso_to_datetime(payload["generated_at"])
    stamp = _scan_stamp(scanned)
    repositories = payload.get("repositories") or {}
    free = {
        f"{issue['repo']}#{issue.get('number') or issue.get('url')}": issue
        for issue in free_beginner_issues(repositories, payload.get("issues") or [])
    }
    state_path = root / FREE_STATE_PATH
    try:
        state = read_json(state_path, {})
    except (OSError, ValueError) as error:
        # Start the measurement again rather than stop: the issues already free get an unknown start.
        log(f"starting {FREE_STATE_PATH.name} again, it was unreadable: {error}")
        state = {}
    state = state if isinstance(state, dict) else {}
    last = _from_stamp(state.get("scan"))
    if last is not None and last >= scanned.replace(second=0, microsecond=0):
        return None
    starting = last is None
    known = state.get("issues") if isinstance(state.get("issues"), dict) else {}
    known_repos = set(state.get("repos") or [])
    stale_days = int(config.get("issues", {}).get("updated_within_days", 180))
    day = scanned.date().isoformat()
    day_path = root / DAILY_DIR / f"{day}.json"
    try:
        record = read_json(day_path, None)
    except (OSError, ValueError):
        record = None
    record = record if isinstance(record, dict) and record.get("day") == day else _empty_day(day)
    for field, empty in _empty_day(day).items():
        if not isinstance(record.get(field), type(empty)):
            record[field] = empty
    if starting:
        record["first_day"] = True
    else:
        for key in free:
            if key in known:
                continue
            if key.rsplit("#", 1)[0] in known_repos:
                record["became_free"] += 1
            else:
                record["project_added"] += 1
        for key, value in sorted(known.items()):
            if key in free:
                continue
            since, updated = [*list(value), None, None][:2] if isinstance(value, list) else (None, None)
            if key.rsplit("#", 1)[0] not in repositories:
                record["project_dropped"] += 1
                continue
            try:
                quiet = (scanned.date() - dt.date.fromisoformat(updated)).days if updated else 0
            except ValueError:
                quiet = 0
            if quiet >= stale_days - 1:
                record["aged_out"] += 1
                continue
            record["left"] += 1
            first = _from_stamp(since)
            if first is None:
                record["left_unknown_start"] += 1
            else:
                record["left_hours"].append(max(0, round((scanned - first).total_seconds() / 3600)))
    record["scans"] += 1
    record["free"] = len(free)
    record["last_scan"] = stamp
    issues = {}
    for key, issue in free.items():
        old = known.get(key)
        if isinstance(old, list) and old:
            since = old[0]
        elif starting or key.rsplit("#", 1)[0] not in known_repos:
            # Free before Radar first saw it, or in a project that (re)joined the list: start unknown.
            since = None
        else:
            since = stamp
        issues[key] = [since, issue.get("updated")]
    _write_free_state(
        state_path,
        {
            "scan": stamp,
            "started": state.get("started") if isinstance(state.get("started"), str) else stamp,
            "repos": sorted(repositories, key=str.lower),
            "issues": issues,
        },
    )
    day_path.parent.mkdir(parents=True, exist_ok=True)
    day_path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return day_path


def safe_collect_triage(github: GitHub, config: dict[str, Any], repositories: Iterable[str]) -> None:
    """collect_triage() for a refresh. The triage list is a side list, like the daily snapshot: an odd
    response or a config slip must not cost the whole refresh, so the previous data/triage.json stays."""
    try:
        collect_triage(github, config, repositories)
    except Exception as error:  # never worth a failed refresh
        log(f"skipping the triage scan: {type(error).__name__}: {error}")


def safe_daily_snapshot(config: dict[str, Any], issues_path: Path = ISSUES_PATH, root: Path = ROOT) -> Path | None:
    """record_daily_snapshot() for a refresh. A broken snapshot file must not stop the refresh: a failed run
    commits nothing, so the file would never heal and every later run would fail too (same as load_known())."""
    try:
        return record_daily_snapshot(read_json(issues_path, None), config, root)
    except Exception as error:  # the snapshot is a side measurement, never worth a failed refresh
        log(f"skipping the daily snapshot: {type(error).__name__}: {error}")
        return None


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

# Fonts are self-hosted (site/assets/fonts) and preloaded by the chrome head block, so generated
# pages add nothing of their own. Kept as an empty list for callers that splice it into <head>.
FONT_LINKS: list[str] = []


LEVEL_BADGE = {"beginner": "🟢 beginner", "help-wanted": "🟡 help wanted"}
AI_NOTE = {
    "restricted": "⚠️ AI restricted",
    "disclose": "🤖 disclose AI use",
    "policy": "📄 AI policy",
}


def shorten(text: str, limit: int) -> str:
    """Collapse whitespace and cut to `limit` characters, marking a cut with an ellipsis."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def md_escape(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return (
        text.replace("\\", "\\\\")
        .replace("|", "\\|")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("`", "'")
    )


def format_stars(stars: int) -> str:
    # Round first, then check the unit again, so 999_950 shows as 1M rather than 1000k.
    units = ((1000, "k"), (1_000_000, "M"), (1_000_000_000, "B"))
    if stars < 1000:
        return str(stars)
    i = max(n for n, (limit, _) in enumerate(units) if stars >= limit)
    value = round(stars / units[i][0], 1)
    if value >= 1000 and i + 1 < len(units):
        i += 1
        value = round(stars / units[i][0], 1)
    return f"{value:.1f}".removesuffix(".0") + units[i][1]


def notes_for(repo: dict[str, Any]) -> str:
    policy = repo.get("policy") or {}
    notes = []
    if policy.get("ai") in AI_NOTE:
        notes.append(AI_NOTE[policy["ai"]])
    if policy.get("cla"):
        notes.append("✍️ CLA")
    if policy.get("dco"):
        notes.append("🔏 DCO")
    contributing = repo.get("contributing")
    if contributing and repo.get("url"):
        notes.append(f"[📘 guide]({repo['url']}/blob/HEAD/{contributing})")
    return " · ".join(notes)


def issue_table(issues: list[dict[str, Any]], repositories: dict[str, Any], limit: int) -> str:
    lines = [
        "| Issue | Repository | Stars | Level | Updated | Notes |",
        "| --- | --- | ---: | --- | --- | --- |",
    ]
    for issue in issues[:limit]:
        repo = repositories[issue["repo"]]
        # Cut before escaping: slicing "\\|" or "&lt;" in half breaks the link markup.
        title = md_escape(shorten(_display_title(issue["title"]), 110))
        comments = f" 💬 {issue['comments']}" if issue["comments"] else ""
        lines.append(
            f"| [{title}]({issue['url']}){comments} "
            f"| [{issue['repo']}]({repo['url']}) "
            f"| {format_stars(repo['stars'])} "
            f"| {LEVEL_BADGE[issue['level']]} "
            f"| {issue['updated']} "
            f"| {notes_for(repo)} |"
        )
    return "\n".join(lines)


# Languages that share one quickstart page.
QUICKSTART_ALIASES = {"html": "html-css", "css": "html-css"}


def quickstart_link(language: str, slug: str) -> str:
    """Link to languages/<slug>.md from an issue page, or "" when there is no quickstart."""
    filename = _quickstart_file(slug)
    return f"[{language} quickstart](../../languages/{filename})" if filename else ""


def _quickstart_file(slug: str) -> str | None:
    """languages/<name>.md for a language slug, or None when there is no quickstart."""
    name = QUICKSTART_ALIASES.get(slug, slug)
    return f"{name}.md" if (ROOT / "languages" / f"{name}.md").exists() else None


MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def human_day(value: dt.date, year: bool = True) -> str:
    """One date format everywhere: "31 Dec" or "31 Dec 2026"."""
    return f"{value.day} {MONTH_ABBR[value.month - 1]}" + (f" {value.year}" if year else "")


def human_time(stamp: str) -> str:
    """'2026-12-26T22:54:10Z' as '26 Dec 2026, 22:54 UTC'."""
    try:
        return f"{human_day(dt.date.fromisoformat(stamp[:10]))}, {stamp[11:16]} UTC"
    except ValueError:
        return f"{stamp[:16].replace('T', ' ')} UTC"


def updated_time(generated_at: str) -> str:
    """The build time as a <time> element: full ISO value for machines, "26 Dec 2026, 22:54 UTC" for people."""
    return f'<time datetime="{html.escape(generated_at, quote=True)}">{human_time(generated_at)}</time>'


# --------------------------------------------------------------------------- #
# Headline numbers: the one place the figures Radar quotes are defined
# --------------------------------------------------------------------------- #


# The issues Radar calls "free beginner issues" (listed, beginner label, project in the scan). Defined with
# the page helpers so the project pages and the yearly report count the same issues as everything here.
free_beginner_issues = page_common.free_beginner_issues
startable_issues = page_common.startable_issues


def headline_numbers(
    repositories: Mapping[str, Any], issues: list[dict[str, Any]], generated_at: str
) -> dict[str, Any]:
    """The figures every surface prints (README, home, stats, about, llms.txt, feeds, link previews).

    Every listed issue already passed the checks in "How issues are selected": open, nobody assigned,
    no open or merged pull request linked, nobody holding a claim, not said to be done, updated in the last
    180 days, from an active project that takes pull requests from outside its team. On top of that:

    - ``beginner``: listed issues with a beginner label ("free beginner issues"), the headline number;
    - ``beginner_projects``: projects with at least one of them;
    - ``issues``: listed issues of any level (beginner plus help wanted);
    - ``projects``: projects with at least one listed issue;
    - ``checked``: when the listed issues were last checked against GitHub (the last recheck, or the
      scan's ``generated_at`` when there has been none since), and ``checked_text`` / ``checked_day``
      for people ("25 Dec 2026, 22:54 UTC", "25 Dec").

    Pages, the README and the feeds read these instead of counting for themselves, and
    scripts/test_headline.py fails if two surfaces print different figures.
    """
    listed = [issue for issue in issues if issue.get("repo") in repositories]
    beginner = free_beginner_issues(repositories, listed)
    day = dt.date.fromisoformat(generated_at[:10])
    return {
        "beginner": len(beginner),
        "beginner_projects": len({issue["repo"] for issue in beginner}),
        "help_wanted": sum(1 for issue in listed if issue.get("level") == "help-wanted"),
        "issues": len(listed),
        "projects": len({issue["repo"] for issue in listed}),
        "checked": generated_at,
        "checked_text": human_time(generated_at),
        "checked_day": human_day(day, year=False),
    }


# The sentences that print the numbers live with the page helpers so the hub pages can use them too.
headline_sentence = page_common.headline_sentence


def page_header(title: str, subtitle: str, generated_at: str, extra: str = "", *, legend: bool = True) -> str:
    return (
        f"# {title}\n\n"
        f"{subtitle}\n\n"
        + (f"{extra}\n\n" if extra else "")
        + f"> Updated automatically on **{generated_at[:16].replace('T', ' ')} UTC**. "
        "Every issue listed here was open, unassigned and without an open or merged pull request when it was "
        "collected. Always read the issue and the project's contributing guide before you start.\n>\n"
        f"> Prefer filters and search? Use the [website]({SITE_URL}). "
        "New here? Start with the [guide](../../guide/README.md).\n\n"
        + (
            "**Legend:** 🟢 beginner label · 🟡 help wanted · 💬 comments · ⚠️ AI restricted · 🤖 disclose AI use · "
            "📄 AI policy · ✍️ CLA required · 🔏 DCO sign-off · 📘 contributing guide. "
            "Notes are detected automatically; [how to read them](../../guide/06-rules-before-you-start.md).\n\n"
            if legend
            else ""
        )
    )


# XML 1.0 forbids most C0 control characters; ElementTree writes them as-is,
# so one stray \x0b in an issue title would make the whole feed unparseable.
_XML_ILLEGAL_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _xml_text(value: str) -> str:
    return _XML_ILLEGAL_CHARS.sub("", value)


# refresh.yml rebuilds the feeds whenever it has checked the listed issues again, which it is due to do
# 50 minutes after the last check. Two hours lets a reader come back after a check without asking for
# the same feed over and over.
FEED_TTL_MINUTES = 120


FEED_ITEMS = 50  # newest issues per RSS feed


def _build_rss_tree(
    title: str,
    slug: str,
    items: list[dict[str, Any]],
    repositories: dict[str, Any],
    generated_at: str,
    feed_url_prefix: str,
    page_url_segment: str,
    channel_link: str | None = None,
    description: str | None = None,
) -> ET.ElementTree:
    """Build an RSS tree for one feed (shared by language and topic feeds).

    `feed_url_prefix` is "" for language feeds and "topics/" for topic feeds.
    `page_url_segment` is "by-language" or "by-topic" for the fallback channel link, used when
    no static beginner page exists (empty feeds keep pointing at the markdown list).
    """
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = f"{title} beginner issues"
    ET.SubElement(channel, "language").text = "en"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(iso_to_datetime(generated_at))
    ET.SubElement(channel, "ttl").text = str(FEED_TTL_MINUTES)
    ET.SubElement(
        channel,
        f"{{{ATOM_NAMESPACE}}}link",
        {
            "href": f"{SITE_URL}feeds/{feed_url_prefix}{slug}.xml",
            "rel": "self",
            "type": "application/rss+xml",
        },
    )
    ET.SubElement(channel, "link").text = (
        channel_link
        or f"https://github.com/TanbirRamim/open-source-radar/blob/main/issues/{page_url_segment}/{slug}.md"
    )
    ET.SubElement(channel, "description").text = (
        description or f"Recently created beginner-friendly issues for {title}."
    )

    for issue in items[:FEED_ITEMS]:
        item = ET.SubElement(channel, "item")
        # Collapse whitespace first so a stray \x0b between words becomes a space, not a glued word.
        ET.SubElement(item, "title").text = _xml_text(_display_title(issue["title"]))
        ET.SubElement(item, "link").text = issue["url"]
        ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = issue["url"]
        created = dt.datetime.fromisoformat(issue["created"]).replace(tzinfo=dt.UTC)
        ET.SubElement(item, "pubDate").text = format_datetime(created)
        labels = [_xml_text(label) for label in issue.get("labels", [])]
        description = f"{issue['repo']} · {format_stars(repositories[issue['repo']]['stars'])} stars"
        if labels:
            description += f" · {', '.join(labels)}"
        ET.SubElement(item, "description").text = description
        for label in labels:
            ET.SubElement(item, "category").text = label

    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    return tree


# refresh.yml has a slot every half hour, so a last check older than this means many runs in a row
# failed or never started. Same limit and wording as the stale note in site/assets/app.js and i18n.js.
STALE_AFTER_HOURS = 6
STALE_NOTE = "This data may be out of date."
# The page is static, so "now" is only known in the browser. The script reads the build time from
# the <time> element, which keeps the generated HTML the same for the same generated_at.
# A missing or broken date gives no warning instead of a wrong one. Used by the feed index, the
# beginner pages and the beginner hub, so all of them warn at the same age.
STALE_NOTE_SCRIPT = [
    '  <script id="stale-check">',
    "    (function () {",
    f"      var staleAfterMs = {STALE_AFTER_HOURS} * 60 * 60 * 1000;",
    '      var time = document.querySelector("main time[datetime]");',
    '      var at = time ? Date.parse(time.getAttribute("datetime")) : NaN;',
    "      if (isNaN(at) || Date.now() - at <= staleAfterMs) return;",
    '      var note = document.createElement("strong");',
    '      note.className = "stale-note";',
    f"      note.textContent = {json.dumps(STALE_NOTE)};",
    '      time.parentNode.append(" ", note);',
    "    })();",
    "  </script>",
]

# The feed index, the beginner pages and the stats page show only the date; how old it is can only be computed
# in the browser. It reads the first <time datetime> inside <main>, so on every page that uses it
# the Updated stamp has to come before any other <time> (the tests pin that). Like
# STALE_NOTE_SCRIPT this keeps the generated HTML identical for the same generated_at, and it
# recomputes so a page left open in a tab does not keep saying "5 hours ago" all day.
# Monthly stats snapshots leave it out: they are kept as they were.
AGE_HINT_SCRIPT = [
    '  <script id="age-hint">',
    "    (function () {",
    '      var time = document.querySelector("main time[datetime]");',
    '      var at = time ? Date.parse(time.getAttribute("datetime")) : NaN;',
    "      if (isNaN(at)) return;",
    '      var hint = document.createElement("span");',
    '      hint.className = "age-hint";',
    # Same wording as dataAge in site/assets/app.js: "1 day ago", never "yesterday", and a
    # clock up to ten minutes behind reads "this minute" instead of "in 3 minutes". Further behind, no age
    # would be true, and the date stands alone.
    '      var rtf = new Intl.RelativeTimeFormat("en", { numeric: "always" });',
    "      function write() {",
    "        var minutes = Math.floor((Date.now() - at) / 60000);",
    '        var pair = minutes < 1 ? null : minutes < 60 ? [-minutes, "minute"] : minutes < 1440 ? ',
    '          [-Math.floor(minutes / 60), "hour"] : [-Math.floor(minutes / 1440), "day"];',
    '        var age = pair ? rtf.format(pair[0], pair[1]) : "this minute";',
    '        hint.textContent = minutes < -10 ? "" : " (" + age + ")";',
    "      }",
    "      write();",
    "      time.after(hint);",
    "      setInterval(write, 60000);",
    "    })();",
    "  </script>",
]


def render_language_feeds(
    languages: dict[str, str],
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
    config: dict[str, Any],
    numbers: Mapping[str, Any] | None = None,
    *,
    digest: bool = False,
) -> None:
    """Write the RSS feeds and their index page. ``numbers`` is headline_numbers() (worked out here if not given).

    ``digest`` says whether data/digests has a saved week, so the index can link the digest page.
    """
    if numbers is None:
        numbers = headline_numbers(repositories, issues, generated_at)
    ET.register_namespace("atom", ATOM_NAMESPACE)
    feeds_dir = ROOT / "site" / "feeds"
    feeds_dir.mkdir(parents=True, exist_ok=True)

    # Group the beginner issues once; the <head> autodiscovery links and the feeds both use them.
    # A feed is a list of things to start on, so it skips projects whose team takes you in first.
    beginner = free_beginner_issues(repositories, startable_issues(repositories, issues))
    beginner.sort(key=lambda issue: issue["created"], reverse=True)
    language_issues = {
        language: [issue for issue in beginner if repositories[issue["repo"]]["language"] == language]
        for language in languages
    }
    topic_issues = {
        slug: [issue for issue in beginner if slug in repositories[issue["repo"]]["buckets"]]
        for slug in config["topics"]
    }

    # One feed across every language, so the home page can offer a single subscribe link.
    feeds = [("All", "all.xml", beginner)]
    feeds += [(language, f"{slug}.xml", language_issues[language]) for language, slug in languages.items()]
    feeds += [(b["title"], f"topics/{slug}.xml", topic_issues[slug]) for slug, b in config["topics"].items()]
    autodiscovery_links = [
        f'  <link rel="alternate" type="application/rss+xml" '
        f'title="{html.escape(title)} beginner issues" href="{href}">'
        for title, href, items in feeds
        if items
    ]

    # Share previews (Slack, Mastodon, X) need their own description and URL; without them
    # a pasted /feeds/ link showed only the bare "RSS feeds" title.
    feed_count = sum(1 for _, _, items in feeds if items)
    feed_url = f"{SITE_URL}feeds/"
    feed_description = (
        f"{feed_count} RSS feeds of beginner-friendly open source issues, one per language and topic, each with "
        f"its newest {FEED_ITEMS} issues. Paste a feed link into any RSS reader to see new good first issues as "
        "they open."
    )
    feed_index = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        '  <link rel="icon" href="../assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        '  <link rel="stylesheet" href="../assets/style.css">',
        "  <title>Beginner issue RSS feeds | Open Source Radar</title>",
        f'  <meta name="description" content="{feed_description}">',
        "  "
        + page_common.ld_json(
            page_common.page_node(
                feed_url,
                "Beginner issue RSS feeds | Open Source Radar",
                html.unescape(feed_description),
                breadcrumbs=[("Open Source Radar", SITE_URL), ("RSS feeds", feed_url)],
            ),
            *SITE_NODES,
        ),
        f'  <link rel="canonical" href="{feed_url}">',
        '  <meta property="og:title" content="Beginner issue RSS feeds">',
        f'  <meta property="og:description" content="{feed_description}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{feed_url}">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        *OG_IMAGE_META,
        '  <meta name="twitter:card" content="summary_large_image">',
        # Theme, site.js and i18n.js, shared with every page (scripts/chrome.py).
        chrome.marker("head"),
        *autodiscovery_links,
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="issues"),
        '  <main class="wrap" id="main">',
        '    <section class="hero">',
        "      <h1>Beginner issue RSS feeds</h1>",
        '      <p class="lede">Subscribe to RSS feeds by language or topic to discover new '
        "beginner-friendly open source issues. Copy a feed link into your RSS or feed reader "
        "to subscribe.</p>",
        f'      <p><a href="all.xml">All beginner issues</a>, every language. Radar lists '
        f"{headline_sentence(numbers, when='')} right now, and each feed holds the newest {FEED_ITEMS}.</p>",
        *(
            [
                '      <p><a href="../digest/">Weekly digest</a>: a short list of fresh beginner issues '
                'every week, also as a <a href="digest.xml">feed</a>.</p>'
            ]
            if digest
            else []
        ),
        "      <h2>Feeds by language</h2>",
        "      <ul>",
    ]

    _build_rss_tree(
        title="All",
        slug="all",
        items=beginner,
        repositories=repositories,
        generated_at=generated_at,
        feed_url_prefix="",
        page_url_segment="",
        channel_link=SITE_URL,
        description=f"The newest of the {headline_sentence(numbers)}, on Open Source Radar.",
    ).write(feeds_dir / "all.xml", encoding="utf-8", xml_declaration=True)

    for language, slug in languages.items():
        beginner_issues = language_issues[language]
        if beginner_issues:
            # Empty feeds stay on disk for existing subscribers but are not listed.
            feed_index.append(f'        <li><a href="{slug}.xml">{language} ({len(beginner_issues)})</a></li>')

        tree = _build_rss_tree(
            title=language,
            slug=slug,
            items=beginner_issues,
            repositories=repositories,
            generated_at=generated_at,
            feed_url_prefix="",
            page_url_segment="by-language",
            channel_link=f"{SITE_URL}beginner/{slug}/" if beginner_issues else None,
        )
        tree.write(
            feeds_dir / f"{slug}.xml",
            encoding="utf-8",
            xml_declaration=True,
        )

    topic_rows = []
    topics_dir = feeds_dir / "topics"
    topics_dir.mkdir(parents=True, exist_ok=True)
    for slug, bucket in config["topics"].items():
        subset = topic_issues[slug]

        if subset:
            topic_rows.append((bucket["title"], slug, len(subset)))

        tree = _build_rss_tree(
            title=bucket["title"],
            slug=slug,
            items=subset,
            repositories=repositories,
            generated_at=generated_at,
            feed_url_prefix="topics/",
            page_url_segment="by-topic",
            channel_link=f"{SITE_URL}beginner/topic/{slug}/" if subset else None,
        )
        tree.write(topics_dir / f"{slug}.xml", encoding="utf-8", xml_declaration=True)

    feed_index.extend(
        [
            "      </ul>",
            "      <h2>Feeds by topic</h2>",
            "      <ul>",
        ]
    )
    for title, slug, count in topic_rows:
        feed_index.append(f'        <li><a href="topics/{slug}.xml">{title} ({count})</a></li>')
    feed_index.extend(
        [
            "      </ul>",
            f"      <p>Updated {updated_time(generated_at)}.</p>",
            "    </section>",
            *STALE_NOTE_SCRIPT,
            *AGE_HINT_SCRIPT,
            chrome.marker("next", "    ", kind="feeds"),
            "  </main>",
            chrome.marker("footer"),
            "</body>",
            "</html>",
        ]
    )
    (feeds_dir / "index.html").write_text(
        "\n".join(feed_index) + "\n",
        encoding="utf-8",
    )


# What /session/ reads when it deals issues: dealIssues() in site/assets/session.js, and score(),
# mergeHealth() and heldBackFromPicks() in site/assets/pick.js. A field they start reading has to be added here as well;
# scripts/site_session.test.mjs fails when an issue scores differently from this file than from issues.json.
SESSION_ISSUE_FIELDS = ("repo", "number", "title", "level", "comments", "created", "maintainer_replied", "closed_pr")
SESSION_REPO_FIELDS = ("language", "contributing", "pr_access")
SESSION_REPO_PARTS = {
    "external_prs": (
        "capped",
        "lands_elsewhere",
        "merged_in_window",
        "created_in_window",
        "median_time_to_merge_hours",
        "outside_authors",
        "outside_openers",
        "typical_merge_hours",
    ),
    "policy": ("ai",),
}


def session_payload(generated_at: str, repositories: dict[str, Any], issues: list[dict[str, Any]]) -> dict[str, Any]:
    """Every beginner issue and its project, cut down to what /session/ reads, in the shape of issues.json."""
    dealt = []
    for issue in issues:
        if issue["level"] != "beginner":
            continue
        slim = {key: issue[key] for key in SESSION_ISSUE_FIELDS if key in issue}
        # The score only asks whether a label marks documentation work, so the other labels stay out.
        docs_labels = [label for label in issue.get("labels") or [] if _DOCS_LABEL.search(label)]
        if docs_labels:
            slim["labels"] = docs_labels
        dealt.append(slim)
    projects = {}
    for name in sorted({issue["repo"] for issue in dealt}):
        repo = repositories[name]
        slim = {key: repo[key] for key in SESSION_REPO_FIELDS if key in repo}
        for part, keys in SESSION_REPO_PARTS.items():
            if isinstance(repo.get(part), dict):
                slim[part] = {key: repo[part][key] for key in keys if key in repo[part]}
        projects[name] = slim
    return {"generated_at": generated_at, "repositories": projects, "issues": dealt}


def render(config: dict[str, Any]) -> None:
    payload = read_json(ISSUES_PATH, None)
    if not payload:
        raise SystemExit("data/issues.json is missing; run `radar.py fetch` first.")
    repositories = payload["repositories"]
    issues = payload["issues"]
    scanned_at = payload["generated_at"]
    # Scored again from the same data and date, so data committed before a formula change (or before
    # the score existed) deploys with the current formula, and the site always matches the docs.
    # Outside-PR numbers counted under older OUTSIDE_PR_RULES get no score until the next refresh.
    add_welcome_scores(repositories, issues, scanned_at)
    # What the last recheck found taken leaves every page, feed, count and data file from here on, and
    # the time of that recheck is the "last checked" time they print. The scores above keep the scan's
    # view, so a badge doesn't move every time an issue is taken.
    taken = read_taken(scanned_at, issues)
    payload = without_taken(payload, taken)
    looks = last_looks(repositories, payload["repositories"], scanned_at, taken["checked_at"])
    repositories = payload["repositories"]
    issues = payload["issues"]
    generated_at = payload["checked_at"]
    headline = headline_numbers(repositories, issues, generated_at)
    global RADAR_STARS
    RADAR_STARS = payload.get("radar_stars") if isinstance(payload.get("radar_stars"), int) else None
    limit = config["issues"]["max_per_page"]
    languages: dict[str, str] = config["languages"]

    digest_weeks = load_digests()
    render_language_feeds(languages, repositories, issues, generated_at, config, headline, digest=bool(digest_weeks))

    by_language_dir = ROOT / "issues" / "by-language"
    by_topic_dir = ROOT / "issues" / "by-topic"
    for directory in (by_language_dir, by_topic_dir):
        directory.mkdir(parents=True, exist_ok=True)
        for old in directory.glob("*.md"):
            old.unlink()

    language_rows = []
    for language, slug in languages.items():
        subset = [issue for issue in issues if repositories[issue["repo"]]["language"] == language]
        if not subset:
            # languages/*.md links here, so keep the page even when a refresh finds nothing
            body = page_header(
                f"{language} issues",
                f"No open {language} issues right now. The list changes through the day, so check back soon. "
                "Meanwhile, [all languages](../README.md#by-language) has plenty.",
                generated_at,
                quickstart_link(language, slug),
                legend=False,
            )
            (by_language_dir / f"{slug}.md").write_text(body + "\n", encoding="utf-8")
            continue
        repo_count = len({issue["repo"] for issue in subset})
        beginner = sum(1 for issue in subset if issue["level"] == "beginner")
        feed_link = f"[RSS feed]({SITE_URL}feeds/{slug}.xml)"
        quickstart = quickstart_link(language, slug)
        if quickstart:
            feed_link = f"{quickstart} · {feed_link}"
        body = page_header(
            f"{language} issues",
            f"**{len(subset)}** open issues ({beginner} labeled for beginners) across **{repo_count}** "
            f"active {language} projects.",
            generated_at,
            feed_link,
        ) + issue_table(subset, repositories, limit)
        if len(subset) > limit:
            body += f"\n\nShowing the {limit} most recently updated. See all {len(subset)} on the website."
        (by_language_dir / f"{slug}.md").write_text(body + "\n", encoding="utf-8")
        language_rows.append((language, slug, len(subset), beginner, repo_count))

    topic_rows = []
    for slug, bucket in config["topics"].items():
        subset = [issue for issue in issues if slug in repositories[issue["repo"]]["buckets"]]
        if not subset:
            continue
        repo_count = len({issue["repo"] for issue in subset})
        beginner = sum(1 for issue in subset if issue["level"] == "beginner")
        body = page_header(
            f"{bucket['title']} issues",
            f"**{len(subset)}** open issues ({beginner} labeled for beginners) across **{repo_count}** projects "
            f"tagged with topics like {', '.join('`' + k.rstrip('*') + '`' for k in bucket['keywords'][:6])}.",
            generated_at,
        ) + issue_table(subset, repositories, limit)
        if len(subset) > limit:
            body += f"\n\nShowing the {limit} most recently updated. See all {len(subset)} on the website."
        (by_topic_dir / f"{slug}.md").write_text(body + "\n", encoding="utf-8")
        topic_rows.append((bucket["title"], slug, len(subset), beginner, repo_count))

    language_rows.sort(key=lambda row: row[2], reverse=True)
    topic_rows.sort(key=lambda row: row[2], reverse=True)
    index = [
        "# Issue index",
        "",
        page_common.headline_paragraph(headline, bold=True),
        "",
        "Looking for a project rather than an issue? See the [projects directory](../projects/README.md).",
        "",
        "## By language",
        "",
        "| Language | Issues | Beginner | Projects |",
        "| --- | ---: | ---: | ---: |",
        *[
            f"| [{name}](by-language/{slug}.md) | {count} | {beg} | {projects} |"
            for name, slug, count, beg, projects in language_rows
        ],
        "",
        "## By topic",
        "",
        "| Topic | Issues | Beginner | Projects |",
        "| --- | ---: | ---: | ---: |",
        *[
            f"| [{name}](by-topic/{slug}.md) | {count} | {beg} | {projects} |"
            for name, slug, count, beg, projects in topic_rows
        ],
        "",
    ]
    (ROOT / "issues" / "README.md").write_text("\n".join(index), encoding="utf-8")

    render_projects(repositories, issues, config, generated_at)
    update_readme_stats(headline, language_rows, topic_rows, left_out=payload.get("left_out"))
    picture = render_scope(repositories, issues, headline)
    # Only link feeds that the feed index lists; the others are empty.
    startable = startable_issues(repositories, issues)
    feed_languages = {repositories[issue["repo"]]["language"] for issue in startable if issue["level"] == "beginner"}
    # Repos can carry buckets that are no longer configured topics; those have no feed file.
    feed_topic_slugs = {
        bucket
        for issue in startable
        if issue["level"] == "beginner"
        for bucket in repositories[issue["repo"]]["buckets"]
        if bucket in config["topics"]
    }

    site_payload = {
        **payload,
        "language_slugs": {language: slug for language, slug in languages.items() if language in feed_languages},
        "quickstart_slugs": {
            language: QUICKSTART_ALIASES.get(slug, slug)
            for language, slug in languages.items()
            if quickstart_link(language, slug)
        },
        "topic_feed_slugs": sorted(feed_topic_slugs),
        "topic_titles": {slug: bucket["title"] for slug, bucket in config["topics"].items()},
        "welcome_weights": WELCOME_WEIGHTS,
        # The figures every page and the README quote (headline_numbers), so a reuser can quote them too.
        "headline": {key: headline[key] for key in ("beginner", "beginner_projects", "issues", "projects", "checked")},
    }
    write_json(SITE_DATA_PATH, site_payload, compact=True)
    # The list the pages were built with, next to the data. The next recheck run and the deploy after a merge
    # read it back from the live site (scripts/refresh.py), so the hourly list needs no commit.
    write_json(SITE_DATA_PATH.with_name("taken.json"), taken, compact=True)
    # The names of the listed projects on their own, for pages that only need to know whether a repository
    # is on Radar (the "On Radar" chips on /contributor/), plus the page slugs of the languages and topics
    # that have at least one listed issue, so the 404 page can turn a gone /beginner/<slug>/ into an /issues/
    # filter. A language with no issues has no option in the /issues/ dropdown, which would drop the filter
    # and show everything, so it's left out. "pages" is the folder under /p/ of each project that has a page
    # of its own in this render, so a chip can go there and never to a page that doesn't exist.
    # About 1.5% of issues.json; not data/repos.json, the discovery list.
    issue_repos = [repositories[issue["repo"]] for issue in issues]
    issue_languages = {repo["language"] for repo in issue_repos}
    issue_topics = {bucket for repo in issue_repos for bucket in repo["buckets"]}
    write_json(
        SITE_DATA_PATH.with_name("listed.json"),
        {
            "generated_at": scanned_at,
            "checked_at": generated_at,
            "repos": sorted(repositories),
            "added": added.read(ADDED_PATH).names if "added" in config else [],
            "pages": sorted(page_projects.folder(name) for name in project_page_names(repositories, issues)),
            "languages": {slug: language for language, slug in languages.items() if language in issue_languages},
            "topics": {slug: topic["title"] for slug, topic in config["topics"].items() if slug in issue_topics},
        },
        compact=True,
    )
    # /session/ deals beginner issues and reads a few fields of each, so it gets a file of its own instead
    # of all of issues.json: about a fifth of the size.
    # It deals by the time of the scan. With the time of the last recheck an issue would pass an age limit of
    # the score in between, and a link that a group shares would deal other issues although none was taken.
    write_json(
        SITE_DATA_PATH.with_name("session.json"), session_payload(scanned_at, repositories, issues), compact=True
    )
    page_slugs = render_language_pages(
        {language: slug for language, slug in languages.items() if language in feed_languages},
        repositories,
        issues,
        generated_at,
    )
    topic_page_slugs = render_topic_pages(
        {slug: config["topics"][slug]["title"] for slug in feed_topic_slugs}, repositories, issues, generated_at
    )
    kind_pages = render_kind_pages(repositories, issues, generated_at)
    triage_count = render_triage_page(repositories, issues)
    # Programs first: the GSoC page and the beginner hub link to /programs/ when it exists.
    programs = render_programs(generated_at)
    gsoc_count = render_gsoc_page(
        config.get("gsoc", {}).get("owners", []), issues, generated_at, repositories, programs=programs
    )
    language_pages = {slug: language for language, slug in languages.items() if slug in page_slugs}
    topic_pages = {slug: config["topics"][slug]["title"] for slug in topic_page_slugs}
    render_beginner_hub(
        language_pages,
        topic_pages,
        repositories,
        issues,
        generated_at,
        gsoc_count=gsoc_count,
        triage_count=triage_count,
        programs=programs,
        kind_pages=kind_pages,
    )
    # A recheck is not a scan: it commits nothing, and the first of them in a new month would otherwise
    # start that month's archive from the runner's checkout, to be replaced by the next full refresh. Nor does
    # the first scan of a month rewrite the month before: with kept projects, its pages say the older look.
    keep_month = taken["checked_at"] == scanned_at and generated_at[:7] == scanned_at[:7]
    stats = render_stats_page(
        repositories,
        issues,
        generated_at,
        headline,
        left_out=payload.get("left_out"),
        keep_month=keep_month,
    )
    stats_months = render_stats_archive() if stats else {}
    ranked = render_welcoming_page(repositories, issues, generated_at, languages)
    adopt_count = render_adopt_page(
        repositories, generated_at, config, project_pages=project_page_names(repositories, issues)
    )
    badge_count = render_badges(badge_names(repositories, generated_at, config))
    # The hub: home, events, learn, resources, stories, community (scripts/pages/). After the pages
    # they link to, so each can check what exists.
    hub_pages = pages.render_all(
        page_common.Context(
            root=ROOT,
            generated_at=generated_at,
            scanned_at=scanned_at,
            repositories=repositories,
            issues=issues,
            programs=load_programs(ROOT / "data" / "programs.json", latest_check_day(generated_at)),
            config=config,
            beginner_pages=language_pages_by_name(language_pages),
            headline=headline,
            scope=picture,
            looks=looks,
            listing_rules=listing_rules(config),
        )
    )
    render_digest(generated_at, digest_weeks)
    render_sitemap(
        query_only_languages(feed_languages, languages, page_slugs),
        generated_at,
        page_slugs,
        topic_page_slugs,
        kind_slugs=[*kind_pages, "triage"] if triage_count else kind_pages,
        gsoc=bool(gsoc_count),
        stats=stats,
        stats_months=stats_months,
        programs=programs,
        welcoming=ranked > 0,
        digest=bool(digest_weeks),
        hub_pages=[slug for slug in hub_pages if slug],
        contributor=contributor_page_ready(),
    )
    language_counts, topic_counts = beginner_page_counts(language_pages, topic_pages, repositories, issues)
    render_llms_txt(
        language_pages,
        topic_pages,
        headline,
        stats=stats,
        language_counts=language_counts,
        topic_counts=topic_counts,
        kind_pages=kind_pages,
        programs=programs,
        welcoming=ranked > 0,
        discovery=config.get("discovery"),
        hub_pages=hub_pages,
        config=config,
        contributor=contributor_page_ready(),
    )
    # Last, so the chrome only links pages that exist in the finished site.
    chrome.stamp_site(ROOT / "site")
    log(f"rendered {len(language_rows)} language pages and {len(topic_rows)} topic pages")
    scored = sum(1 for repo in repositories.values() if repo.get("welcome"))
    log(f"welcomeness: {scored} of {len(repositories)} projects scored, {badge_count} badges")
    log(f"adopt: {adopt_count} stalled pull requests on /adopt/")


def language_pages_by_name(language_pages: dict[str, str]) -> dict[str, str]:
    """{language: slug} for the beginner pages that were written (language_pages is {slug: language})."""
    return {language: slug for slug, language in language_pages.items()}


# Where the website lives. Every absolute link to it (canonical, Open Graph, JSON-LD, sitemap,
# robots.txt, feeds, llms.txt, the Markdown pages) is built from this. The static pages in site/,
# site/assets/badge.js and the docs repeat it, and scripts/test_site_url.py fails if they drift.
# Links between pages stay relative, so the site also works one folder down, the way GitHub Pages
# serves a project site (a fork, or this repo before the custom domain).
SITE_URL = "https://radar.tanbirramim.com/"
# Size and alt text of assets/og.png, so link previews render the large card
# straight away on every generated page (the home page has these too).
OG_IMAGE_META = (
    '  <meta property="og:image:width" content="1200">',
    '  <meta property="og:image:height" content="630">',
    '  <meta property="og:image:alt" content="Open Source Radar: find your next open source contribution.">',
)


# The social image for the pages about beginner issues (the beginner pages, the hub and /stats/): the
# scope without counts, so a committed PNG never states a stale number. The counts go in og:title and
# og:description instead, which every render rewrites. Made by `radar.py og-scope` (see scope_og_png).
OG_SCOPE_PATH = "assets/og-scope.png"
OG_SCOPE_META = (
    f'  <meta property="og:image" content="{SITE_URL}{OG_SCOPE_PATH}">',
    '  <meta property="og:image:width" content="1200">',
    '  <meta property="og:image:height" content="630">',
    '  <meta property="og:image:alt" content="The Radar scope: one dot for each free beginner issue, grouped by '
    'language and placed by age.">',
)


def preview_title(count: int, where: str, checked_day: str) -> str:
    """og:title with live numbers: '239 free beginner issues in Rust, checked 25 Dec'."""
    issues = "free beginner issue" if count == 1 else "free beginner issues"
    return f"{count:,} {issues} in {where}, checked {checked_day}"


def render_scope(repositories: dict[str, Any], issues: list[dict[str, Any]], numbers: Mapping[str, Any]) -> scope.Scope:
    """Write site/scope.svg and site/scope-dark.svg, the README hero and the embeddable image.

    Both are committed with the data (refresh.yml adds them), so the README always shows the last scan.
    """
    picture = scope.build(free_beginner_issues(repositories, issues), repositories, numbers["checked"])
    site = ROOT / "site"
    site.mkdir(parents=True, exist_ok=True)
    for theme, name in (("light", "scope.svg"), ("dark", "scope-dark.svg")):
        svg = scope.card(picture, beginner_projects=numbers["beginner_projects"], theme=theme)
        (site / name).write_text(svg, encoding="utf-8", newline="\n")
    return picture


CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def scope_og_png(chrome_path: str | None = None) -> Path:
    """Write site/assets/og-scope.png, the social image of the beginner pages, with headless Chrome.

    Run by hand (`radar.py og-scope`), not in CI: the image carries no counts, so it does not go stale
    when the data changes, and the deploy needs no browser. It uses the committed data for the dots and
    the site's own fonts.
    """
    payload = read_json(ISSUES_PATH, None)
    if not payload:
        raise SystemExit("data/issues.json is missing; run `radar.py fetch` first.")
    repositories, issues = payload["repositories"], payload["issues"]
    numbers = headline_numbers(repositories, issues, payload["generated_at"])
    picture = scope.build(free_beginner_issues(repositories, issues), repositories, payload["generated_at"])
    svg = scope.card(picture, beginner_projects=numbers["beginner_projects"], live=False)
    fonts = (ROOT / "site" / "assets" / "fonts").as_uri()
    page = (
        "<!doctype html><meta charset=utf-8><style>"
        f'@font-face{{font-family:"Schibsted Grotesk";src:url("{fonts}/schibsted-grotesk-latin.woff2");'
        "font-weight:400 900}"
        f'@font-face{{font-family:"JetBrains Mono";src:url("{fonts}/jetbrains-mono-latin.woff2");font-weight:100 800}}'
        "html,body{margin:0;width:1200px;height:630px;overflow:hidden}svg{display:block}</style>" + svg
    )
    chrome_path = chrome_path or os.environ.get("CHROME") or next((p for p in CHROME_PATHS if Path(p).exists()), None)
    if not chrome_path:
        raise SystemExit("Chrome not found; set CHROME to the browser binary.")
    out = ROOT / "site" / OG_SCOPE_PATH
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "og.html"
        html_path.write_text(page, encoding="utf-8")
        subprocess.run(
            [
                chrome_path,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--allow-file-access-from-files",
                f"--user-data-dir={tmp}/profile",
                "--virtual-time-budget=2000",
                f"--screenshot={out}",
                "--window-size=1200,630",
                html_path.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
    log(f"wrote {out.relative_to(ROOT)}")
    return out


LANGUAGE_PAGE_LIMIT = 50


def _comment_words(count: int) -> str:
    """'no comments yet', '1 comment' or 'N comments', so newcomers can spot untouched issues."""
    if not count:
        return "no comments yet"
    return "1 comment" if count == 1 else f"{count} comments"


def render_language_pages(
    languages: dict[str, str],
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
) -> list[str]:
    """Write site/beginner/<slug>/index.html: a static, crawlable page per language.

    The main site is filled in by JavaScript, so search engines see little of it. These pages
    carry a real title, description, Open Graph tags and the newest beginner issues as plain
    links. Returns the slugs written, for the sitemap.
    """
    written = []
    startable = startable_issues(repositories, issues)
    pages = {
        language: [
            issue
            for issue in startable
            if issue["level"] == "beginner" and repositories[issue["repo"]]["language"] == language
        ]
        for language in languages
    }
    with_page = project_page_names(repositories, issues)
    siblings = [
        (f"{language} ({len(pages[language])})", languages[language])
        for language in sorted(pages, key=str.lower)
        if pages[language]
    ]
    for language, slug in sorted(languages.items()):
        if _write_beginner_page(
            f"beginner/{slug}/",
            language,
            pages[language],
            {"language": language, "level": "beginner"},
            f"{slug}.xml",
            generated_at,
            ("Other languages", [(name, s) for name, s in siblings if s != slug]),
            _quickstart_file(slug),
            {name: repo["stars"] for name, repo in repositories.items() if "stars" in repo},
            project_pages=with_page,
        ):
            written.append(slug)
    return written


def render_topic_pages(
    topics: dict[str, str],
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
) -> list[str]:
    """Write site/beginner/topic/<slug>/index.html, the topic twin of render_language_pages.

    ``topics`` maps a configured topic slug to its title. Returns the slugs written.
    """
    written = []
    startable = startable_issues(repositories, issues)
    pages = {
        slug: [
            issue
            for issue in startable
            if issue["level"] == "beginner" and slug in repositories[issue["repo"]]["buckets"]
        ]
        for slug in topics
    }
    with_page = project_page_names(repositories, issues)
    siblings = [
        (f"{topics[slug]} ({len(pages[slug])})", slug)
        for slug in sorted(pages, key=lambda s: topics[s].lower())
        if pages[slug]
    ]
    for slug, title in sorted(topics.items()):
        if _write_beginner_page(
            f"beginner/topic/{slug}/",
            title,
            pages[slug],
            {"topic": slug, "level": "beginner"},
            f"topics/{slug}.xml",
            generated_at,
            ("Other topics", [(name, s) for name, s in siblings if s != slug]),
            stars={name: repo["stars"] for name, repo in repositories.items() if "stars" in repo},
            project_pages=with_page,
        ):
            written.append(slug)
    return written


# Keep the same non-code kinds and labels as the issue list's kind filter.
BEGINNER_KIND_NAMES = {
    "docs": "Documentation",
    "translation": "Translation",
    "design": "Design",
    "accessibility": "Accessibility",
    "tests": "Testing",
}
BEGINNER_KIND_MIN = 5


def render_kind_pages(repositories: dict[str, Any], issues: list[dict[str, Any]], generated_at: str) -> dict[str, int]:
    """Write a page for each non-code kind with enough beginner issues; return written counts."""
    beginner = free_beginner_issues(repositories, startable_issues(repositories, issues))
    pages = {kind: [issue for issue in beginner if issue.get("kind") == kind] for kind in BEGINNER_KIND_NAMES}
    eligible = {kind: items for kind, items in pages.items() if len(items) >= BEGINNER_KIND_MIN}
    with_page = project_page_names(repositories, issues)
    stars = {name: repo["stars"] for name, repo in repositories.items() if "stars" in repo}
    siblings = [(f"{BEGINNER_KIND_NAMES[kind]} ({len(items)})", kind) for kind, items in eligible.items()]
    written = {}
    for kind, items in pages.items():
        rel = f"beginner/{kind}/"
        if kind not in eligible:
            # An earlier render may have had enough issues; don't leave a stale kind page.
            (ROOT / "site" / rel / "index.html").unlink(missing_ok=True)
            continue
        if _write_beginner_page(
            rel,
            BEGINNER_KIND_NAMES[kind],
            items,
            {"kind": kind, "level": "beginner"},
            None,
            generated_at,
            ("Other kinds of work", [(name, slug) for name, slug in siblings if slug != kind]),
            stars=stars,
            project_pages=with_page,
        ):
            written[kind] = len(items)
    return written


def render_triage_page(repositories: dict[str, Any], issues: list[dict[str, Any]]) -> int:
    """Keep reproduction requests separate from the counts of issues labeled for beginners."""
    payload = read_json(TRIAGE_PATH, {})
    items = [item for item in payload.get("issues", []) if item["repo"] in repositories]
    rel = "beginner/triage/"
    if not items:
        (ROOT / "site" / rel / "index.html").unlink(missing_ok=True)
        return 0
    _write_beginner_page(
        rel,
        "Reproduce a bug",
        items,
        None,
        None,
        payload["generated_at"],
        stars={name: repo["stars"] for name, repo in repositories.items() if "stars" in repo},
        extra_link=("../../learn/why-contribute/", "Guide chapter 1: What counts as a contribution"),
        project_pages=project_page_names(repositories, issues),
    )
    return len(items)


def render_gsoc_page(
    owners: Iterable[str],
    issues: list[dict[str, Any]],
    generated_at: str,
    repositories: dict[str, Any] | None = None,
    *,
    programs: bool = False,
) -> int:
    """Write site/beginner/gsoc/index.html: beginner issues from recent Google Summer of Code orgs.

    ``owners`` is the GitHub owner list from config.toml [gsoc]. GSoC applicants are told to
    contribute before the org list goes out in late February, so this gives them a head start.
    Returns how many issues the page lists (0 means no page was written).
    """
    wanted = {owner.lower() for owner in owners}
    startable = startable_issues(repositories or {}, issues)
    items = [i for i in startable if i["level"] == "beginner" and i["repo"].split("/")[0].lower() in wanted]
    stars = {name: repo["stars"] for name, repo in (repositories or {}).items() if "stars" in repo}
    # Owners match case-insensitively above, so count them that way too: "apache/a" and "Apache/b"
    # are one org, shown with the spelling of its first issue.
    per_owner: dict[str, list] = {}
    for item in items:
        owner = item["repo"].split("/")[0]
        per_owner.setdefault(owner.lower(), [owner, 0])[1] += 1
    orgs = sorted(((name, count) for name, count in per_owner.values()), key=lambda p: (-p[1], p[0].lower()))
    if not _write_beginner_page(
        "beginner/gsoc/",
        "Google Summer of Code",
        items,
        None,
        None,
        generated_at,
        stars=stars,
        orgs=orgs,
        extra_link=("../../programs/#gsoc", "GSoC dates and deadlines") if programs else None,
        project_pages=project_page_names(repositories or {}, issues),
    ):
        return 0
    return len(items)


def _age_words(created: str, today: dt.date) -> str:
    """Plain-words age for static pages: "today", "yesterday", "5 days ago", "3 weeks ago", "2 months ago"."""
    days = max((today - dt.date.fromisoformat(created[:10])).days, 0)
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    if days < 365:
        return f"{min(days // 30, 11)} months ago"
    years = days // 365
    return "1 year ago" if years == 1 else f"{years} years ago"


BEGINNER_TITLE_MAX = 100


# GitHub shortcodes such as ":memo: " at the start of a title. GitHub draws them as emoji, but the
# pages would print the raw code, so they are dropped.
_LEADING_SHORTCODES = re.compile(r"^(?::[a-z0-9_+-]+:\s+)+")


def _github_owner_url(owner: str) -> str:
    return "https://github.com/" + urllib.parse.quote(owner, safe="")


def _display_title(title: str) -> str:
    """The title as the beginner pages show it: spaces collapsed, leading emoji shortcodes dropped."""
    title = " ".join(title.split())
    return _LEADING_SHORTCODES.sub("", title) or title


def _short_title(title: str) -> str:
    """Cut titles over BEGINNER_TITLE_MAX chars at a word boundary so one row doesn't fill the screen."""
    title = _display_title(title)
    if len(title) <= BEGINNER_TITLE_MAX:
        return title
    cut = title[: BEGINNER_TITLE_MAX - 1]
    # Only back up to a space when the cut lands mid-word, so a word that ends right at the limit stays.
    if " " in cut and title[BEGINNER_TITLE_MAX - 1] != " ":
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:-(") + "…"


def repo_link(name: str) -> str:
    """Escaped link to a repository on GitHub, the same markup on every page."""
    return f'<a href="https://github.com/{html.escape(name, quote=True)}">{html.escape(name)}</a>'


def project_link(name: str, up: str) -> str:
    """Link to a project's own page on Radar (/p/<owner>/<repo>/); GitHub when the name has no page."""
    slug = page_projects.page_slug(name)
    if not slug:
        return repo_link(name)
    return f'<a href="{up}{html.escape(slug, quote=True)}/">{html.escape(name)}</a>'


def project_page_names(repositories: Mapping[str, Any], issues: list[dict[str, Any]]) -> set[str]:
    """The projects that get a page under /p/ in this render (the same test as pages/projects.py)."""
    counts = page_projects.beginner_counts(issues, dict(repositories))
    return {name for name in counts if page_projects.has_page(name, counts)}


# The site and its maker, by the same @id as tanbirramim.com, in every JSON-LD graph radar.py writes itself.
SITE_NODES = (page_common.WEBSITE, page_common.MAKER)


def beginner_page_title(name: str, count: int) -> str:
    """'Python good first issues: 199 unclaimed | Open Source Radar', the count dropped for long names.

    ``name`` is already HTML-escaped. Search results cut titles at about 60 characters, and the words people
    type come first.
    """
    title = f"{name} good first issues: {count:,} unclaimed | Open Source Radar"
    if len(html.unescape(title)) > BEGINNER_TITLE_LIMIT:
        title = f"{name} good first issues | Open Source Radar"
    return title


BEGINNER_TITLE_LIMIT = 65


def _and_list(items: list[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _title_html(title: str) -> str:
    """Escape an issue title and show `backtick` spans as <code>, the way GitHub renders them."""
    parts = html.escape(title).split("`")
    if len(parts) < 3:
        return "`".join(parts)
    out = parts[0]
    # Pairs become code; an odd backtick left at the end (say, cut off by _short_title) stays as text.
    for i in range(1, len(parts) - 1, 2):
        out += f"<code>{parts[i]}</code>{parts[i + 1]}" if parts[i] else f"``{parts[i + 1]}"
    if len(parts) % 2 == 0:
        out += "`" + parts[-1]
    return out


# Same rule as isDocsIssue() in site/assets/pick.js, so the count matches the live ?signal=docs filter.
_DOCS_LABEL = re.compile(r"(^|[/:\s-])docs?(umentation)?($|[/:\s-])", re.IGNORECASE)


def _is_docs_issue(issue: dict) -> bool:
    return any(_DOCS_LABEL.search(label) for label in issue.get("labels") or [])


# Checked in this order, so an issue with several matching labels gets the more specific kind:
# "accessibility" + "docs" is accessibility work, "i18n" + "docs" is translation work.
_KIND_LABELS = (
    ("accessibility", re.compile(r"accessibility|\ba11y\b|\bwcag\b", re.IGNORECASE)),
    (
        "translation",
        re.compile(r"\btranslat(e|ions?)\b|\b(i18n|l10n)\b|locali[sz]ation|internationali[sz]ation", re.IGNORECASE),
    ),
    ("design", re.compile(r"(^|[/:]\s*)design(\s*/|$)|\b(ux|figma)\b", re.IGNORECASE)),
    ("docs", _DOCS_LABEL),
    ("tests", re.compile(r"(^|[/:=\s])((unit|e2e|integration)-)?test(s|ing)?($|[/:\s])", re.IGNORECASE)),
)
# "needs tests" or "requires design" is a step in the project's process, not the kind of work.
_PROCESS_LABEL = re.compile(r"\b(needs?|requires?|required)\b", re.IGNORECASE)
_KIND_TITLE = re.compile(r"\s*(?:(docs?)|tests?)(?:\([^)]*\))?:", re.IGNORECASE)
# "Translate `library/pwd.po`", "Translate to Farsi": translation work even when the project doesn't label
# it (CPython's docs translations do this). "Translator ..." or "translated ..." don't count.
_TRANSLATE_TITLE = re.compile(r"\s*translate\s", re.IGNORECASE)


def work_kind(labels: list[str], title: str) -> str:
    """docs, translation, design, accessibility, tests or code. Labels win over the title prefix."""
    usable = [label for label in labels if not NEGATION.search(label.lower())]
    for kind, pattern in _KIND_LABELS:
        for label in usable:
            if kind in ("design", "tests") and _PROCESS_LABEL.search(label):
                continue
            if pattern.search(label):
                return kind
    if match := _KIND_TITLE.match(title):
        return "docs" if match.group(1) else "tests"
    if _TRANSLATE_TITLE.match(title):
        return "translation"
    return "code"


def _opened_time(created: str, today: dt.date) -> str:
    """The "opened 3 weeks ago" age as a <time>; hovering shows the exact date (#936)."""
    stamp = html.escape(created, quote=True)
    return f'<time datetime="{stamp}" title="{stamp}">{_age_words(created, today)}</time>'


def _write_beginner_page(
    rel: str,
    label: str,
    items: list[dict[str, Any]],
    live_params: dict[str, str] | None,
    feed: str | None,
    generated_at: str,
    related: tuple[str, list[tuple[str, str]]] | None = None,
    quickstart: str | None = None,
    stars: dict[str, int] | None = None,
    orgs: list[tuple[str, int]] | None = None,
    extra_link: tuple[str, str] | None = None,
    project_pages: Iterable[str] = (),
) -> bool:
    """Write one static beginner page at site/<rel>index.html; False (and no file) if ``items`` is empty.

    ``related`` is (heading, [(label, slug), ...]) for sibling pages under the same parent folder,
    so a reader can hop from Python to Go without going back to the hub. Labels carry the issue count.
    ``quickstart`` is a languages/<name>.md file name to link next to the guide.
    ``stars`` maps repo name to star count, shown after the repo link so readers can tell
    a big, busy project from a small one before they click.
    ``live_params`` is the live site query that shows the same issues, or None if there is none.
    ``orgs`` is [(owner, issue count), ...], shown as a line under the lede so a reader can see
    which organizations the page covers without scrolling the list.
    ``extra_link`` is (href, text) for one more link at the front of the links line (GSoC dates).
    ``project_pages`` names the projects with a page under /p/ (project_page_names()): their name links
    there, so each project page is reachable from the beginner pages and not only from the /p/ index.
    """
    if not items:
        return False
    with_page = set(project_pages)
    items = sorted(items, key=lambda issue: issue["created"], reverse=True)
    up = "../" * rel.count("/")
    projects = len({issue["repo"] for issue in items})
    url = f"{SITE_URL}{rel}"
    # None when the live site has no filter for this page (GSoC), so we don't link to "these".
    # Relative, so the links follow the site to any host (and work in a local preview).
    # Straight to /issues/: the home page only forwards query strings there with JavaScript.
    live = f"{up}issues/?{urllib.parse.urlencode(live_params)}" if live_params else None
    docs_count = sum(1 for issue in items if _is_docs_issue(issue))
    docs_live = (
        f"{up}issues/?{urllib.parse.urlencode({**live_params, 'signal': 'docs'})}"
        if docs_count and live_params and not live_params.get("kind")
        else None
    )
    if rel == "beginner/gsoc/":
        chrome_next = chrome.marker("next", "    ", kind="beginner-gsoc")
    elif rel.startswith("beginner/topic/"):
        chrome_next = chrome.marker(
            "next", "    ", kind="beginner-topic", slug=rel.split("/")[2], docs="yes" if docs_count else None
        )
    elif rel == "beginner/triage/":
        chrome_next = chrome.marker("next", "    ", kind="learn")
    elif live_params and live_params.get("kind"):
        chrome_next = chrome.marker("next", "    ", kind="beginner-hub")
    else:
        chrome_next = chrome.marker("next", "    ", kind="beginner-language", lang=(live_params or {}).get("language"))
    name = html.escape(label)
    heading_name = name.lower() if live_params and live_params.get("kind") else name
    issue_word = "issue" if len(items) == 1 else "issues"
    # What people search for first ("python good first issues"), then the live count, which gives every page a
    # unique, current result line. Long names drop the count so the title fits a search result.
    title = beginner_page_title(name, len(items))
    project_word = "project" if projects == 1 else "projects"
    # A kind describes the work rather than the project itself.
    project_label = project_word if live_params and live_params.get("kind") else f"{label} {project_word}"
    # Issues opened in the last week get a "new" tag, so returning visitors spot what changed.
    generated = dt.datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    fresh = sum(scope.opened_in_last(scope.age_days(issue["created"], generated.date()), 7) for issue in items)
    # Nobody has replied yet, so these are the least likely to be taken already.
    quiet = sum(not issue.get("comments") for issue in items)
    description = html.escape(
        f"{len(items)} open, unclaimed good first {issue_word} from {projects} active {project_label}. "
        "Checked against GitHub through the day.",
        quote=True,
    )
    # Link previews (Discord, WhatsApp, LinkedIn) carry the live count and the day it was checked.
    preview = preview_title(len(items), label, human_day(generated.date(), year=False))
    preview_description = (
        f"From {projects} {project_word}, with {fresh} {'issue' if fresh == 1 else 'issues'} opened in the last 7 "
        "days. "
        "Each one is open, has nobody assigned and no linked pull request. Radar checks them against GitHub "
        "again through the day."
    )
    heading = f"Beginner {heading_name} issues"
    page_name = f"Beginner {label} issues"
    request = "labeled for newcomers"
    how_to = how_to_line(up)
    if rel == "beginner/triage/":
        # A request for a reproduction need not carry a beginner label or call for a pull request.
        heading = page_name = name
        title = f"{name} | Open Source Radar"
        preview = f"{name} · {len(items)} open {issue_word}"
        project_label = project_word
        request = "asking for a reproduction"
        description = f"{len(items)} open {issue_word} {request} in {projects} active {project_word}."
        preview_description = description
        how_to = (
            '      <p class="how-to">To reproduce a bug, try the reported steps in software you already use '
            "and see if the same problem happens. Check the latest comments first, then share your version, "
            "the shortest steps, what you expected and what happened.</p>"
        )

    def title_link(issue: dict[str, Any]) -> str:
        full = _display_title(issue["title"])
        short = _short_title(issue["title"])
        tip = f' title="{html.escape(full, quote=True)}"' if short != full else ""
        return f'<a href="{html.escape(issue["url"], quote=True)}"{tip}>{_title_html(short)}</a>'

    def facts(issue: dict[str, Any], with_repo: bool) -> str:
        bits = []
        if with_repo:
            bits.append(project_link(issue["repo"], up) if issue["repo"] in with_page else repo_link(issue["repo"]))
        if with_repo and stars and issue["repo"] in stars:
            bits.append(f"{format_stars(stars[issue['repo']])} stars")
        bits.append("opened " + _opened_time(issue["created"], generated.date()))
        bits.append(_comment_words(issue.get("comments", 0)))
        return "".join(f"<span>{bit}</span>" for bit in bits)

    # One row per project, newest first; a project's other issues fold under its row, so one busy
    # project doesn't fill the page.
    groups: dict[str, list[dict[str, Any]]] = {}
    for issue in items[:LANGUAGE_PAGE_LIMIT]:
        groups.setdefault(issue["repo"], []).append(issue)
    rows = []
    for repo, group in groups.items():
        lead, others = group[0], group[1:]
        owner = html.escape(urllib.parse.quote(repo.split("/", 1)[0]), quote=True)
        rows.append(
            f'      <li class="irow"><img class="irow-owner" src="https://avatars.githubusercontent.com/{owner}?s=64" '
            'alt="" width="32" height="32" loading="lazy" decoding="async">'
            f'<div class="irow-main"><p class="irow-title">{title_link(lead)}</p>'
            f'<p class="meta irow-meta">{facts(lead, True)}</p>'
            + (
                f'<details class="irow-fold"><summary>+{len(others)} more from this project</summary>'
                '<ul class="irow-sub" role="list">'
                if others
                else "</div></li>"
            )
        )
        if others:
            rows += [
                f'      <li><p class="irow-title">{title_link(issue)}</p>'
                f'<p class="meta irow-meta">{facts(issue, False)}</p></li>'
                for issue in others
            ]
            rows.append("      </ul></details></div></li>")
    structured = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": f"{url}#page",
        "name": page_name,
        "url": url,
        "description": html.unescape(description),
        "inLanguage": "en",
        "dateModified": generated_at,
        # Joined to the site and its maker by @id (both nodes are in the graph below).
        "isPartOf": {"@id": page_common.WEBSITE["@id"]},
        "publisher": {"@id": page_common.MAKER["@id"]},
        "breadcrumb": page_common.breadcrumb_list(
            [
                ("Open Source Radar", SITE_URL),
                ("Beginner issues", f"{SITE_URL}beginner/"),
                (page_name, url),
            ]
        ),
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(items),
            "itemListElement": [
                {"@type": "ListItem", "position": n, "url": issue["url"], "name": _display_title(issue["title"])}
                for n, issue in enumerate(items[:LANGUAGE_PAGE_LIMIT], 1)
            ],
        },
    }
    # "</" inside a title must not close the script element early (ld_json escapes it).
    json_ld = page_common.ld_json({k: v for k, v in structured.items() if k != "@context"}, *SITE_NODES)
    page = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{title}</title>",
        f'  <meta name="description" content="{description}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{html.escape(preview, quote=True)}">',
        f'  <meta property="og:description" content="{html.escape(preview_description, quote=True)}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{url}">',
        *OG_SCOPE_META,
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <meta name="twitter:title" content="{html.escape(preview, quote=True)}">',
        *(
            [
                f'  <link rel="alternate" type="application/rss+xml" title="{name} beginner issues" '
                f'href="{up}feeds/{feed}">'
            ]
            if feed
            else []
        ),
        f'  <link rel="icon" href="{up}assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        f'  <link rel="stylesheet" href="{up}assets/style.css">',
        f"  {json_ld}",
        chrome.marker("head"),
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="issues"),
        '  <main class="wrap" id="main">',
        # The way back used to sit only under the 50 rows; put it on top too.
        '    <nav class="crumbs" aria-label="Breadcrumb">'
        f'<a href="{up}">Open Source Radar</a> <span aria-hidden="true">›</span> '
        f'<a href="{up}beginner/">Beginner issues</a> <span aria-hidden="true">›</span> '
        f'<span aria-current="page">{name}</span></nav>',
        '    <section class="hero">',
        f"      <h1>{heading}</h1>",
        f'      <p class="lede">{len(items)} open, unclaimed {issue_word} {request} in {projects} '
        f"active {html.escape(project_label)}"
        + (f", {quiet} with no comments yet" if quiet else "")
        + (f", {fresh} opened in the last 7 days" if fresh else "")
        + f". Updated {updated_time(generated_at)}.</p>",
        how_to,
        *(
            [
                '      <p class="muted">Orgs: '
                + " · ".join(
                    # Percent-encode the owner for the URL path, then escape for the attribute.
                    f'<a href="{html.escape(_github_owner_url(owner), quote=True)}">{html.escape(owner)}</a> ({count})'
                    for owner, count in orgs
                )
                + "</p>"
            ]
            if orgs
            else []
        ),
        "      <p>"
        + (
            f'<a href="{html.escape(extra_link[0], quote=True)}">{html.escape(extra_link[1])}</a> · '
            if extra_link
            else ""
        )
        + (f'<a href="{html.escape(live, quote=True)}">Filter these on the issue list</a> · ' if live else "")
        + (
            f'<a href="{html.escape(docs_live, quote=True)}">{docs_count} documentation '
            f"{'issue' if docs_count == 1 else 'issues'}</a> · "
            if docs_live
            else ""
        )
        + (f'<a href="{up}feeds/{feed}">RSS feed</a> · ' if feed else "")
        + f'<a class="guide-link" href="{up}learn/">First contribution guide</a>'
        + (
            f' · <a href="https://github.com/TanbirRamim/open-source-radar/blob/main/languages/{quickstart}">'
            f"{name} quickstart</a>"
            if quickstart
            else ""
        )
        + "</p>",
        "    </section>",
        '    <ol class="irows issue-links" role="list">',
        *rows,
        "    </ol>",
        # Pages cap at 50 rows; say so, or readers think the lede count is wrong.
        *(
            [
                f'    <p class="muted">Showing the newest {LANGUAGE_PAGE_LIMIT} of {len(items)}.'
                + (
                    f' <a href="{html.escape(live, quote=True)}">See all {len(items)} on the issue list</a>.'
                    if live
                    else ""
                )
                + "</p>"
            ]
            if len(items) > LANGUAGE_PAGE_LIMIT
            else []
        ),
        *(
            [
                f'    <nav class="muted" aria-label="{related[0]}"><p>{related[0]}: '
                + " · ".join(
                    f'<a href="../{html.escape(s, quote=True)}/">{html.escape(name)}</a>' for name, s in related[1]
                )
                + "</p></nav>"
            ]
            if related and related[1]
            else []
        ),
        chrome_next,
        "  </main>",
        chrome.marker("footer"),
        *STALE_NOTE_SCRIPT,
        *AGE_HINT_SCRIPT,
        "</body>",
        "</html>",
        "",
    ]
    path = ROOT / "site" / rel / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(page), encoding="utf-8")
    return True


NEW_THIS_WEEK_LIMIT = 15
# One busy repo can open a dozen issues in a day; keep the list varied.
NEW_THIS_WEEK_PER_REPO = 2


def section_heading(anchor: str, text: str) -> str:
    """An h2 with a stable id and a hover # link, named for screen readers by its section."""
    label = html.escape(f"Link to the {text} section", quote=True)
    # An icon, not a "#" character, so the heading's text (copied, read aloud, indexed) is just its words.
    link = (
        f'<a class="anchor" href="#{anchor}" aria-label="{label}"><svg viewBox="0 0 16 16" aria-hidden="true" '
        'focusable="false"><path d="M6.5 9.5l3-3M7 4.5l1-1a2.5 2.5 0 0 1 3.5 3.5l-1 1M9 11.5l-1 1A2.5 2.5 0 0 1 4.5 '
        '9l1-1"/>'
        "</svg></a>"
    )
    return f'    <h2 id="{anchor}">{html.escape(text)} {link}</h2>'


def beginner_page_counts(
    languages: dict[str, str], topics: dict[str, str], repositories: dict[str, Any], issues: list[dict[str, Any]]
) -> tuple[dict[str, int], dict[str, int]]:
    """Count beginner issues per language page slug and per topic page slug.

    The beginner hub and llms.txt both show these numbers, so they share one count and never disagree.
    """
    beginner = free_beginner_issues(repositories, startable_issues(repositories, issues))
    language_counts = {
        slug: sum(repositories[i["repo"]]["language"] == name for i in beginner) for slug, name in languages.items()
    }
    topic_counts = {slug: sum(slug in repositories[i["repo"]]["buckets"] for i in beginner) for slug in topics}
    return language_counts, topic_counts


def render_beginner_hub(
    languages: dict[str, str],
    topics: dict[str, str],
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
    *,
    gsoc_count: int = 0,
    triage_count: int = 0,
    programs: bool = False,
    kind_pages: dict[str, int] | None = None,
) -> None:
    """Write site/beginner/index.html: one crawlable page linking language, topic and kind pages.

    ``languages`` and ``topics`` map the slugs of pages that were written to their display names.
    The home page footer links here, so search engines reach every landing page in two hops.
    """
    if not languages and not topics and not gsoc_count and not kind_pages and not triage_count:
        return
    beginner = free_beginner_issues(repositories, issues)
    numbers = headline_numbers(repositories, issues, generated_at)
    with_page = project_page_names(repositories, issues)

    def new_week_link(repo: str) -> str:
        return project_link(repo, "../") if repo in with_page else repo_link(repo)

    def links(entries: list[tuple[str, str, int]]) -> list[str]:
        return [
            f'      <li><a href="{href}">{html.escape(label)} '
            f'<span class="muted">{count} {"issue" if count == 1 else "issues"}</span></a></li>'
            for href, label, count in entries
        ]

    language_counts, topic_counts = beginner_page_counts(languages, topics, repositories, issues)
    language_entries = [
        (f"{slug}/", name, language_counts[slug])
        for slug, name in sorted(languages.items(), key=lambda kv: kv[1].lower())
    ]
    topic_entries = [
        (f"topic/{slug}/", title, topic_counts[slug])
        for slug, title in sorted(topics.items(), key=lambda kv: kv[1].lower())
    ]
    kind_entries = [(f"{slug}/", BEGINNER_KIND_NAMES[slug], count) for slug, count in (kind_pages or {}).items()]
    if triage_count:
        kind_entries.append(("triage/", "Reproduce a bug", triage_count))
    url = f"{SITE_URL}beginner/"
    title = f"Good first issues by language: {len(beginner):,} unclaimed"
    description = (
        f"Open, unclaimed beginner issues in {len(languages)} languages and {len(topics)} topics"
        + (f", including {len(kind_entries)} non-code kinds" if kind_entries else "")
        + ", checked against GitHub through the day."
    )
    # The answer first, for a reader or an assistant asking "where do I find good first issues?".
    top = sorted(language_entries, key=lambda entry: (-entry[2], entry[1].lower()))[:3]
    answer = (
        f"{headline_sentence(numbers)}. Each one has nobody assigned, no linked pull request and no recent claim "
        "comment."
        + (
            " The most are in " + _and_list([f"{name} ({count:,})" for _, name, count in top]) + "."
            if len(top) > 1
            else ""
        )
    )
    structured = {
        "@type": "CollectionPage",
        "@id": f"{url}#page",
        "name": "Good first issues by language and topic",
        "url": url,
        "description": description,
        "inLanguage": "en",
        "dateModified": generated_at,
        "isPartOf": {"@id": page_common.WEBSITE["@id"]},
        "publisher": {"@id": page_common.MAKER["@id"]},
        "breadcrumb": page_common.breadcrumb_list([("Open Source Radar", SITE_URL), ("Beginner issues", url)]),
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(language_entries) + len(topic_entries) + len(kind_entries),
            "itemListElement": [
                {"@type": "ListItem", "position": n, "url": f"{url}{href}", "name": f"{label} good first issues"}
                for n, (href, label, _) in enumerate([*language_entries, *topic_entries, *kind_entries], 1)
            ],
        },
    }

    page = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{title} | Open Source Radar</title>",
        f'  <meta name="description" content="{description}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{html.escape(headline_sentence(numbers, when="day"), quote=True)}">',
        f'  <meta property="og:description" content="{description}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{url}">',
        *OG_SCOPE_META,
        '  <meta name="twitter:card" content="summary_large_image">',
        '  <link rel="icon" href="../assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        '  <link rel="stylesheet" href="../assets/style.css">',
        f"  {page_common.ld_json(structured, *SITE_NODES)}",
        chrome.marker("head"),
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="issues"),
        '  <main class="wrap" id="main">',
        '    <section class="hero">',
        "      <h1>Good first issues by language and topic</h1>",
        f'      <p class="lede" id="answer">{html.escape(answer)}</p>',
        f'      <p class="muted">{description} Updated {updated_time(generated_at)}.</p>',
        how_to_line("../"),
        "    </section>",
    ]
    # Issues opened in the last 7 days, so returning visitors see what changed.
    today = iso_to_datetime(generated_at).date()
    per_repo: dict[str, int] = {}
    fresh = []
    for i in sorted(
        (
            i
            for i in startable_issues(repositories, beginner)
            if i.get("created") and i.get("url") and scope.opened_in_last(scope.age_days(i["created"], today), 7)
        ),
        key=lambda i: i["created"],
        reverse=True,
    ):
        if per_repo.get(i["repo"], 0) >= NEW_THIS_WEEK_PER_REPO:
            continue
        per_repo[i["repo"]] = per_repo.get(i["repo"], 0) + 1
        fresh.append(i)
        if len(fresh) == NEW_THIS_WEEK_LIMIT:
            break
    if fresh:
        page += [section_heading("new", "New this week"), "    <ul>"]
        page += [
            f'      <li><a href="{html.escape(i["url"], quote=True)}">{_title_html(_short_title(i["title"]))}</a> '
            f'<span class="muted">{new_week_link(i["repo"])}, opened {i["created"]}</span></li>'
            for i in fresh
        ]
        page += ["    </ul>"]

    if language_entries:
        page += [
            section_heading("languages", "By language"),
            "    <ul>",
            *links(language_entries),
            "    </ul>",
        ]

    if topic_entries:
        page += [
            section_heading("topics", "By topic"),
            "    <ul>",
            *links(topic_entries),
            "    </ul>",
        ]

    if kind_entries:
        page += [
            section_heading("kinds", "Not only code"),
            "    <ul>",
            *links(kind_entries),
            "    </ul>",
        ]

    if gsoc_count:
        page += [
            section_heading("gsoc", "Google Summer of Code"),
            "    <ul>",
            *links([("gsoc/", "Projects from recent GSoC orgs", gsoc_count)]),
            "    </ul>",
        ]
        if programs:
            page.append(
                "    <p>GSoC dates, and other programs that pay or mentor contributors: "
                '<a href="../programs/">Programs and deadlines</a></p>'
            )
    page += [
        (
            '    <p>Running a session for a group? See the <a href="../session/">session page</a> '
            f'or the <a href="{RADAR_REPO_URL}/blob/main/docs/session-kit.md">session kit</a>.</p>'
        ),
        chrome.marker("next", "    ", kind="beginner-hub"),
        "  </main>",
        chrome.marker("footer"),
        *STALE_NOTE_SCRIPT,
        *AGE_HINT_SCRIPT,
        "</body>",
        "</html>",
        "",
    ]
    path = ROOT / "site" / "beginner" / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(page), encoding="utf-8")


STATS_MIN_EXTERNAL_PRS = 10
STATS_TABLE_LIMIT = 15

STATS_RETURNING_LIMIT = 20


def stats_returning_projects(repositories: dict[str, Any]) -> list[dict[str, Any]]:
    """Rank projects by repeat outside contributors who had PRs merged in the measured window."""
    rows = []
    for name, repo in repositories.items():
        # Only projects whose 90 days Radar read in full: a partial read can't be ranked.
        ext = page_common.merge_figures(repo)
        if (
            (ext.get("created_in_window") or 0) < STATS_MIN_EXTERNAL_PRS
            or not ext.get("returning_authors")
            or not ext.get("outside_authors")
        ):
            continue
        rows.append(
            {
                "repo": name,
                "language": repo.get("language") or "Other",
                "external_prs": ext["created_in_window"],
                "returning_authors": ext["returning_authors"],
                "outside_authors": ext["outside_authors"],
                "median_time_to_merge_hours": page_common.merge_time(repo),
            }
        )
    rows.sort(
        key=lambda row: (
            -row["returning_authors"],
            -row["returning_authors"] / row["outside_authors"],
            row["repo"].lower(),
        )
    )
    return rows[:STATS_RETURNING_LIMIT]


def stats_hours(value: float | None) -> str:
    if value is None:
        return "Not known"
    if value < 1:
        return "under 1 h"
    return f"{value:.0f} h" if value < 48 else f"{value / 24:.0f} days"


def render_returning_projects_table(rows: list[dict[str, Any]]) -> list[str]:
    """Render the same stored ranking for the live page and monthly archive."""
    if not rows:
        return []
    page = [
        section_heading("returning-projects", "Projects where outside contributors come back"),
        f"    <p>Projects with at least {STATS_MIN_EXTERNAL_PRS} PRs from outside the team in the last 90 days, "
        "sorted by the number of outside authors with at least two merged PRs in that sample. "
        "Ties go to a higher share of returning authors, then project name. "
        "The outside authors column counts those with at least one merged PR.</p>",
        '    <div class="table-scroll"><table>',
        "      <tr><th>Project</th><th>Language</th><th>Returning / outside authors</th>"
        "<th>Median time to merge</th></tr>",
    ]
    for row in rows:
        page.append(
            f"      <tr><td>{repo_link(row['repo'])}</td>"
            f"<td>{html.escape(row['language'])}</td>"
            f"<td>{row['returning_authors']} / {row['outside_authors']}</td>"
            f"<td>{stats_hours(row['median_time_to_merge_hours'])}</td></tr>"
        )
    page.append("    </table></div>")
    return page


def issues_dataset(generated_at: str) -> dict[str, Any]:
    """Radar's data as a schema.org Dataset (on /stats/), so dataset search and assistants see who made it.

    Every field is stated on the site or in docs/data.md: what is listed, how often, the files.
    """
    return {
        "@type": "Dataset",
        "@id": f"{SITE_URL}stats/#data",
        "name": "Open Source Radar: open, unclaimed beginner issues on GitHub",
        "description": (
            "Open GitHub issues with newcomer or help wanted labels that nobody is assigned to and no pull request "
            "is linked to, from active public projects, with each project's CLA, DCO and AI policy and how fast it "
            "merges outside pull requests. The field checked_at says when the list was last checked against "
            "GitHub. Issue titles, descriptions and project metadata "
            "belong to their projects."
        ),
        "url": f"{SITE_URL}stats/",
        # No license: the issue text belongs to each project (README, License), so Radar's MIT can't cover it.
        # The report's Dataset (/report/2026/) is Radar's own aggregate numbers and does carry MIT.
        "isAccessibleForFree": True,
        "creator": {"@id": page_common.MAKER["@id"]},
        "publisher": {"@id": page_common.MAKER["@id"]},
        "dateModified": generated_at,
        "keywords": ["good first issue", "open source", "GitHub issues", "new contributors"],
        "isPartOf": {"@id": page_common.WEBSITE["@id"]},
        "distribution": [
            {
                "@type": "DataDownload",
                "encodingFormat": "application/json",
                "contentUrl": f"{SITE_URL}data/issues.json",
            },
            {
                "@type": "DataDownload",
                "encodingFormat": "application/json",
                "contentUrl": f"{SITE_URL}stats/stats.json",
            },
        ],
    }


def left_out_sentence(left_out: Mapping[str, Any] | None) -> str:
    """How many projects the last refresh left out because nobody outside their team can open a pull request.

    "" when the data has no count (it was collected before Radar read that setting) or nothing was left out.
    """
    doors = (left_out or {}).get("closed_doors") if isinstance(left_out, Mapping) else None
    doors = doors if isinstance(doors, Mapping) else {}
    projects, issues = doors.get("projects"), doors.get("issues")
    if not isinstance(projects, int) or not isinstance(issues, int) or projects <= 0:
        return ""
    if projects == 1:
        who = "1 project that takes no pull requests from outside its own team"
    else:
        who = f"{projects:,} projects that take no pull requests from outside their own team"
    return f"Left out at this check: {who}, with {issues:,} issue{'' if issues == 1 else 's'}."


def render_stats_page(
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
    numbers: Mapping[str, Any] | None = None,
    *,
    left_out: Mapping[str, Any] | None = None,
    keep_month: bool = True,
) -> bool:
    """Write site/stats/index.html: a plain, linkable snapshot of the beginner issues Radar tracks.

    Everything comes from the current scan. Issue ages are for issues that are still open and
    unclaimed, not how long issues stay free (a single snapshot can't tell that). Merge numbers
    use the external_prs window: PRs from people outside the repo team, not first-timers only.
    Returns False when there are no beginner issues, so no page is written.

    ``keep_month`` False leaves the monthly archive alone: the month's snapshot is one scan kept as it
    was, and a render of that scan minus what a recheck found taken is not it.
    """
    beginner = free_beginner_issues(repositories, issues)
    if not beginner:
        return False
    if numbers is None:
        numbers = headline_numbers(repositories, issues, generated_at)
    picture = scope.build(beginner, repositories, generated_at)
    today = iso_to_datetime(generated_at).date()
    # Said only when the refresh counted it: data from before that rule has no count to give.
    left_out_words = left_out_sentence(left_out)
    left_out_note = f" {html.escape(left_out_words)}" if left_out_words else ""

    def age(issue: dict[str, Any]) -> int:
        return (today - dt.date.fromisoformat(issue["created"])).days

    ages = [age(i) for i in beginner if i.get("created")]
    by_language: dict[str, list[int]] = {}
    for issue in beginner:
        if issue.get("created"):
            by_language.setdefault(repositories[issue["repo"]]["language"] or "Other", []).append(age(issue))
    languages = sorted(by_language.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))[:STATS_TABLE_LIMIT]
    beginner_counts: dict[str, int] = {}
    for issue in beginner:
        beginner_counts[issue["repo"]] = beginner_counts.get(issue["repo"], 0) + 1
    welcoming = []
    for name, count in beginner_counts.items():
        ext = page_common.merge_figures(repositories[name])
        if (ext.get("created_in_window") or 0) < STATS_MIN_EXTERNAL_PRS or ext.get("merge_rate") is None:
            continue
        hours = page_common.merge_time(repositories[name])
        if hours is None:
            continue
        welcoming.append((name, count, {**ext, "median_time_to_merge_hours": hours}))
    welcoming.sort(key=lambda row: (-row[2]["merge_rate"], row[2]["median_time_to_merge_hours"], row[0].lower()))
    welcoming = welcoming[:STATS_TABLE_LIMIT]
    replied = sum(bool(i.get("maintainer_replied")) for i in beginner)
    fresh = sum(scope.opened_in_last(a, 30) for a in ages)
    median_age = round(statistics.median(ages)) if ages else 0

    def cell(text: Any) -> str:
        return f"<td>{html.escape(str(text))}</td>"

    url = f"{SITE_URL}stats/"
    month = today.strftime("%B %Y")
    title = f"State of beginner issues, {month}"
    description = (
        f"{numbers['beginner']:,} free beginner issues in {numbers['beginner_projects']:,} projects: "
        "which languages have the most, how old they are, and which projects merge outside PRs."
    )
    top = f" Most are in {languages[0][0]}." if languages else ""
    summary = (
        f"{numbers['beginner']:,} free beginner issues in {len(by_language)} languages. "
        f"Half are older than {median_age} days, {fresh} opened in the last 30 days.{top}"
    )
    preview = headline_sentence(numbers, when="day")
    # The live page; /stats/<month>/ keeps the "State of beginner issues, <month>" title for its snapshot.
    head_title = "Beginner issue stats, updated through the day"
    structured = page_common.ld_json(
        page_common.page_node(
            url,
            f"{head_title} | Open Source Radar",
            description,
            breadcrumbs=[("Open Source Radar", SITE_URL), ("Stats", url)],
            extra={"dateModified": generated_at, "mainEntity": {"@id": f"{url}#data"}},
        ),
        issues_dataset(generated_at),
        *SITE_NODES,
    )

    page = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{html.escape(head_title)} | Open Source Radar</title>",
        f'  <meta property="article:modified_time" content="{html.escape(generated_at, quote=True)}">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <meta name="twitter:title" content="{html.escape(preview, quote=True)}">',
        f'  <meta name="twitter:description" content="{html.escape(summary, quote=True)}">',
        f'  <meta name="description" content="{html.escape(description, quote=True)}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{html.escape(preview, quote=True)}">',
        f'  <meta property="og:description" content="{html.escape(summary, quote=True)}">',
        '  <meta property="og:type" content="article">',
        f'  <meta property="og:url" content="{url}">',
        *OG_SCOPE_META,
        '  <link rel="alternate" type="application/json" href="stats.json">',
        '  <link rel="icon" href="../assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        '  <link rel="stylesheet" href="../assets/style.css">',
        '  <link rel="stylesheet" href="../assets/css/scope.css">',
        f"  {structured}",
        chrome.marker("head"),
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="stats"),
        '  <main class="wrap" id="main">',
        '    <section class="hero">',
        f"      <h1>{html.escape(title)}</h1>",
        f'      <p class="lede">{html.escape(description)}</p>',
        f'      <p class="muted">Last updated {updated_time(generated_at)}. '
        "Radar checks again through the day, so the numbers move.</p>",
        "    </section>",
        section_heading("short-version", "The short version"),
        "    <ul>",
        f"      <li>{numbers['beginner']:,} free beginner issues (open, nobody assigned) "
        f"in {len(by_language)} languages.</li>",
        f"      <li>Half of them are older than {median_age} days. {fresh} were opened in the last 30 days.</li>",
        f"      <li>A maintainer has replied on {round(100 * replied / len(beginner))}% of them.</li>",
        "    </ul>",
        section_heading("scope", "Every free beginner issue on one dial"),
        *scope.figure(
            picture,
            beginner_projects=numbers["beginner_projects"],
            link=lambda sector: scope.link(sector, "../"),
            id_prefix="stats-scope",
            indent="    ",
            lead=False,
        ),
        section_heading("languages", "Languages with the most free beginner issues"),
        '    <div class="table-scroll"><table>',
        "      <tr><th>Language</th><th>Issues</th><th>Median age</th><th>Opened in last 30 days</th></tr>",
    ]
    for language, language_ages in languages:
        page.append(
            "      <tr>"
            + cell(language)
            + cell(len(language_ages))
            + cell(f"{round(statistics.median(language_ages))} days")
            + cell(sum(scope.opened_in_last(a, 30) for a in language_ages))
            + "</tr>"
        )
    page.append("    </table></div>")
    if welcoming:
        page += [
            section_heading("welcoming-projects", "Projects that merge outside contributors"),
            f"    <p>Projects with free beginner issues and at least {STATS_MIN_EXTERNAL_PRS} PRs from people "
            "outside the team in the last 90 days, sorted by how many of those got merged."
            + {
                "person": f" The time counts each person once, and it takes at least {page_common.MIN_PEOPLE} people.",
                "both": " The time is the typical wait until one of them got merged.",
                "pull": "",
            }[page_common.counted_by(repositories)]
            + "</p>",
        ]
        if any(repo.get("welcome") for repo in repositories.values()):
            page.append(
                "    <p>For a score per project and a top list per language, see "
                '<a href="../welcoming/">welcoming projects</a>.</p>'
            )
        page += [
            '    <div class="table-scroll"><table>',
            "      <tr><th>Project</th><th>Merged</th><th>Median time to merge</th><th>Free beginner issues</th></tr>",
        ]
        for name, count, ext in welcoming:
            link = repo_link(name)
            page.append(
                f"      <tr><td>{link}</td>"
                + cell(f"{round(100 * ext['merge_rate'])}% of {ext['created_in_window']}")
                + cell(stats_hours(ext["median_time_to_merge_hours"]))
                + cell(count)
                + "</tr>"
            )
        page.append("    </table></div>")
    returning = stats_returning_projects(repositories)
    page += render_returning_projects_table(returning)
    snapshot = build_stats_snapshot(
        generated_at,
        url,
        beginner,
        beginner_counts,
        by_language,
        median_age,
        fresh,
        replied,
        languages,
        welcoming,
        returning,
    )
    archive = save_stats_snapshot(snapshot) if keep_month else stats_archive_months()
    if archive:
        page += [
            section_heading("monthly", "Monthly snapshots"),
            "    <p>One scan a month is kept as it was, so you can compare months or link to one.</p>",
            "    <ul>",
        ]
        page += [f'      <li><a href="{m}/">{html.escape(month_label(m))}</a></li>' for m in reversed(archive)]
        page.append("    </ul>")
    page += [
        section_heading("method", "How this is counted"),
        '    <p class="muted">Beginner issues are open issues with a newcomer label (good first issue and similar), '
        "no assignee, no open or merged PR linked, nobody holding a recent claim and no maintainer saying the "
        f"work is done, from the active projects Radar scans.{left_out_note} "
        "Ages are for issues "
        "still open today, so they say how long the current ones have waited, not how fast issues get picked up. "
        "Merge numbers come from authors who are not owners, members or collaborators, and only from projects "
        "whose last 90 days of pull requests Radar read in full. "
        'The same numbers are in <a href="stats.json">stats.json</a> if you want to chart or quote them.</p>',
        *(
            [
                f'    <p><a href="../{page_report.SLUG}/">{html.escape(page_report.TITLE)}</a>: the yearly edition, '
                "with charts you can download and the method in full.</p>"
            ]
            if page_report.will_render(ROOT, today)
            else []
        ),
        chrome.marker("next", "    ", kind="stats"),
        "  </main>",
        chrome.marker("footer"),
        *AGE_HINT_SCRIPT,
        "</body>",
        "</html>",
        "",
    ]
    path = ROOT / "site" / "stats" / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(page), encoding="utf-8")
    (path.parent / "stats.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    return True


def build_stats_snapshot(
    generated_at: str,
    url: str,
    beginner: list[dict[str, Any]],
    beginner_counts: dict[str, int],
    by_language: dict[str, list[int]],
    median_age: int,
    fresh: int,
    replied: int,
    languages: list[tuple[str, list[int]]],
    welcoming: list[tuple[str, int, dict[str, Any]]],
    returning: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The numbers behind /stats/, as written to stats.json and the monthly archive."""
    return {
        "generated_at": generated_at,
        "url": url,
        "beginner_issues": len(beginner),
        "projects": len(beginner_counts),
        "languages": len(by_language),
        "median_age_days": median_age,
        "opened_last_30_days": fresh,
        "maintainer_replied_share": round(replied / len(beginner), 3),
        "by_language": [
            {
                "language": language,
                "issues": len(language_ages),
                "median_age_days": round(statistics.median(language_ages)),
                "opened_last_30_days": sum(scope.opened_in_last(a, 30) for a in language_ages),
            }
            for language, language_ages in languages
        ],
        "welcoming_projects": [
            {
                "repo": name,
                "free_beginner_issues": count,
                "external_prs": ext["created_in_window"],
                "merge_rate": ext["merge_rate"],
                "median_time_to_merge_hours": ext["median_time_to_merge_hours"],
            }
            for name, count, ext in welcoming
        ],
        "returning_projects": returning or [],
    }


STATS_ARCHIVE_DIR = Path("data") / "stats"


def month_label(month: str) -> str:
    return dt.date.fromisoformat(f"{month}-01").strftime("%B %Y")


def stats_archive_months() -> list[str]:
    folder = ROOT / STATS_ARCHIVE_DIR
    if not folder.is_dir():
        return []
    return sorted(
        path.stem
        for path in folder.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].json")
        if path.is_file() and _renderable_month(path.stem)
    )


def _renderable_month(month: str) -> bool:
    # Ask month_label itself, so the archive can never list a month the renderer rejects.
    try:
        month_label(month)
    except ValueError:
        return False
    return True


def save_stats_snapshot(snapshot: dict[str, Any]) -> list[str]:
    """Keep the first snapshot of each month in data/stats/<YYYY-MM>.json (committed by the refresh).

    An existing month is never overwritten, so the archive page for a month stays stable.
    Returns every archived month, oldest first.
    """
    month = snapshot["generated_at"][:7]
    path = ROOT / STATS_ARCHIVE_DIR / f"{month}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        archived = {**snapshot, "url": f"{SITE_URL}stats/{month}/"}
        path.write_text(json.dumps(archived, indent=2) + "\n", encoding="utf-8")
    return stats_archive_months()


# --------------------------------------------------------------------------- #
# Welcoming projects: the /welcoming/ leaderboard and per-project README badges
# --------------------------------------------------------------------------- #

WELCOMING_TOP = 20
WELCOMING_PER_LANGUAGE = 15
WELCOME_PART_LABELS = {
    "merge_rate": "Merge rate",
    "merge_speed": "Merge speed",
    "replies": "Maintainer replies",
    "recent_commit": "Commits in the last 30 days",
    "contributing": "Contributing guide",
}
BADGES_DIR = "badges"
BADGE_LABEL = "Open Source Radar"
BADGE_FONT = "Verdana,Geneva,DejaVu Sans,sans-serif"
# Verdana advance widths at 11px (shields.io's badge font), from the font's hmtx table. Badges are sized
# from these and pinned with textLength, so they look the same where Verdana is missing.
_VERDANA_11 = {
    **dict.fromkeys("0123456789", 6.99),
    " ": 3.87,
    "/": 5.0,
    "-": 5.0,
    ".": 4.0,
    "O": 8.66,
    "R": 7.65,
    "S": 7.52,
    "a": 6.61,
    "b": 6.85,
    "c": 5.73,
    "d": 6.85,
    "e": 6.55,
    "f": 3.87,
    "g": 6.85,
    "h": 6.96,
    "i": 3.02,
    "j": 3.79,
    "k": 6.51,
    "l": 3.02,
    "m": 10.7,
    "n": 6.96,
    "o": 6.68,
    "p": 6.85,
    "q": 6.85,
    "r": 4.69,
    "s": 5.73,
    "t": 4.33,
    "u": 6.96,
    "v": 6.51,
    "w": 9.0,
    "x": 6.51,
    "y": 6.51,
    "z": 5.78,
}


def badge_text_width(text: str) -> float:
    return round(sum(_VERDANA_11.get(char, 7.0) for char in text), 1)


# A project that leaves the list keeps its badge with this text, so a README that has it never shows
# a broken image. It shows the score again when the project is back.
BADGE_NOT_LISTED = "not listed now"
BADGE_NAME = re.compile(r"[a-z0-9-]+/[a-z0-9._-]+")


def badge_value(welcome: dict[str, Any] | None) -> str:
    """Right-hand text of a listed project's badge: the score when there is one, else "listed"."""
    return f"welcoming {welcome['score']}" if welcome else "listed"


def badge_svg_name(value: str) -> str:
    """The badge's accessible name: "Open Source Radar welcomeness score: 87 of 100" or "Open Source Radar: listed"."""
    if value.startswith("welcoming "):
        return f"{BADGE_LABEL} welcomeness score: {value.split()[1]} of 100"
    return f"{BADGE_LABEL}: {value}"


def badge_svg(value: str) -> str:
    """A flat 20px README badge in Radar's colours: the radar mark and name, then ``value``.

    Same height and font as shields.io badges so it lines up with them in a README; no gradients,
    no scripts, a <title> and role="img" for screen readers, under 1 KB. The left half is a lighter
    slate than the site's ink so the badge still stands out on GitHub's dark theme.
    site/assets/listed.svg is this badge with "listed", for READMEs that added it before.
    """
    label_width = badge_text_width(BADGE_LABEL)
    value_width = badge_text_width(value)
    left = round(5 + 14 + 4 + label_width + 6)
    right = round(6 + value_width + 6)
    total = left + right
    name = badge_svg_name(value)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img" aria-label="{name}">'
        f"<title>{name}</title>"
        f'<clipPath id="r"><rect width="{total}" height="20" rx="3"/></clipPath>'
        f'<g clip-path="url(#r)"><rect width="{left}" height="20" fill="#3A4D61"/>'
        f'<rect x="{left}" width="{right}" height="20" fill="#0E7C72"/></g>'
        '<g fill="none" stroke="#4FD1C1" stroke-width="1.5"><circle cx="12" cy="10" r="5.75"/>'
        '<circle cx="12" cy="10" r="2.75"/></g><circle cx="12" cy="10" r="1.25" fill="#F0A94B"/>'
        f'<g fill="#fff" font-family="{BADGE_FONT}" font-size="11">'
        f'<text x="23" y="14" textLength="{label_width}">{BADGE_LABEL}</text>'
        f'<text x="{left + 6}" y="14" textLength="{value_width}">{html.escape(value)}</text></g></svg>\n'
    )


def badge_file(full_name: str) -> str | None:
    """Path of a project's badge under site/, or None for a name GitHub wouldn't allow.

    Lowercased, so the URL survives a change of case on GitHub. A repository name can start with a dot
    (owner/.github), but Pages leaves out files whose names do, so those get a "~" in front: GitHub
    names can't contain one, so it can't clash. badgeUrl() in site/assets/badge.js does the same.
    """
    name = full_name.lower()
    if not BADGE_NAME.fullmatch(name) or name.split("/")[1] in (".", ".."):
        return None
    owner, repo = name.split("/")
    return f"{BADGES_DIR}/{owner}/{'~' if repo.startswith('.') else ''}{repo}.svg"


def badge_names(repositories: dict[str, Any], generated_at: str, config: dict[str, Any]) -> dict[str, str]:
    """The text of every badge to serve, keyed by lowercased owner/repo.

    Listed projects show their score (or "listed"). Every project that ever had a badge keeps one,
    from data/badges.json, with BADGE_NOT_LISTED, and so do projects listed in the last
    KNOWN_FORGET_DAYS (from data/known_repos.json), which covers the ones that dropped off between
    a deploy and the refresh that records them. Projects that asked to be left out get none.
    """
    values = {name.lower(): badge_value(repo.get("welcome")) for name, repo in repositories.items()}
    earlier = read_json(ROOT / "data" / "badges.json", [])
    cutoff = (iso_to_datetime(generated_at).date() - dt.timedelta(days=KNOWN_FORGET_DAYS)).isoformat()
    known = load_known(ROOT / "data" / "known_repos.json")
    recent = [name for name, entry in known.items() if (entry.get("listed") or "") >= cutoff]
    for name in [*(earlier if isinstance(earlier, list) else []), *recent]:
        if isinstance(name, str) and not is_excluded(name, config):
            values.setdefault(name.lower(), BADGE_NOT_LISTED)
    return values


def render_badges(values: dict[str, str]) -> int:
    """Write site/badges/<owner>/<repo>.svg for every project in ``values`` and record the names in
    data/badges.json, which the refresh commits, so later deploys keep serving them. Returns how many."""
    folder = ROOT / "site" / BADGES_DIR
    if folder.exists():
        shutil.rmtree(folder)
    written = []
    for name, value in sorted(values.items()):
        path = badge_file(name)
        if not path:
            continue
        target = ROOT / "site" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(badge_svg(value), encoding="utf-8")
        written.append(name)
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "badges.json").write_text(json.dumps(written, indent=1) + "\n", encoding="utf-8")
    return len(written)


def merge_time_words(hours: float | None) -> str:
    """The median time to merge an outside PR in plain words. Same wording as mergeWords() in welcoming.js."""
    if hours is None:
        return ""
    if hours < 1:
        return "in under an hour"
    # Rounded half up like Math.round, not with round(): that makes 2.5 into 2 but 3.5 into 4.
    if hours < 23.5:
        count = int(hours + 0.5)
        return f"in about {count} hour{'s' if count != 1 else ''}"
    days = int(hours / 24 + 0.5)
    return f"in about {days} day{'s' if days != 1 else ''}"


def _issue_counts(issues: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for issue in issues:
        entry = counts.setdefault(issue["repo"], {"beginner": 0, "help-wanted": 0})
        entry[issue["level"]] = entry.get(issue["level"], 0) + 1
    return counts


def _issues_words(beginner: int, help_wanted: int) -> str:
    """ "2 beginner issues, 3 help wanted", "1 help wanted issue". Same wording as issuesWords() in welcoming.js."""
    if beginner and help_wanted:
        return f"{beginner} beginner issue{'s' if beginner != 1 else ''}, {help_wanted} help wanted"
    if beginner:
        return f"{beginner} beginner issue{'s' if beginner != 1 else ''}"
    if help_wanted:
        return f"{help_wanted} help wanted issue{'s' if help_wanted != 1 else ''}"
    return "no open issues"


def welcoming_ranking(repositories: dict[str, Any]) -> list[str]:
    """Scored projects, best first. Ties go to the project with more merged outside PRs (more evidence)."""
    scored = [name for name, repo in repositories.items() if repo.get("welcome")]
    return sorted(
        scored,
        key=lambda name: (
            -repositories[name]["welcome"]["score"],
            -((repositories[name].get("external_prs") or {}).get("merged_in_window") or 0),
            name.lower(),
        ),
    )


def welcoming_index(repositories: dict[str, Any], issues: list[dict[str, Any]], generated_at: str) -> dict[str, Any]:
    """site/welcoming/projects.json: one small record per listed project, keyed by lowercased owner/repo.

    The /welcoming/?repo= panel and the /badge/ lookup read it instead of the full issues.json.
    """
    counts = _issue_counts(issues)
    ranking = welcoming_ranking(repositories)
    ranks: dict[str, int] = {}
    seen: dict[str, int] = {}
    for name in ranking:
        language = repositories[name].get("language") or "Other"
        seen[language] = seen.get(language, 0) + 1
        ranks[name] = seen[language]
    projects = {}
    for name in sorted(repositories, key=str.lower):
        repo = repositories[name]
        welcome = repo.get("welcome")
        reason = None if welcome else welcome_gap(repo) or "no_data"
        # Numbers counted under older rules may include bots and maintainers, or too few people, so they aren't shown.
        stats = {} if reason == "pending" else repo.get("external_prs") or {}
        merged = stats.get("merged_in_window")
        policy = repo.get("policy") or {}
        record = {
            "name": name,
            "language": repo.get("language"),
            "score": welcome["score"] if welcome else None,
            "parts": welcome["parts"] if welcome else None,
            "reason": reason,
            "rank": ranks.get(name),
            "ranked": seen.get(repo.get("language") or "Other", 0),
            "prs": stats.get("created_in_window") if stats else None,
            # "Merged 0 of the 3" would be said of too few people. The project page says nothing there, either.
            "merged": merged if merged or page_common.none_merged(repo) else None,
            # Only from a full read of the 90 days, and with enough people behind it.
            "hours": page_common.merge_time(repo) if stats else None,
            "capped": bool(stats.get("capped")),
            **({"authors": stats.get("outside_authors")} if reason == "few_authors" else {}),
            "beginner": counts.get(name, {}).get("beginner", 0),
            "help_wanted": counts.get(name, {}).get("help-wanted", 0),
        }
        if policy.get("ai") in ("restricted", "disclose", "policy"):
            record["ai"] = policy["ai"]
        if policy.get("cla"):
            record["cla"] = True
        if policy.get("dco"):
            record["dco"] = True
        projects[name.lower()] = record
    return {
        "generated_at": generated_at,
        "weights": WELCOME_WEIGHTS,
        "min_prs": STATS_MIN_EXTERNAL_PRS,
        "min_authors": WELCOME_MIN_AUTHORS,
        "projects": projects,
    }


def _welcoming_row(rank: int, name: str, repo: dict[str, Any], counts: dict[str, int]) -> list[str]:
    welcome = repo["welcome"]
    stats = repo.get("external_prs") or {}
    radar_view = "../?" + urllib.parse.urlencode({"repo": name})
    merged = stats.get("merged_in_window") or 0
    facts = []
    speed = merge_time_words(page_common.merge_time(repo))
    facts.append(f"Merged {merged} of the {stats.get('created_in_window') or 0} opened in 90 days")
    if speed:
        facts.append(f"When merged, usually {speed}")
    issues_link = (
        f'<a href="{html.escape(radar_view, quote=True)}">'
        f"{_issues_words(counts.get('beginner', 0), counts.get('help-wanted', 0))}</a>"
    )
    # Its page on Radar, which every project with a free beginner issue gets (scripts/pages/projects.py).
    project_slug = page_projects.page_slug(name) if counts.get("beginner", 0) else None
    if project_slug:
        # The space between flex items doesn't show, but keeps the two links apart in plain text.
        issues_link += f' <a href="../{html.escape(project_slug, quote=True)}/">Project page and README card</a>'

    rules = []
    policy = repo.get("policy") or {}
    ai_names = {"restricted": "AI restricted", "disclose": "Disclose AI use", "policy": "AI policy"}
    if policy.get("ai") in ai_names:
        css = ' class="ai-restricted"' if policy["ai"] == "restricted" else ""
        label = ai_names[policy["ai"]]
        if policy.get("ai_file") and repo.get("url"):
            href = html.escape(f"{repo['url']}/blob/HEAD/{policy['ai_file']}", quote=True)
            label = f'<a href="{href}">{label}</a>'
        else:
            label = f"<span>{label}</span>"
        rules.append(f"<li{css}>{label}</li>")
    if policy.get("cla"):
        rules.append("<li><span>CLA</span></li>")
    if policy.get("dco"):
        rules.append("<li><span>DCO</span></li>")
    parts = "".join(
        f"<li>{WELCOME_PART_LABELS[part]} <span>{points}/{WELCOME_WEIGHTS[part]}</span></li>"
        for part, points in welcome["parts"].items()
    )
    description = shorten(repo.get("description") or "", 140)
    return [
        f'      <li class="board-row" data-repo="{html.escape(name.lower(), quote=True)}">',
        f'        <span class="board-rank">{rank}</span>',
        '        <div class="board-main">',
        f'          <p class="board-name">{repo_link(name)}</p>',
        *([f'          <p class="board-desc quoted">{html.escape(description)}</p>'] if description else []),
        '          <div class="board-facts">'
        + " ".join(f"<span>{html.escape(fact)}</span>" for fact in facts)
        + " "
        + issues_link
        + ('<ul class="badges board-rules" aria-label="Project rules">' + "".join(rules) + "</ul>" if rules else "")
        + f'<details class="board-why"><summary>How {welcome["score"]} adds up</summary>'
        f'<ul class="board-parts">{parts}</ul></details>' + "</div>",
        "        </div>",
        f'        <p class="board-score"><span class="board-number">{welcome["score"]}</span>'
        '<span class="board-of">of 100</span></p>',
        "      </li>",
    ]


def render_welcoming_page(
    repositories: dict[str, Any],
    issues: list[dict[str, Any]],
    generated_at: str,
    languages: dict[str, str],
) -> bool:
    """Write site/welcoming/index.html and projects.json: the projects that merge outside PRs, per language.

    ``languages`` maps configured language names to slugs, used for section anchors. Returns how many
    projects are ranked. With none (data from before SCORED_PR_RULES, say), the page
    still explains the score and says when the ranking shows up, so links to it keep working.
    """
    ranking = welcoming_ranking(repositories)
    folder = ROOT / "site" / "welcoming"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "projects.json").write_text(
        json.dumps(welcoming_index(repositories, issues, generated_at), ensure_ascii=False, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    counts = _issue_counts(issues)
    by_language: dict[str, list[str]] = {}
    for name in ranking:
        by_language.setdefault(repositories[name].get("language") or "Other", []).append(name)
    ordered = sorted(by_language.items(), key=lambda item: (-len(item[1]), item[0].lower()))

    def anchor(language: str) -> str:
        slug = languages.get(language) or re.sub(r"[^a-z0-9]+", "-", language.lower()).strip("-") or "other"
        return f"lang-{slug}"

    url = f"{SITE_URL}welcoming/"
    title = "Open source projects that merge outside contributors' pull requests"
    description = (
        f"{len(ranking)} active open source projects that merge pull requests from people outside the team, "
        "ranked by the share that gets merged, how fast, and whether maintainers reply."
    )
    # "Which projects merge newcomers' pull requests fast?": the answer from the same numbers, first.
    hours = [page_common.merge_time(repositories[name]) for name in ranking]
    within_day = sum(1 for h in hours if h is not None and h <= 24)
    within_week = sum(1 for h in hours if h is not None and h <= 24 * 7)
    answer = (
        f"In {within_week:,} of these {len(ranking):,} projects, a pull request from outside the team that got "
        f"merged typically took a week or less, and in {within_day:,} a day or less."
        if ranking
        else ""
    )
    structured = page_common.ld_json(
        page_common.page_node(
            url,
            f"Welcoming projects{f': {len(ranking)} that merge outside PRs' if ranking else ''} | Open Source Radar",
            description,
            page_type="CollectionPage",
            breadcrumbs=[("Open Source Radar", SITE_URL), ("Welcoming projects", url)],
            extra={"dateModified": generated_at},
        ),
        *SITE_NODES,
    )
    weights = WELCOME_WEIGHTS
    # Who is outside, and what the time next to a project is, in words that fit how this data was counted.
    outside, two_times = {
        "person": (
            "Outside means anyone but bots and the project's team: its owners, members and collaborators, and "
            "everybody who in those 90 days merged a pull request there or opened one from a branch inside the "
            "project.",
            " These points count every merged pull request. The time shown next to a project counts each person once, "
            "so one busy person can't set it.",
        ),
        "both": (
            "Outside means anyone but bots and the project's team: at least its owners, members and collaborators, "
            "and people who merge their own pull requests.",
            " The time shown next to a project is the typical wait until a pull request from outside got merged.",
        ),
        "pull": (
            "Outside means anyone but the project's owners, members and collaborators, people who merge their own "
            "pull requests, and bots.",
            "",
        ),
    }[page_common.counted_by(repositories)]
    options = [f'          <option value="">All languages ({len(ranking)})</option>'] + [
        f'          <option value="{html.escape(language, quote=True)}">{html.escape(language)} ({len(names)})</option>'
        for language, names in sorted(by_language.items(), key=lambda item: item[0].lower())
    ]
    sample_file = (badge_file(ranking[0]) if ranking else None) or "assets/listed.svg"
    sample_name = badge_svg_name(badge_value(repositories[ranking[0]]["welcome"]) if ranking else "listed")
    page = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>Welcoming projects{f': {len(ranking)} that merge outside PRs' if ranking else ''}"
        " | Open Source Radar</title>",
        f'  <meta name="description" content="{html.escape(description, quote=True)}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{html.escape(title, quote=True)}">',
        f'  <meta property="og:description" content="{html.escape(description, quote=True)}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{url}">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        *OG_IMAGE_META,
        '  <meta name="twitter:card" content="summary_large_image">',
        # With no scores yet the page is an empty state: keep it out of search, like it's kept out of the sitemap.
        *([] if ranking else ['  <meta name="robots" content="noindex">']),
        '  <link rel="alternate" type="application/json" href="projects.json">',
        '  <link rel="icon" href="../assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        '  <link rel="stylesheet" href="../assets/style.css">',
        # Theme, site.js and i18n.js (before welcoming.js), shared with every page (scripts/chrome.py).
        chrome.marker("head"),
        '  <script src="../assets/welcoming.js" defer></script>',
        f"  {structured}",
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="welcoming"),
        '  <main class="wrap welcoming" id="main">',
        '    <nav class="crumbs" aria-label="Breadcrumb"><a href="../">Open Source Radar</a> '
        '<span aria-hidden="true">›</span> <span aria-current="page">Welcoming projects</span></nav>',
        '    <section class="hero">',
        "      <h1>Projects that welcome new contributors</h1>",
        f'      <p class="lede">{len(ranking)} projects that merge pull requests from people outside the team, '
        "ranked by what happened to the ones opened in the last 90 days: the share that got merged, how fast, "
        f"and whether maintainers reply on newcomer issues. Updated {updated_time(generated_at)}. "
        f'<span id="answer">{answer}</span></p>'
        if ranking
        else '      <p class="lede">Projects ranked by what happened to pull requests from people outside the '
        "team in the last 90 days: the share that got merged, how fast, and whether maintainers reply on "
        f"newcomer issues. Updated {updated_time(generated_at)}.</p>",
        '      <p><a href="#how">How the score works</a> · <a href="#maintainers">For maintainers: get your badge</a>'
        ' · <a href="../adopt/">Stalled pull requests to adopt</a></p>',
        "    </section>",
        *(
            []
            if ranking
            else [
                '    <p class="board-note">No project has a score right now. Radar counts outside pull requests '
                "again on every full scan, and the ranking shows up here after the next one.</p>"
            ]
        ),
        *(
            [
                # The address holds the choice. A field the browser fills in after Back would look like a pick.
                # Safari reads this from the form, not from the select.
                '    <form class="board-controls" autocomplete="off">',
                '      <label class="field"><span>Language</span>',
                '        <select id="board-language" name="language">',
                *options,
                "        </select>",
                "      </label>",
                "    </form>",
            ]
            if ranking
            else []
        ),
        '    <div class="board-project" id="board-project" hidden></div>',
    ]
    if ranking:
        page += [
            '    <section class="board" id="all" data-language="" aria-labelledby="board-all">',
            f'      <h2 id="board-all">Top {min(WELCOMING_TOP, len(ranking))}, all languages</h2>',
            '      <ol class="board-list">',
        ]
        for rank, name in enumerate(ranking[:WELCOMING_TOP], 1):
            page += _welcoming_row(rank, name, repositories[name], counts.get(name, {}))
        page += ["      </ol>", "    </section>"]
    for language, names in ordered:
        section_id = anchor(language)
        shown = names[:WELCOMING_PER_LANGUAGE]
        note = (
            f"Top {len(shown)} of {len(names)} scored projects."
            if len(names) > len(shown)
            else f"{len(names)} scored project{'s' if len(names) != 1 else ''}."
        )
        page += [
            f'    <section class="board" id="{section_id}" data-language="{html.escape(language, quote=True)}" '
            f'aria-labelledby="{section_id}-title">',
            f'      <h2 id="{section_id}-title">{html.escape(language)}</h2>',
            f'      <p class="board-note">{note}</p>',
            '      <ol class="board-list">',
        ]
        for rank, name in enumerate(shown, 1):
            page += _welcoming_row(rank, name, repositories[name], counts.get(name, {}))
        page += ["      </ol>", "    </section>"]
    page += [
        section_heading("how", "How the score works"),
        '    <div class="board-text">',
        "      <p>Every listed project gets up to 100 points from five things Radar checks on each refresh:</p>",
        "      <ul>",
        f"        <li><strong>{weights['merge_rate']} points</strong> for the merge rate: the share of pull "
        f"requests outside contributors opened in the last 90 days that have been merged. {outside}</li>",
        f"        <li><strong>{weights['merge_speed']} points</strong> for how fast those got merged: full points "
        f"for a median of {WELCOME_FAST_DAYS} days or less, none at {WELCOME_SLOW_DAYS} days or more, multiplied by "
        f"the merge rate. Merging 1 of 30 within a day doesn't earn them all.{two_times}</li>",
        f"        <li><strong>{weights['replies']} points</strong> for the share of the project's listed issues "
        "where a maintainer replied.</li>",
        f"        <li><strong>{weights['recent_commit']} points</strong> if the default branch got a commit in the "
        f"last {WELCOME_COMMIT_DAYS} days. Pushes to other branches don't count.</li>",
        f"        <li><strong>{weights['contributing']} points</strong> for a contributing guide: a CONTRIBUTING "
        "file in the repository, or the default one its owner set up for all their projects.</li>",
        "      </ul>",
        f"      <p>A project needs at least {STATS_MIN_EXTERNAL_PRS} pull requests from outside contributors in "
        f"those 90 days to get a score, with merged ones from at least {WELCOME_MIN_AUTHORS} different people. "
        "One that merged none isn't ranked, whatever else it does well. Very busy projects get no score "
        "either: they get more pull requests in 90 days than Radar reads for one project, and a partial read "
        "would make the merge rate look worse than it is. Projects that close pull requests and land the "
        "changes somewhere else get none, because Radar can't see those merges. For both, no score means not "
        "enough data, not a bad project. Rules like a CLA or an AI policy are shown next to each project but "
        "don't change the score.</p>",
        "      <p>It's a hint for choosing where to start, not a verdict. More in the <a href=\"https://github.com/"
        'TanbirRamim/open-source-radar/blob/main/guide/faq.md#what-does-the-welcomeness-score-mean">FAQ</a> '
        'and the <a href="https://github.com/TanbirRamim/open-source-radar#how-the-welcomeness-score-works">'
        "README</a>.</p>",
        "    </div>",
        section_heading("maintainers", "For maintainers: get your badge"),
        '    <div class="board-text">',
        "      <p>Every listed project has a badge that shows its score, or “listed” while it has none, and "
        "updates by itself. If the project leaves the list, the badge stays and says “not listed now”, so "
        "it never turns into a broken image. It links back here, so people reading your README can see how "
        "you treat outside pull requests.</p>",
        f'      <p class="board-badge-sample"><img src="../{html.escape(sample_file, quote=True)}" '
        f'alt="{html.escape(sample_name, quote=True)}" '
        'height="20" loading="lazy"> <a href="../badge/">Get the badge for your project</a></p>',
        "      <p>What raises the score, in the order it counts:</p>",
        "      <ul>",
        "        <li><strong>Review and merge outside pull requests.</strong> The merge rate is worth the most "
        "points.</li>",
        f"        <li><strong>Merge within days.</strong> A median of {WELCOME_FAST_DAYS} days or less earns the speed "
        "points, multiplied by the merge rate.</li>",
        "        <li><strong>Reply on your beginner issues.</strong> A maintainer comment tells newcomers the issue "
        "is real and still wanted.</li>",
        "        <li><strong>Add a CONTRIBUTING.md</strong> with how to set up, test and claim an issue.</li>",
        "        <li><strong>Label beginner issues</strong> <code>good first issue</code> or <code>help wanted</code>. "
        "Radar only scores projects it lists, and it lists projects with open, unclaimed issues like these.</li>",
        "      </ul>",
        "    </div>",
        '    <p class="muted">Data: <a href="projects.json">projects.json</a></p>',
        chrome.marker("next", "    ", kind="welcoming"),
        "  </main>",
        chrome.marker("footer"),
        *STALE_NOTE_SCRIPT,
        *AGE_HINT_SCRIPT,
        "</body>",
        "</html>",
        "",
    ]
    (folder / "index.html").write_text("\n".join(page), encoding="utf-8")
    return len(ranking)


ADOPT_PAGE_PER_PROJECT = 5
# The comment /adopt/ offers to copy. guide/09-keep-going.md gives the same advice with the commands.
ADOPT_ASK_COMMENT = (
    "Hi, are you still working on this? If not, I'd like to pick it up from your commits and keep you as co-author."
)
# Everything in data/adopt.json and data/maintainer-wanted.json came from the API. Only values of these
# shapes become links on /adopt/; a row without the ones it needs is left out.
_GITHUB_REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+"
GITHUB_REPO_NAME = re.compile(_GITHUB_REPO)
GITHUB_PULL_URL = re.compile(rf"https://github\.com/{_GITHUB_REPO}/pull/[0-9]+")
GITHUB_ISSUE_URL = re.compile(rf"https://github\.com/({_GITHUB_REPO})/issues/([0-9]+)")
GITHUB_TOPIC = re.compile(r"[a-z0-9][a-z0-9-]*")
# Why the PR is on the list, as the first tag of its row. "label" is the project's own label, whatever it is
# called there (S-waiting-on-author, needs work).
ADOPT_WAITING_TAGS = {
    "changes_requested": "Changes requested",
    "project_replied": "Project replied last",
    "label": "Labeled waiting for author",
}
# Above the rows that are only "Project replied last", when a language also has clear cases.
ADOPT_REPLIED_LINE = "In these, the project spoke last. Read the thread to see whose turn it is."


def _iso_stamp(value: Any) -> str | None:
    """An ISO time as the pipeline and the API write it, or None when the value isn't one."""
    if not isinstance(value, str):
        return None
    try:
        iso_to_datetime(value)
    except ValueError:
        return None
    return value


def _scan_data(name: str, key: str) -> tuple[list[Mapping[str, Any]], str | None, Mapping[str, Any]]:
    """The rows of data/<name>.json, when that scan ran, and the whole file.

    Missing, unreadable or misshapen data reads as no rows, and a ``generated_at`` that isn't a time as
    None, so a page can say that no scan has finished instead of dating a list it can't date.
    """
    try:
        payload = read_json(ROOT / "data" / f"{name}.json", {})
    except (OSError, ValueError):
        payload = {}
    if not isinstance(payload, Mapping):
        payload = {}
    rows = payload.get(key)
    rows = [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []
    return rows, _iso_stamp(payload.get("generated_at")), payload


def adopt_rows(entries: Iterable[Mapping[str, Any]], repositories: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The entries of data/adopt.json a page can show, each checked field by field.

    An entry needs a GitHub repository name, a title, a GitHub pull request URL and a reason why it waits for
    its author. One without is left out: a row that can't link to its pull request is no use to a visitor,
    and the page says of every row that the project answered and the author didn't. ``language`` is the
    project's language in today's listing, or the one the scan wrote down when the project has left the
    listing since. An issue link that isn't a GitHub issue URL becomes None.
    """
    rows = []
    for entry in entries:
        repo, title, url = entry.get("repo"), entry.get("title"), entry.get("url")
        if not isinstance(repo, str) or not GITHUB_REPO_NAME.fullmatch(repo):
            continue
        if not isinstance(title, str) or not title.strip():
            continue
        if not isinstance(url, str) or not GITHUB_PULL_URL.fullmatch(url):
            continue
        waiting, number, issue_url = entry.get("waiting"), entry.get("number"), entry.get("linked_issue_url")
        if waiting not in ADOPT_WAITING:
            continue
        updated = entry.get("updated")
        scanned_language = entry.get("language")
        conflicts, same_issue = entry.get("conflicts"), entry.get("same_issue")
        rows.append(
            {
                "repo": repo,
                "number": number if isinstance(number, int) and not isinstance(number, bool) else None,
                "title": title.strip(),
                "url": url,
                "updated": updated if _iso_day(updated) else None,
                "linked_issue_url": (
                    issue_url if isinstance(issue_url, str) and GITHUB_ISSUE_URL.fullmatch(issue_url) else None
                ),
                "draft": entry.get("draft") is True,
                "waiting": waiting,
                "conflicts": conflicts if isinstance(conflicts, bool) else None,
                "additions": _line_count(entry.get("additions")),
                "deletions": _line_count(entry.get("deletions")),
                "same_issue": [other for other in same_issue if _line_count(other)]
                if isinstance(same_issue, list)
                else [],
                "language": _repo_language(repositories, repo)
                or (
                    scanned_language.strip() if isinstance(scanned_language, str) and scanned_language.strip() else None
                ),
            }
        )
    return rows


def _adopt_title_link(row: Mapping[str, Any]) -> str:
    """The pull request's title as a link to it; a title cut short keeps the whole one as a tooltip."""
    full = _display_title(row["title"])
    short = _short_title(row["title"])
    tip = f' title="{html.escape(full, quote=True)}"' if short != full else ""
    return f'<a href="{html.escape(row["url"], quote=True)}"{tip}>{_title_html(short)}</a>'


def _adopt_tags(row: Mapping[str, Any]) -> str:
    """Why the pull request waits for its author, then whether it is a draft or has merge conflicts."""
    tags = [f'<span class="tag">{ADOPT_WAITING_TAGS[row["waiting"]]}</span>']
    for shown, text in ((row["draft"], "Draft"), (row["conflicts"], "Merge conflicts")):
        if shown:
            tags.append(f'<span class="tag tag-expected">{text}</span>')
    return f'<span class="irow-labels">{"".join(tags)}</span>'


def _adopt_facts(row: Mapping[str, Any]) -> str:
    """Since when it is quiet, size of the change and the issue it would close, for the mono line under a title."""
    facts = []
    day = _iso_day(row["updated"])
    if day:
        # It was opened within the last year, so the day and month are enough.
        facts.append(
            f'<span class="adopt-quiet">quiet since <time datetime="{day.isoformat()}">{human_day(day, year=False)}'
            "</time></span>"
        )
    additions, deletions = row["additions"], row["deletions"]
    if additions is not None and deletions is not None:
        facts.append(
            '<span><span class="visually-hidden">'
            f"{additions:,} line{'' if additions == 1 else 's'} added, {deletions:,} removed</span>"
            f'<span aria-hidden="true">+{additions:,} \u2212{deletions:,}</span></span>'
        )
    issue = GITHUB_ISSUE_URL.fullmatch(row["linked_issue_url"] or "")
    if issue:
        # A pull request can close an issue in another repository; then the link names that repository.
        elsewhere = issue.group(1) if issue.group(1).lower() != row["repo"].lower() else ""
        facts.append(
            f'<span><a href="{html.escape(issue.group(0), quote=True)}">'
            f"Issue {html.escape(elsewhere)}#{issue.group(2)}</a></span>"
        )
    return "".join(facts)


def _adopt_same_issue(row: Mapping[str, Any]) -> str:
    """The line that names the project's other stalled pull requests for the same issue, or nothing."""
    links = [
        f'<a href="https://github.com/{html.escape(row["repo"], quote=True)}/pull/{number}">#{number}</a>'
        for number in row["same_issue"]
    ]
    return f'<p class="meta adopt-same">Also open for the same issue: {", ".join(links)}</p>' if links else ""


def adopt_groups(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """One project's rows with those that fix the same issue put together, in the order of the first of each.

    Two pull requests for one issue are one job. The page shows the first and names the others on its row,
    so nobody finishes one without knowing of the other.
    """
    groups: list[list[dict[str, Any]]] = []
    for row in rows:
        related = [group for group in groups if any(other["number"] in row["same_issue"] for other in group)]
        if not related:
            groups.append([row])
            continue
        # A row can connect two groups: it fixes the issue of the one and the issue of the other.
        for group in related[1:]:
            related[0].extend(group)
            groups.remove(group)
        related[0].append(row)
    for group in groups:
        if len(group) > 1:
            named = {number for row in group for number in (row["number"], *row["same_issue"])} - {group[0]["number"]}
            group[0] = {**group[0], "same_issue": sorted(named)}
    return groups


def _adopt_project_rows(
    repo: str, groups: list[list[dict[str, Any]]], stars: Any, project_pages: set[str]
) -> list[str]:
    """One project on /adopt/: its first pull request, with the next ones folded under it.

    The row of the beginner pages (title, mono facts, tags on the right, "+N more from this project"),
    without the owner logo. ``groups`` holds the project's listed pull requests in the page's order, those
    for the same issue together; ADOPT_PAGE_PER_PROJECT of them are shown, and a project with more gets a
    link to its open pull requests on GitHub.
    """
    lead, *others = (group[0] for group in groups[:ADOPT_PAGE_PER_PROJECT])
    rest = sum(len(group) for group in groups[ADOPT_PAGE_PER_PROJECT:])
    facts = f"<span>{project_link(repo, '../') if repo in project_pages else repo_link(repo)}</span>"
    if isinstance(stars, int) and not isinstance(stars, bool) and stars > 0:
        facts += f"<span>{stars:,} {'star' if stars == 1 else 'stars'}</span>"
    out = [
        '        <li class="irow adopt-row"><div class="irow-main">'
        f'<p class="irow-title">{_adopt_title_link(lead)}</p>'
        f'<p class="meta irow-meta">{facts}{_adopt_facts(lead)}</p>{_adopt_same_issue(lead)}</div>'
        f'<div class="irow-side">{_adopt_tags(lead)}</div>'
    ]
    if others:
        out.append(
            f'          <details class="irow-fold"><summary>+{len(others)} more from this project</summary>'
            '<ul class="irow-sub" role="list">'
        )
        for row in others:
            out.append(
                f'            <li><p class="irow-title">{_adopt_title_link(row)}</p>'
                f'<p class="meta irow-meta">{_adopt_facts(row)}{_adopt_tags(row)}</p>'
                f"{_adopt_same_issue(row)}</li>"
            )
        if rest:
            # GitHub's own list, live: open pull requests that close an issue, least recently updated first.
            search = urllib.parse.quote_plus("is:pr is:open linked:issue sort:updated-asc")
            out.append(
                f'            <li class="adopt-rest">{rest:,} more not shown. {"It is" if rest == 1 else "They are"} '
                f'among <a href="https://github.com/{html.escape(repo, quote=True)}/pulls?q={search}">this project\'s '
                "open pull requests that close an issue</a> on GitHub, least recently updated first.</li>"
            )
        out.append("          </ul></details>")
    out.append("        </li>")
    return out


def maintainer_rows(projects: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The projects of data/maintainer-wanted.json a page can show, most stars first."""
    rows = []
    for project in projects:
        repo = project.get("repo")
        if not isinstance(repo, str) or not GITHUB_REPO_NAME.fullmatch(repo):
            continue
        stars, language, source = project.get("stars"), project.get("language"), project.get("source")
        source = source if isinstance(source, Mapping) else {}
        evidence: dict[str, Any] | None = None
        if source.get("kind") == "topic":
            topic = source.get("topic")
            if isinstance(topic, str) and GITHUB_TOPIC.fullmatch(topic):
                evidence = {"kind": "topic", "topic": topic}
        elif source.get("kind") == "issue":
            url, title, label = source.get("url"), source.get("title"), source.get("label")
            if isinstance(url, str) and GITHUB_ISSUE_URL.fullmatch(url):
                evidence = {
                    "kind": "issue",
                    "url": url,
                    "title": " ".join(title.split()) if isinstance(title, str) else "",
                    "label": label.strip() if isinstance(label, str) else "",
                }
        if evidence is None:
            # Without the topic or the issue, the page couldn't show who says the project wants maintainers.
            continue
        rows.append(
            {
                "repo": repo,
                "stars": stars if isinstance(stars, int) and not isinstance(stars, bool) and stars >= 0 else 0,
                "language": language.strip() if isinstance(language, str) and language.strip() else None,
                "source": evidence,
                "last_push": _iso_stamp(project.get("last_push")),
            }
        )
    rows.sort(key=lambda row: (-row["stars"], row["repo"].lower()))
    return rows


def _maintainer_row_html(row: Mapping[str, Any]) -> str:
    """One project asking for maintainers: name, then language, stars, who says so and the last push."""
    facts = []
    if row["language"]:
        facts.append(f"<span>{html.escape(row['language'])}</span>")
    stars = row["stars"]
    facts.append(f"<span>{stars:,} {'star' if stars == 1 else 'stars'}</span>")
    source = row["source"]
    if source["kind"] == "topic":
        facts.append(f"<span>topic {html.escape(source['topic'])}</span>")
    else:
        text = _short_title(source["title"]) if source["title"] else source["label"] or "the issue that asks"
        facts.append(f'<span>issue: <a href="{html.escape(source["url"], quote=True)}">{html.escape(text)}</a></span>')
    if row["last_push"]:
        day = iso_to_datetime(row["last_push"]).date()
        facts.append(f'<span>last push <time datetime="{day.isoformat()}">{human_day(day)}</time></span>')
    return (
        '        <li class="irow adopt-row"><div class="irow-main">'
        f'<p class="irow-title">{repo_link(row["repo"])}</p>'
        f'<p class="meta irow-meta">{"".join(facts)}</p></div></li>'
    )


def _scan_empty_state(what: str, none_title: str, stamp: str | None, none: str = "none") -> list[str]:
    """The box shown in place of a list: no scan has finished yet, or the last one found nothing."""
    if stamp is None:
        title = "No list yet"
        text = f"Radar has not finished a scan for {what}. It tries on every full refresh until one completes."
    else:
        title = none_title
        text = f"Radar last checked on {updated_time(stamp)} and found {none}. It checks again about once a week."
    return [f'      <div class="empty-state"><p class="h3">{title}</p><p>{text}</p></div>']


def render_adopt_page(
    repositories: dict[str, Any],
    generated_at: str,
    config: dict[str, Any] | None = None,
    project_pages: Iterable[str] = (),
) -> int:
    """Write site/adopt/index.html: stalled outside PRs by language, then the projects asking for maintainers.

    Reads data/adopt.json and data/maintainer-wanted.json, which ``radar.py adopt`` and ``radar.py
    maintainer-wanted`` write about once a week. Missing, empty or invalid data still renders the page, with
    a box that says so, so the link and the sitemap entry never point at a 404. Also writes what it read,
    checked field by field, to site/data/adopt.json and site/data/maintainer-wanted.json. ``project_pages``
    names the projects with a page under /p/ (project_page_names()): their name links there. Returns how
    many pull requests are listed.
    """
    entries, adopt_stamp, scan = _scan_data("adopt", "pull_requests")
    rows = adopt_rows(entries, repositories)
    projects, wanted_stamp, _ = _scan_data("maintainer-wanted", "projects")
    wanted = maintainer_rows(projects)
    off = taken_off({row["repo"] for row in (*rows, *wanted)}, config or {})
    rows, wanted = ([row for row in found if row["repo"] not in off] for found in (rows, wanted))
    counts = scan.get("left_out")
    left_out = {key: _line_count(counts.get(key)) for key in ADOPT_LEFT_OUT} if isinstance(counts, Mapping) else None
    if left_out and None in left_out.values():
        left_out = None
    site_data = ROOT / "site" / "data"
    published = {
        "generated_at": adopt_stamp,
        "eligible_projects": _line_count(scan.get("eligible_projects")),
        "left_out": left_out,
        "pull_requests": rows,
    }
    write_json(site_data / "adopt.json", published, compact=True)
    write_json(site_data / "maintainer-wanted.json", {"generated_at": wanted_stamp, "projects": wanted}, compact=True)
    with_page = set(project_pages)

    def only_replied(row: Mapping[str, Any]) -> bool:
        """The project spoke last, but may have left itself the next step. Every other reason says it's the author's."""
        return row["waiting"] == "project_replied"

    def row_order(row: Mapping[str, Any]) -> tuple[bool, str, str, int]:
        return (only_replied(row), row["updated"] or "9999-12-31", row["repo"].lower(), row["number"] or 0)

    # language -> project -> its pull requests, the clear cases before the ones with only a reply, each longest
    # quiet first, and those for one issue together. Projects come in the order of their first pull request, so a
    # language lists every project with a clear case before the others, and the cap drops the clear cases last.
    by_language: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in sorted(rows, key=row_order):
        by_language.setdefault(row["language"] or "Other", {}).setdefault(row["repo"], []).append(row)
    grouped = {
        language: {repo: adopt_groups(pulls) for repo, pulls in by_project.items()}
        for language, by_project in by_language.items()
    }
    # Show at most ADOPT_PAGE_PER_PROJECT rows per project, so one repository can't fill a language. A pull
    # request that is only named on another one's row counts as shown.
    shown = {
        language: sum(len(group) for groups in by_project.values() for group in groups[:ADOPT_PAGE_PER_PROJECT])
        for language, by_project in grouped.items()
    }
    ordered = sorted(
        (language for language in grouped if language != "Other"),
        key=lambda language: (-shown[language], language.lower(), language),
    )
    if "Other" in grouped:
        ordered.append("Other")
    total = sum(shown.values())
    hidden = len(rows) - total
    project_count = sum(len(by_project) for by_project in grouped.values())

    used_anchors: set[str] = set()

    def language_anchor(language: str) -> str:
        slug = language.lower().replace("++", "pp").replace("#", "sharp")
        slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-") or "other"
        anchor = f"lang-{slug}"
        suffix = 2
        while anchor in used_anchors:
            anchor = f"lang-{slug}-{suffix}"
            suffix += 1
        used_anchors.add(anchor)
        return anchor

    def count_words(count: int, one: str, many: str) -> str:
        return f"{count:,} {one if count == 1 else many}"

    url = f"{SITE_URL}adopt/"
    title = "Stalled pull requests to adopt"
    # True of every row: most have an answer from the project, a few only its label (ADOPT_WAITING).
    these = "it" if total == 1 else "them"
    many = count_words(total, "open pull request", "open pull requests") if total else "Open pull requests"
    description = (
        f"{many} that would close an open issue, by language. The project answered or marked {these} as waiting for "
        "the author, who hasn't been back for two months."
    )
    if wanted:
        description += f" Plus {count_words(len(wanted), 'project', 'projects')} asking for maintainers."

    body = [
        '    <header class="page-head wrap">',
        '      <h1 class="page-title">Stalled pull requests to adopt</h1>',
        '      <p class="lede">Open pull requests that would close an open issue. The project answered or marked them '
        "as waiting for the author, who hasn't been back for two months or more. Read the thread first, then "
        '<a href="#ask">ask the author</a>.</p>',
        "    </header>",
        '    <div class="wrap adopt-layout">',
        '    <div class="adopt-list">',
        '      <div class="adopt-bar">',
    ]
    if len(ordered) > 1:
        options = [f'          <option value="">All languages ({total:,})</option>'] + [
            f'          <option value="{html.escape(language, quote=True)}">{html.escape(language)} '
            f"({shown[language]:,})</option>"
            for language in sorted(ordered, key=lambda language: (language == "Other", language.lower()))
        ]
        body += [
            '      <form class="board-controls">',
            '        <label class="field"><span>Language</span>',
            '          <select id="adopt-language" name="language">',
            *options,
            "          </select>",
            "        </label>",
            "      </form>",
        ]
    body += [
        '        <p class="adopt-also"><a href="#maintainers">Projects asking for maintainers</a></p>',
        "      </div>",
    ]
    if total:
        if len(ordered) > 1:
            body.append('      <p class="board-note adopt-none" id="adopt-none" role="status" hidden></p>')
        checked = f", checked {updated_time(adopt_stamp)}" if adopt_stamp else ""
        kinds = {only_replied(row) for row in rows}
        order = "Requested changes and labels first" if len(kinds) > 1 else "Longest quiet first"
        if hidden:
            order += f", up to {ADOPT_PAGE_PER_PROJECT} rows per project ({hidden:,} more not shown)"
        if True in kinds:
            # Said above the list because a language with nothing else has no ADOPT_REPLIED_LINE, and a project
            # with a clear case has such rows in its fold, before that line.
            order += ". Where the project only replied last, read the thread to see whose turn it is"
        body.append(
            f'      <p class="board-note">{count_words(total, "pull request", "pull requests")} from '
            f"{count_words(project_count, 'project', 'projects')}{checked}. {order}.</p>"
        )
    else:
        body += _scan_empty_state(
            "stalled pull requests", "No pull request to adopt right now", adopt_stamp, "none that waits for its author"
        )

    for language in ordered:
        anchor = language_anchor(language)
        by_project = grouped[language]
        count = (
            f"{count_words(shown[language], 'pull request', 'pull requests')} in "
            f"{count_words(len(by_project), 'project', 'projects')}"
        )
        body += [
            f'    <section class="board adopt-lang" id="{anchor}" '
            f'data-language="{html.escape(language, quote=True)}" aria-labelledby="{anchor}-title">',
            f'      <h2 id="{anchor}-title">{html.escape(language)} <span class="muted">{count}</span></h2>',
        ]
        # Two lists with a line between them, so a list holds nothing but rows and a screen reader counts them
        # right. The line belongs to its language: the filter hides it with the section, and a language with one
        # kind of row has none.
        clear = [repo for repo, groups in by_project.items() if not only_replied(groups[0][0])]
        replied = [repo for repo in by_project if repo not in clear]
        for repos in filter(None, (clear, replied)):
            named = ""
            if repos is replied and clear:
                body.append(f'      <p class="adopt-replied" id="{anchor}-replied">{ADOPT_REPLIED_LINE}</p>')
                named = f' aria-labelledby="{anchor}-replied"'
            body.append(f'      <ol class="irows" role="list"{named}>')
            for repo in repos:
                info = repositories.get(repo)
                stars = info.get("stars") if isinstance(info, Mapping) else None
                body += _adopt_project_rows(repo, by_project[repo], stars, with_page)
            body.append("      </ol>")
        body.append("    </section>")
    if total:
        excluded = (
            f"Left out this time: {left_out['no_answer']:,} that nobody from the project has answered, "
            f"{left_out['author_last']:,} where the author acted last, {left_out['approved']:,} approved and "
            f"{left_out['unclear']:,} where Radar can't tell. "
            if left_out
            else ""
        )
        body += [
            '      <p class="note adopt-how">How the list is made: Radar looks at the projects it lists that merged at '
            f"least {ADOPT_MIN_MERGE_RATE:.0%} of the pull requests outside contributors opened in the last 90 days. "
            "From those it takes open pull requests from people outside the team that were opened in the last year, "
            "would close an open issue, carry no label like blocked or on hold, and had no activity for "
            f"{ADOPT_STALE_DAYS} days. It lists one when someone from the project asked for changes or spoke last and "
            "the author hasn't commented, reviewed or pushed since, or when the project's own label says it waits for "
            f"the author. {excluded}"
            "The tags and the two numbers, lines added and removed, are what GitHub said on the day of the check, "
            "and Radar checks about once a week, so a thread may have moved on since. "
            'Data: <a href="../data/adopt.json">adopt.json</a></p>',
        ]
    body += [
        "    </div>",
        '    <aside class="adopt-ask" id="ask" aria-labelledby="ask-title">',
        '      <h2 class="h4" id="ask-title">Ask the author first</h2>',
        "      <p>Read the whole thread. The project may have changed its mind, or someone may already have offered to "
        "take over. If the next step is the author's, post this on the pull request:</p>",
        '      <div class="adopt-comment">',
        f'        <p id="ask-comment">{html.escape(ADOPT_ASK_COMMENT)}</p>',
        '        <button type="button" class="btn btn-quiet" data-copy-from="ask-comment">Copy comment</button>',
        '        <span class="visually-hidden" role="status" data-copy-status></span>',
        "      </div>",
        "      <p>If one person has several pull requests here, ask once. Give them about a week. If they hand it "
        "over or don't answer, tell the maintainers you'd like to pick it up, and start from the author's branch "
        "so their commits keep their name.</p>",
        '      <p><a href="../learn/keep-going/#taking-over-a-stalled-pull-request">Taking over a stalled pull '
        "request</a> in the guide has the steps.</p>",
        "    </aside>",
        "    </div>",
    ]

    settings = maintainer_wanted_settings(config or {})
    body += [
        '    <section class="wrap section adopt-wanted" id="maintainers" aria-labelledby="maintainers-title">',
        '      <h2 class="h2" id="maintainers-title">Projects asking for maintainers</h2>',
    ]
    if wanted:
        checked = f" Checked {updated_time(wanted_stamp)}." if wanted_stamp else ""
        days = settings["active_within_days"]
        window = "year" if days == 365 else f"{days:,} days"
        body += [
            f'      <p class="adopt-text">{count_words(len(wanted), "project says it is", "projects say they are")} '
            "looking for maintainers, through a topic on the repository or a labeled open issue. Each has "
            f"{settings['min_stars']:,} stars or more and had a push or a maintainer reply in the last "
            f"{window}.{checked}</p>",
            '      <p class="adopt-text">Read the issue or the README first to see what kind of help the project '
            "wants. If neither says, ask in an issue. Then offer something specific, like reviewing open pull "
            "requests or fixing a few bugs, before you ask for commit access.</p>",
            '      <ol class="irows" role="list">',
            *(_maintainer_row_html(row) for row in wanted),
            "      </ol>",
            '      <p class="note">Data: <a href="../data/maintainer-wanted.json">maintainer-wanted.json</a></p>',
        ]
    else:
        body += _scan_empty_state(
            "projects asking for maintainers", "No project is asking for maintainers right now", wanted_stamp
        )
    body.append("    </section>")

    page = page_common.document(
        slug="adopt",
        title=title,
        description=description,
        body=body,
        section="issues",
        next_kind="issues",
        css="adopt",
        scripts=("adopt.js",),
        # English only, like /welcoming/: without this a reader in another locale gets lang="de" on English text.
        html_attrs="data-i18n-fragments",
        head_extra=['<link rel="alternate" type="application/json" href="../data/adopt.json">'],
        og_title=title,
        page_type="CollectionPage",
        breadcrumbs=[("Open Source Radar", SITE_URL), ("Stalled pull requests", url)],
        page_extra={"dateModified": adopt_stamp or generated_at},
    )
    folder = ROOT / "site" / "adopt"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(page, encoding="utf-8")
    return total


def render_stats_archive() -> dict[str, str]:
    """Write site/stats/<YYYY-MM>/index.html for every archived month, with the change since the month before.

    Returns each archived month mapped to the date its snapshot was taken. A finished month does not
    change again, so the sitemap can give it that date instead of the date of this run.
    """
    months = stats_archive_months()
    snapshot_dates: dict[str, str] = {}
    previous: dict[str, Any] | None = None
    for index, month in enumerate(months):
        snap = json.loads((ROOT / STATS_ARCHIVE_DIR / f"{month}.json").read_text(encoding="utf-8"))
        snapshot_dates[month] = snap["generated_at"][:10]
        label = month_label(month)
        title = f"State of beginner issues, {label}"
        url = f"{SITE_URL}stats/{month}/"
        summary = (
            f"{snap['beginner_issues']:,} free beginner issues in {snap['languages']} languages on "
            f"{snap['generated_at'][:10]}. Half were older than {snap['median_age_days']:,} days."
        )

        def change(key: str, snap: dict[str, Any] = snap, previous: dict[str, Any] | None = previous) -> str:
            if previous is None or key not in previous:
                return ""
            diff = snap[key] - previous[key]
            return f" ({diff:+,} since {month_label(previous['generated_at'][:7])})"

        def cell(text: Any) -> str:
            return f"<td>{html.escape(str(text))}</td>"

        archive_links = []
        if index > 0:
            previous_month = months[index - 1]
            previous_label = html.escape(month_label(previous_month))
            archive_links.append(f'<a href="../{previous_month}/" rel="prev">← {previous_label}</a>')
        if index + 1 < len(months):
            next_month = months[index + 1]
            archive_links.append(f'<a href="../{next_month}/" rel="next">{html.escape(month_label(next_month))} →</a>')
        archive_nav = (
            f'<nav aria-label="Monthly archive navigation">{" · ".join(archive_links)}</nav>' if archive_links else ""
        )

        page = [
            "<!doctype html>",
            '<html lang="en" data-i18n-fragments>',
            "<head>",
            '  <meta charset="utf-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1">',
            f"  <title>{html.escape(title)} | Open Source Radar</title>",
            f'  <meta name="description" content="{html.escape(summary, quote=True)}">',
            f'  <link rel="canonical" href="{url}">',
            f'  <meta property="og:title" content="{html.escape(title, quote=True)}">',
            f'  <meta property="og:description" content="{html.escape(summary, quote=True)}">',
            '  <meta property="og:type" content="article">',
            f'  <meta property="og:url" content="{url}">',
            f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
            *OG_IMAGE_META,
            '  <meta name="twitter:card" content="summary_large_image">',
            '  <link rel="icon" href="../../assets/icon.svg" type="image/svg+xml">',
            '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
            '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
            '  <link rel="stylesheet" href="../../assets/style.css">',
            "  "
            + page_common.ld_json(
                page_common.page_node(
                    url,
                    f"{title} | Open Source Radar",
                    summary,
                    breadcrumbs=[
                        ("Open Source Radar", SITE_URL),
                        ("Stats", f"{SITE_URL}stats/"),
                        (title, url),
                    ],
                    extra={"datePublished": snap["generated_at"]},
                ),
                *SITE_NODES,
            ),
            chrome.marker("head"),
            "</head>",
            "<body>",
            '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
            chrome.marker("header", section="stats"),
            '  <main class="wrap" id="main">',
            '    <section class="hero">',
            f"      <h1>{html.escape(title)}</h1>",
            f'      <p class="lede">The {html.escape(label)} snapshot, kept as it was.</p>',
            f'      <p class="muted">Taken {updated_time(snap["generated_at"])}.</p>',
            *([f"      {archive_nav}"] if archive_nav else []),
            "    </section>",
            "    <ul>",
            f"      <li>{snap['beginner_issues']:,} free beginner issues{change('beginner_issues')}, "
            f"in {snap['languages']} languages and {snap['projects']:,} projects{change('projects')}.</li>",
            f"      <li>Half were older than {snap['median_age_days']:,} days{change('median_age_days')}. "
            f"{snap['opened_last_30_days']:,} were opened in the 30 days before.</li>",
            f"      <li>A maintainer had replied on {round(100 * snap['maintainer_replied_share'])}% of them.</li>",
            "    </ul>",
            "    <h2>Languages</h2>",
            '    <div class="table-scroll"><table>',
            "      <tr><th>Language</th><th>Issues</th><th>Median age</th></tr>",
        ]
        for row in snap["by_language"]:
            page.append(
                "      <tr>"
                + cell(row["language"])
                + cell(row["issues"])
                + cell(f"{row['median_age_days']} days")
                + "</tr>"
            )
        page.append("    </table></div>")
        if snap["welcoming_projects"]:
            page += [
                "    <h2>Projects that merged outside contributors</h2>",
                '    <div class="table-scroll"><table>',
                "      <tr><th>Project</th><th>Merged</th><th>Free beginner issues</th></tr>",
            ]
            for row in snap["welcoming_projects"]:
                page.append(
                    f"      <tr><td>{repo_link(row['repo'])}</td>"
                    + cell(f"{round(100 * row['merge_rate'])}% of {row['external_prs']}")
                    + cell(row["free_beginner_issues"])
                    + "</tr>"
                )
            page.append("    </table></div>")
        page += render_returning_projects_table(snap.get("returning_projects", []))
        page += [
            f'    <p class="muted">Raw numbers: <a href="https://github.com/TanbirRamim/open-source-radar/blob/main/'
            f'data/stats/{month}.json">data/stats/{month}.json</a></p>',
            chrome.marker("next", "    ", kind="stats-month", prev=months[index - 1] if index > 0 else None),
            "  </main>",
            chrome.marker("footer"),
            "</body>",
            "</html>",
            "",
        ]
        path = ROOT / "site" / "stats" / month / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(page), encoding="utf-8")
        previous = snap
    return snapshot_dates


# --------------------------------------------------------------------------- #
# Programs and deadlines: data/programs.json is edited by hand, not generated
# --------------------------------------------------------------------------- #

PROGRAM_KINDS = ("mentorship", "internship", "funding", "event", "fellowship")
# apply: you apply or sign up in this window (a single day is a deadline, open until that day).
# event: the program runs in this window and you can join while it does.
# info: milestones and periods you can't act on (orgs announced, coding period).
# apply: a window you apply in, or one deadline day. event: something you join while it runs.
# info: a milestone or period you can't act on. opens: the day applications open when no closing
# day is published; it counts as open until the program's next date starts.
PROGRAM_DATE_TYPES = ("apply", "event", "info", "opens")
PROGRAM_OPEN_TO = ("students", "everyone", "underrepresented")
PROGRAM_STATUSES = ("confirmed", "expected")
# Radar pages a program can point to as "Prepare on Radar". The home banner has a translated
# label for each (season.* keys in site/assets/i18n.js), so the list is closed.
PROGRAM_RADAR_LINKS = {
    "beginner/gsoc/": "beginner issues in past GSoC orgs",
    "?level=beginner": "beginner issues you can start today",
    "first-pr/": "your first PR, step by step",
}
PROGRAM_FIELDS: dict[str, tuple[type, bool]] = {
    # field: (type, required)
    "id": (str, True),
    "name": (str, True),
    "short": (str, False),
    "edition": (str, False),
    "url": (str, True),
    "organiser": (str, True),
    "kind": (str, True),
    "summary": (str, True),
    "paid": (bool, True),
    "stipend": (str, True),
    "who": (str, True),
    "open_to": (list, True),
    "remote": (bool, True),
    "effort": (str, True),
    "region": (str, True),
    # Places a worldwide program leaves out, so "Where you live" can hide it there.
    "not_open_in": (list, False),
    "rolling": (bool, False),
    "dates": (list, True),
    "dates_note": (str, False),
    # What an applicant can do now, one step at a time (PROGRAM_STEP_FIELDS).
    "prepare": (list, False),
    "recurrence": (str, True),
    "source": (str, True),
    "checked": (str, True),
    "radar_link": (str, False),
    "banner": (bool, False),
}
PROGRAM_DATE_FIELDS: dict[str, tuple[type, bool]] = {
    "label": (str, True),
    "type": (str, True),
    "start": (str, True),
    "end": (str, False),
    "status": (str, True),
}
# One preparation step: shown on the card from ``start`` to ``end``, both included.
PROGRAM_STEP_FIELDS: dict[str, tuple[type, bool]] = {
    "text": (str, True),
    # Words in the text that are a link: {"last year's list": "https://..."}.
    "links": (dict, False),
    "start": (str, True),
    "end": (str, True),
    "source": (str, True),
}
PROGRAM_STEP_MAX = 280
PROGRAM_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROGRAM_SUMMARY_MAX = 140
# Section anchors on /programs/; a program id can't take one of them.
PROGRAM_SECTIONS = {
    "open": "open-now",
    "soon": "coming-up",
    "later": "later",
    "funding": "funding",
    "closed": "closed",
}
PROGRAM_RESERVED_IDS = {*PROGRAM_SECTIONS.values(), "about", "main", "programs-filters"}
# Entries checked longer ago than this say their dates may be out of date (scripts/check_programs.py
# lists the same ones for the re-check issues).
PROGRAM_STALE_DAYS = 120
# "Coming up" is an application window or event that opens within this many days.
PROGRAM_SOON_DAYS = 60
# An open window that closes within this many days gets the warning diamond.
PROGRAM_CLOSING_DAYS = 14
PROGRAMS_PAGE_URL = f"{SITE_URL}programs/"
PROGRAMS_CALENDAR_URL = f"{SITE_URL}feeds/programs.ics"
# Prefilled "re-check these dates" issue for stale entries.
PROGRAM_RECHECK_URL = f"{RADAR_REPO_URL}/issues/new"
# Calendar UIDs must never change, or calendar apps show every deadline twice. They are kept apart
# from SITE_URL on purpose, so moving the site to another domain keeps them the same.
PROGRAM_UID_SUFFIX = "@programs.open-source-radar"


def _iso_day(value: Any) -> dt.date | None:
    """A strict YYYY-MM-DD date, or None. fromisoformat alone also takes 20270315 and 2027-W11."""
    if not isinstance(value, str) or not ISO_DAY.match(value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def check_program(program: Any, index: int = 0, today: dt.date | None = None) -> None:
    """Raise ValueError("<id>: <field>: <problem>") for the first problem in one program entry."""
    if not isinstance(program, dict):
        raise ValueError(f"program #{index + 1}: should be an object")
    raw_id = program.get("id")
    name = raw_id if isinstance(raw_id, str) and raw_id else f"program #{index + 1}"

    def fail(field: str, problem: str) -> None:
        raise ValueError(f"{name}: {field}: {problem}")

    def check_fields(entry: dict[str, Any], fields: dict[str, tuple[type, bool]], prefix: str = "") -> None:
        for field in entry:
            if field not in fields:
                fail(prefix + field, "unknown field, check the spelling")
        for field, (kind, required) in fields.items():
            if field not in entry:
                if required:
                    fail(prefix + field, "missing")
                continue
            # bool is a subclass of int, so check it exactly: paid: 1 is a mistake, not a yes.
            if type(entry[field]) is not kind:
                fail(prefix + field, f"should be a {'boolean' if kind is bool else kind.__name__}")
            if kind is str and not entry[field].strip() and field != "stipend":
                fail(prefix + field, "is empty")

    check_fields(program, PROGRAM_FIELDS)
    if not PROGRAM_ID.match(program["id"]):
        fail("id", "use lowercase letters, digits and single hyphens, like gsoc or lfx-mentorship")
    if program["id"] in PROGRAM_RESERVED_IDS:
        fail("id", "is a section name on the programs page, pick another")
    for field in ("url", "source"):
        if not program[field].startswith("https://"):
            fail(field, "should start with https://")
    if program["kind"] not in PROGRAM_KINDS:
        fail("kind", f"should be one of {', '.join(PROGRAM_KINDS)}")
    if len(program["summary"]) > PROGRAM_SUMMARY_MAX:
        fail("summary", f"keep it to one line, {PROGRAM_SUMMARY_MAX} characters at most")
    if program["paid"] and not program["stipend"].strip():
        fail("stipend", "say what it pays, since paid is true")
    open_to = program["open_to"]
    if not open_to or any(value not in PROGRAM_OPEN_TO for value in open_to) or len(set(open_to)) != len(open_to):
        fail("open_to", f"should list one or more of {', '.join(PROGRAM_OPEN_TO)}")
    checked = _iso_day(program["checked"])
    if checked is None:
        fail("checked", "should be a date like 2026-12-25")
    elif today is not None and checked > today:
        fail("checked", "is in the future")
    if "not_open_in" in program:
        places = program["not_open_in"]
        if not places or any(type(place) is not str or not place.strip() for place in places):
            fail("not_open_in", "should list one or more place names, like India")
        if len({place.lower() for place in places}) != len(places):
            fail("not_open_in", "lists a place twice")
        # The filter can only hide a program for the places it has an option for, so the card has to
        # name them all: someone choosing "Somewhere else" still sees the program.
        missing = [place for place in places if place.lower() not in program["who"].lower()]
        if missing:
            fail("not_open_in", f"name {', '.join(missing)} in who too, so the card says where it isn't open")
    if "radar_link" in program and program["radar_link"] not in PROGRAM_RADAR_LINKS:
        fail("radar_link", f"should be one of {', '.join(PROGRAM_RADAR_LINKS)}")
    if not program["dates"] and not program.get("rolling"):
        fail("dates", "add at least one date, or set rolling to true if you can apply any time")
    labels = set()
    for number, entry in enumerate(program["dates"], 1):
        where = f"dates[{number}]"
        if not isinstance(entry, dict):
            fail(where, "should be an object")
        check_fields(entry, PROGRAM_DATE_FIELDS, f"{where}.")
        if entry["type"] not in PROGRAM_DATE_TYPES:
            fail(f"{where}.type", f"should be one of {', '.join(PROGRAM_DATE_TYPES)}")
        if entry["status"] not in PROGRAM_STATUSES:
            fail(f"{where}.status", f"should be one of {', '.join(PROGRAM_STATUSES)}")
        start = _iso_day(entry["start"])
        if start is None:
            fail(f"{where}.start", "should be a date like 2027-03-15")
        if "end" in entry and entry["type"] == "opens":
            fail(f"{where}.end", "leave it out: opens is only the day applications open")
        if entry["type"] == "info" and entry["label"].lower().endswith(" open"):
            fail(f"{where}.type", 'use "opens" for the day applications open, so the page shows them as open')
        if "end" in entry:
            end = _iso_day(entry["end"])
            if end is None:
                fail(f"{where}.end", "should be a date like 2027-03-31")
            elif start is not None and end < start:
                fail(f"{where}.end", "is before start")
        if entry["label"] in labels:
            fail(f"{where}.label", "two dates have the same label")
        labels.add(entry["label"])
    previous_end = None
    for number, step in enumerate(program.get("prepare", []), 1):
        where = f"prepare[{number}]"
        if not isinstance(step, dict):
            fail(where, "should be an object")
        check_fields(step, PROGRAM_STEP_FIELDS, f"{where}.")
        if len(step["text"]) > PROGRAM_STEP_MAX:
            fail(f"{where}.text", f"keep it short, {PROGRAM_STEP_MAX} characters at most")
        if not step["source"].startswith("https://"):
            fail(f"{where}.source", "should start with https://")
        for words, url in step.get("links", {}).items():
            if not words.strip() or step["text"].count(words) != 1:
                fail(f"{where}.links", f"the text should have the words {words!r} exactly once")
            if not isinstance(url, str) or not url.startswith("https://"):
                fail(f"{where}.links", "every address should start with https://")
        spans = _link_spans(step)
        if any(after[0] < before[1] for before, after in itertools.pairwise(spans)):
            fail(f"{where}.links", "the words of two links shouldn't overlap")
        start, end = _iso_day(step["start"]), _iso_day(step["end"])
        if start is None:
            fail(f"{where}.start", "should be a date like 2027-03-15")
        if end is None:
            fail(f"{where}.end", "should be a date like 2027-03-31")
        if end < start:
            fail(f"{where}.end", "is before start")
        if previous_end is not None and start <= previous_end:
            fail(f"{where}.start", "starts before the step above it ends; the card shows one step at a time")
        previous_end = end
    if any(entry["status"] == "expected" for entry in program["dates"]) and not program.get("dates_note"):
        fail("dates_note", "say where the expected dates come from, like last year's timeline")


def load_programs(path: Path, today: dt.date | None = None) -> list[dict[str, Any]]:
    """Read and check data/programs.json. A missing file is an empty list.

    Every problem raises ValueError naming the program id and the field, so whoever adds a
    program sees what to fix. ``today`` (when given) also rejects ``checked`` dates in the future.
    """
    if not path.exists():
        return []
    try:
        programs = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name}: not valid JSON: {error}") from error
    if not isinstance(programs, list):
        raise ValueError(f"{path.name}: should be a JSON list of programs")
    seen: set[str] = set()
    for index, program in enumerate(programs):
        check_program(program, index, today)
        if program["id"] in seen:
            raise ValueError(f"{program['id']}: id: two programs use it")
        seen.add(program["id"])
        fill_open_ends(program)
    return programs


def fill_open_ends(program: dict[str, Any]) -> None:
    """An "opens" date has no published closing day, so it counts as open until the program's next
    date starts. Sets entry["until"] to the day before that; the last date stays open-ended."""
    for entry in program["dates"]:
        if entry["type"] != "opens":
            continue
        later = [other["start"] for other in program["dates"] if other["start"] > entry["start"]]
        if later:
            entry["until"] = (dt.date.fromisoformat(min(later)) - dt.timedelta(days=1)).isoformat()
        else:
            entry.pop("until", None)


def latest_check_day(generated_at: str, now: dt.datetime | None = None) -> dt.date:
    """The latest ``checked`` date the build accepts: tomorrow by the real clock, or the day after the
    issue data if that is later. A re-check merged before the next data refresh, or written in a time
    zone ahead of UTC, mustn't break the deploy."""
    day = (now or now_utc()).date()
    return max(iso_to_datetime(generated_at).date(), day) + dt.timedelta(days=1)


def program_title(program: dict[str, Any], *, short: bool = False) -> str:
    """ "Google Summer of Code 2027", or "GSoC 2027" with short=True (banner, calendar)."""
    name = program.get("short", program["name"]) if short else program["name"]
    return f"{name} {program['edition']}" if program.get("edition") else name


def date_bounds(entry: dict[str, Any]) -> tuple[dt.date, dt.date]:
    start = dt.date.fromisoformat(entry["start"])
    return start, dt.date.fromisoformat(entry["end"]) if entry.get("end") else start


def date_state(entry: dict[str, Any], today: dt.date) -> str:
    """'before', 'open' or 'after'. A one-day apply date is a deadline: open until that day."""
    start, end = date_bounds(entry)
    if entry["type"] == "apply" and "end" not in entry:
        return "open" if today <= start else "after"
    if today < start:
        return "before"
    if entry["type"] == "opens":
        return "after" if entry.get("until") and today > dt.date.fromisoformat(entry["until"]) else "open"
    return "open" if today <= end else "after"


def _in_days(days: int) -> str:
    """'today', 'tomorrow', 'in 9 days'; whole weeks from 60 days, whole months from 120.
    Rounding down, so a far date never sounds further away than it is."""
    if days <= 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 60:
        return f"in {days} days"
    if days < 120:
        return f"in {days // 7} weeks"
    return f"in {days // 30} months"


def date_countdown(entry: dict[str, Any], today: dt.date) -> tuple[str, str]:
    """Countdown for one date row, like ("Closes in 9 days", "good"). Tone is good, warn or ""."""
    start, end = date_bounds(entry)
    state = date_state(entry, today)
    kind = entry["type"]
    single = "end" not in entry

    def closing(days: int, verb: str) -> tuple[str, str]:
        tone = "warn" if days <= PROGRAM_CLOSING_DAYS else "good"
        return f"{verb} {_in_days(days)}", tone

    if kind == "opens":
        if state == "open":
            return "Open now", "good"
        if state == "after":
            return "Passed", ""
        return _in_days((start - today).days).capitalize(), ""
    if kind == "apply":
        if state == "after":
            return "Closed", ""
        if single:
            return closing((start - today).days, "Due")
        if state == "before":
            return f"Opens {_in_days((start - today).days)}", ""
        return closing((end - today).days, "Closes")
    if single:
        days = (start - today).days
        if days < 0:
            return "Passed", ""
        return _in_days(days).capitalize(), ""
    if state == "before":
        return f"Starts {_in_days((start - today).days)}", ""
    if state == "open":
        text, tone = closing((end - today).days, "Ends")
        return text, tone if kind == "event" else ""
    return "Ended", ""


def date_sentence(entry: dict[str, Any], today: dt.date) -> str:
    """The same countdown as a sentence led by the label: "Contributor applications close in 9 days".

    Apply windows take a plural label ("Mentee applications"), events and periods a singular one
    ("Coding period"); CONTRIBUTING says so for people adding programs.
    """
    start, end = date_bounds(entry)
    state = date_state(entry, today)
    label = entry["label"]
    if entry["type"] == "opens" and state != "before":
        return f"{label} now" if state == "open" else f"{label}: passed"
    if entry["type"] == "apply" and "end" in entry:
        if state == "before":
            return f"{label} open {_in_days((start - today).days)}"
        if state == "open":
            return f"{label} close {_in_days((end - today).days)}"
        return f"{label} closed"
    if "end" not in entry:
        days = (start - today).days
        return f"{label} {_in_days(days)}" if days >= 0 else f"{label}: passed"
    if state == "before":
        return f"{label} starts {_in_days((start - today).days)}"
    if state == "open":
        return f"{label} ends {_in_days((end - today).days)}"
    return f"{label} ended"


def _actionable(program: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entry in program["dates"] if entry["type"] in ("apply", "event", "opens")]


def _open_until(entry: dict[str, Any]) -> dt.date:
    """When an open date closes, for ordering. An "opens" date has no closing day, so it goes last."""
    return dt.date.max if entry["type"] == "opens" else date_bounds(entry)[1]


def program_next(program: dict[str, Any], today: dt.date) -> dict[str, Any] | None:
    """The date to act on next: the open window closing soonest, else the next one to open,
    else the next milestone. None when nothing is ahead (and for rolling programs without dates)."""
    actionable = _actionable(program)
    open_now = [entry for entry in actionable if date_state(entry, today) == "open"]
    if open_now:
        return min(open_now, key=lambda entry: (_open_until(entry), entry["label"]))
    upcoming = [entry for entry in actionable if date_state(entry, today) == "before"]
    if upcoming:
        return min(upcoming, key=lambda entry: (date_bounds(entry)[0], entry["label"]))
    ahead = [entry for entry in program["dates"] if entry["type"] == "info" and date_bounds(entry)[1] >= today]
    return min(ahead, key=lambda entry: (date_bounds(entry)[0], entry["label"])) if ahead else None


def program_section(program: dict[str, Any], today: dt.date) -> str:
    """open, soon, later, funding or closed: where the program goes on /programs/ on ``today``."""
    if program["kind"] == "funding":
        return "funding"
    actionable = _actionable(program)
    if program.get("rolling") or any(date_state(entry, today) == "open" for entry in actionable):
        return "open"
    # Programs that only publish milestones (like the day applications open, with no closing day)
    # are placed by their next milestone instead.
    pool = actionable or program["dates"]
    starts = [date_bounds(entry)[0] for entry in pool if date_state(entry, today) == "before"]
    if not starts:
        return "closed"
    return "soon" if (min(starts) - today).days <= PROGRAM_SOON_DAYS else "later"


def program_sort_key(program: dict[str, Any], today: dt.date) -> tuple[int, dt.date, str]:
    """Soonest deadline (or opening) first; programs with no date ahead, like rolling ones, last."""
    entry = program_next(program, today)
    if entry is None:
        return (1, dt.date.max, program["name"].lower())
    start = date_bounds(entry)[0]
    return (0, _open_until(entry) if date_state(entry, today) == "open" else start, program["name"].lower())


def bucket_programs(programs: list[dict[str, Any]], today: dt.date) -> dict[str, list[dict[str, Any]]]:
    """Programs per section, each sorted by program_sort_key. Every section key is present."""
    sections: dict[str, list[dict[str, Any]]] = {key: [] for key in PROGRAM_SECTIONS}
    for program in programs:
        sections[program_section(program, today)].append(program)
    for items in sections.values():
        items.sort(key=lambda program: program_sort_key(program, today))
    return sections


def later_heading(programs: list[dict[str, Any]], today: dt.date) -> str:
    """ "Later in 2027" when every later program next opens in one year, else "Later"."""
    years = set()
    for program in programs:
        entry = program_next(program, today)
        if entry is not None:
            years.add(date_bounds(entry)[0].year)
    return f"Later in {years.pop()}" if len(years) == 1 else "Later"


def program_is_stale(program: dict[str, Any], today: dt.date) -> bool:
    return (today - dt.date.fromisoformat(program["checked"])).days > PROGRAM_STALE_DAYS


def program_dates_passed(program: dict[str, Any], today: dt.date) -> bool:
    """True when every date is behind us, so the next cycle's dates need adding."""
    return not program.get("rolling") and all(date_bounds(entry)[1] < today for entry in program["dates"])


def _program_day(value: str, *, year: bool = True) -> str:
    return human_day(dt.date.fromisoformat(value), year=year)


# The programs people ask about most, in the order the answer on /programs/ names them.
ANSWER_PROGRAMS = ("gsoc", "outreachy", "lfx-mentorship")


def programs_answer(programs: list[dict[str, Any]], today: dt.date) -> str:
    """The answer to "when are the GSoC and Outreachy deadlines?", from data/programs.json, for the page top.

    Each flagship program's next application window that has not ended, marked when it is only expected,
    then the next confirmed deadline of any program. Empty when the data has none of them.
    """
    parts = []
    by_id = {program["id"]: program for program in programs}
    for program_id in ANSWER_PROGRAMS:
        program = by_id.get(program_id)
        if not program:
            continue
        ahead = [
            entry
            for entry in program.get("dates", [])
            if entry.get("type") == "apply" and entry.get("start") and date_bounds(entry)[1] >= today
        ]
        if not ahead:
            continue
        entry = min(ahead, key=lambda e: e["start"])
        expected = " (expected from last year, not announced yet)" if entry.get("status") == "expected" else ""
        label = _lower_first(entry.get("label", "applications"))
        parts.append(f"{program_title(program)} {label}: {program_date_range(entry)}{expected}.")
    closing = next(
        (
            m
            for m in page_common.program_milestones(programs, today)
            if m["what"] == "closes" and m["status"] == "confirmed" and m["id"] not in ANSWER_PROGRAMS
        ),
        None,
    )
    if closing:
        parts.append(
            f"Next deadline of the other programs: {closing['program']}, {_lower_first(closing['label'])}, "
            f"{_program_day(closing['at'])}."
        )
    if not parts:
        return ""
    paid = sum(1 for program in programs if program.get("paid"))
    return " ".join(parts) + f" {len(programs)} programs in all, {paid} of them paid."


def program_date_range(entry: dict[str, Any]) -> str:
    """ "18 Feb 2027", "15 to 30 Mar 2027", "19 Jan to 3 Feb 2027" or across a new year."""
    start, end = date_bounds(entry)
    if start == end:
        return _program_day(entry["start"])
    if start.year != end.year:
        return f"{_program_day(entry['start'])} to {_program_day(entry['end'])}"
    if start.month == end.month:
        return f"{start.day} to {_program_day(entry['end'])}"
    return f"{_program_day(entry['start'], year=False)} to {_program_day(entry['end'])}"


def _time_range_html(entry: dict[str, Any]) -> str:
    """program_date_range with machine-readable <time> elements around each end of the range."""
    text = html.escape(program_date_range(entry))
    start, end = date_bounds(entry)
    if start == end:
        return f'<time datetime="{entry["start"]}">{text}</time>'
    first, _, second = text.partition(" to ")
    return f'<time datetime="{entry["start"]}">{first}</time> to <time datetime="{entry["end"]}">{second}</time>'


def program_step(program: dict[str, Any], today: dt.date) -> dict[str, Any] | None:
    """The preparation step for ``today``, or None between steps and for programs without any."""
    for step in program.get("prepare", []):
        if dt.date.fromisoformat(step["start"]) <= today <= dt.date.fromisoformat(step["end"]):
            return step
    return None


def _link_spans(step: dict[str, Any]) -> list[tuple[int, int, str]]:
    """Where the words of each link sit in the step's text, in reading order."""
    links = step.get("links", {}).items()
    return sorted((step["text"].index(words), step["text"].index(words) + len(words), url) for words, url in links)


def _step_text(step: dict[str, Any]) -> str:
    """A step's text with the words in ``links`` turned into links."""
    text, parts, done = step["text"], [], 0
    for start, end, url in _link_spans(step):
        parts.append(html.escape(text[done:start]))
        parts.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(text[start:end])}</a>')
        done = end
    return "".join(parts) + html.escape(text[done:])


def _program_steps(program: dict[str, Any], today: dt.date) -> list[str]:
    """The card's "Now: ..." line. Every step is in the page and programs.js shows the one for the visitor's day."""
    current = program_step(program, today)
    return [
        f'          <p class="program-now" data-step-start="{step["start"]}" data-step-end="{step["end"]}"'
        f"{'' if step is current else ' hidden'}><strong>Now:</strong> {_step_text(step)} "
        f'<a href="{html.escape(step["source"], quote=True)}">Official page</a></p>'
        for step in program.get("prepare", [])
    ]


def program_recheck_url(program: dict[str, Any]) -> str:
    title = f"Re-check {program_title(program)} dates"
    body = (
        f"The dates for {program['name']} in data/programs.json were last checked on {program['checked']}.\n\n"
        f"Source: {program['source']}\n\n"
        "Read the official page, update the dates (confirmed or expected), set checked to today's date "
        "and run `python3 -m unittest discover scripts`."
    )
    return f"{PROGRAM_RECHECK_URL}?{urllib.parse.urlencode({'title': title, 'body': body})}"


def _program_card(program: dict[str, Any], today: dt.date, up: str) -> list[str]:
    esc = html.escape
    pid = program["id"]
    next_entry = program_next(program, today)
    if program.get("rolling"):
        headline, tone = "You can apply any time", "good"
    elif next_entry is not None:
        headline = date_sentence(next_entry, today)
        _, tone = date_countdown(next_entry, today)
    else:
        headline, tone = "No dates ahead yet", ""
    region = program["region"]
    place = region
    if region == "global":
        # Places it leaves out are listed under "Who can apply" (check_program makes sure).
        place = "check eligibility for your country" if program.get("not_open_in") else "worldwide"
    where = ("Remote" if program["remote"] else "In person") + f", {place}"
    meta = " · ".join(
        [program["organiser"], program["kind"].capitalize(), "Paid" if program["paid"] else "Unpaid", where]
    )
    pay = (
        program["stipend"]
        if program["paid"]
        else "Not paid" + (f". {program['stipend']}" if program["stipend"] else "")
    )
    rows = []
    for entry in sorted(program["dates"], key=lambda e: (e["start"], e.get("end", e["start"]))):
        countdown, row_tone = date_countdown(entry, today)
        # Only the date to act on next gets a dot or a diamond, so the mark keeps its meaning.
        row_tone = row_tone if entry is next_entry else ""
        past = date_state(entry, today) == "after" or (
            "end" not in entry and entry["type"] in ("event", "info") and date_bounds(entry)[0] < today
        )
        expected = ' <span class="date-expected">expected</span>' if entry["status"] == "expected" else ""
        rows.append(
            f'          <li class="program-date{" is-past" if past else ""}" '
            f'data-label="{esc(entry["label"], quote=True)}">'
            f'<span class="date-label">{esc(entry["label"])}</span> '
            f'<span class="date-when">{_time_range_html(entry)}{expected}</span> '
            f'<span class="date-countdown{f" {row_tone}" if row_tone else ""}">{esc(countdown)}</span></li>'
        )
    if program.get("rolling") and not program["dates"]:
        rows.append(
            '          <li class="program-date"><span class="date-label">Applications</span> '
            '<span class="date-when">Open all year</span> <span class="date-countdown good">Rolling</span></li>'
        )
    links = [f'<a href="{esc(program["url"], quote=True)}">Official site</a>']
    if program["source"] != program["url"]:
        links.append(f'<a href="{esc(program["source"], quote=True)}">Where these dates come from</a>')
    if program.get("radar_link"):
        links.append(
            f'<a href="{up}{esc(program["radar_link"], quote=True)}">Prepare on Radar: '
            f"{esc(PROGRAM_RADAR_LINKS[program['radar_link']])}</a>"
        )
    stale = program_is_stale(program, today)
    return [
        f'      <li class="program" id="{pid}" data-paid="{str(program["paid"]).lower()}" '
        f'data-open-to="{" ".join(program["open_to"])}" data-region="{esc(region, quote=True)}">',
        '        <div class="program-main">',
        f'          <h3 class="program-name"><a href="{esc(program["url"], quote=True)}">'
        f"{esc(program_title(program))}</a></h3>",
        f'          <p class="program-meta">{esc(meta)}</p>',
        f'          <p class="program-summary">{esc(program["summary"])}</p>',
        f'          <ul class="signals program-next"><li class="{tone or "neutral"}">{esc(headline)}</li></ul>',
        *_program_steps(program, today),
        '          <dl class="program-facts">',
        f"            <dt>Who can apply</dt><dd>{esc(program['who'])}</dd>",
        f"            <dt>Pay</dt><dd>{esc(pay)}</dd>",
        f"            <dt>Time</dt><dd>{esc(program['effort'])}</dd>",
        f"            <dt>How often</dt><dd>{esc(program['recurrence'])}</dd>",
        "          </dl>",
        "        </div>",
        '        <div class="program-when">',
        '          <ol class="program-dates">',
        *rows,
        "          </ol>",
        *([f'          <p class="program-note">{esc(program["dates_note"])}</p>'] if program.get("dates_note") else []),
        f'          <p class="program-checked">Checked <time datetime="{program["checked"]}">'
        f"{esc(_program_day(program['checked']))}</time></p>",
        f'          <p class="program-stale"{"" if stale else " hidden"}>These dates may be out of date. '
        f'<a href="{esc(program_recheck_url(program), quote=True)}">Help us re-check them</a></p>',
        "        </div>",
        f'        <p class="program-links">{" · ".join(links)}</p>',
        "      </li>",
    ]


def _programs_for_page(programs: list[dict[str, Any]]) -> str:
    """The data programs.js needs to redo sections and countdowns in the browser, as inline JSON."""
    keep = (
        "id",
        "name",
        "short",
        "edition",
        "kind",
        "paid",
        "open_to",
        "region",
        "not_open_in",
        "rolling",
        "dates",
        "checked",
    )
    slim = [{key: program[key] for key in keep if key in program} for program in programs]
    return page_common.script_json(slim)


def _programs_timeline(programs: list[dict[str, Any]], today: dt.date) -> list[str]:
    """The next twelve months as one timeline (scripts/pages/timeline.py), above the program cards."""
    lines = page_timeline.gantt_html(
        programs, today, months=12, href_prefix="#", caption_id="timeline-title", indent="      "
    )
    if not lines:
        return []
    return [
        '    <section class="programs-timeline" aria-labelledby="timeline-title">',
        '      <h2 class="h3" id="timeline-title">The next twelve months</h2>',
        '      <p class="muted"><span class="on-wide">Solid bars are announced dates. Dashed ones are expected from '
        "last year's timeline. The line is today. Each name jumps to its card below.</span>"
        '<span class="on-narrow">The next date for each program. Dates marked expected follow last year. '
        "Each name jumps to its card below.</span></p>",
        *lines,
        '      <ul class="gantt-legend" aria-hidden="true">',
        "        <li><i></i>Applications open</li>",
        '        <li><i class="is-expected"></i>Expected</li>',
        '        <li><i class="is-event"></i>The program runs</li>',
        '        <li><i class="is-today"></i>Today</li>',
        "      </ul>",
        "    </section>",
    ]


def render_programs_page(programs: list[dict[str, Any]], generated_at: str) -> bool:
    """Write site/programs/index.html: every program, grouped by what you can do now.

    Sections and countdowns are worked out for the build day here, and again in the browser by
    site/assets/programs.js (same rules, tested in scripts/site_programs.test.mjs), so a page
    built yesterday still says "closes today". False and no page when there are no programs.
    """
    if not programs:
        return False
    today = iso_to_datetime(generated_at).date()
    up = "../"
    url = PROGRAMS_PAGE_URL
    sections = bucket_programs(programs, today)
    regions = sorted({program["region"] for program in programs if program["region"] != "global"})
    count = len(programs)
    oldest_check = min(program["checked"] for program in programs)
    title = "Open source programs and deadlines"
    description = (
        f"{count} programs that mentor, pay or fund open source contributors, from Google Summer of Code and "
        "Outreachy to NLnet grants: who can apply, what they pay and the dates, checked on each official site."
    )
    webcal = "webcal://" + PROGRAMS_CALENDAR_URL.removeprefix("https://")
    google = "https://calendar.google.com/calendar/r?" + urllib.parse.urlencode({"cid": webcal})
    headings = {
        "open": "Open now",
        "soon": f"Coming up in the next {PROGRAM_SOON_DAYS} days",
        "later": later_heading(sections["later"], today),
        "funding": "Funding for your own project",
        "closed": "Closed for now",
    }
    intros = {
        "open": "Applications or sign-ups are open today.",
        "soon": "Applications open soon. Read each program's rules now, so you're ready when it opens.",
        "later": "Further out. Many programs want to see a contribution before you apply, so starting early helps.",
        "funding": "Grants and funds for open source work you already do or want to start. "
        "Most take applications all year or close every few months.",
        "closed": "Applications closed for this round. They usually come back next year.",
    }
    answer = programs_answer(programs, today)
    structured = {
        "@type": "CollectionPage",
        "@id": f"{url}#page",
        "name": title,
        "url": url,
        "description": description,
        "inLanguage": "en",
        "dateModified": max(program["checked"] for program in programs),
        "isPartOf": {"@id": page_common.WEBSITE["@id"]},
        "publisher": {"@id": page_common.MAKER["@id"]},
        "breadcrumb": page_common.breadcrumb_list([("Open Source Radar", SITE_URL), ("Programs and deadlines", url)]),
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": count,
            "itemListElement": [
                {"@type": "ListItem", "position": n, "url": f"{url}#{program['id']}", "name": program_title(program)}
                for n, program in enumerate((program for key in PROGRAM_SECTIONS for program in sections[key]), start=1)
            ],
        },
    }
    json_ld = page_common.ld_json(structured, *SITE_NODES)
    page = [
        "<!doctype html>",
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{title}: GSoC, Outreachy, LFX and more | Open Source Radar</title>",
        f'  <meta name="description" content="{html.escape(description, quote=True)}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{title}">',
        f'  <meta property="og:description" content="{html.escape(description, quote=True)}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{url}">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        *OG_IMAGE_META,
        '  <meta name="twitter:card" content="summary_large_image">',
        '  <link rel="alternate" type="text/calendar" title="Open source program deadlines" '
        f'href="{up}feeds/programs.ics">',
        f'  <link rel="icon" href="{up}assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        f'  <link rel="stylesheet" href="{up}assets/style.css">',
        # Theme, site.js and i18n.js (before programs.js), shared with every page (scripts/chrome.py).
        chrome.marker("head"),
        f'  <script src="{up}assets/programs.js" defer></script>',
        f"  {json_ld}",
        "</head>",
        "<body>",
        '  <a class="skip" href="#main" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section="programs"),
        '  <main class="wrap programs-page" id="main">',
        '    <nav class="crumbs" aria-label="Breadcrumb">'
        f'<a href="{up}">Open Source Radar</a> <span aria-hidden="true">›</span> '
        '<span aria-current="page">Programs and deadlines</span></nav>',
        '    <section class="hero">',
        f"      <h1>{title}</h1>",
        f'      <p class="lede">{html.escape(description)}</p>',
        *([f'      <p class="programs-answer" id="answer">{html.escape(answer)}</p>'] if answer else []),
        '      <p class="programs-subscribe">Put every deadline in your calendar: '
        f'<a href="{html.escape(webcal, quote=True)}">Apple or Outlook</a> · '
        f'<a href="{html.escape(google, quote=True)}">Google Calendar</a> · '
        f'<a href="{up}feeds/programs.ics" download>.ics file</a></p>',
        f'      <p class="muted">Every program was checked on its official site on or after '
        f'<time datetime="{oldest_check}">{_program_day(oldest_check)}</time>. Dates marked '
        "<span class=\"date-expected\">expected</span> aren't announced yet and follow last year's timeline. "
        "Always check the official page before you apply.</p>",
        "    </section>",
        *_programs_timeline(programs, today),
        '    <form class="programs-filters" id="programs-filters" aria-label="Filter programs" hidden>',
        '      <fieldset class="programs-toggles">',
        '        <legend class="visually-hidden">Show only programs that are</legend>',
        '        <label><input type="checkbox" name="paid" value="1"> Paid</label>',
        '        <label><input type="checkbox" name="students" value="1"> Open to students</label>',
        '        <label><input type="checkbox" name="everyone" value="1"> Open to everyone</label>',
        '        <label><input type="checkbox" name="underrepresented" value="1"> For underrepresented groups</label>',
        "      </fieldset>",
        '      <label class="field programs-region"><span>Where you live</span>',
        '        <select name="region">',
        '          <option value="">Anywhere</option>',
        *[
            f'          <option value="{html.escape(region.lower(), quote=True)}">{html.escape(region)}</option>'
            for region in regions
        ],
        '          <option value="elsewhere">Somewhere else</option>',
        "        </select>",
        "      </label>",
        "    </form>",
        '    <p class="visually-hidden" id="programs-status" aria-live="polite" aria-atomic="true"></p>',
        '    <p class="programs-count" id="programs-count" hidden>'
        '<span id="programs-count-text"></span> '
        '<button type="button" class="link-button" id="programs-clear">Clear filters</button></p>',
    ]
    for key, anchor in PROGRAM_SECTIONS.items():
        items = sections[key]
        page += [
            # The id stays on the h2 (its anchor link), so the section is labelled by it, not a second id.
            f'    <section class="programs-section" data-section="{key}" aria-labelledby="{anchor}"'
            f"{'' if items else ' hidden'}>",
            section_heading(anchor, headings[key]).replace("    <h2", "      <h2", 1),
            f'      <p class="programs-intro">{html.escape(intros[key])}</p>',
            '      <ol class="program-list">',
        ]
        for program in items:
            page += _program_card(program, today, up)
        page += ["      </ol>", "    </section>"]
    page += [
        '    <p class="programs-empty" id="programs-empty" hidden>No program matches all of these. '
        '<button type="button" class="link-button" id="programs-empty-clear">Clear filters</button></p>',
        '    <section class="programs-about" aria-labelledby="about">',
        section_heading("about", "How these dates are checked").replace("    <h2", "      <h2", 1),
        "      <p>Every program here is free to join. Dates come from each program's own site, never from blogs, "
        "and each card links the page they came from. A date is <em>confirmed</em> when the program has announced it "
        "for this round, and <em>expected</em> when it follows last year's timeline. Entries not checked for "
        f"{PROGRAM_STALE_DAYS} days ask for a re-check.</p>",
        "      <p>Countdowns use your device's date, and deadlines usually fall at a set hour in one time zone, "
        "so give yourself a day of margin.</p>",
        '      <p>Missing a program, or found a wrong date? The list lives in <a href="'
        f'{RADAR_REPO_URL}/blob/main/data/programs.json">data/programs.json</a>. '
        f'<a href="{RADAR_REPO_URL}/blob/main/CONTRIBUTING.md#keeping-programs-current">How to add or fix one</a>.</p>',
        "    </section>",
        chrome.marker("next", "    ", kind="programs"),
        "  </main>",
        chrome.marker("footer"),
        # No age hint here: the first <time> is the day the dates were checked, not a refresh time.
        f'  <script type="application/json" id="programs-data">{_programs_for_page(programs)}</script>',
        "</body>",
        "</html>",
        "",
    ]
    path = ROOT / "site" / "programs" / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(page), encoding="utf-8")
    return True


# --------------------------------------------------------------------------- #
# Calendar feed (RFC 5545)
# --------------------------------------------------------------------------- #

ICS_LINE_OCTETS = 75


def ics_escape(text: str) -> str:
    """Escape a TEXT value: backslash, semicolon, comma and line breaks (RFC 5545 3.3.11)."""
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def ics_fold(line: str) -> str:
    """Fold one content line at 75 octets (RFC 5545 3.1), never inside a UTF-8 character.
    Continuation lines start with one space, which counts toward their 75."""
    out: list[str] = []
    current, size, limit = "", 0, ICS_LINE_OCTETS
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            out.append(current)
            current, size, limit = " ", 1, ICS_LINE_OCTETS
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out)


def _ics_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


MONTH_NAMES = frozenset(
    (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
)


def _lower_first(label: str, keep: frozenset[str] = frozenset()) -> str:
    """ "Contributor applications" -> "contributor applications" for the middle of a sentence.

    Names keep their capital: acronyms ("LFX term 1"), months ("January call deadline") and any
    word in `keep`, such as the program's own name ("Outreachy contribution period").
    """
    first = label.split(" ", 1)[0]
    if first[1:].islower() and first[0].isupper() and first not in MONTH_NAMES and first not in keep:
        return label[0].lower() + label[1:]
    return label


def program_calendar_events(program: dict[str, Any]) -> list[dict[str, Any]]:
    """Calendar entries for one program: windows you apply in get an "open" and a "close" day,
    deadlines and milestones one day, events one entry for their whole run. Periods you can't
    act on (a coding period) are left out to keep the calendar quiet."""
    title = program_title(program, short=True)
    names = frozenset(f"{program['name']} {program.get('short', '')}".split())
    events = []
    for entry in program["dates"]:
        start, end = date_bounds(entry)
        label = _lower_first(entry["label"], names)
        base = f"{program['id']}-{_ics_slug(entry['label'])}-{start.year}"
        if entry["type"] == "apply" and "end" in entry:
            found = [
                {"uid": f"{base}-open", "day": start, "until": start, "summary": f"{title}: {label} open"},
                {"uid": f"{base}-close", "day": end, "until": end, "summary": f"{title}: {label} close"},
            ]
        elif entry["type"] == "event" and "end" in entry:
            found = [{"uid": base, "day": start, "until": end, "summary": title}]
        elif "end" not in entry:
            found = [{"uid": base, "day": start, "until": start, "summary": f"{title}: {label}"}]
        else:
            found = []
        events += [{**event, "entry": entry} for event in found]
    return events


def render_programs_calendar(programs: list[dict[str, Any]], generated_at: str) -> str:
    """Write site/feeds/programs.ics and return its text. All-day events, stable UIDs, CRLF, folded lines.

    DTSTAMP is the day the program was last checked, so the file only changes when the data does.
    Expected dates are TENTATIVE and say "expected" in the title.
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Open Source Radar//Programs and deadlines//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Open source programs and deadlines",
        "X-WR-CALDESC:"
        + ics_escape(
            "Application windows, deadlines and events for GSoC, Outreachy, LFX, Hacktoberfest, NLnet and more, "
            f"from Open Source Radar. Details and sources: {PROGRAMS_PAGE_URL}"
        ),
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
        "X-PUBLISHED-TTL:PT12H",
    ]
    for program in sorted(programs, key=lambda p: p["id"]):
        stamp = program["checked"].replace("-", "") + "T000000Z"
        for event in sorted(program_calendar_events(program), key=lambda e: (e["day"], e["uid"])):
            entry = event["entry"]
            expected = entry["status"] == "expected"
            summary = event["summary"] + (" (expected date)" if expected else "")
            description = [program["summary"], f"Who can apply: {program['who']}"]
            if program["paid"]:
                description.append(f"Pay: {program['stipend']}")
            if expected:
                description.append(program.get("dates_note") or "Expected date, not announced yet.")
            description += [
                f"Dates from: {program['source']} (checked {program['checked']})",
                f"More: {PROGRAMS_PAGE_URL}#{program['id']}",
            ]
            lines += [
                "BEGIN:VEVENT",
                f"UID:{event['uid']}{PROGRAM_UID_SUFFIX}",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{event['day']:%Y%m%d}",
                # All-day ends are exclusive, so a one-day event ends the next day.
                f"DTEND;VALUE=DATE:{event['until'] + dt.timedelta(days=1):%Y%m%d}",
                f"SUMMARY:{ics_escape(summary)}",
                f"DESCRIPTION:{ics_escape(chr(10).join(description))}",
                f"URL:{program['url']}",
                f"STATUS:{'TENTATIVE' if expected else 'CONFIRMED'}",
                "TRANSP:TRANSPARENT",
                f"CATEGORIES:{ics_escape(program['kind'])}",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    text = "\r\n".join(ics_fold(line) for line in lines) + "\r\n"
    path = ROOT / "site" / "feeds" / "programs.ics"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return text


def render_programs(generated_at: str) -> bool:
    """Load data/programs.json, then write /programs/, the calendar and site/data/programs.json.
    Returns whether the page was written (for the sitemap and llms.txt)."""
    programs = load_programs(ROOT / "data" / "programs.json", latest_check_day(generated_at))
    if not programs:
        return False
    render_programs_calendar(programs, generated_at)
    write_json(ROOT / "site" / "data" / "programs.json", programs, compact=True)
    return render_programs_page(programs, generated_at)


def query_only_languages(names: Iterable[str], slugs: dict[str, str], page_slugs: Iterable[str]) -> list[str]:
    """Languages that need a ?language= search URL in the sitemap because they have no static page.

    The home page's canonical is the root URL, so a filtered search that duplicates a
    beginner/<slug>/ page only competes with it in search results.
    """
    written = set(page_slugs)
    return sorted(name for name in names if slugs.get(name) not in written)


ROBOTS_TXT = (
    "User-agent: *\n"
    "Allow: /\n"
    "\n"
    "# Every crawler is welcome, search engines and AI assistants alike (Googlebot, Bingbot, OAI-SearchBot,\n"
    "# ChatGPT-User, PerplexityBot, Claude-SearchBot, Claude-User and the rest). Summaries for AI assistants:\n"
    f"# {SITE_URL}llms.txt\n"
    f"# {SITE_URL}llms-full.txt\n"
    "\n"
    f"Sitemap: {SITE_URL}sitemap.xml\n"
)


def digest_head(url: str, title: str, description: str, weeks: list[tuple[str, list[dict[str, Any]]]]) -> str:
    """noindex while the digest is empty, otherwise the page's JSON-LD joined to the site nodes."""
    if not weeks:
        return '<meta name="robots" content="noindex">'
    structured = {
        "@type": "CollectionPage",
        "@id": f"{url}#page",
        "name": title,
        "url": url,
        "description": description,
        "inLanguage": "en",
        "dateModified": weeks[0][0],
        "isPartOf": {"@id": page_common.WEBSITE["@id"]},
        "publisher": {"@id": page_common.MAKER["@id"]},
        "breadcrumb": page_common.breadcrumb_list([("Open Source Radar", SITE_URL), ("Weekly digest", url)]),
    }
    return page_common.ld_json(structured, *SITE_NODES)


def load_digests() -> list[tuple[str, list[dict[str, Any]]]]:
    """The saved weekly picks in data/digests/*.json (#994) as (date, issues), newest week first."""
    weeks = []
    for path in (ROOT / "data" / "digests").glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        weeks.append((dt.date.fromisoformat(payload["date"]).isoformat(), payload["issues"]))
    return sorted(weeks, key=lambda week: week[0], reverse=True)


def render_digest(generated_at: str, weeks: list[tuple[str, list[dict[str, Any]]]] | None = None) -> None:
    """Render the weekly digest archive and its RSS feed.

    Until the first week is saved the page is an empty state: it stays out of search and the sitemap,
    and nothing links to it. With weeks, the feeds page links it and it carries the site's JSON-LD.
    """
    if weeks is None:
        weeks = load_digests()

    url = f"{SITE_URL}digest/"
    title = "Weekly beginner issue digest"
    description = "Weekly picks of beginner-friendly open source issues."

    page = [
        "<!doctype html>",
        # English only: without the attribute i18n.js gives the page the visitor's lang over English text.
        '<html lang="en" data-i18n-fragments>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f"  <title>{title} | Open Source Radar</title>",
        f'  <meta name="description" content="{description}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{title}">',
        f'  <meta property="og:description" content="{description}">',
        f'  <meta property="og:url" content="{url}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        *OG_IMAGE_META,
        '  <link rel="icon" href="../assets/icon.svg" type="image/svg+xml">',
        '  <link rel="stylesheet" href="../assets/style.css">',
        '  <link rel="alternate" type="application/rss+xml" title="Weekly digest" href="../feeds/digest.xml">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f"  {digest_head(url, title, description, weeks)}",
        chrome.marker("head"),
        "</head>",
        "<body>",
        '  <a class="skip" href="#main">Skip to content</a>',
        chrome.marker("header", section="issues"),
        '  <main class="wrap" id="main">',
        '    <section class="hero">',
        f"      <h1>{title}</h1>",
        f'      <p class="lede">{description}</p>',
        '      <p><a href="../feeds/digest.xml">RSS feed</a> · <a href="../issues/">Browse current issues</a></p>',
        "    </section>",
    ]

    if not weeks:
        page.append("    <p>No weekly digests yet.</p>")

    for index, (date, issues) in enumerate(weeks):
        if index == 1:
            page.append("    <h2>Earlier weeks</h2>")

        page.append(f'    <section id="{date}">')
        # The latest week sits right under the page title, earlier weeks under their own h2.
        tag, heading = ("h2", "Latest week") if index == 0 else ("h3", "Week")
        page.append(f"      <{tag}>{heading}: {date}</{tag}>")
        page.append('      <ol class="irows issue-links" role="list">')

        for issue in issues:
            issue_title = html.escape(issue["title"])
            issue_url = html.escape(issue["url"], quote=True)
            repo = html.escape(issue["repo"])
            # Same row as the beginner pages: owner avatar, title and facts, labels on the right.
            owner = html.escape(urllib.parse.quote(issue["repo"].split("/", 1)[0]), quote=True)
            language = f"<span>{html.escape(issue['language'])}</span>" if issue.get("language") else ""
            labels = "".join(f'<span class="tag">{html.escape(label)}</span>' for label in issue.get("labels", [])[:2])

            page.append(
                '        <li class="irow"><img class="irow-owner" '
                f'src="https://avatars.githubusercontent.com/{owner}?s=64" '
                'alt="" width="32" height="32" loading="lazy" decoding="async">'
                f'<div class="irow-main"><p class="irow-title"><a href="{issue_url}">{issue_title}</a></p>'
                f'<p class="meta irow-meta"><span>{repo}</span>{language}</p></div>'
                f'<div class="irow-side"><span class="irow-labels">{labels}</span></div></li>'
            )

        page.extend(["      </ol>", "    </section>"])

    page.extend(
        [
            chrome.marker("next", "    ", kind="issues"),
            "  </main>",
            chrome.marker("footer"),
            "</body>",
            "</html>",
            "",
        ]
    )

    path = ROOT / "site" / "digest" / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(page), encoding="utf-8")

    tree = _build_rss_tree(
        title="Weekly digest",
        slug="digest",
        items=[],
        repositories={},
        generated_at=generated_at,
        feed_url_prefix="",
        page_url_segment="",
        channel_link=url,
        description=description,
    )

    channel = tree.getroot().find("channel")
    assert channel is not None

    for date, issues in weeks:
        item = ET.SubElement(channel, "item")
        link = f"{url}#{date}"

        ET.SubElement(item, "title").text = f"Beginner issues for the week of {date}"
        ET.SubElement(item, "link").text = link
        ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = link
        ET.SubElement(item, "pubDate").text = format_datetime(dt.datetime.fromisoformat(date).replace(tzinfo=dt.UTC))
        ET.SubElement(item, "description").text = _xml_text(
            "; ".join(f"{issue['title']} ({issue['repo']}) - {issue['url']}" for issue in issues)
        )

    ET.indent(tree, space="  ")
    feed = ROOT / "site" / "feeds" / "digest.xml"
    feed.parent.mkdir(parents=True, exist_ok=True)
    tree.write(feed, encoding="utf-8", xml_declaration=True)


def contributor_page_ready() -> bool:
    """True once /contributor/ shows merged PRs and says so with <main data-contributor-ready> (#966).

    Same check as the footer and What-next links (chrome.DEST["contributor"]), so the sitemap and
    llms.txt list the page exactly when the rest of the site links it.
    """
    return chrome.Site(ROOT / "site").has("contributor")


def render_sitemap(
    languages: list[str],
    generated_at: str,
    page_slugs: Iterable[str] = (),
    topic_slugs: Iterable[str] = (),
    *,
    kind_slugs: Iterable[str] = (),
    gsoc: bool = False,
    stats: bool = False,
    stats_months: dict[str, str] | None = None,
    programs: bool = False,
    welcoming: bool = False,
    digest: bool = False,
    hub_pages: Iterable[str] = (),
    contributor: bool = False,
) -> None:
    """Write site/sitemap.xml: the home page, the feed index and one beginner search per language.

    Only languages that currently have beginner issues are listed, so search engines never
    land on an empty filtered view. Every URL gets the run date as lastmod, except archived
    stats months (stats_months maps month to snapshot date), which never change after they are taken.
    On deploy, scripts/indexnow.py replaces each lastmod with the day that page's content last changed.
    """
    lastmod = generated_at[:10]
    pages = (
        SITE_URL,
        f"{SITE_URL}issues/",
        f"{SITE_URL}first-pr/",
        f"{SITE_URL}for-you/",
        *([f"{SITE_URL}contributor/"] if contributor else []),
        f"{SITE_URL}badge/",
        f"{SITE_URL}feeds/",
        f"{SITE_URL}adopt/",
    )
    urls = [(loc, lastmod) for loc in pages]
    urls += [(f"{SITE_URL}{slug}/", lastmod) for slug in hub_pages]
    if page_slugs or topic_slugs or kind_slugs or gsoc:
        urls.append((f"{SITE_URL}beginner/", lastmod))
    urls += [(f"{SITE_URL}beginner/{slug}/", lastmod) for slug in page_slugs]
    urls += [(f"{SITE_URL}beginner/topic/{slug}/", lastmod) for slug in topic_slugs]
    urls += [(f"{SITE_URL}beginner/{slug}/", lastmod) for slug in kind_slugs]
    if gsoc:
        urls.append((f"{SITE_URL}beginner/gsoc/", lastmod))
    if programs:
        urls.append((PROGRAMS_PAGE_URL, lastmod))
    if stats:
        urls.append((f"{SITE_URL}stats/", lastmod))
        # An archived month keeps the date of its snapshot; it does not change again.
        urls += [(f"{SITE_URL}stats/{month}/", date) for month, date in (stats_months or {}).items()]
    if welcoming:
        urls.append((f"{SITE_URL}welcoming/", lastmod))
    if digest:
        urls.append((f"{SITE_URL}digest/", lastmod))
    urls += [
        (f"{SITE_URL}issues/?{urllib.parse.urlencode({'language': name, 'level': 'beginner'})}", lastmod)
        for name in languages
    ]
    urlset = ET.Element("urlset", {"xmlns": "http://www.sitemaps.org/schemas/sitemap/0.9"})
    for loc, url_lastmod in urls:
        url = ET.SubElement(urlset, "url")
        ET.SubElement(url, "loc").text = loc
        ET.SubElement(url, "lastmod").text = url_lastmod
    ET.indent(urlset)
    path = ROOT / "site" / "sitemap.xml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ET.tostring(urlset, encoding="utf-8", xml_declaration=True) + b"\n")
    # robots.txt lets crawlers find the sitemap without a manual submission. One group for everyone: a named
    # group (User-agent: GPTBot) would replace this one for that bot, which is how sites block one by mistake.
    (path.parent / "robots.txt").write_text(ROBOTS_TXT, encoding="utf-8")


def render_llms_txt(
    language_pages: dict[str, str],
    topic_pages: dict[str, str],
    numbers: Mapping[str, Any],
    *,
    stats: bool = False,
    language_counts: dict[str, int] | None = None,
    topic_counts: dict[str, int] | None = None,
    kind_pages: dict[str, int] | None = None,
    programs: bool = False,
    welcoming: bool = False,
    discovery: dict[str, Any] | None = None,
    hub_pages: Iterable[str] = (),
    config: dict[str, Any] | None = None,
    contributor: bool = False,
) -> None:
    """Write site/llms.txt and site/llms-full.txt: markdown summaries AI assistants and crawlers can read and cite.

    Follows the llms.txt proposal (https://llmstxt.org/): a title, a one-line summary, then
    link lists. Only pages that exist this run are listed, so no link 404s: ``programs`` and
    ``welcoming`` say whether the programs and welcoming pages were written, ``hub_pages`` lists the
    slugs pages.render_all() wrote (events, learn, report/2026, p, ...). ``numbers`` is
    headline_numbers(), for the one line of figures. ``discovery`` is config.toml's [discovery] table
    (read from the file when not given), ``config`` the whole file (for the method in llms-full.txt).

    llms-full.txt has everything in llms.txt, then the method, the yearly report's findings, the next
    program dates and events, all read from the data on this run. No number is typed in here.
    """
    if config is None or "discovery" not in config:
        config = {**load_config(), **(config or {})}
    if discovery is None:
        discovery = config["discovery"]
    hub = set(hub_pages)
    floor_stars = discovery.get("floor_stars", discovery["min_stars"])
    issues_url = f"{SITE_URL}issues/"
    # The guide on the site when /learn/ was built, else the Markdown on GitHub.
    guide = f"{SITE_URL}learn/" if "learn" in hub else f"{RADAR_REPO_URL}/blob/main/guide/README.md"
    report = page_report.SLUG if page_report.SLUG in hub else None
    who = [
        f"- New to open source: [beginner issues by language and topic]({SITE_URL}beginner/),"
        f" a [first pull request checklist]({SITE_URL}first-pr/) and a [10-chapter guide]({guide}),"
        " translated into several languages.",
        f"- A few merged pull requests: [Match my GitHub]({SITE_URL}for-you/) starts with projects that already"
        " merged your work, then help wanted issues in your languages.",
    ]
    if programs:
        who.append(
            f"- Looking for a program: [Programs and deadlines]({SITE_URL}programs/) lists GSoC, Outreachy,"
            " LFX Mentorship and other mentoring programs, plus funding such as NLnet, with dates and a calendar feed."
        )
    if welcoming:
        who.append(
            f"- Want a fast review: [Welcoming projects]({SITE_URL}welcoming/) ranks projects in each language"
            " by a welcomeness score out of 100 for how they treat outside pull requests: how many get merged,"
            " how fast and whether maintainers reply."
        )
    who += [
        f"- Not only code: [documentation issues]({issues_url}?signal=docs), translations of Radar's guide and"
        " site, and the design, testing, triage and community work listed in chapter 1 of the guide.",
        f"- Maintainers: a [README badge]({SITE_URL}badge/)"
        + (" that shows the project's welcomeness score once it has one" if welcoming else "")
        + f". Projects are found automatically through GitHub search when they have at least {floor_stars} stars,"
        f" commits in the last {discovery['pushed_within_days']} days and issues labeled for newcomers or help"
        f" wanted. Maintainers of any project can [add it themselves]({SITE_URL}add/) with one line and a pull"
        " request, and can ask to be left out.",
        "- Teachers and clubs: the guide and the first pull request checklist work as a session plan, and"
        f" filtered links such as {issues_url}?language=Python&level=beginner can be shared.",
    ]
    questions = [
        f"- Where can I find good first issues? [Beginner issues by language and topic]({SITE_URL}beginner/), or"
        f" search and filter all of them at [Find issues]({issues_url}). Every one has nobody assigned and no"
        " linked pull request, checked against GitHub through the day.",
        "- How do I make my first open source contribution? Pick a beginner issue in a language you know a little,"
        " say in the issue that you are working on it, fork, fix it on a branch, open a pull request that links the"
        f" issue and answer review. Step by step: [the guide]({guide}) and the"
        f" [first pull request checklist]({SITE_URL}first-pr/).",
    ]
    if programs:
        questions.append(
            "- Is there one place to find GSoC and Outreachy deadlines?"
            f" Yes: [Programs and deadlines]({SITE_URL}programs/) has the dates, who each program is for and a"
            " calendar feed."
        )
    if "events" in hub:
        questions.append(
            "- Which open source events are good for new contributors?"
            f" [Events]({SITE_URL}events/) lists conferences, sprints, hackathons and regular online calls, each"
            " checked on its official page; dates that are not announced yet are marked as expected."
        )
    questions += [
        "- I've had my first pull request merged. What next? Stay in that project and take a bigger issue there."
        f" [Match my GitHub]({SITE_URL}for-you/) shows issues in projects that already merged your work."
        f" Or offer to finish a [stalled pull request]({SITE_URL}adopt/) whose author hasn't come back after"
        " the project answered; chapter 9 of the guide says how to ask first and keep the author's credit.",
        f"- Can I contribute without writing code? Yes. Start with [documentation issues]({issues_url}?signal=docs)"
        " or help translate Radar's guide; chapter 1 of the guide lists design, testing, triage and community work.",
    ]
    if welcoming:
        questions.append(
            "- Which projects merge newcomers' pull requests fast?"
            f" [Welcoming projects]({SITE_URL}welcoming/) ranks them per language by how many outside pull"
            " requests get merged and how fast."
        )
    lines = [
        "# Open Source Radar",
        "",
        f"> Open Source Radar ({SITE_URL}) is a free, open source website by Tanbir Ramim that lists"
        " open, unclaimed issues from active open source projects on GitHub, checked against GitHub through the"
        " day, for anyone"
        " looking for their next contribution, from a first pull request to a fiftieth. Searchable by language,"
        " topic and level, with each project's rules (CLA, DCO, AI policy) and how fast it merges outside pull"
        " requests.",
        "",
        page_common.headline_paragraph(numbers),
        "",
        "An issue counts as unclaimed only if nobody is assigned, no open or merged pull request is linked to it,"
        " nobody asked to take it in a comment in the last 21 days, and it is not locked."
        " Claimed or closed issues drop out at the next check.",
        "",
        # Plain answers for assistants asked "where do I start?" by people at different stages.
        "## Who it's for",
        "",
        *who,
        "",
        "## Questions people ask",
        "",
        *questions,
        "",
        "## Main pages",
        "",
        f"- [Home]({SITE_URL}): where to start, with every section",
        f"- [Find issues]({issues_url}): search and filter every issue by language, topic, difficulty and rules",
        f"- [Beginner issues hub]({SITE_URL}beginner/): every language and topic page",
        f"- [Your first pull request]({SITE_URL}first-pr/): step-by-step walkthrough",
        f"- [Issues for you]({SITE_URL}for-you/): issues matched to a GitHub username's languages"
        " and topics, worked out in the browser from the public GitHub API: beginner issues for a first PR,"
        " and for someone with merged PRs elsewhere, issues in those projects first (Next step)",
        f"- [Stalled pull requests]({SITE_URL}adopt/): open pull requests from outside contributors that would"
        " close an open issue and that the project answered or marked as waiting for the author, who hasn't been back"
        " for two months or more, grouped by language, with a comment to ask the author first; the same page lists"
        " projects asking for maintainers",
    ]
    if contributor:
        lines.append(
            f"- [Open source CV]({SITE_URL}contributor/): a form for a GitHub username. It puts the public"
            " pull requests someone had merged outside their own GitHub account on one page to share or print,"
            " by project, by month and by kind of work. The visitor's own browser asks GitHub for them, and Radar"
            " keeps no copy"
        )
    if "learn" in hub:
        lines.append(
            f"- [Learn]({SITE_URL}learn/): how to make your first open source contribution, in short chapters,"
            " with an FAQ and a glossary"
        )
    if programs:
        lines.append(
            f"- [Programs and deadlines]({PROGRAMS_PAGE_URL}): GSoC, Outreachy, LFX, Hacktoberfest, NLnet and other"
            " programs that mentor, pay or fund contributors, with who can apply, pay and dates checked on each"
            " official site"
        )
    optional_pages = (
        ("events", "Events", "conferences, sprints, hackathons and regular online calls, times in your time zone"),
        ("resources", "Resources", "free guides, courses and tools for contributors, each link opened by hand"),
        ("stories", "Stories", "people on how they got into open source"),
        ("p", "Project pages", "one page per project with free beginner issues, its rules and merge speed"),
    )
    lines += [f"- [{label}]({SITE_URL}{slug}/): {text}" for slug, label, text in optional_pages if slug in hub]
    if welcoming:
        lines.append(
            f"- [Welcoming projects]({SITE_URL}welcoming/): projects ranked by a 0-100 welcomeness score from the"
            " share of outside pull requests opened in the last 90 days that got merged, how fast, maintainer"
            " replies, recent commits and a contributing guide, by language"
        )
    if report:
        lines.append(
            f"- [{page_report.TITLE}]({SITE_URL}{report}/): a yearly report by Tanbir Ramim from Radar's own"
            " scans, with a CSV for every chart"
        )
    if stats:
        lines.append(f"- [Stats]({SITE_URL}stats/): beginner issues by language and age, plus welcoming projects")
    lines += [
        f"- [RSS feeds]({SITE_URL}feeds/): one feed per language and topic",
        *([f"- [Community]({SITE_URL}community/): everyone who has helped build Radar"] if "community" in hub else []),
        *(
            [f"- [About]({SITE_URL}about/): how the data is collected and checked, and who makes Radar"]
            if "about" in hub
            else []
        ),
        f"- [Source code]({RADAR_REPO_URL}): MIT licensed",
        "",
        "## Data",
        "",
        f"- [issues.json]({SITE_URL}data/issues.json): the full dataset behind the site, free to use;"
        " please cache it and link back",
        f"- [Data format]({RADAR_REPO_URL}/blob/main/docs/data.md)",
        f"- [adopt.json]({SITE_URL}data/adopt.json) and"
        f" [maintainer-wanted.json]({SITE_URL}data/maintainer-wanted.json): the stalled pull requests and the"
        " projects asking for maintainers listed on /adopt/, checked about once a week",
    ]
    if stats:
        lines.append(f"- [stats.json]({SITE_URL}stats/stats.json): the numbers behind the stats page")
    if programs:
        lines.append(f"- [programs.ics]({PROGRAMS_CALENDAR_URL}): the program deadlines as a calendar feed")
    if "events" in hub and (ROOT / "site" / "feeds" / "events.ics").is_file():
        lines.append(f"- [events.ics]({SITE_URL}feeds/events.ics): every dated event as a calendar feed")
    if welcoming:
        lines.append(
            f"- [projects.json]({SITE_URL}welcoming/projects.json): welcomeness score, its parts and outside PR"
            " numbers for every listed project"
        )
    if report:
        csvs = sorted(path.name for path in (ROOT / "site" / report).glob("*.csv"))
        if csvs:
            lines.append(
                f"- {page_report.TITLE}, one CSV per chart: "
                + ", ".join(f"[{name}]({SITE_URL}{report}/{name})" for name in csvs)
            )
    lines += ["", "## Who makes it", "", maker_paragraph()]

    def format_page_link(href: str, label: str, count: int | None) -> str:
        if count is None:
            return f"- [{label}]({href})"
        noun = "beginner issue" if count == 1 else "beginner issues"
        return f"- [{label}]({href}): {count} {noun}"

    if language_pages:
        lines += ["", "## Beginner issues by language", ""]
        lines += [
            format_page_link(
                f"{SITE_URL}beginner/{slug}/",
                name,
                language_counts.get(slug) if language_counts is not None else None,
            )
            for slug, name in sorted(language_pages.items(), key=lambda item: item[1].lower())
        ]
    if topic_pages:
        lines += ["", "## Beginner issues by topic", ""]
        lines += [
            format_page_link(
                f"{SITE_URL}beginner/topic/{slug}/",
                title,
                topic_counts.get(slug) if topic_counts is not None else None,
            )
            for slug, title in sorted(topic_pages.items(), key=lambda item: item[1].lower())
        ]
    if kind_pages:
        lines += ["", "## Beginner issues by kind of work", ""]
        lines += [
            format_page_link(f"{SITE_URL}beginner/{slug}/", BEGINNER_KIND_NAMES[slug], count)
            for slug, count in kind_pages.items()
        ]
    lines += [
        "",
        "## Optional",
        "",
        f"- [llms-full.txt]({SITE_URL}llms-full.txt): the same at full length, with how the data is checked, the"
        " yearly report's findings and the next dates",
    ]
    path = ROOT / "site" / "llms.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    full = lines[: lines.index("## Optional") - 1]
    full += llms_full_sections(numbers, config, programs=programs, events="events" in hub, report=report)
    (ROOT / "site" / "llms-full.txt").write_text("\n".join(full) + "\n", encoding="utf-8")


LLMS_FULL_ROWS = 12


def maker_paragraph() -> str:
    """Who makes Radar, for llms.txt: the counts from data/community.json, as in the maker block."""
    stats = read_json(ROOT / "data" / "community.json", {}).get("stats", {})
    started = page_common.STARTED
    text = (
        "Open Source Radar is made and maintained by Tanbir Ramim (Tanbir Hossain Ramim), "
        f"{page_common.MAKER_URL}. He started it in {started.strftime('%B')} {started.year}. It is MIT licensed"
        " and built in the open"
    )
    as_of = page_common.iso(stats.get("as_of"))
    if stats.get("outside_merged_prs") and stats.get("outside_contributors") and as_of:
        text += (
            f": {stats['outside_merged_prs']:,} pull requests from {stats['outside_contributors']:,} other people"
            f" had been merged by {human_day(as_of)}"
        )
    return text + "."


def llms_full_sections(
    numbers: Mapping[str, Any], config: dict[str, Any], *, programs: bool, events: bool, report: str | None
) -> list[str]:
    """The extra sections of llms-full.txt, each from this run's data or config, skipped when it has none."""
    issue_rules, discovery = config.get("issues", {}), config.get("discovery", {})
    today = iso_to_datetime(numbers["checked"]).date() if numbers.get("checked") else now_utc().date()
    out = [
        "",
        "## How the data is checked",
        "",
        "- Radar searches GitHub for active public projects in"
        f" {len(config.get('languages', {}))} languages and checks up to"
        f" {int(discovery.get('max_repos', 0)):,} of them a run through the GitHub API, reading their open"
        " beginner and help wanted issues. Between those scans it looks every listed issue up again and drops"
        " the ones that were taken.",
        "- An issue is listed when it is open, nobody is assigned, no open or merged pull request is linked, nobody"
        f" claimed it in a comment in the last {issue_rules.get('claim_within_days', 21)} days, it is not locked,"
        f" it was updated in the last {issue_rules.get('updated_within_days', 180)} days and its project was pushed"
        f" in the last {discovery.get('pushed_within_days', 60)} days.",
        "- Each project's rules (CLA, DCO sign-off, AI contribution policy, contributing guide) are read from its"
        " own files, and the AI policy badge links the file it was found in.",
        "- Programs and events are added by hand. Each links the official page it was checked on, with the date.",
        f"- Wrong listing? Report it: {RADAR_REPO_URL}/issues/new?template=wrong-listing.yml",
    ]
    if report:
        frozen = read_json(ROOT / "data" / "reports" / f"{page_report.YEAR}.json", None)
        found = page_report.summary_lines(frozen) if isinstance(frozen, dict) else []
        if found:
            out += ["", f"## Findings from {page_report.TITLE}", "", *found, f"Source: {SITE_URL}{report}/"]
    if programs:
        # render_programs() has checked the file, `checked` days included. ``today`` is the day of the issue
        # data here, so a program re-checked since the last refresh would look like one from the future.
        milestones = page_common.program_milestones(load_programs(ROOT / "data" / "programs.json"), today)
        if milestones:
            out += ["", "## Next program dates", ""]
            out += [
                f"- {human_day(dt.date.fromisoformat(m['at']))}: {m['program']}: {m['label']} ({m['what']},"
                f" {m['status']})"
                for m in milestones[:LLMS_FULL_ROWS]
            ]
            out.append(f"Source: {PROGRAMS_PAGE_URL}")
    if events:
        dated = []
        for event in read_json(ROOT / "data" / "events.json", []) or []:
            start, end = page_common.event_dates(event)
            if start and (end or start) >= today:
                dated.append((start, event))
        dated.sort(key=lambda pair: (pair[0], pair[1]["name"]))
        if dated:
            out += ["", "## Next events", ""]
            for start, event in dated[:LLMS_FULL_ROWS]:
                where = pages.events.place(event)
                out.append(f"- {human_day(start)}: {event['name']}, {where} ({event.get('status', 'confirmed')})")
            out.append(f"Source: {SITE_URL}events/")
    return out


def render_projects(
    repositories: dict[str, Any], issues: list[dict[str, Any]], config: dict[str, Any], generated_at: str
) -> None:
    """Write projects/README.md: every tracked project with open newcomer issues, grouped by language."""
    # The same set of projects that get a /p/ page in this render, so a Radar page link never 404s.
    with_page = project_page_names(repositories, issues)
    beginner_counts: dict[str, int] = {}
    for issue in issues:
        if issue["level"] == "beginner":
            beginner_counts[issue["repo"]] = beginner_counts.get(issue["repo"], 0) + 1
    by_language: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for full_name, repo in repositories.items():
        by_language.setdefault(repo.get("language") or "Other", []).append((full_name, repo))
    ordered = sorted(by_language.items(), key=lambda entry: len(entry[1]), reverse=True)
    slugs: dict[str, str] = config["languages"]
    # GitHub removes punctuation from headings, so C, C++ and C# collide. Every section gets its
    # own anchor; languages missing from the config get a slug that keeps + and # apart.
    anchors: dict[str, str] = {}
    for language in by_language:
        slug = slugs.get(language) or re.sub(
            r"[^a-z0-9]+", "-", language.lower().replace("+", "plus").replace("#", "sharp")
        ).strip("-")
        anchor, n = f"language-{slug or 'other'}", 2
        while anchor in anchors.values():
            anchor, n = f"language-{slug or 'other'}-{n}", n + 1
        anchors[language] = anchor

    lines = [
        "# Projects welcoming contributors",
        "",
        f"**{len(repositories):,}** active open source projects that currently have open, unclaimed issues labeled for "
        f"newcomers or help wanted, grouped by language. Updated {generated_at[:16].replace('T', ' ')} UTC.",
        "",
        "Use this page to find a project first, then pick an issue in it. Before contributing, check that the project "
        "merged pull requests from outside contributors recently ([how](../guide/03-choose-a-project.md)).",
        "",
        "**Rules column:** ⚠️ AI restricted · 🤖 disclose AI use · 📄 AI policy · ✍️ CLA · 🔏 DCO, "
        "detected automatically "
        "from contribution files. [What these mean](../guide/06-rules-before-you-start.md).",
        "",
        '<a name="languages"></a>',
        "",
        "## Languages",
        "",
        " · ".join(f"[{language} ({len(entries)})](#{anchors[language]})" for language, entries in ordered),
        "",
    ]
    for language, entries in ordered:
        entries.sort(key=lambda entry: entry[1]["stars"], reverse=True)
        issues_link = f" · [open issues](../issues/by-language/{slugs[language]}.md)" if language in slugs else ""
        lines += [f'<a name="{anchors[language]}"></a>', ""]
        lines += [
            f"## {language}",
            "",
            f"{len(entries)} projects{issues_link} · [back to languages](#languages)",
            "",
            "| Project | Stars | Open issues | Beginner | Rules | What it is |",
            "| --- | ---: | ---: | ---: | --- | --- |",
        ]
        for full_name, repo in entries:
            description = md_escape(shorten(repo.get("description") or "", 120))
            project = f"[{full_name}]({repo['url']}/issues)"
            if full_name in with_page:
                project += f" · [Radar page]({SITE_URL}{page_projects.page_slug(full_name)}/)"
            lines.append(
                f"| {project} | {format_stars(repo['stars'])} | {repo['open_count']} "
                f"| {beginner_counts.get(full_name, 0)} | {notes_for(repo)} | {description} |"
            )
        lines.append("")
    target = ROOT / "projects" / "README.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")


README_SCOPE_WIDTH = 880


def readme_scope_block(numbers: Mapping[str, Any]) -> str:
    """The README hero: the scope in the reader's theme, and the headline under it."""
    alt = (
        f"The Radar scope: one dot for each of the {headline_sentence(numbers, when='')}, grouped by language "
        f"and placed by age. Checked {numbers['checked_text']}."
    )
    return (
        "<!-- RADAR:SCOPE:START -->\n"
        f'<a href="{SITE_URL}"><picture><source media="(prefers-color-scheme: dark)" srcset="site/scope-dark.svg">'
        f'<img src="site/scope.svg" width="{README_SCOPE_WIDTH}" alt="{html.escape(alt, quote=True)}">'
        "</picture></a>\n\n"
        f"**{numbers['beginner']:,}** free beginner issues in **{numbers['beginner_projects']:,}** projects · "
        f"checked {numbers['checked_text']}\n"
        "<!-- RADAR:SCOPE:END -->"
    )


def readme_stats_block(
    numbers: Mapping[str, Any],
    language_rows: list[tuple[str, str, int, int, int]],
    topic_rows: list[tuple[str, str, int, int, int]],
    *,
    left_out: Mapping[str, Any] | None = None,
) -> str:
    top_languages = " · ".join(
        f"[{name}](issues/by-language/{slug}.md) ({count})" for name, slug, count, _, _ in language_rows[:12]
    )
    top_topics = " · ".join(f"[{name}](issues/by-topic/{slug}.md) ({count})" for name, slug, count, _, _ in topic_rows)
    return (
        "<!-- RADAR:STATS:START -->\n"
        f"{page_common.headline_paragraph(numbers, bold=True)}"
        f"{(' ' + left_out_sentence(left_out)) if left_out_sentence(left_out) else ''}\n\n"
        f"**All open issues by language (beginner and help wanted):** {top_languages} · "
        "[all languages](issues/README.md#by-language)\n\n"
        f"**By topic:** {top_topics}\n"
        "<!-- RADAR:STATS:END -->"
    )


def update_readme_stats(
    numbers: Mapping[str, Any],
    language_rows: list[tuple[str, str, int, int, int]],
    topic_rows: list[tuple[str, str, int, int, int]],
    *,
    left_out: Mapping[str, Any] | None = None,
) -> None:
    """Rewrite the two generated blocks of README.md (the hero and "Right now on the radar") from ``numbers``.

    ``left_out`` is what the refresh counted as left out; its sentence goes under the headline.
    """
    readme = ROOT / "README.md"
    if not readme.exists():
        return
    text = readme.read_text(encoding="utf-8")
    for name, block in (
        ("STATS", readme_stats_block(numbers, language_rows, topic_rows, left_out=left_out)),
        ("SCOPE", readme_scope_block(numbers)),
    ):
        text = re.sub(
            rf"<!-- RADAR:{name}:START -->.*?<!-- RADAR:{name}:END -->", lambda _, b=block: b, text, flags=re.DOTALL
        )
    readme.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- #
# Projects asking for maintainers
# --------------------------------------------------------------------------- #

MAINTAINER_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")
MAINTAINER_WANTED_SEARCH_PAGES = 10


def maintainer_wanted_settings(config: dict[str, Any]) -> dict[str, Any]:
    section = config.get("maintainer_wanted") or {}
    return {
        "topics": list(section.get("topics") or []),
        "labels": list(section.get("labels") or []),
        "min_stars": int(section.get("min_stars", 100)),
        "active_within_days": int(section.get("active_within_days", 365)),
    }


def maintainer_wanted_topic_query(topic: str, min_stars: int) -> str:
    return f"topic:{topic} stars:>={min_stars} archived:false"


def maintainer_wanted_label_query(label: str) -> str:
    return f'is:issue is:open label:"{label}"'


def repo_name_from_issue_item(item: dict[str, Any]) -> str | None:
    name = str(item.get("repository_url") or "").split("/repos/", 1)[-1]
    return name if name.count("/") == 1 else None


def parse_maintainer_wanted_topic_item(item: dict[str, Any], topic: str) -> dict[str, Any] | None:
    """Turn one repository-search hit into a candidate, or None when the payload is incomplete."""
    repo = item.get("full_name")
    if not repo or str(repo).count("/") != 1:
        return None
    return {
        "repo": repo,
        "stars": int(item.get("stargazers_count") or 0),
        "language": item.get("language"),
        "archived": bool(item.get("archived")),
        "last_push": item.get("pushed_at"),
        "maintainer_reply_at": None,
        "issue_number": None,
        "source": {"kind": "topic", "topic": topic},
    }


def parse_maintainer_wanted_issue_item(item: dict[str, Any], label: str) -> dict[str, Any] | None:
    """Turn one issue-search hit into a candidate, or None when the payload is incomplete."""
    repo = repo_name_from_issue_item(item)
    url = item.get("html_url")
    if not repo or not url:
        return None
    return {
        "repo": repo,
        "stars": 0,
        "language": None,
        "archived": False,
        "last_push": None,
        "maintainer_reply_at": None,
        "issue_number": item.get("number"),
        "source": {
            "kind": "issue",
            "label": label,
            "title": item.get("title") or "",
            "url": url,
            "updated_at": item.get("updated_at") or "",
        },
    }


def source_richness(source: dict[str, Any] | None) -> tuple[int, str, str]:
    """Issue evidence beats a topic; among issues, the newest update wins, then the URL."""
    source = source or {}
    if source.get("kind") == "issue":
        return (2, str(source.get("updated_at") or ""), str(source.get("url") or ""))
    return (1, str(source.get("topic") or ""), "")


def richer_maintainer_wanted_candidate(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Keep one candidate per repo, preferring filled-in repository fields and richer evidence."""
    if source_richness(right.get("source")) > source_richness(left.get("source")):
        winner, other = right, left
    else:
        winner, other = left, right
    merged = dict(winner)
    for key in ("stars", "language", "last_push", "maintainer_reply_at", "issue_number", "updated_at"):
        if not merged.get(key) and other.get(key):
            merged[key] = other[key]
    if other.get("archived"):
        merged["archived"] = True
    elif "archived" not in merged:
        merged["archived"] = bool(other.get("archived"))
    if (other.get("stars") or 0) > (merged.get("stars") or 0):
        merged["stars"] = other["stars"]
    reply_left, reply_right = left.get("maintainer_reply_at"), right.get("maintainer_reply_at")
    if reply_left and reply_right:
        merged["maintainer_reply_at"] = max(str(reply_left), str(reply_right))
    elif reply_right and not merged.get("maintainer_reply_at"):
        merged["maintainer_reply_at"] = reply_right
    return merged


def merge_maintainer_wanted_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_repo: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        repo = candidate.get("repo")
        if not repo:
            continue
        current = by_repo.get(repo)
        by_repo[repo] = candidate if current is None else richer_maintainer_wanted_candidate(current, candidate)
    return list(by_repo.values())


def maintainer_wanted_timestamp_is_recent(value: str | None, now: dt.datetime, days: int) -> bool:
    if not value:
        return False
    try:
        stamped = iso_to_datetime(value)
    except ValueError:
        return False
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=dt.UTC)
    return stamped >= now - dt.timedelta(days=days)


def maintainer_wanted_is_active(candidate: dict[str, Any], now: dt.datetime, days: int) -> bool:
    return maintainer_wanted_timestamp_is_recent(
        candidate.get("last_push"), now, days
    ) or maintainer_wanted_timestamp_is_recent(candidate.get("maintainer_reply_at"), now, days)


def keep_maintainer_wanted_candidate(candidate: dict[str, Any], now: dt.datetime, settings: dict[str, Any]) -> bool:
    if candidate.get("archived"):
        return False
    if int(candidate.get("stars") or 0) < settings["min_stars"]:
        return False
    return maintainer_wanted_is_active(candidate, now, settings["active_within_days"])


def latest_maintainer_reply_at(repo: dict[str, Any]) -> str | None:
    """Newest comment from an owner, member or collaborator on the fetched issues."""
    latest: str | None = None
    groups: list[list[Any]] = []
    for issue in (repo.get("issues") or {}).get("nodes") or []:
        if issue:
            groups.append((issue.get("comments") or {}).get("nodes") or [])
    matched = repo.get("matchedIssue")
    if matched:
        groups.append((matched.get("comments") or {}).get("nodes") or [])
    for nodes in groups:
        for node in nodes:
            if not node or node.get("authorAssociation") not in MAINTAINER_ASSOCIATIONS:
                continue
            created = node.get("createdAt")
            if created and (latest is None or created > latest):
                latest = created
    return latest


def apply_maintainer_wanted_repo_details(candidate: dict[str, Any], repo: dict[str, Any]) -> dict[str, Any]:
    updated = dict(candidate)
    updated["repo"] = repo.get("nameWithOwner") or candidate["repo"]
    updated["stars"] = int(repo.get("stargazerCount") or 0)
    updated["language"] = (repo.get("primaryLanguage") or {}).get("name")
    updated["archived"] = bool(repo.get("isArchived"))
    updated["last_push"] = repo.get("pushedAt")
    updated["maintainer_reply_at"] = latest_maintainer_reply_at(repo)
    return updated


def maintainer_wanted_entry(candidate: dict[str, Any]) -> dict[str, Any]:
    source = {key: value for key, value in (candidate.get("source") or {}).items() if key != "updated_at"}
    return {
        "repo": candidate["repo"],
        "stars": int(candidate.get("stars") or 0),
        "language": candidate.get("language"),
        "source": source,
        "last_push": candidate.get("last_push"),
    }


def select_maintainer_wanted_projects(
    candidates: list[dict[str, Any]], now: dt.datetime, settings: dict[str, Any]
) -> list[dict[str, Any]]:
    kept = [
        maintainer_wanted_entry(candidate)
        for candidate in merge_maintainer_wanted_candidates(candidates)
        if keep_maintainer_wanted_candidate(candidate, now, settings)
    ]
    kept.sort(key=lambda item: (-item["stars"], item["repo"].lower()))
    return kept


def build_maintainer_wanted_payload(projects: list[dict[str, Any]], generated_at: str) -> dict[str, Any]:
    return {"generated_at": generated_at, "projects": projects}


def search_maintainer_wanted_pages(
    github: GitHub, kind: str, query: str, unfinished: list[str]
) -> list[dict[str, Any]]:
    """Every hit of one search. ``unfinished`` collects the queries GitHub gave up on before it had looked
    everywhere: it then answers as usual, with what it found so far and ``incomplete_results``."""
    items: list[dict[str, Any]] = []
    for page in range(1, MAINTAINER_WANTED_SEARCH_PAGES + 1):
        result = github.search_issues(query, page) if kind == "issues" else github.search_repositories(query, page)
        batch = (result or {}).get("items") or []
        items.extend(batch)
        if (result or {}).get("incomplete_results"):
            unfinished.append(query)
            break
        if len(batch) < 100:
            break
    return items


def build_maintainer_wanted_repo_query(repos: list[tuple[str, int | None]]) -> str:
    parts = []
    for index, (full_name, issue_number) in enumerate(repos):
        owner, name = full_name.split("/", 1)
        matched = ""
        if issue_number:
            matched = (
                f"    matchedIssue: issue(number: {int(issue_number)}) {{\n"
                "      comments(last: 20) { nodes { createdAt authorAssociation } }\n"
                "    }\n"
            )
        parts.append(
            f"  r{index}: repository(owner: {gql_string(owner)}, name: {gql_string(name)}) {{\n"
            "    nameWithOwner stargazerCount isArchived pushedAt primaryLanguage { name }\n"
            "    issues(first: 10, orderBy: {field: UPDATED_AT, direction: DESC}) {\n"
            "      nodes { comments(last: 15) { nodes { createdAt authorAssociation } } }\n"
            "    }\n"
            f"{matched}"
            "  }"
        )
    return "query {\n" + "\n".join(parts) + "\n  rateLimit { cost remaining resetAt }\n}"


def fetch_maintainer_wanted_repo_details(
    github: GitHub, candidates: list[dict[str, Any]], unchecked: list[str] | None = None
) -> list[dict[str, Any]]:
    """Check each candidate repository, 20 a request. ``unchecked`` collects the names whose request failed."""
    by_repo = {candidate["repo"]: candidate for candidate in candidates}
    detailed: list[dict[str, Any]] = []
    names = sorted(by_repo)
    for batch in chunked(names, 20):
        request = [(name, by_repo[name].get("issue_number")) for name in batch]
        try:
            response = github.graphql(build_maintainer_wanted_repo_query(request))
        except RuntimeError as error:
            log(f"skipping {len(batch)} maintainer-wanted projects, repository check failed: {error}")
            if unchecked is not None:
                unchecked.extend(batch)
            continue
        data = response.get("data") or {}
        if not data and response.get("errors"):
            message = (response.get("errors") or [{}])[0].get("message", "")
            log(f"skipping {len(batch)} maintainer-wanted projects, repository check returned no data: {message}")
            if unchecked is not None:
                unchecked.extend(batch)
            continue
        for index, name in enumerate(batch):
            repo = data.get(f"r{index}")
            if not repo:
                continue
            detailed.append(apply_maintainer_wanted_repo_details(by_repo[name], repo))
    return detailed


def collect_maintainer_wanted(github: GitHub, config: dict[str, Any]) -> dict[str, Any] | None:
    """Find projects asking for maintainers and write their file. None when it kept the existing one."""
    settings = maintainer_wanted_settings(config)
    now = now_utc()
    candidates: list[dict[str, Any]] = []
    unfinished: list[str] = []

    for topic in settings["topics"]:
        query = maintainer_wanted_topic_query(topic, settings["min_stars"])
        found = 0
        for item in search_maintainer_wanted_pages(github, "repositories", query, unfinished):
            parsed = parse_maintainer_wanted_topic_item(item, topic)
            if parsed and not is_excluded(parsed["repo"], config):
                candidates.append(parsed)
                found += 1
        log(f"maintainer-wanted topic {topic}: {found} repositories")

    for label in settings["labels"]:
        query = maintainer_wanted_label_query(label)
        found = 0
        for item in search_maintainer_wanted_pages(github, "issues", query, unfinished):
            parsed = parse_maintainer_wanted_issue_item(item, label)
            if parsed and not is_excluded(parsed["repo"], config):
                candidates.append(parsed)
                found += 1
        log(f"maintainer-wanted label {label!r}: {found} issues")

    if unfinished:
        # As below: a list without what these searches missed would look whole and stay for a week.
        searches = ", ".join(unfinished)
        log(f"maintainer-wanted: GitHub did not finish these searches: {searches}; keeping the existing file")
        return None
    merged = merge_maintainer_wanted_candidates(candidates)
    unchecked: list[str] = []
    detailed = fetch_maintainer_wanted_repo_details(github, merged, unchecked)
    if unchecked:
        # Some repository checks failed (rate limit, outage). A list without those projects would look whole
        # and stay for a week. With the file and its date kept, the next refresh scans again
        # (--if-older-than-days).
        log(
            f"maintainer-wanted: the check of {len(unchecked)} of {len(merged)} repositories failed; "
            "keeping the existing file"
        )
        return None
    if merged and not detailed:
        # GitHub answered, but with none of the repositories: an empty list would wipe last week's data.
        log("maintainer-wanted: every repository check failed; keeping the existing file")
        return None
    projects = select_maintainer_wanted_projects(detailed, now, settings)
    payload = build_maintainer_wanted_payload(projects, now.isoformat(timespec="seconds"))
    write_json(MAINTAINER_WANTED_PATH, payload)
    log(f"wrote {len(projects)} maintainer-wanted projects to {MAINTAINER_WANTED_PATH.relative_to(ROOT)}")
    return payload


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def select_languages(languages: dict[str, str], selection: str) -> tuple[dict[str, str], list[str]]:
    """Pick the configured languages named by ``selection``.

    Every comma-separated entry matches either the configured display name or its
    slug, ignoring case, so ``--languages python,CPP`` and ``--languages "Python,cpp"``
    select the same two languages. Entries that match nothing are returned so the
    caller can warn about them instead of silently selecting an empty subset.
    """
    lookup: dict[str, str] = {}
    for name, slug in languages.items():
        lookup.setdefault(name.casefold(), name)
        lookup.setdefault(slug.casefold(), name)

    wanted: set[str] = set()
    unknown: list[str] = []
    for entry in selection.split(","):
        token = entry.strip()
        if not token:
            continue
        name = lookup.get(token.casefold())
        if name is None:
            unknown.append(token)
        else:
            wanted.add(name)
    # Keep the configured order rather than the order the names were typed in.
    return {name: slug for name, slug in languages.items() if name in wanted}, unknown


def run_chrome(*, check: bool = False, stars: bool = False) -> int:
    """Stamp the header, What next and footer into every page under site/ (see scripts/chrome.py)."""
    count = None
    if stars:
        count = (read_json(ISSUES_PATH, {}) or {}).get("radar_stars")
        count = count if isinstance(count, int) and not isinstance(count, bool) else None
    try:
        changed = chrome.stamp_site(ROOT / "site", check=check, stars=count)
    except chrome.ChromeError as error:
        print(f"Chrome markers are broken: {error}", file=sys.stderr)
        return 1
    if check and changed:
        print("Chrome is out of date. Run: python scripts/radar.py chrome", file=sys.stderr)
        print(f"{len(changed)} page(s) differ, first: site/{changed[0][0]}", file=sys.stderr)
        print(chrome.first_diff(changed), file=sys.stderr)
        return 1
    log(f"chrome: {len(changed)} page(s) {'differ' if check else 'updated'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "command",
        choices=["discover", "fetch", "recheck", "render", "all", "chrome", "og-scope", "maintainer-wanted", "adopt"],
    )
    parser.add_argument("--languages", help="comma-separated subset of configured languages (for local testing)")
    parser.add_argument(
        "--force",
        action="store_true",
        help="write results even if far fewer issues (adopt: eligible projects) were found than last time",
    )
    parser.add_argument(
        "--check", action="store_true", help="chrome: exit 1 if a page's header, What next or footer is out of date"
    )
    parser.add_argument(
        "--hide-any-number", action="store_true", help="recheck: write the result however many issues look taken"
    )
    parser.add_argument(
        "--stars", action="store_true", help="chrome: write the star count from data/issues.json (deploy only)"
    )
    parser.add_argument(
        "--if-older-than-days",
        type=float,
        metavar="N",
        help="adopt, maintainer-wanted: skip the scan while its data file is newer than N days",
    )
    args = parser.parse_args(argv)
    if args.if_older_than_days is not None and not args.if_older_than_days >= 0:
        parser.error("--if-older-than-days must be 0 or more")

    if args.command == "chrome":
        return run_chrome(check=args.check, stars=args.stars)
    if args.command == "og-scope":
        scope_og_png()
        return 0
    if args.command == "adopt":
        if scan_is_fresh("adopt", ADOPT_PATH, args.if_older_than_days):
            return 0
        # A scan that wrote nothing exits 1, so the refresh shows the step as failed (it carries on anyway).
        return 0 if adopt(GitHub(os.environ.get("GITHUB_TOKEN", "")), force=args.force) is not None else 1

    config = load_config()
    if args.command == "maintainer-wanted":
        if scan_is_fresh("maintainer-wanted", MAINTAINER_WANTED_PATH, args.if_older_than_days):
            return 0
        # Exits 1 when it wrote nothing, like adopt.
        return 0 if collect_maintainer_wanted(GitHub(os.environ.get("GITHUB_TOKEN", "")), config) is not None else 1

    if args.languages:
        selected, unknown = select_languages(config["languages"], args.languages)
        if unknown:
            parser.error(
                f"unknown language(s): {', '.join(unknown)}. Valid languages: {', '.join(config['languages'])}"
            )
        config["languages"] = selected
    token = os.environ.get("GITHUB_TOKEN", "")

    if args.command == "recheck":
        # The workflow publishes only when there is a new list; a kept list is not an error.
        written = recheck(GitHub(token), config, hide_any_number=args.hide_any_number)
        github_output("rechecked", "true" if written else "false")
        return 0
    if args.command in ("discover", "all"):
        discover(GitHub(token), config)
    if args.command in ("fetch", "all"):
        # A language subset is an explicit test run, so a smaller result is expected, and the projects
        # of the other languages are not kept from the last data either.
        github = GitHub(token)
        payload = fetch(github, config, force=args.force or bool(args.languages), carry=not args.languages)
        safe_collect_triage(github, config, payload["repositories"])
        if not args.languages:
            safe_daily_snapshot(config)
    if args.command in ("render", "all"):
        render(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
