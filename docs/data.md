# Using the data

Everything behind the website is published as one JSON file that anyone can use in their own tools, bots, newsletters or dashboards:

```text
https://radar.tanbirramim.com/data/issues.json
```

It is refreshed twice a day. The same data, without the website extras, is committed at [`data/issues.json`](../data/issues.json). Please cache it rather than downloading it on every request, and link back to this project when you publish something built on it.

The site used to live at `tanbirramim.github.io/open-source-radar`. Old links redirect here with a 301, but `curl` without `-L` doesn't follow redirects, so point scripts at the new address.

## Shape

```jsonc
{
  "generated_at": "2026-09-13T01:43:41+00:00",   // when the data was collected (UTC)
  "topic_titles": { "web": "Web development" },  // website file only: topic slug to title
  "repositories": {
    "owner/repo": {
      "url": "https://github.com/owner/repo",
      "description": "What the project is",
      "stars": 12345,
      "forks": 678,
      "language": "Rust",                        // primary language
      "license": "MIT",                          // SPDX id, or null
      "pushed": "2026-09-12",                    // last push date, to any branch
      "committed": "2026-09-10",                 // date of the default branch's last commit, or null
      "topics": ["cli", "terminal"],             // GitHub topics
      "buckets": ["devtools"],                   // Open Source Radar topic slugs (see scripts/config.toml)
      "contributing": "CONTRIBUTING.md",          // detected contributing guide path, or null
      "guide": "https://github.com/owner/repo/blob/HEAD/CONTRIBUTING.md", // any guide GitHub shows, or null
      "open_count": 4,                           // listed issues in this project
      "external_prs": {
        "rules": 2,                              // which counting rules produced these numbers (OUTSIDE_PR_RULES)
        "capped": false,                        // true if the search returned its 100-PR limit
        "created_in_window": 12,                  // non-team human PRs created in the configured window
        "merged_in_window": 3,                   // those PRs currently merged
        "outside_authors": 2,                    // distinct outside authors with a merged PR in the window
        "returning_authors": 1,                  // those with two or more merged PRs
        "open_in_window": 4,                     // those PRs still open
        "merge_rate": 0.25,                      // merged_in_window / created_in_window
        "median_time_to_merge_hours": 36.5
      },
      "welcome": {                               // welcomeness score, or null when there isn't enough data
        "score": 87,                             // 0-100, the sum of the parts
        "parts": {"merge_rate": 33, "merge_speed": 17, "replies": 12, "recent_commit": 15, "contributing": 10}
      },
      "policy": {
        "ai": "none",                            // none | policy | disclose | restricted (detected, may be wrong)
        "ai_file": null,                         // file the AI rule was found in
        "cla": false,                            // CLA mentioned in contribution files
        "dco": false                             // DCO / Signed-off-by mentioned
      }
    }
  },
  "issues": [
    {
      "repo": "owner/repo",
      "number": 42,
      "title": "Crash when the config file is empty",
      "url": "https://github.com/owner/repo/issues/42",
      "labels": ["bug", "good first issue"],
      "size": "medium",                         // optional: small | medium | large, inferred from labels
      "level": "beginner",                       // beginner | help-wanted
      "kind": "code",                            // docs | translation | design | accessibility | tests | code
      "created": "2026-08-01",
      "updated": "2026-09-10",
      "comments": 2,
      "maintainer_replied": true,                 // a fetched comment is from an owner, member or collaborator
      "latest_claim_at": "2026-09-07T10:00:00Z",  // most recent human claim in the fetched comments, or null
      "claim_history_complete": true,            // fetched comments cover the last 21 days
      "closed_pr": false                         // a pull request for it was closed without merging
    }
  ]
}
```

`issues[].size` is optional. It is inferred from explicit `size`, `effort`, `complexity` and `difficulty` labels, not the issue body. Examples include `size/S`, `size: L`, `effort/high`, `Effort - Low`, `low effort`, `estimate: small`, `E-medium`, `S-small`, `complexity: low`, `difficulty: hard`, `difficulty::easy`, `Difficulty level/Easy` and `[Size] XS`, ignoring case and a trailing emoji. Small/low/easy labels map to `small`, medium/intermediate labels to `medium`, and large/high/hard labels to `large`. Unknown or conflicting sizes omit the key rather than guessing. This does not change `level`: for example, `E-easy` still means beginner.

