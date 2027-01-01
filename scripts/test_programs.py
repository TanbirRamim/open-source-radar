"""Tests for the programs and deadlines hub: data/programs.json, /programs/ and feeds/programs.ics."""

import copy
import datetime as dt
import html
import json
import re
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

import radar

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((Path(__file__).resolve().parent / "programs_test_cases.json").read_text(encoding="utf-8"))
DAY = dt.date.fromisoformat
STEPS = CASES["prepare"]["steps"]


def program(**overrides):
    """A valid program entry; override any field."""
    base = {
        "id": "gsoc",
        "name": "Google Summer of Code",
        "short": "GSoC",
        "edition": "2027",
        "url": "https://summerofcode.withgoogle.com/",
        "organiser": "Google",
        "kind": "mentorship",
        "summary": "Paid summer projects with open source organizations, with a mentor.",
        "paid": True,
        "stipend": "USD 750 to 6,600, by project size and country.",
        "who": "Students and people new to open source, 18 or older.",
        "open_to": ["students"],
        "remote": True,
        "effort": "90, 175 or 350 hours.",
        "region": "global",
        "dates": [
            {
                "label": "Contributor applications",
                "type": "apply",
                "start": "2027-03-15",
                "end": "2027-03-30",
                "status": "confirmed",
            },
        ],
        "recurrence": "Yearly; contributor applications in March.",
        "source": "https://developers.google.com/open-source/gsoc/timeline",
        "checked": "2026-12-25",
        "radar_link": "beginner/gsoc/",
        "banner": True,
    }
    base.update(overrides)
    return base


OPENS_DATES = [
    {"label": "Spring applications open", "type": "opens", "start": "2027-01-11", "status": "confirmed"},
    {"label": "Spring session", "type": "info", "start": "2027-03-15", "end": "2027-08-15", "status": "confirmed"},
    {"label": "Summer applications open", "type": "opens", "start": "2027-04-12", "status": "confirmed"},
    {"label": "Summer session", "type": "info", "start": "2027-06-14", "end": "2027-11-14", "status": "confirmed"},
]


def fixture_programs():
    """The shared fixture programs, filled in to full valid entries."""
    filled = []
    for item in copy.deepcopy(CASES["programs"]):
        entry = program(**item)
        if "radar_link" not in item:
            entry.pop("radar_link")
        if "banner" not in item:
            entry.pop("banner")
        if any(d["status"] == "expected" for d in entry["dates"]):
            entry["dates_note"] = "Based on last year's dates."
        entry.pop("short")
        entry.pop("edition")
        filled.append(entry)
    return filled


