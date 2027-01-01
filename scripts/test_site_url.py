"""The site address lives in one place, and the site works at the domain root and one folder down.

Radar moved from tanbirramim.github.io/open-source-radar to radar.tanbirramim.com. SITE_URL in
radar.py is the one place that says where the site lives. These tests check three things:

- no page, doc or template still points at the old address (one "used to live at" note aside);
- every absolute link to the site (canonical, Open Graph, sitemap, feeds, llms.txt) starts with SITE_URL;
- a fixture render, served at the domain root and under /open-source-radar/ the way GitHub Pages
  serves a project site, has no broken internal link or asset.

    python -m unittest discover scripts -p test_site_url.py
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import radar

ROOT = Path(__file__).resolve().parent.parent
NEW_SITE = "https://radar.tanbirramim.com/"
# The old address in any form: with or without a scheme, or percent-encoded inside a share link.
OLD_SITE = re.compile(r"tanbirramim\.github\.io(?:/|%2F)open-source-radar", re.IGNORECASE)
# A root-relative path into the old folder, like href="/open-source-radar/...". Only works there.
OLD_FOLDER = re.compile(r"(?<![\w.~/%-])/open-source-radar(?=[/\"'?#)\s]|$)")
# The only lines allowed to name the old address: a note for people who saved it.
ALLOWED = {
    (
        "docs/data.md",
        "The site used to live at `tanbirramim.github.io/open-source-radar`. Old links redirect here with a 301, "
        "but `curl` without `-L` doesn't follow redirects, so point scripts at the new address.",
    ),
}
# Hand-written files people read or the site serves. Tests are left out: they may use the old folder
# as a fixture to prove the site works under a prefix. issues/ and projects/ are generated from
# third-party issue titles, so the fixture render below covers their templates instead. The monthly
# stats snapshots are written once and never overwritten, so an old address in one would stay for good.
SCANNED = ("README*.md", "*.md", "docs/**/*", "guide/**/*", "languages/**/*", "site/**/*", ".github/**/*")
SCANNED += ("data/stats/*.json",)
SCANNED_SCRIPTS = ("scripts/*.py", "scripts/*.mjs", "scripts/*.toml")
TEXT_SUFFIXES = {".md", ".html", ".js", ".mjs", ".css", ".json", ".webmanifest", ".txt", ".xml", ".yml"}
TEXT_SUFFIXES |= {".yaml", ".toml", ".py", ".svg", ".ics"}
PREFIX = "/open-source-radar"
# Share images that print the old address in the picture, where no text scan can see it. site/assets/og.png
# is the og:image on every page, so a merge or rebase that brings one of these back fails here.
OLD_SHARE_IMAGES = {
    "8d47ca1860ba9d4df3ceba4104db0a73d1eeb21b9221086d245e2f1f4f359adb": "the 1280x640 card from September 2026",
    "8f663d858173c85fb9b6e2cdab9f99a0cdc39bf9bbc0e0ba476e9509db26cc7b": "docs/social/og.html as #1022 rendered it",
}
# Renders that show the right address but an older look (Atkinson Hyperlegible on blue-grey paper, no maker
# credit). docs/social/og.html now uses the site's own fonts and tokens, so the card has to be re-rendered.
OUTDATED_SHARE_IMAGES = {
    "067a47d700b82c4fb27a73b151a4ce8d4bd7d19ba6d0fb87830b9cca9d0702f1": "the card #1029 rendered, before the restyle",
}


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("scripts/") and (name.startswith("test_") or name.endswith(".test.mjs"))


def generated_site_paths() -> list[str]:
    """site/ outputs radar.py renders at deploy time, as listed in .gitignore. A local render can
    leave them behind; they are checked through the fixture render instead."""
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    return [line.strip().rstrip("/") for line in lines if line.strip().startswith("site/")]


def scanned_files() -> list[str]:
    skip = generated_site_paths()
    found: set[str] = set()
    for pattern in (*SCANNED, *SCANNED_SCRIPTS):
        for path in ROOT.glob(pattern):
            rel = path.relative_to(ROOT).as_posix()
            if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES or is_test(rel):
                continue
            if any(rel == s or rel.startswith(f"{s}/") for s in skip):
                continue
            found.add(rel)
    return sorted(found)


def unfold(rel: str, text: str) -> str:
    """Join an iCalendar file's folded lines (RFC 5545 3.1: a line break followed by one space or tab),
    so a URL split across two lines is still found. Other files come back as they are."""
    return re.sub(r"\r?\n[ \t]", "", text) if rel.endswith(".ics") else text


def old_address_lines(rel: str, text: str) -> list[str]:
    problems = []
    for number, line in enumerate(unfold(rel, text).splitlines(), 1):
        if (OLD_SITE.search(line) or OLD_FOLDER.search(line)) and (rel, line) not in ALLOWED:
            problems.append(f"{rel}:{number}: {line.strip()[:160]}")
    return problems


# --------------------------------------------------------------------------- #
# A fixture site, rendered by radar.py into a temporary folder
# --------------------------------------------------------------------------- #

FIXTURE_CONFIG: dict[str, Any] = {
    # /add/ shows the rules for a project, so it is only rendered from a config that has them.
    "discovery": {"min_stars": 500, "pushed_within_days": 60},
    "issues": {"max_per_page": 50, "labels": ["good first issue"], "updated_within_days": 180},
    "languages": {"Python": "python", "C++": "cpp", "Jupyter Notebook": "jupyter", "Go": "go"},
    "topics": {
        "web": {"title": "Web development", "keywords": ["web"]},
        "ai-ml": {"title": "AI and machine learning", "keywords": ["ai"]},
    },
    "gsoc": {"owners": ["gsoc-org"]},
}
WELCOMING = {"created_in_window": 20, "merged_in_window": 16, "merge_rate": 0.8, "median_time_to_merge_hours": 30.0}


def fixture_payload(generated_at: str) -> dict[str, Any]:
    def repo(name: str, language: str, buckets: list[str]) -> dict[str, Any]:
        return {
            "url": f"https://github.com/{name}",
            "description": f"Fixture project {name}",
            "stars": 1200,
            "open_count": 3,
            "language": language,
            "buckets": buckets,
            "policy": {},
            "contributing": "CONTRIBUTING.md",
            "external_prs": WELCOMING,
        }

    repositories = {
        "gsoc-org/tool": repo("gsoc-org/tool", "Python", ["web"]),
        "acme/engine": repo("acme/engine", "C++", ["ai-ml"]),
        "acme/notebooks": repo("acme/notebooks", "Jupyter Notebook", ["ai-ml"]),
        "acme/server": repo("acme/server", "Go", ["web"]),
    }
    day = generated_at[:10]
    issues = [
        {"repo": "gsoc-org/tool", "level": "beginner", "labels": ["good first issue", "docs"], "comments": 0},
        {"repo": "gsoc-org/tool", "level": "beginner", "labels": ["good first issue"], "comments": 2},
        {"repo": "acme/engine", "level": "beginner", "labels": ["good first issue"], "comments": 1},
        {"repo": "acme/notebooks", "level": "beginner", "labels": ["beginner"], "comments": 0},
        {"repo": "acme/server", "level": "help-wanted", "labels": ["help wanted"], "comments": 0},
    ]
    for number, issue in enumerate(issues, 1):
        issue.update(
            {
                "title": f"Fixture issue {number} with `code`",
                "url": f"https://github.com/{issue['repo']}/issues/{number}",
                "number": number,
                "created": day,
                "updated": day,
                "maintainer_replied": number % 2 == 0,
            }
        )
    return {"generated_at": generated_at, "radar_stars": 321, "repositories": repositories, "issues": issues}


def render_fixture_site(root: Path) -> None:
    """Copy the static site and quickstarts into ``root`` and render two months of fixture data there."""
    skip = {Path(path).name for path in generated_site_paths()}
    shutil.copytree(
        ROOT / "site", root / "site", ignore=lambda folder, names: skip if folder == str(ROOT / "site") else ()
    )
    shutil.copytree(ROOT / "languages", root / "languages")
    shutil.copytree(ROOT / "guide", root / "guide")  # /learn/ renders the guide chapters
    issues_path = root / "data" / "issues.json"
    issues_path.parent.mkdir(parents=True)
    programs = json.loads((ROOT / "data" / "programs.json").read_text(encoding="utf-8"))
    for program in programs:
        program["checked"] = "2026-11-01"  # load_programs rejects checked dates after the render date
    (root / "data" / "programs.json").write_text(json.dumps(programs), encoding="utf-8")
    saved = (radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH, radar.RADAR_STARS)
    radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH = root, issues_path, root / "site" / "data" / "issues.json"
    try:
        # Two runs a month apart, so the stats archive has two months linked to each other.
        for generated_at in ("2026-11-02T05:17:00+00:00", "2026-12-20T05:17:00+00:00"):
            issues_path.write_text(json.dumps(fixture_payload(generated_at)), encoding="utf-8")
            radar.render(json.loads(json.dumps(FIXTURE_CONFIG)))
    finally:
        radar.ROOT, radar.ISSUES_PATH, radar.SITE_DATA_PATH, radar.RADAR_STARS = saved


# --------------------------------------------------------------------------- #
# A small stand-in for GitHub Pages, and a link checker
# --------------------------------------------------------------------------- #


@contextlib.contextmanager
def serve(site: Path, prefix: str) -> Iterator[str]:
    """Serve ``site`` under ``prefix`` ("" for the domain root) like GitHub Pages does: a folder
    gets its index.html, a folder without the slash redirects, anything else gets 404.html.
    Yields the site's base URL, with a trailing slash."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_HEAD(self) -> None:
            self.respond(send_body=False)

        def do_GET(self) -> None:
            self.respond(send_body=True)

        def respond(self, *, send_body: bool) -> None:
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            status, headers, body = 404, {"Content-Type": "text/plain"}, b"outside the site"
            if path.startswith(f"{prefix}/") and "/../" not in f"{path}/":
                rel = path[len(prefix) + 1 :]
                target = site / rel
                if rel and not rel.endswith("/") and target.is_dir():
                    status, headers, body = 301, {"Location": f"{path}/"}, b""
                else:
                    target = target / "index.html" if rel == "" or rel.endswith("/") else target
                    if target.is_file():
                        status, body = 200, target.read_bytes()
                        headers = {"Content-Type": content_type(target.name)}
                    else:
                        body = (site / "404.html").read_bytes()
                        headers = {"Content-Type": "text/html; charset=utf-8"}
            self.send_response(status)
            for name, value in {**headers, "Content-Length": str(len(body))}.items():
                self.send_header(name, value)
            self.end_headers()
            if send_body:
                self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}{prefix}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def content_type(name: str) -> str:
    suffix = name.rsplit(".", 1)[-1]
    types = {"html": "text/html", "xml": "application/xml", "json": "application/json", "css": "text/css"}
    return types.get(suffix, "application/octet-stream")


