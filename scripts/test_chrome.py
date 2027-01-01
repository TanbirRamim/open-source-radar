"""Tests for scripts/chrome.py: the shared header, "What next" block and footer on every page."""

import html
import itertools
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

import chrome
import radar

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
STATIC_PAGES = ("issues/index.html", "first-pr/index.html", "for-you/index.html", "badge/index.html", "404.html")


def english_messages() -> dict[str, str]:
    """The en table of site/assets/i18n.js (one key per line, like the footer.stale test reads it)."""
    source = (SITE / "assets" / "i18n.js").read_text(encoding="utf-8")
    block = source.split("    en: {\n", 1)[1].split("\n    },\n", 1)[0]
    messages = {}
    for line in block.splitlines():
        match = re.match(r'^      "?([\w.]+)"?: (".*"),$', line)
        if match:
            messages[match.group(1)] = json.loads(match.group(2))
    return messages


def write(root: Path, rel: str, text: str = "<!doctype html><html><body><main></main></body></html>") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def minimal_site(root: Path, *extra: str) -> chrome.Site:
    """The hand-written pages only (what a checkout has before render), plus any ``extra`` files.

    The full issue list lives at issues/; the home page (index.html) is written by render.
    """
    write(
        root,
        "issues/index.html",
        '<main id="main"><div id="start"></div><p id="summary"></p><option value="welcoming">',
    )
    for rel in ("first-pr/index.html", "for-you/index.html", "badge/index.html"):
        write(root, rel)
    for rel in extra:
        if "::" in rel:  # "path::text": a page holding that text
            path, text = rel.split("::", 1)
            write(root, path, text)
            continue
        write(root, rel.split("#")[0], "".join(f'<p id="{part}"></p>' for part in rel.split("#")[1:]))
    return chrome.Site(root)


def visible(rows: list, states: set[str]) -> list:
    """Rows the CSS in style.css shows for a set of <html data-*> flags."""
    shown = []
    for row, when, unless, _lead in rows:
        if when and not states & set(when.split()):
            continue
        if unless and states & set(unless.split()):
            continue
        shown.append(row)
    return shown


ALL_OPTIONAL = (
    "beginner/index.html",
    "beginner/gsoc/index.html",
    "welcoming/index.html",
    "feeds/index.html",
    "feeds/programs.ics",
    "programs/index.html#gsoc#funding#outreachy",
    "first-pr/index.html#my-prs#teach",
    "contributor/index.html::<main data-contributor-ready>",
    "stats/index.html",
    "stats/2026-11/index.html",
    "llms.txt",
)


class HrefTests(unittest.TestCase):
    def test_header_links_are_relative_at_every_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp))
            for up, page in (("", ""), ("../", "first-pr/"), ("../../", "beginner/go/"), ("../../../", "a/b/c/")):
                with self.subTest(page=page):
                    header = "\n".join(chrome.header_html(up, page, "issues", site))
                    self.assertIn(f'class="brand" href="{up or "./"}"', header)
                    self.assertIn(f'href="{up}issues/" data-dest="issues"', header)
                    self.assertIn(f'href="{up}badge/" data-dest="maintainers"', header)

    def test_the_404_page_links_relative_to_its_base(self):
        # 404.html sets <base href> to the site root, so its links are written from the root and
        # never name a host or a folder: they work on the custom domain and on a github.io fork.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            minimal_site(root)
            write(
                root,
                "404.html",
                '<html><head><base href="/"><!-- chrome:head --><!-- /chrome:head --></head><body>'
                "<!-- chrome:header section=none --><!-- /chrome:header --><main>"
                "<!-- chrome:next kind=404 --><!-- /chrome:next --></main>"
                "<!-- chrome:footer --><!-- /chrome:footer -->",
            )
            chrome.stamp_site(root)
            page = (root / "404.html").read_text(encoding="utf-8")
        regions = "".join(re.findall(r"<!-- chrome:\w+[^>]*-->(.*?)<!-- /chrome:", page, re.S))
        hrefs = re.findall(r'(?:href|src)="([^"]+)"', regions)
        for href in hrefs:
            if href.startswith("https://"):
                continue
            self.assertFalse(href.startswith(("/", "../")), href)
        self.assertIn('href="first-pr/"', page)
        self.assertNotIn('aria-current="page"', page)

    def test_a_link_to_a_spot_on_the_same_page_is_just_the_fragment(self):
        self.assertEqual(chrome.rel_href("first-pr/#my-prs", "../", "first-pr/"), "#my-prs")
        self.assertEqual(chrome.rel_href("first-pr/#my-prs", "../", "for-you/"), "../first-pr/#my-prs")
        self.assertEqual(chrome.rel_href("#start", "", ""), "#start")
        self.assertEqual(chrome.rel_href("#start", "../", "beginner/"), "../#start")
        self.assertEqual(chrome.rel_href("", "", ""), "./")
        self.assertEqual(chrome.rel_href("#start", "", None), "./#start")

    def test_the_chrome_never_names_the_site_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), *ALL_OPTIONAL)
            text = "\n".join(
                chrome.head_html("../")
                + chrome.header_html("../", "first-pr/", "first-pr", site)
                + chrome.footer_html("../", "first-pr/", site, home=True)
                + [line for kind in chrome.NEXT for line in chrome.next_html(kind, "../", "x/", site, {"lang": "Go"})]
            )
        for host in ("tanbirramim.github.io", "radar.tanbirramim.com", radar.SITE_URL):
            self.assertNotIn(host, text)

    def test_chrome_builds_urls_without_os_path(self):
        source = (ROOT / "scripts" / "chrome.py").read_text(encoding="utf-8")
        self.assertNotIn("os.path", source)
        self.assertIn("posixpath", source)


