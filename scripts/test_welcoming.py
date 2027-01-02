"""Tests for the welcomeness score, the /welcoming/ page and the per-project badges (#985, #986)."""

import datetime as dt
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import radar

TODAY = dt.date(2026, 12, 25)
GENERATED_AT = "2026-12-25T13:06:04+00:00"


def stats(created=20, merged=20, hours=24.0, capped=False, rules=radar.OUTSIDE_PR_RULES):
    return {
        "rules": rules,
        "capped": capped,
        "created_in_window": created,
        "merged_in_window": merged,
        "open_in_window": 0,
        "outside_openers": created,
        "merge_rate": round(merged / created, 4) if created else None,
        "median_time_to_merge_hours": hours if merged else None,
    }


def repo(**overrides):
    base = {
        "url": "https://github.com/owner/repo",
        "description": "A project",
        "stars": 1200,
        "language": "Python",
        "pushed": "2026-12-20",
        "committed": "2026-12-20",
        "contributing": "CONTRIBUTING.md",
        "guide": "https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md",
        "policy": {"ai": "none", "ai_file": None, "cla": False, "dco": False},
        "external_prs": stats(),
    }
    base.update(overrides)
    return base


REPLIED = [{"repo": "owner/repo", "level": "beginner", "maintainer_replied": True}]


