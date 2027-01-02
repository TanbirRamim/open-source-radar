// /for-you/: issues that match a GitHub user's languages and topics, for a first PR or the next one.
// The browser asks the public GitHub API directly (no token: the user's repositories, their stars,
// and one search for PRs merged outside the user's own account, see history.js) and reads Radar's own
// data/issues.json; nothing is sent to Radar. With no merged PRs elsewhere the page shows beginner
// issues ("First issues"); with one or more it starts with open issues in the projects the user
// already merged in, then adds help wanted issues ("Next step"). The profile and ranking functions
// are pure, so scripts/site_for_you.test.mjs runs them in Node; the page code at the bottom only
// runs in a browser.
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
      return login ? { login, skip: cleanLanguages(saved.skip), includeStarred: saved.stars !== false } : null;
    } catch (error) {
      return null;
    }
  }

  function saveRemembered(storage, login, skip = [], enabled = false, includeStarred = true) {
    const valid = parseUsername(login);
    if (!enabled || !valid) return;
    try {
      const saved = { login: valid, skip: cleanLanguages(skip) };
      if (!includeStarred) saved.stars = false;
      storage?.setItem(REMEMBER_KEY, JSON.stringify(saved));
    } catch (error) { /* storage unavailable */ }
  }

  function forgetRemembered(storage) {
    try { storage?.removeItem(REMEMBER_KEY); } catch (error) { /* storage unavailable */ }
  }

  // An explicit shared URL takes priority, including when its username is invalid. A link that only
  // names the remembered login (no skip= or no stars=) keeps what was remembered for that part, so it
  // isn't saved over.
  function initialLookup(params, remembered) {
    if (!params.has("u")) return remembered;
    const login = parseUsername(params.get("u"));
    if (!login) return null;
    const saved = remembered?.login.toLowerCase() === login.toLowerCase() ? remembered : null;
    return {
      login,
      skip: saved && !params.has("skip") ? saved.skip : cleanLanguages((params.get("skip") || "").split(",")),
      // Starred repos count unless the link says stars=0.
      includeStarred: params.has("stars") ? params.get("stars") !== "0" : saved?.includeStarred !== false,
    };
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

  // When a visitor looks up their own account and Radar is among its stars (the lookup reads the last 100),
  // both star lines count as shown in this browser from then on (markStarred in site.js; forYou.privacy
  // tells the visitor). A shared ?u= link to someone else's picks is not the visitor's own lookup, so
  // opening one can't turn the lines off.
  const RADAR_REPO = "tanbirramim/open-source-radar";
  function noteStarred(profile, own, storage, chrome) {
    if (!own || !profile?.starred?.has(RADAR_REPO)) return false;
    return Boolean(chrome?.markStarred?.(storage));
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

  // pick.score gives a beginner-labelled issue 3 extra points. Help wanted issues get the same
  // points back wherever the level shouldn't decide on its own: the quality bar and the projects
  // you already know.
  const BEGINNER_BONUS = 3;
  // Next step mode lifts help wanted issues by half the beginner bonus, so the language lists mix
  // both levels (about half each on real profiles, 2026-12-25). From BIG_AFTER merged PRs elsewhere
  // the lift is the whole bonus and bigger issues lead (about three in four). Everything keeps
  // Radar's usual score, where beginner issues lead (about two in three).
  const NEXT_BOOST = BEGINNER_BONUS / 2;
  const BIG_BOOST = BEGINNER_BONUS;
  const BIG_AFTER = 3;
  // Projects where outside contributors come back (pick.keepsContributors, needs returning_authors).
  const KEEPS_BOOST = 2;
  const levelNeutral = (issue, quality) => quality + (issue.level === "beginner" ? 0 : BEGINNER_BONUS);
  const keeps = (pick, repo) => Boolean(pick?.keepsContributors?.(repo));

  // Higher is a better match. Language first, then shared topics and stars on the project, then
  // Radar's own "good first issue" score (merge speed, quiet thread, rules), then recent activity.
  // levelBoost is added to a help wanted issue's quality (Next step mode). Returns null for an issue
  // that matches nothing in the profile.
  function matchIssue(issue, repo, profile, { skip = new Set(), now = Date.now(), pick, levelBoost = 0 } = {}) {
    const language = languageMatch(profile, repo.language, skip);
    const userTopics = new Set(profile.topics);
    const topics = (repo.topics || []).filter((topic) => userTopics.has(topic) && !isGenericTopic(topic));
    const starred = profile.starred.has(issue.repo.toLowerCase());
    // A language you switched off stays off, even for a starred project or a shared topic.
    if (repo.language && skip.has(repo.language)) return null;
    // Without a language match, one shared topic ("ai", "data") is too thin; ask for two, or a star.
    if (!language && !starred && topics.length < 2) return null;
    const quality = pick ? pick.score(issue, repo, now) : 0;
    const adjusted = quality + (issue.level === "beginner" ? 0 : levelBoost);
    const updatedDays = (now - Date.parse(issue.updated + "T00:00:00Z")) / DAY;
    let score = language ? 10 * Math.sqrt(language.share) : 0;
    score += 2 * Math.min(3, topics.length);
    if (starred) score += 6;
    score += 0.8 * Math.max(-6, Math.min(12, adjusted));
    if (keeps(pick, repo)) score += KEEPS_BOOST;
    if (updatedDays <= 14) score += 1;
    else if (updatedDays > 365) score -= 1;
    return { issue, repo, score, quality, language, topics: topics.slice(0, 3), starred };
  }

  // Shared by every list: open issues worth showing at all. Skips 20+ comment threads, trackers,
  // the user's own repositories, projects hidden on the home page, projects where outside PRs stall
  // and projects whose team takes you in first. Returns the repository, or null.
  function eligible(issue, data, { login, hidden, pick }) {
    // A thread with 20+ comments is rarely a calm pick, whatever the label says.
    if (issue.comments >= 20 || hidden.has(issue.repo) || isMetaIssue(issue.title)) return null;
    if (login && issue.repo.toLowerCase().startsWith(`${login}/`)) return null;
    const repo = data.repositories?.[issue.repo];
    if (!repo || (pick && (pick.teamFirst(repo) || pick.heldBackFromPicks(repo)))) return null;
    return repo;
  }

  // Best match per project (one issue each, so ten picks are ten places to try). levels says which
  // issue levels count: ["beginner"] for First issues, both levels in Next step and Everything (and
  // ["help-wanted"] for the button under a short First issues list, see offerHelpWanted). exclude holds repositories already shown in
  // "In projects you already know". pick is window.RadarPick (site/assets/pick.js); without it only
  // the profile match counts.
  function rankIssues(data, profile, {
    skip = new Set(), hidden = new Set(), now = Date.now(), pick, levels = ["beginner"], levelBoost = 0, exclude = new Set(),
  } = {}) {
    const login = (profile.login || "").toLowerCase();
    const best = new Map();
    for (const issue of data.issues || []) {
      if (!levels.includes(issue.level) || exclude.has(issue.repo.toLowerCase())) continue;
      const repo = eligible(issue, data, { login, hidden, pick });
      if (!repo) continue;
      const match = matchIssue(issue, repo, profile, { skip, now, pick, levelBoost });
      // The quality bar ignores the level, so a good help wanted issue isn't dropped for its label.
      if (!match || (pick && levelNeutral(issue, match.quality) <= 0)) continue;
      const current = best.get(issue.repo);
      if (!current || match.score > current.score || (match.score === current.score && issue.created > current.issue.created)) {
        best.set(issue.repo, match);
      }
    }
    return [...best.values()].sort((a, b) => b.score - a.score || b.issue.created.localeCompare(a.issue.created));
  }

  // Open issues of any level in projects where the user already has merged PRs, up to perProject
  // each: going deeper in a project you know usually beats starting over somewhere new. known maps
  // a lowercased "owner/name" to { count, last } (RadarHistory.byRepo), counted in the PRs the
  // search returned, which are the latest 100 for very active people; for ranking that's the point,
  // since recent work says more than old totals. Projects rank by how much and how recently you
  // merged there plus their best issue; the list then takes the best issue of every project before
  // anyone's second, so the first cards are different projects.
  function rankKnown(data, known, profile, {
    skip = new Set(), hidden = new Set(), now = Date.now(), pick, perProject = 3,
  } = {}) {
    const login = (profile.login || "").toLowerCase();
    const projects = new Map();
    for (const issue of data.issues || []) {
      const history = known.get(issue.repo.toLowerCase());
      if (!history) continue;
      const repo = eligible(issue, data, { login, hidden, pick });
      if (!repo || (repo.language && skip.has(repo.language))) continue;
      const quality = pick ? pick.score(issue, repo, now) : 0;
      const neutral = levelNeutral(issue, quality);
      if (pick && neutral <= 0) continue;
      const lastDays = (now - Date.parse(history.last)) / DAY;
      const updatedDays = (now - Date.parse(issue.updated + "T00:00:00Z")) / DAY;
      let score = 3 * Math.log2(1 + history.count);
      if (lastDays <= 90) score += 3;
      else if (lastDays <= 365) score += 1.5;
      score += 0.8 * Math.max(-6, Math.min(12, neutral));
      if (keeps(pick, repo)) score += KEEPS_BOOST;
      if (updatedDays <= 14) score += 1;
      else if (updatedDays > 365) score -= 1;
      const match = {
        issue, repo, score, quality, language: null, topics: [], starred: false,
        known: { count: history.count, last: history.last },
      };
      const key = issue.repo.toLowerCase();
      if (!projects.has(key)) projects.set(key, []);
      projects.get(key).push(match);
    }
    const byScore = (a, b) => b.score - a.score || b.issue.created.localeCompare(a.issue.created);
    const ordered = [...projects.values()]
      .map((list) => list.sort(byScore).slice(0, perProject))
      .sort((a, b) => byScore(a[0], b[0]));
    const out = [];
    for (let round = 0; round < perProject; round += 1) {
      for (const list of ordered) if (list[round]) out.push(list[round]);
    }
    return out;
  }

  // The three views. Automatic: no merged PRs in other projects (or an organization) means First
  // issues, one or more means Next step. The segmented control on the page overrides it, and the
  // choice travels in the link as ?mode=.
  const MODES = ["first", "next", "all"];
  const parseMode = (value) => (MODES.includes(value) ? value : null);
  function decideMode(history, { isOrg = false } = {}) {
    return !isOrg && Number(history?.total) > 0 ? "next" : "first";
  }

  // levels for the language lists, whether "In projects you already know" shows, and how much a
  // help wanted issue is lifted (see NEXT_BOOST).
  function modeSettings(mode, merged = 0) {
    if (mode === "next") {
      return { levels: ["beginner", "help-wanted"], known: true, levelBoost: merged >= BIG_AFTER ? BIG_BOOST : NEXT_BOOST };
    }
    if (mode === "all") return { levels: ["beginner", "help-wanted"], known: true, levelBoost: 0 };
    return { levels: ["beginner"], known: false, levelBoost: 0 };
  }

  // "October" for this year, "October 2025" for an earlier one.
  function monthLabel(iso, { now = Date.now(), locale = "en" } = {}) {
    const date = new Date(iso);
    const sameYear = date.getUTCFullYear() === new Date(now).getUTCFullYear();
    return new Intl.DateTimeFormat(locale, sameYear
      ? { month: "long", timeZone: "UTC" }
      : { month: "long", year: "numeric", timeZone: "UTC" }).format(date);
  }

  // "since March" for this year, "since 2024" for an earlier one.
  function sinceLabel(iso, { now = Date.now(), locale = "en" } = {}) {
    const date = new Date(iso);
    if (date.getUTCFullYear() === new Date(now).getUTCFullYear()) return monthLabel(iso, { now, locale });
    return new Intl.DateTimeFormat(locale, { year: "numeric", timeZone: "UTC" }).format(date);
  }

  const FILTER_LABELS = { docs: "forYou.filterDocs", quiet: "forYou.filterQuiet", small: "forYou.filterSmall" };
  const FILTERS = Object.keys(FILTER_LABELS);
  function parseOnly(value) {
    const names = (value || "").split(",");
    return new Set(FILTERS.filter((name) => names.includes(name)));
  }

  function filterPicks(picks, only, pick) {
    if (!only.size) return picks;
    return picks.filter(({ issue, repo }) =>
      (!only.has("docs") || pick.isDocsIssue(issue)) &&
      (!only.has("quiet") || issue.comments === 0) &&
      (!only.has("small") || pick.smallProject(repo)));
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

  // First issues only lists beginner issues, which can leave a less common language with one or two
  // picks, or none. Each group with fewer than FEW_PICKS gets the help wanted matches (wanted, ranked
  // by rankIssues) that its button can add. A language the user writes with no beginner picks gets an
  // empty group when it has some to offer, in the slots the other groups leave free.
  const FEW_PICKS = 3;
  function offerHelpWanted(groups, wanted, { maxGroups = 6 } = {}) {
    const offers = groupPicks(wanted, { maxGroups: Infinity });
    const out = groups.map((group) => ({
      ...group,
      wanted: group.picks.length < FEW_PICKS ? offers.find((offer) => offer.language === group.language)?.picks ?? [] : [],
    }));
    const named = out.filter((group) => group.language !== null);
    const missing = offers.filter((offer) => offer.language !== null && !offer.related &&
      !named.some((group) => group.language === offer.language));
    for (const offer of missing.slice(0, Math.max(0, maxGroups - named.length))) {
      named.push({ language: offer.language, related: null, picks: [], wanted: offer.picks });
    }
    // Same order as groupPicks: languages the user writes by share, then relatives, then the rest.
    const share = (group) => (group.picks[0] ?? group.wanted[0]).language.share;
    named.sort((a, b) => Number(Boolean(a.related)) - Number(Boolean(b.related)) || share(b) - share(a));
    return [...named, ...out.filter((group) => group.language === null)];
  }

  // The one-line "why" under each pick, as message keys so the page can translate them. month turns
  // an ISO date into "October" (monthLabel in the page's locale); keepsContributors is
  // RadarPick.keepsContributors, so "Outside contributors come back here" shows once the data has it.
  // latest is how many PRs the counts come from when GitHub has more (summarize's shown when the
  // history isn't complete), so a count is never read as a total.
  function whyParts(match, mergeHealth, { month = (iso) => String(iso).slice(0, 7), keepsContributors, latest = null } = {}) {
    const parts = [];
    const language = match.language;
    if (match.known) {
      const { count, last } = match.known;
      parts.push(latest
        ? { key: "forYou.whyKnownLatest", values: { count, n: count, shown: latest, month: month(last) } }
        : { key: "forYou.whyKnown", values: { count, n: count, month: month(last) } });
    } else if (language && !language.related) {
      const { name, repos } = language.entry;
      if (repos > 0) parts.push({ key: "forYou.whyLanguage", values: { language: name, count: repos, n: repos } });
      else parts.push({ key: "forYou.whyStarredLanguage", values: { language: name } });
    } else if (language) {
      parts.push({ key: "forYou.whyRelated", values: { language: match.repo.language, related: language.related } });
    }
    if (typeof keepsContributors === "function" && keepsContributors(match.repo)) parts.push({ key: "forYou.whyComesBack", values: {} });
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

  // The link that reopens these picks: the username, any languages switched off, the view when
  // someone picked one by hand (the automatic choice needs no parameter), and stars=0 when starred
  // repos don't count.
  function shareUrl(base, login, skip = [], mode = null, only = new Set(), includeStarred = true) {
    const url = new URL(base);
    url.search = "";
    url.hash = "";
    url.searchParams.set("u", login);
    const languages = [...skip].sort();
    if (languages.length) url.searchParams.set("skip", languages.join(","));
    if (parseMode(mode)) url.searchParams.set("mode", mode);
    if (!includeStarred) url.searchParams.set("stars", "0");
    if (only.size) url.searchParams.set("only", FILTERS.filter((name) => only.has(name)).join(","));
    return url.toString();
  }

  const api = {
    parseUsername, slimRepo, buildProfile, matchIssue, rankIssues, rankKnown, filterPicks, parseOnly, groupPicks, offerHelpWanted, whyParts, apiError, shareUrl,
    decideMode, parseMode, modeSettings, monthLabel, sinceLabel, isGenericTopic, isMetaIssue, RELATED, MIN_SHARE,
    BEGINNER_BONUS, BIG_AFTER, loadRemembered, saveRemembered, forgetRemembered, initialLookup, noteStarred,
  };
  if (typeof window !== "undefined") window.RadarForYou = api;
  if (typeof globalThis !== "undefined") globalThis.RadarForYou = api;
  if (typeof document === "undefined" || !document.getElementById("for-you-form")) return;

  // ---- Page ----------------------------------------------------------------------------------

  const { locale, t: siteT, messages } = window.RadarI18n;
  const pick = window.RadarPick;
  const tracker = window.RadarTracker;
  const radarHistory = window.RadarHistory;
  // Like pageT in i18n.js: a locale without this page's strings gets the whole page in English,
  // including the shared card strings, so one translated chip can't sit in an English page.
  // The locale file loads async from <head> and can still be on its way when this deferred script
  // runs, so setPageLocale() runs again once i18n.js says it's in (see RadarI18n.ready below).
  let pageLocale, numberFormat, compact;
  function setPageLocale() {
    pageLocale = Object.hasOwn(messages[locale], "forYou.title") ? locale : "en";
    numberFormat = new Intl.NumberFormat(pageLocale);
    compact = new Intl.NumberFormat(pageLocale, { notation: "compact", maximumFractionDigits: 1 });
  }
  setPageLocale();
  const englishPlurals = new Intl.PluralRules("en");
  function t(key, values = {}) {
    if (pageLocale === locale) return siteT(key, values);
    let template = messages.en[key] ?? key;
    if (typeof template === "object") template = template[englishPlurals.select(values.n)] ?? template.other;
    return template.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  }
  const month = (iso) => monthLabel(iso, { locale: pageLocale });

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
  const TRACKER_STATUS = { tracked: "Tracking", claimed: "Claimed", forked: "Forked", pr: "PR opened", merged: "Merged" };

  const storage = (() => { try { return window.localStorage; } catch (e) { return null; } })();
  const session = (() => { try { return window.sessionStorage; } catch (e) { return null; } })();
  const savedLookup = loadRemembered(storage);
  remember.checked = Boolean(savedLookup);
  const readSet = (key) => {
    try {
      const list = JSON.parse(storage?.getItem(key) || "[]");
      return new Set(Array.isArray(list) ? list.filter((item) => typeof item === "string") : []);
    } catch (e) {
      return new Set();
    }
  };
  // Same format as the home page's saveHidden: sorted names, no key when empty.
  const writeSet = (key, set) => {
    try {
      if (set.size) storage?.setItem(key, JSON.stringify([...set].sort()));
      else storage?.removeItem(key);
    } catch (e) { /* full or blocked */ }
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

  // PRs merged outside the user's own account (history.js keeps its own cache and has its own rate
  // limit). It's extra: a failure leaves the page in First issues mode and says why.
  async function loadHistory(entry) {
    if (entry.isOrg || !radarHistory) return { history: null, historyError: null };
    try {
      return { history: await radarHistory.load(entry.login, { storage: session }), historyError: null };
    } catch (error) {
      return { history: null, historyError: error?.info || { kind: "failed" } };
    }
  }

  // Three requests: the user's own repositories (pushed most recently first), then the last 100 repos
  // they starred and the merged-PR search side by side. Stars and history are a bonus, so a failure
  // there doesn't fail the lookup. Organizations can't author PRs, so they skip the search.
  async function lookup(login) {
    const hit = cached(login);
    if (hit) return { entry: hit, ...(await loadHistory(hit)) };
    const own = await getJson(`/users/${encodeURIComponent(login)}/repos?per_page=100&sort=pushed&type=owner`);
    const owner = own[0]?.owner || {};
    const base = { login: owner.login || login, isOrg: owner.type === "Organization" };
    const [starred, extra] = await Promise.all([
      getJson(`/users/${encodeURIComponent(login)}/starred?per_page=100`).catch(() => []),
      loadHistory(base),
    ]);
    const entry = {
      at: Date.now(),
      ...base,
      avatar: owner.avatar_url || "",
      repos: own.map(slimRepo),
      starred: (Array.isArray(starred) ? starred : []).map(slimRepo),
    };
    try { session?.setItem(CACHE_PREFIX + login.toLowerCase(), JSON.stringify(entry)); } catch (e) { /* full or blocked */ }
    return { entry, ...extra };
  }

  // Stars for the top projects in the summary, from Radar's data when the project is listed. The
  // rest come from one repository search after the results are on the page (fillStars); stars are
  // extra, so nothing waits for them and a failed search just leaves them out.
  function listedStars(groups) {
    const index = new Map(Object.keys(data?.repositories || {}).map((name) => [name.toLowerCase(), name]));
    const stars = {};
    for (const group of groups) {
      const listed = data?.repositories?.[index.get(group.repo.toLowerCase())];
      if (typeof listed?.stars === "number") stars[group.repo.toLowerCase()] = listed.stars;
    }
    return stars;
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
    // Same text as claimComment() in app.js: a plan, not a request to be assigned.
    return "Hi! I'd like to work on this. My plan: [one line on what you'll change]. " +
      (guide ? `I'll read ${guide} first. ` : "") + "Is anyone else on it?";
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
    why.textContent = whyParts(match, pick?.mergeHealth, { month, keepsContributors: pick?.keepsContributors, latest: latestCount() })
      .map((part) => t(part.key, part.values)).join(" · ");

    const repoLink = node.querySelector(".repo");
    repoLink.href = repo.url;
    repoLink.textContent = issue.repo;
    node.querySelector(".stars").textContent = t("repo.stars", { count: compact.format(repo.stars) });
    const owner = node.querySelector(".issue-owner");
    owner.src = `https://avatars.githubusercontent.com/${encodeURIComponent(issue.repo.split("/")[0])}?s=64`;
    const lang = node.querySelector(".lang");
    lang.textContent = repo.language || "";
    if (repo.language) {
      const dot = el("span", "lang-dot");
      dot.dataset.lang = repo.language;
      dot.setAttribute("aria-hidden", "true");
      lang.prepend(dot);
    }
    const more = node.querySelector(".row-more summary");
    more.textContent = t("issue.more");
    more.title = t("issue.moreTitle", { name: issue.repo });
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
      setTimeout(() => { claim.textContent = t("issue.claimCopy"); }, 4000);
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

    // Cards in "projects you already know" mix levels, so their project link keeps every level.
    const project = node.querySelector(".only-repo");
    project.href = `../?repo=${encodeURIComponent(issue.repo)}${match.known ? "" : `&level=${encodeURIComponent(issue.level)}`}`;
    project.textContent = t("issue.onlyProject");
    project.title = t("issue.onlyAria", { name: issue.repo });

    const trackButton = node.querySelector(".track-issue");
    const trackControls = node.querySelector(".track-controls");
    if (tracker) {
      const trackStatus = node.querySelector(".track-status");
      const trackNext = node.querySelector(".track-next");
      const trackClaim = node.querySelector(".track-claim");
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
        const next = tracker.nextStatus(entry.status);
        trackNext.hidden = !next;
        if (next) {
          // While the next step is a comment on GitHub, this button is how you say it's done.
          const nextText = next === "claimed"
            ? trackerText("tracker.claimedIt", "I've claimed it")
            : trackerText("tracker.next", `Next: ${statusLabel(next)}`, { status: statusLabel(next) });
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
        trackButton.closest("details")?.removeAttribute("open");
        (trackClaim.hidden ? (trackNext.hidden ? trackStop : trackNext) : trackClaim).focus();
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
        // "Track this" is back in the closed More menu, so the keyboard goes to the menu's button.
        (trackButton.closest("details")?.querySelector("summary") ?? trackButton).focus();
      });
    } else {
      trackButton.remove();
      trackControls.remove();
    }

    // Same chip as the home page: "Help wanted" is jargon, so it links to the glossary.
    let level = node.querySelector(".level");
    if (issue.level === "help-wanted") {
      const chip = link(GLOSSARY_URL, "", level.className);
      chip.target = "_blank";
      chip.rel = "noopener";
      chip.title = t("glossary.helpWanted");
      level.replaceWith(chip);
      level = chip;
    }
    level.classList.add(issue.level === "beginner" ? "beginner" : "help-wanted");
    level.textContent = t(issue.level === "beginner" ? "issue.beginner" : "issue.helpWanted");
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

  // { entry, profile, includeStarred, skip: Set, history, historyError, summary, stars, known: Map, auto, mode }.
  // auto is the view the history points to; mode is one picked with the control, or null.
  let current = null;
  const viewMode = () => current.mode ?? current.auto;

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

  const resetTime = (info) => (info.reset
    ? new Date(info.reset).toLocaleTimeString(pageLocale, { hour: "numeric", minute: "2-digit" })
    : "");

  function errorMessage(error, login) {
    const info = error?.info || { kind: "failed" };
    if (info.kind === "missing") return t("forYou.notFound", { login });
    if (info.kind === "rate") {
      const time = resetTime(info);
      return time ? t("forYou.rateLimitedUntil", { time }) : t("forYou.rateLimited");
    }
    if (info.kind === "network") return t("forYou.network");
    return t("forYou.failed");
  }

  // Why there's no "so far" line when the merged-PR search didn't answer.
  function historyNote(info, login) {
    if (info.kind === "rate") {
      const time = resetTime(info);
      return time ? t("forYou.historyRateUntil", { time }) : t("forYou.historyRate");
    }
    if (info.kind === "missing") return t("forYou.historyMissing", { login });
    return t("forYou.historyFailed", { login });
  }

  // How many PRs the per-project counts come from, when that's not all of them.
  const latestCount = () => (current?.summary && !current.summary.complete ? current.summary.shown : null);

  // The automatic view needs no parameter, a view picked by hand travels as ?mode=.
  const currentLink = () => shareUrl(location.href, current.entry.login, current.skip,
    current.mode && current.mode !== current.auto ? current.mode : null, current.only, current.includeStarred);

  function writeUrl() {
    window.history.replaceState(null, "", currentLink());
    // Phones share the canonical address, which has no name.
    document.querySelector('link[rel="canonical"]')?.remove();
  }

  const profileOf = (entry, includeStarred) =>
    buildProfile(entry.repos, includeStarred ? entry.starred : [], { login: entry.login });

  // Keeps the remembered lookup in step with the language and star choices on the page.
  function rememberChoices() {
    if (current.remember) saveRemembered(storage, current.entry.login, current.skip, remember.checked, current.includeStarred);
  }

  async function run(login, { skip = [], mode = null, only = new Set(), includeStarred = true, focusResults = false, rememberResult = false } = {}) {
    clearResults();
    setBusy(true);
    showMessage(t("forYou.loading", { login }));
    let found;
    try {
      [found] = await Promise.all([lookup(login), loadData()]);
    } catch (error) {
      setBusy(false);
      showMessage(error instanceof LookupError ? errorMessage(error, login) : t("forYou.dataFailed"));
      return;
    }
    const { entry, history, historyError } = found;
    const summary = history?.total > 0 ? radarHistory.summarize(history) : null;
    const stars = summary ? listedStars(summary.top) : {};
    setBusy(false);
    // With the starred repos in, whatever the checkbox says: the star check below and the language
    // choices in the link need the full list.
    const profile = profileOf(entry, true);
    // The visitor's own lookup: typed here, remembered on this device, or the login the tracker knows.
    const trackerLogin = window.RadarChrome?.storedLogin?.(storage);
    const ownLookup = rememberResult || trackerLogin?.toLowerCase() === String(entry.login).toLowerCase();
    noteStarred(profile, ownLookup, storage, window.RadarChrome);
    current = {
      entry, profile: includeStarred ? profile : profileOf(entry, false), includeStarred, history, historyError, summary, stars,
      known: summary ? radarHistory.byRepo(history) : new Map(),
      auto: decideMode(history, { isOrg: entry.isOrg }),
      mode: parseMode(mode), only,
      skip: new Set(skip.filter((name) => profile.languages.some((l) => l.name === name))),
      remember: rememberResult,
      // Groups whose help wanted issues are showing, so a filter or language change keeps them open.
      widened: new Set(),
    };
    writeUrl();
    rememberChoices();
    renderAll();
    if (focusResults) document.getElementById("for-you-summary")?.focus();
    if (summary) fillStars(current);
  }

  // The stars Radar doesn't have, filled into the summary in place (so focus stays put) unless a
  // newer lookup has replaced this one by then.
  function fillStars(state) {
    const missing = state.summary.top.map((group) => group.repo).filter((repo) => !(repo.toLowerCase() in state.stars));
    if (!missing.length || !radarHistory) return;
    radarHistory.loadRepos(missing, { storage: session }).then((found) => {
      if (current !== state) return;
      for (const [key, info] of Object.entries(found)) state.stars[key] = info.stars;
      for (const item of profileBox.querySelectorAll(".for-you-projects li")) {
        const group = state.summary.top.find((entry) => entry.repo.toLowerCase() === item.dataset.repo);
        const detail = item.querySelector(".for-you-detail");
        if (group && detail) detail.textContent = projectDetail(group, state.summary, state.stars);
      }
    }).catch(() => { /* stars are extra */ });
  }

  function renderAll() {
    const { entry, profile, skip, summary, known, only } = current;
    const mode = viewMode();
    const settings = modeSettings(mode, summary?.total || 0);
    const hidden = readSet(HIDDEN_KEY);
    const showKnown = settings.known && Boolean(summary);
    const familiar = showKnown ? rankKnown(data, known, profile, { skip, hidden, pick }) : [];
    const knownPicks = filterPicks(familiar, only, pick).slice(0, MAX_PER_GROUP);
    const exclude = new Set(knownPicks.map((match) => match.issue.repo.toLowerCase()));
    const ranked = rankIssues(data, profile, {
      skip, hidden, pick, levels: settings.levels, levelBoost: settings.levelBoost, exclude,
    });
    let groups = groupPicks(filterPicks(ranked, only, pick));
    if (!settings.levels.includes("help-wanted")) {
      // A project already listed with a beginner issue keeps that one.
      const shown = new Set(groups.flatMap((group) => group.picks.map((match) => match.issue.repo.toLowerCase())));
      const wanted = rankIssues(data, profile, { skip, hidden, pick, levels: ["help-wanted"], exclude: shown });
      groups = offerHelpWanted(groups, filterPicks(wanted, only, pick));
    }
    const listed = groups.reduce((sum, group) => sum + Math.min(group.picks.length, MAX_PER_GROUP), 0);
    // Why the language lists are empty: the empty box when nothing matched at all, or a quiet line
    // under the projects you already know.
    let reason = "";
    if (!entry.repos.length) reason = knownPicks.length ? "forYou.noReposKnown" : "forYou.noRepos";
    else if (!profile.languages.length && !profile.topics.length) reason = "forYou.noLanguages";
    else if (!groups.length) reason = "forYou.noMatches";
    // Only cards on the page count: with a reason, the language lists don't show.
    const total = knownPicks.length + (reason ? 0 : listed);
    document.title = t(mode === "first" ? "forYou.resultTitle" : "forYou.resultTitleNext", { login: entry.login });
    renderProfile(entry, profile, skip, total > 0 || !reason);
    results.replaceChildren();
    empty.hidden = true;
    const values = { count: numberFormat.format(total), n: total, login: entry.login };
    if (!total && reason) showMessage("");
    else if (mode === "first") showMessage(t("forYou.found", values));
    else showMessage(t(knownPicks.length ? "forYou.foundKnown" : "forYou.foundNext", values));
    if (!total && reason && only.size && (familiar.length || ranked.length)) {
      renderEmpty(t("forYou.filteredEmpty"), profile, { browse: false });
      const clear = el("button", "link-button", t("forYou.clearFilters"));
      clear.type = "button";
      clear.addEventListener("click", () => {
        current.only.clear();
        updateFilters("docs");
      });
      empty.querySelector(".for-you-empty-text").append(" ", clear);
      return;
    }
    if (showKnown && (knownPicks.length || !only.size)) {
      // None shown: the language choices or hidden projects may be what keeps them off the page.
      const unfiltered = knownPicks.length ? [] : rankKnown(data, known, profile, { pick });
      const skippedOnly = unfiltered.length ? rankKnown(data, known, profile, { hidden, pick }) : [];
      results.append(renderKnown(knownPicks, summary, { skipped: skippedOnly, hidden: skippedOnly.length ? [] : unfiltered }));
    }
    if (reason) {
      const text = t(reason, { login: entry.login });
      if (knownPicks.length) results.append(el("p", "for-you-note for-you-after", text));
      else renderEmpty(text, profile);
      return;
    }
    for (const group of groups) results.append(renderGroup(group));
  }

  // "5 PRs · 24.6K stars" under a top project, or "of the latest 100" when that's all we read. A
  // hackathon repo with 0 stars says nothing, so stars only show from 1.
  function projectDetail(group, summary, stars) {
    const count = summary.complete
      ? t("forYou.projectPrs", { count: numberFormat.format(group.count), n: group.count })
      : t("forYou.projectPrsLatest", { count: numberFormat.format(group.count), shown: numberFormat.format(summary.shown) });
    const star = stars[group.repo.toLowerCase()];
    return star > 0 ? `${count} · ${t("repo.stars", { count: compact.format(star) })}` : count;
  }

  // "Your open source so far": the totals, a link to all of them on GitHub, and the three projects
  // with the most merged PRs, each linking to the user's PRs there.
  function renderSummary(entry, summary, stars) {
    const box = el("div", "for-you-history");
    const prs = t("forYou.prs", { count: numberFormat.format(summary.total), n: summary.total });
    const projects = t("forYou.projects", { count: numberFormat.format(summary.projects), n: summary.projects });
    const text = summary.complete
      ? t("forYou.history", { prs, projects, since: sinceLabel(summary.since, { locale: pageLocale }) })
      : t("forYou.historyCapped", { prs, projects, shown: numberFormat.format(summary.shown) });
    const all = link(radarHistory.searchPageUrl(entry.login), t("forYou.historyAll"));
    all.target = "_blank";
    all.rel = "noopener";
    const line = el("p", "for-you-history-line");
    line.append(el("span", "for-you-label", t("forYou.historyLabel")), ` ${text} `, all);
    box.append(line);
    // site.js turns on the "What next" rows for people with merged PRs (a CV line, their page).
    if (summary.total > 0 && typeof CustomEvent === "function") {
      document.dispatchEvent?.(new CustomEvent("radar:history", { detail: { merged: summary.total } }));
    }
    const list = el("ul", "for-you-projects");
    list.setAttribute("aria-label", t("forYou.topProjects"));
    for (const group of summary.top) {
      const item = el("li");
      const anchor = link(radarHistory.repoPullsUrl(group.repo, entry.login), group.repo, "for-you-project");
      anchor.target = "_blank";
      anchor.rel = "noopener";
      item.dataset.repo = group.repo.toLowerCase();
      item.append(anchor, el("span", "for-you-detail", projectDetail(group, summary, stars)));
      list.append(item);
    }
    box.append(list);
    return box;
  }

  // Projects you've merged in only come up for people who have some.
  function modeHint(mode) {
    const merged = current.summary?.total || 0;
    if (mode === "first") return t("forYou.hintFirst");
    if (mode === "all") return t(merged ? "forYou.hintAll" : "forYou.hintAllNew");
    if (!merged) return t("forYou.hintNextNew");
    return t(merged >= BIG_AFTER ? "forYou.hintNextBig" : "forYou.hintNext");
  }

  // First issues / Next step / Everything, as a radio group styled as one segmented control.
  function renderModes() {
    const mode = viewMode();
    const fieldset = el("fieldset", "for-you-mode");
    fieldset.append(el("legend", null, t("forYou.mode")));
    const row = el("div", "for-you-mode-row");
    const segments = el("div", "for-you-segments");
    for (const [value, text] of [["first", t("forYou.modeFirst")], ["next", t("forYou.modeNext")], ["all", t("forYou.modeAll")]]) {
      const label = el("label");
      const radio = el("input");
      radio.type = "radio";
      radio.name = "for-you-mode";
      radio.value = value;
      radio.checked = value === mode;
      radio.addEventListener("change", () => {
        if (!radio.checked) return;
        current.mode = value === current.auto ? null : value;
        writeUrl();
        renderAll();
        profileBox.querySelector(`input[name="for-you-mode"][value="${value}"]`)?.focus();
      });
      label.append(radio, el("span", null, text));
      segments.append(label);
    }
    const hint = el("p", "for-you-mode-hint", modeHint(mode));
    hint.id = "for-you-mode-hint";
    fieldset.setAttribute("aria-describedby", hint.id);
    row.append(segments, hint);
    fieldset.append(row);
    return fieldset;
  }

  function updateFilters(name) {
    writeUrl();
    renderAll();
    document.getElementById(`for-you-filter-${name}`)?.focus();
  }

  function renderFilters() {
    const fieldset = el("fieldset", "for-you-languages");
    fieldset.append(el("legend", null, t("forYou.filters")));
    for (const name of FILTERS) {
      const label = el("label");
      const box = el("input");
      box.type = "checkbox";
      box.id = `for-you-filter-${name}`;
      box.checked = current.only.has(name);
      box.addEventListener("change", () => {
        if (box.checked) current.only.add(name);
        else current.only.delete(name);
        updateFilters(name);
      });
      label.append(box, t(FILTER_LABELS[name]));
      fieldset.append(label);
    }
    return fieldset;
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

    if (current.summary) profileBox.append(renderSummary(entry, current.summary, current.stars));
    else if (current.historyError) profileBox.append(el("p", "for-you-note", historyNote(current.historyError, entry.login)));
    profileBox.append(renderModes());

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
          writeUrl();
          rememberChoices();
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
    // No stars (or GitHub didn't answer for them): nothing to leave out, so no checkbox.
    if (entry.starred.length) {
      const label = el("label", "for-you-stars");
      const box = el("input");
      box.type = "checkbox";
      box.id = "for-you-stars";
      box.checked = current.includeStarred;
      box.addEventListener("change", () => {
        current.includeStarred = box.checked;
        current.profile = profileOf(entry, box.checked);
        writeUrl();
        rememberChoices();
        renderAll();
        document.getElementById("for-you-stars")?.focus();
      });
      label.append(box, t("forYou.countStars"));
      profileBox.append(label);
    }
    if (profile.topics.length) {
      const topics = el("p", "for-you-topics");
      topics.append(el("span", "for-you-label", t("forYou.topics")), ` ${profile.topics.slice(0, 8).join(", ")}`);
      profileBox.append(topics);
    }
    if (entry.isOrg) profileBox.append(el("p", "for-you-note", t("forYou.orgNote", { login: entry.login })));

    profileBox.append(renderFilters());
    const share = el("p", "for-you-share");
    const button = el("button", "link-button", t("forYou.copyLink"));
    button.type = "button";
    const shareStatus = el("span", "visually-hidden");
    shareStatus.setAttribute("aria-live", "polite");
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(currentLink());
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

  // A heading with a count, the first PER_GROUP cards, and a button for the rest.
  function renderList(id, title, picks) {
    const section = el("section", "for-you-group");
    const heading = el("h2");
    heading.id = id;
    section.setAttribute("aria-labelledby", id);
    heading.textContent = title;
    heading.append(el("span", "for-you-count", ` ${t("forYou.groupCount", { count: numberFormat.format(picks.length), n: picks.length })}`));
    section.append(heading);
    const list = el("ol", "issue-list");
    picks.slice(0, PER_GROUP).forEach((match) => list.append(renderCard(match)));
    section.append(list);
    if (picks.length > PER_GROUP) {
      const more = el("div", "more");
      const rest = picks.length - PER_GROUP;
      const button = el("button", null, t("forYou.showMore", { count: numberFormat.format(rest), n: rest }));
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

  function renderGroup(group) {
    const id = `group-${(group.language || "other").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    const title = group.language ?? t("forYou.otherGroup");
    const picks = group.picks.slice(0, MAX_PER_GROUP);
    const wanted = (group.wanted ?? []).slice(0, PER_GROUP - picks.length);
    if (!wanted.length) return renderList(id, title, picks);
    if (current.widened.has(group.language)) return renderList(id, title, [...picks, ...wanted]);
    const section = renderList(id, title, picks);
    if (!picks.length) {
      // "0 issues" next to the heading would only repeat the line below it.
      section.querySelector(".for-you-count")?.remove();
      section.querySelector(".issue-list").replaceWith(el("p", "for-you-note", t("forYou.noBeginner", { language: title })));
    }
    const more = el("div", "more");
    const button = el("button", null, t("forYou.showHelpWanted"));
    button.type = "button";
    button.setAttribute("aria-describedby", id);
    button.addEventListener("click", () => {
      current.widened.add(group.language);
      const wider = renderGroup(group);
      section.replaceWith(wider);
      wider.querySelectorAll(".issue-title")[picks.length]?.focus();
    });
    more.append(button);
    section.append(more);
    return section;
  }

  // "In projects you already know". When the language choices or hidden projects keep its issues
  // off the page, say which and offer to show them (skipped: picks only the language choices hide;
  // hidden: picks hidden on this device). When Radar has nothing from those projects, say so and
  // point to their open issues on GitHub instead.
  function renderKnown(picks, summary, { skipped = [], hidden = [] } = {}) {
    if (picks.length) {
      const section = renderList("group-known", t("forYou.known"), picks);
      section.classList.add("for-you-known");
      section.querySelector("h2").tabIndex = -1;
      return section;
    }
    const section = el("section", "for-you-group for-you-known");
    const heading = el("h2", null, t("forYou.known"));
    heading.id = "group-known";
    heading.tabIndex = -1;
    section.setAttribute("aria-labelledby", "group-known");
    const filtered = skipped.length ? skipped : hidden;
    if (filtered.length) {
      const note = el("p", "for-you-known-none", `${t(skipped.length ? "forYou.knownSkipped" : "forYou.knownHidden")} `);
      const show = el("button", "link-button", t("forYou.knownShow"));
      show.type = "button";
      show.addEventListener("click", () => {
        const names = readSet(HIDDEN_KEY);
        for (const match of filtered) {
          if (match.repo.language) current.skip.delete(match.repo.language);
          names.delete(match.issue.repo);
        }
        writeSet(HIDDEN_KEY, names);
        writeUrl();
        rememberChoices();
        renderAll();
        document.getElementById("group-known")?.focus();
      });
      note.append(show);
      section.append(heading, note);
      return section;
    }
    const values = { count: numberFormat.format(summary.projects), n: summary.projects, shown: numberFormat.format(summary.shown) };
    const note = el("p", "for-you-known-none", `${t(summary.complete ? "forYou.knownNone" : "forYou.knownNoneLatest", values)} `);
    const search = link(radarHistory.openIssuesUrl(summary.groups.map((group) => group.repo)), t("forYou.knownSearch"));
    search.target = "_blank";
    search.rel = "noopener";
    note.append(search);
    section.append(heading, note);
    return section;
  }

  function renderEmpty(message, profile, { browse = true } = {}) {
    empty.hidden = false;
    empty.querySelector(".for-you-empty-text").textContent = message;
    const list = empty.querySelector(".for-you-empty-links");
    list.replaceChildren();
    // When only the quick filters emptied the page, clearing them is the way back, so the
    // "browse every beginner issue" links would just be noise.
    list.hidden = !browse;
    list.previousElementSibling.hidden = !browse;
    if (!browse) return;
    // No repos to match on yet: the home page picker gives five first-PR picks for any language.
    const picks = el("li");
    picks.append(link("../#start", t("go.start")));
    list.append(picks);
    // Then the user's own languages, then the languages with the most beginner issues right now.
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
    saveRemembered(storage, login, same ? current.skip : [], true, same ? current.includeStarred : true);
    if (same) current.remember = true;
  });

  // Results drawn before the locale file arrived are redrawn in the reader's language.
  window.RadarI18n.ready?.then(() => {
    const before = pageLocale;
    setPageLocale();
    if (pageLocale === before || !current || submit.disabled) return;
    results.replaceChildren();
    empty.hidden = true;
    renderAll();
  });

  loadData().catch(() => { /* shown when a lookup needs it */ });
  const params = new URLSearchParams(location.search);
  const initial = initialLookup(params, remembered);
  if (initial) {
    input.value = initial.login;
    // A shared ?u= link for someone else never replaces the saved lookup; the same name keeps it in sync.
    const own = Boolean(remembered) && initial.login.toLowerCase() === remembered.login.toLowerCase();
    run(initial.login, {
      skip: initial.skip, includeStarred: initial.includeStarred, mode: params.get("mode"), only: parseOnly(params.get("only")), rememberResult: own,
    });
  }
})();
