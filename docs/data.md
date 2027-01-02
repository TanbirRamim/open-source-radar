# Using the data

Everything behind the website is published as one JSON file that anyone can use in their own tools, bots, newsletters or dashboards:

```text
https://radar.tanbirramim.com/data/issues.json
```

It is rebuilt every time Radar has checked the listed issues against GitHub again, and `checked_at` says when that was. The data as the last full scan left it, without the website extras, is committed at [`data/issues.json`](../data/issues.json). Please cache it rather than downloading it on every request, and link back to this project when you publish something built on it.

The site used to live at `tanbirramim.github.io/open-source-radar`. Old links redirect here with a 301, but `curl` without `-L` doesn't follow redirects, so point scripts at the new address.

## Shape

```jsonc
{
  "generated_at": "2026-09-13T01:43:41+00:00",   // when the full scan that collected the data finished (UTC)
  "checked_at": "2026-09-13T04:07:12+00:00",     // website file only: when the listed issues were last checked
  "left_out": {                                  // counted at this refresh (see "What is left out" below)
    "closed_doors": {"projects": 34, "issues": 83}
  },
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
      "pr_access": "team",                       // optional: only the project's team can open pull requests (see below)
      "added": true,                             // optional: its owner added it, in added-projects.txt (see below)
      "scanned_at": "2026-09-12T13:40:02+00:00", // only when the last scan did not get to this project: its own last scan
      "external_prs": {
        "rules": 3,                              // which counting rules produced these numbers (OUTSIDE_PR_RULES)
        "capped": false,                        // true if the window holds more pull requests than Radar read
        "created_in_window": 12,                  // non-team human PRs created in the configured window
        "merged_in_window": 3,                   // those PRs currently merged
        "outside_openers": 7,                    // distinct outside authors who opened one
        "outside_authors": 3,                    // distinct outside authors with a merged PR in the window
        "returning_authors": 1,                  // those with two or more merged PRs
        "open_in_window": 4,                     // those PRs still open
        "merge_rate": 0.25,                      // merged_in_window / created_in_window
        "median_time_to_merge_hours": 36.5,      // median over those PRs, for the welcomeness score
        "typical_merge_hours": 61.0              // what the site shows: each person counts once, null below 3 people
        // only when capped:      "read": 100, "total": 1234
        // only when it applies:  "lands_elsewhere": {"closed": 88, "merged": 0}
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
      "closed_pr": true,                         // a pull request for it was closed without merging
      "closed_prs": 3,                           // optional: how many would have closed it, from three up
      "last_comment": {                          // optional: the newest fetched comment by a person
        "at": "2026-09-12T08:30:00Z", "outside": true
      },
      "wait": true                               // optional: a maintainer asked people to wait
    }
  ]
}
```

`repositories[].scanned_at` marks a project that the last full scan did not get to. A scan checks a limited number of projects, so when more listed projects are due than fit, the rest keep their place: the entry and its issues are the ones from the project's own last scan, at the time given, and a beginner issue opened since then is not in the data yet. Their issues are looked up by number at every check like all the others, and the projects a scan left out are first in line at the next one. Without the field, the project was read in the scan stamped `generated_at`. The committed file also has `carried_checked_at` when there are such projects: when their issues were last looked up before that scan. The website file does not need it, because `checked_at` already takes it into account.

`issues[].size` is optional. It is inferred from explicit `size`, `effort`, `complexity` and `difficulty` labels, not the issue body. Examples include `size/S`, `size: L`, `effort/high`, `Effort - Low`, `low effort`, `estimate: small`, `E-medium`, `S-small`, `complexity: low`, `difficulty: hard`, `difficulty::easy`, `Difficulty level/Easy` and `[Size] XS`, ignoring case and a trailing emoji. Small/low/easy labels map to `small`, medium/intermediate labels to `medium`, and large/high/hard labels to `large`. Unknown or conflicting sizes omit the key rather than guessing. This does not change `level`: for example, `E-easy` still means beginner.

**How far Radar reads into a thread.** The scan of all tracked projects reads the latest two
comments of each issue (`comments(last: 2)`). Issues that pass it and have more than two comments
get a second look, the thread pass: their latest ten comments, 50 issues to a request. "Fetched
comments" below means those ten, or the two when GitHub gave no answer for the second look. A
failed look never takes an issue off the list.

