"""/stories/: how other people got into open source, from their posts, talks and interviews.

Data: data/stories.json, researched by hand. Summaries are ours; ``quote`` is under 15 words, checked
word for word against ``story_url``; ``quote_attribution`` names who said it. Some stories have no quote
(null): those show the summary only. Written to site/data/stories.json for anyone reusing it.

Every story is in the static HTML. assets/stories.js adds the region and path filters (kept in the URL
as ?region= and ?path=) and folds the list after the first few until the reader asks for all of them.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import common
from .common import ICON_ARROW, ICON_EXTERNAL, esc, num

SLUG = "stories"
TITLE = "Stories"
LEDE = "How other people made their first contribution, and what they did next."
SHARE_URL = f"{common.REPO_URL}/issues/new?template=share-your-story.yml"

# Ways in, read from each story's tags. A story can sit on more than one path.
PATHS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("gsoc", "Google Summer of Code", frozenset({"gsoc"})),
    ("outreachy", "Outreachy", frozenset({"outreachy"})),
    ("first-pr", "A first pull request", frozenset({"first-pr", "first-bug", "good-first-issue"})),
    (
        "maintainer",
        "Became a maintainer",
        frozenset(
            {"maintainer", "core-developer", "core-team", "committer", "user-to-maintainer", "creator", "founder"}
        ),
    ),
)
# Regions west to east, the way you scan a map. A story can name two ("Latin America / Europe").
REGIONS = (
    "North America",
    "Latin America",
    "Europe",
    "Africa",
    "Middle East",
    "South Asia",
    "Southeast Asia",
    "East Asia",
    "Oceania",
)
FORMATS = {
    "profile": "profile",
    "interview": "interview",
    "first-person post": "their own post",
    "talk": "talk",
    "recorded story": "recorded story",
}
MAX_QUOTE_WORDS = 14


def slug_of(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def regions_of(story: dict[str, Any]) -> list[str]:
    return [part.strip() for part in (story.get("region") or "").split("/") if part.strip() in REGIONS]


def paths_of(story: dict[str, Any]) -> list[str]:
    tags = set(story.get("tags") or [])
    return [key for key, _, matches in PATHS if tags & matches]


def quote_of(story: dict[str, Any]) -> str | None:
    """The quote, only when it is short (under 15 words) and says who said it."""
    quote = (story.get("quote") or "").strip()
    if not quote or len(quote.split()) > MAX_QUOTE_WORDS or not (story.get("quote_attribution") or "").strip():
        return None
    return quote


def github_login(url: str | None) -> str | None:
    match = re.match(r"https://github\.com/([A-Za-z0-9-]+)/?$", url or "")
    return match.group(1) if match else None


def avatar(story: dict[str, Any]) -> str:
    login = github_login(story.get("person_url"))
    if login:
        return (
            f'<img class="st-av" src="https://avatars.githubusercontent.com/{esc(login)}?s=96" alt="" width="48" '
            'height="48" loading="lazy" decoding="async">'
        )
    initials = "".join(part[0] for part in story["name"].split()[:2]).upper()
    return f'<span class="st-av st-mono" aria-hidden="true">{esc(initials)}</span>'


def story_item(story: dict[str, Any]) -> str:
    regions = regions_of(story)
    paths = paths_of(story)
    place = story.get("country") or story.get("region")
    started = story.get("year_started")
    facts = [esc(bit) for bit in (place, f"started in {started}" if started else None) if bit]
    name = esc(story["name"])
    person = story.get("person_url")
    name_html = f'<a href="{esc(person)}">{name}</a>' if person else name
    quote = quote_of(story)
    said = ""
    if quote and story["quote_attribution"].strip() != story["name"]:
        said = f'<footer class="meta">{esc(story["quote_attribution"])}</footer>'
    path_tags = "".join(f'<li class="tag">{esc(label)}</li>' for key, label, _ in PATHS if key in paths)
    source = f"{story['source']}, {story['year']}" if story.get("year") else story["source"]
    fmt = FORMATS.get(story.get("format", ""))
    fmt_html = f'<span class="st-fmt">{esc(fmt)}</span>' if fmt else ""
    return "".join(
        [
            f'<li class="st-story" id="{esc(story["id"])}" data-regions="{esc(" ".join(slug_of(r) for r in regions))}" '
            f'data-paths="{esc(" ".join(paths))}">',
            f'<div class="st-who">{avatar(story)}<div class="st-id"><h3 class="st-name">{name_html}</h3>',
            f'<p class="st-facts meta">{"".join(f"<span>{bit}</span>" for bit in facts)}</p>' if facts else "",
            "</div></div>",
            '<div class="st-body">',
            f'<p class="st-project">{esc(story["project"])}</p>' if story.get("project") else "",
            f'<blockquote class="st-quote"><p>“{esc(quote)}”</p>{said}</blockquote>' if quote else "",
            f'<p class="st-summary">{esc(story["summary"])}</p>',
            '<div class="st-foot">',
            f'<ul class="st-paths" role="list">{path_tags}</ul>' if path_tags else "",
            f'<a class="st-src" href="{esc(story["story_url"])}"><span>{esc(source)}</span>{fmt_html}{ICON_EXTERNAL}'
            f'<span class="visually-hidden">, the original story of {name}</span></a>',
            "</div></div></li>",
        ]
    )


def chip(group: str, value: str, label: str, count: int, *, pressed: bool = False, key: str | None = None) -> str:
    label_attr = f' data-i18n="{esc(key)}"' if key else ""
    return (
        f'<li><button type="button" class="chip" data-{group}="{esc(value)}" aria-pressed="{str(pressed).lower()}">'
        f'<span{label_attr}>{esc(label)}</span><span class="chip-count">{num(count)}</span></button></li>'
    )


def filters(stories: list[dict[str, Any]]) -> list[str]:
    total = len(stories)
    region_counts = {r: sum(1 for s in stories if r in regions_of(s)) for r in REGIONS}
    path_counts = {key: sum(1 for s in stories if key in paths_of(s)) for key, _, _ in PATHS}
    region_chips = chip("region", "", "Everywhere", total, pressed=True, key="stories.everywhere") + "".join(
        chip("region", slug_of(r), r, n) for r, n in region_counts.items() if n
    )
    path_chips = chip("path", "", "Any way in", total, pressed=True, key="stories.anyPath") + "".join(
        chip("path", key, label, path_counts[key], key=f"stories.path.{key}")
        for key, label, _ in PATHS
        if path_counts[key]
    )
    return [
        '      <div class="st-filters" hidden>',
        '        <div class="st-filter" role="group" aria-labelledby="st-region-label">',
        '          <p class="st-filter-label" id="st-region-label" data-i18n="stories.region">Where they are</p>',
        f'          <ul class="chips" role="list">{region_chips}</ul>',
        "        </div>",
        '        <div class="st-filter" role="group" aria-labelledby="st-path-label">',
        '          <p class="st-filter-label" id="st-path-label" data-i18n="stories.path">Their path</p>',
        f'          <ul class="chips" role="list">{path_chips}</ul>',
        "        </div>",
        "      </div>",
    ]


def countries_of(stories: list[dict[str, Any]]) -> set[str]:
    """'Nigeria', not 'Indonesia (based in Canada)': the first country each story names."""
    return {re.sub(r"\s*\(.*\)$", "", s["country"]).strip() for s in stories if s.get("country")}


def render(ctx: common.Context) -> bool:
    data = ctx.data("stories", {"stories": []}) or {"stories": []}
    stories = [s for s in data.get("stories", []) if s.get("story_url") and s.get("summary")]
    ctx.write_site_data("stories", data)
    if not stories:
        return False
    total, countries = len(stories), len(countries_of(stories))
    checked_iso = common.iso(data.get("checked"))
    checked = common.day(checked_iso, year=True) if checked_iso else data.get("checked", "")
    lede = (
        f"{num(total)} people from {num(countries)} countries on how they got into open source and what came "
        "next, from their posts, talks and interviews. Find someone who started where you are."
    )
    items = "".join(story_item(story) for story in stories)

    def values(**pairs: Any) -> str:
        return f" data-i18n-values='{esc(json.dumps({k: str(v) for k, v in pairs.items()}))}'"

    body = [
        '    <header class="page-head wrap">',
        '      <h1 class="page-title" data-i18n="stories.title">Stories</h1>',
        f'      <p class="lede" data-i18n="stories.ledeCount"{values(n=num(total), countries=num(countries))}>'
        f"{esc(lede)}</p>",
        "    </header>",
        f"    <!-- content:{SLUG} -->",
        '    <section class="wrap st-section" aria-labelledby="st-list-title">',
        '      <h2 class="visually-hidden" id="st-list-title" data-i18n="stories.listTitle">All stories</h2>',
        *filters(stories),
        f'      <p class="st-count meta" id="st-count" aria-live="polite" data-total="{total}">'
        f"{num(total)} stories</p>",
        f'      <ol class="st-list" role="list">{items}</ol>',
        '      <div class="empty-state" id="st-empty" hidden>',
        '        <p class="h3" data-i18n="stories.emptyTitle">No story matches both filters yet</p>',
        '        <p data-i18n="stories.emptyBody">Try another region or path. Or share your own, so the next '
        "person finds one here.</p>",
        "      </div>",
        f'      <p class="st-more" hidden><button type="button" class="btn btn-quiet" id="st-more" '
        f'data-i18n="stories.showAll"{values(n=num(total))}>Show all {num(total)} stories</button></p>',
        f'      <p class="note" data-i18n="stories.method"{values(day=checked)}>Quotes are word for word from the '
        f"linked page, and we checked each one on {esc(checked)}. The summaries are in our own words. A place is "
        "only shown when the source or the person's own profile gives it.</p>",
        "    </section>",
        '    <section class="wrap section st-share" aria-labelledby="st-share-title">',
        '      <div class="st-share-box">',
        '        <h2 class="h2" id="st-share-title"><span data-i18n="stories.shareTitle1">Your story could be the '
        'one someone needs.</span> <span class="muted" data-i18n="stories.shareTitle2">Even if it only started '
        "last week.</span></h2>",
        '        <p class="st-share-text" data-i18n="stories.shareBody">Merged a first pull request, got into a '
        "program, or got turned down and tried again? Tell us how it went in a short form on GitHub. We read "
        "every one, and with your OK we add it here in our own words, with a link back to you.</p>",
        '        <div class="st-share-actions">',
        f'          <a class="btn btn-primary" href="{SHARE_URL}"><span data-i18n="stories.shareCta">Share your '
        f"story</span>{ICON_EXTERNAL}</a>",
        f'          <a class="arrow-link" href="../first-pr/"><span data-i18n="stories.firstPr">Not started yet? '
        f"Your first PR, step by step</span>{ICON_ARROW}</a>",
        "        </div>",
        "      </div>",
        "    </section>",
        f"    <!-- /content:{SLUG} -->",
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title="Stories: how people got into open source",
            description=f"{num(total)} people on how they started in open source, from Google Summer of Code and "
            "Outreachy to a first pull request, from their posts, talks and interviews.",
            body=body,
            section="stories",
            next_kind="stories",
            css="stories",
            i18n="stories",
            scripts=("stories.js",),
        ),
    )
    return True
