"""Tests for /learn/ (the guide rendered on the site) and /resources/ (the checked library).

The learn tests render the real guide/*.md into a temporary site, so a chapter that stops rendering, a
heading that loses its anchor or a link that points nowhere fails here. The resources tests hold every
entry in data/resources.json to the promise the page makes: a link, a topic, a level and a checked date.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from pages import common, learn, markdown, resources

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "guide"


def is_day(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    dt.date.fromisoformat(value)
    return True


def visible_text(page: str) -> str:
    body = re.sub(r"<(script|style|pre|code)\b.*?</\1>", " ", page, flags=re.S)
    return re.sub(r"<[^>]+>", " ", body)


class ResourcesDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = json.loads((ROOT / "data" / "resources.json").read_text(encoding="utf-8"))
        self.categories = {c["id"] for c in self.data["categories"]}
        self.levels = set(self.data["fields"]["level"])

    def test_every_resource_has_a_url_category_level_and_checked_date(self) -> None:
        self.assertGreater(len(self.data["resources"]), 0)
        for item in self.data["resources"]:
            with self.subTest(resource=item.get("title")):
                self.assertTrue(item.get("title", "").strip())
                self.assertRegex(item.get("url", ""), r"^https?://[^\s]+$")
                self.assertIn(item.get("category"), self.categories)
                self.assertIn(item.get("level"), self.levels)
                self.assertTrue(is_day(item.get("last_checked")), item.get("last_checked"))
                self.assertLessEqual(item["last_checked"], dt.date.today().isoformat())
                self.assertTrue(item.get("why", "").strip(), "each resource says why it is listed")

    def test_language_codes_have_names(self) -> None:
        for item in self.data["resources"]:
            for code in item.get("languages", []):
                self.assertIn(resources.base_language(code), resources.LANGUAGE_NAMES, f"{item['title']}: {code}")

    def test_kinds_have_labels(self) -> None:
        for item in self.data["resources"]:
            self.assertIn(item["kind"], resources.KINDS, item["title"])


class MarkdownTest(unittest.TestCase):
    def render(self, text: str) -> markdown.Rendered:
        return markdown.render(text, lambda url: (url, url.startswith("http")))

    def test_headings_get_github_anchors(self) -> None:
        out = self.render("# Title\n\n## Developer Certificate of Origin (DCO)\n\n### A bot asked me. Is that normal?")
        self.assertEqual(out.title, "Title")
        self.assertIn('<h2 id="developer-certificate-of-origin-dco">', out.html)
        self.assertIn('<h3 id="a-bot-asked-me-is-that-normal">', out.html)

    def test_inline_marks_links_and_escaping(self) -> None:
        out = self.render("Use **`git <cmd>`** and [the docs](https://example.org) or *this*.")
        self.assertIn("<strong><code>git &lt;cmd&gt;</code></strong>", out.html)
        self.assertIn('<a href="https://example.org" rel="noopener">the docs', out.html)
        self.assertIn("<em>this</em>", out.html)

    def test_raw_html_is_escaped_and_comments_dropped(self) -> None:
        out = self.render("<!-- hidden -->\n<script>alert(1)</script>")
        self.assertNotIn("hidden", out.html)
        self.assertNotIn("<script>", out.html)
        self.assertIn("&lt;script&gt;", out.html)

    def test_code_fence_table_quote_and_lists(self) -> None:
        text = (
            "```bash\ngit commit -s  # adds <you>\n```\n\n"
            "| Command | What |\n| --- | --- |\n| `a | b` | pipe in code |\n\n"
            "> **Tip:** one\n>\n> two\n\n"
            "- outer\n  - inner\n\n"
            "1. first\n2. second\n\n"
            "- [ ] tick me\n- [x] done\n"
        )
        html = self.render(text).html
        self.assertIn('<pre class="code" data-lang="bash"><code>git commit -s  # adds &lt;you&gt;</code></pre>', html)
        self.assertIn('<td data-label="Command"><code>a | b</code></td>', html)
        self.assertIn('<div class="table-wrap"><table>', html, "two columns stay a table on phones")
        wide = self.render("| A | B | C |\n| --- | --- | --- |\n| 1 | 2 | 3 |").html
        self.assertIn('<div class="table-wrap table-stack">', wide)
        corner = self.render("| | Large | Small |\n| --- | --- | --- |\n| Reply | slow | fast |").html
        self.assertIn('<thead><tr><td></td><th scope="col">Large</th>', corner, "an empty corner is no header")
        self.assertIn("<blockquote><p><strong>Tip:</strong> one</p><p>two</p></blockquote>", html)
        self.assertIn("<ul><li>outer<ul><li>inner</li></ul></li></ul>", html)
        self.assertIn("<ol><li>first</li><li>second</li></ol>", html)
        self.assertIn('<ul class="checklist"><li><input type="checkbox" id="task-1">', html)
        self.assertIn('id="task-2" checked>', html)


class LearnLinksTest(unittest.TestCase):
    def setUp(self) -> None:
        files = {"05-first-pull-request.md": "first-pull-request", "faq.md": "faq"}
        self.link = learn.link_for(files, "faq", "../../")

    def test_guide_links_stay_on_the_site(self) -> None:
        self.assertEqual(
            self.link("05-first-pull-request.md#2-create-a-branch"),
            ("../../learn/first-pull-request/#2-create-a-branch", False),
        )
        self.assertEqual(self.link("faq.md#nobody-has-replied"), ("#nobody-has-replied", False))
        self.assertEqual(self.link("README.md"), ("../../learn/", False))
        self.assertEqual(self.link("../issues/README.md"), ("../../issues/", False))

    def test_radar_links_become_relative_and_old_filters_open_the_issue_list(self) -> None:
        self.assertEqual(self.link("https://radar.tanbirramim.com/welcoming/"), ("../../welcoming/", False))
        self.assertEqual(self.link("https://radar.tanbirramim.com/?signal=docs"), ("../../issues/?signal=docs", False))

    def test_other_repository_files_and_the_web_open_elsewhere(self) -> None:
        self.assertEqual(
            self.link("../languages/javascript.md#setup"),
            (f"{common.REPO_URL}/blob/main/languages/javascript.md#setup", True),
        )
        self.assertEqual(self.link("bn/README.md"), (f"{learn.GUIDE_URL}bn/README.md", True))
        self.assertEqual(self.link("https://git-scm.com"), ("https://git-scm.com", True))


class RenderedPagesTest(unittest.TestCase):
    """Render /learn/ and /resources/ from the real guide and data into a temporary site."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        shutil.copytree(GUIDE, cls.root / "guide")
        (cls.root / "data").mkdir()
        shutil.copy(ROOT / "data" / "resources.json", cls.root / "data" / "resources.json")
        for page in ("issues", "first-pr", "for-you", "welcoming", "programs", "adopt"):
            (cls.root / "site" / page).mkdir(parents=True)
            (cls.root / "site" / page / "index.html").write_text("<!doctype html>", encoding="utf-8")
        (cls.root / "site" / "index.html").write_text("<!doctype html>", encoding="utf-8")
        cls.ctx = common.Context(
            root=cls.root,
            generated_at="2026-12-26T05:17:00Z",
            issues=[{"level": "beginner"}, {"level": "beginner"}, {"level": "help-wanted"}],
        )
        cls.res_written = resources.render(cls.ctx)
        cls.written = learn.render(cls.ctx)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def page(self, slug: str) -> str:
        return (self.root / "site" / slug / "index.html").read_text(encoding="utf-8")

    def test_every_guide_page_renders(self) -> None:
        chapters = sorted(p.name for p in GUIDE.glob("*.md") if p.name != "README.md")
        self.assertEqual(len(self.written), len(chapters) + 1)
        for file in chapters:
            slug = learn.chapter_slug(file)
            with self.subTest(chapter=file):
                self.assertIn(f"learn/{slug}", self.written)
                page = self.page(f"learn/{slug}")
                text = visible_text(page)
                for mark in ("**", "](", "<!--", "| ---"):
                    self.assertNotIn(mark, text, f"{file} shows raw Markdown {mark!r}")
                # Every heading in the chapter is on the page with its GitHub anchor.
                source = (GUIDE / file).read_text(encoding="utf-8")
                for heading in re.findall(r"^#{2,3} (.+)$", source, re.M):
                    self.assertIn(f'id="{markdown.github_slug(heading)}"', page, heading)

    def test_other_languages_keep_each_link_and_its_comma_on_one_line(self) -> None:
        page = self.page(f"learn/{learn.chapter_slug('02-setup.md')}")
        line = re.search(r'<p class="ch-langs note">(.*?)</p>', page, re.S).group(1)
        items = re.findall(r'<span class="ch-lang">(<a [^>]*>.*?</a>)(,?)</span>', line, re.S)
        self.assertGreater(len(items), 2)
        # Every item but the last ends with its own comma, inside the span, so a line can't start with ", ".
        self.assertEqual([comma for _, comma in items], [","] * (len(items) - 1) + [""])
        self.assertNotIn("</a>,", re.sub(r'<span class="ch-lang">.*?</span>', "", line, flags=re.S))
        css = (ROOT / "site" / "assets" / "css" / "learn.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.ch-lang\s*\{[^}]*white-space:\s*nowrap")

    def test_chapter_links_resolve_to_pages_and_anchors(self) -> None:
        site = self.root / "site"
        for slug in self.written:
            page_path = site / slug / "index.html"
            page = page_path.read_text(encoding="utf-8")
            # The page's own content (the chrome and assets are checked by the site-wide link tests).
            content = page.split("<!-- content:learn -->")[1].split("<!-- /content:learn -->")[0]
            for href in re.findall(r'href="([^"]+)"', content):
                if href.startswith(("http://", "https://")):
                    continue
                path, _, anchor = href.partition("#")
                path = path.split("?")[0]
                target = (page_path.parent / path).resolve() if path else page_path
                if target.is_dir():
                    target = target / "index.html"
                with self.subTest(page=slug, href=href):
                    self.assertTrue(target.is_file(), f"{slug}: {href}")
                    # The stand-in pages (issues/, first-pr/, ...) are empty, so only check anchors on ours.
                    text = target.read_text(encoding="utf-8") if target.suffix == ".html" else ""
                    if anchor and text != "<!doctype html>":
                        self.assertIn(f'id="{anchor}"', text, f"{slug}: {href}")

    def test_overview_has_the_seven_steps_and_links_the_practice_pages(self) -> None:
        page = self.page("learn")
        self.assertEqual(len(re.findall(r'<li class="lp-step', page)), 7)
        for href in ('href="../first-pr/"', 'href="../issues/?level=beginner"', 'href="../for-you/?mode=next"'):
            self.assertIn(href, page)
        # The beginner count comes from the issues of this render.
        self.assertRegex(page, r'Beginner issues</span><span class="chip-count">2</span>')
        self.assertNotIn("issues.json", page)

    def test_chapter_text_is_the_guide_word_for_word(self) -> None:
        page = self.page("learn/first-pull-request")
        self.assertIn("Never work on the default branch of your fork.", page)
        self.assertIn('<input type="checkbox" id="first-pull-request-check-1">', page)
        self.assertIn('rel="next"', page)
        self.assertIn('rel="prev"', page)

    def test_resources_page_lists_every_resource_with_its_checked_date(self) -> None:
        self.assertTrue(self.res_written)
        data = json.loads((ROOT / "data" / "resources.json").read_text(encoding="utf-8"))
        page = self.page("resources")
        self.assertEqual(page.count('<li class="res-item"'), len(data["resources"]))
        for item in data["resources"]:
            with self.subTest(resource=item["title"]):
                self.assertIn(f'href="{common.esc(item["url"])}"', page)
                self.assertIn(common.esc(item["why"]), page)
        self.assertEqual(page.count("<time datetime="), len(data["resources"]))
        for category in data["categories"]:
            self.assertIn(f'id="topic-{category["id"]}"', page)
        self.assertIn('class="empty-state res-empty" hidden', page)
        self.assertNotIn("issues.json", page)

    def test_resources_page_is_skipped_without_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ctx = common.Context(root=Path(tmp), generated_at="2026-12-26T05:17:00Z")
            self.assertFalse(resources.render(ctx))
            self.assertFalse(learn.render(ctx))


if __name__ == "__main__":
    unittest.main()