class WelcomenessTests(unittest.TestCase):
    def score(self, project, issues=REPLIED):
        return radar.welcomeness(project, issues, TODAY)

    def test_no_stats_means_no_score(self):
        self.assertIsNone(self.score(repo(external_prs=None)))
        self.assertIsNone(self.score({k: v for k, v in repo().items() if k != "external_prs"}))

    def test_capped_search_means_no_score(self):
        self.assertIsNone(self.score(repo(external_prs=stats(created=60, merged=50, capped=True))))

    def test_under_the_pr_minimum_means_no_score(self):
        below = radar.STATS_MIN_EXTERNAL_PRS - 1
        self.assertIsNone(self.score(repo(external_prs=stats(created=below, merged=below))))
        self.assertIsNotNone(self.score(repo(external_prs=stats(created=below + 1, merged=below + 1))))

    def test_zero_merges_means_no_score(self):
        # A project that merged none of its outside PRs isn't welcoming, whatever else it does
        # (EpicGames/lore got 40 for replies, a commit and a guide on 2026-12-25 with 0 of 38 merged).
        project = repo(external_prs=stats(created=38, merged=0))
        self.assertIsNone(self.score(project))
        self.assertEqual(radar.welcome_gap(project), "none_merged")
        self.assertIsNotNone(self.score(repo(external_prs=stats(created=38, merged=1, hours=5.0))))

    def test_numbers_counted_under_older_rules_wait_for_the_next_refresh(self):
        # Data from before bots and self-merging maintainers were left out (nvim-treesitter: 45 of 54
        # "outside" PRs, all by a maintainer) must not deploy with a score.
        for old in (None, 1):
            project = repo(external_prs=stats(rules=old))
            self.assertIsNone(self.score(project))
            self.assertEqual(radar.welcome_gap(project), "pending")
        self.assertIsNone(radar.welcome_gap(repo()))

    def test_gap_reasons(self):
        self.assertEqual(radar.welcome_gap(repo(external_prs=None)), "no_data")
        self.assertEqual(radar.welcome_gap(repo(external_prs=stats(created=100, merged=80, capped=True))), "capped")
        self.assertEqual(radar.welcome_gap(repo(external_prs=stats(created=9, merged=9))), "few")

    def test_a_perfect_project_scores_100(self):
        welcome = self.score(repo(external_prs=stats(created=30, merged=30, hours=2.0)))
        self.assertEqual(welcome, {"score": 100, "parts": radar.WELCOME_WEIGHTS})

    def test_merge_speed_scale(self):
        def speed(days):
            welcome = self.score(repo(external_prs=stats(created=10, merged=10, hours=days * 24)))
            return welcome["parts"]["merge_speed"]

        self.assertEqual(speed(1), 20)
        self.assertEqual(speed(3), 20)
        self.assertEqual(speed(16.5), 10)
        self.assertEqual(speed(30), 0)
        self.assertEqual(speed(90), 0)

    def test_merge_speed_counts_only_as_much_as_prs_get_merged(self):
        # One quick merge out of 33 outside PRs (parcel-bundler/parcel on 2026-12-25) is not fast reviewing.
        welcome = self.score(repo(external_prs=stats(created=33, merged=1, hours=5.0)))
        self.assertEqual(welcome["parts"]["merge_rate"], 1)
        self.assertEqual(welcome["parts"]["merge_speed"], 1)
        half = self.score(repo(external_prs=stats(created=20, merged=10, hours=5.0)))
        self.assertEqual(half["parts"]["merge_speed"], 10)

    def test_replies_are_the_share_of_listed_issues_with_a_maintainer_reply(self):
        issues = [{"maintainer_replied": True}, {"maintainer_replied": False}, {}, {"maintainer_replied": True}]
        self.assertEqual(self.score(repo(), issues)["parts"]["replies"], 8)  # 7.5 rounds up
        self.assertEqual(self.score(repo(), [])["parts"]["replies"], 0)

    def test_recent_commit_window_is_30_days_on_the_default_branch(self):
        self.assertEqual(self.score(repo(committed="2026-11-25"))["parts"]["recent_commit"], 15)
        self.assertEqual(self.score(repo(committed="2026-11-24"))["parts"]["recent_commit"], 0)
        self.assertEqual(self.score(repo(committed=None))["parts"]["recent_commit"], 0)
        # A push to another branch (a bot's update branch on a dormant project) doesn't count.
        self.assertEqual(self.score(repo(pushed="2026-12-24", committed="2025-06-01"))["parts"]["recent_commit"], 0)

    def test_contributing_guide(self):
        self.assertEqual(self.score(repo(contributing=None, guide=None))["parts"]["contributing"], 0)
        self.assertEqual(self.score(repo(contributing=".github/CONTRIBUTING.md"))["parts"]["contributing"], 10)
        # Found by folder listing or as the owner's default guide: contributing.md, CONTRIBUTING.adoc, ...
        lowercase = repo(contributing=None, guide="https://github.com/owner/repo/blob/HEAD/docs/contributing.rst")
        self.assertEqual(self.score(lowercase)["parts"]["contributing"], 10)

    def test_rules_never_change_the_score(self):
        strict = repo(policy={"ai": "restricted", "ai_file": "AI_POLICY.md", "cla": True, "dco": True})
        self.assertEqual(self.score(strict), self.score(repo()))

    def test_score_is_the_sum_of_whole_point_parts(self):
        welcome = self.score(repo(external_prs=stats(created=24, merged=20, hours=97.0)))
        self.assertTrue(all(isinstance(points, int) for points in welcome["parts"].values()))
        self.assertEqual(welcome["score"], sum(welcome["parts"].values()))
        self.assertEqual(list(welcome["parts"]), list(radar.WELCOME_WEIGHTS))

    def test_add_welcome_scores_uses_each_projects_own_issues(self):
        repositories = {"a/one": repo(), "b/two": repo(external_prs=None)}
        issues = [
            {"repo": "a/one", "maintainer_replied": True},
            {"repo": "a/one", "maintainer_replied": False},
            {"repo": "b/two", "maintainer_replied": True},
        ]
        radar.add_welcome_scores(repositories, issues, GENERATED_AT)
        self.assertEqual(repositories["a/one"]["welcome"]["parts"]["replies"], 8)
        self.assertIsNone(repositories["b/two"]["welcome"])

    def test_readme_and_faq_describe_the_same_weights(self):
        root = Path(__file__).resolve().parent.parent
        readme = (root / "README.md").read_text(encoding="utf-8")
        section = readme.split("### How the welcomeness score works", 1)[1].split("\n### ", 1)[0]
        points = [int(n) for n in re.findall(r"\*\*(\d+) points:\*\*", section)]
        self.assertEqual(points, list(radar.WELCOME_WEIGHTS.values()))
        self.assertIn(f"fewer than {radar.STATS_MIN_EXTERNAL_PRS} outside pull requests", section)
        self.assertIn("multiplied by the merge rate", section)
        faq = (root / "guide" / "faq.md").read_text(encoding="utf-8")
        self.assertIn(f"fewer than {radar.STATS_MIN_EXTERNAL_PRS} outside PRs", faq)


