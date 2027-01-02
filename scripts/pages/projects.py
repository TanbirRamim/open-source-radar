"""/p/<owner>/<repo>/: one small page per project with open beginner issues, plus its README card.

For each project that has at least one free beginner issue in data/issues.json this writes:

    site/p/<owner>/<repo>/index.html   its free beginner issues, merge speed, rules and a README snippet
    site/cards/<owner>/<repo>.svg      a 460x140 card for the project's README (built like the badges)

and site/p/index.html, the list of every project page by language. Paths are lowercase, and a name that
starts with a dot gets a "~" (Pages leaves out dot files), the same rule as the badges (badge_file() in
radar.py).

Every project that ever had a badge keeps a card (names from data/badges.json, written by render_badges()
just before this runs): a card for a project with no open beginner issues says so instead of breaking in
a README. A page link that no longer exists lands on 404.html, which names the project and links to it.

A card carries the day Radar last looked at that project, not the day of the render. A project that a
scan kept on the list without getting to it (radar.carry_over) shows the day of its own last scan, and
its page says so. A card says "no open beginner issues" only when that look found none (ctx.looks).

The pages are lean on purpose (about 900 of them): no page script beyond site.js and one shared stylesheet
(assets/css/projects.css).
"""

from __future__ import annotations

import datetime as dt
import html
import re
import shutil
import urllib.parse
from collections.abc import Sequence
from typing import Any

from . import common
from .common import ICON_ARROW, ICON_EXTERNAL, esc, num

SLUG = "p"
TITLE = "Projects with beginner issues"
LEDE = (
    "Every project on Radar that has a beginner issue nobody has taken yet, with how fast it merges outside pull "
    "requests."
)
CARDS_DIR = "cards"
NAME = re.compile(r"[a-z0-9-]+/[a-z0-9._-]+")
AI_NAMES = {"restricted": "AI use restricted", "disclose": "Disclose AI use", "policy": "Has an AI policy"}


def folder(full_name: str) -> str | None:
    """'Owner/Repo' -> 'owner/repo', or '~.github' for a leading dot; None for a name GitHub wouldn't allow."""
    name = full_name.lower()
    if not NAME.fullmatch(name) or name.split("/")[1] in (".", ".."):
        return None
    owner, repo = name.split("/")
    return f"{owner}/{'~' if repo.startswith('.') else ''}{repo}"


def page_slug(full_name: str) -> str | None:
    """site/<slug>/index.html for a project's page, like 'p/owner/repo'."""
    path = folder(full_name)
    return f"{SLUG}/{path}" if path else None


def card_file(full_name: str) -> str | None:
    path = folder(full_name)
    return f"{CARDS_DIR}/{path}.svg" if path else None


