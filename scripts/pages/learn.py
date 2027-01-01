"""/learn/: the path from zero to a first merged pull request and on to regular contributor.

Owner: the learn page builder. Source: the contribution guide in guide/*.md, rendered on the site with the
small Markdown renderer in markdown.py. Pages written:

    site/learn/index.html            the path in seven steps, the chapter list and the translations
    site/learn/<chapter>/index.html  one page per chapter (why-contribute, setup, ...), plus faq and glossary

The chapter text is the guide itself, word for word; only links change (chapter to chapter links stay on
the site, links to Radar pages become relative so forks on github.io work). The seven steps and the short
lines on them are ours, written from the chapters they point to.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from . import common, markdown

SLUG = "learn"
TITLE = "Learn"
LEDE = "How contributing works, step by step, from your first fork to a merged pull request."

GUIDE_URL = f"{common.REPO_URL}/blob/main/guide/"
TRANSLATE_URL = f"{common.REPO_URL}/issues?q=is%3Aissue+is%3Aopen+label%3Atranslation"
WORDS_PER_MINUTE = 200
ICON_ARROW = common.ICON_ARROW
ICON_EXTERNAL = common.ICON_EXTERNAL


@dataclass
class Chapter:
    file: str  # "05-first-pull-request.md"
    slug: str  # "first-pull-request"
    number: int | None  # 5, or None for the FAQ and the glossary
    title: str  # "Your first pull request, step by step"
    summary: str  # its "You will learn" line in guide/README.md
    text: str
    minutes: int

    @property
    def label(self) -> str:
        if self.number:
            return f"Chapter {self.number}"
        return "FAQ" if self.slug == "faq" else "Glossary"


# The path: key, title, body, the chapters to read (slug or slug#anchor) and what to do on Radar.
# An action is (href from the site root, key, label, a file that must exist or "").
STEPS = (
    (
        "learn.step1",
        "What open source is, and what counts",
        "Open source projects share their code so anyone can use it, read it and suggest changes. "
        "A clearer error message, a bug you reproduced or a fixed line in the docs all count, and small "
        "first steps are normal.",
        ("why-contribute",),
        (("issues/?signal=docs", "learn.step1Do", "Browse documentation issues", "issues/index.html"),),
    ),
    (
        "learn.step2",
        "Git and GitHub basics",
        "Install Git, make a GitHub account and learn the handful of commands you will use every day: "
        "clone, branch, commit, push. Setting it all up once takes about an hour.",
        ("setup",),
        (("resources/?category=git-github", "learn.step2Do", "Git and GitHub resources", "resources/index.html"),),
    ),
    (
        "learn.step3",
        "Find a project and an issue",
        "Start from a tool you already use. Look for a project that merges outside pull requests and answers "
        "newcomers, then pick a small issue that nobody has claimed yet.",
        ("choose-a-project", "find-an-issue"),
        (
            ("issues/?level=beginner", "learn.step3Do", "Beginner issues", "issues/index.html"),
            ("welcoming/", "learn.step3Do2", "Projects that welcome newcomers", "welcoming/index.html"),
        ),
    ),
    (
        "learn.step4",
        "Ask to work on it",
        "Read the contributing guide and its rules first. Then leave a short comment that shows you understood "
        "the problem and says what you plan to change.",
        ("rules-before-you-start", "communication#claiming-an-issue"),
        (("learn/faq/#do-i-need-to-ask-before-working-on-an-issue", "learn.step4Do", "Do I need to ask first?", ""),),
    ),
    (
        "learn.step5",
        "Make the pull request",
        "Fork, branch, reproduce the problem, write a test and make the smallest change that fixes it. Run the "
        "checks, push, and say what was wrong, what you changed and how you checked it.",
        ("first-pull-request", "reading-a-codebase"),
        (("first-pr/", "learn.step5Do", "Track it with the first PR checklist", "first-pr/index.html"),),
    ),
    (
        "learn.step6",
        "Handle review",
        "Change requests are normal and mean someone read your work. Push fixes to the same branch, answer "
        "kindly, and give busy maintainers about a week before one polite follow-up.",
        ("reviews",),
        (("learn/faq/#after-you-open-the-pull-request", "learn.step6Do", "Questions people ask while they wait", ""),),
    ),
    (
        "learn.step7",
        "After your first PR",
        "Go deeper in the same project rather than wider. Take a slightly bigger issue, review other people's "
        "work, and look at programs that mentor or pay contributors.",
        ("keep-going",),
        (
            ("for-you/?mode=next", "learn.step7Do", "Find your next step", "for-you/index.html"),
            ("programs/", "learn.step7Do2", "Programs and deadlines", "programs/index.html"),
        ),
    ),
)
# Steps 1 and 2 happen on main, 3 to 6 on your branch, and 7 is the merge, as on the home page path.
BRANCH_STEPS = (3, 4, 5, 6)


# ---- Reading the guide ------------------------------------------------------------------------


def chapter_slug(file: str) -> str:
    return re.sub(r"^\d+-", "", file.removesuffix(".md"))


def reading_minutes(text: str) -> int:
    prose = re.sub(r"```.*?```", " ", text, flags=re.S)
    return max(1, math.ceil(len(re.findall(r"[\w'’-]+", prose)) / WORDS_PER_MINUTE))


def page_title(text: str, fallback: str) -> str:
    match = re.search(r"^# (.+)$", text, re.M)
    return re.sub(r"^\d+\.\s*", "", match.group(1).strip()) if match else fallback


def load_chapters(guide: Path) -> list[Chapter]:
    """The chapters in the order of the table in guide/README.md, then the FAQ and the glossary."""
    readme = (guide / "README.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\|\s*(\d+)\s*\|\s*\[([^\]]+)\]\(([\w.-]+\.md)\)\s*\|\s*(.*?)\s*\|\s*$", readme, re.M)
    chapters = []
    for number, title, file, summary in rows:
        path = guide / file
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            chapters.append(Chapter(file, chapter_slug(file), int(number), title, summary, text, reading_minutes(text)))
    extras = {
        match.group(2): match.group(3).strip()
        for match in re.finditer(r"^- \[([^\]]+)\]\(((?:faq|glossary)\.md)\):\s*(.*)$", readme, re.M)
    }
    for file in ("faq.md", "glossary.md"):
        path = guide / file
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            summary = extras.get(file, "")
            summary = summary[:1].upper() + summary[1:]  # "fork, upstream, ..." opens a sentence here
            chapters.append(
                Chapter(file, chapter_slug(file), None, page_title(text, file), summary, text, reading_minutes(text))
            )
    return chapters


def short_version(guide: Path) -> list[str]:
    readme = (guide / "README.md").read_text(encoding="utf-8")
    block = re.search(r"^## The short version\n(.*?)(?=^## |\Z)", readme, re.M | re.S)
    if not block:
        return []
    return [m.group(1).strip() for m in re.finditer(r"^\d+\.\s+(.+)$", block.group(1), re.M)]


def translations(guide: Path) -> list[dict[str, str]]:
    """The translation table in guide/README.md: language name, folder and how much is done."""
    readme = (guide / "README.md").read_text(encoding="utf-8")
    block = re.search(r"<!-- translation-progress:start -->(.*?)<!-- translation-progress:end -->", readme, re.S)
    rows = re.findall(
        r"^\|\s*\[([^\]]+)\]\(([\w-]+)/README\.md\)\s*\|\s*([^|]+?)\s*\|", block.group(1) if block else "", re.M
    )
    return [
        {"name": name, "folder": folder, "done": done}
        for name, folder, done in rows
        if (guide / folder / "README.md").is_file()
    ]


def is_complete(done: str) -> bool:
    """'12 of 12 pages (100%)' is complete, '9 of 12 pages (75%)' is not."""
    match = re.match(r"\s*(\d+)\s+of\s+(\d+)", done)
    return bool(match) and match.group(1) == match.group(2)


def progress(done: str) -> str:
    """'12 of 12 pages (100%)' -> '12 of 12 pages'."""
    return re.sub(r"\s*\(\d+%\)", "", done)


def link_for(files: dict[str, str], current: str, up: str) -> markdown.LinkFn:
    """Rewrite a guide link for a page at /learn/<current>/; ``up`` leads back to the site root."""

    def link(url: str) -> tuple[str, bool]:
        path, _, anchor = url.partition("#")
        frag = f"#{anchor}" if anchor else ""
        if not path:
            return frag, False
        if path in files:
            target = files[path]
            if target == current and frag:
                return frag, False
            return f"{up}learn/{target}/{frag}", False
        if path == "README.md":
            return f"{up}learn/{frag}", False
        if path == "../issues/README.md":
            return f"{up}issues/{frag}", False
        if path.startswith("../"):
            return f"{common.REPO_URL}/blob/main/{path[3:]}{frag}", True
        site = re.match(r"https://radar\.tanbirramim\.com/(.*)$", url)
        if site:
            rest = site.group(1)
            # Old home page filter links (/?signal=docs) open the issue list, where the filters live now.
            return f"{up}{'issues/' + rest if rest.startswith('?') else rest}", False
        if re.fullmatch(r"[\w-]+/README\.md", path):
            return f"{GUIDE_URL}{path}{frag}", True
        return url, url.startswith(("http://", "https://"))

    return link


# ---- Small pieces -------------------------------------------------------------------------------


def _ext(href: str, text: str, cls: str = "") -> str:
    attr = f' class="{cls}"' if cls else ""
    return f'<a{attr} href="{common.esc(href)}" rel="noopener">{common.esc(text)}{ICON_EXTERNAL}</a>'


def _key(key: str, text: str, values: dict[str, str] | None = None) -> str:
    vals = f" data-i18n-values='{common.esc(json.dumps(values, ensure_ascii=False))}'" if values else ""
    return f'<span data-i18n="{key}"{vals}>{common.esc(text)}</span>'


def chapter_href(chapter: Chapter, up: str) -> str:
    return f"{up}learn/{chapter.slug}/"


def step_actions(ctx: common.Context, actions, up: str, counts: dict[str, int], skip: str = "") -> list[str]:
    out = []
    for href, key, label, needs in actions:
        if (needs and not ctx.exists(needs)) or (skip and href.startswith(skip)):
            continue
        count = counts.get(href)
        if count == 0:
            continue
        tail = f'<span class="chip-count">{common.num(count)}</span>' if count else ""
        link = f'<a class="arrow-link" href="{up}{common.esc(href)}">{_key(key, label)}{tail}{ICON_ARROW}</a>'
        out.append(f"<li>{link}</li>")
    return out


def action_counts(ctx: common.Context) -> dict[str, int]:
    """Live counts shown next to some actions, from the data of this render."""
    resources = ctx.data("resources", {}) or {}
    return {
        "issues/?level=beginner": sum(1 for issue in ctx.issues if issue.get("level") == "beginner"),
        "resources/?category=git-github": sum(
            1 for item in resources.get("resources", []) if item.get("category") == "git-github"
        ),
    }


# ---- /learn/ ------------------------------------------------------------------------------------


def step_list(ctx: common.Context, by_slug: dict[str, Chapter], up: str) -> list[str]:
    counts = action_counts(ctx)
    items = []
    for index, (key, title, body, refs, actions) in enumerate(STEPS, start=1):
        reads = []
        for ref in refs:
            slug, _, anchor = ref.partition("#")
            chapter = by_slug.get(slug)
            if chapter:
                href = chapter_href(chapter, up) + (f"#{anchor}" if anchor else "")
                reads.append(
                    f'<li><a class="lp-read" href="{common.esc(href)}"><span class="lp-read-n meta">'
                    f'{common.esc(chapter.label)}</span><span class="lp-read-t">{common.esc(chapter.title)}</span>'
                    f'<span class="lp-read-m meta">{chapter.minutes} min</span></a></li>'
                )
        dos = step_actions(ctx, actions, up, counts)
        classes = ["lp-step"]
        if index in BRANCH_STEPS:
            classes.append("on-branch")
        if index == BRANCH_STEPS[0]:
            classes.append("is-fork")
        if index == len(STEPS):
            classes.append("is-merge")
        lane = ""
        if index == 1:
            lane = '<span class="lp-lane meta" aria-hidden="true">main</span>'
        elif index == BRANCH_STEPS[0]:
            lane = '<span class="lp-lane lp-lane-b meta" aria-hidden="true">your-branch</span>'
        elif index == len(STEPS):
            lane = '<span class="lp-lane lp-lane-m meta" aria-hidden="true">merged</span>'
        lines = [
            f'          <li class="{" ".join(classes)}" id="step-{index}">',
            f'            <span class="lp-dot" aria-hidden="true"></span>{lane}',
            f'            <p class="lp-n meta">Step {index} of {len(STEPS)}</p>',
            f'            <h3 class="h3" data-i18n="{key}">{common.esc(title)}</h3>',
            f'            <p class="lp-body" data-i18n="{key}Body">{common.esc(body)}</p>',
        ]
        if reads:
            lines.append(f'            <ul class="lp-reads" role="list">{"".join(reads)}</ul>')
        if dos:
            lines.append(f'            <ul class="lp-dos" role="list">{"".join(dos)}</ul>')
        lines.append("          </li>")
        items += lines
    return items


def overview(ctx: common.Context, chapters: list[Chapter], guide: Path) -> list[str]:
    up = "../"
    by_slug = {c.slug: c for c in chapters}
    numbered = [c for c in chapters if c.number]
    minutes = sum(c.minutes for c in numbered)
    langs = translations(guide)
    short = short_version(guide)

    facts = [f"{len(numbered)} chapters", "an FAQ and a glossary", f"about {minutes} minutes of reading"]
    complete = [lang for lang in langs if is_complete(lang["done"])]
    if complete:
        facts.append(f"translated in full into {len(complete)} languages")
    if len(langs) > len(complete):
        facts.append(f"{len(langs) - len(complete)} more in progress")
    body = [
        '    <header class="page-head wrap learn-head">',
        f'      <h1 class="page-title" data-i18n="learn.title">{common.esc(TITLE)}</h1>',
        f'      <p class="lede" data-i18n="learn.lede">{common.esc(LEDE)}</p>',
        # The short answer to "how do I make my first open source contribution?", English for now (no key).
        f'      <p class="learn-answer" id="answer" lang="en">{common.esc(answer(len(numbered)))}</p>',
        '      <div class="learn-actions">',
    ]
    if numbered:
        body.append(
            f'        <a class="btn btn-primary" href="{chapter_href(numbered[0], up)}">'
            f"{_key('learn.start', 'Start with chapter 1')}{ICON_ARROW}</a>"
        )
    if ctx.exists("first-pr/index.html"):
        body.append(
            f'        <a class="btn btn-quiet" href="{up}first-pr/">'
            f"{_key('learn.checklist', 'Open the first PR checklist')}</a>"
        )
    body += [
        "      </div>",
        f'      <p class="learn-facts meta">{" · ".join(common.esc(f) for f in facts)}</p>',
        "    </header>",
        f"    <!-- content:{SLUG} -->",
        '    <section class="wrap section learn-path" aria-labelledby="path-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="path-title">'
        '<span data-i18n="learn.pathTitle1">Seven steps from zero to merged.</span> '
        '<span class="muted" data-i18n="learn.pathTitle2">Read the chapter, then do it on Radar.</span></h2>',
        "      </div>",
        '      <div class="lp-grid">',
        '        <ol class="lp-steps" role="list">',
        *step_list(ctx, by_slug, up),
        "        </ol>",
    ]
    if short:
        inline = markdown.Renderer(link_for({c.file: c.slug for c in chapters}, "", up)).inline
        body += [
            '        <aside class="lp-short" aria-labelledby="short-title">',
            '          <h3 class="h4" id="short-title" data-i18n="learn.shortTitle">Check before every pull '
            "request</h3>",
            '          <ul class="lp-short-list">',
            *(f"            <li>{inline(item)}</li>" for item in short),
            "          </ul>",
            "        </aside>",
        ]
    body += ["      </div>", "    </section>"]

    rows = []
    for chapter in chapters:
        rows.append(
            f'<li><a class="lc-row" href="{chapter_href(chapter, up)}">'
            f'<span class="lc-n meta">{common.esc(chapter.label)}</span>'
            f'<span class="lc-t">{common.esc(chapter.title)}</span>'
            f'<span class="lc-s">{common.esc(chapter.summary)}</span>'
            f'<span class="lc-m meta">{chapter.minutes} min</span></a></li>'
        )
    body += [
        '    <section class="wrap section learn-chapters" aria-labelledby="chapters-title">',
        '      <div class="section-head">',
        '        <h2 class="h2" id="chapters-title"><span data-i18n="learn.chaptersTitle1">The whole guide.</span> '
        '<span class="muted" data-i18n="learn.chaptersTitle2">Read it in order the first time, then come back '
        "to the checklists.</span></h2>",
        "      </div>",
        f'      <ol class="lc-list" role="list">{"".join(rows)}</ol>',
        "    </section>",
    ]
    if langs:
        items = "".join(
            f"<li>{_ext(GUIDE_URL + t['folder'] + '/README.md', t['name'], 'lt-name')}"
            f'<span class="lt-done meta">{common.esc(progress(t["done"]))}</span></li>'
            for t in langs
        )
        body += [
            '    <section class="wrap section learn-langs" aria-labelledby="langs-title">',
            '      <div class="section-head">',
            '        <h2 class="h2" id="langs-title">'
            '<span data-i18n="learn.langsTitle1">Read it in your language.</span> '
            '<span class="muted" data-i18n="learn.langsTitle2">Translated by contributors, '
            "page by page.</span></h2>",
            f'        <a class="arrow-link" href="{TRANSLATE_URL}" rel="noopener">'
            f"{_key('learn.langsHelp', 'Help translate')}{ICON_EXTERNAL}</a>",
            "      </div>",
            f'      <ul class="lt-list" role="list">{items}</ul>',
            "    </section>",
        ]
    body.append(f"    <!-- /content:{SLUG} -->")
    return body


# ---- /learn/<chapter>/ --------------------------------------------------------------------------


def chapter_page(ctx: common.Context, chapters: list[Chapter], index: int, guide: Path) -> list[str]:
    chapter = chapters[index]
    up = "../../"
    files = {c.file: c.slug for c in chapters}
    rendered = markdown.render(chapter.text, link_for(files, chapter.slug, up), task_prefix=f"{chapter.slug}-check")
    html_body = rendered.html
    # The closing "Next: [chapter](file)" line gives way to the pager below.
    html_body = re.sub(r"\n?<p>Next: <a [^>]*>.*?</a></p>\s*$", "", html_body)
    # An opening paragraph becomes the lede; chapters that start with a heading use their summary.
    first = re.match(r"<p>(.*?)</p>\n?", html_body)
    if first:
        lede = first.group(1)
        html_body = html_body[first.end() :]
    else:
        lede = common.esc(chapter.summary)
    title = page_title(chapter.text, chapter.title)
    total = sum(1 for c in chapters if c.number)
    if chapter.number:
        meta = f"Chapter {chapter.number} of {total} · {chapter.minutes} min read"
    else:
        meta = f"{chapter.label} · {chapter.minutes} min read"
    toc = [h for h in rendered.headings if h.level == 2 and h.text != "Checklist"]

    steps_label = _key("learn.pathLink", "The seven steps")
    nav = [f'<li><a href="{up}learn/"><span class="cn-n meta"></span>{steps_label}</a></li>']
    for other in chapters:
        current = ' aria-current="page"' if other is chapter else ""
        number = other.number or ""
        nav.append(
            f'<li><a href="{chapter_href(other, up)}"{current}><span class="cn-n meta">{number}</span>'
            f"<span>{common.esc(other.title)}</span></a></li>"
        )

    pager = []
    if index > 0:
        prev = chapters[index - 1]
        pager.append(
            f'<a class="pager-link pager-prev" href="{chapter_href(prev, up)}" rel="prev">'
            '<span class="meta" data-i18n="learn.prev">Previous</span>'
            f'<span class="pager-t">{common.esc(prev.title)}</span></a>'
        )
    if index + 1 < len(chapters):
        nxt = chapters[index + 1]
        pager.append(
            f'<a class="pager-link pager-next" href="{chapter_href(nxt, up)}" rel="next">'
            '<span class="meta" data-i18n="learn.next">Next</span>'
            f'<span class="pager-t">{common.esc(nxt.title)}</span></a>'
        )

    # Where this chapter sits on the path, and what to do on Radar once you have read it.
    do_block = []
    step = next((s for s in STEPS if any(ref.partition("#")[0] == chapter.slug for ref in s[3])), None)
    if step:
        number = STEPS.index(step) + 1
        dos = step_actions(ctx, step[4], up, action_counts(ctx), skip=f"learn/{chapter.slug}/")
        dos.append(
            f'<li><a class="arrow-link" href="{up}learn/#step-{number}">{_key("learn.seePath", "See the whole path")}'
            f"{ICON_ARROW}</a></li>"
        )
        do_block = [
            '        <aside class="ch-do" aria-labelledby="do-title">',
            f'          <p class="meta">Step {number} of {len(STEPS)}</p>',
            f'          <h2 class="h4" id="do-title" data-i18n="{step[0]}">{common.esc(step[1])}</h2>',
            f'          <ul class="lp-dos" role="list">{"".join(dos)}</ul>',
            "        </aside>",
        ]

    langs = [t for t in translations(guide) if (guide / t["folder"] / chapter.file).is_file()]
    body = [
        '    <nav class="crumbs wrap" aria-label="Breadcrumb">',
        f'      <a href="{up}learn/">{_key("learn.title", "Learn")}</a> <span aria-hidden="true">/</span> '
        f'<span aria-current="page">{common.esc(chapter.label)}</span>',
        "    </nav>",
        '    <header class="page-head wrap ch-head">',
        f'      <p class="ch-meta meta">{common.esc(meta)}</p>',
        f'      <h1 class="page-title">{common.esc(title)}</h1>',
        f'      <p class="lede">{lede}</p>',
        "    </header>",
        f"    <!-- content:{SLUG} -->",
        '    <div class="wrap ch-grid">',
        '      <nav class="ch-nav" aria-label="All chapters">',
        '        <details class="ch-nav-fold" open>',
        f'          <summary class="ch-side-title">{_key("learn.allChapters", "All chapters")}</summary>',
        f'          <ol role="list">{"".join(nav)}</ol>',
        "        </details>",
        # learn.js keeps the fold in step with the window; this closes it before the first paint, so the chapter
        # doesn't jump up when that script arrives.
        '        <script>if (matchMedia("(max-width: 64rem)").matches) '
        "document.currentScript.previousElementSibling.open = false;</script>",
        "      </nav>",
        f'      <article class="prose ch-article" data-chapter="{common.esc(chapter.slug)}">',
        html_body,
    ]
    if 'class="checklist"' in html_body:
        body.append(
            '        <p class="ch-check-note note">'
            f"{_key('learn.checkNote', 'Tick the boxes as you go. Your ticks stay in this browser only.')}</p>"
        )
    body += do_block
    body.append(f'        <nav class="pager" aria-label="Previous and next chapter">{"".join(pager)}</nav>')
    if langs:
        # One unbreakable item per language, comma included: the line could otherwise break between a
        # link's icon and its comma and start the next line with ", ".
        items = [_ext(f"{GUIDE_URL}{t['folder']}/{chapter.file}", t["name"]) for t in langs]
        links = " ".join(
            f'<span class="ch-lang">{item}{"," if i < len(items) - 1 else ""}</span>' for i, item in enumerate(items)
        )
        label = _key("learn.otherLangs", "This chapter in other languages:")
        body.append(f'        <p class="ch-langs note">{label} {links}</p>')
    source = _key("learn.source", "This chapter lives in the Radar repository, and anyone can suggest a change:")
    body += [
        f'        <p class="ch-edit note">{source} {_ext(GUIDE_URL + chapter.file, "guide/" + chapter.file)}</p>',
        "      </article>",
    ]
    if len(toc) > 1:
        body += [
            '      <nav class="ch-toc" aria-labelledby="toc-title">',
            f'        <h2 class="ch-side-title" id="toc-title">{_key("learn.onThisPage", "On this page")}</h2>',
            '        <ul role="list">'
            + "".join(f'<li><a href="#{common.esc(h.slug)}">{common.esc(h.text)}</a></li>' for h in toc)
            + "</ul>",
            "      </nav>",
        ]
    body += ["    </div>", f"    <!-- /content:{SLUG} -->"]
    return body


# What /learn/ is called in search results and by assistants; the page itself keeps the short "Learn".
SEARCH_TITLE = "How to make your first open source contribution"


def answer(chapters: int) -> str:
    return (
        "To make your first open source contribution: pick a beginner issue in a language you know a little, say "
        "in the issue that you are working on it, fork the repository, fix it on a branch, open a pull request "
        f"that links the issue, and answer review until it is merged. The {chapters} chapters below go through each "
        "step, and the rules that catch people out (CLA, DCO sign-off, AI policies)."
    )


def render(ctx: common.Context) -> bool | list[str]:
    """Write /learn/ and one page per chapter; returns every slug written (for the sitemap)."""
    guide = ctx.root / "guide"
    if not (guide / "README.md").is_file():
        return False
    chapters = load_chapters(guide)
    numbered = [c for c in chapters if c.number]
    if not numbered:
        return False
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=SEARCH_TITLE,
            description=f"The path from your first fork to a merged pull request, in seven steps and {len(numbered)} "
            "short chapters, with checklists and links to beginner issues.",
            body=overview(ctx, chapters, guide),
            section="learn",
            next_kind="learn",
            css="learn",
            i18n="learn",
            scripts=("learn.js",),
            authored=True,
            breadcrumbs=[("Open Source Radar", common.SITE_URL), ("Learn", f"{common.SITE_URL}{SLUG}/")],
        ),
    )
    written = [SLUG]
    for index, chapter in enumerate(chapters):
        slug = f"{SLUG}/{chapter.slug}"
        heading = page_title(chapter.text, chapter.title)
        ctx.write_page(
            slug,
            common.document(
                slug=slug,
                title=f"{heading} | Learn",
                description=chapter.summary or LEDE,
                body=chapter_page(ctx, chapters, index, guide),
                section="learn",
                next_kind="learn",
                css="learn",
                i18n="learn",
                scripts=("learn.js",),
                page_type="TechArticle",
                # No author: contributors wrote some chapters (git log guide/), so a chapter names Radar's maker
                # as publisher only, never as the author of someone else's words.
                breadcrumbs=[
                    ("Open Source Radar", common.SITE_URL),
                    ("Learn", f"{common.SITE_URL}{SLUG}/"),
                    (heading, f"{common.SITE_URL}{slug}/"),
                ],
                page_extra={
                    "headline": heading,
                    "isPartOf": [{"@id": f"{common.SITE_URL}{SLUG}/#page"}, {"@id": common.WEBSITE["@id"]}],
                    **({"timeRequired": f"PT{chapter.minutes}M"} if chapter.minutes else {}),
                },
            ),
        )
        written.append(slug)
    return written
