"""The Radar scope: every free beginner issue as one blip on a radar, drawn as SVG at render time.

- Rings are age. The middle is today; the rings mark 7 days, 30 days, 90 days and a year (each ring
  includes its last day, see ``opened_in_last``), and the outer band holds everything older. A blip's
  distance from the middle follows the age of its issue.
- Sectors are languages: the TOP_LANGUAGES with the most free beginner issues, clockwise from 12 o'clock
  by count, then one "Other" sector for the rest. A sector's angle is its share of the issues.
- Fill: a larger green blip when a maintainer has replied on the issue, a smaller grey one when not.

The layout is deterministic. A blip's angle inside its sector and a small radial jitter come from a hash
of the issue URL, and its distance from the middle from its age, so the same data always draws the same
picture. Between refreshes a blip drifts outward as its issue ages, and a little sideways when its sector's
share changes.

``build()`` turns the issue list into a ``Scope``. ``disc()`` draws the round instrument for a page
(inline SVG, styled by site/assets/css/scope.css, sectors as keyboard-focusable links). ``card()`` draws
a standalone 1200x630 image with the colors written in (site/scope.svg and site/scope-dark.svg, the
README hero and the embeddable file). Standard library only, like the rest of the pipeline.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import math
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from html import escape
from typing import Any

TOP_LANGUAGES = 10
OTHER = "Other"
# (upper bound in days, ring label). None is the open outer band.
RINGS: tuple[tuple[int | None, str], ...] = ((7, "7d"), (30, "30d"), (90, "90d"), (365, "1y"), (None, "older"))
# Outer radius of each ring as a share of the disc radius. Fixed, so the rings never move between refreshes.
RADII = (0.18, 0.34, 0.52, 0.72, 1.0)
# Ages past this sit on the outer edge (the oldest listed issues are many years old).
OLDEST_DAYS = 6 * 365
SWEEP_DEGREES = 52  # where the static sweep line points, clockwise from 12 o'clock
WEDGE_DEGREES = 26  # the faint trail behind it

THEMES = {
    "light": {
        "bg": "#FBFAF8",
        "surface": "#FFFFFF",
        "line": "#E9E7E3",
        "line2": "#DDDAD4",
        "ink": "#1D1C19",
        "ink2": "#53504A",
        "ink3": "#6B675F",
        "accent": "#0C6A5B",
        "accent_ink": "#0A5A4D",
        "time": "#96520A",
    },
    "dark": {
        "bg": "#131311",
        "surface": "#1A1A17",
        "line": "#272724",
        "line2": "#35342F",
        "ink": "#EDEBE6",
        "ink2": "#B6B2A9",
        "ink3": "#959188",
        "accent": "#5CC2A6",
        "accent_ink": "#7FD3BB",
        "time": "#E8A65A",
    },
}
SANS = "'Schibsted Grotesk', system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"


@dataclass
class Sector:
    language: str  # OTHER for the grouped rest
    count: int = 0
    replied: int = 0
    fresh: int = 0  # opened in the last 30 days
    languages: int = 1  # how many languages share the sector (more than one only for Other)
    start: float = 0.0  # radians, clockwise from 12 o'clock
    end: float = 0.0
    blips: list[tuple[float, float, bool]] = field(default_factory=list)  # unit x, unit y, replied

    @property
    def mid(self) -> float:
        return (self.start + self.end) / 2


@dataclass
class Scope:
    generated_at: str
    total: int
    replied: int
    rings: list[int]  # issues per ring, middle first
    sectors: list[Sector]
    languages: int  # languages with at least one free beginner issue


def _unit(digest: bytes, at: int) -> float:
    return int.from_bytes(digest[at : at + 4], "big") / 2**32


def age_days(created: str, today: dt.date) -> int:
    try:
        return max(0, (today - dt.date.fromisoformat(created[:10])).days)
    except (TypeError, ValueError):
        return OLDEST_DAYS


def opened_in_last(age: int, days: int) -> bool:
    """What "opened in the last 30 days" means everywhere: ``age`` 0 (today) up to and including ``days``.

    The rings, the slice tooltips, /stats/ (which has always counted day 30 as recent), the beginner pages
    and the feeds all use this one cut, so a ring and a sentence about it never disagree.
    """
    return age <= days


def ring_of(age: int) -> int:
    for index, (limit, _) in enumerate(RINGS):
        if limit is not None and opened_in_last(age, limit):
            return index
    return len(RINGS) - 1


def radius_for(age: int, jitter: float, spread: float = 0.24) -> float:
    """Distance from the middle (0 to 1) for an issue ``age`` days old, log-scaled inside its ring.

    ``spread`` is how far the jitter may move it inside the ring; wider for issues that share a repo and a day.
    """
    ring = ring_of(age)
    low = RINGS[ring - 1][0] if ring else 0
    high = RINGS[ring][0] or OLDEST_DAYS
    span = math.log1p(high) - math.log1p(low or 0)
    t = (math.log1p(min(age, high)) - math.log1p(low or 0)) / span if span else 0.0
    t = min(1.0, max(0.0, t + (jitter - 0.5) * spread))
    inner = RADII[ring - 1] if ring else 0.05
    outer = RADII[ring]
    # Keep blips off the ring lines so each one reads as inside its ring.
    return inner + (outer - inner) * (0.1 + 0.8 * t)


def _key(issue: Mapping[str, Any]) -> str:
    """What seeds a blip's place: the issue URL (repo and number when a test fixture has no URL)."""
    return issue.get("url") or f"{issue.get('repo', '')}#{issue.get('number', '')}#{issue.get('title', '')}"


