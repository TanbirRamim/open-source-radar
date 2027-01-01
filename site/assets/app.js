// Open Source Radar: client-side filtering over data/issues.json. No build step, no dependencies.
(() => {
  "use strict";

  const { locale, t } = window.RadarI18n;
  // The list lives at /issues/, one folder down; <html data-root="../"> says how far the site root is,
  // so data files and links to other pages resolve the same from any folder.
  const ROOT = (typeof document !== "undefined" && document.documentElement?.dataset?.root) || "";
  const fromRoot = (href) => (/^(?:[a-z]+:|\/|\?|#)/i.test(href) ? href : ROOT + href);
  // Glossary in the visitor's language when the guide has one, else English.
  const GLOSSARY_FOLDERS = { bn: "bn", es: "es", hi: "hi", pl: "pl", pt: "pt-BR" };
  const GLOSSARY_URL = "https://github.com/TanbirRamim/open-source-radar/blob/main/guide/" +
    (GLOSSARY_FOLDERS[locale] ? `${GLOSSARY_FOLDERS[locale]}/` : "") + "glossary.md";
  const { signals: pickSignals, bestBets, byScore, byWelcoming, hasWelcomeScores, demoteStalled, mergesFast, isWelcoming, smallProject, keepsContributors, anyKeepsContributors, mergeSpeed, isDocsIssue, manyAttempts, teamFirst } = window.RadarPick;
  const PAGE_SIZE = 50;
  const CONTRIBUTING_PATHS = new Set([
    "CONTRIBUTING.md",
    ".github/CONTRIBUTING.md",
    "docs/CONTRIBUTING.md",
    "CONTRIBUTING.rst",
  ]);
  const BEGINNER_LABEL = 'label:"good first issue"';
  const MAX_LABELS = 5;
  // The level pill already says these, so the label list skips them.
  const LEVEL_LABELS = new Set(["good first issue", "help wanted"]);
  const form = document.getElementById("filters");
  const originalTitle = document.title;
  // Leading GitHub shortcodes such as ":memo: " are dropped, as _display_title in
  // scripts/radar.py drops them on the static pages. A title that is only a shortcode is kept.
  const LEADING_SHORTCODES = /^(?::[a-z0-9_+-]+:\s+)+/;
  function displayTitle(title) {
    const collapsed = title.split(/\s+/).filter(Boolean).join(" ");
    return collapsed.replace(LEADING_SHORTCODES, "") || collapsed;
  }
  const list = document.getElementById("issue-list");
  const template = document.getElementById("issue-template");
  const summary = document.getElementById("summary");
  const empty = document.getElementById("empty");
  const emptyHintsWrap = document.getElementById("empty-hints");
  const emptyHints = document.getElementById("empty-hints-list");
  const FILTER_KEYS = ["q", "language", "topic", "level", "kind", "activity", "rules", "signal", "repo"];
  const NON_CODE_KINDS = new Set(["docs", "translation", "design", "accessibility", "tests"]);
  const more = document.getElementById("more");
  const moreButton = document.getElementById("more-button");
  const queryText = document.getElementById("query-text");
  const queryLink = document.getElementById("query-link");
  const queryCopy = document.getElementById("query-copy");
  const queryCopyStatus = document.getElementById("copy-status");
  const shareView = document.getElementById("share-view");
  const shareLink = document.getElementById("share-link");
  const shareStatus = document.getElementById("share-status");
  const updated = document.getElementById("updated");
  const listChecked = document.getElementById("list-checked");
  const languageFeed = document.getElementById("language-feed");
  const languageFeedLink = document.getElementById("language-feed-link");
  const languageQuickstart = document.getElementById("language-quickstart");
  const languageQuickstartLink = document.getElementById("language-quickstart-link");
  const languageQuickstartSeparator = document.getElementById("language-quickstart-separator");
  const topicFeed = document.getElementById("topic-feed");
  const topicFeedLink = document.getElementById("topic-feed-link");
  const repoCard = document.getElementById("repo-card");
  const startForm = document.getElementById("start-form");
  const startList = document.getElementById("start-list");
  const startEmpty = document.getElementById("start-empty");
  const hiddenReposNote = document.getElementById("hidden-repos");
  const hideStatus = document.getElementById("hide-status");
  const hiddenReposText = document.getElementById("hidden-repos-text");
  const hiddenReposList = document.getElementById("hidden-repos-list");
  const savedUnlistedNote = document.getElementById("saved-unlisted");
  const savedUnlistedText = document.getElementById("saved-unlisted-text");
  const savedCopy = document.getElementById("saved-copy");
  const savedCopyButton = document.getElementById("saved-copy-button");
  const savedCopyStatus = document.getElementById("saved-copy-status");
  const savedOption = form.elements.signal.querySelector('option[value="saved"]');
  // Saved issues currently listed, in list order, for the "copy as checklist" button.
  let savedListed = [];

  // Projects someone hid stay hidden on this device only (localStorage), so there's nothing to sign in to.
  const HIDDEN_KEY = "radar-hidden-repos";
  function loadHidden(storage) {
    try {
      const names = JSON.parse(storage.getItem(HIDDEN_KEY) || "[]");
      return new Set(Array.isArray(names) ? names.filter((name) => typeof name === "string") : []);
    } catch (e) {
      return new Set();
    }
  }
  function saveHidden(storage, hidden) {
    try {
      if (hidden.size) storage.setItem(HIDDEN_KEY, JSON.stringify([...hidden].sort()));
      else storage.removeItem(HIDDEN_KEY);
    } catch (e) { /* storage unavailable */ }
  }
  // Saved issues are a per-device bookmark list keyed by issue URL; "Saved issues" in Signals shows them.
  const SAVED_KEY = "radar-saved-issues";
  function loadSaved(storage) {
    try {
      const urls = JSON.parse(storage.getItem(SAVED_KEY) || "[]");
      return new Set(Array.isArray(urls) ? urls.filter((url) => typeof url === "string") : []);
    } catch (e) {
      return new Set();
    }
  }
  function saveSaved(storage, saved) {
    try {
      if (saved.size) storage.setItem(SAVED_KEY, JSON.stringify([...saved].sort()));
      else storage.removeItem(SAVED_KEY);
    } catch (e) { /* storage unavailable */ }
  }
  // Saved issues as a Markdown task list, to paste into a note, a gist or your own issue tracker.
  // Brackets in titles are escaped so a title like "[docs] fix" can't break the link.
  function savedMarkdown(issues) {
    return issues
      .map((issue) => `- [ ] [${displayTitle(issue.title).replace(/[[\]\\]/g, "\\$&")}](${issue.url}) (${issue.repo})`)
      .join("\n");
  }

  function staleSaved(saved, issues) {
    if (!saved || !saved.size) return [];
    const listed = new Set((issues || []).map((issue) => issue.url));
    return [...saved].filter((url) => !listed.has(url));
  }
  function siteStorage() {
    try { return window.localStorage; } catch (e) { return null; }
  }
  // One soft star note, only after someone saves an issue (so they are actually using Radar). Hiding a
  // project is them turning something down, so it doesn't ask. It shows once per browser, ever. The line
  // at a first merge (merge card and tracker) has a key of its own in site.js, so this note can't use it up.
  function claimStarNudge(storage) {
    return Boolean(window.RadarChrome?.claimStarNudge?.(storage));
  }
  const tracker = window.RadarTracker;
  let hiddenRepos = loadHidden(siteStorage());
  let savedIssues = loadSaved(siteStorage());
  let trackedIssues = tracker ? tracker.load(siteStorage()) : {};
  // Each card's track controls redraw when another tab (like /first-pr/) changes the list.
  const trackRenderers = new WeakMap();
  if (tracker) {
    window.addEventListener("storage", (event) => {
      if (event.key !== null && event.key !== tracker.KEY) return;
      trackedIssues = tracker.load(siteStorage());
      document.querySelectorAll(".track-controls").forEach((node) => trackRenderers.get(node)?.());
    });
  }

  const TRACKER_STATUS_FALLBACKS = {
    tracked: "Tracking",
    claimed: "Claimed",
    forked: "Forked",
    pr: "PR opened",
    merged: "Merged",
    done: "Done",
  };
  function trackerText(key, fallback, vars) {
    const translated = t(key, vars);
    return translated === key ? fallback : translated;
  }
  function trackerStatusLabel(status) {
    return trackerText(`tracker.status.${status}`, TRACKER_STATUS_FALLBACKS[status] || status);
  }

  // The Saved issues option shows how many issues are bookmarked, e.g. "Saved issues (3)",
  // and stays plain when there are none.
  // The count uses the locale's digits, like the other counts on the page.
  // Beginners often don't know what to write to ask for an issue. Kept in English on purpose:
  // it's posted on the project's issue, where English is the common language.
  function claimComment(issue, repo) {
    // The guide (07-communication.md, "Claiming an issue") says to show a plan, not to ask to be
    // assigned, so the comment leaves room for one and asks whether anyone else is on it.
    // The bracket is plainly unfinished, so nobody posts it as is; the "copied" note says to fill it in.
    const lines = ["Hi! I'd like to work on this. My plan: [one line on what you'll change]."];
    const guide = repo && contributingPath(repo);
    if (guide) lines.push(`I'll read ${guide} first.`);
    lines.push("Is anyone else on it?");
    return lines.join(" ");
  }

  // Radar's own page for a project (scripts/pages/projects.py folder()): lowercase, and a "~" before a
  // name that starts with a dot, since Pages leaves out dot files. Only projects with a free beginner
  // issue have one.
  function projectPagePath(name) {
    const [owner, repo, extra] = String(name || "").toLowerCase().split("/");
    if (extra !== undefined || !/^[a-z0-9-]+$/.test(owner || "") || !/^[a-z0-9._-]+$/.test(repo || "") || /^\.+$/.test(repo)) return null;
    return `p/${owner}/${repo.startsWith(".") ? "~" : ""}${repo}/`;
  }
  let beginnerRepoSet = null;
  function hasProjectPage(name) {
    if (!beginnerRepoSet) beginnerRepoSet = new Set((data?.issues || []).filter((issue) => issue.level === "beginner").map((issue) => issue.repo));
    return beginnerRepoSet.has(name) && projectPagePath(name) !== null;
  }

  // GitHub's fork page: the usual next step once a maintainer assigns the issue.
  function forkUrl(repo) {
    return `${repo.url}/fork`;
  }

  function savedCountLabel(count) {
    return count > 0 ? t("filters.savedCount", { n: numberFormat.format(count) }) : t("filters.saved");
  }
  function updateSavedOption() {
    savedOption.textContent = savedCountLabel(savedIssues.size);
  }

  // Issues opened after the visitor's last look get a "New since your last visit" chip. The
  // baseline sticks until the data date changes, so reloading the same day keeps the chips.
  const SEEN_KEY = "radar-last-seen";
  const SINCE_KEY = "radar-new-since";
  const DAY = /^\d{4}-\d{2}-\d{2}$/;
  function newSince(storage, generatedAt) {
    const today = String(generatedAt || "").slice(0, 10);
    if (!storage || !DAY.test(today)) return null;
    try {
      const seen = storage.getItem(SEEN_KEY);
      let since = storage.getItem(SINCE_KEY);
      if (!DAY.test(seen || "")) {
        since = null; // first visit: nothing to compare against yet
        storage.removeItem(SINCE_KEY);
      } else if (seen < today) {
        since = seen;
        storage.setItem(SINCE_KEY, since);
      }
      storage.setItem(SEEN_KEY, today);
      return DAY.test(since || "") ? since : null;
    } catch (e) {
      return null;
    }
  }
  let sinceDate = null;

  let data = null;
  let filtered = [];
  let shown = 0;
  let previousQueryTerms = new Set();

  const numberFormat = new Intl.NumberFormat(locale);
  const compact = new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 });
  updateSavedOption();
  // i18n.js keeps what a script has written, so these are written again once the reader's language is in.
  document.addEventListener?.("radar:i18n-ready", () => {
    updateSavedOption();
    if (!loadFailed.hidden) summary.textContent = t("load.error");
  });

  // The theme toggle, the phone menu and Back to top are in site.js, shared by every page.

  // ---- Star count in the header (best effort: hidden when the API is unavailable) ------------

  // The count comes from data/issues.json (radar_stars, written by the refresh), so the page makes
  // no extra API call. Older data without it keeps the plain "Star" link.
  function showRepoStars(count) {
    if (typeof count !== "number" || !Number.isFinite(count) || count < 0) return;
    document.getElementById("repo-stars").textContent = compact.format(count);
  }

  // ---- Season banner: the most pressing program in data/programs.json -----------------------

  // The render writes data/programs.json next to issues.json, and pickSeason in programs.js picks
  // an open or soon-opening program marked banner: true, so a new season needs a data change, not
  // a code change. Any failure, or nothing to show, leaves the banner hidden.
  const NAME_MARK = "\uE001";
  function seasonLink(href, text) {
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.textContent = text;
    return anchor;
  }
  async function showSeasonBanner() {
    const banner = document.getElementById("season-banner");
    const programs = window.RadarPrograms;
    if (!banner || !programs) return;
    let list;
    try {
      const response = await fetch(fromRoot("data/programs.json"), { cache: "no-cache" });
      if (!response.ok) return;
      list = await response.json();
    } catch (error) {
      return;
    }
    const pick = programs.pickSeason(Array.isArray(list) ? list : [], programs.todayNumber());
    if (!pick) return;
    const message = programs.seasonMessage(pick, locale);
    // The program name becomes a link to its card, wherever the translation puts {name}.
    const [before, ...after] = t(message.key, { ...message.values, name: NAME_MARK }).split(NAME_MARK);
    const parts = [before, seasonLink(fromRoot(message.href), message.name), after.join(message.name), " "];
    if (message.prepare) parts.push(seasonLink(fromRoot(message.prepare.href), t(message.prepare.key)), " · ");
    parts.push(seasonLink(fromRoot("programs/"), t("season.all")));
    banner.replaceChildren(...parts);
    banner.hidden = false;
  }
  showSeasonBanner();

  // ---- Helpers -----------------------------------------------------------------------------

  function daysAgo(isoDate) {
    const days = Math.floor((Date.now() - new Date(isoDate + "T00:00:00Z").getTime()) / 86400000);
    if (days <= 0) return t("time.today");
    if (days === 1) return t("time.yesterday");
    if (days < 60) return t("time.days", { count: numberFormat.format(days), n: days });
    if (days >= 365) {
      const years = Math.floor(days / 365);
      return t(years === 1 ? "time.year" : "time.years", { count: numberFormat.format(years), n: years });
    }
    const months = Math.min(11, Math.round(days / 30));
    return t("time.months", { count: numberFormat.format(months), n: months });
  }

  // Exact day for the tooltip on relative dates ("3 days ago" -> "Nov 29, 2026").
  function exactDate(isoDate) {
    const loc = /^en\b/i.test(locale) ? "en-GB" : locale;
    return new Date(isoDate + "T00:00:00Z").toLocaleDateString(loc, { dateStyle: "medium", timeZone: "UTC" });
  }

  function setAgo(element, isoDate, text) {
    element.textContent = text;
    element.dateTime = isoDate;
    element.title = exactDate(isoDate);
  }

  // How old the data is ("5 hours ago"), translated by Intl.RelativeTimeFormat with the page locale.
  // Under a minute, or a clock up to ten minutes behind, reads as "this minute". With a clock further
  // behind no age would be true: that gives "", like an invalid date, and only the date is shown.
  function dataAge(isoDate, now = Date.now()) {
    const minutes = Math.floor((now - Date.parse(isoDate)) / 60000);
    if (Number.isNaN(minutes) || minutes < -10) return "";
    if (minutes < 1) return new Intl.RelativeTimeFormat(locale, { numeric: "auto" }).format(0, "minute");
    const rtf = new Intl.RelativeTimeFormat(locale, { numeric: "always" });
    if (minutes < 60) return rtf.format(-minutes, "minute");
    if (minutes < 24 * 60) return rtf.format(-Math.floor(minutes / 60), "hour");
    return rtf.format(-Math.floor(minutes / (24 * 60)), "day");
  }

  // Footer sentence with only the date inside a <time>, like updated_time in scripts/radar.py.
  // The translated text is split at the {date} placeholder, so no string is parsed as HTML.
  const DATE_MARK = "\uE000";
  function setUpdated(element, isoDate, dateText) {
    const text = t("footer.updated", { date: DATE_MARK });
    const at = text.indexOf(DATE_MARK);
    const parsed = Date.parse(isoDate);
    // A missing or broken generated_at would give an invalid datetime attribute, so keep plain text then.
    if (at < 0 || Number.isNaN(parsed)) {
      element.textContent = text.replaceAll(DATE_MARK, dateText);
      return;
    }
    const exact = new Date(parsed).toLocaleString(locale, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
    });
    const time = document.createElement("time");
    time.dateTime = isoDate;
    time.textContent = dateText;
    const age = dataAge(isoDate);
    time.title = age ? `${exact} UTC (${age})` : `${exact} UTC`;
    element.replaceChildren(text.slice(0, at), time, text.slice(at + DATE_MARK.length).replaceAll(DATE_MARK, dateText));
  }

  // Put "(5 hours ago)" right after the date, wherever the translation puts {date}. Most
  // translations write "{date} UTC", so "UTC" stays with the date: "Dec 2, 2026 UTC (5 hours ago)".
  // Where UTC is glued to a word ("UTC-তে", "UTCに") the hint goes straight after the date. Without
  // a <time> element (broken generated_at) it goes at the end. It is its own element so that a tab
  // left open can keep it current.
  const AFTER_DATE_UTC = /^\s*UTC(?=[\s.,;:!?。]|$)/;
  function addAgeHint(element, age) {
    const hint = document.createElement("span");
    hint.className = "age-hint";
    hint.textContent = ` (${age})`;
    const time = element.querySelector("time");
    if (!time) {
      element.append(hint);
      return;
    }
    const next = time.nextSibling;
    const utc = next && next.nodeType === Node.TEXT_NODE ? AFTER_DATE_UTC.exec(next.data) : null;
    if (utc) {
      next.splitText(utc[0].length);
      next.after(hint);
    } else {
      time.after(hint);
    }
  }

  // Recomputed, not frozen at load: the page can sit in a tab for hours. The hover title on the
  // date carries the same age, so it is refreshed too.
  function refreshAgeHint(element, isoDate) {
    const age = dataAge(isoDate);
    if (!age) return;
    const hint = element.querySelector(".age-hint");
    if (hint) hint.textContent = ` (${age})`;
    const time = element.querySelector("time");
    if (time) time.title = time.title.replace(/\([^()]*\)$/, `(${age})`);
  }

  // The schedule has a slot every half hour (refresh.yml), so a last check older than 6 hours means
  // many runs in a row failed or never started. A missing or broken time gives no warning instead of
  // a wrong one.
  const STALE_AFTER_MS = 6 * 60 * 60 * 1000;
  function isStale(isoDate, now = Date.now()) {
    const at = Date.parse(isoDate);
    return !Number.isNaN(at) && now - at > STALE_AFTER_MS;
  }

  // "Last checked against GitHub 40 minutes ago." above the list: the footer says the same, but it is a
  // long way from the cards. The age sits in a <time> that carries the exact moment. The translated
  // sentence is split at {age}, so no string is parsed as HTML. Called again every minute, so a tab
  // left open keeps the age current and gets the stale note when the data in it grows old; the line
  // is only rebuilt when what it says changes. When the clock here is too far behind for an age, it
  // gives the date.
  const AGE_MARK = "\uE001";
  function showChecked(element, isoDate, now = Date.now()) {
    if (Number.isNaN(Date.parse(isoDate))) return;
    const exact = new Date(isoDate).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
    const age = dataAge(isoDate, now) || `${exact} UTC`;
    const stale = isStale(isoDate, now);
    const said = `${age}|${stale}`;
    if (element.dataset.said === said) return;
    const time = document.createElement("time");
    time.dateTime = isoDate;
    time.textContent = age;
    time.title = `${exact} UTC`;
    const [before, ...after] = t("list.checked", { age: AGE_MARK }).split(AGE_MARK);
    const parts = [before, time, after.join(age)];
    if (stale) {
      const note = document.createElement("strong");
      note.className = "stale-note";
      note.textContent = t("footer.stale");
      parts.push(" ", note);
    }
    element.replaceChildren(...parts);
    element.dataset.said = said;
    element.hidden = false;
  }

  function pushedAgo(isoDate) {
    return daysAgo(isoDate).replace(t("time.updatedPrefix"), t("time.pushedPrefix"));
  }

  function readFilters() {
    const values = Object.fromEntries(new FormData(form).entries());
    values.q = (values.q || "").trim();
    return values;
  }

  function writeUrl(values) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(values)) {
      if (value && !(key === "sort" && value === "updated")) params.set(key, value);
    }
    const qs = params.toString();
    history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
  }

  // On phones the less common filters fold behind a toggle (CSS hides .field-advanced). The label
  // counts the folded filters that are set, so a shared link never hides an active filter silently.
  // Sort stays visible on phones, so it isn't counted here (the reset button still counts it).
  const moreFiltersButton = document.getElementById("more-filters");

  function advancedFilterCount(values) {
    return ["topic", "kind", "rules", "activity", "signal"].filter((key) => values[key]).length;
  }

  function updateMoreFilters(values = readFilters()) {
    if (!moreFiltersButton) return;
    const open = form.classList.contains("show-advanced");
    const count = advancedFilterCount(values);
    moreFiltersButton.setAttribute("aria-expanded", String(open));
    moreFiltersButton.textContent = open
      ? t("filters.fewer")
      : count ? t("filters.moreCount", { count: numberFormat.format(count), n: count }) : t("filters.more");
  }

  moreFiltersButton?.addEventListener("click", (event) => {
    const opened = form.classList.toggle("show-advanced");
    updateMoreFilters();
    // The fields open above the button, so Tab would walk away from them. A tap (detail is 1) keeps its
    // place: focus on a select can open the phone's own picker.
    if (opened && event.detail === 0) form.querySelector(".field-advanced select")?.focus();
  });

  function restoreFromUrl() {
    const params = new URLSearchParams(location.search);
    for (const element of form.elements) {
      if (element.name && params.has(element.name)) element.value = params.get(element.name);
    }
  }

  // ---- The query line ------------------------------------------------------------------------

  function githubQueryTerms(values) {
    const terms = ["is:issue", "is:open", "no:assignee", "-linked:pr"];
    if (values.level === "beginner") terms.push(BEGINNER_LABEL);
    if (values.level === "help-wanted") terms.push('label:"help wanted"');
    if (values.language) {
      const name = values.language.includes(" ") ? `"${values.language}"` : values.language;
      terms.push(`language:${name}`);
    }
    if (values.q) terms.push(values.q);
    return terms;
  }

  // GitHub issue search can't sort by project stars, open issue count or merge
  // speed, so those Radar sorts fall back to recently updated.
  const GITHUB_SORTS = {
    new: ["created", "desc"],
    quiet: ["comments", "asc"],
  };

  function githubSort(values) {
    return Object.hasOwn(GITHUB_SORTS, values.sort) ? GITHUB_SORTS[values.sort] : ["updated", ""];
  }

  function renderQuery(values) {
    const terms = githubQueryTerms(values);
    const current = new Set(terms);
    queryText.replaceChildren();
    terms.forEach((term, index) => {
      if (index) queryText.append(" ");
      const span = document.createElement("span");
      const colon = term.indexOf(":");
      if (colon > 0 && !term.startsWith('"')) {
        const key = document.createElement("span");
        key.className = "q-key";
        key.textContent = term.slice(0, colon + 1);
        span.append(key, term.slice(colon + 1));
      } else {
        span.textContent = term;
      }
      if (previousQueryTerms.size && !previousQueryTerms.has(term)) span.classList.add("q-new");
      queryText.append(span);
    });
    previousQueryTerms = current;
    const url = new URL("https://github.com/search");
    url.searchParams.set("q", terms.join(" "));
    url.searchParams.set("type", "issues");
    const [githubSortKey, githubOrder] = githubSort(values);
    url.searchParams.set("s", githubSortKey);
    if (githubOrder) url.searchParams.set("o", githubOrder);
    queryLink.href = url.toString();
  }

  // ---- Filtering -----------------------------------------------------------------------------

  function contributingPath(repo) {
    return CONTRIBUTING_PATHS.has(repo.contributing) ? repo.contributing : null;
  }

  // GitHub reports "NOASSERTION" when it can't tell the license; treat that as no license.
  function licenseName(repo) {
    return repo.license && repo.license !== "NOASSERTION" ? repo.license : "";
  }

  function topicTitle(slug) {
    const translated = t(`topic.${slug}`);
    return translated.startsWith("topic.") ? (data.topic_titles?.[slug] || slug) : translated;
  }

  function matchesRules(repo, rule) {
    const policy = repo.policy || {};
    if (rule === "contributing") return contributingPath(repo) !== null;
    if (rule === "no-ai-restriction") return policy.ai !== "restricted";
    if (rule === "no-cla") return !policy.cla;
    if (rule === "no-dco") return !policy.dco;
    if (rule === "simple") return (policy.ai === "none" || !policy.ai) && !policy.cla && !policy.dco;
    return true;
  }

  function matchesSignal(issue, repo, signal) {
    if (signal === "no-comments") return issue.comments === 0;
    if (signal === "maintainer-replied") return issue.maintainer_replied === true;
    if (signal === "no-closed-pr") return !issue.closed_pr;
    if (signal === "merges-fast") return mergesFast(repo);
    if (signal === "regulars") return keepsContributors(repo);
    if (signal === "welcoming-only") return isWelcoming(repo);
    if (signal === "small") return smallProject(repo);
    if (signal === "docs") return isDocsIssue(issue);
    if (signal === "saved") return savedIssues.has(issue.url);
    return true;
  }

  // Lowercase and drop accents, so "cafe" finds "café" and a Turkish "İ" (which lowercases to
  // "i" plus a combining dot) still matches a plain "i".
  const fold = (text) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

  function applyFilters(scrollToList = false) {
    const focused = document.activeElement;
    const values = readFilters();
    const words = fold(values.q).split(/\s+/).filter(Boolean);
    const repos = data.repositories;

    const activityDays = Number(values.activity) || 0;
    const activityCutoff = activityDays ? Date.now() - activityDays * 86400000 : null;

    // skip names one filter to ignore, so the empty state can count what each removal would bring back.
    const matches = (issue, skip) => {
      const repo = repos[issue.repo];
      const on = (key) => key !== skip && values[key];
      if (on("language") && repo.language !== values.language) return false;
      if (on("topic") && !repo.buckets.includes(values.topic)) return false;
      if (on("level") && issue.level !== values.level) return false;
      if (on("kind") && issue.kind !== values.kind) return false;
      if (on("activity") && activityCutoff !== null && !(new Date(issue.updated + "T00:00:00Z").getTime() >= activityCutoff)) return false;
      if (on("rules") && !matchesRules(repo, values.rules)) return false;
      if (on("signal") && !matchesSignal(issue, repo, values.signal)) return false;
      if (on("repo") && issue.repo !== values.repo) return false;
      // Picking a hidden project with "Only this project" or ?repo= still shows it.
      if (!values.repo && hiddenRepos.has(issue.repo)) return false;
      if (on("q") && words.length) {
        const haystack = fold(`${issue.title} ${issue.repo} ${issue.labels.join(" ")} ${repo.description} ${licenseName(repo)}`);
        if (!words.every(word => haystack.includes(word))) return false;
      }
      return true;
    };
    filtered = data.issues.filter((issue) => matches(issue));

    const bestOrder = byScore(repos);
    const welcomingOrder = byWelcoming(repos);
    const sorters = {
      updated: (a, b) => b.updated.localeCompare(a.updated) || repos[b.repo].stars - repos[a.repo].stars,
      new: (a, b) => b.created.localeCompare(a.created),
      stars: (a, b) => repos[b.repo].stars - repos[a.repo].stars || b.updated.localeCompare(a.updated),
      quiet: (a, b) => a.comments - b.comments || b.updated.localeCompare(a.updated),
      // open_count can be missing for a repo, so treat it as 0 instead of sorting on NaN.
      open: (a, b) => (repos[b.repo].open_count ?? 0) - (repos[a.repo].open_count ?? 0) || b.updated.localeCompare(a.updated),
      // Projects without enough outside PRs to judge go after every project with a known speed.
      merges: (a, b) => mergeSpeed(repos[a.repo]) - mergeSpeed(repos[b.repo]) || b.updated.localeCompare(a.updated),
      // Same score as the "New here?" picks, applied to every issue that matches the filters.
      best: (a, b) => bestOrder(a, b),
      // Projects with no welcomeness score yet go after every scored project.
      welcoming: (a, b) => welcomingOrder(a, b) || b.updated.localeCompare(a.updated),
    };
    filtered.sort(sorters[values.sort] || sorters.updated);
    filtered = demoteStalled(filtered, repos);

    writeUrl(values);
    renderQuery(values);
    list.replaceChildren();
    shown = 0;
    renderMore();
    // The filter bar can be pinned over the top of the list, so its bottom edge counts as the top of the screen.
    if (scrollToList && list.getBoundingClientRect().top < Math.max(0, form.getBoundingClientRect().bottom)) {
      list.scrollIntoView({ block: "start" });
    }

    const hasFilter = values.language || values.topic || values.level || values.kind ||
      values.activity || values.rules || values.signal || values.repo || values.q ||
      (values.sort && values.sort !== "updated");
    const resetButton = form.querySelector("button.reset");
    if (resetButton) {
      resetButton.disabled = !hasFilter;
    }
    updateMoreFilters(values);
    if (!hasFilter) {
      document.title = originalTitle;
    } else {
      const issueCount = numberFormat.format(filtered.length);
      const countLabel = `${issueCount} ${t(filtered.length === 1 ? "title.issue" : "title.issues")}`;
      const scope = values.repo || values.language;
      document.title = scope
        ? `${scope} | ${countLabel} | Open Source Radar`
        : `${countLabel} | Open Source Radar`;
    }

    shareView.hidden = !hasFilter;
    const projectCount = new Set(filtered.map((issue) => issue.repo)).size;
    summary.innerHTML = filtered.length
      ? t(projectCount === 1 ? "summary.matchProject" : "summary.match", {
        n: filtered.length,
        issues: numberFormat.format(filtered.length),
        projects: numberFormat.format(projectCount),
      })
      : t("results.empty");
    const languageSlug = data.language_slugs?.[values.language];
    const quickstartSlug = data.quickstart_slugs?.[values.language];
    languageFeed.hidden = !languageSlug && !quickstartSlug;
    languageFeedLink.hidden = !languageSlug;
    if (languageSlug) {
      languageFeedLink.href = fromRoot(`feeds/${languageSlug}.xml`);
      languageFeedLink.textContent = t("feed.language", { name: values.language });
    }
    languageQuickstart.hidden = !quickstartSlug;
    languageQuickstartSeparator.hidden = !languageSlug;
    if (quickstartSlug) {
      languageQuickstartLink.href =
        `https://github.com/TanbirRamim/open-source-radar/blob/main/languages/${quickstartSlug}.md`;
      languageQuickstartLink.textContent = t("feed.quickstart", { name: values.language });
    }

    const hasTopicFeed = data.topic_feed_slugs?.includes(values.topic);
    topicFeed.hidden = !hasTopicFeed;

    if (hasTopicFeed) {
      topicFeedLink.href = fromRoot(`feeds/topics/${values.topic}.xml`);
      topicFeedLink.textContent = t("feed.topic", { name: topicTitle(values.topic) });
    }
    // Only count hidden projects that still have issues in this data, so the note never says "3" for nothing.
    const hiddenNames = values.repo ? [] : [...hiddenRepos].filter((name) => data.repositories[name]);
    const hiddenCount = hiddenNames.length;
    hiddenReposNote.hidden = hiddenCount === 0;
    if (hiddenCount) hiddenReposText.textContent = t("hidden.count", { n: hiddenCount });
    renderHiddenRepos(hiddenNames);
    const staleUrls = values.signal === "saved" ? staleSaved(savedIssues, data.issues) : [];
    savedUnlistedNote.hidden = staleUrls.length === 0;
    if (staleUrls.length) savedUnlistedText.textContent = t("saved.unlisted", { n: staleUrls.length });
    savedListed = values.signal === "saved" ? filtered : [];
    savedCopy.hidden = savedListed.length === 0;
    renderRepoCard(values.repo);
    empty.hidden = filtered.length > 0;
    renderEmptyHints(values, matches);
    keepFocus(focused);
  }

  // What had focus may be gone after a redraw: a label in a row that was drawn again, a Clear filters button
  // that turned itself off or hid. Keep the keyboard at the list instead of back at the top of the page.
  function keepFocus(focused) {
    if (focused && (!focused.isConnected || focused.disabled || focused.closest("[hidden]"))) {
      const results = document.getElementById("results");
      results.focus({ preventScroll: true });
      if (results.getBoundingClientRect().top > window.innerHeight) results.scrollIntoView(); // a low window
    }
  }

  // When nothing matches, offer to drop one filter at a time, with how many issues that brings back.
  function renderEmptyHints(values, matches) {
    emptyHints.replaceChildren();
    const hints = filtered.length ? [] : FILTER_KEYS.filter((key) => values[key]).map((key) => {
      const count = data.issues.filter((issue) => matches(issue, key)).length;
      return { key, count };
    }).filter((hint) => hint.count > 0).sort((a, b) => b.count - a.count);
    emptyHintsWrap.hidden = hints.length === 0;
    for (const { key, count } of hints) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "link-button";
      button.textContent = t("empty.drop", { name: filterLabel(key, values[key]), count: numberFormat.format(count) });
      button.addEventListener("click", () => {
        form.elements[key].value = "";
        applyFilters();
      });
      const item = document.createElement("li");
      item.append(button);
      emptyHints.append(item);
    }
  }

  function filterLabel(key, value) {
    const field = form.elements[key];
    const option = field?.tagName === "SELECT" ? [...field.options].find((o) => o.value === value) : null;
    // Option labels carry a count ("Rust (257)"); drop it so the hint doesn't show two numbers.
    const text = option ? option.textContent.replace(/\s*\([\d.,\s\u00a0\u202f]+\)\s*$/, "").trim() : value;
    return `“${text}”`;
  }

  function setRepo(name) {
    form.elements.repo.value = name;
    applyFilters(true);
  }

  function renderRepoCard(name) {
    const repo = name ? data.repositories[name] : null;
    repoCard.hidden = !repo;
    repoCard.replaceChildren();
    if (!repo) return;

    const heading = document.createElement("a");
    heading.className = "repo-card-name";
    heading.href = repo.url;
    heading.target = "_blank";
    heading.rel = "noopener";
    heading.textContent = name;
    repoCard.append(heading);

    if (repo.description) {
      const desc = document.createElement("p");
      desc.className = "repo-desc";
      desc.textContent = repo.description;
      repoCard.append(desc);
    }

    const facts = document.createElement("p");
    facts.className = "issue-meta";
    const parts = [
      t("repo.stars", { count: compact.format(repo.stars) }),
      t("repo.forks", { count: compact.format(repo.forks || 0) }),
    ];
    if (licenseName(repo)) parts.push(licenseName(repo));
    if (repo.pushed) parts.push(pushedAgo(repo.pushed));
    if (typeof repo.open_count === "number") {
      parts.push(t(repo.open_count === 1 ? "repo.openOne" : "repo.openMany", {
        count: numberFormat.format(repo.open_count),
      }));
    }
    for (const text of parts) {
      const span = document.createElement("span");
      span.textContent = text;
      facts.append(span);
    }
    const welcome = welcomeScore(repo);
    if (welcome !== null) {
      // Same page the chip's "How the score works" opens, with this project's breakdown on top.
      const link = document.createElement("a");
      link.href = welcomeLink(name);
      link.textContent = t("welcome.repoFact", { score: numberFormat.format(welcome) });
      facts.append(link);
    }
    const guide = contributingPath(repo);
    if (guide) {
      const link = document.createElement("a");
      link.href = `${repo.url}/blob/HEAD/${guide}`;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = t("repo.guide");
      facts.append(link);
    }
    repoCard.append(facts);

    const clear = document.createElement("button");
    clear.type = "button";
    clear.className = "link-button";
    clear.textContent = t("repo.showAll");
    clear.addEventListener("click", () => setRepo(""));
    repoCard.append(clear);
  }

  // ---- Rendering -----------------------------------------------------------------------------

  function badge(listElement, text, href, className, title) {
    const item = document.createElement("li");
    if (className) item.className = className;
    const inner = document.createElement(href ? "a" : "span");
    inner.textContent = text;
    if (title) inner.title = title;
    if (href) {
      inner.href = href;
      inner.target = "_blank";
      inner.rel = "noopener";
    }
    item.append(inner);
    listElement.append(item);
  }

  function renderSignals(listElement, issue, repo) {
    for (const signal of pickSignals(issue, repo)) {
      const item = document.createElement("li");
      item.className = signal.tone;
      item.textContent = t(signal.key, signal.values);
      listElement.append(item);
    }
    if (!listElement.children.length) listElement.remove();
  }

  // Welcomeness score (#987): "Welcoming · 87" leads the card's signals, with a good dot from 60.
  // The chip is a disclosure button: its title shows the five parts on hover, and a click (or
  // Enter) opens the same breakdown under the signals for keyboard and screen reader users.
  const { welcomeScore, welcomeTone, welcomeParts } = window.RadarPick;
  let welcomePanels = 0;

  function welcomeLink(name) {
    return fromRoot(`welcoming/?repo=${encodeURIComponent(name)}`);
  }

  function renderWelcome(listElement, issue, repo) {
    const score = welcomeScore(repo);
    if (score === null) return;
    const parts = welcomeParts(repo.welcome, data.welcome_weights).map((part) => ({
      label: t(`welcome.part.${part.key}`),
      points: `${numberFormat.format(part.points)}/${numberFormat.format(part.max)}`,
    }));
    const id = `welcome-why-${++welcomePanels}`;

    const item = document.createElement("li");
    item.className = `welcome ${welcomeTone(score)}`;
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "welcome-chip";
    chip.textContent = t("welcome.chip", { score: numberFormat.format(score) });
    chip.title = `${t("welcome.why")}: ${parts.map((part) => `${part.label} ${part.points}`).join(" · ")}`;
    chip.setAttribute("aria-expanded", "false");
    chip.setAttribute("aria-controls", id);
    item.append(chip);
    listElement.prepend(item);

    const panel = document.createElement("div");
    panel.className = "welcome-why";
    panel.id = id;
    panel.hidden = true;
    const lead = document.createElement("p");
    lead.className = "welcome-why-lead";
    lead.textContent = t("welcome.why");
    const list = document.createElement("ul");
    for (const part of parts) {
      const row = document.createElement("li");
      const points = document.createElement("span");
      points.className = "welcome-points";
      points.textContent = part.points;
      row.append(`${part.label} `, points);
      list.append(row);
    }
    // "How the score works" opens the explanation; the repo fact link opens this project's own breakdown.
    const how = document.createElement("a");
    how.href = fromRoot("welcoming/#how");
    how.textContent = t("welcome.how");
    panel.append(lead, list, how);
    listElement.after(panel);

    chip.addEventListener("click", () => {
      const open = panel.hidden;
      panel.hidden = !open;
      chip.setAttribute("aria-expanded", String(open));
    });
  }

  // ---- Start here: five best bets for a language and comfort level ---------------------------

  const starNudge = document.getElementById("star-nudge");
  function maybeShowStarNudge() {
    if (starNudge && starNudge.hidden && claimStarNudge(siteStorage())) starNudge.hidden = false;
  }
  document.getElementById("star-nudge-dismiss")?.addEventListener("click", () => { starNudge.hidden = true; });
  function renderHiddenRepos(names) {
    hiddenReposList.replaceChildren();
    for (const name of [...names].sort()) {
      const item = document.createElement("li");
      item.className = "hidden-repo-chip";
      const label = document.createElement("span");
      label.textContent = name;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "hidden-repo-unhide";
      button.textContent = "×";
      button.setAttribute("aria-label", t("issue.unhideAria", { name }));
      button.addEventListener("click", () => unhideProject(name));
      item.append(label, button);
      hiddenReposList.append(item);
    }
  }

  function unhideProject(name) {
    const next = new Set(hiddenRepos);
    next.delete(name);
    setHidden(next);
    // Keep keyboard users in the list, or move to the results once it's empty.
    (hiddenReposList.querySelector("button") ?? document.getElementById("results")).focus();
    hideStatus.textContent = t("hidden.unhidden", { name });
  }

  function setHidden(next) {
    hideStatus.textContent = "";
    hiddenRepos = next;
    saveHidden(siteStorage(), hiddenRepos);
    applyFilters();
    renderStart();
  }

  function hideProject(issue) {
    // A project can have more than one card, so choose a surviving issue before re-rendering.
    // If the card is no longer in the current results, still hide it and fall back to the results region.
    const index = filtered.indexOf(issue);
    const survives = (candidate) => candidate.repo !== issue.repo;
    const target = index < 0 ? undefined : filtered.slice(index + 1).find(survives)
      ?? filtered.slice(0, index).reverse().find(survives);

    setHidden(new Set([...hiddenRepos, issue.repo]));
    const nextIndex = target ? filtered.indexOf(target) : -1;
    // The re-render starts from the first page, even if focus was on a later page.
    while (shown <= nextIndex) renderMore();
    (list.children[nextIndex]?.querySelector(".issue-title") ?? document.getElementById("results")).focus();
    hideStatus.textContent = t("hidden.announcement", { name: issue.repo });
  }

  function renderStart() {
    const values = Object.fromEntries(new FormData(startForm).entries());
    // Five things to start on today, so none from a project whose team takes you in first.
    const visible = data.issues.filter((issue) => !hiddenRepos.has(issue.repo) && !teamFirst(data.repositories[issue.repo]));
    const picks = bestBets(visible, data.repositories, { language: values.language, comfort: values.comfort });
    startList.replaceChildren();
    for (const issue of picks) {
      const repo = data.repositories[issue.repo];
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = issue.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = displayTitle(issue.title);
      const where = document.createElement("span");
      where.className = "start-repo";
      where.textContent = issue.repo;
      const chips = document.createElement("ul");
      chips.className = "signals";
      item.append(link, where, chips);
      renderSignals(chips, issue, repo);
      startList.append(item);
    }
    startEmpty.hidden = picks.length > 0;
  }

  // The parts of a row that look the same on /for-you/: owner avatar, language dot, the More menu.
  function rowChrome(node, issue, repo) {
    const owner = node.querySelector(".issue-owner");
    if (owner) owner.src = `https://avatars.githubusercontent.com/${encodeURIComponent(issue.repo.split("/")[0])}?s=64`;
    const lang = node.querySelector(".lang");
    lang.textContent = repo.language || "";
    if (repo.language) {
      const dot = document.createElement("span");
      dot.className = "lang-dot";
      dot.dataset.lang = repo.language;
      dot.setAttribute("aria-hidden", "true");
      lang.prepend(dot);
    }
    const more = node.querySelector(".row-more summary");
    if (more) {
      more.textContent = t("issue.more");
      more.title = t("issue.moreTitle", { name: issue.repo });
    }
  }

  function renderIssue(issue) {
    const repo = data.repositories[issue.repo];
    const node = template.content.firstElementChild.cloneNode(true);

    const title = node.querySelector(".issue-title");
    title.href = issue.url;
    title.textContent = displayTitle(issue.title);
    const num = document.createElement("span");
    num.className = "num";
    num.textContent = ` #${issue.number}`;
    title.append(num);
    title.title = `${displayTitle(issue.title)} #${issue.number}`;

    const repoLink = node.querySelector(".repo");
    repoLink.textContent = issue.repo;
    // The project's page on Radar (its free beginner issues, merge speed and rules) when it has one.
    if (hasProjectPage(issue.repo)) {
      repoLink.href = fromRoot(projectPagePath(issue.repo));
      repoLink.removeAttribute("target");
      repoLink.removeAttribute("rel");
    } else {
      repoLink.href = repo.url;
    }
    rowChrome(node, issue, repo);
    const onlyRepo = node.querySelector(".only-repo");
    onlyRepo.textContent = t("issue.onlyProject");
    // Keep the visible text as the accessible name (WCAG 2.5.3); the repo goes in the tooltip.
    onlyRepo.title = t("issue.onlyAria", { name: issue.repo });
    onlyRepo.addEventListener("click", () => setRepo(issue.repo));
    const hideRepo = node.querySelector(".hide-repo");
    hideRepo.textContent = t("issue.hideProject");
    hideRepo.title = t("issue.hideAria", { name: issue.repo });
    hideRepo.hidden = Boolean(readFilters().repo);
    hideRepo.addEventListener("click", () => hideProject(issue));
    const save = node.querySelector(".save-issue");
    const showSaved = () => {
      const on = savedIssues.has(issue.url);
      save.setAttribute("aria-pressed", String(on));
      save.textContent = t(on ? "issue.saved" : "issue.save");
    };
    save.title = t("issue.saveTitle");
    showSaved();
    save.addEventListener("click", () => {
      const next = new Set(savedIssues);
      if (next.has(issue.url)) next.delete(issue.url);
      else next.add(issue.url);
      savedIssues = next;
      saveSaved(siteStorage(), savedIssues);
      showSaved();
      updateSavedOption();
      if (savedIssues.has(issue.url)) maybeShowStarNudge();
    });
    const claim = node.querySelector(".claim-copy");
    claim.textContent = t("issue.claimCopy");
    claim.title = t("issue.claimTitle");
    claim.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(claimComment(issue, repo));
      } catch (error) {
        return; // clipboard unavailable: leave the button as is
      }
      claim.textContent = t("issue.claimCopied");
      queryCopyStatus.textContent = t("issue.claimCopied");
      setTimeout(() => { claim.textContent = t("issue.claimCopy"); }, 4000);
    });
    const fork = node.querySelector(".fork-repo");
    fork.href = forkUrl(repo);
    fork.textContent = t("issue.fork");
    fork.title = t("issue.forkTitle", { name: issue.repo });
    const trackButton = node.querySelector(".track-issue");
    const trackControls = node.querySelector(".track-controls");
    const trackStatus = node.querySelector(".track-status");
    const trackNext = node.querySelector(".track-next");
    const trackClaim = node.querySelector(".track-claim");
    const trackStop = node.querySelector(".track-stop");
    if (tracker && trackButton && trackControls) {
      const issueTitle = displayTitle(issue.title);
      const renderTrack = () => {
        const entry = trackedIssues[issue.url];
        if (!entry) {
          const label = trackerText("tracker.track", "Track this");
          trackButton.hidden = false;
          trackButton.textContent = label;
          trackButton.setAttribute("aria-pressed", "false");
          trackButton.setAttribute("aria-label", `${label}: ${issueTitle}`);
          trackButton.title = trackerText("tracker.trackTitle", "Track your progress on this issue");
          trackControls.hidden = true;
          return;
        }
        trackButton.hidden = true;
        trackButton.setAttribute("aria-pressed", "true");
        trackControls.hidden = false;
        // Marked done on /first-pr/: done by your own say-so, not a merge, and nothing comes next.
        const shown = entry.done ? "done" : entry.status;
        trackStatus.textContent = trackerStatusLabel(shown);
        trackStatus.dataset.status = shown;
        const step = !entry.done && entry.status === "tracked" ? tracker.nextStep(issue.url, entry) : null;
        trackClaim.hidden = step?.kind !== "comment";
        if (!trackClaim.hidden) {
          trackClaim.href = step.href;
          // The header's words for this step: they're translated in every locale.
          const todo = trackerText("go.stepClaim", "comment to claim it");
          const label = trackerText("go.nextStepFormat", `Next: ${todo}`, { step: todo });
          trackClaim.textContent = label;
          trackClaim.setAttribute("aria-label", `${label} (${issue.repo})`);
        }
        const next = entry.done ? null : tracker.nextStatus(entry.status);
        if (next) {
          const nextLabel = trackerStatusLabel(next);
          // While the next step is a comment on GitHub, this button is how you say it's done.
          const nextText = next === "claimed"
            ? trackerText("tracker.claimedIt", "I've claimed it")
            : trackerText("tracker.next", `Next: ${nextLabel}`, { status: nextLabel });
          trackNext.hidden = false;
          trackNext.textContent = nextText;
          trackNext.setAttribute("aria-label", `${nextText} (${issue.repo})`);
          trackNext.title = next === "forked"
            ? trackerText("tracker.nextForkTitle", `Mark as ${nextLabel} and open GitHub fork page`, { status: nextLabel })
            : trackerText("tracker.nextTitle", `Move status to ${nextLabel}`, { status: nextLabel });
        } else {
          trackNext.hidden = true;
        }
        const stopLabel = trackerText("tracker.stop", "Stop tracking");
        trackStop.textContent = stopLabel;
        trackStop.setAttribute("aria-label", `${stopLabel}: ${issueTitle}`);
      };
      renderTrack();
      trackRenderers.set(trackControls, renderTrack);
      // Every write starts from what is stored now, so a change made in another tab isn't undone.
      trackButton.addEventListener("click", () => {
        trackedIssues = tracker.update(siteStorage(), (fresh) => tracker.track(fresh, { url: issue.url, repo: issue.repo, title: issueTitle }, tracker.today()), trackedIssues);
        renderTrack();
        trackButton.closest("details")?.removeAttribute("open");
        (trackClaim.hidden ? (trackNext.hidden ? trackStop : trackNext) : trackClaim).focus();
      });
      trackNext.addEventListener("click", () => {
        let next = null;
        trackedIssues = tracker.update(siteStorage(), (fresh) => {
          const entry = fresh[issue.url];
          next = entry && !entry.done ? tracker.nextStatus(entry.status) : null;
          return next ? tracker.setStatus(fresh, issue.url, next, tracker.today()) : fresh;
        }, trackedIssues);
        renderTrack();
        if (!next) return;
        if (next === "forked") window.open(forkUrl(repo), "_blank", "noopener");
        if (!tracker.nextStatus(next)) trackStop.focus();
      });
      trackStop.addEventListener("click", () => {
        trackedIssues = tracker.update(siteStorage(), (fresh) => tracker.untrack(fresh, issue.url), trackedIssues);
        renderTrack();
        // "Track this" is back in the closed More menu, so the keyboard goes to the menu's button.
        (trackButton.closest("details")?.querySelector("summary") ?? trackButton).focus();
      });
    }
    node.querySelector(".stars").textContent = t("repo.stars", { count: compact.format(repo.stars) });
    node.querySelector(".license").textContent = licenseName(repo);
    setAgo(node.querySelector(".updated"), issue.updated, daysAgo(issue.updated));
    setAgo(node.querySelector(".opened"), issue.created,
      daysAgo(issue.created).replace(t("time.updatedPrefix"), t("time.openedPrefix")));
    node.querySelector(".repo-desc").textContent = repo.description || "";
    const signalsList = node.querySelector(".signals");
    // The chip goes in first: renderSignals drops the list when it ends up empty.
    renderWelcome(signalsList, issue, repo);
    renderSignals(signalsList, issue, repo);

    const labels = node.querySelector(".labels");
    labels.setAttribute("aria-label", t("issue.labels"));
    const extra = issue.labels.filter((name) => !LEVEL_LABELS.has(name.toLowerCase()));
    for (const name of extra.slice(0, MAX_LABELS)) {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = name;
      button.title = t("issue.searchLabel", { name });
      button.addEventListener("click", () => {
        form.elements.q.value = name;
        applyFilters(true);
      });
      item.append(button);
      labels.append(item);
    }
    if (extra.length > MAX_LABELS) {
      const item = document.createElement("li");
      item.className = "labels-more";
      item.textContent = t("issue.moreLabels", { count: numberFormat.format(extra.length - MAX_LABELS) });
      labels.append(item);
    }
    if (!labels.children.length) labels.remove();

    let level = node.querySelector(".level");
    if (issue.level === "help-wanted") {
      // "Help wanted" is jargon for newcomers, so the chip explains itself via the glossary.
      const link = document.createElement("a");
      link.className = level.className;
      link.href = GLOSSARY_URL;
      link.target = "_blank";
      link.rel = "noopener";
      link.title = t("glossary.helpWanted");
      level.replaceWith(link);
      level = link;
    }
    if (sinceDate && issue.created > sinceDate) {
      const fresh = document.createElement("span");
      fresh.className = "new-since";
      fresh.textContent = t("issue.newSinceVisit");
      level.before(fresh);
    }
    if (NON_CODE_KINDS.has(issue.kind)) {
      const kindChip = document.createElement("span");
      kindChip.className = "kind-chip";
      kindChip.dataset.kind = issue.kind;
      kindChip.textContent = t(`kind.${issue.kind}`);
      level.before(kindChip);
    }
    level.classList.add(issue.level);
    level.textContent = t(issue.level === "beginner" ? "issue.beginner" : "issue.helpWanted");

    const comments = node.querySelector(".comments");
    comments.textContent = issue.comments === 1
      ? t("issue.oneComment")
      : t("issue.comments", { count: numberFormat.format(issue.comments), n: issue.comments });
    if (issue.maintainer_replied === true) {
      const reply = document.createElement("span");
      reply.className = "comments";
      reply.textContent = t("issue.maintainerReplied");
      reply.title = t("issue.maintainerRepliedTitle");
      comments.after(reply);
    }

    const badges = node.querySelector(".badges");
    badges.setAttribute("aria-label", t("issue.rules"));
    const policy = repo.policy || {};
    const fileUrl = (path) => `${repo.url}/blob/HEAD/${path}`;
    if (policy.ai === "restricted") badge(badges, t("badge.aiRestricted"), fileUrl(policy.ai_file), "ai-restricted");
    if (policy.ai === "disclose") badge(badges, t("badge.aiDisclose"), fileUrl(policy.ai_file));
    if (policy.ai === "policy") badge(badges, t("badge.aiPolicy"), fileUrl(policy.ai_file));
    if (policy.cla) badge(badges, "CLA", GLOSSARY_URL, null, t("glossary.cla"));
    if (policy.dco) badge(badges, t("badge.dco"), GLOSSARY_URL, null, t("glossary.dco"));
    const guide = contributingPath(repo);
    // The team takes you in before a first issue: the chip opens the guide that says how.
    if (teamFirst(repo)) badge(badges, t("badge.teamFirst"), guide ? fileUrl(guide) : repo.url, null, t("badge.teamFirstTitle"));
    if (guide) badge(badges, t("badge.guide"), fileUrl(guide));
    // From three closed pull requests up the count is a warning among the signals instead.
    if (issue.closed_pr && !manyAttempts(issue)) badge(badges, t("badge.closedPr"), issue.url);
    if (!badges.children.length) badges.remove();

    return node;
  }

  function renderMore() {
    const fragment = document.createDocumentFragment();
    const next = filtered.slice(shown, shown + PAGE_SIZE);
    next.forEach((issue) => fragment.append(renderIssue(issue)));
    list.append(fragment);
    shown += next.length;
    more.hidden = shown >= filtered.length;
    moreButton.textContent = t("more", {
      shown: numberFormat.format(Math.min(PAGE_SIZE, filtered.length - shown)),
      remaining: numberFormat.format(filtered.length - shown),
    });
  }

  function populateSelect(select, options) {
    for (const [value, label] of options) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = label;
      select.append(option);
    }
  }

  // ---- Boot ----------------------------------------------------------------------------------

  const loadFailed = document.getElementById("load-failed");
  const loadRetry = document.getElementById("load-retry");
  loadRetry.addEventListener("click", () => {
    loadFailed.hidden = true;
    summary.textContent = t("summary.loading");
    boot();
  });

  async function boot() {
    try {
      const response = await fetch(fromRoot("data/issues.json"), { cache: "no-cache" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      data = await response.json();
      showRepoStars(data.radar_stars);
      sinceDate = newSince(siteStorage(), data.generated_at);
    } catch (error) {
      // A flaky connection should not be a dead end: offer a retry and the static lists on GitHub.
      summary.textContent = t("load.error");
      loadFailed.hidden = false;
      return;
    }
    // The list is drawn once, in the language that is in by now, so wait for a locale file that is
    // still loading. Never more than a few seconds.
    const i18nReady = window.RadarI18n?.ready;
    if (i18nReady) await Promise.race([i18nReady, new Promise((resolve) => setTimeout(resolve, 4000))]);

    const repos = data.repositories;
    const languageCounts = new Map();
    const topicCounts = new Map();
    for (const issue of data.issues) {
      const repo = repos[issue.repo];
      if (repo.language) languageCounts.set(repo.language, (languageCounts.get(repo.language) || 0) + 1);
      for (const bucket of repo.buckets) topicCounts.set(bucket, (topicCounts.get(bucket) || 0) + 1);
    }
    populateSelect(
      form.elements.language,
      [...languageCounts].sort((a, b) => b[1] - a[1]).map(([name, count]) => [name, `${name} (${count})`]),
    );
    populateSelect(
      form.elements.topic,
      [...topicCounts].sort((a, b) => b[1] - a[1]).map(([slug, count]) => [slug, `${topicTitle(slug)} (${count})`]),
    );

    const startCounts = new Map();
    for (const issue of data.issues) {
      const language = repos[issue.repo].language;
      if (issue.level === "beginner" && language) startCounts.set(language, (startCounts.get(language) || 0) + 1);
    }
    populateSelect(
      startForm.elements.language,
      [...startCounts].sort((a, b) => b[1] - a[1]).map(([name]) => [name, name]),
    );
    startForm.addEventListener("change", renderStart);
    startForm.addEventListener("submit", (event) => event.preventDefault());
    renderStart();

    // When Radar last looked at GitHub. A recheck between two full scans moves checked_at and leaves
    // generated_at alone; data from before the recheck has only generated_at.
    const checkedAt = data.checked_at || data.generated_at;
    const when = new Date(checkedAt);
    setUpdated(updated, checkedAt, when.toLocaleString(locale, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
    }));

    const age = dataAge(checkedAt);
    if (age) addAgeHint(updated, age);
    const markStale = () => {
      if (!isStale(checkedAt) || updated.querySelector(".stale-note")) return;
      const note = document.createElement("strong");
      note.className = "stale-note";
      note.textContent = t("footer.stale");
      updated.append(" ", note);
    };
    markStale();
    if (listChecked) showChecked(listChecked, checkedAt);
    // A tab left open keeps both ages current, and gets the note once the data in it has grown old.
    if (age) {
      setInterval(() => {
        refreshAgeHint(updated, checkedAt);
        markStale();
        if (listChecked) showChecked(listChecked, checkedAt);
      }, 60 * 1000);
    }

    // Hide "Most welcoming project" and "Welcoming projects only" until the pipeline has scored a
    // project, so neither option looks broken (the filter would empty the list). A shared
    // ?sort=welcoming then falls back to "Recently updated", ?signal=welcoming-only to no signal.
    if (!hasWelcomeScores(repos)) {
      form.elements.sort.querySelector('option[value="welcoming"]')?.remove();
      form.elements.signal.querySelector('option[value="welcoming-only"]')?.remove();
    }
    // Same for "Projects with returning contributors": older data has no returning_authors, and
    // a shared ?signal=regulars on it falls back to no signal.
    if (!anyKeepsContributors(repos)) form.elements.signal.querySelector('option[value="regulars"]')?.remove();

    restoreFromUrl();
    if (form.elements.sort.selectedIndex < 0) form.elements.sort.value = "updated";
    if (form.elements.kind.selectedIndex < 0) form.elements.kind.value = "";
    if (form.elements.signal.selectedIndex < 0) form.elements.signal.value = "";
    previousQueryTerms = new Set();
    applyFilters();

    let timer = null;
    form.addEventListener("input", (event) => {
      clearTimeout(timer);
      timer = setTimeout(
        () => applyFilters(event.target.tagName === "SELECT"),
        event.target.name === "q" ? 180 : 0,
      );
    });
    form.addEventListener("submit", (event) => event.preventDefault());
    form.addEventListener("reset", () => setTimeout(() => {
      form.elements.repo.value = ""; // hidden inputs keep their value on reset
      applyFilters();
    }, 0));

    const shortcuts = document.getElementById("shortcuts");
    const shortcutsToggle = document.getElementById("shortcuts-enabled");
    const shortcutsKey = "radar-shortcuts";
    try {
      shortcutsToggle.checked = siteStorage()?.getItem(shortcutsKey) !== "off";
    } catch (e) { /* keep the default if storage is unavailable */ }
    shortcutsToggle.addEventListener("change", () => {
      try {
        siteStorage()?.setItem(shortcutsKey, shortcutsToggle.checked ? "on" : "off");
      } catch (e) { /* the current page still respects the checkbox */ }
    });
    document.getElementById("shortcuts-open").addEventListener("click", () => shortcuts.showModal());

    // j / k move by card, so focus on a label or repo link inside a card still counts as that issue.
    function focusIssue(step) {
      const cards = [...list.children];
      const current = cards.findIndex((card) => card.contains(document.activeElement));
      const next = current === -1 ? (step > 0 ? 0 : -1) : current + step;
      cards[next]?.querySelector(".issue-title")?.focus();
    }

    // Shortcuts stay out of the way while the user is typing in a field or contenteditable.
    const isTyping = (element) =>
      element?.isContentEditable === true ||
      ["INPUT", "SELECT", "TEXTAREA"].includes(element?.tagName);

    document.addEventListener("keydown", (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      // Let the dialog handle Escape and don't send focus outside it.
      if (shortcuts.open || (!shortcutsToggle.checked && event.key !== "Escape")) return;
      const typing = isTyping(document.activeElement);

      if (
        event.key === "?" &&
        !typing
      ) {
        event.preventDefault();
        shortcuts.showModal();
      }

      if (
        event.key === "/" &&
        !typing
      ) {
        event.preventDefault();
        form.elements.q.focus();
      }

      if (
        event.key === "j" &&
        !typing
      ) {
        event.preventDefault();
        focusIssue(1);
      }

      if (
        event.key === "k" &&
        !typing
      ) {
        event.preventDefault();
        focusIssue(-1);
      }

      if (
        event.key === "h" &&
        !typing
      ) {
        // Same as pressing the card's "Hide project" button; skipped when it is hidden (?repo= view).
        const card = [...list.children].find((item) => item.contains(document.activeElement));
        const button = card?.querySelector(".hide-repo");
        if (button && !button.hidden) {
          event.preventDefault();
          button.click();
        }
      }

      if (
        event.key === "p" &&
        !typing
      ) {
        // Same as pressing the card's "Only this project" button; skipped when it is hidden.
        const card = [...list.children].find((item) => item.contains(document.activeElement));
        const button = card?.querySelector(".only-repo");
        if (button && !button.hidden) {
          event.preventDefault();
          button.click();
        }
      }

      if (
        event.key === "s" &&
        !typing
      ) {
        // Same as pressing the card's "Save" button so aria-pressed and text stay in sync.
        const card = [...list.children].find((item) => item.contains(document.activeElement));
        const button = card?.querySelector(".save-issue");
        if (button && !button.hidden) {
          event.preventDefault();
          button.click();
          // Focus stays on the title link, so screen readers would miss the button's new state.
          const on = button.getAttribute("aria-pressed") === "true";
          const title = card.querySelector(".issue-title")?.textContent ?? "";
          hideStatus.textContent = t(on ? "saved.announceOn" : "saved.announceOff", { title });
        }
      }

      if (
        event.key === "r" &&
        !typing
      ) {
        // Back to the full list in one key: clears every filter, the search and a ?repo= view.
        event.preventDefault();
        form.reset();
      }

      if (event.key === "Escape" && document.activeElement === form.elements.q) {
        event.preventDefault();

        if (form.elements.q.value) {
          form.elements.q.value = "";
          applyFilters();
        } else {
          form.elements.q.blur();
        }
      }
    });

    document.getElementById("empty-reset").addEventListener("click", () => {
      form.reset();
      form.elements.repo.value = "";
      applyFilters();
    });
    moreButton.addEventListener("click", () => {
      const firstNew = shown;
      renderMore();
      const link = list.children[firstNew]?.querySelector(".issue-title");
      if (link) link.focus();
    });

    let copyTimer = null;

    queryCopy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(queryText.textContent);
      } catch (error) {
        return; // clipboard unavailable (e.g. file:// in some browsers): leave the button as is
      }
      // The button shows "Copied" for sighted users; only the live region speaks, so it's announced once.
      queryCopy.textContent = t("query.copied");
      queryCopyStatus.textContent = t("query.copied");
      clearTimeout(copyTimer);
      copyTimer = setTimeout(() => {
        queryCopy.textContent = t("query.copy");
        queryCopyStatus.textContent = "";
      }, 1500);
    });
  }

  document.getElementById("hidden-repos-show").addEventListener("click", () => setHidden(new Set()));
  document.getElementById("saved-unlisted-forget").addEventListener("click", () => {
    const stale = new Set(staleSaved(savedIssues, data.issues));
    savedIssues = new Set([...savedIssues].filter((url) => !stale.has(url)));
    saveSaved(siteStorage(), savedIssues);
    updateSavedOption();
    applyFilters();
    // The button just hid itself; keep keyboard focus on the list instead of dropping it to <body>.
    document.getElementById("results").focus();
    hideStatus.textContent = t("saved.forgotten", { n: stale.size });
  });

  let savedCopyTimer = null;
  savedCopyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(`${savedMarkdown(savedListed)}\n`);
    } catch (error) {
      return;
    }
    savedCopyButton.textContent = t("query.copied");
    savedCopyStatus.textContent = t("query.copied");
    clearTimeout(savedCopyTimer);
    savedCopyTimer = setTimeout(() => {
      savedCopyButton.textContent = t("saved.copy");
      savedCopyStatus.textContent = "";
    }, 1500);
  });

  // Filters already live in the URL; this just makes "send this view to a friend" one click.
  let shareTimer = null;
  shareLink.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href);
    } catch (error) {
      return;
    }
    shareLink.textContent = t("share.copied");
    shareStatus.textContent = t("share.copied");
    clearTimeout(shareTimer);
    shareTimer = setTimeout(() => {
      shareLink.textContent = t("share.copy");
      shareStatus.textContent = "";
    }, 1500);
  });

  // On phones the Start here strip scrolls sideways. Chrome only scrolls a focused link into view
  // when most of it is hidden, so a door could take keyboard focus half off screen. Line it up at
  // the start of the row instead, which is also where the strip snaps. Keyboard focus only: a click
  // or tap focuses the link too, and moving the row under the pointer would swallow the click.
  // On desktop the row never overflows, so nothing moves.
  const pathsList = document.querySelector(".paths-list");
  const keyboardFocus = (element) => {
    try {
      return element.matches(":focus-visible");
    } catch (error) {
      return false; // No :focus-visible support: leave focus scrolling to the browser.
    }
  };
  if (pathsList) {
    pathsList.addEventListener("focusin", (event) => {
      const door = event.target.closest("li");
      if (!door || !keyboardFocus(event.target)) return;
      const box = door.getBoundingClientRect();
      const view = pathsList.getBoundingClientRect();
      if (box.left < view.left || box.right > view.right) door.scrollIntoView({ inline: "start", block: "nearest" });
    });
  }

  boot();
})();