class ProgramsDataTests(unittest.TestCase):
    def load(self, programs, today=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "programs.json"
            path.write_text(json.dumps(programs), encoding="utf-8")
            return radar.load_programs(path, today)

    def assertProblem(self, entry, field, problem=None):
        with self.assertRaises(ValueError) as caught:
            self.load([entry])
        message = str(caught.exception)
        self.assertTrue(message.startswith(f"{entry.get('id', 'program #1')}: {field}: "), message)
        if problem:
            self.assertIn(problem, message)

    def test_a_valid_file_loads_and_a_missing_file_is_empty(self):
        self.assertEqual(self.load([program()])[0]["id"], "gsoc")
        self.assertEqual(radar.load_programs(Path("/nonexistent/programs.json")), [])

    def test_every_mistake_names_the_program_and_the_field(self):
        dates = program()["dates"]
        cases = [
            (program(kind="bootcamp"), "kind"),
            (program(id="GSoC 2027"), "id"),
            (program(id="open-now"), "id"),
            (program(url="http://example.com"), "url"),
            (program(source="example.com/timeline"), "source"),
            (program(paid="yes"), "paid"),
            (program(paid=1), "paid"),
            (program(stipend=""), "stipend"),
            (program(open_to=[]), "open_to"),
            (program(open_to=["kids"]), "open_to"),
            (program(open_to=["students", "students"]), "open_to"),
            (program(checked="25/12/2026"), "checked"),
            (program(checked="20261225"), "checked"),
            (program(summary="x" * 141), "summary"),
            (program(radar_link="https://example.com"), "radar_link"),
            (program(not_open_in=[]), "not_open_in"),
            (program(not_open_in=["Nepal"]), "not_open_in"),
            (program(dates=[{**dates[0], "type": "opens"}]), "dates[1].end"),
            (
                program(
                    dates=[{"label": "Applications open", "type": "info", "start": "2027-01-11", "status": "confirmed"}]
                ),
                "dates[1].type",
            ),
            (program(not_open_in=["India", "india"]), "not_open_in"),
            (program(not_open_in="India"), "not_open_in"),
            (program(who=" "), "who"),
            (program(chcked="2026-12-25"), "chcked"),
            (program(dates=[]), "dates"),
            (program(dates=[{**dates[0], "type": "deadline"}]), "dates[1].type"),
            (program(dates=[{**dates[0], "status": "maybe"}]), "dates[1].status"),
            (program(dates=[{**dates[0], "start": "2027-02-30"}]), "dates[1].start"),
            (program(dates=[{**dates[0], "end": "2027-03-01"}]), "dates[1].end"),
            (program(dates=[{**dates[0], "when": "soon"}]), "dates[1].when"),
            (program(dates=[dates[0], dict(dates[0])]), "dates[2].label"),
            (program(dates=[{**dates[0], "status": "expected"}]), "dates_note"),
            (program(prepare=["Read the guide"]), "prepare[1]"),
            (program(prepare=[{**STEPS[0], "txt": "Typo"}]), "prepare[1].txt"),
            (program(prepare=[{**STEPS[0], "text": "x" * 281}]), "prepare[1].text"),
            (program(prepare=[{**STEPS[0], "source": "http://example.org"}]), "prepare[1].source"),
            (program(prepare=[{**STEPS[0], "links": "https://example.org"}]), "prepare[1].links"),
            (program(prepare=[{**STEPS[0], "links": {"the list": "https://example.org"}}]), "prepare[1].links"),
            (program(prepare=[{**STEPS[0], "links": {"guides": "http://example.org"}}]), "prepare[1].links"),
            (
                program(
                    prepare=[
                        {**STEPS[0], "links": {"guides": "https://example.org", "the guides": "https://example.org/2"}}
                    ]
                ),
                "prepare[1].links",
            ),
            (program(prepare=[{**STEPS[0], "start": "soon"}]), "prepare[1].start"),
            (program(prepare=[{**STEPS[0], "end": "2026-12-01"}]), "prepare[1].end"),
            (program(prepare=[{**STEPS[0], "end": STEPS[1]["start"]}, STEPS[1]]), "prepare[2].start"),
        ]
        for entry, field in cases:
            with self.subTest(field=field):
                self.assertProblem(entry, field)
        missing = program()
        del missing["source"]
        self.assertProblem(missing, "source", "missing")

    def test_the_build_accepts_a_check_made_after_the_last_data_refresh(self):
        generated = "2026-12-25T13:47:00Z"
        late_night = dt.datetime(2026, 12, 27, 0, 30, tzinfo=dt.UTC)
        self.assertEqual(radar.latest_check_day(generated, late_night), DAY("2026-12-28"))
        self.assertEqual(radar.latest_check_day(generated, dt.datetime(2026, 12, 20, tzinfo=dt.UTC)), DAY("2026-12-26"))
        today = radar.now_utc().date()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            data = root / "data" / "programs.json"
            # Checked tomorrow by the real clock, with issue data from days ago: a normal re-check PR.
            data.write_text(json.dumps([program(checked=(today + dt.timedelta(days=1)).isoformat())]), encoding="utf-8")
            with patch.object(radar, "ROOT", root):
                self.assertTrue(radar.render_programs("2026-12-20T13:00:00Z"))
            data.write_text(json.dumps([program(checked=(today + dt.timedelta(days=3)).isoformat())]), encoding="utf-8")
            with (
                patch.object(radar, "ROOT", root),
                self.assertRaisesRegex(ValueError, "^gsoc: checked: is in the future"),
            ):
                radar.render_programs("2026-12-20T13:00:00Z")

    def test_llms_full_takes_a_check_made_after_the_last_data_refresh(self):
        # A re-check merged in the morning, with issue data from the night before, must not stop the deploy.
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data" / "programs.json").write_text(json.dumps([program(checked="2027-01-01")]))
            lines = radar.llms_full_sections(
                {"checked": "2026-12-31T23:35:46+00:00"}, {}, programs=True, events=False, report=None
            )
        self.assertIn("- 15 Mar 2027: Google Summer of Code 2027: Contributor applications (opens, confirmed)", lines)

    def test_rolling_programs_may_have_no_dates(self):
        self.assertEqual(self.load([program(dates=[], rolling=True)])[0]["dates"], [])

    def test_ids_are_unique_and_checked_is_not_in_the_future(self):
        with self.assertRaisesRegex(ValueError, "^gsoc: id: "):
            self.load([program(), program()])
        with self.assertRaisesRegex(ValueError, "^gsoc: checked: is in the future"):
            self.load([program(checked="2027-01-02")], DAY("2027-01-01"))

    def test_the_committed_file_is_valid(self):
        # Any data PR is checked by CI through this test.
        programs = radar.load_programs(ROOT / "data" / "programs.json", dt.date.today())
        self.assertGreaterEqual(len(programs), 20)
        for entry in programs:
            with self.subTest(program=entry["id"]):
                self.assertTrue(entry["source"].startswith("https://"))
                self.assertTrue(radar._iso_day(entry["checked"]))
                self.assertTrue(entry["dates"] or entry.get("rolling"))
                expected = [d for d in entry["dates"] if d["status"] == "expected"]
                if expected:
                    self.assertTrue(entry.get("dates_note"))

    def test_the_committed_file_has_the_core_programs(self):
        ids = {entry["id"] for entry in radar.load_programs(ROOT / "data" / "programs.json")}
        for wanted in ("gsoc", "outreachy", "lfx-mentorship", "hacktoberfest", "24-pull-requests"):
            self.assertIn(wanted, ids)
        gsoc = next(e for e in radar.load_programs(ROOT / "data" / "programs.json") if e["id"] == "gsoc")
        self.assertEqual(gsoc.get("radar_link"), "beginner/gsoc/")


class ProgramsScheduleTests(unittest.TestCase):
    def test_countdowns_and_sentences_match_the_shared_cases(self):
        for group in CASES["dates"]:
            for case in group["cases"]:
                with self.subTest(label=group["entry"]["label"], today=case["today"]):
                    today = DAY(case["today"])
                    self.assertEqual(radar.date_state(group["entry"], today), case["state"])
                    self.assertEqual(radar.date_countdown(group["entry"], today), (case["countdown"], case["tone"]))
                    self.assertEqual(radar.date_sentence(group["entry"], today), case["sentence"])

    def test_sections_at_fixed_dates_match_the_shared_cases(self):
        programs = fixture_programs()
        for case in CASES["sections"]:
            with self.subTest(today=case["today"]):
                today = DAY(case["today"])
                sections = radar.bucket_programs(programs, today)
                for key in radar.PROGRAM_SECTIONS:
                    self.assertEqual([p["id"] for p in sections[key]], case[key], key)
                self.assertEqual(radar.later_heading(sections["later"], today), case["later_heading"])

    def test_the_answer_at_the_top_matches_the_shared_cases(self):
        for case in CASES["answer"]["cases"]:
            with self.subTest(today=case["today"]):
                self.assertEqual(radar.programs_answer(CASES["answer"]["programs"], DAY(case["today"])), case["text"])

    def test_the_preparation_step_matches_the_shared_cases(self):
        entry = program(prepare=STEPS)
        for case in CASES["prepare"]["cases"]:
            with self.subTest(today=case["today"]):
                wanted = None if case["step"] is None else STEPS[case["step"]]
                self.assertEqual(radar.program_step(entry, DAY(case["today"])), wanted)
        self.assertIsNone(radar.program_step(program(), DAY("2027-01-01")))

    def test_an_opens_date_stays_open_until_the_programs_next_date(self):
        entry = program(dates=copy.deepcopy(OPENS_DATES))
        radar.fill_open_ends(entry)
        self.assertEqual([d.get("until") for d in entry["dates"]], ["2027-03-14", None, "2027-06-13", None])
        sections = {
            "2026-10-01": "later",
            "2026-12-25": "soon",
            "2027-01-11": "open",
            "2027-03-14": "open",
            "2027-03-15": "soon",
            "2027-04-20": "open",
            "2027-06-14": "closed",
        }
        for today, section in sections.items():
            self.assertEqual(radar.program_section(entry, DAY(today)), section, today)
        self.assertEqual(
            radar.date_sentence(radar.program_next(entry, DAY("2027-01-20")), DAY("2027-01-20")),
            "Spring applications open now",
        )
        self.assertEqual(
            radar.date_sentence(radar.program_next(entry, DAY("2027-03-20")), DAY("2027-03-20")),
            "Summer applications open in 23 days",
        )
        # The last "opens" date has nothing after it, so it stays open until someone re-checks.
        last = program(
            dates=[{"label": "Applications open", "type": "opens", "start": "2027-03-23", "status": "confirmed"}]
        )
        radar.fill_open_ends(last)
        self.assertNotIn("until", last["dates"][0])
        self.assertEqual(radar.program_section(last, DAY("2027-09-01")), "open")

    def test_an_open_window_with_a_closing_day_comes_before_an_opens_date(self):
        entry = program(
            dates=[
                {"label": "Applications open", "type": "opens", "start": "2027-01-11", "status": "confirmed"},
                {
                    "label": "Travel grants",
                    "type": "apply",
                    "start": "2027-01-15",
                    "end": "2027-02-01",
                    "status": "confirmed",
                },
            ]
        )
        radar.fill_open_ends(entry)
        self.assertEqual(radar.program_next(entry, DAY("2027-01-20"))["label"], "Travel grants")

    def test_programs_with_only_milestones_go_by_the_next_one(self):
        entry = program(
            dates=[
                {"label": "Spring applications open", "type": "info", "start": "2027-01-11", "status": "confirmed"},
                {
                    "label": "Spring session",
                    "type": "info",
                    "start": "2027-03-15",
                    "end": "2027-08-15",
                    "status": "confirmed",
                },
            ]
        )
        self.assertEqual(radar.program_section(entry, DAY("2026-12-25")), "soon")
        self.assertEqual(radar.program_section(entry, DAY("2026-10-01")), "later")
        self.assertEqual(radar.program_section(entry, DAY("2027-02-01")), "soon")
        self.assertEqual(radar.program_section(entry, DAY("2027-04-01")), "closed")
        self.assertEqual(
            radar.date_sentence(entry["dates"][0], DAY("2026-12-25")), "Spring applications open in 17 days"
        )

    def test_in_days_uses_days_then_weeks_then_months(self):
        self.assertEqual(
            [radar._in_days(n) for n in (0, 1, 2, 59, 60, 119, 120, 400)],
            [
                "today",
                "tomorrow",
                "in 2 days",
                "in 59 days",
                "in 8 weeks",
                "in 17 weeks",
                "in 4 months",
                "in 13 months",
            ],
        )

    def test_stale_after_120_days_and_passed_when_every_date_is_behind(self):
        entry = program(checked="2026-08-01")
        self.assertFalse(radar.program_is_stale(entry, DAY("2026-11-29")))
        self.assertTrue(radar.program_is_stale(entry, DAY("2026-11-30")))
        self.assertFalse(radar.program_dates_passed(entry, DAY("2027-03-30")))
        self.assertTrue(radar.program_dates_passed(entry, DAY("2027-03-31")))
        self.assertFalse(radar.program_dates_passed(program(dates=[], rolling=True), DAY("2030-01-01")))

    def test_titles_and_date_ranges(self):
        self.assertEqual(radar.program_title(program()), "Google Summer of Code 2027")
        self.assertEqual(radar.program_title(program(), short=True), "GSoC 2027")
        self.assertEqual(radar.program_title(program(short=None) | {"edition": "2027"}), "Google Summer of Code 2027")

        def rng(start, end=None):
            return radar.program_date_range({"start": start, **({"end": end} if end else {})})

        self.assertEqual(rng("2027-02-18"), "18 Feb 2027")
        self.assertEqual(rng("2027-03-15", "2027-03-30"), "15 to 30 Mar 2027")
        self.assertEqual(rng("2027-01-18", "2027-02-02"), "18 Jan to 2 Feb 2027")
        self.assertEqual(rng("2026-12-01", "2027-01-10"), "1 Dec 2026 to 10 Jan 2027")


class ProgramsPageTests(unittest.TestCase):
    def render(self, programs, generated_at="2026-12-25T13:00:00Z"):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            written = radar.render_programs_page(programs, generated_at)
            path = Path(tmp) / "site" / "programs" / "index.html"
            return written, path.read_text(encoding="utf-8") if path.exists() else ""

    def card(self, page, pid):
        match = re.search(rf'<li class="program" id="{pid}".*?\n      </li>', page, re.DOTALL)
        self.assertIsNotNone(match, pid)
        return match.group(0)

    def section_ids(self, page, anchor):
        match = re.search(rf'<section class="programs-section"[^>]*>\s*<h2 id="{anchor}".*?</section>', page, re.DOTALL)
        return re.findall(r'<li class="program" id="([^"]+)"', match.group(0)) if match else []

    def test_no_programs_writes_no_page(self):
        self.assertEqual(self.render([]), (False, ""))

    def test_sections_follow_the_build_date(self):
        programs = fixture_programs()
        _, page = self.render(programs, "2027-01-20T05:17:00Z")
        self.assertEqual(self.section_ids(page, "open-now"), ["intern", "anytime"])
        self.assertEqual(self.section_ids(page, "coming-up"), ["summer"])
        self.assertEqual(self.section_ids(page, "later"), ["october"])
        self.assertEqual(self.section_ids(page, "funding"), ["grants"])
        self.assertEqual(self.section_ids(page, "closed"), ["gone"])
        self.assertIn('<h2 id="later">Later in 2027 <a class="anchor"', page)
        # Empty sections stay in the page for programs.js but start hidden.
        _, page = self.render(programs, "2027-03-20T05:17:00Z")
        self.assertIn('<section class="programs-section" data-section="soon" aria-labelledby="coming-up" hidden>', page)

    def test_every_id_on_the_page_is_unique(self):
        _, page = self.render(fixture_programs(), "2027-01-20T05:17:00Z")
        ids = re.findall(r'\sid="([^"]+)"', page)
        self.assertTrue(ids)
        self.assertEqual(sorted(ids), sorted(set(ids)))

    def test_a_worldwide_card_that_leaves_places_out_asks_you_to_check_your_country(self):
        # The filter only knows a few places, so the card can't call it worldwide; who names them all.
        who = "Anyone 18 or older, except in Nepal and India for now."
        _, page = self.render([program(not_open_in=["Nepal", "India"], who=who)], "2027-03-23T05:17:00Z")
        card = self.card(page, "gsoc")
        self.assertIn("Remote, check eligibility for your country</p>", card)
        self.assertIn(f"<dt>Who can apply</dt><dd>{who}</dd>", card)

    def test_where_the_dates_come_from_is_left_out_when_it_is_the_official_site(self):
        _, page = self.render([program(source="https://summerofcode.withgoogle.com/")], "2027-03-23T05:17:00Z")
        card = self.card(page, "gsoc")
        self.assertIn(
            '<p class="program-links"><a href="https://summerofcode.withgoogle.com/">Official site</a> · ', card
        )
        self.assertNotIn("Where these dates come from", card)

    def test_an_opens_date_is_open_until_the_next_date_starts(self):
        entry = program(dates=OPENS_DATES)
        radar.fill_open_ends(entry)
        _, page = self.render([entry], "2027-01-20T05:17:00Z")
        self.assertEqual(self.section_ids(page, "open-now"), ["gsoc"])
        card = self.card(page, "gsoc")
        self.assertIn('<li class="good">Spring applications open now</li>', card)
        self.assertIn(
            '<li class="program-date" data-label="Spring applications open">'
            '<span class="date-label">Spring applications open</span>',
            card,
        )
        self.assertIn('<span class="date-countdown good">Open now</span>', card)
        self.assertNotIn("Passed", card)

    def test_a_card_has_what_it_pays_who_can_apply_dates_and_sources(self):
        _, page = self.render([program()], "2027-03-23T05:17:00Z")
        card = self.card(page, "gsoc")
        self.assertIn('<a href="https://summerofcode.withgoogle.com/">Google Summer of Code 2027</a>', card)
        self.assertIn("Google · Mentorship · Paid · Remote, worldwide</p>", card)
        self.assertIn(
            '<ul class="signals program-next"><li class="warn">Contributor applications close in 7 days</li>', card
        )
        self.assertIn("<dt>Who can apply</dt><dd>Students and people new to open source, 18 or older.</dd>", card)
        self.assertIn("<dt>Pay</dt><dd>USD 750 to 6,600, by project size and country.</dd>", card)
        self.assertIn('<time datetime="2027-03-15">15</time> to <time datetime="2027-03-30">30 Mar 2027</time>', card)
        self.assertIn('<span class="date-countdown warn">Closes in 7 days</span>', card)
        self.assertIn(
            '<a href="https://developers.google.com/open-source/gsoc/timeline">Where these dates come from</a>', card
        )
        self.assertIn('<a href="../beginner/gsoc/">Prepare on Radar: beginner issues in past GSoC orgs</a>', card)
        self.assertIn('data-paid="true" data-open-to="students" data-region="global"', card)
        self.assertIn('<p class="program-stale" hidden>', card)

    def test_only_the_next_date_gets_a_tone(self):
        entry = program(
            dates=[
                {"label": "January call deadline", "type": "apply", "start": "2027-01-03", "status": "confirmed"},
                {"label": "March call deadline", "type": "apply", "start": "2027-03-03", "status": "confirmed"},
            ]
        )
        _, page = self.render([entry], "2026-12-25T13:00:00Z")
        card = self.card(page, "gsoc")
        # Two weeks or less: the amber "warn" tone, like the timeline's countdowns.
        self.assertIn('<span class="date-countdown warn">Due in 9 days</span>', card)
        self.assertIn('<span class="date-countdown">Due in 9 weeks</span>', card)

    def test_a_card_shows_what_to_do_now_and_keeps_the_other_steps_for_the_browser(self):
        _, page = self.render([program(prepare=STEPS)], "2027-03-01T05:17:00Z")
        card = self.card(page, "gsoc")
        self.assertEqual(card.count('class="program-now"'), 3)
        self.assertIn(
            '<p class="program-now" data-step-start="2027-02-18" data-step-end="2027-03-14"><strong>Now:</strong> '
            'Write a proposal. <a href="https://example.org/guide">Official page</a></p>',
            card,
        )
        self.assertIn('data-step-start="2027-01-01" data-step-end="2027-02-17" hidden>', card)
        self.assertIn('data-step-start="2027-03-31" data-step-end="2027-04-29" hidden>', card)
        _, page = self.render([program()], "2027-03-01T05:17:00Z")
        self.assertNotIn("program-now", page)

    def test_words_of_a_step_can_be_a_link(self):
        step = {
            **STEPS[0],
            "text": "Use last year's list & read <the guide>.",
            "links": {"last year's list": "https://example.org/2026?a=1&b=2"},
        }
        _, page = self.render([program(prepare=[step])], "2027-01-05T05:17:00Z")
        self.assertIn(
            '<strong>Now:</strong> Use <a href="https://example.org/2026?a=1&amp;b=2">last year&#x27;s list</a> &amp; '
            'read &lt;the guide&gt;. <a href="https://example.org/guide">Official page</a></p>',
            self.card(page, "gsoc"),
        )

    def test_two_links_in_a_step_leave_each_other_alone(self):
        # The words of the second link also occur in the first one's address and in its HTML.
        step = {
            **STEPS[0],
            "text": "Read the guide, then the href & amp notes.",
            "links": {"the guide": "https://example.org/href?x=1&amp=2", "href": "https://example.org/b"},
        }
        _, page = self.render([program(prepare=[step])], "2027-01-05T05:17:00Z")
        self.assertIn(
            'Read <a href="https://example.org/href?x=1&amp;amp=2">the guide</a>, then the '
            '<a href="https://example.org/b">href</a> &amp; amp notes.',
            self.card(page, "gsoc"),
        )

    def test_a_deadline_inside_a_window_is_drawn_on_top_of_it_on_the_timeline(self):
        entry = program(
            dates=[
                {"label": "January call", "type": "apply", "start": "2027-01-03", "status": "confirmed"},
                {"label": "First", "type": "apply", "start": "2027-01-03", "end": "2027-03-03", "status": "confirmed"},
            ]
        )
        _, page = self.render([entry], "2027-01-01T05:17:00Z")
        track = page.split('<div class="gantt-track">')[1].split("</div>")[0]
        layers = {name: int(layer) for layer, name in re.findall(r'--z:(\d+)" title="([^:"]+)', track)}
        self.assertEqual(layers, {"January call": 1, "First": 0})
        # The page keeps the order of the dates, whatever is drawn on top.
        self.assertLess(track.index("January call: "), track.index("First: "))

    def test_a_long_window_listed_last_keeps_its_place_in_the_page(self):
        entry = program(
            dates=[
                {"label": "Apply", "type": "apply", "start": "2027-01-10", "end": "2027-01-20", "status": "confirmed"},
                {"label": "Work", "type": "event", "start": "2027-02-01", "end": "2027-04-30", "status": "confirmed"},
            ]
        )
        _, page = self.render([entry], "2027-01-01T05:17:00Z")
        track = page.split('<div class="gantt-track">')[1].split("</div>")[0]
        self.assertLess(track.index("Apply: "), track.index("Work: "))

    def test_rolling_programs_lead_with_apply_any_time(self):
        entry = program(
            rolling=True,
            dates=[
                {
                    "label": "Spring 2027 batch",
                    "type": "info",
                    "start": "2027-01-25",
                    "end": "2027-04-16",
                    "status": "confirmed",
                }
            ],
        )
        _, page = self.render([entry], "2026-12-25T13:00:00Z")
        self.assertIn('<ul class="signals program-next"><li class="good">You can apply any time</li>', page)
        self.assertIn('<span class="date-countdown">Starts in 31 days</span>', page)

    def test_expected_dates_are_marked_and_explained(self):
        entry = program(
            dates=[
                {"label": "Event", "type": "event", "start": "2027-10-01", "end": "2027-10-31", "status": "expected"}
            ],
            dates_note="Not announced yet; this follows the 2026 dates (Oct 1 to 31).",
        )
        _, page = self.render([entry])
        card = self.card(page, "gsoc")
        self.assertIn('<span class="date-expected">expected</span>', card)
        self.assertIn('<p class="program-note">Not announced yet; this follows the 2026 dates (Oct 1 to 31).</p>', card)

    def test_old_checks_ask_for_a_re_check_with_a_prefilled_issue(self):
        _, page = self.render([program(checked="2026-08-01")], "2026-12-25T13:00:00Z")
        card = self.card(page, "gsoc")
        self.assertIn('<p class="program-stale">These dates may be out of date. ', card)
        self.assertIn("issues/new?title=Re-check+Google+Summer+of+Code+2027+dates", card)

    def test_page_follows_the_site_conventions(self):
        _, page = self.render(fixture_programs())
        self.assertRegex(page, r"<title>[^<]+ \| Open Source Radar</title>")
        self.assertIn(f'<link rel="canonical" href="{radar.SITE_URL}programs/">', page)
        self.assertIn('<html lang="en" data-i18n-fragments>', page)
        self.assertNotIn("fonts.googleapis.com", page)  # fonts are self-hosted
        self.assertIn('<script src="../assets/programs.js" defer></script>', page)
        # The release notes link, star and way back now come from the shared chrome (scripts/chrome.py).
        self.assertIn("<!-- chrome:header section=programs --><!-- /chrome:header -->", page)
        self.assertIn("<!-- chrome:next kind=programs --><!-- /chrome:next -->", page)
        self.assertIn('<a href="../">Open Source Radar</a> <span aria-hidden="true">›</span>', page)
        # It says when the program dates were checked (the oldest check), not when issue data was refreshed,
        # so there is no "Updated ... (4 hours ago)" stamp or age hint.
        checked = 'Every program was checked on its official site on or after <time datetime="2026-06-01">'
        self.assertIn(checked + "1 Jun 2026</time>.", page)
        self.assertNotIn('id="age-hint"', page)
        self.assertNotIn("Updated", page)
        self.assertIn('"dateModified":"2026-12-25"', page)
        # Filter changes are read out from a live region that is always there.
        self.assertIn(
            '<p class="visually-hidden" id="programs-status" aria-live="polite" aria-atomic="true"></p>', page
        )
        self.assertIn('<p class="programs-count" id="programs-count" hidden>', page)

    def test_filters_and_calendar_links(self):
        _, page = self.render(fixture_programs())
        self.assertIn('<form class="programs-filters" id="programs-filters" aria-label="Filter programs" hidden>', page)
        for name in ("paid", "students", "everyone", "underrepresented"):
            self.assertIn(f'<input type="checkbox" name="{name}" value="1">', page)
        # Regions come from the data, worldwide programs show under every region.
        self.assertIn('<option value="china">China</option>', page)
        self.assertIn('<option value="india">India</option>', page)
        webcal = "webcal://" + radar.SITE_URL.removeprefix("https://") + "feeds/programs.ics"
        self.assertIn(f'<a href="{webcal}">', page)
        google = "https://calendar.google.com/calendar/r?" + urllib.parse.urlencode({"cid": webcal})
        self.assertIn(html.escape(google, quote=True), page)

    def test_page_data_is_inline_json_the_script_can_read(self):
        entry = program(summary="Uses </script> in text")
        _, page = self.render([entry])
        raw = re.search(r'<script type="application/json" id="programs-data">(.*?)</script>', page).group(1)
        data = json.loads(raw)
        self.assertEqual(data[0]["id"], "gsoc")
        self.assertEqual(data[0]["dates"], entry["dates"])
        self.assertNotIn("summary", data[0])


class ProgramsCalendarTests(unittest.TestCase):
    def render(self, programs):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            text = radar.render_programs_calendar(programs, "2026-12-25T13:00:00Z")
            raw = (Path(tmp) / "site" / "feeds" / "programs.ics").read_bytes()
        self.assertEqual(raw.decode("utf-8"), text)
        return text

    @staticmethod
    def unfold(text):
        return text.replace("\r\n ", "").split("\r\n")

    def events(self, text):
        lines = self.unfold(text)
        found, current = [], None
        for line in lines:
            if line == "BEGIN:VEVENT":
                current = {}
            elif line == "END:VEVENT":
                found.append(current)
                current = None
            elif current is not None:
                key, _, value = line.partition(":")
                current[key] = value
        return found

    def test_structure_crlf_and_line_length(self):
        text = self.render(fixture_programs())
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)
        lines = self.unfold(text)
        self.assertEqual(lines.count("BEGIN:VEVENT"), lines.count("END:VEVENT"))
        for event in self.events(text):
            for key in ("UID", "DTSTAMP", "DTSTART;VALUE=DATE", "DTEND;VALUE=DATE", "SUMMARY"):
                self.assertIn(key, event)

    def test_windows_get_open_and_close_days_with_exclusive_ends(self):
        events = {e["SUMMARY"]: e for e in self.events(self.render([program()]))}
        opens = events["GSoC 2027: contributor applications open"]
        closes = events["GSoC 2027: contributor applications close"]
        self.assertEqual((opens["DTSTART;VALUE=DATE"], opens["DTEND;VALUE=DATE"]), ("20270315", "20270316"))
        self.assertEqual((closes["DTSTART;VALUE=DATE"], closes["DTEND;VALUE=DATE"]), ("20270330", "20270331"))
        self.assertEqual(closes["STATUS"], "CONFIRMED")
        self.assertEqual(closes["DTSTAMP"], "20261225T000000Z")

    def test_events_span_their_run_and_expected_dates_are_tentative(self):
        entry = program(
            id="hacktoberfest",
            name="Hacktoberfest",
            short="Hacktoberfest",
            dates=[
                {"label": "Event", "type": "event", "start": "2027-10-01", "end": "2027-10-31", "status": "expected"}
            ],
            dates_note="Not announced yet.",
        )
        (event,) = self.events(self.render([entry]))
        self.assertEqual(event["SUMMARY"], "Hacktoberfest 2027 (expected date)")
        self.assertEqual((event["DTSTART;VALUE=DATE"], event["DTEND;VALUE=DATE"]), ("20271001", "20271101"))
        self.assertEqual(event["STATUS"], "TENTATIVE")

    def test_uids_are_stable_and_unique(self):
        first = [e["UID"] for e in self.events(self.render(fixture_programs()))]
        second = [e["UID"] for e in self.events(self.render(fixture_programs()))]
        self.assertEqual(first, second)
        self.assertEqual(len(first), len(set(first)))
        self.assertIn("summer-contributor-applications-2027-close@programs.open-source-radar", first)

    def test_text_is_escaped_and_long_lines_fold_without_splitting_characters(self):
        self.assertEqual(radar.ics_escape("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne")
        line = "SUMMARY:" + "स्टाइपेंड " * 20
        folded = radar.ics_fold(line)
        for part in folded.split("\r\n"):
            self.assertLessEqual(len(part.encode("utf-8")), 75)
            part.encode("utf-8").decode("utf-8")
        self.assertEqual(folded.replace("\r\n ", ""), line)
        self.assertEqual(radar.ics_fold("short"), "short")

    def test_titles_keep_capitals_on_months_acronyms_and_the_programs_name(self):
        entry = program(
            id="outreachy",
            name="Outreachy",
            short=None,
            edition=None,
            dates=[
                {"label": "January call deadline", "type": "apply", "start": "2027-01-03", "status": "confirmed"},
                {
                    "label": "Outreachy contribution period",
                    "type": "info",
                    "start": "2027-03-01",
                    "status": "confirmed",
                },
                {"label": "LFX term 1", "type": "info", "start": "2027-03-02", "status": "confirmed"},
                {"label": "Initial applications", "type": "apply", "start": "2027-01-15", "status": "confirmed"},
            ],
        )
        entry.pop("short")
        entry.pop("edition")
        summaries = sorted(e["SUMMARY"] for e in self.events(self.render([entry])))
        self.assertEqual(
            summaries,
            [
                "Outreachy: January call deadline",
                "Outreachy: LFX term 1",
                "Outreachy: Outreachy contribution period",
                "Outreachy: initial applications",
            ],
        )

    def test_preparation_steps_are_not_calendar_events(self):
        self.assertEqual(self.render([program(prepare=STEPS)]), self.render([program()]))

    def test_coding_periods_are_left_out(self):
        summaries = [e["SUMMARY"] for e in self.events(self.render(fixture_programs()))]
        self.assertNotIn("Summer Code: coding period starts", summaries)
        self.assertIn("Summer Code: accepted organizations announced", summaries)


class ProgramsRenderTests(unittest.TestCase):
    def test_render_programs_writes_page_calendar_and_site_data_from_the_real_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "programs.json").write_text(
                (ROOT / "data" / "programs.json").read_text(encoding="utf-8"), encoding="utf-8"
            )
            with patch.object(radar, "ROOT", root):
                self.assertTrue(radar.render_programs("2026-12-25T13:00:00Z"))
            page = (root / "site" / "programs" / "index.html").read_text(encoding="utf-8")
            ics = (root / "site" / "feeds" / "programs.ics").read_bytes().decode("utf-8")
            data = json.loads((root / "site" / "data" / "programs.json").read_text(encoding="utf-8"))
        self.assertIn('id="gsoc"', page)
        self.assertIn("GSoC 2027: contributor applications close", ics.replace("\r\n ", ""))
        self.assertTrue(any(entry["id"] == "gsoc" for entry in data))

    def test_without_a_data_file_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            self.assertFalse(radar.render_programs("2026-12-25T13:00:00Z"))
            self.assertFalse((Path(tmp) / "site" / "programs").exists())

    def test_sitemap_llms_hub_and_gsoc_page_link_to_programs(self):
        issue = {"repo": "apache/x", "level": "beginner", "created": "2026-12-20", "title": "T", "url": "https://x/1"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap([], "2026-12-25T13:00:00Z", programs=True)
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-25T13:00:00Z"), programs=True)
            count = radar.render_gsoc_page(["apache"], [issue], "2026-12-25T13:00:00Z", programs=True)
            radar.render_beginner_hub({}, {}, {}, [issue], "2026-12-25T13:00:00Z", gsoc_count=count, programs=True)
            site = Path(tmp) / "site"
            sitemap = (site / "sitemap.xml").read_text(encoding="utf-8")
            llms = (site / "llms.txt").read_text(encoding="utf-8")
            gsoc = (site / "beginner" / "gsoc" / "index.html").read_text(encoding="utf-8")
            hub = (site / "beginner" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f"<loc>{radar.SITE_URL}programs/</loc>", sitemap)
        self.assertIn(f"- [Programs and deadlines]({radar.SITE_URL}programs/): ", llms)
        self.assertIn("feeds/programs.ics", llms)
        self.assertIn('<a href="../../programs/#gsoc">GSoC dates and deadlines</a> · ', gsoc)
        self.assertIn('<a href="../programs/">Programs and deadlines</a></p>', hub)

    def test_without_programs_nothing_links_there(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap([], "2026-12-25T13:00:00Z")
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], "2026-12-25T13:00:00Z"))
            site = Path(tmp) / "site"
            self.assertNotIn("programs", (site / "sitemap.xml").read_text(encoding="utf-8"))
            self.assertNotIn("programs", (site / "llms.txt").read_text(encoding="utf-8"))