`issues[].maintainer_replied` is `true` when a fetched comment has GitHub's
`authorAssociation` of `OWNER`, `MEMBER` or `COLLABORATOR`; otherwise it is `false`.
A reply older than the fetched comments can be missed. A `false`
value does not mean a maintainer has never replied, and a `true` value does not
guarantee a future response. Older datasets can omit the field, and datasets from before the
thread pass read two comments only. The site shows a
**Maintainer replied** hint only when the value is `true`.

`issues[].latest_claim_at` is the UTC timestamp of the latest claim found in the fetched
comments, or `null` if none was detected. It uses the same claim phrases, handling of
quotes and code blocks, and bot filter as the main list. The main list drops an issue while
somebody holds a claim from the last 21 days: they asked for it, or a maintainer gave it to
them. From an owner, member or collaborator only a command or a plain "I'm working on this"
counts, not a wish or an offer. A later thank-you, a hint, a progress note or a second person
asking leaves the claim standing. It ends when the holder gives the issue back, when the
request is turned down, when the project says nobody holds it ("just open a PR"), or when a
maintainer opens it to others ("up for grabs again", "I've unassigned @x"). Where the project
says that issues can't be claimed ("we don't assign issues"), before or after the claim and also
through a bot, only the team's own word that they are on it counts. An issue with an ended claim is listed again and keeps its `latest_claim_at`, so the start picks, which skip
any detected claim in the previous 21 days, still leave it out.

`issues[].claim_history_complete` says whether the fetched comments cover the whole
21-day window at collection time: all comments were fetched, or the oldest fetched
comment predates the window. If false, an unseen claim could still be recent, so the
start picks leave the issue out without removing it from the main list. Older datasets
can omit both fields; only their comment-free
issues are eligible for start picks until the next refresh. The start picks show at
most one issue per repository owner.

`issues[].closed_pr` is `true` when GitHub links a pull request to the issue that was closed
without merging, in this repository or in another one. `issues[].closed_prs` is how many of
them are in this repository and would have closed the issue when merged, as GitHub's
`closingIssuesReferences` says ("fixes #12"), or were linked to it by hand. It reads the issue's
last 20 timeline events and is written from three up; the card then says "3 earlier PRs for this
were closed". A pull request that only mentions the issue doesn't count, even when its author
meant it as a fix, so the real number can be higher. The key is absent when there were fewer, or
when GitHub gave no answer.

`issues[].last_comment` is the newest fetched comment written by a person: `at` is its UTC time,
and `outside` is `true` unless GitHub's `authorAssociation` for its author is `OWNER`, `MEMBER` or
`COLLABORATOR`. Bots don't count. GitHub reports a maintainer whose organization membership is
private as a plain contributor, so `outside: true` can also be a maintainer. Recent and outside
together often means that somebody is asking about the issue or working on it in words no rule
knows. The key is absent when no person wrote one of the fetched comments, and the site doesn't
show it.

`issues[].wait` is `true` when, in the last three human comments, an owner, member or
collaborator of the project asked people to wait ("please hold off", "blocked on #12", "not
ready for implementation") and neither the team nor the person who asked lifted it after that
("this is unblocked now", "ready for implementation", "PRs welcome"). "Waiting for someone to
pick this up", "no longer blocked by #12", questions and somebody pausing their own work don't
count. A help wanted issue in that state stays and carries this field, and its card says "A
maintainer asked to wait". A beginner issue is left out of the list, also when a past
contributor asked to wait: GitHub reports a maintainer whose organization membership is private
as one. The card doesn't repeat a contributor's request, because it couldn't say who asked. The
key is absent otherwise.

## What is left out

An issue is left out while any of these holds, and comes back when it no longer does:
it is locked or assigned, a bot opened it, an open or merged pull request is linked, somebody
holds a claim (above), a maintainer says the work is done or a comment names a merged pull
request of the same repository that did it (unless a later reply says the problem is still there,
the team takes it back, or a comment of theirs invites people to the rest), or it
saw no activity for 180 days. `why_unavailable()`
in [`scripts/radar.py`](../scripts/radar.py) returns the reason, and every rule reads only the
issue it is given.

Issues that are not tasks are left out by label or title (`not_a_task()`): status labels such
as blocked or won't fix, trackers, questions, titles that ask for something else (store
reviews, a test report), issue forms nobody filled in, and standing threads such as roll-calls,
"who is using" lists and calls for maintainers. A beginner label on a thread of 40 or more
comments counts as a standing thread too, unless a bug, feature or other work label sits next to it. `[exclude] issues` in
[`scripts/config.toml`](../scripts/config.toml) names single issues no rule catches.

