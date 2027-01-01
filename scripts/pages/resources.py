"""/resources/: free guides, courses, tools and communities for contributors, each link checked.

Owner: the resources page builder. Data: data/resources.json (``resources`` with ``url``, ``category``,
``level``, ``kind``, ``free``, ``languages``, ``why`` and ``last_checked``; ``categories`` with ids and
labels). Also written for the browser to site/data/resources.json.

Every resource is in the HTML, grouped by topic, so the page reads fine without JavaScript.
assets/resources.js adds the filters (topic, level, kind, language, free only, search), keeps them in
the URL (?category=git-github&level=first-timer&q=review, as the home page links them), and folds long
topics until you ask for more.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any

from . import common

SLUG = "resources"
TITLE = "Resources"
LEDE = "Guides, courses and tools for every stage, from your first pull request to running a project."

LEVELS = (
    ("first-timer", "resources.levelFirst", "First-timer"),
    ("intermediate", "resources.levelMid", "Intermediate"),
    ("maintainer", "resources.levelMaintainer", "Maintainer"),
)
KINDS = {
    "guide": ("Guide", "Guides"),
    "course": ("Course", "Courses"),
    "video": ("Video", "Videos and talks"),
    "book": ("Book", "Books"),
    "tool": ("Tool", "Tools"),
    "community": ("Community", "Communities"),
    "program": ("Program", "Programs"),
}
# English names for the language codes in the data. Regional variants count as their language
# (pt-BR is Portuguese, zh-Hant is Chinese) so the filter stays short.
LANGUAGE_NAMES = {
    "af": "Afrikaans", "ar": "Arabic", "az": "Azerbaijani", "be": "Belarusian", "bg": "Bulgarian",
    "bn": "Bengali", "ca": "Catalan", "cs": "Czech", "da": "Danish", "de": "German", "el": "Greek",
    "en": "English", "es": "Spanish", "fa": "Persian", "fi": "Finnish", "fr": "French", "gl": "Galician",
    "he": "Hebrew", "hi": "Hindi", "hr": "Croatian", "hu": "Hungarian", "hy": "Armenian", "id": "Indonesian",
    "it": "Italian", "ja": "Japanese", "ka": "Georgian", "kab": "Kabyle", "kk": "Kazakh", "ko": "Korean",
    "ms": "Malay", "ne": "Nepali", "nl": "Dutch", "pcm": "Nigerian Pidgin", "pl": "Polish",
    "pt": "Portuguese", "ro": "Romanian", "ru": "Russian", "sa": "Sanskrit", "sk": "Slovak",
    "sl": "Slovenian", "sr": "Serbian", "sv": "Swedish", "sw": "Swahili", "ta": "Tamil", "te": "Telugu",
    "th": "Thai", "tl": "Tagalog", "tr": "Turkish", "uk": "Ukrainian", "vi": "Vietnamese", "zh": "Chinese",
}  # fmt: skip
FOLD_AT = 6  # resources.js shows this many per topic until you ask for the rest
ICON_EXTERNAL = common.ICON_EXTERNAL
SUGGEST_URL = f"{common.REPO_URL}/issues/new?title=Resource%3A%20"


def base_language(code: str) -> str:
    return code.split("-")[0].lower()


def languages_of(item: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for code in item.get("languages") or ["en"]:
        base = base_language(code)
        if base in LANGUAGE_NAMES and base not in seen:
            seen.append(base)
    return seen


def checked_day(item: dict[str, Any]) -> dt.date | None:
    return common.iso(item.get("last_checked") or item.get("checked"))


def _key(key: str, text: str, tag: str = "span", attrs: str = "") -> str:
    return f'<{tag} data-i18n="{key}"{attrs}>{common.esc(text)}</{tag}>'


def item_html(item: dict[str, Any], level_names: dict[str, str], folded: bool = False) -> str:
    kind = item.get("kind", "")
    level = item.get("level", "")
    langs = languages_of(item)
    meta = [KINDS.get(kind, (kind.title(), ""))[0], level_names.get(level, level)]
    others = len(langs) - 1 if "en" in langs else len(langs)
    if item.get("translations"):
        meta.append(f"{common.num(int(item['translations']))} translations")
    elif others > 0:
        meta.append(f"also in {others} other language{'s' if others != 1 else ''}")
    day = checked_day(item)
    checked = (
        f'<span class="res-checked">checked <time datetime="{day.isoformat()}">'
        f"{common.day(day, year=True)}</time></span>"
        if day
        else ""
    )
    tags = []
    if item.get("pays_contributors"):
        tags.append('<span class="tag tag-online">Pays a stipend</span>')
    if item.get("free") is False:
        tags.append('<span class="tag tag-expected">Costs money</span>')
    search = " ".join(
        [item.get("title", ""), item.get("why", ""), kind, level, *(LANGUAGE_NAMES[code] for code in langs)]
    ).lower()
    attrs = {
        "data-category": item.get("category", ""),
        "data-level": level,
        "data-kind": kind,
        "data-free": "1" if item.get("free", True) else "0",
        "data-langs": " ".join(langs),
        "data-search": re.sub(r"\s+", " ", search),
    }
    attr_text = " ".join(f'{name}="{common.esc(value)}"' for name, value in attrs.items())
    return "".join(
        [
            f'<li class="res-item" {attr_text}{" data-folded" if folded else ""}>',
            f'<h3 class="res-title"><a href="{common.esc(item["url"])}" rel="noopener">{common.esc(item["title"])}'
            f"{ICON_EXTERNAL}</a></h3>",
            f'<p class="res-why">{common.esc(item.get("why", ""))}</p>',
            f'<p class="res-meta meta">{" · ".join(common.esc(m) for m in meta if m)}'
            f"{' · ' if checked else ''}{checked}</p>",
            f'<p class="res-tags">{"".join(tags)}</p>' if tags else "",
            "</li>",
        ]
    )


def render(ctx: common.Context) -> bool:
    data = ctx.data("resources", {"resources": [], "categories": []}) or {}
    ctx.write_site_data("resources", data)
    items = [item for item in data.get("resources", []) if item.get("url") and item.get("title")]
    if not items:
        return False
    categories = [c for c in data.get("categories", []) if any(i.get("category") == c["id"] for i in items)]
    known = {c["id"] for c in categories}
    extra = sorted({i.get("category", "") for i in items} - known)
    categories += [{"id": cid, "label": cid.replace("-", " ").capitalize()} for cid in extra if cid]
    level_names = {value: label for value, _, label in LEVELS}
    by_category = {c["id"]: [i for i in items if i.get("category") == c["id"]] for c in categories}
    kind_counts = Counter(i.get("kind", "") for i in items)
    level_counts = Counter(i.get("level", "") for i in items)
    lang_counts = Counter(code for i in items for code in languages_of(i))
    free_count = sum(1 for i in items if i.get("free", True))
    days = [d for d in (checked_day(i) for i in items) if d]
    newest = max(days) if days else None
    oldest = min(days) if days else None
    total = len(items)

    if newest and oldest and newest != oldest:
        checked_line = f"links opened between {common.day(oldest, year=True)} and {common.day(newest, year=True)}"
    elif newest:
        checked_line = f"every link opened on {common.day(newest, year=True)}"
    else:
        checked_line = ""
    facts = [f"{common.num(total)} resources", f"{len(categories)} topics", f"{common.num(free_count)} free"]
    if checked_line:
        facts.append(checked_line)

    topics = [
        f'<li><a class="res-topic" href="#library" data-category="" aria-current="true">'
        f'{_key("resources.allTopics", "All topics")}<span class="chip-count">{common.num(total)}</span></a></li>'
    ]
    topics += [
        f'<li><a class="res-topic" href="#topic-{common.esc(c["id"])}" data-category="{common.esc(c["id"])}">'
        f'<span>{common.esc(c["label"])}</span><span class="chip-count">{len(by_category[c["id"]])}</span></a></li>'
        for c in categories
    ]
    topic_options = "".join(
        f'<option value="{common.esc(c["id"])}">{common.esc(c["label"])} ({len(by_category[c["id"]])})</option>'
        for c in categories
    )
    level_buttons = [
        '<button type="button" class="chip" data-level="" aria-pressed="true">'
        f"{_key('resources.levelAll', 'All levels')}</button>"
    ] + [
        f'<button type="button" class="chip" data-level="{value}" aria-pressed="false">{_key(key, label)}'
        f'<span class="chip-count">{level_counts.get(value, 0)}</span></button>'
        for value, key, label in LEVELS
        if level_counts.get(value)
    ]
    kind_options = "".join(
        f'<option value="{kind}">{plural} ({kind_counts[kind]})</option>'
        for kind, (_, plural) in KINDS.items()
        if kind_counts.get(kind)
    )
    lang_options = "".join(
        f'<option value="{code}">{LANGUAGE_NAMES[code]} ({count})</option>'
        for code, count in sorted(lang_counts.items(), key=lambda kv: (-kv[1], LANGUAGE_NAMES[kv[0]]))
        if code != "en"
    )

    groups = []
    for category in categories:
        members = by_category[category["id"]]
        cid = common.esc(category["id"])
        # The same rule as resources.js, so a long topic is folded from the first paint.
        fold_from = FOLD_AT if len(members) > FOLD_AT + 1 else len(members)
        rows = "".join(item_html(item, level_names, n >= fold_from) for n, item in enumerate(members))
        groups += [
            f'        <section class="res-group" id="topic-{cid}" data-category="{cid}" aria-labelledby="h-{cid}">',
            f'          <h2 class="res-group-title h3" id="h-{cid}">{common.esc(category["label"])} '
            f'<span class="chip-count">{len(members)}</span></h2>',
            f'          <ul class="res-list" role="list">{rows}</ul>',
            "        </section>",
        ]

    body = [
        *common.page_head(TITLE, LEDE, title_key=f"{SLUG}.title", lede_key=f"{SLUG}.lede"),
        f"    <!-- content:{SLUG} -->",
        f'    <p class="wrap res-facts meta">{" · ".join(common.esc(f) for f in facts)}</p>',
        f'    <div class="wrap res-layout" data-fold="{FOLD_AT}">',
        '      <nav class="res-side" aria-labelledby="topics-title">',
        f'        <h2 class="res-side-title" id="topics-title">{_key("resources.topics", "Topics")}</h2>',
        f'        <ul class="res-topics" role="list">{"".join(topics)}</ul>',
        "      </nav>",
        '      <div class="res-main" id="library">',
        '        <form class="res-filters" role="search" aria-label="Filter resources">',
        '          <div class="field res-search">',
        f'            <label for="res-q">{_key("resources.search", "Search")}</label>',
        '            <input id="res-q" name="q" type="search" autocomplete="off" '
        'placeholder="Try review, docs or security" data-i18n-placeholder="resources.searchHint">',
        "          </div>",
        '          <div class="field res-topic-field">',
        f'            <label for="res-category">{_key("resources.topic", "Topic")}</label>',
        f'            <select id="res-category" name="category"><option value="" data-i18n="resources.allTopics">'
        f"All topics</option>{topic_options}</select>",
        "          </div>",
        '          <div class="field">',
        f'            <label for="res-kind">{_key("resources.kind", "Kind")}</label>',
        '            <select id="res-kind" name="kind">'
        f'<option value="" data-i18n="resources.kindAll">Any kind</option>{kind_options}</select>',
        "          </div>",
        '          <div class="field">',
        f'            <label for="res-lang">{_key("resources.language", "Also available in")}</label>',
        f'            <select id="res-lang" name="lang"><option value="" data-i18n="resources.languageAll">Any language'
        f"</option>{lang_options}</select>",
        "          </div>",
        '          <fieldset class="res-levels">',
        f"            <legend>{_key('resources.level', 'Level')}</legend>",
        f'            <div class="chips">{"".join(level_buttons)}</div>',
        "          </fieldset>",
        '          <label class="res-free"><input type="checkbox" name="free" value="1"> '
        f"{_key('resources.freeOnly', 'Free only')}</label>",
        "        </form>",
        f'        <p class="res-count" aria-live="polite" data-total="{total}" data-topics="{len(categories)}">'
        f"{common.num(total)} resources in {len(categories)} topics.</p>",
        *groups,
        '        <div class="empty-state res-empty" hidden>',
        '          <p class="h3" data-i18n="resources.emptyTitle">Nothing matches these filters</p>',
        '          <p data-i18n="resources.emptyBody">Try another topic or level, or a shorter search.</p>',
        '          <button type="button" class="btn btn-quiet res-clear" data-i18n="resources.clear">'
        "Clear filters</button>",
        "        </div>",
        '        <p class="res-suggest note">'
        f"{_key('resources.suggest', 'Know a free resource that helped you start? Suggest it and we will check it.')} "
        f'<a href="{SUGGEST_URL}" rel="noopener">{_key("resources.suggestLink", "Suggest a resource")}'
        f"{ICON_EXTERNAL}</a></p>",
        "      </div>",
        "    </div>",
        f"    <!-- /content:{SLUG} -->",
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=f"{common.num(total)} free resources for open source contributors, sorted by topic and "
            "level, each link checked by hand.",
            body=body,
            section="resources",
            next_kind="resources",
            css="resources",
            i18n="resources",
            scripts=("resources.js",),
        ),
    )
    return True