class AnnounceTests(unittest.TestCase):
    def test_the_bar_is_a_named_region_and_waits_for_the_programs_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(chrome.announce_html("../", "first-pr/", minimal_site(root)), [])
            bar = chrome.announce_html("../", "first-pr/", minimal_site(root, "programs/index.html"))
        # The bar sits above the header and outside <main>, so it is in no landmark unless it is one
        # itself: a <section> with a name. The name is keyed, so it follows the reader's language.
        label = english_messages()["announce.label"]
        self.assertTrue(
            bar[0].startswith(
                f'<section class="announce" id="announce" aria-label="{label}" data-i18n-aria-label="announce.label" '
            ),
            bar[0],
        )
        # site.js shows it once there is a date to show.
        self.assertTrue(bar[0].endswith(' data-src="../data/deadlines.json" hidden>'), bar[0])
        self.assertEqual(bar[-1], "</section>")
        self.assertIn('<a class="announce-more" href="../programs/">', "\n".join(bar))


class SiteTests(unittest.TestCase):
    def test_ids_in_either_quote_style_and_not_in_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "p/index.html", '<p id="one"></p><p id=\'two\'></p><!-- <p id="ghost"></p> -->')
            site = chrome.Site(root)
            self.assertEqual(site.ids("p/index.html"), {"one", "two"})
            self.assertTrue(site.check("p/index.html#two"))
            self.assertFalse(site.check("p/index.html#ghost"))
            self.assertFalse(site.check("missing/index.html"))

    def test_links_follow_the_pages_that_exist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = minimal_site(root)
            header = "\n".join(chrome.header_html("", "", "issues", site))
            footer = "\n".join(chrome.footer_html("", "", site))
            self.assertNotIn('data-dest="programs"', header)
            self.assertNotIn("programs/", footer)
            self.assertNotIn("contributor/", footer)
            self.assertNotIn("#my-prs", header + footer)
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(
                Path(tmp),
                "programs/index.html",
                "contributor/index.html::<main data-contributor-ready>",
                "first-pr/index.html#my-prs",
            )
            header = "\n".join(chrome.header_html("", "", "issues", site))
            footer = "\n".join(chrome.footer_html("", "", site))
            self.assertIn('data-dest="programs"', header)
            self.assertIn('href="contributor/"', footer)
            # The quiet "Tracked" link in the header tools (shown by CSS while the tracker has issues).
            self.assertIn('class="tracked-link" href="first-pr/#my-prs"', header)

    def test_the_contributor_form_alone_does_not_turn_on_its_links(self):
        # A page that is only a username form isn't linked. The one that shows merged PRs says so on <main>.
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), 'contributor/index.html::<main class="wrap">')
            self.assertFalse(site.has("contributor"))
        self.assertTrue(chrome.Site(SITE).has("contributor"), "the committed page shows merged PRs, so it is linked")

    def test_a_redirect_page_does_not_count_as_the_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = minimal_site(root)
            write(root, "programs/index.html", '<html data-redirect><meta http-equiv="refresh" content="0; url=../">')
            self.assertFalse(site.has("programs"))
            self.assertTrue(chrome.Site(root).exists("first-pr/index.html"))


