"""Tell IndexNow search engines (Bing, Yandex, Seznam, Naver and the others) which pages changed in a deploy.

    python scripts/indexnow.py prepare CHANGED_FILE   # after render, before the Pages upload
    python scripts/indexnow.py submit CHANGED_FILE    # after the deploy is live

``prepare`` hashes every page in site/sitemap.xml (with the parts that change on every build taken out: asset
version stamps, dates, times, "3 days ago" ages, star counts and the neighbour list on project pages; /issues/
is hashed with data/issues.json, which fills it in), compares the hashes with the ones the live site published
last time (site/indexnow.json, served next to the sitemap, so nothing is committed), and writes:

- site/indexnow.json: each URL's hash and the day its content last changed;
- site/sitemap.xml again, with that day as each URL's lastmod, so lastmod stops saying "today" for pages that
  did not change;
- CHANGED_FILE: the URLs whose content changed, one per line.

When the live site has no indexnow.json yet (the first deploy), every URL in the sitemap counts as changed, so
the first submit seeds the new domain once. When the live site can't be reached, nothing counts as changed.

``submit`` POSTs CHANGED_FILE to https://api.indexnow.org/indexnow (one request reaches every participating
engine). The key is public by design: it is served as site/<key>.txt. Neither command ever fails a workflow:
they print what happened and exit 0.

Standard library only, like the rest of the pipeline.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from pages.common import SITE_URL

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CONFIG_PATH = ROOT / "scripts" / "config.toml"
STATE_NAME = "indexnow.json"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
# IndexNow takes up to 10,000 URLs in one request.
BATCH = 10_000
TIMEOUT = 30

# What changes on every build without the page saying anything new. Taken out before hashing.
VOLATILE = re.compile(
    r"\?v=[0-9a-f]{6,40}"  # asset version stamp (pages.yml, refresh.yml)
    r"|<time\b[^>]*>.*?</time>"  # dates and ages in <time>, with their datetime attribute
    r"|\d{4}-\d{2}-\d{2}(?:T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})?)?"  # ISO dates in attributes and JSON-LD
    r"|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?: \d{4})?(?:, \d{2}:\d{2} UTC)?"
    r"|\b(?:in )?\d+ (?:hours?|days?|weeks?|months?|years?)(?: ago)?\b"  # "3 days ago", "in 5 days"
    r'|<span class="repo-stars" id="repo-stars">[^<]*</span>'  # the header's star count (chrome --stars)
    r"|\b\d[\d,]* stars\b"  # a project's star count moves every run without the page saying anything new
    # A project page's "More <language> projects" list shows its neighbours' issue counts, which change when
    # theirs do. The page's own issues and facts are what count.
    r'|<section class="wrap section pj-more".*?</section>',
    re.DOTALL,
)
# Pages whose list is filled in by JavaScript from a data file: the file is hashed with the page, so the
# page counts as changed when its list does.
DATA_FOR = {"issues/": ("data/issues.json",)}

Fetch = Callable[[str], Any]


def log(message: str) -> None:
    print(f"[indexnow] {message}", flush=True)


def load_settings(path: Path = CONFIG_PATH) -> dict[str, str]:
    """config.toml [indexnow]: the key and the endpoint, plus the site's address and host."""
    settings = tomllib.loads(path.read_text(encoding="utf-8")).get("indexnow", {})
    return {
        "key": settings["key"],
        "endpoint": settings.get("endpoint", "https://api.indexnow.org/indexnow"),
        "site_url": SITE_URL,
        "host": urllib.parse.urlsplit(SITE_URL).netloc,
    }


def digest(text: str) -> str:
    return hashlib.sha256(VOLATILE.sub("", text).encode("utf-8")).hexdigest()[:16]


def page_digest(url: str, path: Path, site_url: str, site: Path = SITE) -> str:
    """The hash of the page at ``path``, plus the data files that fill it in (DATA_FOR)."""
    text = path.read_text(encoding="utf-8")
    for rel in DATA_FOR.get(url[len(site_url) :], ()):
        data = site / rel
        if data.is_file():
            text += "\n" + data.read_text(encoding="utf-8")
    return digest(text)


def sitemap_urls(site: Path = SITE) -> list[tuple[str, str]]:
    """(loc, lastmod) for every URL in site/sitemap.xml, in order."""
    root = ET.parse(site / "sitemap.xml").getroot()
    out = []
    for url in root.iter(f"{{{SITEMAP_NS}}}url"):
        loc = url.findtext(f"{{{SITEMAP_NS}}}loc") or ""
        lastmod = url.findtext(f"{{{SITEMAP_NS}}}lastmod") or ""
        if loc:
            out.append((loc, lastmod))
    return out


def page_file(url: str, site_url: str, site: Path = SITE) -> Path | None:
    """The file under site/ that serves ``url`` (a query string is served by the same page)."""
    if not url.startswith(site_url):
        return None
    path = urllib.parse.urlsplit(url[len(site_url) :]).path
    if path in ("", "/"):
        return site / "index.html"
    if path.endswith("/"):
        return site / path / "index.html"
    return site / path


