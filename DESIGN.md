# Open Source Radar design system

This is the single reference for how Radar looks and how a page is built. The site is static: plain
HTML, one shared stylesheet, vanilla JavaScript, no framework, no build step and no tracking. Pages
are either hand-written and committed (issues, for-you, first-pr, badge, contributor, 404) or rendered
from data by `scripts/radar.py render` (home, programs, welcoming, stats, beginner, events, learn,
resources, stories, community, the project pages under /p/ and the yearly report under /report/).

The feel we are after is a community noticeboard that is well kept: calm paper, dark ink, one green for
"go", one warm amber for "time is running", real names and faces, and dates you can trust. It should
read like a tool people use every week, not a landing page.

## Rules that do not bend

- No gradients, gradient text, glows, glossy blobs, pulsing dots or decorative animation.
- No emoji as labels or icons. Icons are small inline SVGs drawn with `currentColor`.
- No tracked uppercase micro-labels. Small labels are sentence case at `--step--1` in `--ink-3`.
- WCAG AA contrast in both themes (checked by `scripts/site_contrast.test.mjs`), visible focus on
  everything you can reach with the keyboard, and `prefers-reduced-motion` respected.
- Works at 320px wide (a small phone, or a laptop at 400% zoom) with no horizontal scroll, in every
  language. Test 320, 375, 768 and 1280.
- A page holds still while it loads. Anything a script will show is in the HTML from the start, in its final
  state (`html:not(.js) .thing { display: none; }` where it needs JavaScript), or has its height kept.
  `scripts/site_steady_load.test.mjs` checks the parts that used to move.
- Light and dark themes. The toggle sets `html[data-theme]`; without it the OS setting wins.
- Copy is plain and warm, written for a person starting out. No em dashes in UI strings. Never invent
  a fact: every number is computed from data at render time, or read from a verified JSON file that
  carries its source URL and the day it was checked.
- Fonts are self-hosted. No request to Google Fonts or any other third party on page load.

## Tokens

All tokens live at the top of `site/assets/style.css` in `:root` (light) and
`:root[data-theme="dark"]` (dark, also applied under `prefers-color-scheme: dark` unless the reader
picked light). Use the tokens; do not write raw colors in page CSS.

### Color

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#FBFAF8` | `#131311` | Page background |
| `--surface` | `#FFFFFF` | `#1A1A17` | Cards, inputs, panels |
| `--raised` | `#F3F1ED` | `#24231F` | Hover fill, quiet buttons, bars |
| `--sunken` | `#F6F5F2` | `#171714` | Wells, code, table stripes |
| `--ink` | `#1D1C19` | `#EDEBE6` | Body text, headings |
| `--ink-2` | `#53504A` | `#B6B2A9` | Secondary text, ledes |
| `--ink-3` | `#6B675F` | `#959188` | Meta, captions, placeholders (still AA on `--bg`) |
| `--line` | `#E9E7E3` | `#272724` | Dividers inside a block |
| `--line-2` | `#DDDAD4` | `#35342F` | Borders of cards, chips and quiet buttons |
| `--field-line` | `#8C8880` | `#6E6C65` | Borders of inputs, selects and text areas (3:1 on `--surface`, `--bg` and `--sunken`) |
| `--accent` | `#0C6A5B` | `#5CC2A6` | Primary buttons, links, today line, focus |
| `--accent-ink` | `#0A5A4D` | `#7FD3BB` | Accent text on light fills |
| `--accent-hover` | `#095346` | `#74CDB3` | Primary hover |
| `--on-accent` | `#FFFFFF` | `#0B1F1A` | Text on `--accent` |
| `--accent-soft` | `#E4F0EC` | `#1B2F29` | Selected chip, current nav, soft badges |
| `--time` | `#96520A` | `#E8A65A` | Deadlines within 14 days, countdowns |
| `--time-soft` | `#FAEFE0` | `#33281A` | Fill behind time tags (`.tag-time`) and the announcement date |
| `--danger` | `#A3341F` | `#F29A89` | Errors, "closed", destructive actions |
| `--danger-soft` | `#F8E3DD` | `#3A201B` | Error panels |
| `--focus` | `#0C6A5B` | `#7FD3BB` | Focus ring |

