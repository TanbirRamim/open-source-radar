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
from collections.abc import Iterable, Sequence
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

    ``today`` is the day of the data scan (UTC), so a render of the same data always gives the same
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
) -> str:
    """A full page around ``body`` (lines inside <main>), with every shared part in place.

    ``slug`` is the folder ("events", "" for home). ``section`` marks the header link (see
    chrome.SECTIONS). ``css``/``i18n`` name assets/css/<name>.css and assets/i18n/pages/<name>.js.
    ``scripts`` are paths under assets/ loaded with defer after i18n.js.
    """
    up = up_for(slug)
    url = SITE_URL + (f"{slug}/" if slug else "")
    full_title = title if "Open Source Radar" in title else f"{title} | Open Source Radar"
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
        f'  <meta property="og:title" content="{esc(title)}">',
        f'  <meta property="og:description" content="{esc(description)}">',
        '  <meta property="og:type" content="website">',
        f'  <meta property="og:url" content="{url}">',
        f'  <meta property="og:image" content="{SITE_URL}assets/og.png">',
        '  <meta property="og:image:width" content="1200">',
        '  <meta property="og:image:height" content="630">',
        '  <meta property="og:image:alt" content="Open Source Radar: find your next open source contribution.">',
        '  <meta name="twitter:card" content="summary_large_image">',
        f'  <link rel="icon" href="{up}assets/icon.svg" type="image/svg+xml">',
        '  <meta name="theme-color" content="#FBFAF8" media="(prefers-color-scheme: light)">',
        '  <meta name="theme-color" content="#131311" media="(prefers-color-scheme: dark)">',
        f'  <link rel="stylesheet" href="{up}assets/style.css">',
        chrome.marker("head", **{k: v for k, v in head_attrs.items() if v}),
        *(f'  <script src="{up}assets/{src}" defer></script>' for src in scripts),
        *(f"  {line}" for line in head_extra),
        "</head>",
        "<body>",
        f'  <a class="skip" href="#{skip_target}" data-i18n="skipContent">Skip to content</a>',
        chrome.marker("header", section=section),
        f'  <main class="page page-{esc(slug or "home")}" id="main">',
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
