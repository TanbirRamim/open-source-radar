"""Shared helpers for the page renderers in scripts/pages/ (stdlib only).

``Context`` carries what every renderer needs; ``document()`` wraps a page body in the shared shell:
<head> with meta tags and the chrome head marker, the header marker, <main>, "What next" and footer.
``scripts/chrome.py`` fills the markers in at the end of ``radar.py render``.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chrome

SITE_URL = "https://radar.tanbirramim.com/"
REPO_URL = "https://github.com/TanbirRamim/open-source-radar"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


@dataclass
class Context:
    """What a page renderer gets from ``radar.py render``.

    ``generated_at`` is when the list was last checked against GitHub: the scan, or the recheck after it.
    ``today`` is that day (UTC), so a render of the same data and taken list always gives the same
    pages. Browsers re-check dates against their own clock (assets/site.js ``data-until``).
    """

    root: Path
    generated_at: str
    repositories: dict[str, Any] = field(default_factory=dict)
    issues: list[dict[str, Any]] = field(default_factory=list)
    programs: list[dict[str, Any]] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    # Folders under site/ with an index.html when the renderers run (beginner/<slug>/ and so on).
    beginner_pages: dict[str, str] = field(default_factory=dict)
    # radar.headline_numbers(): the figures every page quotes, so no page counts for itself.
    headline: dict[str, Any] = field(default_factory=dict)
    # The laid-out Radar scope (scripts/scope.py), or None when the render did not build one.
    scope: Any = None
    # radar.last_looks(): for a project that is not on the list, the day Radar last looked at it and
    # whether it found nothing to list, by lowercased name.
    looks: dict[str, tuple[str, bool]] = field(default_factory=dict)
    # radar.listing_rules(): what /add/ checks a project against in the browser.
    listing_rules: dict[str, Any] = field(default_factory=dict)
    # When the scan behind the data finished, if the caller knows. Later than generated_at for a scan that
    # kept projects it did not get to, until the first recheck of it (radar.without_taken).
    scanned_at: str = ""
    today: dt.date = field(init=False)

    def __post_init__(self) -> None:
        self.today = dt.date.fromisoformat(self.generated_at[:10])

    @property
    def site(self) -> Path:
        return self.root / "site"

    def data(self, name: str, default: Any = None) -> Any:
        """data/<name>.json from the repository, or ``default`` when it is missing."""
        path = self.root / "data" / f"{name}.json"
        if not path.is_file():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    def write_site_data(self, name: str, payload: Any) -> Path:
        """site/data/<name>.json, compact, for the browser (and for anyone reusing the data)."""
        path = self.site / "data" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return path

    def write_page(self, slug: str, text: str) -> Path:
        path = self.site / slug / "index.html" if slug else self.site / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    def exists(self, rel: str) -> bool:
        return (self.site / rel).is_file()


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def num(value: int) -> str:
    return f"{value:,}"


def merge_figures(repo: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """A project's outside pull request figures when a page may state them, else an empty mapping.

    Radar reads up to 500 pull requests per project. For a busier one the read is partial
    (``capped``), so its counts are a floor. A project that closes pull requests without GitHub's
    merge button (``lands_elsewhere``) shows no merges at all, and one that takes pull requests from
    its own team only (``pr_access``) has none from outside to count. From none of these may a page
    state a merge rate, a median or "none merged": merge_gap_words() says what is known instead.
    """
    stats = (repo or {}).get("external_prs") or {}
    unmeasured = stats.get("capped") or stats.get("lands_elsewhere") or (repo or {}).get("pr_access") == "team"
    return {} if unmeasured else stats


# People outside the team a statement about merging needs behind it. One or two are regulars, not a pattern.
MIN_PEOPLE = 3
# "Rarely merged": at most this share of what people outside the team opened was merged, and at most this share
# of those people got one in, each with one more added. The counts miss a change that a team landed by hand, and
# one of those must not make the words false. So they need at least 20 pull requests from 20 people.
# mayCallRarelyMerged() in pick.js has the same rule.
RARE_SHARE = 0.05


def merge_time(repo: Mapping[str, Any] | None) -> float | None:
    """Hours a merged pull request from outside the team typically took, or None.

    It says nothing about those that were not merged, so a page that states it has to say "merged" with
    it. Every page and card takes the time from here. Each person counts once, and it takes MIN_PEOPLE of
    them (``typical_merge_hours``). Data from before OUTSIDE_PR_RULES 3 has the median over pull
    requests only, and keeps showing that one until the next refresh counts everything again.
    """
    stats = merge_figures(repo)
    if "typical_merge_hours" in stats:
        return stats["typical_merge_hours"]
    return stats.get("median_time_to_merge_hours")


def counted_by(repositories: Mapping[str, Any]) -> str:
    """How the outside pull request figures in this data were counted, for a page that explains them.

    "person": every project under OUTSIDE_PR_RULES 3 or later. "pull": none of them. "both": some, because a
    project keeps its figures until Radar counts it again. Then a page may only say what is true for both.
    """
    figures = [stats for repo in repositories.values() if (stats := (repo or {}).get("external_prs"))]
    new = sum("typical_merge_hours" in stats for stats in figures)
    return "pull" if not new else "person" if new == len(figures) else "both"


def none_merged(repo: Mapping[str, Any] | None) -> bool:
    """True when a page may say that no pull request from outside was merged in the 90 days.

    That needs MIN_PEOPLE who tried, too: a pull request or two that nobody merged says nothing. Figures from
    before OUTSIDE_PR_RULES 3 don't know how many tried, so no page says it until the project is counted again.
    """
    stats = merge_figures(repo)
    if stats.get("merged_in_window") or not stats.get("created_in_window"):
        return False
    return (stats.get("outside_openers") or 0) >= MIN_PEOPLE


def rarely_merged(repo: Mapping[str, Any] | None) -> bool:
    """True when RARE_SHARE or less of the pull requests and of the people got in, even with one more of each."""
    stats = merge_figures(repo)
    merged, people, tried = (stats.get(key) or 0 for key in ("merged_in_window", "outside_authors", "outside_openers"))
    return (
        min(merged, people) > 0  # Nothing merged has words of its own: none_merged().
        and merged + 1 <= RARE_SHARE * stats["created_in_window"]
        and people + 1 <= RARE_SHARE * tried
    )


def merge_gap_words(repo: Mapping[str, Any] | None) -> str:
    """Why a project has no merge figures, in words a maintainer would call fair, or "" when it has them."""
    if (repo or {}).get("pr_access") == "team":
        return "Only this project's own team can open pull requests, so there are none from outside to measure."
    stats = (repo or {}).get("external_prs") or {}
    capped = bool(stats.get("capped"))
    # Data from before Radar stored how much it read: one page of 100.
    read = stats.get("read") or 100
    elsewhere = stats.get("lands_elsewhere")
    if elsewhere is True:
        # From the list in config.toml.
        return "Changes from outside can land here without GitHub's merge button, so Radar can't measure merges here."
    if elsewhere:
        counts = f": {num(elsewhere['closed'])} closed and {num(elsewhere['merged'])} merged " + (
            f"among the {num(read)} Radar read" if capped else "in the last 90 days"
        )
        return (
            f"Pull requests here get closed, not merged with GitHub's button{counts}. Projects that review "
            "changes somewhere else work this way, so Radar can't measure merges here."
        )
    if not capped:
        return ""
    total = stats.get("total")
    volume = num(total) if isinstance(total, int) and total > read else f"{num(read)} or more"
    words = (
        f"A busy project: {volume} pull requests in the last 90 days. Radar read {num(read)} of them, "
        "so it has no merge rate or merge time for it."
    )
    merged = stats.get("merged_in_window") or 0
    if merged:
        words += f" At least {num(merged)} of them came from outside the team and got merged."
    return words


def free_beginner_issues(repositories: Mapping[str, Any], issues: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The issues Radar calls "free beginner issues": listed, beginner label, project in the scan.

    radar.headline_numbers() counts these, and the project pages, the README cards, the yearly report and
    the daily snapshot pick them with this same test, so no surface counts a different set.
    """
    return [issue for issue in issues if issue.get("level") == "beginner" and issue.get("repo") in repositories]


