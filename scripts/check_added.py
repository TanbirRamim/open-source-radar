#!/usr/bin/env python3
"""Answer a pull request that changes added-projects.txt: what each new project still needs.

    python scripts/check_added.py --merge COMMIT --author octocat
    python scripts/check_added.py --before old.txt --file new.txt

Compares the list on main with the one of the pull request and looks at the lines it adds or takes away. With
``--merge`` both come out of git: the merge commit GitHub makes for a pull request, and its first parent. The
answer is who asks, what the project is and what it still needs, as Markdown: appended to the file named by
GITHUB_STEP_SUMMARY, or printed. It uses the same functions as a full refresh, so "3 issues are free" means the
three the next refresh would take.

Exits 1 when the pull request can't be merged as it is: a line is not owner/repo, is in the list already, names
no public project or one that Radar leaves out, more than MAX_GONE projects go at once, or anything but the lines
of the list changed. Also when a project is taken away and GitHub doesn't show that the author belongs to it:
then the author says how, and whoever merges decides. What a project still needs can be put right later, and a
GitHub that does not answer is not the owner's fault.

Needs GITHUB_TOKEN with public read access, and nothing else: it runs on pull requests from strangers.
Titles, labels, descriptions, file names and lines are theirs, so they are escaped and never printed as they are.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import os
import re
import subprocess
import sys
import unicodedata
import urllib.parse
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import added
import radar

PAGE = f"{radar.SITE_URL}add/"
# A pull request with more new projects than this gets the others checked by format only. One asks GitHub for
# about four points, and up to MERGE_PAGES more for an author it doesn't show as a member. The token of a workflow
# has 1,000 an hour for everything this repository runs.
LOOK_UP = 25
TITLES = 10
# More projects than this leave in a pull request of their own each, or not at all.
MAX_GONE = 3
# Other files named one by one.
MAX_FILES = 50
# An account younger than this is called new. pr-doorman draws the line there too, but it doesn't run for these.
NEW_ACCOUNT_DAYS = 14
# Merging takes write access, so it shows who belongs to a project: the merges of the last year, newest first.
MERGE_DAYS = 365
MERGE_PAGES = 3


class Impatient(radar.GitHub):
    """The pipeline's client without the waiting: a check that sleeps until a rate limit resets helps nobody."""

    @staticmethod
    def _rate_limit_wait(error: Any, detail: str = "") -> float | None:
        return None


def clean(text: str) -> str:
    """Text from outside without control and formatting characters: some of them turn the reading direction
    around or hide what follows."""
    return "".join(" " if unicodedata.category(letter)[0] == "C" else letter for letter in text)


def code(text: str, limit: int = 100) -> str:
    """Text from outside as a code span that it can't break out of."""
    return "`" + (radar.shorten(clean(text).replace("`", " "), limit) or " ") + "`"


def plain(text: str) -> str:
    return radar.md_escape(clean(text))


def annotation(kind: str, line: int, message: str) -> str:
    """A workflow command that shows a message next to a line of the file. ``message`` has no text from
    outside in it but names that passed added.valid_name()."""
    safe = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{kind} file={added.FILE_NAME},line={line}::{safe}"


def comment_order(listing: added.Listing) -> list[tuple[str, bool]]:
    """The comment lines in their order, each with whether a project stands above it."""
    first = min((number for number, _ in listing.projects), default=None)
    return [(text, first is not None and number > first) for number, text in listing.comments]