The older names (`--paper`, `--ink-soft`, `--rule`, `--teal`, `--teal-strong`, `--amber`,
`--amber-wash`, `--amber-ink`, `--warn`, `--warn-wash`) are aliases kept for the page styles written
before this system and for the contrast test. New CSS uses the names in the table.

Color carries meaning, so use it sparingly: green means "you can act", amber means "time matters",
red means "something is wrong". Everything else is ink on paper.

### Type

Two families, both under the SIL Open Font License, served from `site/assets/fonts/` with their
license files next to them:

- **Schibsted Grotesk** (variable, 400 to 900) for everything you read: headings, body, buttons,
  navigation. It is a news grotesk made for long reading on screens, it stays open and friendly at
  small sizes, and it holds up when set big and tight for display lines. One family keeps pages
  light (two subsets, about 66 KB) and keeps the voice consistent.
- **JetBrains Mono** for time, place and data: dates, countdowns, counts in tables, repository names,
  commands. Monospace figures line up in columns and make "this is a fact from the data" visible.

Both have local stand-ins scaled to the same width (`Radar Sans Fallback`, with a bold face of its own, and
`Radar Code Fallback`), so lines break in the same places and text barely moves when the web font
arrives. Scripts the two families do not cover (Bengali, Hindi, Thai,
Japanese, Korean, Chinese, Cyrillic) fall through to the system font stack.

Schibsted's tabular figures make commas and periods very wide, so do not set
`font-variant-numeric: tabular-nums` on proportional text. Use it only on mono text and in tables.

| Token | Size | Role class | Use |
|---|---|---|---|
| `--step--2` | 13px | | Legal lines, tiny captions |
| `--step--1` | 14.5px | `.meta`, `.note` | Meta lines, labels, tags |
| `--step-0` | 16px | body | Body text |
| `--step-1` | 18px | `.lede`, `.h4` | Ledes, list titles |
| `--step-2` | 21px | `.h3` | Card and block titles |
| `--step-3` | 28 to 38px | `.h2` | Section titles |
| `--step-4` | 36 to 52px | `.page-title` | Inner page titles |
| `--step-5` | 40 to 62px | `.display` | The home hero only |

Headings use weight 600 with negative tracking that grows with size (`-0.008em` at `.h3`,
`-0.02em` at `.display`), and normal tracking for Chinese, Japanese, Korean, Hindi, Bengali and Thai. Body line height is 1.6, headings 1.1 to 1.25. Keep measure under about 68
characters for running text (`max-width: 40rem` on ledes and paragraphs).

A two-part heading is common: the first part in `--ink`, the second in `--ink-2` inside
`<span class="muted">`. It says what the section is and then why it matters, without a subtitle line.

### Space, size and shape

- A 4px grid: `--space-1` (4px) through `--space-16` (64px). Use the tokens, not raw pixel values.
- Sections are separated by `--section`: 6rem on wide screens, 5rem from 64rem down, 4rem from 40rem down.
- Content width is `--wrap` (75rem). Gutters are `--gutter`: 2rem, then 1.5rem (64rem down), then 1.25rem (40rem down).
  Every block on a page starts on the same left edge: put it in `.wrap`, and if it needs a narrower
  measure, cap the children (`> :not(.next) { max-width: … }`) instead of centering a narrow column.
- Radius: `--radius-s` 6px (chips, tags, small buttons), `--radius` 10px (buttons, inputs, cards),
  `--radius-l` 16px (panels), `--radius-xl` 20px (large feature blocks). No full pills on text.
- Shadows: `--shadow-1` for resting cards in light mode, `--shadow-2` for menus and popovers. Dark mode
  drops `--shadow-1` and leans on borders.
- The header is pinned, so anything else that sticks, and any jump to a place on the page, stops below it:
  count from `--header-h` (`top: calc(var(--header-h) + var(--space-6))`), never from `top: 0`. `site.js` keeps
  the value right where long labels wrap the nav. Scroll the page before you call it done: a bar that slides
  under the header looks fine at the top. `scripts/site_steady_scroll.test.mjs` checks every sticky rule.
