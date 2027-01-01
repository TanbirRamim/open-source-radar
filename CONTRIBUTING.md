# Contributing to Open Source Radar

Thanks for helping people find their first open source contribution. Every kind of improvement is welcome.

## Ways to help

Looking for something to pick up? These filters show what's open right now:

- [Good first issues](https://github.com/TanbirRamim/open-source-radar/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22+no%3Aassignee): small, well scoped, a good place to start
- [Help wanted](https://github.com/TanbirRamim/open-source-radar/issues?q=is%3Aopen+is%3Aissue+label%3A%22help+wanted%22+no%3Aassignee): bigger pieces of work
- By area: [guide](https://github.com/TanbirRamim/open-source-radar/labels/guide), [translation](https://github.com/TanbirRamim/open-source-radar/labels/translation), [website](https://github.com/TanbirRamim/open-source-radar/labels/website), [pipeline](https://github.com/TanbirRamim/open-source-radar/labels/pipeline), [data](https://github.com/TanbirRamim/open-source-radar/labels/data)

Kinds of contributions that are welcome:

- **Code.** Improve [`scripts/radar.py`](scripts/radar.py) or the website in [`site/`](site/) (accessibility, mobile, filters). Pure logic changes need a test in [`scripts/test_radar.py`](scripts/test_radar.py), and tests for functions that have none are welcome too.
- **Guides.** Fix mistakes, clarify steps, add a chapter to [`guide/`](guide/README.md), or add a quickstart for a language in [`languages/`](languages/README.md).
- **Translations.** Translate a guide chapter into a language you know well. See [`guide/es/`](guide/es/README.md) and [`guide/hi/`](guide/hi/README.md) for how existing ones are laid out.
- **Data quality.** Add label variants, languages or topic keywords in [`scripts/config.toml`](scripts/config.toml), or report a project whose AI policy, CLA or DCO requirement was detected wrong.
- **Report a stale or wrong listing.** If a listed issue is already taken, closed or not beginner friendly, [open a wrong listing report](https://github.com/TanbirRamim/open-source-radar/issues/new?template=wrong-listing.yml). It takes a minute and saves the next person from a dead end.
- **Star the repository.** If the radar helped you, a star helps other newcomers find it. A lot of people fork to send a pull request and never star, which is fine. Starring is never needed for a claim, a review or a merge.

### Stuck? Ask in Discussions

Tests won't run, a rebase went wrong, or you can't tell what a reviewer means? Ask in the [Q&A thread for first PRs](https://github.com/TanbirRamim/open-source-radar/discussions/956) or open a new [Q&A discussion](https://github.com/TanbirRamim/open-source-radar/discussions/categories/q-a). Paste the command you ran and the error you got. Questions about other projects you found through the radar are welcome too.

### Nothing free that fits? Pick from this list

These never run out and don't need an issue or a claim. Open the pull request directly and say which item it is.

| If you know... | You can always |
| --- | --- |
| A language other than English | Translate the next untranslated chapter in any `guide/<language>/` folder, or start a new language with chapter 1 and a `README.md` (copy `guide/bn/README.md`). A bot also opens these as issues when fewer than 6 good first issues are free |
| A programming language | Improve its quickstart in [`languages/`](languages/README.md): a missing command, a tool that changed, a tip you wish you'd had. If the radar doesn't cover it yet, add it to `[languages]` in `scripts/config.toml` with a quickstart, and its chip to `site/session/index.html` |
| Nothing yet, you're just starting | Pick any issue from the [issue index](issues/README.md), try it, and if it was already taken or not beginner friendly, [report the listing](https://github.com/TanbirRamim/open-source-radar/issues/new?template=wrong-listing.yml). Or read a guide chapter and fix whatever confused you |
| Python | Add a test for any function in `scripts/radar.py` that has none (`grep -n "^def " scripts/radar.py`, then search `scripts/test_radar.py`) |
| HTML, CSS or JavaScript | Try the [website](https://radar.tanbirramim.com/) on a phone, with only a keyboard, or with a screen reader, and fix what breaks |
| Design or writing | Make a guide chapter shorter and clearer without losing anything. Plain words beat clever ones |
| How to read an official page carefully | Re-check one program in [`data/programs.json`](data/programs.json) against its official site and fix what changed (see [Keeping programs current](#keeping-programs-current)) |

Done here and want something different? The same maintainer runs a few smaller projects that also have open good first issues and quick reviews. Ask on an issue there before you start:

- [show-receipts](https://github.com/TanbirRamim/show-receipts/issues?q=is%3Aopen+label%3A%22good+first+issue%22) (Python): a stop hook that checks an AI agent's "all tests pass" claims against the transcript
- [skill-trigger-bench](https://github.com/TanbirRamim/skill-trigger-bench/issues?q=is%3Aopen+label%3A%22good+first+issue%22) (Python): lint and eval for Agent Skills
- [callm](https://github.com/TanbirRamim/callm/issues?q=is%3Aopen+label%3A%22good+first+issue%22) (Python): caching, retries, fallbacks and cost tracking for LLM calls
- [vibereel](https://github.com/TanbirRamim/vibereel/issues?q=is%3Aopen+label%3A%22good+first+issue%22) (TypeScript): turn a Claude Code or Codex session into a short film
- [pr-doorman](https://github.com/TanbirRamim/pr-doorman/issues?q=is%3Aopen+label%3A%22good+first+issue%22) (TypeScript): a GitHub Action that checks new pull requests against plain rules, no AI

## Do not edit generated files

These are rebuilt by the scheduled workflow, and manual edits are overwritten:

- everything in `issues/by-language/` and `issues/by-topic/`, and `issues/README.md`
- `projects/README.md`
- `data/*.json` except `data/programs.json`, which is written by hand (see [Keeping programs current](#keeping-programs-current)), and `site/data/` and `site/feeds/`, which are built at deploy time and not committed
- the block between `RADAR:STATS:START` and `RADAR:STATS:END` in `README.md`
- the blocks between `<!-- chrome:... -->` and `<!-- /chrome:... -->` in every page under `site/` (the shared header, "What next" and footer)

To change what they contain, change `scripts/config.toml` or `scripts/radar.py`. The header, "What next" and footer live in `scripts/chrome.py`: edit it, run `python scripts/radar.py chrome`, and commit the pages it updates. CI runs `python scripts/radar.py chrome --check`.

## Adding your project

You run an open source project with open beginner issues? Add it yourself, however small it is:

1. Check it on [radar.tanbirramim.com/add](https://radar.tanbirramim.com/add/). The page says what is missing and how to fix it.
2. [Open added-projects.txt in GitHub's editor](https://github.com/TanbirRamim/open-source-radar/edit/main/added-projects.txt) and press "Fork this repository" if GitHub asks. Put `owner/repo` on a line of its own, in alphabetical order. Then press "Commit changes...", "Propose changes" and "Create pull request", and the last one again on the page after it.
3. A check says what the project still needs, in its summary under "Checks". That doesn't make it fail. A wrong line, a duplicate, a project that doesn't exist or is in `[exclude]`, and a change to any other file do. On a first pull request the check may wait until it is started by hand.

The next full refresh after the merge lists the project's free issues. What was still missing can be put right later: Radar looks at every line again on every full refresh. To take your project off, delete the line, for at most three projects at once. If GitHub doesn't show that you belong to the project, for example because your membership in its organization is private, say in the pull request how you do. Ask the owner before you add somebody else's project.

Rather not open a pull request? Use the [List your project](https://github.com/TanbirRamim/open-source-radar/issues/new?template=add-project.yml) form.

## Suggesting that a project be excluded

Maintainers who would rather not have their project listed can open an issue, and it will be added to `[exclude]` in `scripts/config.toml`. It disappears from the lists on the next refresh.

## Keeping programs current

The [programs page](https://radar.tanbirramim.com/programs/) and its calendar feed are built from [`data/programs.json`](data/programs.json). Nobody updates that file automatically, so it stays right only if people re-check it.

- `python3 scripts/check_programs.py` lists every program last checked more than 120 days ago, every program whose dates have all passed, and every program with an `expected` date that is running or starts within 14 days, unless someone read its page in the last 7 days. Each line is ready to become a "Re-check ... dates" issue, and `--json` prints the issue title and body.
- To update a program, read its official page (the `source` field), fix `dates`, set `checked` to the day you read it (today is fine), and link the page in your pull request.
- A date is `confirmed` only when the official page gives it for this round. Otherwise mark it `expected`, base it on the last round and say so in `dates_note`.
- Date types: `apply` for application windows and deadlines (an `apply` date without an `end` is a deadline), `event` for the program itself, like Hacktoberfest's October, `info` for milestones such as "Accepted organizations announced", and `opens` for the day applications open when the program publishes no closing day. An `opens` date counts as open until the program's next date starts, so the page doesn't call it passed while you can still apply. `info` periods that last a while, like a coding period, stay off the calendar feed.
- Labels: plural for application windows ("Contributor applications"), singular for everything else ("Event", "January call deadline"). The page builds sentences from them, like "Contributor applications close in 9 days".
- Fields: `id`, `name`, `short` (optional, like "GSoC"), `edition` (optional, like "2027"), `url`, `organiser`, `kind` (mentorship, internship, funding, event or fellowship), `summary` (one line, up to 140 characters), `paid` and `stipend`, `who`, `open_to` (students, everyone, underrepresented), `remote`, `effort`, `region` ("global", or a country or area), `not_open_in` (optional, places a worldwide program leaves out, using the program's own words; name them in `who` too, because the filter only knows a few places, and the card then says to check eligibility), `rolling` (optional, for apply-any-time programs), `dates`, `dates_note`, `prepare` (optional, see below), `recurrence`, `source`, `checked`, `radar_link` (optional) and `banner` (optional, lets the home page announce it while it's open; the banner only uses confirmed dates).
- `prepare` says what an applicant can do now: a list of steps with `text` (up to 280 characters), `start`, `end`, `source` (the official page that says so) and `links` (optional, words in the text that are a link, like `{"last year's list": "https://..."}`). The card shows the step for today as "Now: ...", so steps can't overlap. Steps never become calendar events.
- Write the facts in your own words. Free programs only: no paid courses, pay-to-join programs or referral links.

New programs are welcome if they're free and help people contribute to open source. `python3 -m unittest discover scripts` checks the whole file: every field, real ISO dates, `end` after `start`, an https `source`.

## Making a change

1. Pick an issue and comment `/claim` on it. A bot assigns it to you right away, so there's nothing to wait for. Issues that already have an assignee are taken. You can hold 2 issues at a time, `/unclaim` hands one back, and a claim with no pull request or update for 7 days frees up automatically.

   Small fixes (a typo, a broken link, a one-line bug) don't need an issue or a claim at all, just open the pull request.
2. Fork the repository and create a branch.
3. For pipeline changes, install the same Ruff version as CI with `python3 -m pip install ruff==0.17.1`, then run the tests and linter: `python3 -m unittest discover scripts` (Python 3.11+, check `python3 --version`, macOS Command Line Tools ship 3.9) and `ruff check scripts && ruff format --check scripts`.
4. To try the pipeline on a small scale: `GITHUB_TOKEN=$(gh auth token) python3 scripts/radar.py all --languages "Rust"`, then `python3 -m http.server -d site 8000`. Do not commit the generated data from a partial run.
5. Keep pull requests focused on one change, and describe what changed and why in a few sentences. Put `Closes #123` in the description so the issue closes when it's merged.
6. Draft pull requests are welcome if you want early feedback. Mark it ready for review when you're done.

## What happens after you open a pull request

- CI runs the tests, the linter and a link check. If your GitHub account is brand new, a maintainer has to approve the first run, so the checks may sit at "waiting" for a little while.
- You'll get a review, usually within a day. Reviews here are friendly: expect a few suggestions, and sometimes a maintainer pushes a small follow-up commit to your branch (a test or an edge case) before merging, so pull before you push again.
- Pull requests are squash-merged, and you're credited in the README's Contributors list.
- If two pull requests fix the same issue, the one from the person assigned to the issue is reviewed first. Without an assignee, the first one that's ready and passing gets reviewed first.

### Your second PR here

Radar's issues come in three levels: `good first issue` for small, well-scoped first steps; `intermediate` for changes that span a couple of files or need a bit more context; and `advanced` for larger pipeline, design, or multi-part work. Once your first PR is merged, the other two are a good next step.

- [Open intermediate issues](https://github.com/TanbirRamim/open-source-radar/issues?q=is%3Aopen+is%3Aissue+label%3A%22intermediate%22+no%3Aassignee)
- [Open advanced issues](https://github.com/TanbirRamim/open-source-radar/issues?q=is%3Aopen+is%3Aissue+label%3A%22advanced%22+no%3Aassignee)

For bigger issues in other projects, type your username into [For you](https://radar.tanbirramim.com/for-you/): once you have merged PRs, it shows a next step in projects you already know. If you want something bigger here and nothing fits, ask in the [Q&A thread](https://github.com/TanbirRamim/open-source-radar/discussions/956).

## Style

- Plain, direct English. Short sentences. Explain things for someone doing this for the first time.
- Commands in fenced code blocks, and commands that actually work.
- Link to official documentation rather than copying long passages from it.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE), and you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