Projects whose GitHub settings take no pull requests from outside the team are left out:
pull requests switched off, or limited to collaborators (GitHub's "pull request creation"
setting, read with every scan). `left_out.closed_doors` counts them and their issues at this
refresh; `/stats/` and the README print that count. A project on the short `[policy] team_first`
list in `scripts/config.toml` stays, because its guide says how a newcomer joins the team
before a first issue. It carries `repositories[repo].pr_access: "team"`, its cards say
"Join the team first", and it is kept out of the home page picks, the start picks, the `/beginner/`
pages, `/for-you/`, the weekly digest and the feeds. Nobody outside its team can open a pull request, so it gets no merge figures and no
welcomeness score. The key is absent for every other project. Older datasets have neither
`left_out` nor `pr_access`.

`repositories[repo].added` is `true` for a project in
[added-projects.txt](../added-projects.txt), the list project owners [add to
themselves](https://radar.tanbirramim.com/add/), and absent for every other one. Such a project can have
any number of stars, while the searches start at 200. Nothing else in its data is different.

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
searches each displayed repository for PRs created in the configured window, newest first,
and reads them 100 to a page. It includes GitHub users who are not on the project's team, and excludes
bots and service accounts that GitHub lists as users (`weblate`, logins ending in `bot`).

GitHub reports a maintainer with a private membership as a plain contributor, so Radar also goes by what
people did. The team ([`scripts/team.py`](../scripts/team.py)) is everybody who

- GitHub shows as `OWNER`, `MEMBER` or `COLLABORATOR`,
- merged a PR among those read, because only people with write access can, or
- opened one of them from a branch inside the project instead of a fork.

Once is enough, for all of that person's PRs in the project. A branch inside the project does not prove
write access: anybody can open a PR from a branch that is already there. Radar errs on the side of
calling somebody team, because the other mistake usually makes a project look more open than it is. Somebody on
the team who did none of this in the window still counts as outside.

`merged_in_window` counts PRs created in the window that have
since merged; it does not include PRs created earlier and merged during this window. `merge_rate` is the share of those PRs
that are currently merged. `outside_openers` counts the distinct outside authors, `outside_authors` those with a
merged PR, and `returning_authors` those with at least two. Only the counts are stored, never logins.

There are two merge times. Every page, every card and the "Fastest to merge" order use `typical_merge_hours`:
the median over people, each with the median of their own merged PRs, so one busy person can't set it. It is
`null` with fewer than 3 people, and then the site shows no merge time for the project.
`median_time_to_merge_hours` is the median over PRs. Only the welcomeness score uses it, next to `merge_rate`.
Both run from opening to merging and leave out PRs that were not merged, so a page that states a time says
that it is about the merged ones. In `/stats/stats.json` and the monthly archive, the field called
`median_time_to_merge_hours` holds the time the page shows, so since January 2027 that is
`typical_merge_hours`.

If at most 5% of the PRs were merged (`merged_in_window` of `created_in_window`) and at most 5% of the people
who tried got one in (`outside_authors` of `outside_openers`), the card says "Outside PRs rarely merged lately"
instead of a time, and the project page gives the counts. Both must still be true with one more merged PR from
one more person, because these counts miss a change that the team landed by hand. So it takes at least 20 PRs
from 20 people. That goes for every project, however fast the few were merged.

Not recommending a project needs less proof than a warning about it. So it is held back without a word when at
least 3 people tried and at most 5% of the PRs and of the people got in: `/for-you/` and `/session/` leave it
out, and the start picks and the issue list put it behind others.

A window of up to 500 PRs is read in full (five pages). `capped` is `true` when the window holds more
PRs than were read: a project with more than 500, which keeps its first page of 100, or one whose
later page failed. The count is of all PRs, before team members and bots are filtered out. For a capped
project `read` is how many PRs were read and `total` how many the window holds, and every other number
describes only the PRs read. They are a floor ("at least 12 merged"), so no merge rate, median or
"none merged" should be stated from them, and Radar's pages state none (the 2026 report, frozen when
that year ended, is older than this rule). Use
`merged_in_window` as "at least" and ignore `merge_rate` and both merge times. Two lists do
use the rate of a capped project, only to pick candidates and never to print it: `/adopt/`
and the weekly digest, which skips projects that merged less than 30% of the PRs read. Data from
before January 2027 read one page of 100 ordered by recent updates, has no `read` or `total`, and is
capped from 100 PRs.
`lands_elsewhere` is present for a project that closes pull requests without GitHub's merge button:
at least 3 outside PRs, none of them merged, 20 or more PRs closed unmerged by anyone, and at most 5%
as many merged. It holds the two counts (`closed`, `merged`) among the PRs read. Projects that review
on Gerrit, mirror an internal repository or land changes with a bot look like this, so their zero
merges say nothing, and Radar shows "not measured" for them instead of "none merged".