def fetch_state(url: str, opener: Fetch | None = None) -> dict[str, Any] | None:
    """The state the live site published, {} when it has none yet (404), None when it can't be read."""
    opener = opener or (lambda target: urllib.request.urlopen(target, timeout=TIMEOUT))
    try:
        with opener(url) as response:
            state = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        log(f"could not read {url}: HTTP {error.code}")
        return None
    except (OSError, ValueError) as error:
        log(f"could not read {url}: {error}")
        return None
    return state if isinstance(state, dict) else None


def compare(
    pages: Iterable[tuple[str, str, str]], old: dict[str, Any] | None, today: str
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """New state and the changed URLs, from (url, hash, sitemap lastmod) and the previous state.

    ``old`` is {} on the first deploy (every URL changed; it keeps the sitemap's own lastmod) and None when
    the previous state could not be read (nothing is submitted, lastmod stays as the sitemap has it).
    """
    state: dict[str, dict[str, str]] = {}
    changed = []
    for url, page_hash, lastmod in pages:
        previous = (old or {}).get(url)
        if isinstance(previous, dict) and previous.get("h") == page_hash and previous.get("d"):
            state[url] = {"h": page_hash, "d": str(previous["d"])}
            continue
        if old is None or not old:
            state[url] = {"h": page_hash, "d": lastmod or today}
        else:
            state[url] = {"h": page_hash, "d": today}
        if old is not None:
            changed.append(url)
    return state, changed


def write_sitemap_lastmod(state: dict[str, dict[str, str]], site: Path = SITE) -> None:
    """Rewrite site/sitemap.xml with each URL's lastmod from ``state`` (URLs missing from it keep theirs)."""
    ET.register_namespace("", SITEMAP_NS)
    path = site / "sitemap.xml"
    tree = ET.parse(path)
    for url in tree.getroot().iter(f"{{{SITEMAP_NS}}}url"):
        loc = url.findtext(f"{{{SITEMAP_NS}}}loc") or ""
        lastmod = url.find(f"{{{SITEMAP_NS}}}lastmod")
        if loc in state and lastmod is not None:
            lastmod.text = state[loc]["d"]
    ET.indent(tree.getroot())
    path.write_bytes(ET.tostring(tree.getroot(), encoding="utf-8", xml_declaration=True) + b"\n")


def prepare(out: Path, *, site: Path = SITE, opener: Fetch | None = None, today: str | None = None) -> list[str]:
    settings = load_settings()
    site_url = settings["site_url"]
    today = today or dt.datetime.now(dt.UTC).date().isoformat()
    pages = []
    for loc, lastmod in sitemap_urls(site):
        path = page_file(loc, site_url, site)
        if path is None or not path.is_file():
            continue
        pages.append((loc, page_digest(loc, path, site_url, site), lastmod))
    old = fetch_state(f"{site_url}{STATE_NAME}", opener)
    state, changed = compare(pages, old, today)
    (site / STATE_NAME).write_text(json.dumps(state, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    write_sitemap_lastmod(state, site)
    out.write_text("".join(f"{url}\n" for url in changed), encoding="utf-8")
    first = " (first deploy: every page)" if old == {} else ""
    log(f"{len(changed)} of {len(pages)} pages changed{first}")
    return changed


def payload(urls: list[str], settings: dict[str, str]) -> bytes:
    return json.dumps(
        {
            "host": settings["host"],
            "key": settings["key"],
            "keyLocation": f"{settings['site_url']}{settings['key']}.txt",
            "urlList": urls,
        }
    ).encode("utf-8")


def submit(listfile: Path, *, opener: Fetch | None = None) -> int:
    """POST the changed URLs; returns how many were sent. Errors are printed, never raised."""
    settings = load_settings()
    urls = [line.strip() for line in listfile.read_text(encoding="utf-8").splitlines() if line.strip()]
    urls = [url for url in urls if urllib.parse.urlsplit(url).netloc == settings["host"]]
    if not urls:
        log("nothing to submit")
        return 0
    opener = opener or (lambda request: urllib.request.urlopen(request, timeout=TIMEOUT))
    sent = 0
    for start in range(0, len(urls), BATCH):
        batch = urls[start : start + BATCH]
        request = urllib.request.Request(
            settings["endpoint"],
            data=payload(batch, settings),
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with opener(request) as response:
                log(f"HTTP {response.status} for {len(batch)} URLs")
            sent += len(batch)
        except urllib.error.HTTPError as error:
            # 403: the key file is not live yet. 422: a URL is not on the host. 429: too many requests.
            log(f"HTTP {error.code} for {len(batch)} URLs: {error.read()[:200]!r}")
        except OSError as error:
            log(f"request failed: {error}")
    return sent


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("prepare", "submit"):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        if args[0] == "prepare":
            prepare(Path(args[1]))
        else:
            submit(Path(args[1]))
    except Exception as error:
        log(f"{args[0]} skipped: {type(error).__name__}: {error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