def startable_issues(repositories: Mapping[str, Any], issues: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The listed issues without those of projects that take pull requests only from their own team.

    Such a project stays on /issues/, where its cards say "Join the team first". Lists of things to start
    on today (the home page, the feeds, the /beginner/ pages) leave it out.
    """
    return [issue for issue in issues if (repositories.get(issue.get("repo")) or {}).get("pr_access") != "team"]


def headline_sentence(numbers: Mapping[str, Any], *, when: str = "text") -> str:
    """'2,018 free beginner issues in 890 projects, checked 25 Dec 2026, 22:54 UTC', the same everywhere.

    ``when`` picks the date: "text" (day and time), "day" ("25 Dec") or "" (no date).
    """
    issues = "free beginner issue" if numbers["beginner"] == 1 else "free beginner issues"
    projects = "project" if numbers["beginner_projects"] == 1 else "projects"
    sentence = f"{numbers['beginner']:,} {issues} in {numbers['beginner_projects']:,} {projects}"
    if when == "text":
        sentence += f", checked {numbers['checked_text']}"
    elif when == "day":
        sentence += f", checked {numbers['checked_day']}"
    return sentence


def headline_paragraph(numbers: Mapping[str, Any], *, bold: bool = False) -> str:
    """The full line of figures for the README, the issue index and llms.txt (``bold``: Markdown bold numbers)."""

    def b(value: int) -> str:
        return f"**{value:,}**" if bold else f"{value:,}"

    return (
        f"{b(numbers['beginner'])} free beginner issues in {b(numbers['beginner_projects'])} projects. "
        f"Counting help wanted too, {b(numbers['issues'])} open, unclaimed issues in {b(numbers['projects'])} "
        f"projects. Checked {numbers['checked_text']}."
    )


def day(value: dt.date, *, year: bool = False) -> str:
    text = f"{value.day} {MONTHS[value.month - 1]}"
    return f"{text} {value.year}" if year else text


def day_range(start: dt.date, end: dt.date | None) -> str:
    """'16 Jan', '16-17 Jan' or '30 Jan - 2 Feb', written with an en dash (only between numbers)."""
    if not end or end == start:
        return day(start)
    if start.month == end.month and start.year == end.year:
        return f"{start.day}–{end.day} {MONTHS[start.month - 1]}"
    return f"{day(start)} – {day(end)}"


def iso(value: str | None) -> dt.date | None:
    if not value or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    return dt.date.fromisoformat(value)


def up_for(slug: str) -> str:
    return "../" * slug.count("/") + ("../" if slug else "")


ICON_ARROW = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8h10M9 4l4 4-4 4"/></svg>'
)
ICON_EXTERNAL = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
    '<path d="M6 3.5H3.5v9h9V10M9 3h4v4M13 3 7.5 8.5"/></svg>'
)


def document(
    *,
    slug: str,
    title: str,
    description: str,
    body: Sequence[str],
    section: str,
    next_kind: str | None = None,
    css: str | None = None,
    i18n: str | None = None,
    head_extra: Iterable[str] = (),
    early_head: Iterable[str] = (),
    scripts: Iterable[str] = (),
    title_key: str | None = None,
    html_attrs: str = "",
    skip_target: str = "main",
    og_title: str | None = None,
    og_description: str | None = None,
    page_type: str = "WebPage",
    authored: bool = False,
    breadcrumbs: Sequence[tuple[str, str]] | None = None,
    page_extra: Mapping[str, Any] | None = None,
    ld_nodes: Iterable[dict[str, Any]] = (),
) -> str:
    """A full page around ``body`` (lines inside <main>), with every shared part in place.

    ``slug`` is the folder ("events", "" for home). ``section`` marks the header link (see
    chrome.SECTIONS). ``css``/``i18n`` name assets/css/<name>.css and assets/i18n/pages/<name>.js.
    ``scripts`` are paths under assets/ loaded with defer after i18n.js. ``og_title`` and
    ``og_description`` replace the title and description in link previews only, for pages whose preview
    carries live numbers ("214 free beginner issues in Rust, checked 26 Dec").

    Every page gets one JSON-LD graph: its own node (``page_type``, ``breadcrumbs``, ``page_extra``), any
    ``ld_nodes`` (events, a dataset), and the site and maker nodes they point at by @id. ``authored`` pages
    also get meta author and rel=author. ``breadcrumbs`` are (name, absolute url) pairs, home first; by
    default a page one level down gets Radar > page.
    """
    up = up_for(slug)
    url = SITE_URL + (f"{slug}/" if slug else "")
    full_title = title if "Open Source Radar" in title else f"{title} | Open Source Radar"
    if breadcrumbs is None:
        breadcrumbs = [("Open Source Radar", SITE_URL), (title, url)] if slug else []
    graph = ld_json(
        page_node(
            url,
            full_title,
            description,
            page_type=page_type,
            authored=authored,
            breadcrumbs=breadcrumbs,
            extra=page_extra,
        ),
        *ld_nodes,
        WEBSITE,
        MAKER,
    )
    head_attrs = {"css": css, "i18n": i18n}
    title_attr = f' data-i18n="{esc(title_key)}"' if title_key else ""
    lines = [
        "<!doctype html>",
        f'<html lang="en"{" " + html_attrs if html_attrs else ""}>',
        "<head>",
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        *(f"  {line}" for line in early_head),
        f"  <title{title_attr}>{esc(full_title)}</title>",
        f'  <meta name="description" content="{esc(description)}">',
        f'  <link rel="canonical" href="{url}">',
        f'  <meta property="og:title" content="{esc(og_title or title)}">',
        f'  <meta property="og:description" content="{esc(og_description or description)}">',
        '  <meta property="og:type" content="website">',
        '  <meta property="og:site_name" content="Open Source Radar">',
        f'  <meta property="og:url" content="{url}">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        '  <meta property="og:image:width" content="1200">',
        '  <meta property="og:image:height" content="630">',
        '  <meta property="og:image:alt" content="Open Source Radar: find your next open source contribution.">',
        '  <meta name="twitter:card" content="summary_large_image">',
        *([f'  <meta name="twitter:title" content="{esc(og_title)}">'] if og_title else []),
        f'  <link rel="icon" href="{up}assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        f'  <link rel="stylesheet" href="{up}assets/style.css">',
        chrome.marker("head", **{k: v for k, v in head_attrs.items() if v}),
        *(f'  <script src="{up}assets/{src}" defer></script>' for src in scripts),
        *(f"  {line}" for line in head_extra),
        *(f"  {line}" for line in (author_meta() if authored else [])),
        f"  {graph}",
        "</head>",
        "<body>",
        f'  <a class="skip" href="#{skip_target}" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section=section),
        f'  <main class="page page-{esc((slug or "home").split("/")[0])}" id="main">',
        *body,
    ]
    if next_kind:
        lines.append(chrome.marker("next", "    ", kind=next_kind))
    lines += ["  </main>", chrome.marker("footer"), "</body>", "</html>", ""]
    return "\n".join(lines)


def page_head(title: str, lede: str, *, title_key: str | None = None, lede_key: str | None = None) -> list[str]:
    """The title block every inner page starts with, on the shared left edge."""
    tk = f' data-i18n="{esc(title_key)}"' if title_key else ""
    lk = f' data-i18n="{esc(lede_key)}"' if lede_key else ""
    return [
        '    <header class="page-head wrap">',
        f'      <h1 class="page-title"{tk}>{esc(title)}</h1>',
        f'      <p class="lede"{lk}>{esc(lede)}</p>',
        "    </header>",
    ]


def scaffold(slug: str, title: str, lede: str, links: Sequence[tuple[str, str]]) -> list[str]:
    """A section that is still being built: its title, one honest line and where to go meanwhile.

    The page builder replaces everything between the content markers with the real page.
    """
    up = up_for(slug)
    items = "".join(
        f'<li><a class="arrow-link" href="{up}{href}">{esc(text)}{ICON_ARROW}</a></li>' for href, text in links
    )
    return [
        *page_head(title, lede, title_key=f"{slug}.title", lede_key=f"{slug}.lede"),
        f"    <!-- content:{slug} -->",
        '    <section class="wrap section scaffold" aria-labelledby="scaffold-title">',
        '      <h2 class="h3" id="scaffold-title" data-i18n="scaffold.title">This page is on its way</h2>',
        '      <p class="soft" data-i18n="scaffold.body">We are putting it together from checked sources. '
        "Meanwhile, these pages are ready:</p>",
        f'      <ul class="scaffold-links" role="list">{items}</ul>',
        "    </section>",
        f"    <!-- /content:{slug} -->",
    ]


# ---- Who makes Radar -------------------------------------------------------------------------

# The same Person node tanbirramim.com publishes (same @id), so search engines see one person. sameAs lists
# only the profiles his own site lists in its Person node.
MAKER_URL = "https://tanbirramim.com"
MAKER = {
    "@type": "Person",
    "@id": f"{MAKER_URL}/#person",
    "name": "Tanbir Hossain Ramim",
    "alternateName": "Tanbir Ramim",
    "url": MAKER_URL,
    "image": f"{MAKER_URL}/images/tanbir-hossain-ramim-square.jpg",
    "sameAs": [
        "https://github.com/TanbirRamim",
        "https://www.linkedin.com/in/tanbirramim/",
        "https://www.xing.com/profile/TanbirHossain_Ramim",
        "https://dev.to/tanbirramim",
        "https://huggingface.co/TanbirRamim",
        "https://devpost.com/TanbirRamim",
        "https://pypi.org/user/TanbirRamim/",
    ],
}
# "Open Source Radar" alone also names radar hardware projects and other tools, so the site says what it is
# and who makes it (publisher and author). sameAs lists the project's own repository.
WEBSITE = {
    "@type": "WebSite",
    "@id": f"{SITE_URL}#website",
    "name": "Open Source Radar",
    "alternateName": "Radar",
    "url": SITE_URL,
    "description": "Good first issues nobody has claimed yet, checked against GitHub through the day, with "
    "programs, events, a guide "
    "and stories for new open source contributors.",
    "inLanguage": "en",
    "license": f"{REPO_URL}/blob/main/LICENSE",
    "publisher": {"@id": MAKER["@id"]},
    "author": {"@id": MAKER["@id"]},
    "sameAs": [REPO_URL],
    # The issue list reads ?q= (FILTER_KEYS in assets/app.js), so assistants and browsers can search it.
    "potentialAction": {
        "@type": "SearchAction",
        "target": {"@type": "EntryPoint", "urlTemplate": f"{SITE_URL}issues/?q={{search_term_string}}"},
        "query-input": "required name=search_term_string",
    },
}
# The day of Radar's first commit (d4eb040, "Initial release"). The maker block says the month.
STARTED = dt.date(2026, 9, 13)
FIRST_PR_TO_RADAR = f"{REPO_URL}/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22+no%3Aassignee"


def script_json(data: Any) -> str:
    """JSON for the inside of a <script> element, with every "<" escaped. Names and titles in it come from
    strangers: "</script" would end the element, and "<!--<script" would make it swallow the next one."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def ld_json(*nodes: dict[str, Any]) -> str:
    """One JSON-LD script with every node in an @graph. Crawlers read pages one at a time, so each carries all."""
    data = {"@context": "https://schema.org", "@graph": list(nodes)}
    return f'<script type="application/ld+json">{script_json(data)}</script>'


def author_head(*nodes: dict[str, Any]) -> list[str]:
    """meta author, rel=author and the JSON-LD for a page head that ``document()`` does not build."""
    return [*author_meta(), ld_json(*nodes, WEBSITE, MAKER)]


def author_meta() -> list[str]:
    """meta author and rel=author, for the pages Tanbir wrote (not the lists of other people's issues)."""
    return [f'<meta name="author" content="{esc(MAKER["name"])}">', f'<link rel="author" href="{MAKER_URL}">']


def breadcrumb_list(crumbs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """A BreadcrumbList from [(name, absolute url), ...], home first."""
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": n, "name": name, "item": url} for n, (name, url) in enumerate(crumbs, 1)
        ],
    }