- The filter bar on /issues/ is pinned only from 72rem wide and 45rem tall up. Elsewhere it scrolls away.
- Tap targets are at least 44px tall: buttons, inputs and timeline rows are 2.75rem, menu and What next rows 3rem.
  A small control inside text (a tick box, a link icon, a fold summary) gets at least 24px from padding, and a
  negative margin takes the padding back, so the text around it stays where it is.

### Motion

- One easing curve: `--ease` = `cubic-bezier(0.22, 1, 0.36, 1)`.
- Durations: 120 to 160ms for hover and press, 200 to 300ms for menus opening, never longer than 400ms.
- Motion explains a change (a menu opens, a row arrives). Nothing loops and nothing moves on its own.
- Wrap any entrance animation in `@media (prefers-reduced-motion: no-preference)`. The global
  reduced-motion block at the end of `style.css` turns transitions off for everyone who asks.

## Components

All in `site/assets/style.css` unless noted.

- **Buttons**: `.btn` with `.btn-primary` (green fill, one per view) or `.btn-quiet` (raised fill).
  `.btn-sm` for dense rows. `.icon-button` is a 40px square for header tools. Links that lead
  somewhere use `.arrow-link` (text plus an arrow icon that nudges 2px on hover).
- **Inputs**: `.input` and `.select`, or any `input`/`select` inside `.field`. Every select gets the same
  chevron. Labels sit above the control, never only a placeholder.
- **Chips and tags**: `.chip` is a filter you can press (`aria-pressed` or a link), grouped in `.chips`.
  Where you can pick several (the languages on `/session/`), each chip is a `label.chip` around a real
  checkbox, inside a `fieldset` with a `legend`: the tick shows the choice. A chip with nothing behind it
  right now stays in place, switched off (`.is-off`), so the others don't move when the data arrives.
  `.tag` is a static label; `.tag-online` and `.tag-expected` are the two variants. `.lang-dot` is the
  small language color dot.
- **Section scaffolding**: `.section` (vertical rhythm), `.section-head` (title plus optional
  `.arrow-link` on the right, wraps on phones), `.page-head` (the `h1.page-title` and `.lede` every
  inner page starts with, from `common.page_head()`), `.list-title` (a small heading with an "all" link).
- **Dates**: `time.countdown[data-countdown]` gets "in 5 days" in the reader's language and turns amber
  (`.is-soon` on its parent) inside 14 days. Any element with `data-until="YYYY-MM-DD"` hides itself in
  the browser once that day has passed in the reader's time zone (`site.js fillDates`). Use both on
  everything dated, so past events and deadlines drop off without a rebuild.
- **Timeline**: `.gantt` from `scripts/pages/timeline.py` (`gantt_html()`), one row per program, bars for
  windows (solid when confirmed, dashed outline `.is-expected` when expected), a today line, and the next
  date as text. Below 45rem only the text remains. Every bar has a text equivalent for screen readers.
- **Empty and in-progress states**: `.empty-state` for "nothing matches" (say why and what to try), and
  `.scaffold` for a section that is still being built (one honest line and links to pages that are ready).