class OutsidePrTests(unittest.TestCase):
    SINCE = dt.datetime(2026, 9, 26, tzinfo=dt.UTC)

    def pull(self, login, merged_by=None, association="CONTRIBUTOR", kind="User"):
        node = {"createdAt": "2026-12-01T10:00:00Z", "state": "OPEN", "authorAssociation": association}
        node["author"] = {"__typename": kind, "login": login}
        if merged_by:
            node.update({"state": "MERGED", "mergedAt": "2026-12-01T12:00:00Z", "mergedBy": {"login": merged_by}})
        return node

    def test_an_author_who_merged_their_own_pr_is_team(self):
        # A maintainer with a private org membership shows up as CONTRIBUTOR (nvim-treesitter, 2026-12-25).
        nodes = [self.pull("maintainer", merged_by="maintainer") for _ in range(12)]
        nodes += [self.pull("maintainer"), self.pull("newcomer", merged_by="maintainer"), self.pull("other")]
        stats = radar.external_merge_stats({"nodes": nodes}, self.SINCE)
        self.assertEqual((stats["created_in_window"], stats["merged_in_window"]), (2, 1))

    def test_service_accounts_and_bots_are_not_outside_contributors(self):
        nodes = [
            self.pull("weblate", merged_by="maintainer"),
            self.pull("LXQtBot", merged_by="maintainer"),
            self.pull("renovate", kind="Bot"),
            self.pull("member", association="MEMBER"),
            self.pull("person", merged_by="maintainer"),
        ]
        stats = radar.external_merge_stats({"nodes": nodes}, self.SINCE)
        self.assertEqual((stats["created_in_window"], stats["merged_in_window"]), (1, 1))
        self.assertTrue(radar.is_automated_login("pre-commit-ci[bot]"))
        self.assertFalse(radar.is_automated_login("sindrenm"))

    def test_older_data_without_logins_still_counts(self):
        node = {"createdAt": "2026-12-01T10:00:00Z", "mergedAt": "2026-12-02T10:00:00Z", "state": "MERGED"}
        node.update({"authorAssociation": "NONE", "author": {"__typename": "User"}})
        stats = radar.external_merge_stats({"nodes": [node]}, self.SINCE)
        self.assertEqual((stats["created_in_window"], stats["merged_in_window"]), (1, 1))


class WordsTests(unittest.TestCase):
    def test_merge_time_words(self):
        self.assertEqual(radar.merge_time_words(None), "")
        self.assertEqual(radar.merge_time_words(0.2), "in under an hour")
        self.assertEqual(radar.merge_time_words(1.4), "in about 1 hour")
        self.assertEqual(radar.merge_time_words(9.0), "in about 9 hours")
        self.assertEqual(radar.merge_time_words(23.6), "in about 1 day")
        self.assertEqual(radar.merge_time_words(105.3), "in about 4 days")

    def test_merge_time_words_round_half_up_like_javascript(self):
        # round() would give "2 hours" and "2 days" here; Math.round() in welcoming.js gives 3.
        self.assertEqual(radar.merge_time_words(2.5), "in about 3 hours")
        self.assertEqual(radar.merge_time_words(60.0), "in about 3 days")
        self.assertEqual(radar.merge_time_words(36.0), "in about 2 days")

    def test_issue_words(self):
        self.assertEqual(radar._issues_words(2, 3), "2 beginner issues, 3 help wanted")
        self.assertEqual(radar._issues_words(1, 0), "1 beginner issue")
        self.assertEqual(radar._issues_words(0, 1), "1 help wanted issue")
        self.assertEqual(radar._issues_words(0, 0), "no open issues")