# No proxy, even if the environment sets one, and no automatic redirects: a 301 counts as a problem.
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def fetch(url: str) -> tuple[int, bytes]:
    try:
        with OPENER.open(url, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


class LinkParser(HTMLParser):
    ATTRS: ClassVar[dict[str, tuple[str, ...]]] = {
        "a": ("href",),
        "link": ("href",),
        "script": ("src",),
        "img": ("src",),
        "source": ("src",),
        "iframe": ("src",),
        "base": ("href",),
        "meta": ("content",),
    }

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.base: str | None = None
        self.scripts: list[str] = []
        self._script: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "base" and self.base is None:
            self.base = values.get("href")
        if tag == "script":
            self._script = []
            self.scripts.append(values.get("id") or "")
        for name in self.ATTRS.get(tag, ()):
            value = values.get(name)
            if value is not None and (tag != "meta" or value.startswith(("http://", "https://"))):
                rel = f'[rel="{values.get("rel")}"]' if tag == "link" else ""
                self.links.append((f"{tag}{rel}[{name}]", value))

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._script = None


def pages(site: Path) -> list[str]:
    """Every HTML page as a path relative to the site root, folders as "dir/"."""
    rels = []
    for path in sorted(site.rglob("*.html")):
        rel = path.relative_to(site).as_posix()
        if rel == "404.html" or rel.startswith("google"):
            continue
        rels.append(rel[: -len("index.html")] if rel.endswith("index.html") else rel)
    return rels


def broken_links(site: Path, base_url: str, prefix: str) -> list[str]:
    """Load every page from the served site and check every internal href and src, plus every
    absolute SITE_URL link mapped onto this server. Returns one line per problem."""
    origin = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(base_url))
    status_cache: dict[str, int] = {}
    problems: list[str] = []

    def check(url: str, where: str, what: str) -> None:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return
        if url.startswith(radar.SITE_URL):
            url = base_url + url[len(radar.SITE_URL) :]
            parts = urllib.parse.urlsplit(url)
        elif f"{parts.scheme}://{parts.netloc}" != origin:
            return  # another site: GitHub, fonts, share intents
        target = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        if not target.startswith(base_url):
            problems.append(f"{where}: {what} leaves the site folder: {url}")
            return
        if target not in status_cache:
            status_cache[target] = fetch(target)[0]
        if status_cache[target] != 200:
            problems.append(f"{where}: {what} -> {target} is {status_cache[target]}")

    def check_page(page_url: str, where: str, html: str, base_override: str | None = None) -> None:
        parser = LinkParser()
        parser.feed(html)
        base = urllib.parse.urljoin(page_url, base_override or parser.base or "")
        for what, value in parser.links:
            if what == "base[href]" or value.startswith("#"):
                continue
            # Only a page's name for itself (canonical, Open Graph) may be absolute. Links people or the
            # browser follow stay relative, so they work wherever the site is served.
            if value.startswith(radar.SITE_URL) and not what.startswith(("meta[", 'link[rel="canonical"]')):
                problems.append(f'{where}: {what}="{value}" is absolute; make it relative')
            check(urllib.parse.urljoin(base, value.strip()), where, f'{what}="{value}"')
        for value in re.findall(rf"{re.escape(radar.SITE_URL)}[^\s\"'<>)\\]*", html):
            check(value, where, "absolute link")

    for rel in pages(site):
        url = base_url + rel
        status, body = fetch(url)
        if status != 200:
            problems.append(f"{rel}: page is {status}")
            continue
        check_page(url, rel or "home", body.decode("utf-8"))

    # GitHub serves 404.html for a missing path at any depth. Its inline script moves <base> to the
    # repository folder on a github.io project site; that is what serving under the prefix stands for.
    for missing in ("no-such-page", "beginner/no-such-language/", "a/b/c/d/e/"):
        status, body = fetch(base_url + missing)
        html = body.decode("utf-8")
        if status != 404 or "<title>Page not found" not in html:
            problems.append(f"404 at /{missing}: got {status} without the 404 page")
            continue
        parser = LinkParser()
        parser.feed(html)
        # site_404.test.mjs runs that script for real; here it only has to be on the page.
        override = f"{prefix}/" if prefix and "site-base" in parser.scripts else None
        check_page(base_url + missing, f"404 at /{missing}", html, override)

    # Machine-read files: every SITE_URL link in them must exist here too. Calendar lines are unfolded
    # first, and a backslash ends a link there because it starts an escape (\, or \n).
    for rel in (
        "sitemap.xml",
        "robots.txt",
        "llms.txt",
        *sorted(p.relative_to(site).as_posix() for p in site.rglob("*.xml")),
        *sorted(p.relative_to(site).as_posix() for p in site.rglob("*.ics")),
    ):
        status, body = fetch(base_url + rel)
        if status != 200:
            problems.append(f"{rel}: {status}")
            continue
        text = unfold(rel, body.decode("utf-8"))
        for value in re.findall(rf"{re.escape(radar.SITE_URL)}[^\s\"'<>)\]\\]*", text):
            check(value, rel, "absolute link")

    # The manifest's start_url and scope must be the folder the site is served from.
    manifest_url = base_url + "manifest.webmanifest"
    manifest = json.loads(fetch(manifest_url)[1])
    for key in ("start_url", "scope"):
        if urllib.parse.urljoin(manifest_url, manifest[key]) != base_url:
            problems.append(f"manifest {key} {manifest[key]!r} is not {base_url}")
    for icon in manifest["icons"]:
        check(urllib.parse.urljoin(manifest_url, icon["src"]), "manifest", "icon")
    return sorted(set(problems))