Smaller projects do this too: somebody from the team commits the change by hand, opens it again from a branch
inside the project so that CI can run, or collects several in a PR of their own. GitHub shows the original PR
as closed or still open, and these figures can't tell that from a change that didn't get in. Such projects are
listed by name in `lands_elsewhere` in [`scripts/config.toml`](../scripts/config.toml), each with a PR that
shows it, and get `"lands_elsewhere": true`. One rule decides: a contribution landed if the team took the change
over, with credit or by saying so on the PR or in the commit, whoever pressed which button. A version the team
wrote on its own doesn't count. A project is listed when the button shows none of what landed, or when several
changes landed another way and the button shows at most half of it all. Projects that take changes only on Gerrit
are listed too. The refresh warns when a listed project merges a fifth or more of its outside PRs with the button.

Known limit: a project that merges some with the button and lands others another way shows only the first kind.
Its merge rate, its welcomeness score and the counts on its page are too low, and its time is that of the
merged ones. spring-projects/spring-ai is one: 18 of 359 were merged, and at least 11 more went in as a
commit. The limit on people and the one more that is added keep such a project from being called "rarely merged".

`external_prs` is `null` when the search for that repository failed in the last run. `rules` says
which counting rules produced the numbers: 2 leaves out bots and people who merge their own PRs, 3 leaves
out the whole team as described above and adds `outside_openers` and `typical_merge_hours`. Data without it
was counted under older rules. A project keeps its figures until Radar counts it again, so for a while a file
can hold both: read `rules` for each project. Until then the site shows the merge times and scores of rules 2,
and `/welcoming/` and `/stats/` explain only what is true for both. Rules 2 don't say how many people tried, so
no card or page says "rarely merged" or "none merged" from them. Such a project is held back from 3 PRs with none
merged.