class NextTests(unittest.TestCase):
    STATE_SETS: ClassVar[list[set[str]]] = [
        set(c) for n in range(4) for c in itertools.combinations(("tracking", "merged", "history"), n)
    ]
    CTX: ClassVar[dict[str, str]] = {"lang": "Python", "slug": "web", "docs": "yes", "prev": "2026-10"}

    # The page each kind sits on: it exists whenever the kind is stamped.
    OWN_PAGE: ClassVar[dict[str, str]] = {
        "stats": "stats/index.html",
        "stats-month": "stats/index.html",
        "programs": "programs/index.html",
        "welcoming": "welcoming/index.html",
        "feeds": "feeds/index.html",
        "beginner-hub": "beginner/index.html",
        "beginner-language": "beginner/index.html",
        "beginner-topic": "beginner/index.html",
        "beginner-gsoc": "beginner/index.html",
    }

    def test_every_kind_shows_two_to_four_rows_in_every_state(self):
        for optional, kind in itertools.product(((), ALL_OPTIONAL), chrome.NEXT):
            with tempfile.TemporaryDirectory() as tmp:
                own = (self.OWN_PAGE[kind],) if kind in self.OWN_PAGE else ()
                site = minimal_site(Path(tmp), *optional, *own)
                if True:
                    rows = chrome.next_rows(kind, site, self.CTX)
                    top = chrome.MAX_ROWS_404 if kind == "404" else chrome.MAX_ROWS
                    for states in self.STATE_SETS:
                        # "merged" never comes without "tracking": a merged issue is a tracked one.
                        if "merged" in states and "tracking" not in states:
                            continue
                        with self.subTest(kind=kind, optional=bool(optional), states=sorted(states)):
                            count = len(visible(rows, states))
                            self.assertGreaterEqual(count, chrome.MIN_ROWS)
                            self.assertLessEqual(count, top)

    def test_missing_entries_fall_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), "beginner/gsoc/index.html")
            home = [row.dest for row, *_ in chrome.next_rows("home", site)]
            self.assertIn("gsoc-orgs", home)
            self.assertNotIn("programs", home)
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), "programs/index.html")
            home = [row.dest for row, *_ in chrome.next_rows("home", site)]
            self.assertIn("programs", home)

    def test_tracking_rows_only_once_the_tracker_page_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = chrome.next_rows("home", minimal_site(Path(tmp)))
            self.assertFalse([row for row, when, *_ in rows if when == "tracking"])
        with tempfile.TemporaryDirectory() as tmp:
            rows = chrome.next_rows("home", minimal_site(Path(tmp), "first-pr/index.html#my-prs"))
            tracking = [(row.dest, unless) for row, when, unless, _ in rows if when == "tracking"]
            # Merged beats tracking, so the tracking row steps aside when both are set.
            self.assertEqual(tracking, [("my-prs", "merged")])

    def test_the_contributor_page_offers_a_next_step_and_a_card_only_with_merged_prs(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(
                Path(tmp), "first-pr/index.html#card#my-prs", "adopt/index.html", "welcoming/index.html"
            )
            self.assertEqual(
                [(row.dest, when, unless) for row, when, unless, _ in chrome.next_rows("contributor", site)],
                [
                    ("next-step", "merged history", None),
                    ("my-prs", "tracking", "merged history"),
                    ("for-you", None, "merged history tracking"),
                    ("card", "merged history", None),
                    ("welcoming", None, "merged history"),
                    ("adopt", None, None),
                ],
            )
            block = "\n".join(chrome.next_html("contributor", "../", "contributor/", site))
        # assets/contributor.js finds the card row by data-dest and points it at the latest merge on screen.
        self.assertIn(
            'data-dest="next-step" data-when="merged history"><a href="../for-you/?mode=next" data-user>', block
        )
        self.assertIn('<li data-dest="card" data-when="merged history"><a href="../first-pr/#card">', block)
        self.assertIn('<span class="next-why" data-i18n="go.cardWhy">An image to download and post</span>', block)
        self.assertIn('<li data-dest="adopt"><a href="../adopt/">', block)
        self.assertIn('<span class="next-why" data-i18n="go.adoptWhy">Finish a fix someone else started</span>', block)
        # No row leads to a page or a section this build doesn't have.
        for extra, rows in (
            (("programs/index.html",), ["next-step", "for-you", "docs", "programs"]),
            (("beginner/gsoc/index.html",), ["next-step", "for-you", "docs", "gsoc-orgs"]),
            ((), ["next-step", "for-you", "docs"]),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                site = minimal_site(Path(tmp), *extra)
                self.assertEqual([row.dest for row, *_ in chrome.next_rows("contributor", site)], rows, extra)

    def test_beginner_rows_link_the_filtered_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), "welcoming/index.html")
            block = "\n".join(chrome.next_html("beginner-language", "../../", "beginner/cpp/", site, {"lang": "C++"}))
        self.assertIn('href="../../issues/?language=C%2B%2B&amp;level=beginner&amp;sort=best"', block)
        self.assertIn('href="../../welcoming/?language=C%2B%2B"', block)
        self.assertIn('href="../../first-pr/"', block)