def changes(before: added.Listing, after: added.Listing) -> dict[str, Any]:
    """What a pull request did to the list. What was wrong before is not its author's to fix."""
    old = {name.lower() for name in before.names}
    now = {name.lower() for name in after.names}
    old_wrong = collections.Counter(text for _, text in before.wrong)
    wrong = []
    for number, text in after.wrong:
        if old_wrong[text]:
            old_wrong[text] -= 1
        else:
            wrong.append((number, text))
    old_twice = collections.Counter(name.lower() for _, name, _ in before.twice)
    twice = []
    for number, name, first in after.twice:
        if old_twice[name.lower()]:
            old_twice[name.lower()] -= 1
        else:
            twice.append((number, name, first))
    old_comments = collections.Counter(text for _, text in before.comments)
    new_comments = []
    for number, text in after.comments:
        if old_comments[text]:
            old_comments[text] -= 1
        else:
            new_comments.append((number, text))
    gone_comments = list(old_comments.elements())
    moved = not new_comments and not gone_comments and comment_order(before) != comment_order(after)
    return {
        "comments": new_comments,
        "comments_gone": gone_comments,
        "comments_moved": [text for _, text in before.comments] if moved else [],
        "new": [(number, name) for number, name in after.projects if name.lower() not in old],
        "gone": [name for name in before.names if name.lower() not in now],
        "wrong": wrong,
        "twice": twice,
    }


def free_issues(
    github: radar.GitHub, name: str, config: dict[str, Any], now: dt.datetime
) -> tuple[list[dict[str, Any]], dict[str, int]] | None:
    """The issues of a project a refresh would list now, and why its other labeled ones would stay off:
    the core scan and the thread pass of radar.fetch() for one project. None when GitHub gave no answer."""
    settings = config["issues"]
    updated_since = now - dt.timedelta(days=settings["updated_within_days"])
    claimed_since = now - dt.timedelta(days=settings.get("claim_within_days", 21))
    data, incomplete = radar.fetch_repo_batch(github, [name], settings["labels"], settings["per_repo"], 0)
    repo = data.get("r0")
    if not repo:
        return None
    reasons: collections.Counter[str] = collections.Counter()
    for issue in (repo.get("issues") or {}).get("nodes") or []:
        if not issue:
            continue
        labels = [label["name"] for label in issue["labels"]["nodes"]]
        reason = radar.why_unavailable(issue, updated_since, claimed_since)
        if not reason and (
            radar.not_a_task(issue["title"], labels, (issue.get("comments") or {}).get("totalCount") or 0)
            or radar.is_excluded_issue(name, issue["number"], config)
        ):
            reason = "task"
        if reason:
            reasons[reason] += 1
    found = [
        pair
        for pair in radar.available_issues(repo, incomplete.get(0, set()), updated_since, claimed_since)
        if not radar.is_excluded_issue(name, pair[0]["number"], config)
    ]
    candidates = {name: found} if found else {}
    reasons.update(radar.read_threads(github, candidates, updated_since, claimed_since)["left_out"])
    return [item for _, item in candidates.get(name, [])], dict(reasons)


