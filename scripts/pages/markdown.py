"""A small Markdown to HTML renderer for the guide chapters (stdlib only).

It covers what guide/*.md uses and nothing more: ATX headings, paragraphs, fenced code, block quotes,
pipe tables, bullet and numbered lists (nested by indentation, with GitHub task boxes), inline code,
links, bold and italic, and HTML comments (dropped). Raw HTML in the source is escaped, never passed
through.

Heading ids follow GitHub's anchor rules, so links like ``08-reviews.md#when-ci-fails`` keep working
once they are rewritten to on-site URLs. Links go through ``link`` (a function from the Markdown URL
to ``(href, external)``) so the caller decides where each one points.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

LinkFn = Callable[[str], tuple[str, bool]]

ICON_EXTERNAL = (
    '<svg class="icon icon-ext" viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
    '<path d="M6 3.5H3.5v9h9V10M9 3h4v4M13 3 7.5 8.5"/></svg>'
)

FENCE = re.compile(r"^(\s*)(```|~~~)\s*([\w+-]*)\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
LIST_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
TASK = re.compile(r"^\[( |x|X)\]\s+(.*)$")
COMMENT = re.compile(r"^\s*<!--.*-->\s*$")


def github_slug(text: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped, spaces to hyphens."""
    plain = strip_inline(text).lower()
    out = []
    for ch in plain:
        if ch == " ":
            out.append("-")
        elif ch in ("-", "_") or unicodedata.category(ch)[0] in ("L", "M", "N"):
            out.append(ch)
    return "".join(out)


