"""No page says how often Radar refreshes. Pages say when the list was last checked.

"Twice a day" and "every 12 hours" were printed in about sixty places and 17 languages while the list went
22 hours without an update. The schedule is a slot every half hour with rules on top (scripts/refresh.py),
GitHub starts scheduled runs late and drops some, so any number written into a page is wrong sooner or
later. These tests fail when one comes back: in the files people read or the site serves, in a fixture
render of every generated page, and in the translations.

    python -m unittest discover scripts -p test_cadence.py
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

import test_site_url

ROOT = Path(__file__).resolve().parent.parent

# English. "12-hour clock" is how events.js describes a time format, not a schedule.
CADENCE = (
    r"twice[ -]a[ -]day",
    r"twice[ -]daily",
    r"(?:every|within) (?:12|twelve) hours",
    r"(?:12|twelve) hours later",
    r"12-hour(?! clock)",
)
# The same two claims in the languages the site, the READMEs and the guide are translated into.
TRANSLATED = (
    "مرتين (?:في اليوم|يوميا)",
    "كل 12 ساعة",
    "দিনে দুবার",
    "প্রতি ১২ ঘণ্টা",
    "zweimal (?:am Tag|täglich)",
    "alle 12 Stunden",
    "dos veces al día",
    "cada 12 horas",
    "deux fois par jour",
    "toutes les 12 heures",
    "פעמיים ביום",
    "כל 12 שעות",
    "दिन में दो बार",
    "हर 12 घंटे",
    "dua kali sehari",
    "setiap 12 jam",
    "due volte al giorno",
    "ogni 12 ore",
    "1 ?日 ?2 ?回",
    "12 ?時間ごと",
    "하루에? 두 번",
    "12시간마다",
    "dwa razy dziennie",
    "co 12 godzin",
    "duas vezes (?:por|ao) dia",
    "a cada 12 horas",
    "dva puta dnevno",
    "svakih 12 sati",
    "วันละสองครั้ง",
    "ทุก 12 ชั่วโมง",
    "günde iki kez",
    "12 saatte bir",
    "двічі на день",
    "кожні 12 годин",
    "hai lần mỗi ngày",
    "mỗi 12 giờ",
    "每天(?:更新|重新计算|检查)?两次",
    "每 ?12 ?小时",
)
CLAIM = re.compile("|".join((*CADENCE, *TRANSLATED)), re.IGNORECASE)
# The changelog keeps what the first release said about itself.
ALLOWED = {("CHANGELOG.md", "- Issue index for 30 languages and 12 topics, refreshed twice a day.")}
# The two share images printed "checked twice a day" in the picture, where no text scan can see it. A merge
# or rebase that brings one of those files back fails here.
CADENCE_IMAGES = {
    "site/assets/og.png": "83f5b7a8d2a02ddbc465f4a3b5a252bb5d5be13ab54d14aba251f51248d39db9",
    "site/assets/og-scope.png": "b1197dc297d8a4f6290a0978f4a48d5b7b673e109c8452855f57528579c1cae1",
}


def claims(rel: str, text: str) -> list[str]:
    return [
        f"{rel}:{number}: {line.strip()[:160]}"
        for number, line in enumerate(text.splitlines(), 1)
        if CLAIM.search(line) and (rel, line) not in ALLOWED
    ]


class CadenceTests(unittest.TestCase):
    site_root: ClassVar[Path]
    _tmp: ClassVar[tempfile.TemporaryDirectory]

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.site_root = Path(cls._tmp.name)
        # One language without an issue, so its "No open ... issues right now" page is rendered too.
        with patch.dict(test_site_url.FIXTURE_CONFIG["languages"], {"Elixir": "elixir"}):
            test_site_url.render_fixture_site(cls.site_root)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_the_check_finds_the_claims_it_is_there_for(self):
        for line in (
            "Beginner issues you can still pick up, checked twice a day.",
            "A GitHub Actions workflow rebuilds everything every 12 hours.",
            "Radar checks again within 12 hours.",
            "the twice-daily refresh",
            "The next refresh, 12 hours later, tries again.",
            "Die Liste wird alle 12 Stunden aktualisiert.",
            "一覧は12時間ごとに更新されます。",
            "স্কোর দিনে দুবার নতুন করে হিসাব হয়।",
            "ويتم تحديثها كل 12 ساعة",
        ):
            with self.subTest(line=line):
                self.assertEqual(len(claims("page.html", line)), 1)
        for line in (
            "Last checked against GitHub 40 minutes ago.",
            "Checked against GitHub again through the day.",
            '"10:30 AM" where the reader\'s locale uses a 12-hour clock',
            "Merges outside pull requests in about 12 hours.",
        ):
            with self.subTest(line=line):
                self.assertEqual(claims("page.html", line), [])

    def test_no_file_people_read_states_a_cadence(self):
        # Everything test_site_url scans (READMEs, docs, the guide, site/, the scripts), plus the page
        # modules, which hold most of the sentences the site prints.
        pages = sorted(path.relative_to(ROOT).as_posix() for path in (ROOT / "scripts" / "pages").glob("*.py"))
        # A local render leaves the home page behind (.gitignore: /site/index.html). It is build output,
        # covered by the fixture render below.
        files = [rel for rel in (*test_site_url.scanned_files(), *pages) if rel != "site/index.html"]
        for expected in (
            "README.md",
            "README.de.md",
            "docs/data.md",
            "guide/faq.md",
            "scripts/radar.py",
            "scripts/pages/home.py",
            "site/issues/index.html",
            "site/assets/i18n.js",
            "site/assets/i18n/de.js",
            "site/assets/i18n/pages/home.js",
        ):
            self.assertIn(expected, files)
        problems = []
        for rel in files:
            problems += claims(rel, (ROOT / rel).read_text(encoding="utf-8"))
        self.assertEqual(problems, [], "say when the list was last checked, not how often:\n" + "\n".join(problems))

    def test_share_images_are_not_the_renders_that_print_a_cadence(self):
        for rel, old_render in CADENCE_IMAGES.items():
            digest = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertNotEqual(digest, old_render, f"{rel} says 'checked twice a day' in the picture; re-render it")
        # The sources of the two pictures say what the new renders say.
        card = (ROOT / "docs" / "social" / "og.html").read_text(encoding="utf-8")
        self.assertIn("checked against GitHub through the day.</p>", card)
        self.assertIn(">checked through the day</text>", (ROOT / "scripts" / "scope.py").read_text(encoding="utf-8"))

    def test_the_allowed_line_is_still_there(self):
        for rel, line in ALLOWED:
            self.assertIn(line, (ROOT / rel).read_text(encoding="utf-8").splitlines(), rel)

    def test_no_rendered_page_states_a_cadence(self):
        problems = []
        seen = 0
        for folder in ("site", "issues", "projects"):
            for path in sorted((self.site_root / folder).rglob("*")):
                if path.is_file() and path.suffix in test_site_url.TEXT_SUFFIXES:
                    seen += 1
                    problems += claims(path.relative_to(self.site_root).as_posix(), path.read_text(encoding="utf-8"))
        self.assertGreater(seen, 100)
        for rendered in (
            "site/llms.txt",
            "site/stats/index.html",
            "site/feeds/index.html",
            "issues/by-language/elixir.md",
        ):
            self.assertTrue((self.site_root / rendered).is_file(), rendered)
        self.assertEqual(problems, [], "say when the list was last checked, not how often:\n" + "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