def build(beginner: Iterable[Mapping[str, Any]], repositories: Mapping[str, Any], generated_at: str) -> Scope:
    """Lay out ``beginner`` (the free beginner issues, as radar.free_beginner_issues returns them)."""
    issues = list(beginner)
    today = dt.date.fromisoformat(generated_at[:10])
    by_language: dict[str, list[Mapping[str, Any]]] = {}
    for issue in issues:
        language = repositories[issue["repo"]].get("language") or OTHER
        by_language.setdefault(language, []).append(issue)
    ranked = sorted(by_language.items(), key=lambda kv: (-len(kv[1]), kv[0].lower()))
    named = [(lang, items) for lang, items in ranked if lang != OTHER][:TOP_LANGUAGES]
    named_set = {lang for lang, _ in named}
    rest = [issue for lang, items in ranked if lang not in named_set for issue in items]
    groups = [*named, *([(OTHER, rest)] if rest else [])]
    total = len(issues)
    # A repo that labels a batch of issues on one day would stack them on one spot; spread those wider.
    batches: dict[tuple[str, str], int] = {}
    for issue in issues:
        day = (issue.get("repo", ""), str(issue.get("created", ""))[:10])
        batches[day] = batches.get(day, 0) + 1
    sectors: list[Sector] = []
    angle = 0.0
    rings = [0] * len(RINGS)
    for language, items in groups:
        span = 2 * math.pi * len(items) / total
        sector = Sector(language=language, start=angle, end=angle + span)
        if language == OTHER:
            sector.languages = len({repositories[i["repo"]].get("language") or OTHER for i in items})
        # A margin inside each sector keeps its blips off the divider lines.
        margin = min(0.035, span * 0.12)
        for issue in sorted(items, key=_key):
            digest = hashlib.sha256(_key(issue).encode("utf-8")).digest()
            age = age_days(issue.get("created", ""), today)
            rings[ring_of(age)] += 1
            theta = sector.start + margin + (span - 2 * margin) * _unit(digest, 0)
            batch = batches[(issue.get("repo", ""), str(issue.get("created", ""))[:10])]
            r = radius_for(age, _unit(digest, 4), 0.4 if batch > 1 else 0.24)
            replied = bool(issue.get("maintainer_replied"))
            sector.blips.append((math.sin(theta) * r, -math.cos(theta) * r, replied))
            sector.count += 1
            sector.replied += replied
            sector.fresh += opened_in_last(age, 30)
        sectors.append(sector)
        angle += span
    return Scope(
        generated_at=generated_at,
        total=total,
        replied=sum(s.replied for s in sectors),
        rings=rings,
        sectors=sectors,
        languages=len(by_language),
    )


# ---- Drawing -------------------------------------------------------------------------------------