`issues[].maintainer_replied` is `true` when a fetched comment has GitHub's
`authorAssociation` of `OWNER`, `MEMBER` or `COLLABORATOR`; otherwise it is `false`.
The query fetches only the latest two comments on each issue (`comments(last: 2)`),
so an older maintainer reply can be missed. A `false`
value does not mean a maintainer has never replied, and a `true` value does not
guarantee a future response. Older datasets can omit the field. The site shows a
**Maintainer replied** hint only when the value is `true`.

`issues[].latest_claim_at` is the UTC timestamp of the latest claim found in those
two comments, or `null` if none was detected. It uses the same claim phrases, quoted-text
handling and bot filter as the main list. The main list still lets a later human reply
clear a claim; the start picks skip any detected claim in the previous 21 days.

`issues[].claim_history_complete` says whether the fetched comments cover the whole
21-day window at collection time: all comments were fetched, or the oldest fetched
comment predates the window. If false, an unseen claim could still be recent, so the
start picks leave the issue out without removing it from the main list. This avoids
additional API requests. Older datasets can omit both fields; only their comment-free
issues are eligible for start picks until the next refresh. The start picks show at
most one issue per repository owner.

`repositories[repo].contributing` is the first detected, nonempty contributing
guide in the configured lookup order: `CONTRIBUTING.md`,
`.github/CONTRIBUTING.md`, `docs/CONTRIBUTING.md`, then `CONTRIBUTING.rst`.
It is `null` if no guide was detected; older datasets can omit the field.
The site links to the detected path on GitHub and offers a **Has a contributing
guide** filter. The policy-file cache may be stale, and detecting a guide does
not guarantee that its advice is current or helpful.

`repositories[repo].guide` is the URL of the contributing guide GitHub would show for the project,
or `null`. It finds more than `contributing`: a file named `CONTRIBUTING` in any case and with any
extension (`contributing.md`, `CONTRIBUTING.adoc`, ...) in the root, `.github` or `docs` folder, and
otherwise the owner's default guide in its public `.github` repository. The welcomeness score uses it.
Policy-cache entries from before this field are scanned again on the next refresh.

