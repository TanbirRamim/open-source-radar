"""/community/: the people who build Radar, how their pull requests fare, and how to join them.

Data: data/community.json, refreshed in every full refresh by scripts/community.py (run in refresh.yml) from
three public GitHub API lists: contributors with their avatars, merged pull requests and open good first
issues. ``photo`` is the hand-checked list of real-photo avatars for the home page crowd; this page
shows everyone. Every figure on the page is computed from that file at render time.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from . import common
from .common import ICON_ARROW, ICON_EXTERNAL, esc, num

SLUG = "community"
TITLE = "Community"
LEDE = "Radar is built in the open by the people who use it. This is who they are, and how to join them."

REPO = common.REPO_URL
GOOD_FIRST_URL = f"{REPO}/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22+no%3Aassignee"
MERGED_URL = f"{REPO}/pulls?q=is%3Apr+is%3Amerged+sort%3Aupdated-desc"
WEEK = 7
MERGED_MAX = 20
ISSUES_MAX = 6


def _date(value: str) -> dt.date:
    return dt.date.fromisoformat(value[:10])


def _values(**pairs: Any) -> str:
    return f" data-i18n-values='{esc(json.dumps({k: str(v) for k, v in pairs.items()}))}'"


def nice_day(value: str) -> str:
    """'2026-12-26' -> '26 Dec 2026'; anything else is returned as it is."""
    day = common.iso(value)
    return common.day(day, year=True) if day else value


def _hours(value: float) -> str:
    """4.2 -> '4.2 h' (mono figures in a sentence; 'h' reads in every script)."""
    return f"{value:g} h"


def contributors_of(community: dict[str, Any]) -> list[dict[str, Any]]:
    people = [c for c in community.get("contributors", []) if c.get("login") and not c["login"].endswith("[bot]")]
    return sorted(people, key=lambda c: (-int(c.get("contributions", 0)), c["login"].lower()))


# Merged pull requests about projects the site no longer links (Orchez is archived; test_chrome.py keeps
# its name off every page), left out of the list and its counts.
HIDDEN_TITLES = re.compile(r"\borchez\b", re.IGNORECASE)


def recent_merges(community: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    """Outside pull requests merged in the 7 days up to the check day, or the latest few if none were."""
    merged = [p for p in community.get("recent_merged", []) if not HIDDEN_TITLES.search(p.get("title", ""))]
    checked = community.get("checked")
    if not merged or not checked:
        return merged[:MERGED_MAX], False
    since = _date(checked) - dt.timedelta(days=WEEK - 1)
    week = [pull for pull in merged if _date(pull["merged_at"]) >= since]
    return (week, True) if week else (merged[:MERGED_MAX], False)


def is_partial(month: str, as_of: str) -> bool:
    """True when ``as_of`` falls inside ``month`` before its last day, so the month is not over yet."""
    if as_of[:7] != month:
        return False
    day = _date(as_of)
    return (day + dt.timedelta(days=1)).month == day.month


def bar_chart(chart_id: str, caption: str, key: str, months: dict[str, int], as_of: str) -> list[str]:
    if not months:
        return []
    peak = max(months.values()) or 1
    bars, rows = [], []
    for month, value in months.items():
        label = common.MONTHS[int(month[5:]) - 1]
        partial = is_partial(month, as_of)
        full = f"{label} {month[:4]}" + (", so far" if partial else "")
        bars.append(
            f'<li class="cm-bar{" is-partial" if partial else ""}" style="--h:{value / peak * 100:.1f}%" '
            f'title="{esc(full)}: {num(value)}"><b>{num(value)}</b><i></i>'
            f"<span>{esc(label)}{'*' if partial else ''}</span></li>"
        )
        rows.append(f"<tr><th scope='row'>{esc(full)}</th><td>{num(value)}</td></tr>")
    return [
        f'          <figure class="cm-chart" aria-labelledby="{chart_id}">',
        f'            <figcaption id="{chart_id}" data-i18n="{key}">{esc(caption)}</figcaption>',
        f'            <ol class="cm-bars" role="list" aria-hidden="true">{"".join(bars)}</ol>',
        f'            <table class="visually-hidden"><thead><tr><th scope="col">Month</th><th scope="col">Count</th>'
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>",
        "          </figure>",
    ]


def figures_section(community: dict[str, Any]) -> list[str]:
    stats = community.get("stats", {})
    merged, authors = stats.get("outside_merged_prs", 0), stats.get("outside_contributors", 0)
    if not merged:
        return []
    as_of = stats.get("as_of") or community.get("checked", "")
    first = common.day(_date(stats["first_merge"]), year=True) if stats.get("first_merge") else ""
    median = stats.get("median_merge_minutes")
    share = stats.get("share_merged_within_24h")
    title1 = f"{num(merged)} pull requests from {num(authors)} people outside the project, merged since {first}."
    title2 = f"Half of them within {median} minutes." if median is not None else ""
    pace = []
    if median is not None:
        pace.append(f"half within <b>{median} min</b>")
    if stats.get("p75_merge_hours") is not None:
        pace.append(f"three in four within <b>{_hours(stats['p75_merge_hours'])}</b>")
    if stats.get("p90_merge_hours") is not None:
        pace.append(f"nine in ten within <b>{_hours(stats['p90_merge_hours'])}</b>")
    if share is not None:
        pace.append(f"<b>{round(share * 100)}%</b> within a day")
    partial = any(is_partial(m, as_of) for m in stats.get("outside_merged_prs_per_month", {}))
    return [
        '    <section class="wrap section cm-figures" aria-labelledby="cm-figures-title">',
        '      <div class="section-head">',
        f'        <h2 class="h2" id="cm-figures-title"><span data-i18n="community.figuresTitle1"'
        f"{_values(merged=num(merged), people=num(authors), day=first)}>{esc(title1)}</span> "
        f'<span class="muted" data-i18n="community.figuresTitle2"{_values(minutes=median)}>{esc(title2)}</span></h2>',
        "      </div>",
        '      <div class="cm-figures-grid">',
        '        <div class="cm-pace">',
        '          <p class="cm-pace-label" data-i18n="community.paceLabel">How long a merge took</p>',
        f'          <ul class="cm-pace-list" role="list">{"".join(f"<li>{bit}</li>" for bit in pace)}</ul>',
        '          <p class="cm-pace-note" data-i18n="community.paceNote">Counted from the moment a pull request '
        "was opened to its merge. Small, focused changes are the easiest to review, so that is what we ask for.</p>",
        "        </div>",
        '        <div class="cm-charts">',
        *bar_chart(
            "cm-chart-prs",
            "Outside pull requests merged each month",
            "community.chartPrs",
            stats.get("outside_merged_prs_per_month", {}),
            as_of,
        ),
        *bar_chart(
            "cm-chart-people",
            "People whose first pull request was merged",
            "community.chartPeople",
            stats.get("new_outside_contributors_per_month", {}),
            as_of,
        ),
        "        </div>",
        "      </div>",
        f'      <p class="note"><span data-i18n="community.figuresNote"{_values(day=nice_day(as_of))}>From the '
        f"merged pull requests on GitHub, leaving out the owner and bots, up to {esc(nice_day(as_of))}.</span>"
        + (' <span data-i18n="community.partialNote">A month marked * is not over yet.</span>' if partial else "")
        + "</p>",
        "    </section>",
    ]


def merged_section(community: dict[str, Any]) -> list[str]:
    pulls, this_week = recent_merges(community)
    if not pulls:
        return []
    shown = pulls[:MERGED_MAX]
    authors = len({pull["login"] for pull in pulls})
    if this_week:
        title1 = "Merged this week."
        title2 = f"{num(len(pulls))} pull requests from {num(authors)} people in the last {WEEK} days."
        key1, key2 = "community.weekTitle1", "community.weekTitle2"
    else:
        title1, title2 = "Merged lately.", "The most recent pull requests from people outside the project."
        key1, key2 = "community.latestTitle1", "community.latestTitle2"
    rows = "".join(
        f'<li class="cm-pr"><img src="https://avatars.githubusercontent.com/{esc(p["login"])}?s=64" alt="" '
        'width="32" height="32" loading="lazy" decoding="async">'
        f'<div><a class="cm-pr-title" href="{REPO}/pull/{int(p["number"])}">{esc(p["title"])}</a>'
        f'<p class="meta">#{int(p["number"])} · {esc(p["login"])} · '
        f'<time datetime="{esc(p["merged_at"])}">{common.day(_date(p["merged_at"]))}</time></p></div></li>'
        for p in shown
    )
    return [
        '    <section class="wrap section" aria-labelledby="cm-merged-title">',
        '      <div class="section-head">',
        f'        <h2 class="h2" id="cm-merged-title"><span data-i18n="{key1}">{esc(title1)}</span> '
        f'<span class="muted" data-i18n="{key2}"{_values(n=num(len(pulls)), people=num(authors), days=WEEK)}>'
        f"{esc(title2)}</span></h2>",
        f'        <a class="arrow-link" href="{MERGED_URL}"><span data-i18n="community.allMerged">All merged pull '
        f"requests</span>{ICON_EXTERNAL}</a>",
        "      </div>",
        f'      <ol class="cm-prs" role="list">{rows}</ol>',
        "    </section>",
    ]


def wall_section(community: dict[str, Any], people: list[dict[str, Any]]) -> list[str]:
    if not people:
        return []
    owner = community.get("owner")
    cells = "".join(
        f'<li><a href="https://github.com/{esc(c["login"])}" title="{esc(c["login"])}, {num(c["contributions"])} '
        f'commit{"s" if c["contributions"] != 1 else ""}{", maintainer" if c["login"] == owner else ""}">'
        f'<img src="{esc(c["avatar"])}{"&amp;" if "?" in c["avatar"] else "?"}s=80" alt="{esc(c["login"])}" '
        'width="40" height="40" loading="lazy" decoding="async"></a></li>'
        for c in people
    )
    checked = nice_day(community.get("checked", ""))
    return [
        '    <section class="wrap section" aria-labelledby="cm-wall-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="cm-wall-title"><span data-i18n="community.wallTitle1">Everyone who has built '
        f'Radar.</span> <span class="muted" data-i18n="community.wallTitle2"{_values(n=num(len(people)))}>'
        f"{num(len(people))} people with a commit in it, most commits first.</span></h2>",
        f'        <a class="arrow-link" href="../contributor/"><span data-i18n="community.contributorPage">See '
        f"anyone's open source work</span>{ICON_ARROW}</a>",
        "      </div>",
        f'      <ul class="cm-wall" role="list" aria-label="{num(len(people))} contributors">{cells}</ul>',
        f'      <p class="note" data-i18n="community.wallNote"{_values(day=checked)}>From GitHub\'s contributor '
        f"list for the repository, checked {esc(checked)}. Each face links to that person's GitHub profile. We "
        "show only the public login and avatar, nothing else.</p>",
        "    </section>",
    ]


def join_section(community: dict[str, Any]) -> list[str]:
    issues = community.get("good_first_issues", [])
    free = [i for i in issues if not i.get("claimed")]
    stats = community.get("stats", {})
    share = stats.get("share_merged_within_24h")
    rows = "".join(
        f'<li class="cm-issue"><a class="cm-issue-title" href="{REPO}/issues/{int(i["number"])}">{esc(i["title"])}'
        f'</a><p class="cm-issue-meta"><span class="meta">#{int(i["number"])} · opened '
        f"{common.day(_date(i['created_at']))}</span>"
        + "".join(f'<span class="tag">{esc(label)}</span>' for label in i.get("labels", [])[:2])
        + "</p></li>"
        for i in free[:ISSUES_MAX]
    )
    if rows:
        listing = [
            f'          <ul class="cm-issues" role="list">{rows}</ul>',
        ]
    else:
        listing = [
            '          <div class="empty-state cm-issues-empty">',
            '            <p class="h3" data-i18n="community.noIssuesTitle">Every good first issue is taken '
            "right now</p>",
            '            <p data-i18n="community.noIssuesBody">Small fixes, like a typo or a broken link, need no '
            "issue: open the pull request. Or watch the repository to hear about new issues.</p>",
            "          </div>",
        ]
    if share:
        step3_key = "community.step3Body"
        step3 = (
            f"Reviews are friendly, and {round(share * 100)}% of the outside pull requests we merged went in "
            "within a day."
        )
    else:
        step3_key, step3 = "community.step3BodyPlain", "Reviews are friendly, and you can ask questions on the way."
    if free:
        label_key, label = "community.issuesTitle", f"Good first issues in Radar, {num(len(free))} free"
    else:
        label_key, label = "community.issuesTitlePlain", "Good first issues in Radar"
    return [
        '    <section class="wrap section" id="contribute" aria-labelledby="cm-join-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="cm-join-title"><span data-i18n="community.joinTitle1">Help build Radar.</span> '
        '<span class="muted" data-i18n="community.joinTitle2">Small, clear issues, picked for a first pull '
        "request.</span></h2>",
        "      </div>",
        '      <div class="cm-join">',
        "        <div>",
        '        <ol class="cm-steps" role="list">',
        '          <li><h3 class="h4" data-i18n="community.step1Title">Pick an issue and comment /claim</h3>'
        '<p data-i18n="community.step1Body">A bot assigns it to you right away, so there is nothing to wait '
        "for. You can hold two at a time.</p></li>",
        '          <li><h3 class="h4" data-i18n="community.step2Title">Fork, branch, make the change</h3>'
        '<p data-i18n="community.step2Body">The contributing guide shows how to run the tests. Ask on the '
        "issue if you get stuck; that is what it is for.</p></li>",
        f'          <li><h3 class="h4" data-i18n="community.step3Title">Open a pull request</h3><p '
        f'data-i18n="{step3_key}"{_values(share=round(share * 100) if share else "")}>{esc(step3)}</p></li>',
        "        </ol>",
        # One plain star line under the steps. Never a condition: claims, reviews and merges don't look at it.
        '          <p class="cm-star" data-i18n-html="community.star">If Radar helped you, a '
        f'<a href="{common.REPO_URL}">star on GitHub</a> helps the next beginner find it. Starring is never needed '
        "for a claim, review or merge.</p>",
        "        </div>",
        '        <div class="cm-issue-block">',
        '          <div class="list-title">',
        f'            <h3 class="h4" id="cm-issues-title" data-i18n="{label_key}"'
        f"{_values(n=num(len(free)))}>{esc(label)}</h3>",
        f'            <a class="arrow-link" href="{GOOD_FIRST_URL}"><span data-i18n="community.issuesAll">All on '
        f"GitHub</span>{ICON_EXTERNAL}</a>",
        "          </div>",
        *listing,
        '          <p class="cm-also"><a class="arrow-link" href="https://github.com/TanbirRamim/open-source-radar/'
        f'blob/main/CONTRIBUTING.md"><span data-i18n="community.guide">Read the contributing guide</span>'
        f"{ICON_EXTERNAL}</a></p>",
        "        </div>",
        "      </div>",
        "    </section>",
    ]


def maintainers_section() -> list[str]:
    rows = [
        (
            f"{REPO}#how-issues-are-selected",
            "community.listTitle",
            "How a project gets listed",
            "community.listBody",
            "There is no form to fill in. Radar searches GitHub for public projects with 200 or more "
            "stars, commits in the last 60 days and open issues labelled good first issue or help wanted. An issue "
            "shows up while it has no assignee and no linked pull request.",
            True,
        ),
        (
            "../welcoming/",
            "community.scoreTitle",
            "Your welcoming score",
            "community.scoreBody",
            "A score from 0 to 100 for how a project treats outside pull requests over 90 days: how many it "
            "merges, how fast, whether maintainers reply, and whether it has a contributing guide.",
            False,
        ),
        (
            "../badge/",
            "community.badgeTitle",
            "A badge for your README",
            "community.badgeBody",
            "Copy one line into your README or contributing guide and it sends new contributors straight to your "
            "open beginner issues on Radar.",
            False,
        ),
    ]
    items = "".join(
        f'<li class="cm-maint"><a class="cm-maint-link" href="{href}"><span data-i18n="{tk}">{esc(title)}</span>'
        f'{ICON_EXTERNAL if offsite else ICON_ARROW}</a><p data-i18n="{bk}">{esc(body)}</p></li>'
        for href, tk, title, bk, body, offsite in rows
    )
    return [
        '    <section class="wrap section" id="maintainers" aria-labelledby="cm-maint-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="cm-maint-title"><span data-i18n="community.maintTitle1">For maintainers.</span> '
        '<span class="muted" data-i18n="community.maintTitle2">Help new contributors find you, and see how '
        "welcoming you look from outside.</span></h2>",
        "      </div>",
        f'      <ul class="cm-maints" role="list">{items}</ul>',
        f'      <p class="note" data-i18n-html="community.optOut">Rather not be listed? <a href="{REPO}/issues/new/'
        'choose">Open an issue</a> and we will leave your project out.</p>',
        "    </section>",
    ]


def render(ctx: common.Context) -> bool:
    community = ctx.data("community", {}) or {}
    people = contributors_of(community)
    if not people:
        return False
    ctx.write_site_data("community", community)
    stats = community.get("stats", {})
    outside = stats.get("outside_contributors") or len([p for p in people if p["login"] != community.get("owner")])
    lede = (
        f"Radar is built in the open by the people who use it. {num(outside)} people from outside the project "
        "have had a pull request merged so far. This is who they are, and how to join them."
    )
    body = [
        '    <header class="page-head wrap">',
        '      <h1 class="page-title" data-i18n="community.title">Community</h1>',
        f'      <p class="lede" data-i18n="community.ledeCount"{_values(n=num(outside))}>{esc(lede)}</p>',
        '      <p class="cm-head-actions">',
        '        <a class="btn btn-primary" href="#contribute"><span data-i18n="community.ctaJoin">Find a first issue '
        "in Radar</span></a>",
        '        <a class="btn btn-quiet" href="#maintainers"><span data-i18n="community.ctaMaint">I maintain a '
        "project</span></a>",
        "      </p>",
        "    </header>",
        f"    <!-- content:{SLUG} -->",
        *common.maker_block(ctx, community, slug=SLUG, heading_id="maker-title-community"),
        *figures_section(community),
        *merged_section(community),
        *wall_section(community, people),
        *join_section(community),
        *maintainers_section(),
        f"    <!-- /content:{SLUG} -->",
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title="Community: the people who build Radar",
            description=f"{num(len(people))} people have built Open Source Radar. See who they are, what was merged "
            "this week, how fast outside pull requests are merged, and how to make your first one.",
            body=body,
            section="community",
            next_kind="community",
            css="community",
            i18n="community",
        ),
    )
    return True