def strip_inline(text: str) -> str:
    """Heading text without Markdown marks: links keep their text, code and emphasis lose the marks."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "")
    text = re.sub(r"(\*\*|__)(.+?)\1", r"\2", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", text)
    return text


@dataclass
class Heading:
    level: int
    text: str
    slug: str


@dataclass
class Rendered:
    title: str
    html: str
    headings: list[Heading] = field(default_factory=list)


class Renderer:
    def __init__(self, link: LinkFn, *, task_prefix: str = "task") -> None:
        self.link = link
        self.task_prefix = task_prefix
        self.headings: list[Heading] = []
        self._slugs: dict[str, int] = {}
        self._tasks = 0

    # ---- inline -----------------------------------------------------------------------------

    def inline(self, text: str) -> str:
        codes: list[str] = []

        def keep_code(match: re.Match[str]) -> str:
            codes.append(f"<code>{html.escape(match.group(2), quote=False)}</code>")
            return f"\x00{len(codes) - 1}\x00"

        text = re.sub(r"(`+)(.+?)\1", keep_code, text)
        links: list[str] = []

        def keep_link(match: re.Match[str]) -> str:
            label, url = match.group(1), match.group(2).strip()
            href, external = self.link(url)
            inner = self._emphasis(html.escape(label, quote=False))
            inner = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], inner)
            if external:
                links.append(f'<a href="{html.escape(href)}" rel="noopener">{inner}{ICON_EXTERNAL}</a>')
            else:
                links.append(f'<a href="{html.escape(href)}">{inner}</a>')
            return f"\x01{len(links) - 1}\x01"

        text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", keep_link, text)
        text = self._emphasis(html.escape(text, quote=False))
        text = re.sub(r"\x01(\d+)\x01", lambda m: links[int(m.group(1))], text)
        return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)

    @staticmethod
    def _emphasis(text: str) -> str:
        text = re.sub(r"\*\*(?!\s)(.+?)(?<!\s)\*\*", r"<strong>\1</strong>", text)
        return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)

    # ---- blocks -----------------------------------------------------------------------------

    def heading_id(self, text: str) -> str:
        base = github_slug(text)
        seen = self._slugs.get(base, 0)
        self._slugs[base] = seen + 1
        return base if seen == 0 else f"{base}-{seen}"

    def blocks(self, lines: list[str]) -> list[str]:
        out: list[str] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip() or COMMENT.match(line):
                i += 1
                continue
            fence = FENCE.match(line)
            if fence:
                i = self._code(lines, i, fence, out)
                continue
            heading = HEADING.match(line)
            if heading:
                level, text = len(heading.group(1)), heading.group(2)
                slug = self.heading_id(text)
                self.headings.append(Heading(level, strip_inline(text), slug))
                out.append(f'<h{level} id="{html.escape(slug)}">{self.inline(text)}</h{level}>')
                i += 1
                continue
            if line.lstrip().startswith(">"):
                inner = []
                while i < len(lines) and lines[i].lstrip().startswith(">"):
                    inner.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                out.append("<blockquote>" + "".join(self.blocks(inner)) + "</blockquote>")
                continue
            if line.lstrip().startswith("|") and i + 1 < len(lines) and TABLE_RULE.match(lines[i + 1]):
                i = self._table(lines, i, out)
                continue
            if LIST_ITEM.match(line):
                i = self._list(lines, i, out)
                continue
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not self._starts_block(lines, i):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{self.inline(' '.join(para))}</p>")
        return out

    def _starts_block(self, lines: list[str], i: int) -> bool:
        line = lines[i]
        return bool(
            FENCE.match(line)
            or HEADING.match(line)
            or line.lstrip().startswith(">")
            or LIST_ITEM.match(line)
            or COMMENT.match(line)
            or (line.lstrip().startswith("|") and i + 1 < len(lines) and TABLE_RULE.match(lines[i + 1]))
        )

    def _code(self, lines: list[str], i: int, fence: re.Match[str], out: list[str]) -> int:
        indent, mark, lang = len(fence.group(1)), fence.group(2), fence.group(3)
        body = []
        i += 1
        while i < len(lines) and not lines[i].strip().startswith(mark):
            body.append(lines[i][indent:] if lines[i][:indent].strip() == "" else lines[i])
            i += 1
        code = html.escape("\n".join(body), quote=False)
        attr = f' data-lang="{html.escape(lang)}"' if lang else ""
        out.append(f'<pre class="code"{attr}><code>{code}</code></pre>')
        return i + 1

    def _table(self, lines: list[str], i: int, out: list[str]) -> int:
        def cells(row: str) -> list[str]:
            row = row.strip()
            if row.startswith("|"):
                row = row[1:]
            if row.endswith("|"):
                row = row[:-1]
            # Split on pipes that are not inside inline code.
            parts, buf, in_code = [], [], False
            for ch in row:
                if ch == "`":
                    in_code = not in_code
                if ch == "|" and not in_code:
                    parts.append("".join(buf).strip())
                    buf = []
                else:
                    buf.append(ch)
            parts.append("".join(buf).strip())
            return parts

        head = cells(lines[i])
        i += 2
        rows = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            rows.append(cells(lines[i]))
            i += 1
        # The empty corner of a comparison table names nothing, so it isn't a header.
        thead = "".join(f'<th scope="col">{self.inline(c)}</th>' if c.strip() else "<td></td>" for c in head)
        # Each cell carries its column name, so a wide table can stack into labelled rows on a phone.
        labels = [html.escape(strip_inline(c)) for c in head]

        def cell(index: int, text: str) -> str:
            label = labels[index] if index < len(labels) else ""
            attr = f' data-label="{label}"' if label else ""
            return f"<td{attr}>{self.inline(text)}</td>"

        body = "".join("<tr>" + "".join(cell(n, c) for n, c in enumerate(row)) + "</tr>" for row in rows)
        cls = "table-wrap table-stack" if len(head) >= 3 else "table-wrap"
        out.append(f'<div class="{cls}"><table><thead><tr>{thead}</tr></thead><tbody>{body}</tbody></table></div>')
        return i

    def _list(self, lines: list[str], i: int, out: list[str]) -> int:
        first = LIST_ITEM.match(lines[i])
        assert first
        base = len(first.group(1))
        ordered = first.group(2)[0].isdigit()
        items: list[list[str]] = []
        while i < len(lines):
            line = lines[i]
            match = LIST_ITEM.match(line)
            if match and len(match.group(1)) == base:
                if match.group(2)[0].isdigit() != ordered:
                    break
                items.append([match.group(3)])
                i += 1
                continue
            if not line.strip():
                # A blank line ends the list unless the next line is still inside it.
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                nxt_item = LIST_ITEM.match(nxt)
                indent = len(nxt) - len(nxt.lstrip())
                if nxt.strip() and (indent > base or (nxt_item and len(nxt_item.group(1)) == base)):
                    items[-1].append("")
                    i += 1
                    continue
                break
            indent = len(line) - len(line.lstrip())
            if indent > base:
                items[-1].append(line)
                i += 1
                continue
            break
        start = ""
        if ordered:
            number = int(re.match(r"\d+", first.group(2)).group())  # type: ignore[union-attr]
            start = f' start="{number}"' if number != 1 else ""
        tasks = all(TASK.match(item[0]) for item in items)
        tag = "ol" if ordered else "ul"
        cls = ' class="checklist"' if tasks else ""
        parts = [f"<{tag}{cls}{start}>"]
        for item in items:
            parts.append(self._item(item, tasks))
        parts.append(f"</{tag}>")
        out.append("".join(parts))
        return i

    def _item(self, item: list[str], tasks: bool) -> str:
        text, rest = item[0], item[1:]
        # Continuation lines that are not a nested block join the first line's paragraph.
        head = [text]
        while rest and rest[0].strip() and not self._starts_block(rest, 0):
            head.append(rest.pop(0).strip())
        line = " ".join(head)
        nested = ""
        if rest:
            indent = min((len(r) - len(r.lstrip()) for r in rest if r.strip()), default=0)
            nested = "".join(self.blocks([r[indent:] for r in rest]))
        task = TASK.match(line) if tasks else None
        if task:
            self._tasks += 1
            box_id = f"{self.task_prefix}-{self._tasks}"
            checked = " checked" if task.group(1).lower() == "x" else ""
            return (
                f'<li><input type="checkbox" id="{box_id}"{checked}>'
                f'<label for="{box_id}">{self.inline(task.group(2))}</label>{nested}</li>'
            )
        return f"<li>{self.inline(line)}{nested}</li>"


def render(text: str, link: LinkFn, *, task_prefix: str = "task") -> Rendered:
    """Render a guide page. The first ``# heading`` becomes ``title`` and is left out of ``html``."""
    lines = text.replace("\r\n", "\n").split("\n")
    title = ""
    for index, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:].strip()
            lines = lines[:index] + lines[index + 1 :]
            break
    renderer = Renderer(link, task_prefix=task_prefix)
    body = "\n".join(renderer.blocks(lines))
    return Rendered(title=title, html=body, headings=renderer.headings)
