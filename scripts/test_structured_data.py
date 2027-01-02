"""Search engines and AI assistants: IndexNow, robots.txt, llms.txt and the JSON-LD on hand-written pages.

The rendered pages' JSON-LD is checked page by page in scripts/site_structured_data.test.mjs (after render);
these tests cover what can be checked without a full render.

    python -m unittest discover scripts -p test_structured_data.py
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import tomllib
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import indexnow
import radar
from pages import common

ROOT = Path(__file__).resolve().parent.parent
LD = re.compile(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', re.DOTALL)


class Response(io.BytesIO):
    status = 200

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def page(body: str, stamp: str = "1a2b3c4d", when: str = "25 Dec 2026, 22:54 UTC") -> str:
    return (
        f'<link rel="stylesheet" href="assets/style.css?v={stamp}">'
        f'<p>{body}</p><p>Updated <time datetime="2026-12-25T22:54:25+00:00">{when}</time>, opened 3 days ago.</p>'
        f'<script type="application/ld+json">{{"dateModified":"2026-12-25T22:54:25+00:00"}}</script>'
    )


SITEMAP = """<?xml version='1.0' encoding='utf-8'?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{site}</loc>
    <lastmod>2026-12-25</lastmod>
  </url>
  <url>
    <loc>{site}events/</loc>
    <lastmod>2026-12-25</lastmod>
  </url>
  <url>
    <loc>{site}stats/2026-11/</loc>
    <lastmod>2026-12-01</lastmod>
  </url>