- **Chrome** (stamped by `scripts/chrome.py`, styled at the end of `style.css`):
  - Announcement bar: the next real, confirmed deadline from `data/deadlines.json`, picked in the browser
    by `site.js pickDeadline` (closing dates first, expected dates never). Its place is held from the first
    paint and it is one height per screen width with any message, so nothing below it moves when the line
    arrives. With nothing to show it takes no space.
    It is a `<section>` named by `announce.label`, so it is a landmark of its own above the header.
  - Header: brand, the eight section links (Find issues, Learn, Events, Programs, Resources, Stories,
    Community, For maintainers), the theme button, then tools (tracked count, Star). The current section
    gets `aria-current="page"` on its own page and `aria-current="true"` on pages inside it. Below 75rem
    the links and the theme button fold into a Menu panel (`aria-expanded`, Escape closes and returns
    focus, and it closes when focus leaves the header). The panel is never taller than the screen under the
    header and scrolls inside. Star is a real button at every width: star glyph, the word "Star" and the live count (the count
    drops below 40rem). On phones and with the full nav, the tracked link is its icon and count; the brand
    shortens to "Radar" where the phone row would not fit. In locales with long labels the links wrap to a
    second line rather than run under the tools.
  - English for now: the line a reader gets on a page that isn't translated yet. It sits below the header in
    the look of the announcement bar and scrolls away with the page; only the header itself stays pinned.
  - Keyboard: a menu closes when focus moves past it, and an action that removes the element with focus hands
    focus to something next to it (the list, the first step), never back to the top of the page. Check menus
    by mouse and tap in WebKit too: Safari focuses the area around a pressed button, not the button.
  - What next: the last block in `<main>` on every page except home, 2 to 4 rows that change with what
    the reader has done (tracking, merged, history).
  - Footer: an about line, a four-group site map and the meta line, plus the language picker.
- **Maker block**: `common.maker_block()`, "Who makes Radar", the last section on home, the first on
  /community/ and part of /about/. A 56px photo, the name, one line, the counts from `data/community.json`
  and two links. It stays English in every locale (`lang="en"`, no keys) so the page around it keeps its
  language. Keep it small: it is a maker's mark, Radar's pages stay about contributors.
- **Radar scope** (`scripts/scope.py`, `site/assets/css/scope.css`): Radar's signature, one blip per free
  beginner issue. Rings are age (7 days, 30 days, 90 days, a year, older, the middle is today), slices are
  the ten languages with the most free beginner issues plus "Other", larger green blips have a maintainer
  reply, the static sweep line and the amber middle come from the icon. Blip places are seeded by the issue
  URL, so the same data always draws the same picture; a blip moves outward as its issue ages and a little
  sideways when its slice grows or shrinks. On a page, `scope.figure()` gives the dial as inline SVG (slices
  are links, each named by its `<title>`; on home only the slices without a language chip are tab stops) and
  a caption with the same facts in words; it stays English (`lang="en"`, no keys) like the maker block. The
  viewBox ends at the outer labels, so the dial starts on the page's left edge. The sweep trail is neutral
  grey, since an accent tint means a hovered slice. Below 40rem the label margin is cropped, the slice names
  move inside the rim and the language chips move up to just under the dial. `radar.py render` also writes `site/scope.svg` and `site/scope-dark.svg`
  (1200×630, colors written in) for the README and for anyone who embeds it; refresh.yml commits them with
  the data. `site/assets/og-scope.png` is the same picture without counts, the share image of the beginner
  pages and /stats/; it is made by hand with `python3.12 scripts/radar.py og-scope` (headless Chrome), since
  CI renders no images, and it never goes stale because it states no number.
- **Headline numbers**: every count of issues or projects a page, the README, `llms.txt`, a feed or a link
  preview prints comes from `radar.headline_numbers()` (passed to pages as `ctx.headline`) and is worded
  with `common.headline_sentence()` / `common.headline_paragraph()`. /about/ says what each one counts.
  `scripts/test_headline.py` renders a site and fails if two surfaces print different figures.
- **Home only** (`site/assets/css/home.css`): hero with the contributor crowd and the "your seat" tile,
  the GitHub match form, the four doors, the Radar scope with the language chips, what's on (events and the
  compact timeline), the five-step path, fresh issues, stories, community bars and wall, and the resource chips.

- **Project pages** (`scripts/pages/projects.py`, `site/assets/css/projects.css`): /p/<owner>/<repo>/ for
  every project with a free beginner issue, plus the /p/ list. English only, no page script. Facts sit on
  hairlines with mono figures; the README card is `site/cards/<owner>/<repo>.svg`, built like the badges
  (static SVG, its own light and dark colors, a card for every name in `data/badges.json` so an embedded
  card never breaks). The card never shows a zero: with no merged outside pull request to time it shows
  help wanted issues or the last commit. Snippets get Copy buttons from `site.js` (`data-copy-from`).
  Keep these pages lean: there are hundreds of them.
