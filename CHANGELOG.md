# Changelog

Notable changes to Open Source Radar. Data refreshes are not listed.

## 2027-01-02

- Project owners can add their project themselves, however few stars it has: one line in [added-projects.txt](added-projects.txt) and a pull request. [Add your project](https://radar.tanbirramim.com/add/) checks it first, says what is missing and gives the line. A check answers the pull request the same way, and every full refresh looks at every line again.
- A guide that only mentions "vulnerability disclosure" or "responsibly disclose it" no longer counts as a project that wants AI use disclosed.
- An issue title with `<!--<script` in it can no longer break the pages it is on.
- A project that leaves Radar is off [Stalled pull requests](https://radar.tanbirramim.com/adopt/) with the next render, not only with the next weekly scan.

## 2027-01-01

- The scan behind [Stalled pull requests](https://radar.tanbirramim.com/adopt/) runs on any full refresh once its data is 6 days old. It used to run only on Monday mornings, and the scheduled run usually started too late for that, so the page stayed empty.
- The page lists a pull request only when the project asked for changes, spoke last or labeled it as waiting for the author, and the author hasn't been back. Requested changes and labels come first, and a line tells the two kinds apart. The page says how many were left out and why. Chapter 9 of the guide now starts with whose turn it is.
- It has a language filter (`/adopt/?language=Rust`), tags each row with the reason it is listed, its size and merge conflicts, shows pull requests for the same issue as one row, folds a project's others under its first one, and offers the comment to ask the author first with a Copy button.
- Projects asking for maintainers are a second section on the same page. Both lists are published as `data/adopt.json` and `data/maintainer-wanted.json` ([format](docs/data.md#stalled-pull-requests-and-projects-asking-for-maintainers)).
- The list is checked against GitHub again between full scans. Issues that were closed, assigned, linked to a pull request or claimed since the scan leave the site at the next check, and the site says when that check was instead of how often it runs.
- A listed project stays listed when a scan runs out of room before it gets to it. On some scans more than 500 projects used to drop off the list that way, with their project pages, and come back a run or two later. A card now shows the day Radar last looked at that project.

## 2026-12-26

- Search engines and AI assistants: one structured-data graph on every page (events, datasets, breadcrumbs, site search), short answers at the top of the busiest pages, clearer titles, `llms-full.txt`, sitemap dates that only change with the page, and IndexNow pings after each deploy.
- Project pages are linked from the beginner pages and from each other. A project page with only one free issue stays out of search results and the sitemap.
- The yearly report has a byline.

## 2026-09-27

- RSS feeds of the 50 newest beginner issues for every language, at `feeds/<language>.xml`, listed on `feeds/index.html` and linked from each language page. Thanks to @dharma0009 (#16).

## 2026-09-25

- Issues whose latest comment is a recent request to take them ("can I work on this?", "please assign this to me") are skipped for 21 days (`claim_within_days`). Any later reply, such as a maintainer saying they don't assign issues, lists the issue again.
- The website has a share image, a canonical URL and structured data.

## 2026-09-13

- Maintainers can ask for their projects to be excluded (`[exclude]` in `scripts/config.toml`).
- The pipeline refuses to publish a run that lost most issues, which protects the lists from API outages.
- CI: tests on Python 3.11 to 3.13, Ruff, website script check, and Markdown link checking.
- Published the data format in [docs/data.md](docs/data.md).
- Projects directory: every tracked project with open newcomer issues, grouped by language.

## 2026-09-13 (initial release)

- Issue index for 30 languages and 12 topics, refreshed twice a day.
- Searchable website with filters for language, topic, label level and project rules.
- Nine-chapter contribution guide, glossary, and quickstarts for 14 languages.