</urlset>
"""


class IndexNowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.site = Path(self.tmp.name)
        (self.site / "sitemap.xml").write_text(SITEMAP.format(site=common.SITE_URL), encoding="utf-8")
        for rel, body in (("index.html", "home"), ("events/index.html", "events"), ("stats/2026-11/index.html", "nov")):
            path = self.site / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page(body), encoding="utf-8")
        self.out = self.site / "changed.txt"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def opener_with(self, state: dict | None = None, error: int | None = None):
        def opener(url):
            if error:
                raise urllib.error.HTTPError(url, error, "nope", {}, io.BytesIO(b""))
            return Response(json.dumps(state).encode())

        return opener

    def test_build_stamps_dates_and_ages_do_not_change_the_hash(self):
        same = indexnow.digest(page("2,018 issues"))
        self.assertEqual(indexnow.digest(page("2,018 issues", stamp="9f8e7d6c", when="26 Dec 2026, 10:54 UTC")), same)
        self.assertEqual(indexnow.digest(page("2,018 issues").replace("3 days ago", "4 days ago")), same)
        stars = '<span class="repo-stars" id="repo-stars">{}</span>'
        self.assertEqual(indexnow.digest(stars.format("85")), indexnow.digest(stars.format("86")))

    def test_what_the_page_says_changes_the_hash(self):
        self.assertNotEqual(indexnow.digest(page("2,018 issues")), indexnow.digest(page("2,019 issues")))

    def test_star_counts_and_the_neighbour_list_do_not_change_a_project_page(self):
        def project(stars: str, neighbour: str, own: str = "2 free beginner issues") -> str:
            return page(
                f"a PHP project with {stars} stars on GitHub. It had {own}.</p>"
                '<section class="wrap section pj-more" aria-labelledby="pj-more-title">'
                f'<li><a href="../../ChurchCRM/CRM/">ChurchCRM/CRM</a><span class="meta">{neighbour}</span></li>'
                "</section><p>"
            )

        same = indexnow.digest(project("719", "2 issues"))
        self.assertEqual(indexnow.digest(project("1,249", "14 issues")), same)
        self.assertNotEqual(indexnow.digest(project("719", "2 issues", own="3 free beginner issues")), same)

    def test_the_issue_list_changes_with_its_data_file(self):
        url = f"{common.SITE_URL}issues/"
        path = self.site / "issues" / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page("the list is filled in by app.js"), encoding="utf-8")
        data = self.site / "data" / "issues.json"
        data.parent.mkdir(parents=True, exist_ok=True)
        data.write_text('{"generated_at":"2026-12-26T10:00:00Z","issues":[{"number":1}]}', encoding="utf-8")
        before = indexnow.page_digest(url, path, common.SITE_URL, self.site)
        data.write_text('{"generated_at":"2026-12-26T22:00:00Z","issues":[{"number":1}]}', encoding="utf-8")
        self.assertEqual(indexnow.page_digest(url, path, common.SITE_URL, self.site), before)
        data.write_text('{"generated_at":"2026-12-26T22:00:00Z","issues":[{"number":2}]}', encoding="utf-8")
        self.assertNotEqual(indexnow.page_digest(url, path, common.SITE_URL, self.site), before)

    def test_a_query_url_is_served_by_its_page(self):
        site = common.SITE_URL
        self.assertEqual(indexnow.page_file(site, site, self.site), self.site / "index.html")
        self.assertEqual(
            indexnow.page_file(f"{site}issues/?language=Elm", site, self.site), self.site / "issues" / "index.html"
        )
        self.assertIsNone(indexnow.page_file("https://example.com/", site, self.site))

    def test_first_deploy_submits_every_page_and_keeps_the_sitemap_dates(self):
        changed = indexnow.prepare(self.out, site=self.site, opener=self.opener_with(error=404), today="2026-12-27")
        self.assertEqual(len(changed), 3)
        state = json.loads((self.site / "indexnow.json").read_text(encoding="utf-8"))
        self.assertEqual(state[f"{common.SITE_URL}stats/2026-11/"]["d"], "2026-12-01")
        self.assertEqual(self.out.read_text(encoding="utf-8").split(), changed)

    def test_later_deploys_submit_only_changed_pages_and_date_them(self):
        indexnow.prepare(self.out, site=self.site, opener=self.opener_with(error=404), today="2026-12-26")
        state = json.loads((self.site / "indexnow.json").read_text(encoding="utf-8"))
        (self.site / "events" / "index.html").write_text(page("events, plus FOSDEM"), encoding="utf-8")
        (self.site / "index.html").write_text(page("home", stamp="77777777"), encoding="utf-8")
        changed = indexnow.prepare(self.out, site=self.site, opener=self.opener_with(state), today="2026-12-27")
        self.assertEqual(changed, [f"{common.SITE_URL}events/"])
        sitemap = (self.site / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn(f"<loc>{common.SITE_URL}events/</loc>\n    <lastmod>2026-12-27</lastmod>", sitemap)
        self.assertIn(f"<loc>{common.SITE_URL}</loc>\n    <lastmod>2026-12-25</lastmod>", sitemap)
        self.assertTrue(sitemap.startswith("<?xml"))
        self.assertNotIn("ns0:", sitemap)

    def test_an_unreachable_live_site_submits_nothing(self):
        changed = indexnow.prepare(self.out, site=self.site, opener=self.opener_with(error=500), today="2026-12-27")
        self.assertEqual(changed, [])
        self.assertEqual(self.out.read_text(encoding="utf-8"), "")

    def test_submit_posts_the_changed_urls_with_the_key(self):
        self.out.write_text(f"{common.SITE_URL}events/\nhttps://elsewhere.example/\n\n", encoding="utf-8")
        sent = []

        def opener(request):
            sent.append(request)
            return Response(b"")

        self.assertEqual(indexnow.submit(self.out, opener=opener), 1)
        body = json.loads(sent[0].data)
        settings = indexnow.load_settings()
        self.assertEqual(sent[0].full_url, "https://api.indexnow.org/indexnow")
        self.assertEqual(body["host"], "radar.tanbirramim.com")
        self.assertEqual(body["key"], settings["key"])
        self.assertEqual(body["keyLocation"], f"{common.SITE_URL}{settings['key']}.txt")
        self.assertEqual(body["urlList"], [f"{common.SITE_URL}events/"])

    def test_submit_with_nothing_changed_makes_no_request(self):
        self.out.write_text("", encoding="utf-8")
        self.assertEqual(indexnow.submit(self.out, opener=lambda request: self.fail("no request expected")), 0)

    def test_a_refused_submit_is_reported_not_raised(self):
        self.out.write_text(f"{common.SITE_URL}\n", encoding="utf-8")

        def opener(request):
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"key not valid"))

        with patch("builtins.print") as printed:
            self.assertEqual(indexnow.submit(self.out, opener=opener), 0)
        self.assertIn("HTTP 403", printed.call_args.args[0])

    def test_main_never_fails_a_workflow(self):
        with patch.object(indexnow, "prepare", side_effect=RuntimeError("boom")), patch("builtins.print"):
            self.assertEqual(indexnow.main(["prepare", str(self.out)]), 0)

    def test_the_key_file_is_in_the_site_root_and_matches_the_config(self):
        key = tomllib.loads((ROOT / "scripts" / "config.toml").read_text(encoding="utf-8"))["indexnow"]["key"]
        self.assertRegex(key, r"^[0-9a-f]{32}$")
        self.assertEqual((ROOT / "site" / f"{key}.txt").read_text(encoding="utf-8"), key)


class RobotsAndLlmsTests(unittest.TestCase):
    def test_robots_txt_allows_every_crawler_in_one_group(self):
        lines = [line for line in radar.ROBOTS_TXT.splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, ["User-agent: *", "Allow: /", f"Sitemap: {radar.SITE_URL}sitemap.xml"])
        self.assertIn(f"# {radar.SITE_URL}llms.txt", radar.ROBOTS_TXT)

    def render_llms(self, **flags) -> tuple[str, str]:
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "community.json").write_text(
                json.dumps({"stats": {"outside_merged_prs": 335, "outside_contributors": 186, "as_of": "2026-12-26"}}),
                encoding="utf-8",
            )
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-25T22:54:00Z"), **flags)
            return (
                (root / "site" / "llms.txt").read_text(encoding="utf-8"),
                (root / "site" / "llms-full.txt").read_text(encoding="utf-8"),
            )

    def test_llms_txt_names_the_maker_with_counts_from_community_json(self):
        text, full = self.render_llms()
        self.assertIn("by Tanbir Ramim", text.split("\n\n")[1])
        self.assertIn(
            "made and maintained by Tanbir Ramim (Tanbir Hossain Ramim), https://tanbirramim.com. He started it in "
            "September 2026.",
            text,
        )
        self.assertIn("335 pull requests from 186 other people had been merged by 26 Dec 2026.", text)
        self.assertIn("## Who makes it", full)

    def test_llms_txt_links_the_issue_list_not_the_home_page_for_filters(self):
        text, _ = self.render_llms(programs=True, welcoming=True)
        self.assertNotRegex(text, re.escape(radar.SITE_URL) + r"\?")
        self.assertIn(f"[Find issues]({radar.SITE_URL}issues/)", text)

    def test_llms_txt_lists_hub_pages_only_when_they_were_built(self):
        text, _ = self.render_llms()
        for slug in ("events/", "learn/", "report/2026/", "about/", "community/", "p/"):
            self.assertNotIn(f"]({radar.SITE_URL}{slug})", text, slug)
        text, _ = self.render_llms(hub_pages=["events", "learn", "report/2026", "about", "community", "p"])
        for slug in ("events/", "learn/", "report/2026/", "about/", "community/", "p/"):
            self.assertIn(f"]({radar.SITE_URL}{slug})", text, slug)

    def test_llms_full_adds_the_method_and_links_back_from_llms_txt(self):
        text, full = self.render_llms()
        self.assertIn(f"[llms-full.txt]({radar.SITE_URL}llms-full.txt)", text)
        self.assertTrue(full.startswith(text.split("## Optional")[0].rstrip()))
        self.assertIn("## How the data is checked", full)
        self.assertNotIn("llms-full.txt", full)


class HandWrittenPageTests(unittest.TestCase):
    """The committed pages carry the same WebSite and Person nodes as the rendered ones, so they never drift."""

    def test_committed_pages_use_the_shared_site_and_maker_nodes(self):
        for slug in ("issues", "first-pr", "for-you", "badge", "contributor"):
            html = (ROOT / "site" / slug / "index.html").read_text(encoding="utf-8")
            graphs = [json.loads(block) for block in LD.findall(html)]
            graph = next(g["@graph"] for g in graphs if "@graph" in g)
            nodes = {node["@type"]: node for node in graph}
            self.assertEqual(nodes["WebSite"], common.WEBSITE, slug)
            self.assertEqual(nodes["Person"], common.MAKER, slug)
            own = graph[0]
            self.assertEqual(own["url"], f"{common.SITE_URL}{slug}/", slug)
            self.assertEqual(own["isPartOf"], {"@id": common.WEBSITE["@id"]}, slug)
            self.assertEqual(own["breadcrumb"]["itemListElement"][-1]["item"], own["url"], slug)
        issues = (ROOT / "site" / "issues" / "index.html").read_text(encoding="utf-8")
        # One WebSite, the shared one: the old second WebSite without an @id is gone.
        self.assertEqual(issues.count('"@type":"WebSite"'), 1)

    def test_the_site_can_be_searched_from_its_structured_data(self):
        action = common.WEBSITE["potentialAction"]
        self.assertEqual(action["target"]["urlTemplate"], f"{common.SITE_URL}issues/?q={{search_term_string}}")
        self.assertEqual(action["query-input"], "required name=search_term_string")
        # The issue list reads ?q=.
        app = (ROOT / "site" / "assets" / "app.js").read_text(encoding="utf-8")
        self.assertRegex(app, r'FILTER_KEYS = \["q",')


class ScriptJsonTests(unittest.TestCase):
    """Titles and names from strangers, as JSON inside a script element."""

    EVIL = "<!--<script>alert(1)</script> & a < b"

    def test_nothing_in_a_title_ends_or_opens_a_script(self):
        text = common.script_json({"name": self.EVIL})
        self.assertNotIn("<", text)
        self.assertEqual(json.loads(text), {"name": self.EVIL})
        self.assertEqual(common.ld_json({"name": self.EVIL}).count("<"), 2)
        program = {"id": "x", "name": self.EVIL}
        self.assertNotIn("<", radar._programs_for_page([program]))

    def test_every_script_with_json_is_written_by_that_function(self):
        for path in (ROOT / "scripts" / "radar.py", *(ROOT / "scripts" / "pages").glob("*.py")):
            source = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertNotRegex(source, r"""replace\(["']</""")
                for found in re.finditer(r'<script type="application/(?:ld\+)?json"', source):
                    self.assertRegex(source[found.start() : found.end() + 120], "script_json|_for_page|rules_json")


class TitleTests(unittest.TestCase):
    def test_beginner_titles_lead_with_the_search_phrase_and_fit_a_result(self):
        self.assertEqual(
            radar.beginner_page_title("Python", 199), "Python good first issues: 199 unclaimed | Open Source Radar"
        )
        long = radar.beginner_page_title("Cloud, DevOps and infrastructure", 300)
        self.assertEqual(long, "Cloud, DevOps and infrastructure good first issues | Open Source Radar")

    def test_project_titles_use_the_search_phrase(self):
        from pages import projects

        self.assertEqual(projects.page_title("a/b"), "a/b good first issues | Open Source Radar")
        name = "some-organisation/an-unusually-long-repository-name"
        self.assertEqual(projects.page_title(name), f"{name} good first issues | Radar")

    def test_a_project_without_a_description_gets_its_facts_and_no_emoji(self):
        from pages import projects

        repo = {
            "language": "Rust",
            "stars": 1234,
            "external_prs": {"merged_in_window": 3, "median_time_to_merge_hours": 50},
        }
        self.assertEqual(
            projects.meta_description("a/b", repo, 2),
            "2 free beginner issues in a/b, a Rust project with 1,234 stars. When outside pull requests get "
            "merged, it's usually in about 2 days. Checked against GitHub through the day by Open Source Radar.",
        )
        repo["description"] = "\U0001f680 Fast thing ✨"
        self.assertEqual(projects.meta_description("a/b", repo, 1), "1 free beginner issue in a/b: Fast thing")


if __name__ == "__main__":
    unittest.main()