class BadgeTests(unittest.TestCase):
    def test_score_badge_is_a_small_flat_accessible_svg(self):
        svg = radar.badge_svg(radar.badge_value({"score": 87, "parts": {}}))
        root = ET.fromstring(svg)
        self.assertEqual(root.get("height"), "20")
        self.assertEqual(root.get("role"), "img")
        self.assertEqual(root.get("aria-label"), "Open Source Radar welcomeness score: 87 of 100")
        self.assertEqual(root.find("{http://www.w3.org/2000/svg}title").text, root.get("aria-label"))
        self.assertIn(">welcoming 87</text>", svg)
        self.assertNotRegex(svg, r"(?i)gradient|<script|href=")
        self.assertLess(len(svg.encode()), 1024)

    def test_unscored_badge_says_listed(self):
        svg = radar.badge_svg(radar.badge_value(None))
        self.assertIn(">listed</text>", svg)
        self.assertIn('aria-label="Open Source Radar: listed"', svg)

    def test_width_fits_the_text(self):
        short = ET.fromstring(radar.badge_svg("listed"))
        long = ET.fromstring(radar.badge_svg("welcoming 100"))
        self.assertLess(int(short.get("width")), int(long.get("width")))
        rects = long.findall(".//{http://www.w3.org/2000/svg}g/{http://www.w3.org/2000/svg}rect")
        self.assertEqual(sum(int(r.get("width")) for r in rects), int(long.get("width")))

    def test_badge_page_builds_snippets_from_the_site_url(self):
        # Maintainers paste these snippets into READMEs, so they follow SITE_URL when the site moves.
        script = (Path(__file__).resolve().parent.parent / "site" / "assets" / "badge.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'const SITE = "([^"]+)";', script), [radar.SITE_URL])
        self.assertEqual(script.count("://"), 1, "badge.js should build every URL from SITE")

    def test_badge_file_is_lowercased(self):
        self.assertEqual(radar.badge_file("GyulyVGC/Sniffnet"), "badges/gyulyvgc/sniffnet.svg")

    def test_badge_file_never_starts_with_a_dot_and_rejects_bad_names(self):
        # Pages leaves out dot files, so owner/.github gets "~" in front (badgeUrl() in badge.js too).
        self.assertEqual(radar.badge_file("Owner/.github"), "badges/owner/~.github.svg")
        self.assertEqual(radar.badge_file("owner/my.dots"), "badges/owner/my.dots.svg")
        for bad in ("owner/..", "owner/.", "../etc", "owner/a/b", "owner", "own er/x", "owner/x~y"):
            self.assertIsNone(radar.badge_file(bad), bad)

    def test_render_badges_covers_listed_and_recently_listed_projects(self):
        repositories = {"Owner/Scored": repo(welcome={"score": 91, "parts": {}}), "owner/plain": repo(welcome=None)}
        known = {
            "_run": {"started": "2026-12-25T05:17:00Z"},  # not a repository; load_known() drops it
            "gone/recently": {"listed": "2026-12-20", "checked": "2026-12-24"},
            "gone/long-ago": {"listed": "2026-10-01", "checked": "2026-12-24"},
            "never/listed": {"checked": "2026-12-24"},
            "excluded/repo": {"listed": "2026-12-24"},
        }
        config = {"exclude": {"repositories": ["excluded/*"]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data" / "known_repos.json").write_text(json.dumps(known), encoding="utf-8")
            stale = Path(tmp) / "site" / "badges" / "old" / "project.svg"
            stale.parent.mkdir(parents=True)
            stale.write_text("old", encoding="utf-8")
            count = radar.render_badges(radar.badge_names(repositories, GENERATED_AT, config))
            files = sorted(p.relative_to(Path(tmp) / "site").as_posix() for p in (Path(tmp) / "site").rglob("*.svg"))
            scored = (Path(tmp) / "site" / "badges" / "owner" / "scored.svg").read_text(encoding="utf-8")
            recent = (Path(tmp) / "site" / "badges" / "gone" / "recently.svg").read_text(encoding="utf-8")
            remembered = json.loads((Path(tmp) / "data" / "badges.json").read_text(encoding="utf-8"))
        self.assertEqual(count, 3)
        self.assertEqual(files, ["badges/gone/recently.svg", "badges/owner/plain.svg", "badges/owner/scored.svg"])
        self.assertIn("welcoming 91", scored)
        self.assertIn(">not listed now</text>", recent)
        self.assertEqual(remembered, ["gone/recently", "owner/plain", "owner/scored"])

    def test_a_badge_once_served_is_never_taken_away(self):
        # A README that embeds the badge must not show a broken image when the project leaves the list
        # for good or is renamed: data/badges.json keeps every name, and the badge says "not listed now".
        config = {"exclude": {"repositories": ["left/out"]}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            (Path(tmp) / "data").mkdir()
            (Path(tmp) / "data" / "badges.json").write_text(
                json.dumps(["old/name", "back/again", "left/out"]), encoding="utf-8"
            )
            values = radar.badge_names({"Back/Again": repo(welcome={"score": 70, "parts": {}})}, "2027-06-01", config)
            radar.render_badges(values)
            remembered = json.loads((Path(tmp) / "data" / "badges.json").read_text(encoding="utf-8"))
            old = (Path(tmp) / "site" / "badges" / "old" / "name.svg").read_text(encoding="utf-8")
        self.assertEqual(values, {"back/again": "welcoming 70", "old/name": "not listed now"})
        self.assertIn(">not listed now</text>", old)
        self.assertEqual(remembered, ["back/again", "old/name"])

    def test_badge_names_tolerates_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            names = radar.badge_names({"a/b": repo(welcome=None)}, GENERATED_AT, {})
        self.assertEqual(names, {"a/b": "listed"})

    def test_generic_listed_badge_matches_the_project_badges(self):
        # Two READMEs embed assets/listed.svg, so it stays at that path and only changes with the style.
        listed = Path(__file__).resolve().parent.parent / "site" / "assets" / "listed.svg"
        self.assertEqual(listed.read_text(encoding="utf-8"), radar.badge_svg("listed"))
        self.assertIn("<title>Open Source Radar: listed</title>", radar.badge_svg("listed"))


def page_fixture():
    repositories = {
        "fast/one": repo(
            url="https://github.com/fast/one",
            description="Fast & friendly <tool>",
            external_prs=stats(created=24, merged=20, hours=40.0),
            policy={"ai": "restricted", "ai_file": "AI_POLICY.md", "cla": True, "dco": False},
        ),
        "slow/two": repo(url="https://github.com/slow/two", language="Go", external_prs=stats(created=12, hours=600.0)),
        "busy/three": repo(
            url="https://github.com/busy/three", external_prs=stats(created=100, merged=80, capped=True)
        ),
        "few/four": repo(url="https://github.com/few/four", external_prs=stats(created=3, merged=3)),
    }
    issues = [
        {"repo": "fast/one", "level": "beginner", "maintainer_replied": True},
        {"repo": "fast/one", "level": "help-wanted"},
        {"repo": "slow/two", "level": "help-wanted"},
        {"repo": "busy/three", "level": "beginner"},
        {"repo": "few/four", "level": "beginner"},
    ]
    radar.add_welcome_scores(repositories, issues, GENERATED_AT)
    return repositories, issues


class WelcomingPageTests(unittest.TestCase):
    def render(self, repositories, issues):
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            written = radar.render_welcoming_page(repositories, issues, GENERATED_AT, {"Python": "python", "Go": "go"})
            folder = Path(tmp) / "site" / "welcoming"
            page = (folder / "index.html").read_text(encoding="utf-8")
            index = json.loads((folder / "projects.json").read_text(encoding="utf-8"))
        return written, page, index

    def test_ranks_scored_projects_with_sections_per_language(self):
        repositories, issues = page_fixture()
        written, page, _ = self.render(repositories, issues)
        self.assertTrue(written)
        self.assertRegex(page, r"<title>[^<]+ \| Open Source Radar</title>")
        self.assertIn(f'<link rel="canonical" href="{radar.SITE_URL}welcoming/">', page)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', page)
        self.assertNotIn("fonts.googleapis.com", page)  # fonts are self-hosted
        self.assertIn('<script src="../assets/welcoming.js" defer></script>', page)
        # Only the two scored projects are ranked; the capped and the small one are not. The top list comes
        # first, then one section per language (most scored projects first, ties by name: Go before Python).
        self.assertEqual(re.findall(r'data-repo="([^"]+)"', page), ["fast/one", "slow/two", "slow/two", "fast/one"])
        self.assertIn('id="lang-python" data-language="Python"', page)
        self.assertIn('id="lang-go" data-language="Go"', page)
        self.assertNotIn("busy/three</a>", page)
        self.assertNotIn("few/four</a>", page)

    def test_row_shows_the_score_merge_numbers_issues_and_rules(self):
        repositories, issues = page_fixture()
        _, page, _ = self.render(repositories, issues)
        row = page.split('data-repo="fast/one"', 1)[1].split("</li>\n", 1)[0]
        score = repositories["fast/one"]["welcome"]["score"]
        self.assertIn(f'<span class="board-number">{score}</span>', row)
        self.assertIn("When merged, usually in about 2 days", row)
        self.assertIn("Merged 20 of the 24 opened in 90 days", row)
        self.assertIn('<a href="../?repo=fast%2Fone">1 beginner issue, 1 help wanted</a>', row)
        self.assertIn('href="https://github.com/fast/one/blob/HEAD/AI_POLICY.md">AI restricted</a>', row)
        self.assertIn("<li><span>CLA</span></li>", row)
        self.assertIn(f"How {score} adds up", row)
        self.assertIn("Fast &amp; friendly &lt;tool&gt;", row)
        # Rules are information only: listed, but the same project without them scores the same.
        self.assertIn(">Merge rate <span>", row)

    def test_how_it_works_matches_the_weights(self):
        repositories, issues = page_fixture()
        _, page, _ = self.render(repositories, issues)
        how = page.split('id="how"', 1)[1]
        for weight in radar.WELCOME_WEIGHTS.values():
            self.assertIn(f"<strong>{weight} points</strong>", how)
        self.assertIn(f"at least {radar.STATS_MIN_EXTERNAL_PRS} pull requests from outside contributors", how)
        self.assertIn("opened in the last 90 days that have been merged", how)
        self.assertIn("default branch got a commit", how)
        self.assertNotIn("how many", page)
        self.assertIn('id="maintainers"', page)
        self.assertIn('<a href="../badge/">Get the badge for your project</a>', page)
        self.assertIn('src="../badges/fast/one.svg"', page)

    def test_index_has_every_listed_project_with_its_reason(self):
        repositories, issues = page_fixture()
        _, _, index = self.render(repositories, issues)
        self.assertEqual(index["weights"], radar.WELCOME_WEIGHTS)
        self.assertEqual(index["min_prs"], radar.STATS_MIN_EXTERNAL_PRS)
        projects = index["projects"]
        self.assertEqual(sorted(projects), ["busy/three", "fast/one", "few/four", "slow/two"])
        self.assertEqual(projects["fast/one"]["rank"], 1)
        self.assertEqual(projects["fast/one"]["ranked"], 1)
        self.assertEqual(projects["fast/one"]["ai"], "restricted")
        self.assertTrue(projects["fast/one"]["cla"])
        self.assertEqual((projects["fast/one"]["beginner"], projects["fast/one"]["help_wanted"]), (1, 1))
        self.assertTrue(projects["busy/three"]["capped"])
        self.assertIsNone(projects["busy/three"]["score"])
        self.assertEqual(projects["few/four"]["prs"], 3)
        self.assertIsNone(projects["few/four"]["rank"])
        self.assertEqual(
            {name: project["reason"] for name, project in projects.items()},
            {"busy/three": "capped", "fast/one": None, "few/four": "few", "slow/two": None},
        )

    def test_title_counts_only_projects_that_merged_outside_prs(self):
        repositories, issues = page_fixture()
        repositories["none/five"] = repo(url="https://github.com/none/five", external_prs=stats(created=38, merged=0))
        radar.add_welcome_scores(repositories, issues, GENERATED_AT)
        written, page, index = self.render(repositories, issues)
        self.assertEqual(written, 2)
        self.assertIn("<title>Welcoming projects: 2 that merge outside PRs | Open Source Radar</title>", page)
        self.assertIn('<p class="lede">2 projects that merge pull requests from people outside the team', page)
        self.assertNotIn("none/five</a>", page)
        self.assertEqual(index["projects"]["none/five"]["reason"], "none_merged")
        self.assertEqual(index["projects"]["none/five"]["prs"], 38)

    def test_without_a_score_the_page_still_explains_and_hides_old_numbers(self):
        # Right after a deploy with data counted under older rules, nobody is ranked yet.
        repositories, issues = page_fixture()
        for project in repositories.values():
            project["external_prs"]["rules"] = 1
        radar.add_welcome_scores(repositories, issues, GENERATED_AT)
        written, page, index = self.render(repositories, issues)
        self.assertEqual(written, 0)
        self.assertIn("<title>Welcoming projects | Open Source Radar</title>", page)
        self.assertIn("No project has a score right now.", page)
        self.assertNotIn("board-list", page)
        self.assertNotIn('id="board-language"', page)
        self.assertIn('id="board-project"', page)
        self.assertIn('id="how"', page)
        self.assertIn('src="../assets/listed.svg"', page)
        fast = index["projects"]["fast/one"]
        self.assertEqual((fast["reason"], fast["score"], fast["prs"], fast["merged"]), ("pending", None, None, None))

    def test_ranking_breaks_ties_on_merged_prs_then_name(self):
        repositories = {
            "b/same": {"welcome": {"score": 80}, "external_prs": {"merged_in_window": 10}},
            "a/same": {"welcome": {"score": 80}, "external_prs": {"merged_in_window": 10}},
            "c/more": {"welcome": {"score": 80}, "external_prs": {"merged_in_window": 30}},
            "d/top": {"welcome": {"score": 95}, "external_prs": {"merged_in_window": 1}},
            "e/none": {"welcome": None},
        }
        self.assertEqual(radar.welcoming_ranking(repositories), ["d/top", "c/more", "a/same", "b/same"])

    def test_sitemap_and_llms_list_the_page_only_when_written(self):
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(radar, "ROOT", Path(tmp)):
            radar.render_sitemap([], GENERATED_AT, welcoming=True)
            with_page = [el.text for el in ET.parse(Path(tmp) / "site" / "sitemap.xml").findall("s:url/s:loc", ns)]
            radar.render_sitemap([], GENERATED_AT)
            without = [el.text for el in ET.parse(Path(tmp) / "site" / "sitemap.xml").findall("s:url/s:loc", ns)]
            radar.render_llms_txt({}, {}, radar.headline_numbers({}, [], GENERATED_AT), welcoming=True)
            llms = (Path(tmp) / "site" / "llms.txt").read_text(encoding="utf-8")
        self.assertIn(f"{radar.SITE_URL}welcoming/", with_page)
        self.assertNotIn(f"{radar.SITE_URL}welcoming/", without)
        self.assertIn(f"- [Welcoming projects]({radar.SITE_URL}welcoming/): ", llms)
        self.assertIn(f"- [projects.json]({radar.SITE_URL}welcoming/projects.json): ", llms)


class RenderWelcomingTests(unittest.TestCase):
    def test_render_scores_old_data_and_writes_page_badges_and_weights(self):
        repositories, issues = page_fixture()
        for project in repositories.values():
            project.pop("welcome")  # data committed before the score existed
        for issue in issues:
            issue.update({"title": "Fix it", "url": f"https://github.com/{issue['repo']}/issues/1"})
            issue.update({"created": "2026-12-20", "updated": "2026-12-24", "comments": 0, "labels": []})
        for project in repositories.values():
            project.update({"buckets": [], "topics": [], "open_count": 1, "forks": 1})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issues_path = root / "data" / "issues.json"
            site_data_path = root / "site" / "data" / "issues.json"
            issues_path.parent.mkdir(parents=True)
            payload = {"generated_at": GENERATED_AT, "repositories": repositories, "issues": issues}
            issues_path.write_text(json.dumps(payload), encoding="utf-8")
            config = {"issues": {"max_per_page": 10}, "languages": {"Python": "python", "Go": "go"}, "topics": {}}
            with (
                patch.object(radar, "ROOT", root),
                patch.object(radar, "ISSUES_PATH", issues_path),
                patch.object(radar, "SITE_DATA_PATH", site_data_path),
            ):
                radar.render(config)
            site = json.loads(site_data_path.read_text(encoding="utf-8"))
            self.assertEqual(site["welcome_weights"], radar.WELCOME_WEIGHTS)
            # 20 of 24 merged (33) + speed 17 (full speed x 0.83) + 1 of 2 issues replied (8) + commit 15 + guide 10
            self.assertEqual(site["repositories"]["fast/one"]["welcome"]["score"], 83)
            self.assertIsNone(site["repositories"]["busy/three"]["welcome"])
            self.assertTrue((root / "site" / "welcoming" / "index.html").exists())
            self.assertEqual(len(list((root / "site" / "badges").rglob("*.svg"))), 4)
            self.assertEqual(len(json.loads((root / "data" / "badges.json").read_text(encoding="utf-8"))), 4)
            sitemap = (root / "site" / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn(f"{radar.SITE_URL}welcoming/", sitemap)


if __name__ == "__main__":
    unittest.main()