class CheckProgramsTests(unittest.TestCase):
    def test_lists_stale_and_passed_entries_as_issue_titles(self):
        import check_programs

        programs = [
            program(id="fresh"),
            program(id="old", name="Old Program", edition="2026", checked="2026-06-01"),
            program(
                id="done",
                name="Done Program",
                short="Done",
                dates=[
                    {
                        "label": "Applications",
                        "type": "apply",
                        "start": "2026-03-01",
                        "end": "2026-03-10",
                        "status": "confirmed",
                    }
                ],
            ),
        ]
        found = check_programs.find_problems(programs, DAY("2026-12-25"))
        self.assertEqual([item["id"] for item in found], ["done", "old"])
        self.assertEqual(found[1]["title"], "Re-check Old Program 2026 dates")
        self.assertIn("checked 207 days ago", found[1]["why"])
        self.assertIn("every date has passed", found[0]["why"])

    def test_an_expected_date_that_is_close_or_running_needs_a_look(self):
        import check_programs

        window = {"label": "Applications", "type": "apply", "start": "2027-02-05", "end": "2027-02-12"}
        note = "These follow last year."
        entry = program(dates=[{**window, "status": "expected"}], dates_note=note, checked="2026-12-25")

        def why(today, **overrides):
            found = check_programs.find_problems([{**entry, **overrides}], DAY(today))
            return found[0]["why"] if found else None

        self.assertIsNone(why("2027-01-21"))
        wanted = "still marked expected, and close: Applications (5 to 12 Feb 2027)"
        for today in ("2027-01-22", "2027-02-05", "2027-02-12"):
            self.assertEqual(why(today), wanted, today)
        # Somebody read the page this week and it still says nothing: ask again once that is a week old.
        self.assertIsNone(why("2027-01-29", checked="2027-01-22"))
        self.assertEqual(why("2027-01-30", checked="2027-01-22"), wanted)
        # A confirmed date needs nothing.
        self.assertIsNone(why("2027-02-01", dates=[{**window, "status": "confirmed"}]))
        # The day applications open, with no closing day, stays open until the program's next date.
        opens = [
            {"label": "Spring applications open", "type": "opens", "start": "2027-01-11", "status": "expected"},
            {"label": "Spring session", "type": "info", "start": "2027-03-15", "status": "confirmed"},
        ]
        kernel = program(dates=opens, dates_note=note)
        radar.fill_open_ends(kernel)
        self.assertIn(
            "Spring applications open (11 Jan 2027)",
            check_programs.find_problems([kernel], DAY("2027-02-20"))[0]["why"],
        )


if __name__ == "__main__":
    unittest.main()