def _n(value: float) -> str:
    """Coordinates with one decimal, without a trailing .0, to keep the files small and stable."""
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _point(cx: float, cy: float, r: float, theta: float) -> tuple[float, float]:
    return cx + math.sin(theta) * r, cy - math.cos(theta) * r


def _wedge(cx: float, cy: float, r: float, start: float, end: float) -> str:
    x1, y1 = _point(cx, cy, r, start)
    x2, y2 = _point(cx, cy, r, end)
    large = 1 if end - start > math.pi else 0
    if end - start >= 2 * math.pi - 1e-9:  # a single sector is the whole disc
        return f"M{_n(cx - r)} {_n(cy)}a{_n(r)} {_n(r)} 0 1 0 {_n(2 * r)} 0a{_n(r)} {_n(r)} 0 1 0 {_n(-2 * r)} 0Z"
    return f"M{_n(cx)} {_n(cy)}L{_n(x1)} {_n(y1)}A{_n(r)} {_n(r)} 0 {large} 1 {_n(x2)} {_n(y2)}Z"


def _dots(cx: float, cy: float, r: float, points: Iterable[tuple[float, float]]) -> str:
    # Zero-length segments with round caps draw as dots: one short path per group instead of a
    # <circle> per issue keeps 2,000 blips at about 25 KB.
    return "".join(f"M{_n(cx + x * r)} {_n(cy + y * r)}h0" for x, y in points)


def _ticks(cx: float, cy: float, r: float) -> str:
    parts = []
    for degree in range(0, 360, 5):
        theta = math.radians(degree)
        length = 7 if degree % 30 == 0 else 3.5
        x1, y1 = _point(cx, cy, r, theta)
        x2, y2 = _point(cx, cy, r + length, theta)
        parts.append(f"M{_n(x1)} {_n(y1)}L{_n(x2)} {_n(y2)}")
    return "".join(parts)


def plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def link(sector: Sector, up: str = "") -> str:
    """Where a slice leads: the issue list filtered to its language, or every beginner page for Other.

    ``up`` is the path back to the site root ("../" from /stats/, "" from home).
    """
    if sector.language == OTHER:
        return f"{up}beginner/"
    return f"{up}issues/?{urllib.parse.urlencode({'language': sector.language, 'level': 'beginner'})}"


def sector_label(sector: Sector) -> str:
    return sector.language if sector.language != OTHER else f"{sector.languages} more languages"


def short_label(sector: Sector) -> str:
    """The name printed on the dial: the language, or "21 more" for the grouped rest."""
    return sector.language if sector.language != OTHER else f"{sector.languages} more"


def label_width(text: str, size: float) -> float:
    """Width of ``text`` set in the mono font at ``size`` (every glyph is 0.6 em wide)."""
    return len(text) * size * 0.6


def sector_summary(sector: Sector) -> str:
    """'Rust: 239 free beginner issues, 53 with a maintainer reply, 31 opened in the last 30 days'."""
    return (
        f"{sector_label(sector)}: {plural(sector.count, 'free beginner issue', 'free beginner issues')}, "
        f"{sector.replied:,} with a maintainer reply, {sector.fresh:,} opened in the last 30 days"
    )


def _labels(scope: Scope, cx: float, cy: float, r: float, size: float) -> list[tuple[Sector, float, float, str]]:
    """(sector, x, y, text-anchor) for each sector label, outside the ticks, pushed apart so none overlap."""
    placed = []
    gap = r + 16
    for sector in scope.sectors:
        s, c = math.sin(sector.mid), -math.cos(sector.mid)
        x, y = cx + s * gap, cy + c * gap
        anchor = "start" if s > 0.3 else "end" if s < -0.3 else "middle"
        y += size * 0.35 + (size * 0.45 if c > 0.6 else -size * 0.3 if c < -0.6 else 0)
        placed.append([sector, x, y, anchor])
    # Labels on the same side stack vertically; keep a line of space between neighbours.
    for side in ("start", "end"):
        column = sorted((p for p in placed if p[3] == side), key=lambda p: p[2])
        for above, below in itertools.pairwise(column):
            if below[2] - above[2] < size * 1.3:
                below[2] = above[2] + size * 1.3
    return [tuple(p) for p in placed]  # type: ignore[misc]