- **Add your project** (`scripts/pages/add.py`, `site/assets/css/add.css`, `site/assets/add.js`): /add/,
  English only. A check in the browser, then the line for added-projects.txt. The rows are the ones of the
  issue check on /badge/ (`.issue-check-*`), what is missing first. The sentences and the limits come from
  `radar.listing_rules()`, so a change there reaches the page, the pull request check and the refresh.
- **Stalled pull requests** (`render_adopt_page` in `scripts/radar.py`, `site/assets/css/adopt.css`,
  `site/assets/adopt.js`): /adopt/, English only. The list comes first: the filter shows without
  scrolling at 375x812, the filter and the first row at 1280x800. What to do before taking one over sits
  in a sticky column beside the list, and after it below 64rem, where the lede links to it. One shared
  issue row per project, without the owner logo: its first pull request, and the next four in the row's
  fold. The first tag says why the pull request is listed. Requested changes and labels come before
  "Project replied last", in a project and in a language, each longest quiet first. A language with both
  has two lists with one line between them, so a list holds only rows. The note above the list says what
  "Project replied last" asks of the visitor, in every language. Pull requests for the same issue are one
  row that names the others. The language filter is the one from /welcoming/ and keeps its choice in
  `?language=`. The comment to post gets its Copy button from `site.js`. Projects asking for maintainers
  are a second list of the same rows. Class names start with `adopt-`, never `ad-`: ad blockers hide
  `.ad-row` and `.ad-comment`.
- **Yearly report** (`scripts/pages/report.py`, `site/assets/css/report.css`, `site/assets/report.js`):
  /report/<year>/, linked from the footer and /stats/, not the main nav. One series per chart in the
  accent, "other" in ink-3, every chart with a table, a CSV and a PNG drawn again from the numbers.