`repositories[repo].committed` is the date of the last commit on the default branch, or `null`
for an empty repository. Unlike `pushed`, a push to another branch (a bot's update branch, say)
doesn't change it.

`repositories[repo].external_prs` is a recent non-maintainer contribution signal. The pipeline
runs one GitHub PR search per displayed repository for PRs created in the configured window,
ordered by recent updates. It includes GitHub users who are not an `OWNER`, `MEMBER`, or
`COLLABORATOR`, and excludes bots. It also leaves out service accounts that GitHub lists as users (`weblate`, logins ending in `bot`) and anyone who merged one of their own PRs in the sample: only people with write access can, and GitHub reports a maintainer with a private org membership as a plain contributor. `merged_in_window` counts PRs created in the window that have
since merged; it does not include PRs created earlier and merged during this window. `merge_rate` is the share of those PRs
that are currently merged. `median_time_to_merge_hours` is the median time between
opening and merging them. `outside_authors` counts distinct outside authors with a merged PR in the window,
and `returning_authors` counts those with at least two merged PRs. Only the two counts are stored, never logins.
Results are bounded to the first 100 search results per repository, so
counts and rates are recent-sample signals rather than full-window totals when `capped` is true.
The flag is set when the search returns 100 PRs, before filtering out team members and bots.
`external_prs` is `null` when the search for that repository failed in the last run. `rules` says
which counting rules produced the numbers: 2 leaves out bots and people who merge their own PRs. Data
without it was counted under older rules.

`repositories[repo].welcome` is the welcomeness score, computed by `welcomeness()` in
[`scripts/radar.py`](../scripts/radar.py) from the fields above. Each part is whole points out of the
weights in `WELCOME_WEIGHTS`: merge rate (40), merge speed (20, full at a median of 3 days or less, none at
30 days or more, multiplied by the merge rate), the share of the project's listed issues with
`maintainer_replied` (15), a commit on the default branch (`committed`) in the last 30 days (15) and a
contributing guide (`guide`, 10). It is `null` when `external_prs` is missing or capped, has fewer than 10
PRs in the window, was counted under older `rules`, or has none merged: a project that merges no outside
PRs isn't welcoming, whatever else it does. Otherwise no score means not enough data, never a low score.
CLA, DCO and AI rules don't change it. The site recomputes it at deploy, so older datasets without the
field get one too, except for numbers counted under older `rules`, which wait for the next refresh.

## Extra fields in the website copy

The copy published for the website (`site/data/issues.json`, built as `site_payload` in [`scripts/radar.py`](../scripts/radar.py)) adds a few top-level fields on top of `generated_at`, `repositories`, and `issues`:

- `radar_stars`: integer star count of the `TanbirRamim/open-source-radar` repository (fetched by `fetch_radar_stars`); omitted when the GitHub API request fails (also included in `data/issues.json` when available).
- `language_slugs`: object mapping each tracked language name to its page and feed slug (for example `"Python": "python"`) for languages that have beginner issues in the current run; absent from `data/issues.json`, and empty if no language has a feed.
- `quickstart_slugs`: object mapping tracked language names to their quickstart guide slug (only for languages with a guide under `languages/`); absent from `data/issues.json`. The slug is the guide's file name, which can differ from the language slug: HTML and CSS both point to `html-css` (see `QUICKSTART_ALIASES`).
- `topic_feed_slugs`: sorted list of topic slugs that have a generated RSS feed in the current run; absent from `data/issues.json`, and empty if no topic has beginner issues.
- `topic_titles`: object mapping every configured topic slug to its display title from [`scripts/config.toml`](../scripts/config.toml) (for example `"web": "Web development"`); absent from `data/issues.json`.
- `welcome_weights`: the most points each welcomeness part can earn (`WELCOME_WEIGHTS`), so the site can show "17/20"; absent from `data/issues.json`.
- `headline`: the figures Radar quotes everywhere, from `headline_numbers` in [`scripts/radar.py`](../scripts/radar.py): `beginner` (free beginner issues), `beginner_projects` (projects with at least one), `issues` (every listed issue, help wanted included), `projects` (projects with at least one listed issue) and `checked` (the scan time). The headline counts in the README, on the website, in `llms.txt`, the feeds and link previews all come from here; absent from `data/issues.json`.

If you only need to know which projects are listed, [`site/data/listed.json`](https://radar.tanbirramim.com/data/listed.json) has just the names, plus the page slug of every language and topic that has at least one listed issue: `{"generated_at": "...", "repos": ["owner/name", ...], "pages": ["owner/name", ...], "languages": {"cpp": "C++", ...}, "topics": {"web": "Web development", ...}}`. `repos` is sorted and holds the same projects as `repositories`. `pages` is the sorted list of projects that have a page of their own in this run, each as its folder under `/p/`: lowercase, with a `~` before a repository name that starts with a dot (so `https://radar.tanbirramim.com/p/<folder>/` exists for every entry). The file is about 1.5% of the size of `issues.json`. The contributor page uses it for its "On Radar" chips, which go to the project's page when there is one and to its issues on Radar otherwise, and the 404 page uses it to send a gone `/beginner/<slug>/` link to the matching `/issues/` filter.

The [session page](https://radar.tanbirramim.com/session/) reads [`site/data/session.json`](https://radar.tanbirramim.com/data/session.json): every beginner issue and its project, in the shape of `issues.json`, cut down to the fields the deal reads. An issue keeps `repo`, `number`, `title`, `level`, `comments`, `created`, `maintainer_replied` and `closed_pr`, and of its labels only the ones that mark documentation work. A project keeps `language`, `contributing`, `policy.ai` and four fields of `external_prs` (`capped`, `merged_in_window`, `created_in_window`, `median_time_to_merge_hours`). The file is about a fifth of the size of `issues.json`. It follows what the page reads (`session_payload` in [`scripts/radar.py`](../scripts/radar.py)), so build on `issues.json` if you need more than that.

The render also draws the Radar scope, one dot per free beginner issue, as [`scope.svg`](https://radar.tanbirramim.com/scope.svg) and [`scope-dark.svg`](https://radar.tanbirramim.com/scope-dark.svg) (1200×630, committed in `site/` with each data refresh). Rings are the issue's age (7 days, 30 days, 90 days, a year, older), slices are the ten languages with the most free beginner issues plus one for the rest, and larger green dots have a maintainer reply. A dot's place comes from a hash of the issue URL and its age, so the same data always draws the same picture. Between refreshes a dot moves outward as its issue ages, and a little sideways when its slice grows or shrinks. You can embed either file:

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://radar.tanbirramim.com/scope-dark.svg">
  <img src="https://radar.tanbirramim.com/scope.svg" width="600" alt="Free beginner issues on Open Source Radar">
</picture>
```

The deploy also writes [`welcoming/projects.json`](https://radar.tanbirramim.com/welcoming/projects.json): one entry per listed project, keyed by lowercase `owner/name`, with its score and parts, why it has no score (`reason`: `few`, `capped`, `none_merged`, `pending` or `no_data`), its rank in its language (`rank` of `ranked`), the outside PR numbers behind it (`prs`, `merged`, `hours`, `capped`; empty while `pending`), its open `beginner` and `help_wanted` counts and its rules. The `/welcoming/` and `/badge/` pages read it.

Each listed project also gets a README badge at `badges/<owner>/<name>.svg` (lowercase; a name that starts with a dot gets a `~` in front, since Pages leaves out dot files) showing its score, or "listed" when it has none. `data/badges.json` remembers every project that ever had one, so a project that leaves the list, or is renamed, keeps a badge that says "not listed now" instead of a broken image. Projects that ask to be left out lose theirs.

## Example: five newest beginner issues in Go

```bash
curl -s https://radar.tanbirramim.com/data/issues.json \
  | jq -r '.repositories as $r | [.issues[] | select(.level == "beginner" and $r[.repo].language == "Go")]
           | sort_by(.created) | reverse | .[:5][] | "\(.title)\n  \(.url)"'
```

A snapshot of this data is also published as a dataset on Hugging Face: [TanbirRamim/open-source-radar](https://huggingface.co/datasets/TanbirRamim/open-source-radar), with an `issues` table and a `repositories` table.

## Feeds

Every language and topic has an RSS feed of beginner issues, so you can follow new ones in any feed reader.

- Feed index: https://radar.tanbirramim.com/feeds/
- One language: `https://radar.tanbirramim.com/feeds/<slug>.xml`, for example [python.xml](https://radar.tanbirramim.com/feeds/python.xml). The slugs are in `language_slugs` in `issues.json` (`cpp`, `csharp`, `go`, ...).
- One topic: `https://radar.tanbirramim.com/feeds/topics/<slug>.xml`, for example [ai-ml.xml](https://radar.tanbirramim.com/feeds/topics/ai-ml.xml). The slugs are in `topic_feed_slugs`.

## Weekly digest archive

`data/digests/<date>.json` holds one week of digest picks, saved by the weekly digest (#994). The render reads every file there for `/digest/` and `feeds/digest.xml`, newest week first:

```json
{
  "date": "2026-12-21",
  "issues": [
    {"repo": "owner/name", "number": 42, "title": "...", "url": "https://github.com/owner/name/issues/42",
     "language": "Python", "labels": ["good first issue"]}
  ]
}
```

`date` is the day the digest ran (a Monday), as an ISO date. `language` and `labels` can be left out. Until the first file exists, `/digest/` is an empty page that stays out of search, the sitemap and the feeds index.

## Stalled pull requests and projects asking for maintainers

Two smaller files fill [`/adopt/`](https://radar.tanbirramim.com/adopt/). Each comes from its own scan, is committed under `data/`, and is published by the render after a field-by-field check:

- [`adopt.json`](https://radar.tanbirramim.com/data/adopt.json), written by `python scripts/radar.py adopt`
- [`maintainer-wanted.json`](https://radar.tanbirramim.com/data/maintainer-wanted.json), written by `python scripts/radar.py maintainer-wanted`

Every full refresh calls both with `--if-older-than-days 6`. A scan runs when its file is missing, unreadable or older than that. Otherwise it logs one line and stops. So each list is scanned again about once a week, whatever time GitHub starts the scheduled run. A scan that can't finish leaves its file as it was and exits with 1, and the next refresh, 12 hours later, tries again. Until a first scan has finished, both published files have `"generated_at": null` and an empty list.

```json
{
  "generated_at": "2027-01-01T13:29:09+00:00",
  "eligible_projects": 905,
  "left_out": {"no_answer": 601, "author_last": 389, "approved": 61, "unclear": 141},
  "pull_requests": [
    {"repo": "owner/name", "number": 42, "title": "...", "url": "https://github.com/owner/name/pull/42",
     "updated": "2026-03-02", "linked_issue_url": "https://github.com/owner/name/issues/40",
     "waiting": "changes_requested", "draft": false, "conflicts": true, "additions": 216, "deletions": 48,
     "same_issue": [57], "language": "Rust"}
  ]
}
```

A pull request is in `pull_requests` when all of this holds:

- its project is listed on Radar and merged at least 30% of the pull requests outside contributors opened there in the last 90 days
- it is open and its author is a person outside the team (not an owner, member or collaborator, and not a bot)
- it was opened in the last 365 days and had no activity for 60 days
- it would close at least one open issue (`linked_issue_url` is the first one)
- it has no label such as `blocked`, `on hold`, `wontfix`, `invalid`, `duplicate` or `do not merge`
- it waits for its author, and `waiting` says why:
  - `changes_requested`: a reviewer from the project asked for changes, and the author hasn't commented, reviewed or pushed since
  - `project_replied`: someone from the project commented or reviewed last
  - `label`: the project's own label says so (`S-waiting-on-author`, `needs work` and the like) and was set after the author's last act

Someone is from the project when GitHub calls them an owner, member or collaborator, or says that the author of a review can push to the repository. The second part finds maintainers whose membership is private. Bots don't count. A review by anyone else doesn't put a pull request on the list.

`left_out` counts the pull requests that pass every other rule but don't wait for their author: `no_answer` (nobody from the project has answered), `author_last` (the author acted last), `approved`, and `unclear` (an outsider had the last word, two labels disagree, or GitHub's answer was incomplete). `eligible_projects` is the number of projects that pass the first rule. A scan that finds fewer than 60% of the last one's keeps the old file, because the issue refresh before it probably lost its merge rates to the API limit; `--force` writes it anyway. The old file also stays when fewer than 90% of the projects could be searched, when GitHub answers in full about fewer than 90% of the pull requests, or when the searches find nothing at all.

`updated` is the day of its last activity. `draft`, `conflicts` (it can't be merged as it is), `additions` and `deletions` are what GitHub said when the scan ran. The last three are `null` if it didn't say. `same_issue` has the numbers of other open pull requests in the project that would close one of the same issues, as far as the scan saw them; they can be ones that are not in the list. `language` is the project's language on Radar, or `null`. Author names are never written to the file. `/adopt/` shows `changes_requested` and `label` before `project_replied`, pull requests for the same issue as one row, and up to 5 rows per project; the file has all of them.

The scan reads about 900 projects in batches of six, then asks who acted last on each of about 1,400 pull requests, 15 at a time. That costs about 2,000 GraphQL points and takes 10 to 15 minutes, with the pauses GitHub asks for on the way. If the token has too little left after the issue refresh, it waits for the hourly limit to reset, for up to 15 minutes in one scan.

```json
{
  "generated_at": "2027-01-01T10:10:43+00:00",
  "projects": [
    {"repo": "owner/name", "stars": 9923, "language": "Shell",
     "source": {"kind": "topic", "topic": "looking-for-maintainer"}, "last_push": "2026-06-02T08:11:45Z"},
    {"repo": "owner/other", "stars": 4225, "language": "CSS",
     "source": {"kind": "issue", "label": "looking for maintainers", "title": "Looking for maintainers",
                "url": "https://github.com/owner/other/issues/336"},
     "last_push": "2026-12-11T19:02:10Z"}
  ]
}
```

`projects` holds repositories that say they want maintainers: through the topic `maintainer-wanted`, `looking-for-maintainer` or `adopt-me`, or through an open issue labeled `maintainer wanted`, `maintainers wanted`, `looking for maintainer` or `looking for maintainers`. `source` says which. A project is kept when it is not archived, has at least 100 stars and had a push or a maintainer reply in the last 365 days (`[maintainer_wanted]` in [`scripts/config.toml`](../scripts/config.toml)). It does not have to be listed on Radar. The list is sorted by stars, most first. The old file stays when GitHub couldn't finish a search or check every project.

## llms.txt

[llms.txt](https://radar.tanbirramim.com/llms.txt) is a short markdown summary of the site for AI assistants and crawlers to read and cite. It links to the main pages, the stats page and `stats.json`, the beginner pages by language and topic, and the data file above. Only beginner pages that exist in the current run are listed, so none of its links 404. It is regenerated on every refresh (twice a day) by `render_llms_txt` in [`scripts/radar.py`](../scripts/radar.py), so its issue and project counts stay up to date.

[llms-full.txt](https://radar.tanbirramim.com/llms-full.txt) is the same summary plus how the data is checked, the findings of the yearly report, the next program deadlines and the next events. Both files are built from the data on every refresh; neither has a number typed in by hand.

## Search engines

- `sitemap.xml` lists every page search engines may index. A project page with only one free beginner issue is left out and marked `noindex` (it stays linked for readers): it is thin, and it is often gone a day later. Each `lastmod` is the day that page's content last changed, not the day of the build: `scripts/indexnow.py prepare` hashes each page (without the dates, asset stamps and star counts that change on every build, and without a project page's list of neighbours) and compares it with `indexnow.json`, which the live site serves next to the sitemap. `/issues/` is hashed together with `data/issues.json`, since that file fills in its list.
- After a deploy, `scripts/indexnow.py submit` sends the changed URLs to [IndexNow](https://www.indexnow.org/) (Bing and the other engines that take part). The key is public by design and served at the site root. Both steps print what happened and never fail a workflow.
- Every page carries one schema.org JSON-LD graph: the page, the site (`#website`, with a search action to `/issues/?q=`) and its maker (`https://tanbirramim.com/#person`). The events page adds an `Event` for each confirmed, dated event (not the month-long programs such as GSoC, whose dates are an application window or a term); the stats page and the yearly report add a `Dataset`. Guide chapters name Tanbir as publisher, not author, since contributors wrote some of them. `scripts/site_structured_data.test.mjs` checks them after render.

## Python example

Standard library only. It downloads `issues.json`, looks up each issue's repository language and prints the five newest beginner issues for one language.

```python
import json
import urllib.request

DATA_URL = "https://radar.tanbirramim.com/data/issues.json"
LANGUAGE = "Python"

with urllib.request.urlopen(DATA_URL, timeout=30) as response:
    data = json.load(response)

repos = data["repositories"]
matches = [
    issue
    for issue in data["issues"]
    if issue["level"] == "beginner" and repos.get(issue["repo"], {}).get("language") == LANGUAGE
]
matches.sort(key=lambda issue: issue["created"], reverse=True)

print(f"{len(matches)} beginner {LANGUAGE} issues")
for issue in matches[:5]:
    print(f"{issue['repo']}#{issue['number']}: {issue['title']}")
    print(f"  {issue['url']}")
```