class StampTests(unittest.TestCase):
    def test_marker_round_trip(self):
        line = chrome.marker("next", kind="beginner-language", lang="Jupyter Notebook")
        self.assertEqual(
            line, '  <!-- chrome:next kind=beginner-language lang="Jupyter Notebook" --><!-- /chrome:next -->'
        )
        attrs = chrome.parse_attrs('kind=beginner-language lang="Jupyter Notebook" home')
        self.assertEqual(attrs, {"kind": "beginner-language", "lang": "Jupyter Notebook", "home": "yes"})

    def test_stamping_is_idempotent_and_check_reports_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "site"
            shutil.copytree(SITE, root, ignore=shutil.ignore_patterns("data", "beginner", "stats", "feeds", "*.xml"))
            chrome.stamp_site(root)
            self.assertEqual(chrome.stamp_site(root, check=True), [])
            page = root / "first-pr" / "index.html"
            page.write_text(
                page.read_text(encoding="utf-8").replace("Find issues</span>", "Edited</span>", 1), encoding="utf-8"
            )
            changed = chrome.stamp_site(root, check=True)
            self.assertEqual([rel for rel, *_ in changed], ["first-pr/index.html"])
            self.assertIn("-", chrome.first_diff(changed))

    @unittest.skipUnless(
        (SITE / "beginner" / "index.html").exists(),
        "needs a render first; CI's Site journey step renders, then runs chrome --check and git diff",
    )
    def test_committed_pages_are_stamped(self):
        # After `radar.py render` the committed pages must be exactly as stamped: the links they carry
        # depend on which generated pages a render of the committed data builds.
        self.assertEqual(
            chrome.stamp_site(SITE, check=True), [], chrome.first_diff(chrome.stamp_site(SITE, check=True))
        )

    def test_broken_markers_fail_loudly_instead_of_eating_content(self):
        site = chrome.Site(SITE)
        page = (
            "<main><!-- chrome:next kind=home -->\n<p>Keep me</p>\n</main><!-- chrome:footer --><!-- /chrome:footer -->"
        )
        with self.assertRaisesRegex(chrome.ChromeError, r"site/x/index.html: <!-- chrome:next --> is never closed"):
            chrome.stamp_page(page, "x/index.html", site)
        with self.assertRaisesRegex(chrome.ChromeError, "is never closed"):
            chrome.stamp_page("<!-- chrome:head -->", "x/index.html", site)
        with self.assertRaisesRegex(chrome.ChromeError, "has no opening marker"):
            chrome.stamp_page("<!-- /chrome:head -->", "x/index.html", site)
        with self.assertRaisesRegex(chrome.ChromeError, r"unknown <!-- chrome:next kind=nope -->"):
            chrome.stamp_page("<!-- chrome:next kind=nope --><!-- /chrome:next -->", "x/index.html", site)
        with self.assertRaisesRegex(chrome.ChromeError, r"kind=\(none\)"):
            chrome.stamp_page("<!-- chrome:next --><!-- /chrome:next -->", "x/index.html", site)

    def test_the_contributor_switch_reads_the_main_element_not_any_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = "<!-- data-contributor-ready --><script>'data-contributor-ready'</script><main class=\"wrap\">"
            self.assertFalse(minimal_site(Path(tmp), f"contributor/index.html::{text}").has("contributor"))
        with tempfile.TemporaryDirectory() as tmp:
            site = minimal_site(Path(tmp), 'contributor/index.html::<main class="wrap" data-contributor-ready>')
            self.assertTrue(site.has("contributor"))

    def test_star_count_is_stamped_only_when_asked(self):
        self.assertEqual(chrome.format_stars(83), "83")
        self.assertEqual(chrome.format_stars(1234), "1.2K")
        self.assertEqual(chrome.format_stars(12_400), "12K")
        # The home page is rendered (and not committed); the static issue list is, so check that one.
        index = (SITE / "issues" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<span class="repo-stars" id="repo-stars"></span>', index)


class RenderTests(unittest.TestCase):
    def test_a_full_render_fills_every_marker_on_every_page_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(SITE, root / "site", ignore=shutil.ignore_patterns("data", "beginner", "stats", "feeds"))
            issues_path = root / "data" / "issues.json"
            issues_path.parent.mkdir(parents=True)
            repo = {
                "url": "https://github.com/o/r",
                "contributing": None,
                "description": "d",
                "stars": 9,
                "open_count": 1,
                "policy": {},
            }
            issue = {"level": "beginner", "comments": 0, "created": "2026-11-20", "updated": "2026-11-20"}
            issues_path.write_text(
                json.dumps(
                    {
                        "generated_at": "2026-11-21T12:00:00+00:00",
                        "repositories": {
                            "o/py": {**repo, "language": "Python", "buckets": ["web"]},
                            "gsoc-org/go": {**repo, "language": "Go", "buckets": []},
                        },
                        "issues": [
                            {
                                **issue,
                                "repo": "o/py",
                                "title": "Fix the docs",
                                "url": "https://github.com/o/py/issues/1",
                                "labels": ["documentation"],
                            },
                            {
                                **issue,
                                "repo": "gsoc-org/go",
                                "title": "Go one",
                                "url": "https://github.com/gsoc-org/go/issues/2",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            for month in ("2026-10", "2026-11"):
                write(
                    root,
                    f"data/stats/{month}.json",
                    json.dumps(
                        {
                            "generated_at": f"{month}-01T12:00:00+00:00",
                            "beginner_issues": 2,
                            "languages": 2,
                            "projects": 2,
                            "median_age_days": 1,
                            "opened_last_30_days": 2,
                            "maintainer_replied_share": 0,
                            "by_language": [],
                            "welcoming_projects": [],
                        }
                    ),
                )
            config = {
                "issues": {"max_per_page": 10},
                "languages": {"Python": "python", "Go": "go"},
                "topics": {"web": {"title": "Web", "keywords": ["web"]}},
                "gsoc": {"owners": ["gsoc-org"]},
            }
            saved = (radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH)
            radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH = root, issues_path, root / "site/data/issues.json"
            try:
                radar.render(config)
            finally:
                radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH = saved
            pages = chrome.site_pages(root / "site")
            for rel in (
                "beginner/index.html",
                "beginner/python/index.html",
                "beginner/topic/web/index.html",
                "beginner/gsoc/index.html",
                "stats/index.html",
                "stats/2026-11/index.html",
                "feeds/index.html",
                *STATIC_PAGES,
            ):
                self.assertIn(rel, pages)
            english = english_messages()
            for rel in pages:
                text = (root / "site" / rel).read_text(encoding="utf-8")
                with self.subTest(page=rel):
                    # The home page is the hub: its own sections are the next steps, so it has no "What next".
                    for name in (
                        ("head", "header", "footer") if rel == "index.html" else ("head", "header", "next", "footer")
                    ):
                        self.assertRegex(text, rf"(?s)<!-- chrome:{name}\b[^>]*-->\n.+?<!-- /chrome:{name} -->")
                        self.assertNotRegex(text, rf"<!-- chrome:{name}\b[^>]*--><!-- /chrome:{name} -->")
                    header = text.split("<!-- chrome:header", 1)[1].split("<!-- /chrome:header -->", 1)[0]
                    # A nav entry is the current page only on its own page; section pages get "true".
                    own = rel in (
                        "issues/index.html",
                        "badge/index.html",
                        "programs/index.html",
                        "learn/index.html",
                        "events/index.html",
                        "resources/index.html",
                        "stories/index.html",
                        "community/index.html",
                    )
                    self.assertEqual(header.count('aria-current="page"'), 1 if own else 0)
                    self.assertNotIn("Back to Open Source Radar", text)
                    self.assertNotIn("Search everything on the live site", text)
                    self.assertNotIn("orchez", text.lower())
                    # Every English string the chrome writes is the en text of its key.
                    for region in re.findall(r"<!-- chrome:\w+[^>]*-->(.*?)<!-- /chrome:", text, re.S):
                        for key, inner in re.findall(r'data-i18n="([^"]+)">([^<]*)<', region):
                            self.assertEqual(html.unescape(inner), english[key], key)
                        for key in re.findall(r'data-i18n-html="([^"]+)"', region):
                            self.assertIn(key, english)
            python = (root / "site/beginner/python/index.html").read_text(encoding="utf-8")
            self.assertIn('How to take one: <a href="../../first-pr/">Your first PR, step by step</a>', python)
            self.assertIn('href="../../issues/?language=Python&amp;level=beginner&amp;sort=best"', python)
            month = (root / "site/stats/2026-11/index.html").read_text(encoding="utf-8")
            self.assertIn('href="../../stats/2026-10/"', month)


if __name__ == "__main__":
    unittest.main()