- **Merge card** (`site/assets/merge-card.js`): on /first-pr/ and /contributor/. The browser asks the
  GitHub API; the card only says "first" when GitHub shows no earlier merged pull request. It draws from
  the light or dark tokens (the page's theme until the visitor picks one), keeps the address clear of the
  rings, and shortens a long repository name before it ever drops the pull request number.
- **Open source CV** (`site/contributor/index.html`, `site/assets/contributor.js`,
  `site/assets/css/contributor.css`): /contributor/?u=<login>, an account's public pull requests merged
  outside that account on one page. One sentence of facts leads, then the projects: no wall of totals, and
  no scores, ranks or streaks for people. A number that could be too low is left out: no stars or languages
  above the list while GitHub's facts are missing for one project, no year when it isn't certain. A project
  is a row (most stars first) with `Member`, `Collaborator` and `On Radar` chips and its pull requests
  folded in a `<details>`. The month bars are one series in the accent with the same numbers in a table. A
  script in the head sets `html[data-cv]` before first paint, so a link with `?u=` never flashes the form
  and the page keeps its place while GitHub answers, and keeps a page about one account (`?u=`, `?pr=`) out
  of search. What was looked up is kept for the tab only. Print drops the site's chrome, writes the
  addresses out and fits one A4 sheet for most accounts.

## Adding or building a page

Each hub section is one Python module, one CSS file and one strings file. The five scaffolds (events,
learn, resources, stories, community) already exist; a page builder replaces the scaffold body.

1. **Renderer**: `scripts/pages/<slug>.py`, registered in `MODULES` in `scripts/pages/__init__.py`
   (before `home`, which goes last so it can link what exists). It defines:

   ```python
   SLUG = "events"
   TITLE = "Events and sessions"
   LEDE = "Conferences, sprints and online calls where you can meet the people behind a project."

   def render(ctx: common.Context) -> bool:
       """Write site/<slug>/index.html (and site/data/<slug>.json if the browser needs it)."""
       items = ctx.data("events", [])            # data/events.json, or [] if missing
       ctx.write_site_data("events", items)      # site/data/events.json, compact
       body = [*common.page_head(TITLE, LEDE, title_key=f"{SLUG}.title", lede_key=f"{SLUG}.lede"), ...]
       ctx.write_page(SLUG, common.document(
           slug=SLUG, title=TITLE, description="...", body=body,
           section="events",        # which nav entry is current (see SECTIONS in chrome.py)
           next_kind="events",      # which What next rows to show (NEXT in chrome.py)
           css="events",            # links assets/css/events.css
           i18n="events",           # links assets/i18n/pages/events.js
       ))
       return True                   # False if there was nothing to write
   ```

   `ctx.today` is the scan day (from the data, not the wall clock), so the same data always renders the
   same page. Filter past dates with it at render time, and put `data-until` on dated rows so the
   browser drops them later. `ctx.programs`, `ctx.issues` and `ctx.repositories` hold the core data;
   `common.upcoming_events()` and `common.program_milestones()` are shared helpers. Escape every value
   with `common.esc()` and format counts with `common.num()`.

   The scaffold content sits between `<!-- content:<slug> -->` and `<!-- /content:<slug> -->`; replace
   the `common.scaffold(...)` call with your own body lines.

2. **Styles**: `site/assets/css/<slug>.css`, loaded only on that page. Use the tokens and the shared
   components first; page CSS is for layout that only this page has. Prefix classes with the page
   (`.ev-row`, `.st-card`) when they could collide.

3. **Strings**: `site/assets/i18n/pages/<slug>.js`, one table per locale for all 17 locales:

   ```js
   // Strings for /events/ (scripts/pages/events.py), in all 17 locales.
   (globalThis.RadarI18nPages = globalThis.RadarI18nPages || []).push({
     en: { "events.title": "Events and sessions", ... },
     bn: { ... }, de: { ... }, es: { ... }, fr: { ... }, hi: { ... }, id: { ... }, it: { ... },
     ja: { ... }, ko: { ... }, pl: { ... }, pt: { ... }, th: { ... }, tr: { ... }, uk: { ... },
     vi: { ... }, zh: { ... },
   });
   ```

   Keys are `<slug>.<name>` and must not repeat a core key. In the HTML, mark text with
   `data-i18n="key"` (text), `data-i18n-html` (allows `<b>`, `<a>`), `data-i18n-aria-label`,
   `data-i18n-placeholder`, and pass numbers from the data with
   `data-i18n-values='{"n":"1,795"}'` so `{n}` in every translation shows the real count. The English
   text in the HTML must match the `en` entry. If a locale lacks any key of the page, the whole page
   stays English rather than mixing languages. Strings shared by every page (nav, footer, scaffold)
   live in `site/assets/i18n.js` (English) and `site/assets/i18n/<locale>.js`; only the reader's
   locale file is loaded.

4. **Data**: verified data goes in `data/<name>.json` with a `url` (or `story_url`) and a `checked`
   (or `last_checked`) day on every entry, and `status: "confirmed" | "expected"` on anything dated.
   `scripts/test_hub_data.py` checks these rules; add a test class there for a new file. Pages that do
   not need `issues.json` must not load it.

5. **Chrome**: a new section needs a `Dest` and an entry in `NAV`/`SECTIONS`/`NEXT` in
   `scripts/chrome.py`, keys `nav.<slug>` and `go.<slug>Why` in every locale, and a row in the footer
   group it belongs to. Run `python scripts/radar.py chrome` to restamp committed pages.

6. **Tests**: Python tests are `scripts/test_*.py` (found by `unittest discover`). Browser and page tests
   are `scripts/*.test.mjs`; CI runs them all with `node --test scripts/*.test.mjs` after a render, so a
   new file is picked up without a workflow change. Generated pages exist only after
   `python scripts/radar.py render`.

## Checks before you push

```sh
python3.12 -m unittest discover scripts
python3.12 scripts/radar.py render
python3.12 scripts/radar.py chrome --check && git diff --exit-code -- site/
for f in site/assets/*.js site/assets/i18n/*.js site/assets/i18n/pages/*.js; do node --check "$f"; done
node --test scripts/*.test.mjs
uvx ruff@0.17.1 check scripts && uvx ruff@0.17.1 format --check scripts
```

Then look at the page at 375 and 1280 wide, in light and dark, with the keyboard only, and once with
reduced motion turned on.