def _inner_labels(scope: Scope, cx: float, cy: float, r: float, size: float = 17) -> dict[int, tuple[float, float]]:
    """Centres for the narrow-screen labels inside the rim; a label that would touch one already placed
    moves inward along its slice."""
    boxes: list[tuple[float, float, float, float]] = []
    placed: dict[int, tuple[float, float]] = {}
    for sector in sorted(scope.sectors, key=lambda s: -s.count):
        half_w, half_h = label_width(short_label(sector), size) / 2 + 4, size * 0.6
        for share in (0.84, 0.7, 0.58, 0.46):
            x, y = _point(cx, cy, r * share, sector.mid)
            box = (x - half_w, y - half_h, x + half_w, y + half_h)
            if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in boxes):
                break
        boxes.append(box)
        placed[id(sector)] = (x, y)
    return placed


def _instrument(
    scope: Scope,
    cx: float,
    cy: float,
    r: float,
    *,
    label_size: float,
    link: Callable[[Sector], str] | None,
    labels: bool = True,
    counts: bool = True,
    focusable: Callable[[Sector], bool] | None = None,
    ring_label_size: float | None = None,
) -> list[str]:
    """The disc: face, rings, sweep, sectors with their blips and labels, ticks and the middle."""
    sweep = math.radians(SWEEP_DEGREES)
    sx, sy = _point(cx, cy, r, sweep)
    out = [
        f'<circle class="s-face" cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r)}"/>',
        f'<path class="s-wedge" d="{_wedge(cx, cy, r, sweep - math.radians(WEDGE_DEGREES), sweep)}"/>',
        *(f'<circle class="s-ring" cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r * radius)}"/>' for radius in RADII[:-1]),
    ]
    if len(scope.sectors) > 1:
        dividers = "".join(
            "M{} {}L{} {}".format(_n(cx), _n(cy), *map(_n, _point(cx, cy, r, sector.start))) for sector in scope.sectors
        )
        out.append(f'<path class="s-div" d="{dividers}"/>')
    out.append(f'<path class="s-sweep" d="M{_n(cx)} {_n(cy)}L{_n(sx)} {_n(sy)}"/>')
    label_at = {id(sector): (x, y, anchor) for sector, x, y, anchor in _labels(scope, cx, cy, r, label_size)}
    inner_at = _inner_labels(scope, cx, cy, r)
    for sector in scope.sectors:
        quiet = _dots(cx, cy, r, ((x, y) for x, y, replied in sector.blips if not replied))
        heard = _dots(cx, cy, r, ((x, y) for x, y, replied in sector.blips if replied))
        parts = [f'<path class="s-hit" d="{_wedge(cx, cy, r, sector.start, sector.end)}"/>']
        if quiet:
            parts.append(f'<path class="b-q" d="{quiet}"/>')
        if heard:
            parts.append(f'<path class="b-r" d="{heard}"/>')
        if labels:
            x, y, anchor = label_at[id(sector)]
            # Without counts (the social image, which must not go stale) the rest is just "Other".
            name = short_label(sector) if counts else sector.language
            count = f' <tspan class="s-count">{sector.count:,}</tspan>' if counts else ""
            parts.append(
                f'<text class="s-label" x="{_n(x)}" y="{_n(y)}" text-anchor="{anchor}">{escape(name)}{count}</text>'
            )
            # A second, shorter label inside the rim for narrow screens, where the outer ones are cropped
            # off (scope.css shows one set or the other; the standalone images hide this one).
            ix, iy = inner_at[id(sector)]
            parts.append(
                f'<text class="s-label-in" x="{_n(ix)}" y="{_n(iy + 6)}" text-anchor="middle">{escape(name)}</text>'
            )
        if link:
            # The <title> names the link and is the tooltip a mouse user sees on hover. A slice whose
            # language also has a chip next to the dial stays out of the tab order (the chip is the stop).
            text = escape(sector_summary(sector), quote=True)
            tab = "" if focusable is None or focusable(sector) else ' tabindex="-1"'
            out.append(
                f'<a class="sc" href="{escape(link(sector), quote=True)}"{tab}>'
                f"<title>{text}</title>{''.join(parts)}</a>"
            )
        else:
            out.append(f'<g class="sc">{"".join(parts)}</g>')
    out.append(f'<path class="s-tick" d="{_ticks(cx, cy, r)}"/>')
    # Ring ages along the 12 o'clock line, just left of it, in the order you read outward.
    for radius, (_, text) in zip(RADII[:-1], RINGS, strict=False):
        out.append(
            f'<text class="s-ring-label" x="{_n(cx - 5)}" '
            f'y="{_n(cy - r * radius + (ring_label_size or label_size) * 0.95)}" '
            f'text-anchor="end">{text}</text>'
        )
    out.append(f'<circle class="s-now" cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(r * 0.022)}"/>')
    return out


