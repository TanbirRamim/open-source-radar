"""Checks on the verified data the hub pages are built from (data/events.json, resources, stories, community).

These files are researched by hand and checked against their sources. The tests keep the promises the
pages make: every entry links its source and says when it was checked, events say whether their dates
are confirmed or expected, and story quotes stay short and attributed.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load(name: str):
    return json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))


def is_day(value: object) -> bool:
    if not isinstance(value, str) or not DAY.match(value):
        return False
    dt.date.fromisoformat(value)
    return True


class EventsDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.events = load("events")

    def test_every_event_links_its_source_and_says_when_it_was_checked(self) -> None:
        self.assertGreater(len(self.events), 0)
        for event in self.events:
            with self.subTest(event=event.get("id")):
                self.assertTrue(event["name"].strip())
                self.assertTrue(event["url"].startswith("https://"))
                self.assertTrue(is_day(event["checked"]))

    def test_ids_are_unique(self) -> None:
        ids = [event["id"] for event in self.events]
        self.assertEqual(len(ids), len(set(ids)))

    def test_status_is_confirmed_or_expected_and_expected_dates_say_why(self) -> None:
        for event in self.events:
            with self.subTest(event=event["id"]):
                self.assertIn(event["status"], {"confirmed", "expected"})
                self.assertIn(event["kind"], {"conference", "sprint", "hackathon", "online-session", "month-long"})
                if event["status"] == "expected" and event.get("start"):
                    self.assertTrue(event.get("expected_basis", "").strip(), "expected dates need their basis")

    def test_dates_are_real_days_in_order(self) -> None:
        for event in self.events:
            with self.subTest(event=event["id"]):
                start, end = event.get("start"), event.get("end")
                if start:
                    self.assertTrue(is_day(start))
                if end:
                    self.assertTrue(is_day(end))
                    self.assertTrue(start and start <= end)
                if not start and not (event.get("month") or event.get("recurrence")):
                    # No date yet: only allowed for an expected event that says what the guess rests on.
                    self.assertEqual(event["status"], "expected")
                    self.assertTrue(event.get("expected_basis", "").strip())

    def test_copy_has_no_em_dash(self) -> None:
        for event in self.events:
            for key in ("name", "beginner_reason", "contributor_angle", "note"):
                self.assertNotIn("—", event.get(key) or "", f"{event['id']} {key}")


class ResourcesDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = load("resources")

    def test_count_and_categories_match_the_entries(self) -> None:
        resources = self.data["resources"]
        self.assertEqual(self.data["count"], len(resources))
        categories = {category["id"]: category["count"] for category in self.data["categories"]}
        for category, count in categories.items():
            self.assertEqual(count, sum(1 for item in resources if item["category"] == category), category)
        self.assertEqual({item["category"] for item in resources} - set(categories), set())

    def test_every_resource_links_its_source_and_was_checked(self) -> None:
        kinds = set(self.data["fields"]["kind"])
        levels = set(self.data["fields"]["level"])
        urls = set()
        for item in self.data["resources"]:
            with self.subTest(resource=item["title"]):
                # A few old homes of classic texts (catb.org) have no https; anything else must use it.
                self.assertTrue(item["url"].startswith(("https://", "http://www.catb.org/")), item["url"])
                self.assertNotIn(item["url"], urls, "listed twice")
                urls.add(item["url"])
                self.assertTrue(is_day(item["last_checked"]))
                self.assertIn(item["kind"], kinds)
                self.assertIn(item["level"], levels)
                self.assertTrue(item["why"].strip())
                self.assertNotIn("—", item["why"])


class StoriesDataTest(unittest.TestCase):
    def setUp(self) -> None:
        self.data = load("stories")

    def test_count_matches_and_every_story_links_the_original(self) -> None:
        stories = self.data["stories"]
        self.assertEqual(self.data["count"], len(stories))
        for story in stories:
            with self.subTest(story=story["id"]):
                self.assertTrue(story["story_url"].startswith("https://"))
                self.assertTrue(story["source"].strip())
                self.assertTrue(story["summary"].strip())
                self.assertNotIn("—", story["summary"])

    def test_quotes_are_under_15_words_and_attributed(self) -> None:
        for story in self.data["stories"]:
            quote = story.get("quote")
            if not quote:
                continue
            with self.subTest(story=story["id"]):
                self.assertLess(len(quote.split()), 15)
                self.assertTrue(story.get("quote_attribution", "").strip())

    def test_summaries_are_ours_not_the_quote(self) -> None:
        for story in self.data["stories"]:
            if story.get("quote"):
                self.assertNotIn(story["quote"], story["summary"], story["id"])


class CommunityDataTest(unittest.TestCase):
    def test_contributors_come_from_the_github_list_with_a_check_date(self) -> None:
        data = load("community")
        self.assertTrue(data["source"].startswith("https://api.github.com/repos/"))
        self.assertTrue(is_day(data["checked"]))
        logins = [person["login"] for person in data["contributors"]]
        self.assertEqual(len(logins), len(set(logins)))
        for person in data["contributors"]:
            self.assertGreater(person["contributions"], 0, person["login"])
            self.assertTrue(person["avatar"].startswith("https://avatars.githubusercontent.com/"), person["login"])


if __name__ == "__main__":
    unittest.main()
