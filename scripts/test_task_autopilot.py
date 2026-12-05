import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import task_autopilot as ap


def guide(root: Path, files: list[str]) -> None:
    for name in files:
        path = root / "guide" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")


def gfi(title: str, body: str = "", assignee: bool = False) -> dict:
    return {
        "title": title,
        "body": body,
        "assignees": [{"login": "someone"}] if assignee else [],
        "labels": [{"name": "good first issue"}],
    }


class TaskAutopilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        guide(
            self.root,
            [
                "01-why-contribute.md",
                "02-setup.md",
                "glossary.md",
                "faq.md",
                "bn/02-setup.md",
                "es/01-why-contribute.md",
                "es/02-setup.md",
                "es/glossary.md",
                "es/faq.md",
            ],
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_titles(self):
        self.assertEqual(
            ap.title_for("05-first-pull-request.md", "Bengali"), "Translate chapter 5 (first pull request) to Bengali"
        )
        self.assertEqual(ap.title_for("glossary.md", "Hindi"), "Translate the glossary to Hindi")
        self.assertEqual(ap.title_for("faq.md", "Bengali"), "Translate the FAQ to Bengali")

    def test_missing_translations_take_turns_between_languages(self):
        self.assertEqual(
            ap.missing_translations(self.root),
            [("bn", "01-why-contribute.md"), ("bn", "glossary.md"), ("bn", "faq.md")],
        )
        guide(self.root, ["uk/README.md"])
        self.assertEqual(
            ap.missing_translations(self.root),
            [
                ("bn", "01-why-contribute.md"),
                ("uk", "01-why-contribute.md"),
                ("bn", "glossary.md"),
                ("uk", "02-setup.md"),
                ("bn", "faq.md"),
                ("uk", "glossary.md"),
                ("uk", "faq.md"),
            ],
        )

    def test_extra_pages_need_an_english_source(self):
        (self.root / "guide" / "faq.md").unlink()
        self.assertEqual(ap.chapters(self.root), ["01-why-contribute.md", "02-setup.md", "glossary.md"])
        self.assertNotIn(("bn", "faq.md"), ap.missing_translations(self.root))

    def test_languages_without_a_folder_get_nothing(self):
        self.assertNotIn("vi", {folder for folder, _ in ap.missing_translations(self.root)})

    def test_new_arabic_and_serbian_guide_folders_are_eligible(self):
        guide(self.root, ["ar/README.md", "sr/README.md"])
        missing = ap.missing_translations(self.root)
        self.assertIn(("ar", "01-why-contribute.md"), missing)
        self.assertIn(("sr", "01-why-contribute.md"), missing)

    def test_every_real_guide_folder_is_registered(self):
        # A translation folder missing from LANGUAGES silently gets no issues (that's how ar and sr were missed).
        folders = {p.name for p in (ap.ROOT / "guide").iterdir() if p.is_dir()}
        self.assertEqual(folders - set(ap.LANGUAGES), set())

    def test_opens_only_enough_to_reach_the_minimum(self):
        guide(self.root, ["uk/README.md"])
        issues = [gfi(f"free {n}") for n in range(ap.MIN_FREE - 1)]
        self.assertEqual(ap.plan(issues, self.root), [("bn", "01-why-contribute.md")])
        issues.append(gfi("one more"))
        self.assertEqual(ap.plan(issues, self.root), [])

    def test_claimed_issues_do_not_count_as_free(self):
        issues = [gfi(f"taken {n}", assignee=True) for n in range(10)]
        self.assertEqual(len(ap.plan(issues, self.root)), 3)

    def test_existing_issue_by_title_or_path_is_not_duplicated(self):
        issues = [
            gfi("Translate chapter 1 (why contribute) to Bengali", assignee=True),
            gfi("Bengali glossary", body="Create `guide/bn/glossary.md` translated from ..."),
            gfi("Translate the FAQ to Bengali", assignee=True),
        ]
        self.assertEqual(ap.plan(issues, self.root), [])

    def test_body_points_at_the_target_file_and_claim_bot(self):
        body = ap.body_for("bn", "glossary.md", "Bengali")
        self.assertIn("`guide/bn/glossary.md`", body)
        self.assertIn("/claim", body)

    def test_body_for_chapter_five_mentions_previous_chapter_and_guide_readme(self):
        body = ap.body_for("vi", "05-first-pull-request.md", "Vietnamese")
        self.assertIn("`guide/vi/04-find-an-issue.md`", body)
        self.assertIn("`guide/README.md`", body)
        self.assertIn("next", body.lower())

    def test_body_skips_next_link_for_chapter_one_glossary_and_faq(self):
        for page in ("01-why-contribute.md", "glossary.md", "faq.md"):
            with self.subTest(page=page):
                body = ap.body_for("bn", page, "Bengali")
                self.assertIn("`guide/README.md`", body)
                self.assertNotIn("next", body.lower())

    def test_body_skips_next_link_when_previous_chapter_is_not_translated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "guide" / "xx").mkdir(parents=True)
            for name in ("01-why-contribute.md", "02-setup.md", "03-choose-a-project.md"):
                (root / "guide" / name).write_text("# x\n")
            (root / "guide" / "xx" / "01-why-contribute.md").write_text("# x\n")
            body = ap.body_for("xx", "02-setup.md", "Test", root)
            self.assertIn("`guide/xx/01-why-contribute.md`", body)
            body = ap.body_for("xx", "03-choose-a-project.md", "Test", root)
            self.assertNotIn("next", body.lower())
            self.assertIn("`guide/README.md`", body)


if __name__ == "__main__":
    unittest.main()


class GuideProgressTests(unittest.TestCase):
    def test_table_counts_pages_and_lists_missing_ones(self):
        import guide_progress as gp

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            guide(
                root, ["01-a.md", "02-b.md", "glossary.md", "es/01-a.md", "es/02-b.md", "es/glossary.md", "pl/02-b.md"]
            )
            table = gp.render_table(root)
        rows = table.splitlines()[2:]
        self.assertEqual(len(rows), 2)
        self.assertIn("[Español (Spanish)](es/README.md) | 3 of 3 pages (100%) | nothing |", rows[0])
        self.assertIn("[Polski (Polish)](pl/README.md) | 1 of 3 pages (33%) | 1, glossary |", rows[1])

    def test_every_language_has_native_name(self):
        import guide_progress as gp

        self.assertEqual(set(gp.NATIVE), set(ap.LANGUAGES))
        for code, english in ap.LANGUAGES.items():
            native, _, suffix = gp.NATIVE[code].rpartition(" (")
            self.assertEqual(suffix, f"{english})", code)
            self.assertTrue(native.strip(), code)
            self.assertNotEqual(native, english, code)

    def test_guide_readme_table_is_up_to_date(self):
        import guide_progress as gp

        path = ap.ROOT / "guide" / "README.md"
        text = path.read_text(encoding="utf-8")
        self.assertEqual(
            text, gp.updated_readme(text), "translation table is stale: run python3 scripts/guide_progress.py --write"
        )