def summary(scope: Scope, beginner_projects: int, *, lead: bool = True) -> str:
    """One plain paragraph that says what the picture shows, for the caption and the card's <desc>.

    ``lead`` False drops the opening count, for a page (/stats/) that has just printed it.
    """
    if not scope.total:
        return "No free beginner issues right now. New ones show up here at the next check."
    week, older = scope.rings[0], scope.rings[-1]
    top = max(scope.sectors, key=lambda s: s.count if s.language != OTHER else -1)
    opening = (
        f"{plural(scope.total, 'free beginner issue', 'free beginner issues')} in "
        f"{plural(beginner_projects, 'project', 'projects')}, one dot each."
        if lead
        else "One dot for each issue."
    )
    most = f" {top.language} has the most of any one language, {top.count:,}." if top.language != OTHER else ""
    return (
        f"{opening} The closer to the middle, the newer "
        f"the issue: {week:,} opened in the last 7 days and {older:,} more than a year ago. "
        f"Green dots have a reply from a maintainer ({scope.replied:,} of them).{most}"
    )


PAGE_LABEL_SIZE = 16  # .s-label in scope.css
PAGE_RING_LABEL_SIZE = 14  # .s-ring-label in scope.css


def _label_span(scope: Scope, cx: float, cy: float, r: float, size: float) -> tuple[float, float]:
    """Left and right edge of the dial with its outer labels, so the viewBox can end where the ink does."""
    left, right = cx - r - 8, cx + r + 8
    for sector, x, _, anchor in _labels(scope, cx, cy, r, size):
        width = label_width(f"{short_label(sector)} {sector.count:,}", size)
        start = x - width if anchor == "end" else x - width / 2 if anchor == "middle" else x
        left, right = min(left, start), max(right, start + width)
    return math.floor(left - 2), math.ceil(right + 2)


def disc(
    scope: Scope,
    *,
    beginner_projects: int,
    link: Callable[[Sector], str],
    id_prefix: str = "scope",
    focusable: Callable[[Sector], bool] | None = None,
) -> str:
    """The instrument as inline SVG for a page. Colors come from scope.css, so it follows the theme.

    The viewBox is cropped to the outer labels, so the dial starts on the page's left edge. Phones crop
    the labels off too: --crop-w and --crop-x are the width and left shift (scope.css) that make the
    disc alone fill the column. ``focusable`` False takes a slice out of the tab order.
    """
    cx, cy, r = 380, 300, 226
    title = f"Radar scope: {plural(scope.total, 'free beginner issue', 'free beginner issues')} by language and age"
    parts = _instrument(
        scope,
        cx,
        cy,
        r,
        label_size=PAGE_LABEL_SIZE,
        link=link,
        focusable=focusable,
        ring_label_size=PAGE_RING_LABEL_SIZE,
    )
    left, right = _label_span(scope, cx, cy, r, PAGE_LABEL_SIZE)
    width = right - left
    rim = 2 * (r + 8)  # the disc with its ticks
    crop_w = 100 * width / rim
    crop_x = 100 * (cx - r - 8 - left) / rim
    return (
        # The label ring needs about 40 units above and below the ticks, so the box starts at y=28.
        f'<svg class="scope" viewBox="{left} 28 {width} 540" '
        f'style="--crop-w:{crop_w:.2f}%;--crop-x:{crop_x:.2f}%" role="group" '
        f'aria-labelledby="{id_prefix}-title">'
        f'<title id="{id_prefix}-title">{escape(title)}</title>'
        f"{''.join(parts)}</svg>"
    )


