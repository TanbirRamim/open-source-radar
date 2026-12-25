// /for-you/: beginner issues that match a GitHub user's languages and topics.
// The browser asks the public GitHub API directly (no token, two requests per lookup) and Radar's
// own data/issues.json; nothing is sent to Radar. The profile and ranking functions are pure, so
// scripts/site_for_you.test.mjs runs them in Node; the page code at the bottom only runs in a browser.
(() => {
  "use strict";

  const DAY = 86400000;
  const API = "https://api.github.com";
  // GitHub logins: letters, digits and single hyphens, no leading hyphen, at most 39 characters.
  const LOGIN = /^[a-z\d](?:[a-z\d]|-(?=[a-z\d])){0,38}$/i;

  // Accepts "octocat", "@octocat" or a github.com profile URL and returns the login, or "".
  function parseUsername(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/^@/, "")
      .replace(/[/?#].*$/, "");
    return LOGIN.test(value) ? value : "";
  }

  const REMEMBER_KEY = "radar-for-you-user";

  function cleanLanguages(languages) {
    if (!languages || typeof languages === "string" || typeof languages[Symbol.iterator] !== "function") return [];
    return [...new Set([...languages].filter((name) => typeof name === "string")
      .map((name) => name.trim()).filter(Boolean))].sort();
  }

  // Remembering a lookup is optional. Storage may be blocked or contain invalid data.
  function loadRemembered(storage) {
    try {
      const saved = JSON.parse(storage?.getItem(REMEMBER_KEY) || "null");
      const login = parseUsername(saved?.login);
      return login ? { login, skip: cleanLanguages(saved.skip) } : null;
    } catch (error) {
      return null;
    }
  }

  function saveRemembered(storage, login, skip = [], enabled = false) {
    const valid = parseUsername(login);
    if (!enabled || !valid) return;
    try {
      storage?.setItem(REMEMBER_KEY, JSON.stringify({ login: valid, skip: cleanLanguages(skip) }));
    } catch (error) { /* storage unavailable */ }
  }

  function forgetRemembered(storage) {
    try { storage?.removeItem(REMEMBER_KEY); } catch (error) { /* storage unavailable */ }
  }

  // An explicit shared URL takes priority, including when its username is invalid.
  function initialLookup(params, remembered) {
    if (!params.has("u")) return remembered;
    const login = parseUsername(params.get("u"));
    return login ? { login, skip: cleanLanguages((params.get("skip") || "").split(",")) } : null;
  }

  // Just the fields the profile needs, so the sessionStorage cache stays a few KB per user.
  function slimRepo(repo) {
    return {
      name: String(repo.full_name || ""),
      language: repo.language || null,
      topics: Array.isArray(repo.topics) ? repo.topics.map(String) : [],
      fork: Boolean(repo.fork),
      archived: Boolean(repo.archived),
      pushed: repo.pushed_at || null,
    };
  }

  // Topics nearly every beginner-friendly repo carries. Matching on them would say nothing.
  const GENERIC_TOPICS = new Set([
    "awesome", "awesome-list", "beginner", "beginner-friendly", "beginners", "contributions-welcome",
    "first-contribution", "first-contributions", "first-timers", "first-timers-only", "github",
    "good-first-issue", "good-first-issues", "hacktoberfest", "help-wanted", "open-source",
    "opensource", "up-for-grabs",
  ]);
  // Topics that only repeat a language name; the language match already covers them.
  const LANGUAGE_TOPICS = new Set([
    "bash", "c", "cpp", "csharp", "css", "dart", "elixir", "go", "golang", "haskell", "html", "java", "javascript",
    "js", "julia", "kotlin", "lua", "php", "python", "python3", "r", "ruby", "rust", "scala", "shell", "swift",
    "typescript", "ts", "zig",
  ]);
  const isGenericTopic = (topic) =>
    GENERIC_TOPICS.has(topic) || LANGUAGE_TOPICS.has(topic) || /^hacktoberfest-?\d*$/.test(topic);

  // Recent work says more about what someone writes today than a repo last touched in 2019.
  function recency(pushed, now) {
    const days = pushed ? (now - Date.parse(pushed)) / DAY : Infinity;
    if (days <= 90) return 1;
    if (days <= 365) return 0.6;
    if (days <= 3 * 365) return 0.35;
    return 0.15;
  }

  // Forks are mostly someone else's code, and stars are interest rather than practice.
  const FORK_WEIGHT = 0.25;
  const ARCHIVED_WEIGHT = 0.5;
  const STAR_WEIGHT = 0.3;

  // languages: [{ name, weight, share, repos, starred }], best first. repos counts the user's own
  // non-fork repos in that language, which is what the "You write X in N repos" line says.
  function buildProfile(repos, starred = [], { now = Date.now(), login = "" } = {}) {
    const languages = new Map();
    const topics = new Map();
    const language = (name) => {
      if (!languages.has(name)) languages.set(name, { name, weight: 0, share: 0, repos: 0, starred: 0 });
      return languages.get(name);
    };
    const addTopics = (list, weight) => {
      for (const topic of list) {
        if (!isGenericTopic(topic)) topics.set(topic, (topics.get(topic) || 0) + weight);
      }
    };
    for (const repo of repos) {
      let weight = recency(repo.pushed, now);
      if (repo.fork) weight *= FORK_WEIGHT;
      if (repo.archived) weight *= ARCHIVED_WEIGHT;
      if (repo.language) {
        const entry = language(repo.language);
        entry.weight += weight;
        if (!repo.fork) entry.repos += 1;
      }
      addTopics(repo.topics, weight);
    }
    for (const repo of starred) {
      if (repo.language) {
        const entry = language(repo.language);
        entry.weight += STAR_WEIGHT;
        entry.starred += 1;
      }
      addTopics(repo.topics, STAR_WEIGHT / 2);
    }
    const total = [...languages.values()].reduce((sum, entry) => sum + entry.weight, 0);
    const list = [...languages.values()]
      .map((entry) => ({ ...entry, share: total ? entry.weight / total : 0 }))
      .sort((a, b) => b.weight - a.weight || a.name.localeCompare(b.name));
    return {
      login,
      repoCount: repos.length,
      languages: list,
      topics: [...topics.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([name]) => name),
      starred: new Set(starred.map((repo) => repo.name.toLowerCase())),
    };
  }

  // Close enough that someone who writes one can usually read the other.
  const RELATED = {
    JavaScript: ["TypeScript", "Vue", "Svelte"],
    TypeScript: ["JavaScript", "Vue", "Svelte"],
    Vue: ["JavaScript", "TypeScript"],
    Svelte: ["JavaScript", "TypeScript"],
    C: ["C++"],
    "C++": ["C"],
    Java: ["Kotlin", "Scala"],
    Kotlin: ["Java"],
    Scala: ["Java"],
    Python: ["Jupyter Notebook"],
    "Jupyter Notebook": ["Python"],
    HTML: ["CSS"],
    CSS: ["HTML"],
    Erlang: ["Elixir"],
    Elixir: ["Erlang"],
  };
  const RELATED_FACTOR = 0.5;
  // A language under 3% of the profile (one old repo, a couple of stars) is noise, not a skill.
  // The page shows a toggle for exactly the languages at or above this share.
  const MIN_SHARE = 0.03;

  // Trackers, umbrellas, roadmaps and epics collect other issues; they are not a task to pick up.
  // Matched on the title only, and only in forms that name the issue itself ("[Tracking] ...",
  // "Tracking issue: ...", "59 scoped issues"), so "Fix tracker crash" is still a task.
  const META_KINDS = "tracking(?:\\s+issue)?|tracker|meta(?:\\s+issue)?|umbrella(?:\\s+issue)?|epic|roadmap|checklist";
  const META_TITLES = [
    new RegExp(`^\\[\\s*(?:${META_KINDS})\\s*\\]`, "i"),
    new RegExp(`^(?:${META_KINDS})(?:\\s*:|\\s+[-–—]\\s)`, "i"),
    new RegExp(`\\((?:${META_KINDS})\\)`, "i"),
    /\b(?:tracking|umbrella|meta)[\s-]issue\b/i,
    /\bumbrella$/i,
    /^roadmap\s+(?:and|for|to)\b|\broadmap\s*:/i,
    /\b\d+\s+scoped\s+issues\b|\b\d{2,}\s+(?:open\s+)?(?:issues|tasks)\b/i,
    /^(?:a\s+)?list\s+of\b.*\b(?:issues|tasks|todos|ideas|improvements|planned|planning)\b/i,
  ];
  function isMetaIssue(title) {
    // Leading emoji, shortcodes (":memo:") and stray punctuation would hide a "[Tracking]" prefix.
    const text = String(title || "").replace(/^(?::[a-z0-9_+-]+:|[^\p{L}\p{N}[(])+/giu, "").trim();
    return META_TITLES.some((pattern) => pattern.test(text));
  }

  function languageMatch(profile, name, skip) {
    if (!name || skip.has(name)) return null;
    const own = profile.languages.find((entry) => entry.name === name);
    if (own && own.share >= MIN_SHARE) return { entry: own, related: null, share: own.share };
    let best = null;
    for (const other of RELATED[name] || []) {
      if (skip.has(other)) continue;
      const entry = profile.languages.find((candidate) => candidate.name === other);
      if (entry && entry.share >= MIN_SHARE && (!best || entry.share > best.entry.share)) best = { entry, related: other, share: entry.share * RELATED_FACTOR };
    }
    return best;
  }

  // Higher is a better match. Language first, then shared topics and stars on the project, then
  // Radar's own "good first issue" score (merge speed, quiet thread, rules), then recent activity.
  // Returns null for an issue that matches nothing in the profile.
  function matchIssue(issue, repo, profile, { skip = new Set(), now = Date.now(), pick } = {}) {
    const language = languageMatch(profile, repo.language, skip);
    const userTopics = new Set(profile.topics);
    const topics = (repo.topics || []).filter((topic) => userTopics.has(topic) && !isGenericTopic(topic));
    const starred = profile.starred.has(issue.repo.toLowerCase());
    // A language you switched off stays off, even for a starred project or a shared topic.
    if (repo.language && skip.has(repo.language)) return null;
    // Without a language match, one shared topic ("ai", "data") is too thin; ask for two, or a star.
    if (!language && !starred && topics.length < 2) return null;
    const quality = pick ? pick.score(issue, repo, now) : 0;
    const updatedDays = (now - Date.parse(issue.updated + "T00:00:00Z")) / DAY;
    let score = language ? 10 * Math.sqrt(language.share) : 0;
    score += 2 * Math.min(3, topics.length);
    if (starred) score += 6;
    score += 0.8 * Math.max(-6, Math.min(12, quality));
    if (updatedDays <= 14) score += 1;
    else if (updatedDays > 365) score -= 1;
    return { issue, repo, score, quality, language, topics: topics.slice(0, 3), starred };
  }

  // Best match per project (one issue each, so ten picks are ten places to try), skipping the user's
  // own repositories, projects hidden on the home page and projects where outside PRs stall.
  // pick is window.RadarPick (site/assets/pick.js); without it only the profile match counts.
  function rankIssues(data, profile, { skip = new Set(), hidden = new Set(), now = Date.now(), pick } = {}) {
    const login = (profile.login || "").toLowerCase();
    const best = new Map();
    for (const issue of data.issues || []) {
      // A thread with 20+ comments is rarely a calm first issue, whatever the label says.
      if (issue.level !== "beginner" || issue.comments >= 20 || hidden.has(issue.repo)) continue;
      if (isMetaIssue(issue.title)) continue;
      if (login && issue.repo.toLowerCase().startsWith(`${login}/`)) continue;
      const repo = data.repositories?.[issue.repo];
      if (!repo) continue;
      if (pick && pick.mergeHealth(repo)?.kind === "stalls") continue;
      const match = matchIssue(issue, repo, profile, { skip, now, pick });
      if (!match || (pick && match.quality <= 0)) continue;
      const current = best.get(issue.repo);
      if (!current || match.score > current.score || (match.score === current.score && issue.created > current.issue.created)) {
        best.set(issue.repo, match);
      }
    }
    return [...best.values()].sort((a, b) => b.score - a.score || b.issue.created.localeCompare(a.issue.created));
  }

  // One group per project language, in the order of the user's own languages; anything that only
  // matched on topics or a star lands in a last "other" group (language: null).
  function groupPicks(picks, { maxGroups = 6 } = {}) {
    const groups = new Map();
    for (const pick of picks) {
      const key = pick.language ? pick.repo.language : null;
      if (!groups.has(key)) groups.set(key, { language: key, related: pick.language?.related ?? null, picks: [] });
      groups.get(key).picks.push(pick);
    }
    // Languages the user writes come first, then the close relatives (TypeScript user, JavaScript project).
    const ordered = [...groups.values()].filter((group) => group.language !== null);
    ordered.sort((a, b) => Number(Boolean(a.related)) - Number(Boolean(b.related)) ||
      b.picks[0].language.share - a.picks[0].language.share || b.picks[0].score - a.picks[0].score);
    const shown = ordered.slice(0, maxGroups);
    const other = groups.get(null);
    if (other) shown.push(other);
    return shown;
  }

  // The one-line "why" under each pick, as message keys so the page can translate them.
  function whyParts(match, mergeHealth) {
    const parts = [];
    const language = match.language;
    if (language && !language.related) {
      const { name, repos } = language.entry;
      if (repos > 0) parts.push({ key: "forYou.whyLanguage", values: { language: name, count: repos, n: repos } });
      else parts.push({ key: "forYou.whyStarredLanguage", values: { language: name } });
    } else if (language) {
      parts.push({ key: "forYou.whyRelated", values: { language: match.repo.language, related: language.related } });
    }
    if (match.starred) parts.push({ key: "forYou.whyStarred", values: {} });
    if (match.topics.length) parts.push({ key: "forYou.whyTopics", values: { topics: match.topics.slice(0, 2).join(", ") } });
    const health = typeof mergeHealth === "function" ? mergeHealth(match.repo) : null;
    if (health?.kind === "merges" && health.hours <= 24 * 7) {
      const days = Math.max(1, Math.round(health.hours / 24));
      parts.push(health.hours <= 24
        ? { key: "forYou.whyMergeDay", values: {} }
        : { key: "forYou.whyMergeDays", values: { count: days, n: days } });
    }
    return parts.slice(0, 3);
  }

  // What went wrong with a GitHub request, from its status and rate-limit headers.
  function apiError(status, headers = {}) {
    const remaining = headers["x-ratelimit-remaining"];
    if ((status === 403 || status === 429) && (remaining === "0" || status === 429)) {
      const reset = Number(headers["x-ratelimit-reset"]);
      return { kind: "rate", reset: Number.isFinite(reset) && reset > 0 ? reset * 1000 : null };
    }
    if (status === 404) return { kind: "missing" };
    return { kind: "failed", status };
  }

  // The link that reopens these picks: the username plus any languages switched off.
  function shareUrl(base, login, skip = []) {
    const url = new URL(base);
    url.search = "";
    url.hash = "";
    url.searchParams.set("u", login);
    const languages = [...skip].sort();
    if (languages.length) url.searchParams.set("skip", languages.join(","));
    return url.toString();
  }

  const api = {
    parseUsername, slimRepo, buildProfile, matchIssue, rankIssues, groupPicks, whyParts, apiError, shareUrl,
    isGenericTopic, isMetaIssue, RELATED, MIN_SHARE, loadRemembered, saveRemembered, forgetRemembered, initialLookup,
  };
  if (typeof window !== "undefined") window.RadarForYou = api;
  if (typeof globalThis !== "undefined") globalThis.RadarForYou = api;
  if (typeof document === "undefined" || !document.getElementById("for-you-form")) return;

  // ---- Page ----------------------------------------------------------------------------------

  const { locale, t: siteT, messages } = window.RadarI18n;
  const pick = window.RadarPick;
  const tracker = window.RadarTracker;
  // Like pageT in i18n.js: a locale without this page's strings gets the whole page in English,
  // including the shared card strings, so one translated chip can't sit in an English page.
  const pageLocale = Object.hasOwn(messages[locale], "forYou.title") ? locale : "en";
  const englishPlurals = new Intl.PluralRules("en");
  function t(key, values = {}) {
    if (pageLocale === locale) return siteT(key, values);
    let template = messages.en[key] ?? key;
    if (typeof template === "object") template = template[englishPlurals.select(values.n)] ?? template.other;
    return template.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  }
  const numberFormat = new Intl.NumberFormat(pageLocale);
  const compact = new Intl.NumberFormat(pageLocale, { notation: "compact", maximumFractionDigits: 1 });

  const form = document.getElementById("for-you-form");
  const input = document.getElementById("for-you-user");
  const remember = document.getElementById("for-you-remember");
  const submit = document.getElementById("for-you-submit");
  const status = document.getElementById("for-you-status");
  const profileBox = document.getElementById("for-you-profile");
  const results = document.getElementById("for-you-results");
  const empty = document.getElementById("for-you-empty");
  const template = document.getElementById("issue-template");

  const PER_GROUP = 5;
  const MAX_PER_GROUP = 12;
  const CACHE_PREFIX = "radar-for-you:";
  const CACHE_MS = 60 * 60 * 1000;
  const SAVED_KEY = "radar-saved-issues";
  const HIDDEN_KEY = "radar-hidden-repos";
  const CONTRIBUTING_PATHS = new Set(["CONTRIBUTING.md", ".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md", "CONTRIBUTING.rst"]);
  const LEVEL_LABELS = new Set(["good first issue", "help wanted"]);
  const GLOSSARY_URL = "https://github.com/TanbirRamim/open-source-radar/blob/main/guide/glossary.md";
  const TRACKER_STATUS = { claimed: "Claimed", forked: "Forked", pr: "PR opened", merged: "Merged" };

  const storage = (() => { try { return window.localStorage; } catch (e) { return null; } })();
  const session = (() => { try { return window.sessionStorage; } catch (e) { return null; } })();
  const remembered = loadRemembered(storage);
  remember.checked = Boolean(remembered);
  const readSet = (key) => {
    try {
      const list = JSON.parse(storage?.getItem(key) || "[]");
      return new Set(Array.isArray(list) ? list.filter((item) => typeof item === "string") : []);
    } catch (e) {
      return new Set();
    }
  };
  let savedIssues = readSet(SAVED_KEY);
  let trackedIssues = tracker ? tracker.load(storage) : {};

  let data = null;
  let dataPromise = null;
  function loadData() {
    dataPromise ??= fetch("../data/issues.json", { cache: "no-cache" })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((json) => { data = json; return json; })
      .catch((error) => { dataPromise = null; throw error; });
    return dataPromise;
  }

  // ---- GitHub --------------------------------------------------------------------------------

  class LookupError extends Error {
    constructor(info) {
      super(info.kind);
      this.info = info;
    }
  }

  async function getJson(path) {
    let response;
    try {
      response = await fetch(`${API}${path}`, { headers: { Accept: "application/vnd.github+json" } });
    } catch (error) {
      throw new LookupError({ kind: "network" });
    }
    if (!response.ok) {
      const headers = {};
      for (const name of ["x-ratelimit-remaining", "x-ratelimit-reset"]) headers[name] = response.headers.get(name);
      throw new LookupError(apiError(response.status, headers));
    }
    return response.json();
  }

  function cached(login) {
    try {
      const entry = JSON.parse(session?.getItem(CACHE_PREFIX + login.toLowerCase()) || "null");
      return entry && Date.now() - entry.at < CACHE_MS ? entry : null;
    } catch (e) {
      return null;
    }
  }

  // Two requests: the user's own repositories (pushed most recently first) and the last 100 repos
  // they starred. Stars are a bonus, so a failure there doesn't fail the lookup.
  async function lookup(login) {
    const hit = cached(login);
    if (hit) return hit;
    const own = await getJson(`/users/${encodeURIComponent(login)}/repos?per_page=100&sort=pushed&type=owner`);
    let starred = [];
    try {
      starred = await getJson(`/users/${encodeURIComponent(login)}/starred?per_page=100`);
    } catch (error) {
      starred = [];
    }
    const owner = own[0]?.owner || {};
    const entry = {
      at: Date.now(),
      login: owner.login || login,
      isOrg: owner.type === "Organization",
      avatar: owner.avatar_url || "",
      repos: own.map(slimRepo),
      starred: (Array.isArray(starred) ? starred : []).map(slimRepo),
    };
    try { session?.setItem(CACHE_PREFIX + login.toLowerCase(), JSON.stringify(entry)); } catch (e) { /* full or blocked */ }
    return entry;
  }

  // ---- Rendering helpers ---------------------------------------------------------------------

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function link(href, text, className) {
    const anchor = el("a", className, text);
    anchor.href = href;
    return anchor;
  }

  function displayTitle(title) {
    const collapsed = title.split(/\s+/).filter(Boolean).join(" ");
    return collapsed.replace(/^(?::[a-z0-9_+-]+:\s+)+/, "") || collapsed;
  }

  function daysAgo(isoDate) {
    const days = Math.floor((Date.now() - new Date(isoDate + "T00:00:00Z").getTime()) / DAY);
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

  function setAgo(element, isoDate, text) {
    element.textContent = text;
    element.dateTime = isoDate;
    element.title = new Date(isoDate + "T00:00:00Z").toLocaleDateString(pageLocale, { dateStyle: "medium", timeZone: "UTC" });
  }

  function trackerText(key, fallback, values) {
    const text = t(key, values);
    return text === key ? fallback : text;
  }

  function claimComment(repo) {
    const guide = CONTRIBUTING_PATHS.has(repo.contributing) ? repo.contributing : null;
    return "Hi! I'd like to work on this one. Could you assign it to me? " +
      (guide ? `I'll read ${guide} first and open a PR once it's ready.` : "I'll open a PR once it's ready.");
  }

  function badge(list, text, href, className, title) {
    const item = el("li", className);
    const inner = el(href ? "a" : "span", null, text);
    if (title) inner.title = title;
    if (href) {
      inner.href = href;
      inner.target = "_blank";
      inner.rel = "noopener";
    }
    item.append(inner);
    list.append(item);
  }

  // Same markup and classes as the home page card (template#issue-template), with the actions
  // that make sense here: copy a claim comment, fork, track and save (shared with the home page).
  function renderCard(match) {
    const { issue, repo } = match;
    const node = template.content.firstElementChild.cloneNode(true);
    const title = node.querySelector(".issue-title");
    title.href = issue.url;
    title.textContent = displayTitle(issue.title);
    title.append(el("span", "num", ` #${issue.number}`));
    title.title = `${displayTitle(issue.title)} #${issue.number}`;

    const why = node.querySelector(".why");
    why.textContent = whyParts(match, pick?.mergeHealth).map((part) => t(part.key, part.values)).join(" · ");

    const repoLink = node.querySelector(".repo");
    repoLink.href = repo.url;
    repoLink.textContent = issue.repo;
    node.querySelector(".stars").textContent = t("repo.stars", { count: compact.format(repo.stars) });
    node.querySelector(".lang").textContent = repo.language || "";
    node.querySelector(".license").textContent = repo.license && repo.license !== "NOASSERTION" ? repo.license : "";
    setAgo(node.querySelector(".updated"), issue.updated, daysAgo(issue.updated));
    node.querySelector(".repo-desc").textContent = repo.description || "";

    // The why line already gives the merge speed in days, so the chip would only repeat it.
    const signals = node.querySelector(".signals");
    for (const signal of pick ? pick.signals(issue, repo) : []) {
      if (signal.key === "pick.mergeDay" || signal.key === "pick.mergeDays") continue;
      signals.append(el("li", signal.tone, t(signal.key, signal.values)));
    }
    if (!signals.children.length) signals.remove();

    const labels = node.querySelector(".labels");
    labels.setAttribute("aria-label", t("issue.labels"));
    const extra = issue.labels.filter((name) => !LEVEL_LABELS.has(name.toLowerCase()));
    for (const name of extra.slice(0, 4)) labels.append(el("li", null, name));
    if (!labels.children.length) labels.remove();

    const claim = node.querySelector(".claim-copy");
    claim.textContent = t("issue.claimCopy");
    claim.title = t("issue.claimTitle");
    claim.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(claimComment(repo));
      } catch (error) {
        return;
      }
      claim.textContent = t("issue.claimCopied");
      status.textContent = t("issue.claimCopied");
      setTimeout(() => { claim.textContent = t("issue.claimCopy"); }, 2000);
    });
    const fork = node.querySelector(".fork-repo");
    fork.href = `${repo.url}/fork`;
    fork.textContent = t("issue.fork");
    fork.title = t("issue.forkTitle", { name: issue.repo });

    const save = node.querySelector(".save-issue");
    const showSaved = () => {
      const on = savedIssues.has(issue.url);
      save.setAttribute("aria-pressed", String(on));
      save.textContent = t(on ? "issue.saved" : "issue.save");
    };
    save.title = t("issue.saveTitle");
    showSaved();
    save.addEventListener("click", () => {
      savedIssues = readSet(SAVED_KEY);
      if (savedIssues.has(issue.url)) savedIssues.delete(issue.url);
      else savedIssues.add(issue.url);
      try {
        if (savedIssues.size) storage?.setItem(SAVED_KEY, JSON.stringify([...savedIssues].sort()));
        else storage?.removeItem(SAVED_KEY);
      } catch (e) { /* storage unavailable */ }
      showSaved();
    });

    const project = node.querySelector(".only-repo");
    project.href = `../?repo=${encodeURIComponent(issue.repo)}&level=beginner`;
    project.textContent = t("issue.onlyProject");
    project.title = t("issue.onlyAria", { name: issue.repo });

    const trackButton = node.querySelector(".track-issue");
    const trackControls = node.querySelector(".track-controls");
    if (tracker) {
      const trackStatus = node.querySelector(".track-status");
      const trackNext = node.querySelector(".track-next");
      const trackStop = node.querySelector(".track-stop");
      const issueTitle = displayTitle(issue.title);
      const statusLabel = (value) => trackerText(`tracker.status.${value}`, TRACKER_STATUS[value] ?? value);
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
        trackStatus.textContent = statusLabel(entry.status);
        trackStatus.dataset.status = entry.status;
        const next = tracker.nextStatus(entry.status);
        trackNext.hidden = !next;
        if (next) {
          const nextText = trackerText("tracker.next", `Next: ${statusLabel(next)}`, { status: statusLabel(next) });
          trackNext.textContent = nextText;
          trackNext.setAttribute("aria-label", `${nextText} (${issue.repo})`);
        }
        const stopLabel = trackerText("tracker.stop", "Stop tracking");
        trackStop.textContent = stopLabel;
        trackStop.setAttribute("aria-label", `${stopLabel}: ${issueTitle}`);
      };
      renderTrack();
      trackButton.addEventListener("click", () => {
        trackedIssues = tracker.track(tracker.load(storage), { url: issue.url, repo: issue.repo, title: issueTitle }, tracker.today());
        tracker.save(storage, trackedIssues);
        renderTrack();
        (trackNext.hidden ? trackStop : trackNext).focus();
      });
      trackNext.addEventListener("click", () => {
        const next = trackedIssues[issue.url] && tracker.nextStatus(trackedIssues[issue.url].status);
        if (!next) return;
        trackedIssues = tracker.setStatus(trackedIssues, issue.url, next, tracker.today());
        tracker.save(storage, trackedIssues);
        renderTrack();
        if (next === "forked") window.open(`${repo.url}/fork`, "_blank", "noopener");
        if (!tracker.nextStatus(next)) trackStop.focus();
      });
      trackStop.addEventListener("click", () => {
        trackedIssues = tracker.untrack(trackedIssues, issue.url);
        tracker.save(storage, trackedIssues);
        renderTrack();
        trackButton.focus();
      });
    } else {
      trackButton.remove();
      trackControls.remove();
    }

    const level = node.querySelector(".level");
    level.classList.add("beginner");
    level.textContent = t("issue.beginner");
    const comments = node.querySelector(".comments");
    comments.textContent = issue.comments === 1
      ? t("issue.oneComment")
      : t("issue.comments", { count: numberFormat.format(issue.comments), n: issue.comments });
    if (issue.maintainer_replied === true) {
      const reply = el("span", "comments", t("issue.maintainerReplied"));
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
    if (CONTRIBUTING_PATHS.has(repo.contributing)) badge(badges, t("badge.guide"), fileUrl(repo.contributing));
    if (issue.closed_pr) badge(badges, t("badge.closedPr"), issue.url);
    if (!badges.children.length) badges.remove();
    return node;
  }

  // ---- State and flow ------------------------------------------------------------------------

  let current = null; // { entry, profile, skip: Set }

  function setBusy(busy) {
    submit.disabled = busy;
    form.setAttribute("aria-busy", String(busy));
  }

  function clearResults() {
    profileBox.hidden = true;
    profileBox.replaceChildren();
    results.replaceChildren();
    empty.hidden = true;
  }

  function showMessage(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  function errorMessage(error, login) {
    const info = error?.info || { kind: "failed" };
    if (info.kind === "missing") return t("forYou.notFound", { login });
    if (info.kind === "rate") {
      const time = info.reset
        ? new Date(info.reset).toLocaleTimeString(pageLocale, { hour: "numeric", minute: "2-digit" })
        : "";
      return time ? t("forYou.rateLimitedUntil", { time }) : t("forYou.rateLimited");
    }
    if (info.kind === "network") return t("forYou.network");
    return t("forYou.failed");
  }

  function writeUrl(login, skip) {
    const url = login ? shareUrl(location.href, login, skip) : location.pathname;
    history.replaceState(null, "", url);
  }

  async function run(login, { skip = [], focusResults = false, rememberResult = false } = {}) {
    clearResults();
    setBusy(true);
    showMessage(t("forYou.loading", { login }));
    let entry;
    try {
      [entry] = await Promise.all([lookup(login), loadData()]);
    } catch (error) {
      setBusy(false);
      showMessage(error instanceof LookupError ? errorMessage(error, login) : t("forYou.dataFailed"));
      return;
    }
    setBusy(false);
    const profile = buildProfile(entry.repos, entry.starred, { login: entry.login });
    current = {
      entry,
      profile,
      skip: new Set(skip.filter((name) => profile.languages.some((l) => l.name === name))),
      remember: rememberResult,
    };
    writeUrl(entry.login, current.skip);
    if (rememberResult) saveRemembered(storage, entry.login, current.skip, remember.checked);
    document.title = t("forYou.resultTitle", { login: entry.login });
    renderAll();
    if (focusResults) document.getElementById("for-you-summary")?.focus();
  }

  function renderAll() {
    const { entry, profile, skip } = current;
    const picks = rankIssues(data, profile, { skip, hidden: readSet(HIDDEN_KEY), pick });
    const groups = groupPicks(picks);
    const total = groups.reduce((sum, group) => sum + Math.min(group.picks.length, MAX_PER_GROUP), 0);
    renderProfile(entry, profile, skip, total > 0);
    if (!entry.repos.length) {
      showMessage("");
      renderEmpty(t("forYou.noRepos", { login: entry.login }), profile);
      return;
    }
    if (!profile.languages.length && !profile.topics.length) {
      showMessage("");
      renderEmpty(t("forYou.noLanguages", { login: entry.login }), profile);
      return;
    }
    showMessage(total
      ? t("forYou.found", { count: numberFormat.format(total), n: total, login: entry.login })
      : "");
    if (!total) {
      renderEmpty(t("forYou.noMatches", { login: entry.login }), profile);
      return;
    }
    for (const group of groups) results.append(renderGroup(group));
  }

  function renderProfile(entry, profile, skip, hasPicks = true) {
    profileBox.replaceChildren();
    profileBox.hidden = false;
    const head = el("div", "for-you-who");
    if (entry.avatar) {
      const img = el("img", "for-you-avatar");
      img.src = `${entry.avatar}${entry.avatar.includes("?") ? "&" : "?"}s=80`;
      img.alt = "";
      img.width = 40;
      img.height = 40;
      img.loading = "lazy";
      head.append(img);
    }
    const who = el("div");
    const name = el("h2", "for-you-name");
    name.id = "for-you-summary";
    name.tabIndex = -1;
    name.append(link(`https://github.com/${entry.login}`, entry.login));
    const facts = el("p", "for-you-facts", t(entry.isOrg ? "forYou.factsOrg" : "forYou.facts", {
      repos: numberFormat.format(entry.repos.length), starred: numberFormat.format(entry.starred.length), n: entry.repos.length,
    }));
    who.append(name, facts);
    head.append(who);
    profileBox.append(head);

    const shown = profile.languages.filter((language) => language.share >= MIN_SHARE || skip.has(language.name));
    if (shown.length) {
      const fieldset = el("fieldset", "for-you-languages");
      fieldset.append(el("legend", null, t("forYou.languages")));
      for (const language of shown) {
        const label = el("label");
        const box = el("input");
        box.type = "checkbox";
        box.checked = !skip.has(language.name);
        box.value = language.name;
        box.addEventListener("change", () => {
          if (box.checked) current.skip.delete(language.name);
          else current.skip.add(language.name);
          writeUrl(entry.login, current.skip);
          if (current.remember) saveRemembered(storage, entry.login, current.skip, remember.checked);
          results.replaceChildren();
          empty.hidden = true;
          renderAll();
          profileBox.querySelector(`input[value="${CSS.escape(language.name)}"]`)?.focus();
        });
        const detail = language.repos
          ? t("forYou.languageRepos", { count: numberFormat.format(language.repos), n: language.repos })
          : t("forYou.languageStarred");
        label.append(box, el("span", "for-you-language", language.name), el("span", "for-you-detail", detail));
        fieldset.append(label);
      }
      profileBox.append(fieldset);
    }
    if (profile.topics.length) {
      const topics = el("p", "for-you-topics");
      topics.append(el("span", "for-you-label", t("forYou.topics")), ` ${profile.topics.slice(0, 8).join(", ")}`);
      profileBox.append(topics);
    }
    if (entry.isOrg) profileBox.append(el("p", "for-you-note", t("forYou.orgNote", { login: entry.login })));

    const share = el("p", "for-you-share");
    const button = el("button", "link-button", t("forYou.copyLink"));
    button.type = "button";
    const shareStatus = el("span", "visually-hidden");
    shareStatus.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(shareUrl(location.href, entry.login, current.skip));
      } catch (error) {
        return;
      }
      button.textContent = t("forYou.copied");
      shareStatus.textContent = t("forYou.copied");
      setTimeout(() => { button.textContent = t("forYou.copyLink"); shareStatus.textContent = ""; }, 2000);
    });
    const again = el("button", "link-button", t("forYou.another"));
    again.type = "button";
    again.addEventListener("click", () => {
      input.value = "";
      input.focus();
    });
    if (hasPicks) share.append(button, shareStatus);
    share.append(again);
    profileBox.append(share);
  }

  function renderGroup(group) {
    const section = el("section", "for-you-group");
    const heading = el("h2");
    const id = `group-${(group.language || "other").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    heading.id = id;
    section.setAttribute("aria-labelledby", id);
    heading.textContent = group.language ?? t("forYou.otherGroup");
    const count = Math.min(group.picks.length, MAX_PER_GROUP);
    heading.append(el("span", "for-you-count", ` ${t("forYou.groupCount", { count: numberFormat.format(count), n: count })}`));
    section.append(heading);
    const list = el("ol", "issue-list");
    const picks = group.picks.slice(0, MAX_PER_GROUP);
    picks.slice(0, PER_GROUP).forEach((match) => list.append(renderCard(match)));
    section.append(list);
    if (picks.length > PER_GROUP) {
      const more = el("div", "more");
      const button = el("button", null, t("forYou.showMore", {
        count: numberFormat.format(picks.length - PER_GROUP), n: picks.length - PER_GROUP, language: group.language ?? "",
      }));
      button.type = "button";
      button.addEventListener("click", () => {
        const first = list.children.length;
        picks.slice(PER_GROUP).forEach((match) => list.append(renderCard(match)));
        more.remove();
        list.children[first]?.querySelector(".issue-title")?.focus();
      });
      more.append(button);
      section.append(more);
    }
    return section;
  }

  function renderEmpty(message, profile) {
    empty.hidden = false;
    empty.querySelector(".for-you-empty-text").textContent = message;
    const list = empty.querySelector(".for-you-empty-links");
    list.replaceChildren();
    // The user's own languages first, then the languages with the most beginner issues right now.
    const slugs = data?.language_slugs || {};
    const counts = new Map();
    for (const issue of data?.issues || []) {
      const name = data.repositories?.[issue.repo]?.language;
      if (issue.level === "beginner" && slugs[name]) counts.set(name, (counts.get(name) || 0) + 1);
    }
    const busiest = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a));
    const names = [...new Set([...(profile?.languages || []).map((language) => language.name), ...busiest])];
    for (const name of names.filter((candidate) => slugs[candidate]).slice(0, 4)) {
      const item = el("li");
      item.append(link(`../beginner/${slugs[name]}/`, t("forYou.languagePage", { language: name })));
      list.append(item);
    }
    const all = el("li");
    all.append(link("../beginner/", t("forYou.allBeginner")));
    list.append(all);
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const login = parseUsername(input.value);
    input.setAttribute("aria-invalid", String(!login));
    if (!login) {
      clearResults();
      showMessage(t(input.value.trim() ? "forYou.invalid" : "forYou.enterName"));
      input.focus();
      return;
    }
    input.value = login;
    run(login, { focusResults: true, rememberResult: true });
  });
  input.addEventListener("input", () => input.removeAttribute("aria-invalid"));
  remember.addEventListener("change", () => {
    if (!remember.checked) {
      forgetRemembered(storage);
      return;
    }
    const login = parseUsername(input.value);
    const same = Boolean(login) && current?.entry.login.toLowerCase() === login.toLowerCase();
    saveRemembered(storage, login, same ? current.skip : [], true);
    if (same) current.remember = true;
  });

  loadData().catch(() => { /* shown when a lookup needs it */ });
  const params = new URLSearchParams(location.search);
  const initial = initialLookup(params, remembered);
  if (initial) {
    input.value = initial.login;
    // A shared ?u= link for someone else never replaces the saved lookup; the same name keeps it in sync.
    const own = Boolean(remembered) && initial.login.toLowerCase() === remembered.login.toLowerCase();
    run(initial.login, { skip: initial.skip, rememberResult: own });
  }
})();
