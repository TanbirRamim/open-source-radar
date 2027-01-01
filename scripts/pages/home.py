"""The home page: the hub. Who Radar is for, the people who build it and what to do next.

Everything on it comes from committed data at render time: the scan (data/issues.json), programs
(data/programs.json), events, stories and resources (data/*.json, each entry with its source and the
day it was checked) and Radar's contributors (data/community.json). Countdowns, "last scan" and
past events are re-checked in the browser by assets/site.js, so a page rendered this morning stays
right tonight. The full issue list lives at /issues/; old home links with filters are sent there.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from typing import Any
from urllib.parse import urlencode

import scope

from . import common, timeline
from . import events as events_page
from .common import ICON_ARROW, ICON_EXTERNAL, day_range, esc, num

SLUG = ""
# What people type ("good first issues") comes first after the name; "Open Source Radar" alone also names
# radar hardware projects.
TITLE = "Open Source Radar: good first issues, programs and events"
DESCRIPTION = (
    "Make your first open source contribution, then your second. Beginner issues checked against GitHub "
    "through the day, a "
    "step-by-step guide, programs that mentor or pay you, events and stories from people who started out."
)

# The query parameters the issue list understands (site/issues/index.html form fields, plus u for
# old shared links). A home URL carrying any of them, or the list's #anchors, goes to /issues/.
ISSUE_PARAMS = ("q", "language", "topic", "level", "rules", "sort", "activity", "signal", "repo", "comfort")
ISSUE_HASHES = ("summary", "results", "filters")

# GitHub's linguist colours for the languages Radar lists, so a dot reads the same as on GitHub.
LANGUAGE_COLORS = {
    "Python": "#3572A5",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "Java": "#b07219",
    "Go": "#00ADD8",
    "Rust": "#dea584",
    "C++": "#f34b7d",
    "C": "#555555",
    "C#": "#178600",
    "PHP": "#4F5D95",
    "Ruby": "#701516",
    "Kotlin": "#A97BFF",
    "Swift": "#F05138",
    "Dart": "#00B4AB",
    "Scala": "#c22d40",
    "Shell": "#89e051",
    "HTML": "#e34c26",
    "CSS": "#663399",
    "Vue": "#41b883",
    "Lua": "#000080",
    "R": "#198CE7",
    "Julia": "#a270ba",
    "Haskell": "#5e5086",
    "Elixir": "#6e4a7e",
    "Clojure": "#db5855",
    "OCaml": "#ef7a08",
    "Perl": "#0298c3",
    "Zig": "#ec915c",
    "Nix": "#7e7eff",
    "PowerShell": "#012456",
    "Jupyter Notebook": "#DA5B0B",
}

LANGUAGE_CHIPS = 14
FRESH_ISSUES = 5
FRESH_DAYS = 21
CROWD = 41  # 7 x 6 with the empty seat last


def redirect_script() -> list[str]:
    """Old home links with list filters (?language=Go, #summary) land on /issues/ with them kept."""
    params = ", ".join(f'"{p}"' for p in ISSUE_PARAMS)
    hashes = ", ".join(f'"#{h}"' for h in ISSUE_HASHES)
    return [
        "<script>",
        "  // The issue list moved to /issues/. Old links like /?language=Go&level=beginner keep working.",
        "  (function () {",
        f"    var p = new URLSearchParams(location.search), keys = [{params}], hashes = [{hashes}];",
        "    var hit = keys.some(function (k) { return p.has(k); }) || hashes.indexOf(location.hash) > -1;",
        '    if (hit) location.replace("issues/" + location.search + location.hash);',
        "  })();",
        "</script>",
    ]


def _plural(count: int, one: str, many: str) -> str:
    return f"{num(count)} {one if count == 1 else many}"


def _issue_link(params: dict[str, str]) -> str:
    return "issues/" + (f"?{urlencode(params)}" if params else "")


def _owner(repo: str) -> str:
    return repo.split("/", 1)[0]


def _ago(created: str, today: dt.date) -> str:
    days = (today - dt.date.fromisoformat(created[:10])).days
    if days <= 0:
        return "opened today"
    if days == 1:
        return "opened yesterday"
    return f"opened {days} days ago"


def _date(value: str) -> str:
    """'2026-12-26' as '26 Dec 2026', the way the other pages write a checked date."""
    try:
        return common.day(dt.date.fromisoformat(value[:10]), year=True)
    except (TypeError, ValueError):
        return esc(value)


def _claimed_lately(issue: dict[str, Any], today: dt.date) -> bool:
    """True when the pipeline saw a human claim comment in the last 21 days (latest_claim_at, #1067).
    The home list is curated like the /issues/ start picks, so it skips those too."""
    claimed = issue.get("latest_claim_at")
    if not claimed:
        return False
    try:
        return (today - dt.date.fromisoformat(claimed[:10])).days <= FRESH_DAYS
    except ValueError:
        return False


def fresh_issues(ctx: common.Context, limit: int = FRESH_ISSUES) -> list[dict[str, Any]]:
    """Recent beginner issues with a quiet thread, one per project, no repeated titles, and no one
    who asked to take it in the last 21 days.

    Projects with a welcome score come first (most welcoming), then the newest issues.
    """
    seen_repos: set[str] = set()
    seen_titles: set[str] = set()
    picked = []
    candidates = [
        issue
        for issue in ctx.issues
        if issue.get("level") == "beginner"
        and issue.get("comments", 0) <= 3
        and (ctx.today - dt.date.fromisoformat(issue["created"][:10])).days <= FRESH_DAYS
        and not _claimed_lately(issue, ctx.today)
        # Something to start on today, so not from a project whose team takes you in first.
        and (ctx.repositories.get(issue["repo"]) or {}).get("pr_access") != "team"
    ]

    def score(issue: dict[str, Any]) -> tuple:
        repo = ctx.repositories.get(issue["repo"], {})
        welcome = (repo.get("welcome") or {}).get("score") or 0
        return (-welcome, -int(issue["created"][:10].replace("-", "")), issue["repo"])

    for issue in sorted(candidates, key=score):
        title_key = re.sub(r"\W+", " ", issue["title"].lower()).strip()
        if issue["repo"] in seen_repos or title_key in seen_titles:
            continue
        seen_repos.add(issue["repo"])
        seen_titles.add(title_key)
        picked.append(issue)
        if len(picked) == limit:
            break
    return picked


def keyed(key: str, **values: Any) -> str:
    """Attributes for a translated bit of HTML whose numbers come from data: i18n.js fills {name}s."""
    attrs = f' data-i18n-html="{esc(key)}"'
    if values:
        attrs += f" data-i18n-values='{esc(json.dumps({k: str(v) for k, v in values.items()}))}'"
    return attrs


def _lang_dot(language: str) -> str:
    color = LANGUAGE_COLORS.get(language)
    style = f' style="--dot:{color}"' if color else ""
    return f'<span class="lang-dot"{style} aria-hidden="true"></span>'


def _avatar_src(ctx: common.Context, login: str, size: int) -> str:
    """Self-hosted copy under assets/people/ when there is one, else GitHub's avatar service."""
    for ext in ("jpg", "png", "webp"):
        if ctx.exists(f"assets/people/{login}.{ext}"):
            return f"assets/people/{login}.{ext}"
    return f"https://avatars.githubusercontent.com/{esc(login)}?s={size}"


# ---- Sections --------------------------------------------------------------------------------


def hero(ctx: common.Context, counts: dict[str, int], community: dict[str, Any]) -> list[str]:
    stats = community.get("stats", {})
    by_login = {c["login"]: c for c in community.get("contributors", [])}
    owner = community.get("owner")
    crowd = [login for login in community.get("photo", []) if login in by_login and login != owner]
    crowd.sort(key=lambda login: -by_login[login]["contributions"])
    crowd = crowd[:CROWD]
    faces = []
    for index, login in enumerate(crowd):
        row = index // 7
        faces.append(
            f'<li style="--row:{row}"><a href="https://github.com/{esc(login)}" title="{esc(login)}">'
            f'<img src="{_avatar_src(ctx, login, 112)}" alt="{esc(login)}" width="56" height="56" '
            f'loading="{"eager" if index < 21 else "lazy"}" decoding="async"></a></li>'
        )
    # The link's name starts with the word it shows, so voice control users can say "click you"
    # (WCAG 2.5.3, label in name); the rest is read after it.
    faces.append(
        f'<li style="--row:{len(crowd) // 7}"><a class="you" href="{common.REPO_URL}/contribute">'
        '<span data-i18n="home.you">you</span><span class="visually-hidden"> ('
        '<span data-i18n="home.youSeatLabel">Your seat: make your first pull request to Radar</span>)</span></a></li>'
    )
    since = common.iso(stats.get("first_merge"))
    people = stats.get("outside_contributors", 0)
    minutes = stats.get("median_merge_minutes")
    caption = (
        f"<b>{num(people)} people</b> have had a pull request merged into Radar"
        + (f" since {since.strftime('%B')} {since.year}" if since else "")
        + "."
        + (f" Half were merged within {minutes} minutes." if minutes else "")
        + " The empty seat is yours."
    )
    caption_attrs = (
        keyed("home.crowdCaption", people=num(people), month=f"{since.strftime('%B')} {since.year}", minutes=minutes)
        if since and minutes
        else ""
    )
    proof = [
        (
            _issue_link({"level": "beginner"}),
            counts["beginner"],
            "beginner issue" if counts["beginner"] == 1 else "beginner issues",
            "home.proofBeginner",
        ),
        (
            _issue_link({"level": "help-wanted"}),
            counts["help_wanted"],
            "help wanted",
            "home.proofHelp",
        ),
        ("programs/", counts["programs"], "programs", "home.proofPrograms"),
    ]
    if counts.get("events"):
        proof.append(("events/", counts["events"], "events and sessions", "home.proofEvents"))
    proof_html = "".join(
        f'<a href="{href}"><b>{num(value)}</b> <span data-i18n="{key}">{esc(label)}</span></a>'
        for href, value, label, key in proof
    )
    return [
        '    <section class="hero wrap" aria-labelledby="hero-title">',
        '      <div class="hero-grid">',
        '        <div class="hero-copy">',
        '          <h1 class="display" id="hero-title"><span data-i18n="home.title1">Make your first open source '
        'contribution.</span> <span class="muted" data-i18n="home.title2">Then your second.</span></h1>',
        f'          <p class="lede"{keyed("home.lede", projects=num(counts["projects"]))}>Radar checks '
        f"<b>{num(counts['projects'])}</b> active projects for "
        "issues that welcome newcomers. Around them: a step-by-step guide, programs that mentor or pay you, "
        "events, and stories from people who started where you are.</p>",
        '          <div class="hero-actions">',
        f'            <a class="btn btn-primary" href="{_issue_link({"level": "beginner", "sort": "best"})}">'
        f'<span data-i18n="home.ctaIssue">Find a beginner issue</span>{ICON_ARROW}</a>',
        '            <a class="btn btn-quiet" href="first-pr/" data-i18n="home.ctaHow">How contributing works</a>',
        "          </div>",
        f'          <p class="proof">{proof_html}<span class="fresh" data-ago="{esc(ctx.generated_at)}">'
        f"checked {esc(ctx.generated_at[:16].replace('T', ' '))} UTC</span></p>",
        '          <form class="match" action="for-you/" method="get" role="search" aria-labelledby="match-label">',
        '            <label class="match-label" id="match-label" for="match-user" data-i18n="home.matchLabel">'
        "Already on GitHub? See issues in languages you already write</label>",
        '            <div class="match-row">',
        '              <span class="input-prefix" aria-hidden="true">github.com/</span>',
        '              <input class="input" id="match-user" name="u" type="text" inputmode="text" '
        'autocomplete="username" autocapitalize="off" spellcheck="false" required '
        'pattern="[A-Za-z0-9](?:[A-Za-z0-9\\-]{0,38})" placeholder="your-username" '
        'data-i18n-placeholder="home.matchPlaceholder">',
        '              <button class="btn btn-quiet btn-sm" type="submit" data-i18n="home.matchButton">Match my '
        "GitHub</button>",
        "            </div>",
        "          </form>",
        "        </div>",
        '        <figure class="crowd" aria-labelledby="crowd-caption">',
        f'          <ul class="crowd-grid" role="list">{"".join(faces)}</ul>',
        f'          <figcaption class="crowd-cap" id="crowd-caption"><p{caption_attrs}>{caption}</p>'
        f'<p class="crowd-src meta">GitHub API, {_date(stats.get("as_of", community.get("checked", "")))}</p>'
        f'<a class="arrow-link" href="{common.REPO_URL}/contribute"><span data-i18n="home.crowdLink">Make your '
        f"first pull request to Radar</span>{ICON_ARROW}</a>"
        # Where the code lives, said plainly. No star ask in the hero.
        f'<p class="crowd-code" data-i18n-html="home.openSource">Radar is open source. '
        f'<a href="{common.REPO_URL}">See the code on GitHub</a></p></figcaption>',
        "        </figure>",
        "      </div>",
        "    </section>",
    ]


PATHS = (
    (
        "learn/",
        "first-pr/",
        "home.pathNewWho",
        "I have never contributed",
        "home.pathNewWhat",
        "Read how it works, step by step, then pick an issue labelled for beginners.",
    ),
    (
        "for-you/?mode=next",
        "for-you/?mode=next",
        "home.pathSomeWho",
        "I have done a few PRs",
        "home.pathSomeWhat",
        "Bigger issues in projects that already merged your work.",
    ),
    (
        "programs/",
        "programs/",
        "home.pathPaidWho",
        "I want mentorship or a stipend",
        "home.pathPaidWhat",
        "GSoC, Outreachy, LFX and more, with every deadline checked.",
    ),
    (
        "badge/",
        "badge/",
        "home.pathMaintainWho",
        "I maintain a project",
        "home.pathMaintainWhat",
        "See what newcomers see, and add a badge to your README.",
    ),
)


def paths(ctx: common.Context) -> list[str]:
    items = []
    for preferred, fallback, who_key, who, what_key, what in PATHS:
        target = preferred if ctx.exists(f"{preferred.split('?')[0]}index.html") else fallback
        items.append(
            f'<li><a href="{target}"><span class="path-who" data-i18n="{who_key}">{esc(who)}</span>'
            f'<span class="path-what" data-i18n="{what_key}">{esc(what)}</span>{ICON_ARROW}</a></li>'
        )
    return [
        '    <nav class="wrap doors" aria-labelledby="doors-title">',
        '      <h2 class="doors-title" id="doors-title" data-i18n="home.doorsTitle">Where are you right now?</h2>',
        f'      <ul class="doors-list" role="list">{"".join(items)}</ul>',
        "    </nav>",
    ]


def languages(ctx: common.Context) -> list[str]:
    """The Radar scope, Radar's signature: every free beginner issue on one dial, with the language chips.

    The dial and its caption come from scripts/scope.py; the counts are the render's headline numbers.
    """
    counts = Counter(
        ctx.repositories[issue["repo"]]["language"]
        for issue in ctx.issues
        if issue.get("level") == "beginner" and issue["repo"] in ctx.repositories
    )
    chips = []
    chipped = {language for language, _ in counts.most_common(LANGUAGE_CHIPS)}
    for language, count in counts.most_common(LANGUAGE_CHIPS):
        slug = ctx.beginner_pages.get(language)
        href = f"beginner/{slug}/" if slug else _issue_link({"language": language, "level": "beginner"})
        chips.append(
            f'<li><a class="chip" href="{esc(href)}">{_lang_dot(language)}{esc(language)}'
            f'<span class="chip-count">{num(count)}</span></a></li>'
        )
    total = ctx.headline.get("beginner", sum(counts.values()))
    chip_list = (
        f'<ul class="chips" role="list" aria-label="{num(total)} beginner issues by language">{"".join(chips)}</ul>'
    )
    head = [
        '    <section class="wrap section" id="start" aria-labelledby="start-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="start-title"><span data-i18n="home.langTitle1">Beginner issues by language.</span> '
        '<span class="muted" data-i18n="home.langTitle2">Pick one you know a little.</span></h2>',
        f'        <a class="arrow-link" href="beginner/"><span data-i18n="home.langAll">All languages and topics</span>'
        f"{ICON_ARROW}</a>",
        "      </div>",
    ]
    if ctx.scope is None or not ctx.scope.total:
        return [*head, f"      {chip_list}", "    </section>"]
    return [
        *head,
        *scope.figure(
            ctx.scope,
            beginner_projects=ctx.headline["beginner_projects"],
            link=scope.link,
            id_prefix="home-scope",
            indent="      ",
            extra=[chip_list],
            # Keyboard users get the chips; only slices without one (Other, say) stay tab stops.
            focusable=lambda sector: sector.language not in chipped,
        ),
        "    </section>",
    ]


STEPS = (
    (
        "home.step1",
        "Set up Git and GitHub",
        "home.step1Body",
        "Make an account, install Git and learn the four commands you use every day.",
        "learn/setup/",
    ),
    (
        "home.step2",
        "Choose a project",
        "home.step2Body",
        "A tool you already use is easier to fix. Check that it is active and answers newcomers.",
        "welcoming/",
    ),
    (
        "home.step3",
        "Find an issue you can finish",
        "home.step3Body",
        "Pick something small that nobody has claimed, then say hello and ask to take it.",
        "issues/?level=beginner&sort=best",
    ),
    (
        "home.step4",
        "Open your pull request",
        "home.step4Body",
        "Fork, branch, commit, push. Say what you changed and link the issue.",
        "first-pr/",
    ),
    (
        "home.step5",
        "Get reviewed and merged",
        "home.step5Body",
        "Reviews are normal and help you learn. Answer kindly, push fixes, and it lands.",
        "first-pr/#my-prs",
    ),
)


def path_graph() -> list[str]:
    """Five steps on a git graph: 1-2 on main, 3-4 on your branch, 5 the merge commit.

    The lines are one stretched SVG; the commits are round HTML dots placed over each step column
    (five columns, 1.5rem apart), so they stay round at any width.
    """
    svg = (
        '<svg viewBox="0 0 1000 64" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
        '<path class="g-main" d="M0 48 H1000"/>'
        '<path class="g-branch" d="M212 48 C 262 48, 296 18, 346 18 H 690 C 740 18, 774 48, 824 48"/></svg>'
    )
    dots = "".join(
        f'<i class="g-dot{cls}" style="--i:{index}"></i>'
        for index, cls in enumerate(("", "", " g-b", " g-b", " g-merge"))
    )
    return [
        f'      <div class="path-graph" aria-hidden="true">{svg}{dots}'
        '<span class="lane">main</span><span class="lane lane-b">your-branch</span></div>'
    ]


def first_pr_path() -> list[str]:
    steps = []
    for index, (key, title, body_key, body, href) in enumerate(STEPS, start=1):
        steps.append(
            f'<li class="step step-{index}"><span class="step-n">Step {index}</span>'
            f'<h3 class="h3" data-i18n="{key}">{esc(title)}</h3><p data-i18n="{body_key}">{esc(body)}</p>'
            # "Go" alone tells a screen reader or a crawler nothing; the step name follows, visually hidden.
            f'<a class="arrow-link" href="{esc(href)}"><span data-i18n="home.stepGo">Go</span>'
            f'<span class="visually-hidden">: <span data-i18n="{key}">{esc(title)}</span></span>{ICON_ARROW}</a></li>'
        )
    return [
        '    <section class="wrap section" aria-labelledby="path-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="path-title"><span data-i18n="home.pathTitle1">Never contributed before?</span> '
        '<span class="muted" data-i18n="home.pathTitle2">The short version, from setup to merged. Learn has the '
        "full seven steps.</span></h2>",
        '        <a class="arrow-link guide-link" href="learn/">'
        f'<span data-i18n="home.pathGuide">Read the full guide</span>{ICON_ARROW}</a>',
        "      </div>",
        '      <div class="path">',
        *path_graph(),
        f'      <ol class="steps-row" role="list">{"".join(steps)}</ol>',
        "      </div>",
        "    </section>",
    ]


def _event_place(event: dict[str, Any]) -> str:
    return events_page.place(event)


def whats_on(ctx: common.Context, events: list[dict[str, Any]]) -> list[str]:
    """Dated events in the next 60 days, then the regular online sessions, next to the programs timeline."""
    dated = []
    for event in events:
        start, end = common.event_dates(event)
        if start is None or start > ctx.today + dt.timedelta(days=60):
            continue
        dated.append((start, end, event))
    dated.sort(key=lambda item: (item[0], item[2]["name"]))
    rows = []
    for start, end, event in dated[:4]:
        tag = "tag-online" if event.get("online") else ""
        kind = event.get("kind", "").replace("-", " ")
        expected = ' <span class="tag tag-expected">Expected</span>' if event.get("status") == "expected" else ""
        rows.append(
            f'<li class="drow" data-until="{(end or start).isoformat()}">'
            f'<p class="drow-date"><time datetime="{start.isoformat()}">{esc(day_range(start, end))}</time>'
            f"<span>{common.WEEKDAYS[start.weekday()]}</span></p>"
            f'<div class="drow-main"><p class="drow-name"><a href="{esc(event["url"])}">{esc(event["name"])}</a>'
            f"{expected}</p>"
            f'<p class="meta drow-where">{esc(_event_place(event))}</p>'
            f'<p class="drow-why">{esc(event.get("contributor_angle", ""))}</p></div>'
            f'<span class="{" ".join(filter(None, ("tag", tag)))}">{esc(kind)}</span></li>'
        )
    # Regular online calls: the ones meant for newcomers first (their names say so), in data order.
    sessions = [e for e in events if e.get("recurrence") and not e.get("start") and e.get("online")]
    sessions.sort(
        key=lambda e: not any(w in e["name"].lower() for w in ("new contributor", "newcomer", "office hours"))
    )
    session_rows = []
    for event in sessions[:3]:
        session_rows.append(
            f'<li class="srow"><a class="srow-name" href="{esc(event["url"])}">{esc(event["name"])}</a>'
            f'<span class="meta">{esc(events_page.session_line(event, events_page.scan_time(ctx)))}</span></li>'
        )
    deadlines = timeline.gantt_html(
        ctx.programs,
        ctx.today,
        months=5,
        limit=9,
        href_prefix="programs/#",
        caption_id="deadlines-title",
        indent="        ",
    )
    days = sorted({e.get("checked", "") for e in events if e.get("checked")})
    checked = (
        f"on {_date(days[0])}" if len(days) == 1 else f"between {_date(days[0])} and {_date(days[-1])}" if days else ""
    )
    return [
        '    <section class="wrap section" id="whats-on" aria-labelledby="on-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="on-title"><span data-i18n="home.onTitle1">What is on next.</span> '
        '<span class="muted" data-i18n="home.onTitle2">Sessions you can join from home, events where you meet '
        "people, and the deadlines that matter.</span></h2>",
        "      </div>",
        '      <div class="on-grid">',
        '        <div class="on-events">',
        '          <div class="list-title"><h3 class="h4" data-i18n="home.eventsTitle">Events and sessions</h3>'
        '<a class="arrow-link" href="events/"><span data-i18n="home.eventsAll">All '
        f"events</span>{ICON_ARROW}</a></div>",
        f'          <ol class="drows" role="list">{"".join(rows)}</ol>',
        *(
            [
                '          <p class="list-sub" data-i18n="home.sessionsTitle">Regular online calls for newcomers</p>',
                f'          <ul class="srows" role="list">{"".join(session_rows)}</ul>',
            ]
            if session_rows
            else []
        ),
        f'          <p class="note">Every event was checked on its official page {checked}. Dates marked '
        "expected follow last year and are not announced yet.</p>",
        "        </div>",
        '        <div class="on-programs">',
        '          <div class="list-title"><h3 class="h4" id="deadlines-title" data-i18n="home.deadlinesTitle">'
        f'Programs and deadlines</h3><a class="arrow-link" href="programs/"><span'
        f"{keyed('home.deadlinesAll', n=len(ctx.programs))}>All {len(ctx.programs)} "
        f"programs</span>{ICON_ARROW}</a></div>",
        *deadlines,
        '          <p class="note">From each program\'s official page. <span class="on-wide">Dashed bars are expected '
        'dates, based on last year.</span><span class="on-narrow">Dates marked expected follow last year.</span></p>',
        "        </div>",
        "      </div>",
        "    </section>",
    ]


def issues_section(ctx: common.Context, counts: dict[str, int]) -> list[str]:
    rows = []
    for issue in fresh_issues(ctx):
        repo = ctx.repositories.get(issue["repo"], {})
        language = repo.get("language", "")
        welcome = (repo.get("welcome") or {}).get("score")
        comments = issue.get("comments", 0)
        labels = "".join(f'<span class="tag">{esc(label)}</span>' for label in issue.get("labels", [])[:2])
        rows.append(
            '<li class="irow">'
            f'<img class="irow-owner" src="https://avatars.githubusercontent.com/{esc(_owner(issue["repo"]))}?s=64" '
            'alt="" width="32" height="32" loading="lazy" decoding="async">'
            f'<div class="irow-main"><p class="irow-title"><a href="{esc(issue["url"])}">{esc(issue["title"])}</a></p>'
            f'<p class="meta irow-meta"><span>{esc(issue["repo"])}</span><span>{_lang_dot(language)}{esc(language)}'
            f"</span><span>{esc(_ago(issue['created'], ctx.today))}</span>"
            f"<span>{esc(_plural(comments, 'comment', 'comments') if comments else 'no comments yet')}</span>"
            + ("<span>maintainer replied</span>" if issue.get("maintainer_replied") else "")
            + "</p></div>"
            f'<div class="irow-side">{f"<span class=welcome>welcome {welcome}</span>" if welcome else ""}'
            f'<span class="irow-labels">{labels}</span></div></li>'
        )
    if not rows:
        return []
    return [
        '    <section class="wrap section" aria-labelledby="fresh-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="fresh-title"><span data-i18n="home.freshTitle1">Fresh beginner issues.</span> '
        '<span class="muted" data-i18n="home.freshTitle2">Opened in the last three weeks, quiet threads, one per '
        "project.</span></h2>",
        f'        <a class="arrow-link" href="{_issue_link({"level": "beginner", "sort": "new"})}">'
        f"<span{keyed('home.freshAll', n=num(counts['beginner']))}>All {num(counts['beginner'])} beginner issues"
        f"</span>{ICON_ARROW}</a>",
        "      </div>",
        f'      <ol class="irows" role="list">{"".join(rows)}</ol>',
        "    </section>",
    ]


def stories_section(stories: dict[str, Any]) -> list[str]:
    items = [s for s in stories.get("stories", []) if s.get("quote")]
    if not items:
        return []
    lead, rest = items[0], items[1:4]

    def who(story: dict[str, Any]) -> str:
        bits = [story.get("country") or story.get("region"), story.get("project")]
        return " · ".join(esc(b) for b in bits if b)

    def avatar(story: dict[str, Any], size: int) -> str:
        url = story.get("person_url", "")
        match = re.match(r"https://github\.com/([A-Za-z0-9-]+)/?$", url)
        if not match:
            initials = "".join(part[0] for part in story["name"].split()[:2])
            return f'<span class="mono-av" aria-hidden="true">{esc(initials)}</span>'
        return (
            f'<img src="https://avatars.githubusercontent.com/{match.group(1)}?s={size * 2}" alt="" width="{size}" '
            f'height="{size}" loading="lazy" decoding="async">'
        )

    rows = "".join(
        f'<li class="story-row">{avatar(s, 40)}<div><q>{esc(s["quote"])}</q>'
        f'<p class="meta">{esc(s.get("quote_attribution") or s["name"])} · {who(s)}</p>'
        f'<a class="story-src" href="{esc(s["story_url"])}">{esc(s["source"])}{ICON_EXTERNAL}</a></div></li>'
        for s in rest
    )
    return [
        '    <section class="wrap section" aria-labelledby="stories-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="stories-title"><span data-i18n="home.storiesTitle1">Everyone started somewhere.'
        f'</span> <span class="muted"{keyed("home.storiesTitle2", n=num(len(stories.get("stories", []))))}>'
        f"{num(len(stories.get('stories', [])))} people on how they got started, from their posts, talks and "
        "interviews.</span></h2>",
        '        <a class="arrow-link" href="stories/"><span data-i18n="home.storiesAll">All '
        f"stories</span>{ICON_ARROW}</a>",
        "      </div>",
        '      <div class="stories">',
        '        <article class="story-lead">',
        f"          <blockquote><p>“{esc(lead['quote'])}”</p></blockquote>",
        f'          <p class="story-then">{esc(lead["summary"])}</p>',
        f'          <div class="person">{avatar(lead, 48)}<div><p class="person-name">{esc(lead["name"])}</p>'
        f'<p class="meta">{who(lead)}</p></div></div>',
        f'          <p class="story-foot meta"><span>{esc(lead["source"])}, {esc(str(lead.get("year", "")))}</span>'
        f'<a class="arrow-link" href="{esc(lead["story_url"])}"><span data-i18n="home.storyRead">Read their '
        f"story</span>{ICON_EXTERNAL}</a></p>",
        "        </article>",
        f'        <ul class="story-list" role="list">{rows}</ul>',
        "      </div>",
        f'      <p class="note">Quotes are word for word from the linked page and were checked on '
        f"{_date(stories.get('checked', ''))}. Summaries are ours.</p>",
        "    </section>",
    ]


WALL_MAX = 95


def community_section(ctx: common.Context, community: dict[str, Any]) -> list[str]:
    stats = community.get("stats", {})
    contributors = [c for c in community.get("contributors", []) if c["login"] != community.get("owner")]
    if not contributors:
        return []
    months = stats.get("new_outside_contributors_per_month", {})
    peak = max(months.values(), default=1) or 1
    bars = "".join(
        f'<li class="bar{" is-now" if index == len(months) - 1 else ""}" style="--h:{value / peak * 100:.1f}%">'
        f"<b>{value}</b><i></i><span>{common.MONTHS[int(month[5:]) - 1]}</span></li>"
        for index, (month, value) in enumerate(months.items())
    )
    photos = set(community.get("photo", []))
    ordered = sorted(contributors, key=lambda c: c["login"] not in photos)
    shown = ordered[:WALL_MAX]
    wall = "".join(
        f'<li><a href="https://github.com/{esc(c["login"])}" title="{esc(c["login"])}">'
        f'<img src="https://avatars.githubusercontent.com/{esc(c["login"])}?s=64" alt="{esc(c["login"])}" '
        'width="32" height="32" loading="lazy" decoding="async"></a></li>'
        for c in shown
    )
    if len(ordered) > len(shown):
        wall += (
            f'<li class="wall-more"><a href="community/">+{num(len(ordered) - len(shown))}'
            f'<span class="visually-hidden"> more, see all {num(len(ordered))} contributors</span></a></li>'
        )
    share = stats.get("share_merged_within_24h")
    sentence = (
        f"{num(stats.get('outside_merged_prs', 0))} pull requests from people outside the project were merged "
        f"since {_date(stats.get('first_merge', ''))}. Half of them within {stats.get('median_merge_minutes')} minutes"
        + (f", and {round(share * 100)}% within a day." if share else ".")
    )
    return [
        '    <section class="wrap section" aria-labelledby="community-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="community-title"><span data-i18n="home.communityTitle1">Radar is built in the '
        "open, "
        "by the people who use it.</span> <span "
        f'class="muted"{keyed("home.communityTitle2", n=num(len(contributors)))}>'
        f"{num(len(contributors))} of them have had pull requests merged. Yours can be next.</span></h2>",
        '        <a class="arrow-link" '
        f'href="{common.REPO_URL}/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22">'
        f'<span data-i18n="home.communityIssues">Good first issues in Radar</span>{ICON_EXTERNAL}</a>',
        "      </div>",
        '      <div class="community">',
        '        <div class="community-figures">',
        f'          <p class="community-line">{sentence}</p>',
        '          <figure class="bars-chart" aria-labelledby="bars-cap">',
        '            <figcaption id="bars-cap" data-i18n="home.barsCaption">New outside contributors each '
        "month</figcaption>",
        f'            <ol class="bars" role="list">{bars}</ol>',
        "          </figure>",
        f'          <p class="note">Counted from the pull requests merged on GitHub, leaving out the owner and bots, '
        f"up to {_date(stats.get('as_of', ''))}.</p>",
        "        </div>",
        f'        <ul class="wall" role="list" aria-label="{num(len(contributors))} contributors">{wall}</ul>',
        "      </div>",
        "    </section>",
    ]


def resources_section(resources: dict[str, Any]) -> list[str]:
    items = resources.get("resources", [])
    if not items:
        return []
    free = sum(1 for r in items if r.get("free", True))
    start = [r for r in items if r.get("category") == "start-here"][:4] or items[:4]
    rows = "".join(
        f'<li class="res"><a class="res-title" href="{esc(r["url"])}">{esc(r["title"])}</a>'
        f'<span class="res-kind meta">{esc(r.get("kind", ""))}</span><p '
        f'class="res-why">{esc(r.get("why", ""))}</p></li>'
        for r in start
    )
    cats = "".join(
        f'<li><a class="chip" href="resources/?category={esc(c["id"])}">{esc(c["label"])}'
        f'<span class="chip-count">{num(c.get("count", 0))}</span></a></li>'
        for c in resources.get("categories", [])
    )
    return [
        '    <section class="wrap section" aria-labelledby="res-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="res-title"><span data-i18n="home.resTitle1">Start here, then keep learning.</span> '
        f'<span class="muted">{num(len(items))} resources we checked, {num(free)} of them free, from Git basics to '
        "running your own project.</span></h2>",
        '        <a class="arrow-link" href="resources/"><span data-i18n="home.resAll">Browse the '
        f"library</span>{ICON_ARROW}</a>",
        "      </div>",
        f'      <ul class="res-grid" role="list">{rows}</ul>',
        f'      <ul class="chips chips-quiet" role="list">{cats}</ul>',
        "    </section>",
    ]


def render(ctx: common.Context) -> bool:
    community = ctx.data("community", {}) or {}
    events = common.upcoming_events(ctx.data("events", []) or [], ctx.today)
    stories = ctx.data("stories", {}) or {}
    resources = ctx.data("resources", {}) or {}
    # The issue figures are the render's headline numbers (radar.headline_numbers), the same ones the
    # README, /stats/, /about/, llms.txt and the feeds print.
    numbers = ctx.headline
    counts = {
        "issues": numbers.get("issues", 0),
        "projects": numbers.get("projects", 0),
        "beginner": numbers.get("beginner", 0),
        "help_wanted": numbers.get("help_wanted", 0),
        "programs": len(ctx.programs),
        "events": len(events),
    }
    ctx.write_site_data(
        "deadlines",
        {
            "generated_at": ctx.generated_at,
            "about": "Upcoming program dates from data/programs.json; each program links its official page.",
            "milestones": common.program_milestones(ctx.programs, ctx.today)[:40],
        },
    )
    body = [
        *hero(ctx, counts, community),
        *paths(ctx),
        *languages(ctx),
        *whats_on(ctx, events),
        *first_pr_path(),
        *issues_section(ctx, counts),
        *stories_section(stories),
        *community_section(ctx, community),
        *resources_section(resources),
        *common.maker_block(ctx, community, slug=SLUG),
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=DESCRIPTION,
            body=body,
            section="home",
            next_kind=None,
            css="home",
            i18n="home",
            early_head=redirect_script(),
            og_description=f"{common.headline_sentence(numbers, when='')}. {DESCRIPTION}" if numbers else None,
            head_extra=[
                '<link rel="stylesheet" href="assets/css/scope.css">',
                '<link rel="alternate" type="application/rss+xml" title="All beginner issues | Open Source Radar" '
                'href="feeds/all.xml">',
                '<link rel="alternate" type="text/markdown" title="Open Source Radar for AI assistants" '
                'href="llms.txt">',
            ],
            authored=True,
            title_key=None,
        ),
    )
    return True