def _style(theme: Mapping[str, str]) -> str:
    return (
        "<style>"
        f".s-bg{{fill:{theme['bg']}}}"
        f".s-face{{fill:{theme['surface']};stroke:{theme['line2']};stroke-width:1}}"
        f".s-ring{{fill:none;stroke:{theme['ink3']};stroke-width:1;opacity:.35}}"
        f".s-div{{fill:none;stroke:{theme['line']};stroke-width:1}}"
        f".s-tick{{fill:none;stroke:{theme['ink3']};stroke-width:1;opacity:.55}}"
        f".s-wedge{{fill:{theme['accent']};opacity:.07}}"
        f".s-sweep{{stroke:{theme['accent']};stroke-width:1.5;opacity:.75}}"
        ".s-hit{fill:transparent}"
        f".b-q{{fill:none;stroke:{theme['ink3']};stroke-width:3.4;stroke-linecap:round;opacity:.8}}"
        f".b-r{{fill:none;stroke:{theme['accent']};stroke-width:5.2;stroke-linecap:round}}"
        f".s-label{{font:500 15px {MONO};fill:{theme['ink2']}}}"
        f".s-count{{fill:{theme['ink3']};font-weight:400}}"
        ".s-label-in{display:none}"
        f".s-ring-label{{font:400 15px {MONO};fill:{theme['ink3']};paint-order:stroke;stroke:{theme['surface']};"
        "stroke-width:4px;stroke-linejoin:round}"
        f".s-now{{fill:{theme['time']}}}"
        f".c-brand{{font:600 24px {SANS};fill:{theme['ink']}}}"
        f".c-big{{font:600 88px {SANS};fill:{theme['ink']};letter-spacing:-2px}}"
        f".c-sub{{font:400 25px {SANS};fill:{theme['ink2']}}}"
        f".c-key{{font:400 16px {MONO};fill:{theme['ink2']}}}"
        f".c-meta{{font:400 16px {MONO};fill:{theme['ink3']}}}"
        f".c-url{{font:500 16px {MONO};fill:{theme['accent_ink']}}}"
        f".c-rule{{stroke:{theme['line2']};stroke-width:1}}"
        f".c-mark{{fill:none;stroke:{theme['accent']};stroke-width:3}}"
        f".c-mark-dot{{fill:{theme['time']}}}"
        f".c-dot-r{{fill:{theme['accent']}}}"
        f".c-dot-q{{fill:{theme['ink3']};opacity:.8}}"
        "</style>"
    )


def checked_text(generated_at: str) -> str:
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    day = dt.date.fromisoformat(generated_at[:10])
    return f"{day.day} {months[day.month - 1]} {day.year}, {generated_at[11:16]} UTC"


