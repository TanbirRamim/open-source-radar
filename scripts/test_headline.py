"""One set of headline numbers (radar.headline_numbers) and the Radar scope (scripts/scope.py).

Every surface that quotes the figures (README, home, /stats/, /about/, llms.txt, the feeds, the issue
index, link previews, the scope image, site/data/issues.json, the yearly report, the project pages and their
README cards) must print the same ones. The render test
below builds a whole site from a fixture and fails if any two of them disagree; the last test checks the
committed README and scope image against the committed data.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import radar
import scope
from pages import common

ROOT = Path(__file__).resolve().parent.parent
GENERATED_AT = "2026-12-20T05:17:00+00:00"
# "2,018 free beginner issues in 890 projects", in prose, Markdown (**2,018**) or HTML (<b>2,018</b>).
PAIR = re.compile(
    r"(?:\*\*|<b>)?([\d,]+)(?:\*\*|</b>)? free beginner issues? in (?:\*\*|<b>)?([\d,]+)(?:\*\*|</b>)? projects?"
)


def fixture(*, unknown_repo: bool = True) -> dict:
    """Eleven languages, every ring, replies on some, one help wanted issue and one from an unknown repo."""
    languages = ["Rust", "Python", "Go", "Java", "C", "Ruby", "Zig", "Lua", "Elixir", "Nim", "Haskell", "OCaml"]
    repositories = {}
    issues = []
    ages = [0, 3, 10, 45, 200, 500, 2500]
    for index, language in enumerate(languages):
        for repo_index in range(1 + index % 3):
            name = f"org{index}/repo{repo_index}"
            repositories[name] = {
                "url": f"https://github.com/{name}",
                "language": language,
                "buckets": ["web"] if index % 2 else ["devtools"],
                "stars": 100 + index,
                "policy": {},
                "description": f"A {language} project",
                "open_count": 1,
                "license": "MIT",
                "topics": [],
            }
            for number in range(1 + (index + repo_index) % 4):
                created = dt.date(2026, 12, 20) - dt.timedelta(days=ages[(index + number) % len(ages)])
                issues.append(
                    {
                        "repo": name,
                        "level": "beginner",
                        "title": f"Fix {language} thing {number}",
                        "url": f"https://github.com/{name}/issues/{number + 1}",
                        "comments": number % 3,
                        "created": created.isoformat(),
                        "updated": "2026-12-19",
                        "maintainer_replied": number % 2 == 1,
                        "labels": ["good first issue"],
                    }
                )
    issues.append(
        {
            "repo": "org0/repo0",
            "level": "help-wanted",
            "title": "Bigger job",
            "url": "https://github.com/org0/repo0/issues/99",
            "comments": 0,
            "created": "2026-12-01",
            "updated": "2026-12-19",
            "labels": ["help wanted"],
        }
    )
    if unknown_repo:  # not in repositories: headline_numbers must not count it
        issues.append(dict(issues[0], repo="gone/away", url="https://github.com/gone/away/issues/1"))
    return {"generated_at": GENERATED_AT, "repositories": repositories, "issues": issues}


class HeadlineNumbersTests(unittest.TestCase):
    def test_counts_follow_the_definitions(self):
        data = fixture()
        numbers = radar.headline_numbers(data["repositories"], data["issues"], GENERATED_AT)
        listed = [i for i in data["issues"] if i["repo"] in data["repositories"]]
        beginner = [i for i in listed if i["level"] == "beginner"]
        self.assertEqual(numbers["beginner"], len(beginner))
        self.assertEqual(numbers["beginner_projects"], len({i["repo"] for i in beginner}))
        self.assertEqual(numbers["issues"], len(listed))
        self.assertEqual(numbers["help_wanted"], 1)
        self.assertEqual(numbers["projects"], len({i["repo"] for i in listed}))
        self.assertEqual(numbers["checked_text"], "20 Dec 2026, 05:17 UTC")
        self.assertEqual(numbers["checked_day"], "20 Dec")

    def test_sentences(self):
        numbers = {"beginner": 2018, "beginner_projects": 890, "checked_text": "25 Dec 2026, 22:54 UTC"}
        numbers["checked_day"] = "25 Dec"
        self.assertEqual(
            common.headline_sentence(numbers),
            "2,018 free beginner issues in 890 projects, checked 25 Dec 2026, 22:54 UTC",
        )
        self.assertEqual(
            common.headline_sentence(numbers, when="day"), "2,018 free beginner issues in 890 projects, checked 25 Dec"
        )
        one = {**numbers, "beginner": 1, "beginner_projects": 1}
        self.assertEqual(common.headline_sentence(one, when=""), "1 free beginner issue in 1 project")
        self.assertEqual(radar.preview_title(214, "Rust", "26 Dec"), "214 free beginner issues in Rust, checked 26 Dec")


class ScopeTests(unittest.TestCase):
    def setUp(self):
        data = fixture()
        self.repositories = data["repositories"]
        self.beginner = radar.free_beginner_issues(self.repositories, data["issues"])

    def build(self, issues=None):
        return scope.build(self.beginner if issues is None else issues, self.repositories, GENERATED_AT)

    def test_one_blip_per_issue_and_sectors_add_up(self):
        picture = self.build()
        self.assertEqual(picture.total, len(self.beginner))
        self.assertEqual(sum(len(s.blips) for s in picture.sectors), len(self.beginner))
        self.assertEqual(sum(s.count for s in picture.sectors), picture.total)
        self.assertEqual(picture.replied, sum(bool(i["maintainer_replied"]) for i in self.beginner))
        self.assertEqual(sum(picture.rings), picture.total)
        # Ten named languages, then the rest grouped.
        self.assertEqual(len(picture.sectors), scope.TOP_LANGUAGES + 1)
        self.assertEqual(picture.sectors[-1].language, scope.OTHER)
        self.assertEqual(picture.sectors[-1].languages, 2)
        self.assertAlmostEqual(picture.sectors[-1].end, 2 * 3.141592653589793)

    def test_layout_is_deterministic_and_blips_keep_their_place(self):
        first, second = self.build(), self.build(list(reversed(self.beginner)))
        self.assertEqual(scope.card(first, beginner_projects=3), scope.card(second, beginner_projects=3))
        # An issue keeps its exact spot when an issue in another language is added.
        extra = dict(self.beginner[-1], url="https://github.com/x/y/issues/7")
        third = self.build([*self.beginner, extra])
        lead = first.sectors[0]
        lead_again = next(s for s in third.sectors if s.language == lead.language)
        # Blips are placed by their share of the sector, so they keep their order and ring.
        self.assertEqual(len(lead.blips), len(lead_again.blips))
        self.assertEqual([b[2] for b in lead.blips], [b[2] for b in lead_again.blips])

    def test_blips_sit_inside_their_ring_and_sector(self):
        import math

        today = dt.date.fromisoformat(GENERATED_AT[:10])
        for days in (0, 6, 7, 29, 30, 89, 90, 364, 365, 5000):
            ring = scope.ring_of(days)
            for jitter in (0.0, 0.5, 1.0):
                r = scope.radius_for(days, jitter)
                inner = scope.RADII[ring - 1] if ring else 0
                self.assertTrue(inner < r < scope.RADII[ring], (days, jitter, r))
        picture = self.build()
        for sector in picture.sectors:
            for x, y, _ in sector.blips:
                theta = math.atan2(x, -y) % (2 * math.pi)
                self.assertTrue(sector.start <= theta <= sector.end, sector.language)
        self.assertEqual(scope.age_days("2026-12-19", today), 1)

    def test_page_dial_is_accessible_and_links_every_slice(self):
        picture = self.build()
        svg = scope.disc(picture, beginner_projects=3, link=lambda s: f"issues/?language={s.language}")
        self.assertIn('role="group" aria-labelledby="scope-title">', svg)
        self.assertRegex(svg, r'<title id="scope-title">Radar scope: [\d,]+ free beginner issues')
        # The figcaption says it in words, so no <desc> (a screen reader would hear it twice), and each
        # slice is named once, by its <title>.
        self.assertNotIn("<desc", svg)
        self.assertNotIn("aria-label=", svg)
        links = re.findall(r'<a class="sc" href="([^"]+)"><title>([^<]+)</title>', svg)
        self.assertEqual(len(links), len(picture.sectors))
        for _, label in links:
            self.assertRegex(label, r": [\d,]+ free beginner issues?, [\d,]+ with a maintainer reply")
        self.assertNotIn("—", svg)

    def test_page_dial_starts_at_its_labels(self):
        picture = self.build()
        svg = scope.disc(picture, beginner_projects=3, link=lambda s: "x")
        left, _, width, _ = map(float, re.search(r'viewBox="([^"]+)"', svg).group(1).split())
        # The box ends where the labels do, not at a fixed 760-unit margin.
        self.assertGreater(left, 0)
        self.assertLess(left + width, 760)
        self.assertRegex(svg, r'style="--crop-w:[\d.]+%;--crop-x:[\d.]+%"')

    def test_slices_with_a_chip_leave_the_tab_order(self):
        picture = self.build()
        first = picture.sectors[0].language
        svg = scope.disc(picture, beginner_projects=3, link=lambda s: "x", focusable=lambda s: s.language != first)
        self.assertEqual(svg.count('tabindex="-1"'), 1)

    def test_one_cut_for_recent(self):
        # Day 30 counts as the last 30 days on /stats/, so the 30d ring holds it too.
        self.assertTrue(scope.opened_in_last(30, 30))
        self.assertFalse(scope.opened_in_last(31, 30))
        self.assertEqual(scope.ring_of(7), 0)
        self.assertEqual(scope.ring_of(30), 1)
        self.assertEqual(scope.ring_of(31), 2)

    def test_other_is_labelled_by_how_many_languages_it_holds(self):
        sector = scope.Sector(language=scope.OTHER, count=460, languages=21)
        self.assertEqual(scope.short_label(sector), "21 more")
        picture = self.build()
        self.assertNotIn("has the most,", scope.summary(picture, 3))
        self.assertIn("has the most of any one language", scope.summary(picture, 3))

    def test_standalone_images(self):
        picture = self.build()
        for theme in ("light", "dark"):
            svg = scope.card(picture, beginner_projects=7, theme=theme)
            self.assertTrue(svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630"'))
            self.assertIn(scope.THEMES[theme]["accent"], svg)
            self.assertIn(f">{picture.total:,}</text>", svg)
            self.assertIn("checked 20 Dec 2026, 05:17 UTC", svg)
        social = scope.card(picture, beginner_projects=7, live=False)
        self.assertNotIn(f">{picture.total:,}</text>", social)
        self.assertNotIn("checked 20 Dec", social)

    def test_empty_scope_still_draws(self):
        picture = self.build([])
        self.assertEqual(picture.total, 0)
        self.assertIn("No free beginner issues right now", scope.summary(picture, 0))
        self.assertIn("<svg", scope.card(picture, beginner_projects=0))


class EverySurfaceAgreesTests(unittest.TestCase):
    def test_render_prints_one_set_of_numbers_everywhere(self):
        data = fixture(unknown_repo=False)
        numbers = radar.headline_numbers(data["repositories"], data["issues"], GENERATED_AT)
        expected = (f"{numbers['beginner']:,}", f"{numbers['beginner_projects']:,}")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "issues.json").write_text(json.dumps(data), encoding="utf-8")
            shutil.copy(ROOT / "README.md", root / "README.md")
            shutil.copytree(ROOT / "site", root / "site", ignore=shutil.ignore_patterns("badges", "data", "beginner"))
            config = radar.load_config()
            with (
                patch.object(radar, "ROOT", root),
                patch.object(radar, "ISSUES_PATH", root / "data" / "issues.json"),
                patch.object(radar, "SITE_DATA_PATH", root / "site" / "data" / "issues.json"),
            ):
                radar.render(config)
            surfaces = {
                "README.md": (root / "README.md").read_text(encoding="utf-8"),
                "issues/README.md": (root / "issues" / "README.md").read_text(encoding="utf-8"),
                "home": (root / "site" / "index.html").read_text(encoding="utf-8"),
                "stats": (root / "site" / "stats" / "index.html").read_text(encoding="utf-8"),
                "about": (root / "site" / "about" / "index.html").read_text(encoding="utf-8"),
                "llms.txt": (root / "site" / "llms.txt").read_text(encoding="utf-8"),
                "feeds": (root / "site" / "feeds" / "index.html").read_text(encoding="utf-8"),
                "all.xml": (root / "site" / "feeds" / "all.xml").read_text(encoding="utf-8"),
                "beginner hub": (root / "site" / "beginner" / "index.html").read_text(encoding="utf-8"),
                "scope.svg": (root / "site" / "scope.svg").read_text(encoding="utf-8"),
                "scope-dark.svg": (root / "site" / "scope-dark.svg").read_text(encoding="utf-8"),
                "report": (root / "site" / "report" / "2026" / "index.html").read_text(encoding="utf-8"),
                "project index": (root / "site" / "p" / "index.html").read_text(encoding="utf-8"),
            }
            site_data = json.loads((root / "site" / "data" / "issues.json").read_text(encoding="utf-8"))
            report = json.loads((root / "data" / "reports" / "2026.json").read_text(encoding="utf-8"))
            # Each project page and README card counts its own share of the same issues.
            listed = re.findall(r'<span class="meta">([\d,]+)<span class="visually-hidden">', surfaces["project index"])
            # A card for a project that left the list says it has none, so only the counted ones add up.
            on_cards = [
                int(count.replace(",", ""))
                for path in (root / "site" / "cards").rglob("*.svg")
                for count in re.findall(r"<title>[^<]*: ([\d,]+) open beginner issues?[,.] ", path.read_text("utf-8"))
            ]
        seen = {}
        for name, text in surfaces.items():
            pairs = set(PAIR.findall(text))
            self.assertTrue(pairs, f"{name} does not print the headline")
            seen[name] = pairs
        disagree = {name: pairs for name, pairs in seen.items() if pairs != {expected}}
        self.assertEqual(disagree, {}, f"expected {expected} everywhere")
        self.assertEqual(site_data["headline"]["beginner"], numbers["beginner"])
        self.assertEqual(site_data["headline"]["projects"], numbers["projects"])
        # The full count (help wanted too) where a surface gives it.
        full = f"{numbers['issues']:,} open, unclaimed issues in {numbers['projects']:,}"
        for name in ("llms.txt", "about"):
            self.assertIn(full, surfaces[name].replace("**", ""), name)
        self.assertIn(
            f"**{numbers['issues']:,}** open, unclaimed issues in **{numbers['projects']:,}**", surfaces["README.md"]
        )
        # The home hero counts the same beginner issues, and the scope image shows the same total.
        self.assertIn(f'<b>{expected[0]}</b> <span data-i18n="home.proofBeginner">', surfaces["home"])
        self.assertIn(f'class="c-big" x="816" y="210">{expected[0]}</text>', surfaces["scope.svg"])
        self.assertIn(f"checked {numbers['checked_text']}", surfaces["README.md"])
        # The yearly report keeps the same two figures in its frozen data, and the project pages add up to them.
        self.assertEqual((report["issues"], report["projects"]), (numbers["beginner"], numbers["beginner_projects"]))
        self.assertEqual(len(listed), numbers["beginner_projects"])
        self.assertEqual(sum(int(n.replace(",", "")) for n in listed), numbers["beginner"])
        self.assertEqual((len(on_cards), sum(on_cards)), (numbers["beginner_projects"], numbers["beginner"]))

    def test_committed_readme_and_scope_match_the_committed_data(self):
        # The committed data is the scan plus the recheck a full refresh runs right before its commit
        # (data/taken.json), and the README and the scope images were rendered from the two together.
        payload = radar.read_listed()
        numbers = radar.headline_numbers(payload["repositories"], payload["issues"], payload["checked_at"])
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        block = re.search(r"<!-- RADAR:SCOPE:START -->(.*?)<!-- RADAR:SCOPE:END -->", readme, re.DOTALL)
        self.assertIsNotNone(block, "README.md lost its RADAR:SCOPE block")
        hint = "run `python scripts/radar.py render` and commit README.md and site/scope*.svg with the data"
        self.assertEqual(
            radar.readme_scope_block(numbers),
            f"<!-- RADAR:SCOPE:START -->{block.group(1)}<!-- RADAR:SCOPE:END -->",
            hint,
        )
        for name in ("scope.svg", "scope-dark.svg"):
            svg = (ROOT / "site" / name).read_text(encoding="utf-8")
            self.assertIn(f">{numbers['beginner']:,}</text>", svg, hint)
            self.assertIn(f"checked {numbers['checked_text']}", svg, hint)


if __name__ == "__main__":
    unittest.main()