def beginner_counts(issues: list[dict[str, Any]], repositories: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for issue in common.free_beginner_issues(repositories, issues):
        counts[issue["repo"]] = counts.get(issue["repo"], 0) + 1
    return counts


def has_page(name: str, counts: dict[str, int]) -> bool:
    """Whether a project gets a page in this render: it has a free beginner issue and a usable name."""
    return counts.get(name, 0) > 0 and page_slug(name) is not None


# ---- Words and numbers ---------------------------------------------------------------------------


def merge_short(hours: float | None) -> str:
    """Median time to merge, short enough for the card: 'under 1 h', '5 h', '3 days'."""
    if hours is None:
        return ""
    if hours < 1:
        return "under 1 h"
    if hours < 47.5:
        return f"{int(hours + 0.5)} h"
    days = int(hours / 24 + 0.5)
    return f"{days} day{'s' if days != 1 else ''}"


def merge_words(hours: float | None) -> str:
    """Same wording as merge_time_words() in radar.py and mergeWords() in welcoming.js."""
    if hours is None:
        return ""
    if hours < 1:
        return "in under an hour"
    if hours < 23.5:
        count = int(hours + 0.5)
        return f"in about {count} hour{'s' if count != 1 else ''}"
    days = int(hours / 24 + 0.5)
    return f"in about {days} day{'s' if days != 1 else ''}"


def plural(count: int, word: str, many: str | None = None) -> str:
    return f"{num(count)} {word if count == 1 else many or word + 's'}"


def age_words(created: str, today: dt.date) -> str:
    try:
        days = (today - dt.date.fromisoformat(created)).days
    except ValueError:
        return ""
    if days <= 0:
        return "opened today"
    if days == 1:
        return "opened yesterday"
    if days < 14:
        return f"opened {days} days ago"
    if days < 60:
        return f"opened {days // 7} weeks ago"
    if days < 730:
        return f"opened {days // 30} months ago"
    return f"opened {days // 365} years ago"


# ---- The README card -----------------------------------------------------------------------------

CARD_W, CARD_H = 460, 140
CARD_FONT = "Verdana,Geneva,DejaVu Sans,sans-serif"
# Figures in mono, as on the pages (DESIGN.md: "this is a fact from the data").
CARD_MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,DejaVu Sans Mono,monospace"
# Light by default; dark when the reader's system is dark (GitHub shows README images that way).
CARD_STYLE = (
    "<style>"
    ".bg{fill:#FBFAF8;stroke:#DDDAD4}.ink{fill:#1D1C19}.ink2{fill:#53504A}.ink3{fill:#6B675F}"
    ".fig{fill:#0C6A5B}.ring{fill:none;stroke:#0C6A5B}.blip{fill:#96520A}"
    "@media (prefers-color-scheme:dark){.bg{fill:#1A1A17;stroke:#35342F}.ink{fill:#EDEBE6}.ink2{fill:#B6B2A9}"
    ".ink3{fill:#959188}.fig{fill:#5CC2A6}.ring{stroke:#5CC2A6}.blip{fill:#E8A65A}}"
    "</style>"
)


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Rough Verdana width: about 0.62 em a character, wider in bold. Used only to shorten long names."""
    return len(text) * size * (0.68 if bold else 0.62)


def fit(text: str, size: float, room: float, bold: bool = False) -> str:
    if text_width(text, size, bold) <= room:
        return text
    while text and text_width(text + "…", size, bold) > room:
        text = text[:-1]
    return text.rstrip(" ./-_") + "…"


def last_commit(repo: dict[str, Any]) -> tuple[str, dt.date] | None:
    """('Last commit', day), or ('Last push', day) when Radar only has the push date."""
    for label, key in (("Last commit", "committed"), ("Last push", "pushed")):
        when = common.iso(str(repo.get(key) or "")[:10] or None)
        if when:
            return label, when
    return None


def scan_day(repo: dict[str, Any] | None, today: dt.date) -> dt.date:
    """The day of the project's last full scan: its own for a project the last scan did not get to
    (``scanned_at``, see radar.carry_over), else the day the list was last checked."""
    return common.iso(str((repo or {}).get("scanned_at") or "")[:10] or None) or today


def card_svg(
    name: str,
    repo: dict[str, Any] | None,
    beginner: int,
    checked: dt.date | None,
    help_wanted: int = 0,
    *,
    found_none: bool = True,
) -> str:
    """The README card: radar mark, project name, open beginner issues, median merge time and the date.

    With no merged outside pull request to time, the card shows help wanted issues or the last commit
    instead of a zero (a maintainer won't keep a card that says 0). A busy project Radar read only in
    part, or one that closes pull requests without GitHub's merge button, gets no merge claim at all.
    A project that left the list (repo is None) keeps its card. It says the project has no open beginner
    issues on Radar right now when Radar's last look found none (``found_none``), and only that it is not
    on the list when Radar can't tell. ``checked`` is the day of that look, or None when there is no
    record of one. Static SVG, no script, a <title> and role="img", light and dark.
    """
    hours = common.merge_time(repo)
    welcome = (repo or {}).get("welcome")
    label = esc(fit(name, 17, CARD_W - 40, bold=True))
    date = common.day(checked, year=True) if checked else ""
    figures: list[tuple[str, str]] = []
    if repo is None:
        summary = "no open beginner issues on Radar right now" if found_none else "not on Radar's list right now"
    else:
        figures.append((num(beginner), "beginner issue" if beginner == 1 else "beginner issues"))
        if hours is not None:
            figures.append((merge_short(hours), "median merge time"))
        elif help_wanted:
            figures.append((num(help_wanted), "help wanted issue" if help_wanted == 1 else "help wanted issues"))
        elif repo and (commit := last_commit(repo)):
            shown_year = checked.year if checked else commit[1].year
            figures.append((common.day(commit[1], year=commit[1].year != shown_year), commit[0].lower()))
        if welcome:
            figures.append((f"{welcome['score']} of 100", "welcoming score"))
        summary = plural(beginner, "open beginner issue")
        if hours is not None:
            summary += f", outside pull requests merged in a median of {merge_short(hours)}"
        elif common.none_merged(repo):
            # Only from a full read of the 90 days: a partial one can't say "none".
            summary += ", no outside pull requests merged in 90 days"
        if welcome:
            summary += f", welcoming score {welcome['score']} of 100"
    title = esc(f"{name} on Open Source Radar: {summary}." + (f" Checked {date}." if date else ""))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_W}" height="{CARD_H}" '
        f'viewBox="0 0 {CARD_W} {CARD_H}" role="img" aria-label="{title}">',
        f"<title>{title}</title>",
        CARD_STYLE,
        f'<rect class="bg" x="0.5" y="0.5" width="{CARD_W - 1}" height="{CARD_H - 1}" rx="10"/>',
        '<g class="ring" stroke-width="1.5"><circle cx="27" cy="27" r="8"/><circle cx="27" cy="27" r="4"/></g>',
        '<circle class="blip" cx="27" cy="27" r="1.75"/>',
        f'<g font-family="{CARD_FONT}">',
        '<text class="ink2" x="42" y="31" font-size="12">Open Source Radar</text>',
        *(
            [f'<text class="ink3" x="{CARD_W - 20}" y="31" font-size="11" text-anchor="end">checked {esc(date)}</text>']
            if date
            else []
        ),
        f'<text class="ink" x="20" y="66" font-size="17" font-weight="bold">{label}</text>',
    ]
    if figures:
        column = (CARD_W - 40) / len(figures)
        for index, (value, words) in enumerate(figures):
            x = round(20 + index * column)
            parts.append(
                f'<text class="fig" x="{x}" y="104" font-family="{CARD_MONO}" font-size="22" font-weight="bold">'
                f"{esc(value)}</text>"
            )
            parts.append(f'<text class="ink2" x="{x}" y="124" font-size="11">{esc(fit(words, 11, column - 8))}</text>')
    else:
        words = "No open beginner issues on Radar right now." if found_none else "Not on Radar's list right now."
        parts.append(f'<text class="ink2" x="20" y="104" font-size="13">{esc(words)}</text>')
        parts.append('<text class="ink3" x="20" y="124" font-size="11">radar.tanbirramim.com</text>')
    parts += ["</g>", "</svg>", ""]
    return "".join(parts[:-1]) + "\n"


def render_cards(
    site: Any,
    names: list[str],
    repositories: dict[str, Any],
    counts: dict[str, int],
    checked: dt.date,
    help_wanted: dict[str, int] | None = None,
    looks: dict[str, tuple[str, bool]] | None = None,
) -> int:
    """site/cards/<owner>/<repo>.svg for every listed project and every name that ever had a badge.

    ``checked`` is the day the list was last checked. ``looks`` has, for a project that is not on the list,
    the day Radar last looked at it and whether it found nothing to list (radar.last_looks)."""
    base = site / CARDS_DIR
    if base.exists():
        shutil.rmtree(base)
    by_lower = {name.lower(): name for name in repositories}
    wanted = {name.lower(): name for name in names}
    wanted.update(by_lower)
    written = 0
    for key in sorted(wanted):
        path = card_file(key)
        if not path:
            continue
        real = by_lower.get(key)
        repo = repositories.get(real) if real else None
        target = site / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if repo is None:
            day, found_none = (looks or {}).get(key) or (None, False)
            svg = card_svg(wanted[key], None, 0, common.iso(day), found_none=found_none)
        else:
            svg = card_svg(real, repo, counts.get(real, 0), scan_day(repo, checked), (help_wanted or {}).get(real, 0))
        target.write_text(svg, encoding="utf-8")
        written += 1
    return written


# ---- The project page ----------------------------------------------------------------------------


def _issue_row(issue: dict[str, Any], today: dt.date) -> str:
    number = issue.get("number") or str(issue.get("url") or "").rstrip("/").rsplit("/", 1)[-1]
    title = " ".join(str(issue.get("title") or "").split()) or f"Issue #{number}"
    meta = [f"#{esc(number)}"]
    created = issue.get("created") or ""
    if created:
        meta.append(f'<time datetime="{esc(created)}">{esc(age_words(created, today))}</time>')
    comments = issue.get("comments") or 0
    meta.append("no comments yet" if not comments else plural(comments, "comment"))
    tags = []
    if issue.get("maintainer_replied"):
        tags.append('<span class="tag tag-online">Maintainer replied</span>')
    return (
        '        <li class="pj-issue">'
        f'<a href="{esc(issue["url"])}" class="pj-issue-title">{esc(title)}</a>'
        # The dot ends the item before it, so a wrapped line never starts with one.
        f'<p class="pj-issue-meta">{"".join(f"<span>{m}&nbsp;·</span>" for m in meta[:-1])}<span>{meta[-1]}</span>'
        f"{''.join(tags)}</p></li>"
    )


def _facts(name: str, repo: dict[str, Any], beginner: int, help_wanted: int, up: str, ranked: bool) -> list[str]:
    stats = repo.get("external_prs") or {}
    merged = stats.get("merged_in_window") or 0
    opened = stats.get("created_in_window") or 0
    hours = common.merge_time(repo)
    authors = stats.get("outside_authors")
    by = f", from {plural(authors, 'person', 'people')}" if isinstance(authors, int) and authors else ""
    once = " Each person counts once." if "typical_merge_hours" in stats else ""
    gap = common.merge_gap_words(repo)
    rows = [
        (
            "Free beginner issues",
            num(beginner),
            plural(help_wanted, "help wanted issue") + " as well" if help_wanted else "",
        )
    ]
    if gap:
        # Partial or unmeasurable: say what Radar knows, never a rate, a median or "none merged".
        rows.append(("Median merge time", "Not measured", gap))
    elif hours is not None:
        note = (
            f"For pull requests from outside the team: {num(merged)} of the {num(opened)} opened in 90 days "
            f"{'was' if merged == 1 else 'were'} merged{by}.{once}"
        )
        rows.append(("Median merge time", merge_short(hours), note))
    elif common.none_merged(repo):
        note = f"None of the {num(opened)} pull requests from outside the team in 90 days was merged."
        rows.append(("Median merge time", "None in 90 days", note))
    elif common.rarely_merged(repo):
        rows.append(("Merged in 90 days", f"{num(merged)} of {num(opened)}", "Pull requests from outside the team."))
    elif not opened:
        rows.append(("Median merge time", "Not enough pull requests", "None from outside the team in 90 days."))
    # Otherwise too few people are behind it to say anything, so the page doesn't.
    welcome = repo.get("welcome")
    if welcome:
        link = f"{up}welcoming/?{urllib.parse.urlencode({'repo': name})}" if ranked else ""
        more = f'<a href="{esc(link)}">How it adds up</a>' if link else "Merge rate, speed, replies, commits, guide."
        rows.append(("Welcoming score", f"{welcome['score']} of 100", more))
    commit = last_commit(repo)
    if commit:
        rows.append((commit[0], common.day(commit[1], year=True), ""))
    out = ['      <dl class="pj-facts">']
    for label, value, note in rows:
        note_html = f'<span class="pj-fact-note">{note if "<a " in note else esc(note)}</span>' if note else ""
        # A figure is a fact from the data, in mono; words in its place ("None in 90 days") read as words.
        empty = " is-empty" if not any(ch.isdigit() for ch in value) else ""
        out.append(
            f'        <div class="pj-fact"><dt>{esc(label)}</dt><dd><span class="pj-fact-value{empty}">{esc(value)}'
            f"</span>{note_html}</dd></div>"
        )
    out.append("      </dl>")
    return out


def _rules(repo: dict[str, Any]) -> list[str]:
    policy = repo.get("policy") or {}
    chips = []
    url = repo.get("url") or ""
    if repo.get("pr_access") == "team":
        chips.append('<li><span class="tag">Join the team first</span></li>')
    if repo.get("guide"):
        chips.append(f'<li><a class="chip" href="{esc(repo["guide"])}">Contributing guide{ICON_EXTERNAL}</a></li>')
    if policy.get("cla"):
        chips.append('<li><span class="tag">Asks for a CLA</span></li>')
    if policy.get("dco"):
        chips.append('<li><span class="tag">Asks for a DCO sign-off</span></li>')
    if policy.get("ai") in AI_NAMES:
        label = AI_NAMES[policy["ai"]]
        if policy.get("ai_file") and url:
            href = f"{url}/blob/HEAD/{policy['ai_file']}"
            chips.append(f'<li><a class="chip" href="{esc(href)}">{label}{ICON_EXTERNAL}</a></li>')
        else:
            chips.append(f'<li><span class="tag">{label}</span></li>')
    if not chips:
        return []
    return [f'      <ul class="chips pj-rules" aria-label="Project rules">{"".join(chips)}</ul>']


def _team_first_note(repo: dict[str, Any]) -> list[str]:
    """For a project that takes pull requests only from its own team: say so before the reader picks an issue."""
    if repo.get("pr_access") != "team":
        return []
    how = (
        f'<a href="{esc(repo["guide"])}">Its contributing guide says how</a>.'
        if repo.get("guide")
        else "Its contributing guide says how."
    )
    return [
        '      <p class="note">Only this project\'s own team can open pull requests, so join the team before you '
        f"pick an issue. {how}</p>"
    ]


def snippet(name: str) -> tuple[str, str]:
    path = folder(name) or ""
    image = f"{common.SITE_URL}{CARDS_DIR}/{path}.svg"
    link = f"{common.SITE_URL}{SLUG}/{path}/"
    alt = f"{name} on Open Source Radar"
    return (
        f"[![{alt}]({image})]({link})",
        f'<a href="{link}"><img src="{image}" alt="{alt}" width="460" height="140"></a>',
    )


def summary_sentence(name: str, repo: dict[str, Any], beginner: int, help_wanted: int, today: dt.date) -> str:
    """One plain sentence of facts from the data, that a reader or an assistant can quote as it is."""
    language = repo.get("language") or ""
    stars = repo.get("stars")
    what = f"{name} is " + (f"a {language} project" if language else "a project")
    if stars:
        what += f" with {num(stars)} stars on GitHub"
    sentence = f"{what}. On {common.day(today, year=True)} it had {plural(beginner, 'free beginner issue')}"
    if help_wanted:
        sentence += f" and {plural(help_wanted, 'help wanted issue')}"
    sentence += " that nobody had claimed."
    stats = common.merge_figures(repo)
    merged, opened = stats.get("merged_in_window") or 0, stats.get("created_in_window") or 0
    hours = common.merge_time(repo)
    if hours is not None and opened:
        were = "was" if merged == 1 else "were"
        sentence += (
            f" Of the {num(opened)} pull requests people outside the team opened in the last 90 days, "
            f"{num(merged)} {were} merged. For those, the typical wait was {merge_short(hours)}."
        )
    elif common.rarely_merged(repo):
        sentence += (
            f" Of the {num(opened)} pull requests people outside the team opened in the last 90 days, "
            f"{num(merged)} {'was' if merged == 1 else 'were'} merged."
        )
    return sentence


# Emoji and other pictographs copied from a GitHub description read as noise in a search result.
PICTOGRAPHS = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d]+")


def meta_description(name: str, repo: dict[str, Any], beginner: int) -> str:
    """The search result line: the count, then the project's own words, or its facts when it has none."""
    text = f"{plural(beginner, 'free beginner issue')} in {name}"
    description = " ".join(PICTOGRAPHS.sub("", str(repo.get("description") or "")).split())
    if description:
        return f"{text}: {common_shorten(description, 110)}"
    language, stars = repo.get("language") or "", repo.get("stars")
    if language or stars:
        text += (
            ", a" + (f" {language}" if language else "") + " project" + (f" with {num(stars)} stars" if stars else "")
        )
    hours = common.merge_time(repo)
    if hours is not None:
        text += f". When outside pull requests get merged, it's usually {merge_words(hours)}"
    return text + ". Checked against GitHub through the day by Open Source Radar."


def page_title(name: str) -> str:
    """'owner/repo good first issues | Open Source Radar', or '| Radar' when the full one is too long."""
    title = f"{name} good first issues | Open Source Radar"
    return title if len(title) <= TITLE_LIMIT else f"{name} good first issues | Radar"


TITLE_LIMIT = 65
MORE_PROJECTS = 6
# A page with one free issue is thin and often gone in a day or two (the issue gets claimed). It stays up and
# linked for readers, but asks search engines not to index it and is left out of the sitemap and IndexNow.
MIN_INDEXED = 2
NOINDEX = '<meta name="robots" content="noindex">'


def more_projects(
    ctx: common.Context, name: str, repo: dict[str, Any], others: list[str], counts: dict[str, int], up: str
) -> list[str]:
    """Other project pages in the same language, and that language's beginner page.

    The language's projects stand in a ring, most welcoming first, and each page links the next few in it,
    so every project page gets links from its neighbours (not only the top few from everyone).
    """
    language = repo.get("language") or ""
    if not language:
        return []

    def rank(other: str) -> tuple[int, int, str]:
        score = (ctx.repositories[other].get("welcome") or {}).get("score") or 0
        return (-score, -counts.get(other, 0), other.lower())

    ring = sorted({o for o in others if ctx.repositories[o].get("language") == language} | {name}, key=rank)
    at = ring.index(name)
    picks = [ring[(at + step) % len(ring)] for step in range(1, min(MORE_PROJECTS, len(ring) - 1) + 1)]
    language_slug = ctx.beginner_pages.get(language)
    if not picks and not language_slug:
        return []
    out = [
        '    <section class="wrap section pj-more" aria-labelledby="pj-more-title">',
        f'      <h2 class="h3 list-title" id="pj-more-title">More {esc(language)} projects '
        '<span class="muted">with beginner issues</span></h2>',
    ]
    if picks:
        out += [
            '      <ul class="pj-index" role="list">',
            *(
                f'        <li><a href="{up}{esc(page_slug(other) or "")}/">{esc(other)}</a>'
                f'<span class="meta">{plural(counts.get(other, 0), "issue")}</span></li>'
                for other in picks
            ),
            "      </ul>",
        ]
    if language_slug:
        out.append(
            f'      <p><a class="arrow-link" href="{up}beginner/{esc(language_slug)}/">All {esc(language)} good first '
            f"issues{ICON_ARROW}</a></p>"
        )
    out.append("    </section>")
    return out


def project_page(
    ctx: common.Context,
    name: str,
    repo: dict[str, Any],
    issues: list[dict[str, Any]],
    help_wanted: int,
    ranked: bool,
    others: Sequence[str] = (),
    counts: dict[str, int] | None = None,
) -> str:
    slug = page_slug(name) or ""
    up = common.up_for(slug)
    owner, short = name.split("/", 1)
    beginner = len(issues)
    description = " ".join(str(repo.get("description") or "").split())
    language = repo.get("language") or ""
    issues_link = f"{up}issues/?{urllib.parse.urlencode({'repo': name})}"
    markdown, html_snippet = snippet(name)
    checked = common.day(ctx.today, year=True)
    # The last scan did not get to this project: its issues were looked up by number like the rest, but
    # nobody has looked for new ones since its own scan.
    own_scan = ""
    if repo.get("scanned_at"):
        scanned = scan_day(repo, ctx.today)
        own_scan = (
            f'Radar last read this project\'s full issue list on <time datetime="{scanned.isoformat()}">'
            f"{common.day(scanned, year=True)}</time>. An issue opened since then is not here yet. "
        )
    summary = summary_sentence(name, repo, beginner, help_wanted, ctx.today)
    # The card carries a merge time only when Radar measured one (see card_svg).
    speed = " and how fast you merge outside pull requests" if common.merge_time(repo) is not None else ""
    meta_bits = [b for b in (language, f"{num(repo['stars'])} stars" if repo.get("stars") else "") if b]
    head = [
        '    <header class="page-head wrap pj-head">',
        f'      <h1 class="page-title pj-title"><span class="muted">{esc(owner)}/</span><wbr>{esc(short)}</h1>',
        *([f'      <p class="pj-meta">{esc(" · ".join(meta_bits))}</p>'] if meta_bits else []),
        *([f'      <p class="lede quoted">{esc(common_shorten(description, 220))}</p>'] if description else []),
        '      <p class="pj-links">'
        f'<a class="btn btn-primary btn-sm" href="{esc(repo.get("url") or "https://github.com/" + name)}">'
        f"Open on GitHub{ICON_EXTERNAL}</a> "
        f'<a class="arrow-link" href="{esc(issues_link)}">See them in the issue list{ICON_ARROW}</a> '
        f'<a class="arrow-link" href="{up}{SLUG}/">All project pages{ICON_ARROW}</a></p>',
        "    </header>",
    ]
    body = [
        *head,
        '    <section class="wrap pj-summary" aria-label="At a glance">',
        f'      <p class="soft pj-answer" id="answer">{esc(summary)}</p>',
        *_facts(name, repo, beginner, help_wanted, up, ranked),
        *_rules(repo),
        "    </section>",
        '    <section class="wrap section pj-list" aria-labelledby="pj-issues">',
        f'      <h2 class="h3 list-title" id="pj-issues">{plural(beginner, "free beginner issue")}</h2>',
        '      <ul class="pj-issues" role="list">',
        *(_issue_row(issue, ctx.today) for issue in issues),
        "      </ul>",
        *_team_first_note(repo),
        '      <p class="note">Open, nobody assigned, no linked pull request and no recent claim comment when '
        f'Radar last checked, on <time datetime="{ctx.today.isoformat()}">{checked}</time>. {own_scan}Say you '
        f'are on it before you start: <a href="{up}first-pr/">your first PR, step by step</a>.</p>',
        "    </section>",
        '    <section class="wrap section pj-card" aria-labelledby="pj-card-title">',
        '      <h2 class="h3" id="pj-card-title">Add this card to your README '
        '<span class="muted">if you maintain it</span></h2>',
        f'      <p class="soft">It shows your free beginner issues{speed}, '
        "and it updates by itself. When there are no beginner issues left it says so, so it never breaks.</p>",
        f'      <img class="pj-card-img" src="{up}{card_file(name)}" width="460" height="140" '
        f'alt="The Open Source Radar card for {esc(name)}" loading="lazy" decoding="async">',
        '      <div class="pj-snippets">',
        *(
            f'        <div class="pj-snippet"><label class="field"><span>{label}</span>'
            f'<textarea id="pj-{key}" rows="{rows}" readonly spellcheck="false">{html.escape(text, quote=False)}'
            f'</textarea></label><button type="button" class="btn btn-quiet btn-sm" data-copy-from="pj-{key}">'
            f"Copy {label}</button></div>"
            for key, label, text, rows in (("md", "Markdown", markdown, 4), ("html", "HTML", html_snippet, 6))
        ),
        "      </div>",
        f'      <p class="note">The small one-line badge is on <a href="{up}badge/">For maintainers</a>.</p>',
        "    </section>",
        *more_projects(ctx, name, repo, list(others), counts or {}, up),
    ]
    url = f"{common.SITE_URL}{slug}/"
    source: dict[str, Any] = {
        "@type": "SoftwareSourceCode",
        "name": name,
        "codeRepository": repo.get("url") or f"https://github.com/{name}",
    }
    if language:
        source["programmingLanguage"] = language
    if description:
        source["description"] = common_shorten(description, 300)
    return common.document(
        slug=slug,
        title=page_title(name),
        description=meta_description(name, repo, beginner),
        # 890 of these pages ship on every deploy, so their own markup goes out without indentation.
        body=[line.lstrip() for line in body],
        section="issues",
        next_kind="project",
        css="projects",
        html_attrs="data-i18n-fragments",
        breadcrumbs=[
            ("Open Source Radar", common.SITE_URL),
            (TITLE, f"{common.SITE_URL}{SLUG}/"),
            (name, url),
        ],
        page_extra={"about": source, "dateModified": ctx.generated_at},
        head_extra=[] if indexed(beginner) else [NOINDEX],
    )


def indexed(beginner: int) -> bool:
    """Whether a project page with this many free beginner issues goes in search and the sitemap."""
    return beginner >= MIN_INDEXED


def common_shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut[: cut.rindex(" ")]
    return cut.rstrip(" ,;:-(") + "…"


def index_page(ctx: common.Context, names: list[str], counts: dict[str, int]) -> str:
    """site/p/index.html: every project page, grouped by language, most beginner issues first."""
    by_language: dict[str, list[str]] = {}
    for name in names:
        by_language.setdefault(ctx.repositories[name].get("language") or "Other", []).append(name)
    # Most projects first: the chips show project counts, so their order follows the number shown.
    order = sorted(
        by_language,
        key=lambda lang: (-len(by_language[lang]), -sum(counts[n] for n in by_language[lang]), lang.lower()),
    )
    # The figures are radar.headline_numbers(), the ones the home page, the README and the report quote.
    numbers = ctx.headline or {
        "beginner": sum(counts[name] for name in names),
        "beginner_projects": len(names),
    }
    body = [
        *common.page_head(TITLE, LEDE),
        '    <section class="wrap pj-index-intro">',
        f'      <p class="soft">{common.headline_sentence(numbers, when="")}, '
        f'checked on <time datetime="{ctx.today.isoformat()}">{common.day(ctx.today, year=True)}</time>. '
        "Each page has the project's open beginner issues and a card its maintainers can add to their README.</p>",
        '      <ul class="chips pj-jump" aria-label="Languages">'
        + "".join(
            f'<li><a class="chip" href="#{esc(slugify(lang))}">{esc(lang)} '
            f'<span class="chip-count">{num(len(by_language[lang]))}</span></a></li>'
            for lang in order
        )
        + "</ul>",
        "    </section>",
    ]
    for lang in order:
        rows = sorted(by_language[lang], key=lambda n: (-counts[n], n.lower()))
        body += [
            f'    <section class="wrap section pj-lang" aria-labelledby="{esc(slugify(lang))}">',
            f'      <h2 class="h3 list-title" id="{esc(slugify(lang))}">{esc(lang)} '
            f'<span class="muted">{plural(len(rows), "project")}</span></h2>',
            '      <ul class="pj-index" role="list">',
            *(
                f'        <li><a href="{esc(folder(name) or "")}/">{esc(name)}</a>'
                f'<span class="meta">{num(counts[name])}<span class="visually-hidden"> free beginner '
                f"issue{'s' if counts[name] != 1 else ''}</span></span></li>"
                for name in rows
            ),
            "      </ul>",
            "    </section>",
        ]
    return common.document(
        slug=SLUG,
        title=TITLE,
        description=f"{num(numbers['beginner_projects'])} open source projects with free beginner issues, each with "
        "its own page and README card.",
        body=body,
        section="issues",
        next_kind="project",
        css="projects",
        html_attrs="data-i18n-fragments",
    )


def slugify(text: str) -> str:
    """'C++' -> 'lang-cpp', 'C#' -> 'lang-csharp', 'F#' -> 'lang-fsharp': distinct ids for distinct names."""
    text = text.lower().replace("++", "pp").replace("+", "plus").replace("#", "sharp")
    return "lang-" + (re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "other")


def render(ctx: common.Context) -> list[str]:
    """Write the project pages, the index and the cards. Returns the slugs that go in the sitemap."""
    base = ctx.site / SLUG
    if base.exists():
        shutil.rmtree(base)
    counts = beginner_counts(ctx.issues, ctx.repositories)
    names = ctx.data("badges", [])
    by_repo: dict[str, list[dict[str, Any]]] = {}
    help_wanted: dict[str, int] = {}
    for issue in common.free_beginner_issues(ctx.repositories, ctx.issues):
        by_repo.setdefault(issue["repo"], []).append(issue)
    for issue in ctx.issues:
        if issue.get("level") != "beginner" and issue.get("repo"):
            help_wanted[issue["repo"]] = help_wanted.get(issue["repo"], 0) + 1
    render_cards(
        ctx.site, names if isinstance(names, list) else [], ctx.repositories, counts, ctx.today, help_wanted, ctx.looks
    )
    ranked = ctx.exists("welcoming/index.html")
    pages = sorted((name for name in by_repo if has_page(name, counts)), key=str.lower)
    if not pages:
        return []
    written = []
    for name in pages:
        rows = sorted(by_repo[name], key=lambda i: (i.get("created") or "", i.get("number") or 0), reverse=True)
        slug = page_slug(name) or ""
        ctx.write_page(
            slug,
            project_page(ctx, name, ctx.repositories[name], rows, help_wanted.get(name, 0), ranked, pages, counts),
        )
        # Only the pages search engines may index go back for the sitemap (and so for IndexNow).
        if indexed(len(rows)):
            written.append(slug)
    ctx.write_page(SLUG, index_page(ctx, pages, counts))
    return [SLUG, *written]