def card(scope: Scope, *, beginner_projects: int, theme: str = "light", live: bool = True) -> str:
    """The standalone 1200x630 image: the disc on the left, a readout on the right.

    ``live`` False leaves every count out (the committed social image, which must not go stale).
    """
    colors = THEMES[theme]
    cx, cy, r = 410, 315, 230
    x0 = 820
    title = "Open Source Radar scope"
    desc = summary(scope, beginner_projects) if live else "Every dot is one free beginner issue on Open Source Radar."
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" '
        'aria-labelledby="t d">',
        f'<title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>',
        _style(colors),
        '<rect class="s-bg" width="1200" height="630"/>',
        *_instrument(scope, cx, cy, r, label_size=15, link=None, counts=live),
        # The readout.
        f'<g transform="translate({x0} 72)"><circle class="c-mark" cx="12" cy="12" r="10.5"/>'
        '<circle class="c-mark" cx="12" cy="12" r="4.5" style="stroke-width:2.4"/>'
        '<circle class="c-mark-dot" cx="12" cy="12" r="1.8"/></g>',
        f'<text class="c-brand" x="{x0 + 34}" y="93">Open Source Radar</text>',
    ]
    if live:
        parts += [
            f'<text class="c-big" x="{x0 - 4}" y="210">{scope.total:,}</text>',
            f'<text class="c-sub" x="{x0}" y="252">free beginner issues</text>',
            f'<text class="c-sub" x="{x0}" y="285">in {plural(beginner_projects, "project", "projects")}</text>',
            f'<line class="c-rule" x1="{x0}" y1="326" x2="1160" y2="326"/>',
            f'<circle class="c-dot-r" cx="{x0 + 5}" cy="359" r="5"/>',
            f'<text class="c-key" x="{x0 + 22}" y="365">maintainer replied {scope.replied:,}</text>',
            f'<circle class="c-dot-q" cx="{x0 + 5}" cy="391" r="3.4"/>',
            f'<text class="c-key" x="{x0 + 22}" y="397">no reply yet {scope.total - scope.replied:,}</text>',
            f'<text class="c-key" x="{x0}" y="433">middle: new, edge: older</text>',
            f'<text class="c-meta" x="{x0}" y="545">checked {escape(checked_text(scope.generated_at))}</text>',
        ]
    else:
        parts += [
            f'<text class="c-sub" x="{x0}" y="200" style="font-size:40px;font-weight:600;fill:{colors["ink"]}">'
            "Beginner issues</text>",
            f'<text class="c-sub" x="{x0}" y="248" style="font-size:40px;font-weight:600;fill:{colors["ink"]}">'
            "you can still</text>",
            f'<text class="c-sub" x="{x0}" y="296" style="font-size:40px;font-weight:600;fill:{colors["ink"]}">'
            "pick up</text>",
            f'<line class="c-rule" x1="{x0}" y1="340" x2="1160" y2="340"/>',
            f'<text class="c-key" x="{x0}" y="378">one dot per free issue</text>',
            f'<text class="c-key" x="{x0}" y="406">middle: new, edge: older</text>',
            f'<circle class="c-dot-r" cx="{x0 + 5}" cy="436" r="5"/>',
            f'<text class="c-key" x="{x0 + 22}" y="442">maintainer replied</text>',
            f'<text class="c-meta" x="{x0}" y="545">checked through the day</text>',
        ]
    parts += [f'<text class="c-url" x="{x0}" y="573">radar.tanbirramim.com</text>', "</svg>", ""]
    return "\n".join(parts)


def figure(
    scope: Scope,
    *,
    beginner_projects: int,
    link: Callable[[Sector], str],
    id_prefix: str = "scope",
    indent: str = "",
    extra: Iterable[str] = (),
    lead: bool = True,
    focusable: Callable[[Sector], bool] | None = None,
) -> list[str]:
    """The scope on a page: the dial, then a caption with the same facts in words, a key and the scan time.

    English on purpose (``lang="en"``, no i18n keys), like the maker block, so a translated page around it
    keeps its language. ``extra`` lines go at the end of the caption (the home page adds its language chips;
    on phones scope.css lifts them to just under the dial). ``lead`` False starts the caption without the
    total, for a page that has just printed it.
    """
    when = escape(checked_text(scope.generated_at))
    dial = disc(scope, beginner_projects=beginner_projects, link=link, id_prefix=id_prefix, focusable=focusable)
    return [
        f'{indent}<figure class="scope-figure" lang="en">',
        f'{indent}  <div class="scope-dial">{dial}</div>',
        f'{indent}  <figcaption class="scope-cap">',
        f'{indent}    <p class="scope-sum">{escape(summary(scope, beginner_projects, lead=lead))}</p>',
        f'{indent}    <ul class="scope-key" role="list">'
        '<li><span class="key-dot key-r" aria-hidden="true"></span>A maintainer replied</li>'
        '<li><span class="key-dot key-q" aria-hidden="true"></span>No reply yet</li>'
        '<li><span class="key-ring" aria-hidden="true"></span>Rings at 7 days, 30 days, 90 days and a year</li></ul>',
        *(f"{indent}    {line}" for line in extra),
        f'{indent}    <p class="scope-when">Checked <time datetime="{escape(scope.generated_at, quote=True)}">'
        f"{when}</time>. Each slice links to its issues.</p>",
        f"{indent}  </figcaption>",
        f"{indent}</figure>",
    ]