def page_node(
    url: str,
    name: str,
    description: str,
    *,
    page_type: str = "WebPage",
    authored: bool = False,
    breadcrumbs: Sequence[tuple[str, str]] = (),
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The node for one page, joined to the site and its maker by @id.

    Every page has a publisher. ``authored`` adds the author too, for pages Tanbir wrote (the guide, the
    report, about); lists of other people's projects and issues only name him as publisher.
    """
    node: dict[str, Any] = {
        "@type": page_type,
        "@id": f"{url}#page",
        "url": url,
        "name": name,
        "description": description,
        "inLanguage": "en",
        "isPartOf": {"@id": WEBSITE["@id"]},
        "publisher": {"@id": MAKER["@id"]},
    }
    if authored:
        node["author"] = {"@id": MAKER["@id"]}
    if breadcrumbs:
        node["breadcrumb"] = breadcrumb_list(breadcrumbs)
    node.update(extra or {})
    return node


def maker_block(ctx: Context, community: dict[str, Any], *, slug: str, heading_id: str = "maker-title") -> list[str]:
    """Who makes Radar: a small maker's mark, with the counts read from data/community.json.

    The block stays English in every locale (lang="en", no string keys), so a translated page around it
    keeps its language instead of falling back to English as a whole (see i18n.js apply()).
    """
    stats = community.get("stats", {})
    prs, people, as_of = stats.get("outside_merged_prs"), stats.get("outside_contributors"), iso(stats.get("as_of"))
    if not (prs and people and as_of):
        return []
    login = "TanbirRamim"
    photo = next(
        (
            f"{up_for(slug)}assets/people/{login}.{ext}"
            for ext in ("jpg", "png", "webp")
            if ctx.exists(f"assets/people/{login}.{ext}")
        ),
        f"https://avatars.githubusercontent.com/{login}?s=112",
    )
    started = f"{STARTED.strftime('%B')} {STARTED.year}"
    return [
        f'    <section class="wrap section maker" lang="en" aria-labelledby="{heading_id}">',
        f'      <h2 class="h3" id="{heading_id}">Who makes Radar</h2>',
        '      <div class="maker-card">',
        f'        <img class="maker-photo" src="{photo}" alt="" width="56" height="56" loading="lazy" '
        'decoding="async">',
        '        <div class="maker-text">',
        f'          <p class="maker-name"><a href="{MAKER_URL}" rel="me">{esc(MAKER["name"])}</a></p>',
        '          <p class="maker-line">I open the black box.</p>',
        f'          <p class="maker-about">I started Radar in {started} and I maintain it. Every pull request '
        f"gets a reply from me, and {num(prs)} pull requests from {num(people)} contributors "
        "have been merged so far.</p>",
        '          <p class="maker-links">'
        f'<a class="arrow-link" href="{MAKER_URL}">My portfolio{ICON_EXTERNAL}</a> '
        f'<a class="arrow-link" href="{FIRST_PR_TO_RADAR}">Make your first pull request to Radar{ICON_EXTERNAL}</a>'
        "</p>",
        '          <p class="note">Counted from merged pull requests on GitHub, leaving out mine and bots, up to '
        f'<time datetime="{as_of.isoformat()}">{day(as_of, year=True)}</time>.</p>',
        "        </div>",
        "      </div>",
        "    </section>",
    ]


# ---- Data shared by several pages ------------------------------------------------------------


def event_dates(event: dict[str, Any]) -> tuple[dt.date | None, dt.date | None]:
    start = iso(event.get("start"))
    end = iso(event.get("end")) or start
    return start, end


def upcoming_events(events: Iterable[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """Events that have not ended before ``today``; undated ones (expected, recurring) stay."""
    kept = []
    for event in events:
        _, end = event_dates(event)
        if end is not None and end < today:
            continue
        kept.append(event)
    return kept


def program_milestones(programs: Iterable[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """Every program date ahead of ``today`` as one flat, sorted list of milestones.

    A milestone is a day something happens: an application window opens or closes, a one-day
    deadline, an event starts. ``status`` is "confirmed" or "expected" (copied from the program's
    data). Used by the announcement bar (site/data/deadlines.json) and the home page.
    """
    out: list[dict[str, Any]] = []
    for program in programs:
        name = program["name"] + (f" {program['edition']}" if program.get("edition") else "")
        for entry in program.get("dates", []):
            kind = entry.get("type")
            start, end = iso(entry.get("start")), iso(entry.get("end"))
            if start is None:
                continue
            base = {
                "program": name,
                "id": program["id"],
                "label": entry.get("label", ""),
                "status": entry.get("status", "confirmed"),
                "paid": bool(program.get("paid")),
                "kind": program.get("kind", ""),
            }
            if kind == "apply" and end:
                if start >= today:
                    out.append({**base, "what": "opens", "at": start.isoformat()})
                if end >= today:
                    out.append({**base, "what": "closes", "at": end.isoformat(), "from": start.isoformat()})
            elif kind == "apply":
                if start >= today:
                    out.append({**base, "what": "closes", "at": start.isoformat()})
            elif kind == "opens":
                if start >= today:
                    out.append({**base, "what": "opens", "at": start.isoformat()})
            elif kind == "event":
                if start >= today:
                    out.append({**base, "what": "starts", "at": start.isoformat()})
    out.sort(key=lambda m: (m["at"], m["what"] != "closes", m["program"]))
    return out