class SiteUrlTests(unittest.TestCase):
    site_root: ClassVar[Path]
    _tmp: ClassVar[tempfile.TemporaryDirectory]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.site_root = Path(cls._tmp.name)
        render_fixture_site(cls.site_root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_site_url_is_the_custom_domain(self):
        self.assertEqual(radar.SITE_URL, NEW_SITE)
        self.assertTrue(radar.SITE_URL.startswith("https://") and radar.SITE_URL.endswith("/"))

    def test_no_file_points_at_the_old_address(self):
        files = scanned_files()
        expected_files = ("README.md", "docs/data.md", "site/issues/index.html", "site/404.html", "scripts/radar.py")
        for expected in (*expected_files, "data/stats/2026-11.json"):
            self.assertIn(expected, files)
        problems = []
        for rel in files:
            problems += old_address_lines(rel, (ROOT / rel).read_text(encoding="utf-8"))
        self.assertEqual(problems, [], "\n".join(problems))

    def test_the_allowed_note_is_still_there(self):
        for rel, line in ALLOWED:
            self.assertIn(line, (ROOT / rel).read_text(encoding="utf-8").splitlines(), rel)

    def test_rendered_output_never_points_at_the_old_address(self):
        host = urllib.parse.urlsplit(radar.SITE_URL).netloc
        problems = []
        for folder in ("site", "issues", "projects"):
            for path in sorted((self.site_root / folder).rglob("*")):
                if path.is_file() and path.suffix in TEXT_SUFFIXES:
                    rel = path.relative_to(self.site_root).as_posix()
                    text = unfold(rel, path.read_text(encoding="utf-8"))
                    problems += old_address_lines(rel, text)
                    # Links to the new address are spelled exactly like SITE_URL (https, no port).
                    for url in re.findall(r"https?://[^\s\"'<>)\\]+", text):
                        if urllib.parse.urlsplit(url).hostname == host and not url.startswith(radar.SITE_URL):
                            problems.append(f"{rel}: {url}")
        self.assertEqual(problems, [], "\n".join(problems))
        robots = (self.site_root / "site" / "robots.txt").read_text(encoding="utf-8")
        self.assertIn(f"Sitemap: {NEW_SITE}sitemap.xml", robots)

    def test_every_page_names_itself_with_site_url(self):
        site = self.site_root / "site"
        host = urllib.parse.urlsplit(radar.SITE_URL).netloc
        checked = 0
        for rel in pages(site):
            path = site / rel / "index.html" if rel == "" or rel.endswith("/") else site / rel
            text = path.read_text(encoding="utf-8")
            canonical = re.search(r'<link rel="canonical" href="([^"]+)">', text)
            if not canonical:
                continue
            checked += 1
            self.assertEqual(canonical.group(1), radar.SITE_URL + rel, rel)
            og_url = re.search(r'<meta property="og:url" content="([^"]+)">', text)
            if og_url:
                self.assertEqual(og_url.group(1), canonical.group(1), f"{rel} og:url")
            og_image = re.search(r'<meta property="og:image" content="([^"]+)">', text)
            if og_image:
                # Pages about beginner issues share the scope image; the rest use the general one.
                scope_pages = rel.startswith(("beginner/", "stats/")) and not rel.startswith("stats/20")
                expected = radar.OG_SCOPE_PATH if scope_pages else "assets/og.png"
                self.assertEqual(og_image.group(1), f"{radar.SITE_URL}{expected}", f"{rel} og:image")
            # Every link to this site, in attributes or JSON-LD, uses https and SITE_URL's spelling.
            for url in re.findall(r"https?://[^\s\"'<>)\\]+", text):
                if urllib.parse.urlsplit(url).netloc.lower() == host:
                    self.assertTrue(url.startswith(radar.SITE_URL), f"{rel}: {url}")
        self.assertGreaterEqual(checked, 10)

    def test_calendar_feed_uses_site_url(self):
        calendar = self.site_root / "site" / "feeds" / "programs.ics"
        text = unfold("programs.ics", calendar.read_text(encoding="utf-8"))
        self.assertIn(f"Details and sources: {radar.SITE_URL}programs/", text)
        self.assertIn(f"More: {radar.SITE_URL}programs/#", text)
        page = (self.site_root / "site" / "programs" / "index.html").read_text(encoding="utf-8")
        webcal = "webcal://" + radar.SITE_URL.removeprefix("https://") + "feeds/programs.ics"
        self.assertIn(f'href="{webcal}"', page)

    def test_old_address_check_reads_folded_calendar_lines(self):
        # A long calendar line is folded at 75 octets, which can split a URL in two. Pad the line so
        # the fold lands inside the old address, then check the scan still finds it.
        old = "https://tanbirramim.github.io/open-source-radar/programs/"
        line = "X-WR-CALDESC:" + "x" * (radar.ICS_LINE_OCTETS - len("X-WR-CALDESC:") - 20) + old
        folded = radar.ics_fold(line) + "\r\n"
        self.assertFalse(any(OLD_SITE.search(part) for part in folded.splitlines()), "fold did not split the URL")
        self.assertEqual(len(old_address_lines("site/feeds/programs.ics", folded)), 1)
        self.assertEqual(old_address_lines("site/feeds/programs.txt", folded), [])

    def test_share_image_is_not_an_old_render(self):
        digest = hashlib.sha256((ROOT / "site" / "assets" / "og.png").read_bytes()).hexdigest()
        self.assertNotIn(digest, OLD_SHARE_IMAGES, "site/assets/og.png shows the old address; re-render it")
        self.assertNotIn(digest, OUTDATED_SHARE_IMAGES, "site/assets/og.png is an old render of the card; re-render it")
        card = (ROOT / "docs" / "social" / "og.html").read_text(encoding="utf-8")
        host = re.escape(urllib.parse.urlsplit(radar.SITE_URL).netloc)
        self.assertRegex(card, rf'<span class="url">{host} <span class="by">· by Tanbir Ramim</span></span>')

    def test_share_card_uses_the_site_fonts_and_tokens(self):
        # The card is part of the design system (DESIGN.md): self-hosted faces, the light tokens, no Google Fonts.
        card = (ROOT / "docs" / "social" / "og.html").read_text(encoding="utf-8")
        self.assertNotIn("fonts.googleapis", card)
        self.assertNotIn("Atkinson", card)
        for face in ("schibsted-grotesk-latin.woff2", "jetbrains-mono-latin.woff2"):
            self.assertIn(f"../../site/assets/fonts/{face}", card)
            self.assertTrue((ROOT / "site" / "assets" / "fonts" / face).is_file(), face)
        style = (ROOT / "site" / "assets" / "style.css").read_text(encoding="utf-8")
        for name, token in (("paper", "bg"), ("ink", "ink"), ("teal", "accent"), ("amber", "time")):
            value = re.search(rf"--{name}: (#[0-9A-Fa-f]{{6}});", card).group(1)
            self.assertRegex(style, rf"--{token}: {value};", f"--{name} in the card is --{token} on the site")

    def test_refresh_deploys_a_render_of_head(self):
        # refresh.yml pulls before it deploys. If a radar.py change (the site URL, say) lands during a run, the
        # deploy must not ship the site rendered by the radar.py the run started on.
        workflow = (ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")
        steps = re.split(r"\n      - ", workflow)
        names = [re.match(r"(?:name: )?(.*)", step).group(1) for step in steps[1:]]
        commit = names.index("Commit updated data")
        render = names.index("Render the site from HEAD")
        version = names.index("Version asset links")
        upload = next(i for i, name in enumerate(names) if name.startswith("uses: actions/upload-pages-artifact"))
        self.assertLess(commit, render)
        self.assertLess(render, version)
        self.assertLess(version, upload)
        step = steps[render + 1]
        self.assertIn("run: python scripts/radar.py render", step)
        # Only a run that publishes renders for the deploy; a test run on a language subset never does
        # (refresh.publish_decision, tested in test_refresh.py).
        self.assertIn("if: ${{ steps.publish.outputs.go == 'true' }}", step)
        publish = steps[names.index("Decide whether to deploy") + 1]
        self.assertIn("run: python scripts/refresh.py publish ", publish)
        self.assertLess(commit, names.index("Decide whether to deploy"))
        self.assertLess(names.index("Decide whether to deploy"), render)

    def test_badge_snippets_use_site_url(self):
        script = (ROOT / "site" / "assets" / "badge.js").read_text(encoding="utf-8")
        self.assertIn(f'const SITE = "{radar.SITE_URL}";', script)

    def test_links_work_at_the_domain_root(self):
        site = self.site_root / "site"
        with serve(site, "") as base_url:
            self.assertEqual(broken_links(site, base_url, ""), [])

    def test_links_work_one_folder_down(self):
        site = self.site_root / "site"
        with serve(site, PREFIX) as base_url:
            self.assertEqual(broken_links(site, base_url, PREFIX), [])

    def test_link_check_catches_a_root_relative_link(self):
        # Proves the check above can fail: a link that only works at the domain root breaks under the folder.
        site = self.site_root / "site"
        stats = site / "stats" / "index.html"
        original = stats.read_text(encoding="utf-8")
        try:
            stats.write_text(original.replace('href="../"', 'href="/"', 1), encoding="utf-8")
            with serve(site, PREFIX) as base_url:
                problems = broken_links(site, base_url, PREFIX)
        finally:
            stats.write_text(original, encoding="utf-8")
        self.assertTrue(any(line.startswith("stats/:") and "leaves the site folder" in line for line in problems))


if __name__ == "__main__":
    unittest.main()