`repositories[repo].welcome` is the welcomeness score, computed by `welcomeness()` in
[`scripts/radar.py`](../scripts/radar.py) from the fields above. Each part is whole points out of the
weights in `WELCOME_WEIGHTS`: merge rate (40), merge speed (20, full at a median of 3 days or less, none at
30 days or more, multiplied by the merge rate), the share of the project's listed issues with
`maintainer_replied` (15), a commit on the default branch (`committed`) in the last 30 days (15) and a
contributing guide (`guide`, 10). It is `null` when `external_prs` is missing, capped or marked
`lands_elsewhere`, when only the project's team can open pull requests (`pr_access`), when it has fewer
than 10 PRs in the window, was counted under `rules` older than 2, has none merged
(a project that merges no outside PRs isn't welcoming, whatever else it does), or when every merged one
came from fewer than 3 people (`outside_authors`): one or two people with many merged PRs are regulars,
not a sign of how a newcomer is treated. Otherwise no score means not enough data, never a low score.
CLA, DCO and AI rules don't change it. The site recomputes it at deploy, so older datasets without the
field get one too, except for numbers counted under `rules` older than 2, which wait for the next refresh.

## Extra fields in the website copy

The copy published for the website (`site/data/issues.json`, built as `site_payload` in [`scripts/radar.py`](../scripts/radar.py)) adds a few top-level fields on top of `generated_at`, `repositories`, and `issues`:

- `checked_at`: when Radar last checked the listed issues against GitHub (UTC). It is the time of the last recheck, or `generated_at` when there has been none since the scan. The pages print this time as "last checked". `issues` and `repositories` in the website copy already leave out what that check found taken (see [the taken list](#the-taken-list)), and each project's `open_count` counts what is left; absent from `data/issues.json`.
- `radar_stars`: integer star count of the `TanbirRamim/open-source-radar` repository (fetched by `fetch_radar_stars`); omitted when the GitHub API request fails (also included in `data/issues.json` when available).
- `language_slugs`: object mapping each tracked language name to its page and feed slug (for example `"Python": "python"`) for languages that have beginner issues in the current run; absent from `data/issues.json`, and empty if no language has a feed.
- `quickstart_slugs`: object mapping tracked language names to their quickstart guide slug (only for languages with a guide under `languages/`); absent from `data/issues.json`. The slug is the guide's file name, which can differ from the language slug: HTML and CSS both point to `html-css` (see `QUICKSTART_ALIASES`).
- `topic_feed_slugs`: sorted list of topic slugs that have a generated RSS feed in the current run; absent from `data/issues.json`, and empty if no topic has beginner issues.
- `topic_titles`: object mapping every configured topic slug to its display title from [`scripts/config.toml`](../scripts/config.toml) (for example `"web": "Web development"`); absent from `data/issues.json`.
- `welcome_weights`: the most points each welcomeness part can earn (`WELCOME_WEIGHTS`), so the site can show "17/20"; absent from `data/issues.json`.
- `headline`: the figures Radar quotes everywhere, from `headline_numbers` in [`scripts/radar.py`](../scripts/radar.py): `beginner` (free beginner issues), `beginner_projects` (projects with at least one), `issues` (every listed issue, help wanted included), `projects` (projects with at least one listed issue) and `checked` (the same time as `checked_at`). The headline counts in the README, on the website, in `llms.txt`, the feeds and link previews all come from here; absent from `data/issues.json`.

If you only need to know which projects are listed, [`site/data/listed.json`](https://radar.tanbirramim.com/data/listed.json) has just the names, plus the page slug of every language and topic that has at least one listed issue: `{"generated_at": "...", "checked_at": "...", "repos": ["owner/name", ...], "added": ["owner/name", ...], "pages": ["owner/name", ...], "languages": {"cpp": "C++", ...}, "topics": {"web": "Web development", ...}}`. `repos` is sorted and holds the same projects as `repositories`. `added` is every line of [added-projects.txt](../added-projects.txt), also of a project that has nothing to list. `pages` is the sorted list of projects that have a page of their own in this run, each as its folder under `/p/`: lowercase, with a `~` before a repository name that starts with a dot (so `https://radar.tanbirramim.com/p/<folder>/` exists for every entry). The file is about 1.5% of the size of `issues.json`. The contributor page uses it for its "On Radar" chips, which go to the project's page when there is one and to its issues on Radar otherwise, and the 404 page uses it to send a gone `/beginner/<slug>/` link to the matching `/issues/` filter.

The [session page](https://radar.tanbirramim.com/session/) reads [`site/data/session.json`](https://radar.tanbirramim.com/data/session.json): every beginner issue and its project, in the shape of `issues.json`, cut down to the fields the deal reads. An issue keeps `repo`, `number`, `title`, `level`, `comments`, `created`, `maintainer_replied` and `closed_pr`, and of its labels only the ones that mark documentation work. A project keeps `language`, `contributing`, `policy.ai` and four fields of `external_prs` (`capped`, `merged_in_window`, `created_in_window`, `median_time_to_merge_hours`). The file is about a fifth of the size of `issues.json`. Its `generated_at` is the scan time, so a shared link deals by the same clock until the next full scan; an issue that was taken since is gone. It follows what the page reads (`session_payload` in [`scripts/radar.py`](../scripts/radar.py)), so build on `issues.json` if you need more than that.

The render also draws the Radar scope, one dot per free beginner issue, as [`scope.svg`](https://radar.tanbirramim.com/scope.svg) and [`scope-dark.svg`](https://radar.tanbirramim.com/scope-dark.svg) (1200×630, committed in `site/` with each data refresh). Rings are the issue's age (7 days, 30 days, 90 days, a year, older), slices are the ten languages with the most free beginner issues plus one for the rest, and larger green dots have a maintainer reply. A dot's place comes from a hash of the issue URL and its age, so the same data always draws the same picture. Between refreshes a dot moves outward as its issue ages, and a little sideways when its slice grows or shrinks. You can embed either file:

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://radar.tanbirramim.com/scope-dark.svg">
  <img src="https://radar.tanbirramim.com/scope.svg" width="600" alt="Free beginner issues on Open Source Radar">
</picture>
```

The deploy also writes [`welcoming/projects.json`](https://radar.tanbirramim.com/welcoming/projects.json): one entry per listed project, keyed by lowercase `owner/name`, with its score and parts, why it has no score (`reason`: `few`, `few_authors`, `capped`, `lands_elsewhere`, `team`, `none_merged`, `pending` or `no_data`), its rank in its language (`rank` of `ranked`), the outside PR numbers behind it (`prs`, `merged`, `hours`, `capped`; empty while `pending`; `merged` is `null` when nothing was merged and fewer than 3 people are known to have tried; `hours` is `typical_merge_hours`, and `null` unless the 90 days were read in full), `authors` (outside people with a merged PR, only when the reason is `few_authors`), its open `beginner` and `help_wanted` counts and its rules. The top level has `min_prs` and `min_authors`, the two minimums a score needs. The `/welcoming/` and `/badge/` pages read it.

Each listed project also gets a README badge at `badges/<owner>/<name>.svg` (lowercase; a name that starts with a dot gets a `~` in front, since Pages leaves out dot files) showing its score, or "listed" when it has none. `data/badges.json` remembers every project that ever had one, so a project that leaves the list, or is renamed, keeps a badge that says "not listed now" instead of a broken image. Projects that ask to be left out lose theirs.

## The taken list

A full scan takes an hour or more, so Radar runs it a few times a day at most. In between, `radar.py recheck` looks every listed issue up by its number, 50 to a request, and runs the same availability rules on the answer. What it finds taken goes into one small file:

```text
https://radar.tanbirramim.com/data/taken.json
```

```jsonc
{
  "based_on": "2026-12-31T23:35:46+00:00",     // generated_at of the scan this list belongs to
  "checked_at": "2027-01-01T10:45:02+00:00",   // when the lookups started (UTC)
  "taken": {
    "owner/repo#123": {
      "reason": "pr",                          // pr, closed, assigned, claimed, gone or other
      "since": "2027-01-01T06:07:31+00:00"     // the first check that found it taken
    }
  }
}
```

- `pr`: an open or merged pull request is linked to the issue now. `closed`: the issue was closed. `assigned`: somebody is assigned. `claimed`: a recent comment takes it. `gone`: the issue or its repository was deleted, moved or made private. `other`: another rule drops it now, for example a maintainer said the work is done, a beginner issue was put on hold, its newcomer label was removed or it has been quiet for too long.
- The render leaves these issues out of every page, feed, count and data file, so you don't need this file to use `issues.json`. It is there so a deploy can start from the latest check: the recheck adds no commit, and the next run (and the deploy after a merge) reads the list back from the live site. A list is used only when its `based_on` equals the `generated_at` of the data at hand and every key is a listed issue; otherwise the pages are built from the scan alone.
- A full scan starts with an empty list. `data/taken.json` in the repository is the list as the last full refresh committed it, so it is usually older than the one on the site.
- An issue that frees up again (a pull request closed, an assignee removed) leaves the list at the next check and shows up on the site again.
- The recheck does not look for new issues or new projects. Those arrive with the next full scan.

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

Every full refresh calls both with `--if-older-than-days 6`. A scan runs when its file is missing, unreadable or older than that. Otherwise it logs one line and stops. So each list is scanned again about once a week, whatever time GitHub starts the scheduled run. A scan that can't finish leaves its file as it was and exits with 1, and the next full refresh tries again. Until a first scan has finished, both published files have `"generated_at": null` and an empty list.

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

`updated` is the day of its last activity. `draft`, `conflicts` (it can't be merged as it is), `additions` and `deletions` are what GitHub said when the scan ran. The last three are `null` if it didn't say. `same_issue` has the numbers of other open pull requests in the project that would close one of the same issues, as far as the scan saw them; they can be ones that are not in the list. `language` is the project's language on Radar, or `null`. The render leaves out projects in `[exclude]`, and ones that were here only by their line in `added-projects.txt` and lost it. Author names are never written to the file. `/adopt/` shows `changes_requested` and `label` before `project_replied`, pull requests for the same issue as one row, and up to 5 rows per project; the file has all of them.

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

[llms.txt](https://radar.tanbirramim.com/llms.txt) is a short markdown summary of the site for AI assistants and crawlers to read and cite. It links to the main pages, the stats page and `stats.json`, the beginner pages by language and topic, and the data file above. Only beginner pages that exist in the current run are listed, so none of its links 404. It is regenerated on every deploy by `render_llms_txt` in [`scripts/radar.py`](../scripts/radar.py), so its issue and project counts stay up to date.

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