class People:
    """Who opened the pull request, and how they stand to a project. Nothing but public facts, and GitHub doesn't
    have all of them: a membership in an organization is private unless its member makes it public."""

    def __init__(self, github: radar.GitHub, author: str, now: dt.datetime) -> None:
        self.github = github
        self.author = author if re.fullmatch(r"[A-Za-z0-9-]{1,39}(?:\[bot\])?", author) else ""
        self.now = now
        self.orgs: list[Any] | None = None
        self.orgs_asked = False

    def _ask(self, path: str, **query: Any) -> Any:
        try:
            return self.github._request(
                "GET", f"{radar.API}/{path}{'?' if query else ''}{urllib.parse.urlencode(query)}"
            )
        except RuntimeError:
            return None

    def _list(self, path: str, **query: Any) -> list[Any] | None:
        answer = self._ask(path, **query)
        return [item for item in answer if isinstance(item, dict)] if isinstance(answer, list) else None

    def account(self) -> list[str]:
        """Who asks and how old the account is, as a line of Markdown. Nothing for a run without an author."""
        if not self.author:
            return []
        answer = self._ask(f"users/{urllib.parse.quote(self.author)}")
        joined = added.day(answer.get("created_at")) if isinstance(answer, dict) else None
        if joined is None:
            return [f"Opened by {self.author}. GitHub didn't say how old the account is.", ""]
        if (self.now.date() - joined).days < NEW_ACCOUNT_DAYS:
            return [f"Opened by {self.author}. **The account is new: from {added.words(joined)}.**", ""]
        return [f"Opened by {self.author}, whose account is from {added.words(joined)}.", ""]

    def _merges(self, full_name: str) -> bool | None:
        """Whether the author merged somebody else's pull request in the project in the last MERGE_DAYS. Whoever
        keeps a membership private is only a "contributor" for GitHub, but this is public. None: no answer."""
        owner, name = full_name.split("/", 1)
        author = self.author.lower()
        since = (self.now - dt.timedelta(days=MERGE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        after = ""
        for _ in range(MERGE_PAGES):
            query = (
                f"query {{ repository(owner: {radar.gql_string(owner)}, name: {radar.gql_string(name)}) {{\n"
                "  pullRequests(states: MERGED, orderBy: {field: UPDATED_AT, direction: DESC}, first: 100"
                f"{after}) {{\n"
                "    nodes { mergedAt updatedAt author { login } mergedBy { login } }\n"
                "    pageInfo { hasNextPage endCursor }\n  } } }"
            )
            try:
                answer = self.github.graphql(query)
            except RuntimeError:
                return None
            pulls = (((answer or {}).get("data") or {}).get("repository") or {}).get("pullRequests")
            if not pulls:
                return None
            nodes = [node for node in pulls.get("nodes") or [] if node]
            for node in nodes:
                merger = str((node.get("mergedBy") or {}).get("login")).lower()
                writer = str((node.get("author") or {}).get("login")).lower()
                if merger == author != writer and str(node.get("mergedAt")) >= since:
                    return True
            page = pulls.get("pageInfo") or {}
            # Nothing is merged after its last update, so what follows is older.
            if not page.get("hasNextPage") or not nodes or str(nodes[-1].get("updatedAt")) < since:
                break
            after = f", after: {radar.gql_string(str(page.get('endCursor')))}"
        return False

    def belongs(self, full_name: str) -> tuple[bool | None, str]:
        """Whether GitHub shows that the author belongs to the project, and the words for it. None when it gave no
        answer. A merged pull request of one's own is not enough: anybody can have one. The words are Markdown, and
        empty for a run by hand without an author."""
        author, owner = self.author, full_name.split("/")[0]
        if not author:
            return False, ""
        if owner.lower() == author.lower():
            return True, f"{author} owns this project."
        if not self.orgs_asked:
            self.orgs_asked = True
            self.orgs = self._list(f"users/{urllib.parse.quote(author)}/orgs", per_page=100)
        if owner.lower() in {str(org.get("login")).lower() for org in self.orgs or []}:
            return True, f"{author} is a member of {owner}."
        # GitHub says of everything somebody opened in a project how they stand to it.
        opened = self._list(f"repos/{full_name}/issues", creator=author, state="all", per_page=1)
        standing = str(opened[0].get("author_association")) if opened else ""
        if standing in ("OWNER", "MEMBER", "COLLABORATOR"):
            return True, f"{author} belongs to this project: GitHub says {standing.lower()}."
        merges = self._merges(full_name)
        if merges:
            return True, f"{author} belongs to this project: {author} merged pull requests of others in the last year."
        if self.orgs is None or opened is None or merges is None:
            return None, f"**GitHub didn't say whether {author} belongs to this project.**"
        commits = self._list(f"repos/{full_name}/commits", author=author, per_page=100)
        shown = f"**GitHub doesn't show that {author} belongs to this project.**"
        if commits is None:
            return False, shown
        count = len(commits)
        many = "no commits" if not count else "1 commit" if count == 1 else f"{count} commits"
        return False, f"{shown} It shows {many}{' or more' if count == 100 else ''} by {author}."


def ways_out(belongs: bool | None, repo: dict[str, Any]) -> str:
    """What somebody does who adds a project and isn't shown as part of it. It stops nothing."""
    if belongs is None:
        return "If you don't belong to it, ask its owner first."
    login = repo["nameWithOwner"].split("/")[0]
    public = ""
    if (repo.get("owner") or {}).get("__typename") == "Organization":
        public = f"[make your membership in {login} public](https://github.com/orgs/{login}/people) or "
    return f"If you belong to it, {public}have somebody add it whom GitHub shows. If you don't, ask its owner first."


def count_words(count: int) -> str:
    return "1 issue" if count == 1 else f"{count} issues"


def facts(repo: dict[str, Any]) -> list[str]:
    """What the project is, for whoever decides: stars, age and its own description."""
    stars = repo.get("stargazerCount") or 0
    lines = [f"- {stars} {'star' if stars == 1 else 'stars'}"]
    owner = repo.get("owner") or {}
    made, joined = added.day(repo.get("createdAt")), added.day(owner.get("createdAt"))
    if made:
        since = f", by an account from {added.words(joined)}" if joined else ""
        lines.append(f"- Created on {added.words(made)}{since}")
    description = repo.get("description") or ""
    return [*lines, f"- Its description: {code(description, 300)}" if description.strip() else "- No description"]


def link(key: str) -> str:
    """The link that goes on behind a sentence, in Markdown, or nothing."""
    text, address = radar.listing_links().get(key) or ("", "")
    return f" [{radar.md_escape(text)}]({address})" if address else ""


def project_report(
    github: radar.GitHub, repo: dict[str, Any], config: dict[str, Any], now: dt.datetime, people: People
) -> list[str]:
    """The section about one new project that exists: who asks first, then what it is, then what it needs."""
    name = repo["nameWithOwner"]
    answers = radar.judge_added(repo, config, now.date())
    missing = [
        added.sentence(key, met, {key: plain(value) for key, value in values.items()}) + link(key)
        for key, met, values in answers
        if not met
    ]
    issues: list[dict[str, Any]] = []
    looked = None
    if repo.get("hasIssuesEnabled") is not False and not repo.get("isArchived"):
        looked = free_issues(github, name, config, now)
        if looked is None:
            missing.append("GitHub didn't answer when this check asked for its issues. The next refresh asks again.")
        else:
            issues, reasons = looked
            if not issues and reasons:
                days = config["issues"]["updated_within_days"]
                missing.append(added.sentence("free", False, {"reasons": added.reason_words(reasons, days)}))
            elif not issues:
                missing.append(added.sentence("labels", False, {}))
    belongs, note = people.belongs(name)
    lines = [f"### [{name}](https://github.com/{name})", ""]
    if note:
        lines += [note if belongs else f"{note} {ways_out(belongs, repo)}", ""]
    lines += [*facts(repo), ""]
    if missing:
        lines += [
            "**Not ready yet.** None of this stops the pull request. Radar looks again on every full refresh, so the "
            "project shows up once it is put right.",
            "",
            *(f"- {text}" for text in missing),
        ]
    elif belongs or not note:
        lines.append("**Ready.** The next full refresh after the merge lists it.")
    else:
        lines.append("The project itself has everything it needs.")
    if ("license_unknown", True, {}) in answers:
        lines += ["", added.sentence("license_unknown", True, {})]
    if issues:
        these = f"{count_words(len(issues))} {'is' if len(issues) == 1 else 'are'} free to pick up today:"
        lines += ["", these, ""]
        lines += [
            f"- [#{int(issue['number'])}](https://github.com/{name}/issues/{int(issue['number'])}) "
            f"{plain(radar.shorten(issue['title'], 100))}"
            for issue in issues[:TITLES]
        ]
        if len(issues) > TITLES:
            lines.append(f"- and {len(issues) - TITLES} more")
    return [*lines, ""]


def check(
    github: radar.GitHub,
    before: added.Listing,
    after: added.Listing,
    config: dict[str, Any],
    now: dt.datetime,
    author: str = "",
    others: Iterable[str] = (),
    steward: str = "",
) -> tuple[bool, list[str], list[str]]:
    """Whether the pull request can be merged as it is, the report in Markdown, and the messages for single
    lines of the file. ``others`` are the other files it changes. ``steward`` is the account Radar belongs to,
    which may take any project off."""
    change = changes(before, after)
    new, gone = change["new"], change["gone"]
    people = People(github, author, now)
    good = True
    # Projects taken off by somebody GitHub doesn't show as part of them: a word from the author settles it.
    unproven = 0
    report: list[str] = ["## Projects added to Radar", "", *people.account()]
    notes: list[str] = []

    def stop(message: str) -> None:
        nonlocal good
        good = False
        report.append(f"- **{message}**")

    def fail(line: int, message: str, detail: str = "") -> None:
        nonlocal good
        good = False
        notes.append(annotation("error", line, message))
        report.append(f"- **Line {line}:** {message}{detail}")

    others = list(others)
    if others:
        stop(f"This pull request also changes {'another file' if len(others) == 1 else f'{len(others)} other files'}.")
        report += [f"  - {code(path, 200)}" for path in others[:MAX_FILES]]
        if len(others) > MAX_FILES:
            report.append(f"  - and {len(others) - MAX_FILES} more")
        report.append(f"  A pull request for the list changes only {added.FILE_NAME}. Take the rest out.")
    for number, text in change["comments"]:
        fail(number, "This comment line is new. Only lines with a project are added here.", f" It says {code(text)}.")
    if change["comments_gone"]:
        stop("Comment lines are missing. Put them back:")
        report += [f"  - {code(text, 200)}" for text in change["comments_gone"]]
    if change["comments_moved"]:
        stop("Comment lines moved. They stay at the top, in this order:")
        report += [f"  - {code(text, 200)}" for text in change["comments_moved"]]
    for number, text in change["wrong"]:
        meant = added.suggested_name(text)
        hint = f"Write {meant} and nothing else on this line." if meant else "Write owner/repo and nothing else."
        fail(number, f"This is not owner/repo. {hint}", f" It says {code(text)}.")
    for number, name, first in change["twice"]:
        fail(number, f"{name} is in the list already, on line {first}. Delete one of the two lines.")
    line_of = {name: number for number, name in new}
    for name in added.misplaced(after, line_of):
        above, below = added.place(after.names, name)
        where = f"between {above} and {below}" if above and below else f"after {above}" if above else f"before {below}"
        message = f"The list is alphabetical, so {name} goes {where}. It works here too."
        notes.append(annotation("notice", line_of[name], message))
        report.append(f"- **Line {line_of[name]}:** {message}")
    if report[-1]:
        report.append("")

    asked = [name for _, name in new][:LOOK_UP]
    found, unanswered = radar.look_up_added(github, asked) if asked else ({}, set())
    sections: list[str] = []
    for name in asked:
        repo = found.get(name)
        if radar.is_excluded(name, config):
            words = added.sentence("excluded", False, {})
            notes.append(annotation("error", line_of[name], f"{words} {radar.listing_links()['excluded'][1]}"))
            stop(f"Line {line_of[name]}, {name}:")
            report[-1] += f" {words}{link('excluded')}"
        elif name in unanswered:
            sections += [
                f"### {name}",
                "",
                "GitHub didn't answer, so this one is not checked. It isn't your fault.",
                "",
            ]
        elif repo is None:
            fail(line_of[name], f"GitHub has no public project called {name}. Check the spelling.")
        elif repo["nameWithOwner"].lower() != name.lower():
            fail(line_of[name], f"{name} is called {repo['nameWithOwner']} now. Write the new name.")
        else:
            sections += project_report(github, repo, config, now, people)
    if report[-1]:
        report.append("")
    report += sections
    if len(new) > LOOK_UP:
        report += [f"{len(new) - LOOK_UP} more new projects are not looked up here: a check covers {LOOK_UP}.", ""]
    limit = added.max_projects(config)
    if len(after.projects) > limit:
        report += [f"The list has {len(after.projects)} projects and a refresh looks at {limit} of them in turn.", ""]
    if gone:
        report += [f"### {'1 project leaves' if len(gone) == 1 else f'{len(gone)} projects leave'} the list", ""]
        few = len(gone) <= MAX_GONE
        if not few:
            stop(f"More than {MAX_GONE} projects go at once. Take off at most {MAX_GONE} in one pull request.")
        for name in gone:
            belongs, note = people.belongs(name) if few else (True, "")
            if belongs or author.lower() == steward.lower() != "":
                report.append(f"- {name}{f': {note}' if note and belongs else ''}")
            else:
                unproven += 1
                report.append(f"- {name}: {f'{note} ' if note else ''}Say in the pull request how you belong to it.")
        floor_stars = radar.discovery_settings(config)["floor_stars"]
        report += [
            "",
            f"Off Radar after the next full refresh. From {floor_stars} stars on, the searches can find a project "
            "again: then it needs a line under `[exclude]` in `scripts/config.toml` too.",
            "",
        ]
    if not good:
        report[1:1] = ["", "**This pull request can't be merged as it is.** What stops it is below in bold."]
    elif unproven:
        report[1:1] = ["", "**This pull request waits for a word from its author.** See below in bold."]
    elif not new and not gone:
        report += ["This pull request adds no project and takes none away.", ""]
    report.append(f"The same check, before a pull request: {PAGE}")
    return good and not unproven, report, notes


def git(*args: str) -> str:
    """What git says, or "" when it can't (no such file in that commit)."""
    run = subprocess.run(["git", *args], capture_output=True, check=False)
    return run.stdout.decode("utf-8", errors="replace") if run.returncode == 0 else ""


def from_merge(commit: str) -> tuple[added.Listing, added.Listing, list[str]]:
    """The list on main, the list of the pull request, and the other files it changes, from the merge commit
    GitHub makes for a pull request. Anything but a plain file in place of the list counts as no list at all."""
    main = f"{commit}^1"
    names = git("diff", "--name-only", "--no-renames", "-z", main, commit).split("\0")
    plain_file = git("ls-tree", commit, "--", added.FILE_NAME).startswith("100")
    before = added.parse(git("show", f"{main}:{added.FILE_NAME}"))
    after = added.parse(git("show", f"{commit}:{added.FILE_NAME}")) if plain_file else added.Listing()
    return before, after, [name for name in names if name and name != added.FILE_NAME]


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--merge", metavar="COMMIT", help="the merge commit of the pull request")
    parser.add_argument("--before", type=Path, help="the list as it was; without it every line counts as new")
    parser.add_argument("--file", type=Path, default=radar.ADDED_PATH, help="the list as it is now")
    parser.add_argument("--author", default="", help="who opened the pull request")
    args = parser.parse_args(None if argv is None else list(argv))
    others: list[str] = []
    if args.merge:
        before, after, others = from_merge(args.merge)
    else:
        after = added.read(args.file)
        before = added.read(args.before) if args.before else added.Listing(comments=after.comments)
    github = Impatient(os.environ.get("GITHUB_TOKEN", ""))
    good, report, notes = check(
        github,
        before,
        after,
        radar.load_config(),
        radar.now_utc(),
        args.author.strip(),
        others,
        os.environ.get("GITHUB_REPOSITORY_OWNER", ""),
    )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("\n".join(report) + "\n")
        print("\n".join(notes))
        print("The list is fine. See the summary." if good else "The list isn't fine yet. The summary says why.")
    else:
        print("\n".join(report))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
