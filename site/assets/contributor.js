// /contributor/?u=<login>: a GitHub account's merged pull requests outside the account itself, as a
// page to share or print. The browser asks GitHub's public search API itself (no token) with the query
// assets/history.js builds for /for-you/, keeps the answer for this tab, and draws the page. A view
// costs two search requests (the pull requests, then the repositories' stars, language and
// description in one), three for an account with more than a page. Only an account with nothing to show
// costs a request against the core limit: what kind of account it is, to say so when it's an organization.
// Everything above "Page" is pure, so scripts/site_contributor.test.mjs runs it in Node.
(() => {
  "use strict";

  // Interface strings come from assets/i18n.js (loaded before this script). Without it, keep the key
  // so a missing i18n file never stops the list from rendering.
  const t = (key, values = {}) => {
    const i18n = window.RadarI18n;
    return i18n ? i18n.t(key, values) : key.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  };

  const pageLocale = () => (typeof window !== "undefined" && window.RadarI18n?.locale) || "en";
  // One Intl formatter per locale and use. Dates are read in UTC, as GitHub reports them.
  const FORMATS = new Map();
  function formatter(name, make) {
    const key = `${pageLocale()}|${name}`;
    if (!FORMATS.has(key)) FORMATS.set(key, make(pageLocale()));
    return FORMATS.get(key);
  }
  function formatDate(name, options, iso) {
    const time = Date.parse(iso);
    if (!Number.isFinite(time)) return "";
    return formatter(name, (locale) => new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" })).format(new Date(time));
  }
  // "1,078" in the reader's locale: counts get thousands separators.
  const formatNumber = (value) => formatter("number", (locale) => new Intl.NumberFormat(locale)).format(value);
  const month = (iso) => formatDate("month", { month: "long", year: "numeric" }, iso);
  const year = (iso) => formatDate("year", { year: "numeric" }, iso);
  const day = (iso) => formatDate("day", { day: "numeric", month: "short", year: "numeric" }, iso);
  function formatList(values) {
    try {
      return formatter("list", (locale) => new Intl.ListFormat(locale, { style: "long", type: "conjunction" })).format(values);
    } catch (error) {
      return values.join(", ");
    }
  }

  // history.js is loaded before this file. It owns the query (merged pull requests the user wrote,
  // outside the repositories the user owns and the practice ones), reads GitHub's error answers and
  // fetches the repositories' facts.
  const radarHistory = () => (typeof window !== "undefined" && window.RadarHistory) || globalThis.RadarHistory || null;

  // Search answers at most 100 results a page. A view asks for the first page only; an older page is
  // asked for when the reader wants it, and never past the third.
  const PER_PAGE = 100;
  const MAX_PAGES = 3;
  // The most pull request searches one page load spends on one username, whatever the reader clicks.
  const MAX_REQUESTS = 3;
  const pageBudget = new Map();
  // How many of the oldest pull requests are read to find the first merge: one request, whatever the number.
  const OLDEST = 30;
  // How long GitHub may send nothing before the page gives up: a minute for the pull requests, which is all
  // there is to show, and a few seconds for what the page can do without.
  const QUIET_MS = 60 * 1000;
  const EXTRA_QUIET_MS = 5 * 1000;
  // How long one answer may take in all, for one that keeps coming but never ends.
  const WHOLE_MS = 5 * 60 * 1000;
  const EXTRA_WHOLE_MS = 15 * 1000;
  // sessionStorage, so the answer is gone with the tab: "radar-contributor:<lowercased login>".
  const CACHE_PREFIX = "radar-contributor:";
  const CACHE_MS = 30 * 60 * 1000;
  // A long list opens on its first projects; the rest are one click away.
  const TOP_PROJECTS = 12;
  const ALL_UP_TO = 15;

  function validUsername(name) {
    return typeof name === "string" && name.length <= 39 &&
      /^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$/.test(name);
  }

  // github.com/<word> that is a page of GitHub's own, so nobody's profile, and the few that have an
  // account's name after them: github.com/orgs/<name>/people.
  const GITHUB_PAGES = new Set(("about account apps blog codespaces collections contact copilot customer-stories dashboard "
    + "enterprise events explore features issues join login logout marketplace models new notifications orgs organizations "
    + "pricing pulls readme resources search security sessions settings signup site solutions sponsors stars team topics "
    + "trending users watching").split(" "));
  const BEFORE_A_NAME = new Set(["orgs", "sponsors", "stars", "users"]);
  // The account GitHub shows in place of everyone who deleted theirs.
  const DELETED_USERS = "ghost";

  // What people type or paste for a username: "octocat", "@octocat", or the address of a profile or of
  // anything under it. { login } when that can be an account, else { error }: "bot" for an account that
  // is not a person's (an app such as dependabot[bot], or the one that stands in for deleted accounts),
  // or "invalid".
  function parseUsername(text) {
    let name = String(text ?? "").trim();
    const address = /^(?:https?:\/\/)?(?:www\.)?github\.com\/([^/?#\s]+)(?:\/([^/?#\s]+))?/i.exec(name);
    if (address) {
      const [, first, second = ""] = address;
      const page = first.toLowerCase();
      if (page === "apps" && second) name = `${second}[bot]`;
      else if (BEFORE_A_NAME.has(page)) name = second;
      else name = GITHUB_PAGES.has(page) ? "" : first;
    }
    name = name.replace(/^@/, "");
    if (/\[bot\]$/i.test(name) || name.toLowerCase() === DELETED_USERS) return { error: "bot" };
    return validUsername(name) ? { login: name } : { error: "invalid" };
  }

  // One page of the search, newest opened first. "" for anything that is not a username, so a request
  // is never built from free text.
  function searchUrl(user, page = 1) {
    const history = radarHistory();
    if (!history || !validUsername(user)) return "";
    return history.searchUrl(user, { page: Number.isInteger(page) && page > 1 ? page : 1 });
  }

  // The ones opened first, oldest first. When GitHub has more than the pages in hand, they are the only
  // way to say since when.
  function firstUrl(user) {
    const history = radarHistory();
    if (!history || !validUsername(user)) return "";
    return history.searchUrl(user, { perPage: OLDEST, order: "asc" });
  }

  // When the first of them all was merged, from the answer to firstUrl(): the earliest merge in it, which
  // need not be the one that was opened first. Whatever the answer leaves out was opened after the last
  // one in it, so it was merged after that too. The year is certain when that last one was opened in the
  // same year or a later one. "" when it isn't certain.
  function firstMerge(json) {
    const items = (Array.isArray(json?.items) ? json.items : []).map(slimItem);
    const merged = Math.min(...items.map((item) => Date.parse(item.closed_at)));
    const opened = Math.max(...items.map((item) => Date.parse(item.created_at)));
    if (!items.length || json.incomplete_results || !Number.isFinite(merged) || !Number.isFinite(opened)) return "";
    return new Date(merged).getUTCFullYear() <= new Date(opened).getUTCFullYear() ? new Date(merged).toISOString() : "";
  }

  // fetch() that gives up when nothing has arrived for `quiet` milliseconds (no answer at all, or one that
  // stopped halfway), and when the answer isn't whole after `whole` milliseconds, however much has arrived.
  // In between, a big answer on a slow line gets the time it needs. The error's `gaveUp` is the kind of
  // LookupError it makes. What it returns is what getJson() and history.js read of a response.
  function patientFetch(quiet, whole, fetchFn = (url, options) => fetch(url, options)) {
    return (url, options = {}) => new Promise((resolve, reject) => {
      const stop = typeof AbortController === "function" ? new AbortController() : null;
      let silence;
      const finish = () => { clearTimeout(silence); clearTimeout(end); };
      const giveUp = (gaveUp) => {
        finish();
        reject(Object.assign(new Error("the answer took too long"), { name: "TimeoutError", gaveUp }));
        stop?.abort();
      };
      const end = setTimeout(() => giveUp("long"), whole);
      const heard = () => {
        clearTimeout(silence);
        silence = setTimeout(() => giveUp("slow"), quiet);
      };
      const read = async () => {
        const response = await fetchFn(url, stop ? { ...options, signal: stop.signal } : options);
        const reader = response.body?.getReader?.();
        if (!reader) return response;
        const decoder = new TextDecoder();
        let text = "";
        for (;;) {
          heard();
          const { done, value } = await reader.read();
          if (done) break;
          text += decoder.decode(value, { stream: true });
        }
        text += decoder.decode();
        return { ok: response.ok, status: response.status, headers: response.headers, json: async () => JSON.parse(text) };
      };
      heard();
      read().then(resolve, reject).finally(finish);
    });
  }

  // kind is "missing" (search answers 422 for a login it can't find), "rate" with `reset` in ms,
  // "offline", "slow" when GitHub sent nothing for a minute, "long" when its answer wasn't whole after five,
  // "failed", "invalid", "bot", "notLoaded" when history.js is missing, or "budget" when this page load has
  // asked enough for one username.
  class LookupError extends Error {
    constructor(info) {
      super(info.kind);
      this.info = info;
    }
  }

  async function getJson(url, fetchFn, now) {
    let response;
    try {
      response = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" } });
    } catch (error) {
      throw new LookupError({ kind: error?.gaveUp || "offline" });
    }
    if (!response.ok) {
      const headers = {};
      for (const name of ["x-ratelimit-remaining", "x-ratelimit-reset", "retry-after"]) headers[name] = response.headers?.get?.(name) ?? null;
      throw new LookupError(radarHistory().apiError(response.status, headers, now));
    }
    try {
      return await response.json();
    } catch (error) {
      throw new LookupError({ kind: "failed", status: response.status });
    }
  }

  // ---- Kinds of work ---------------------------------------------------------------------------

  // What a pull request says it is, in its own title and labels. Listed strongest first: a title like
  // "fix(docs): ..." is documentation work, and "feat: add tests for the parser" is tests.
  const KINDS = ["translation", "docs", "tests", "fixes", "features"];
  // Words that name a kind when they are a label, a "type:" prefix, its "(scope)" or a "[tag]".
  const KIND_NAMES = {
    translation: ["translation", "translations", "translate", "i18n", "l10n", "localization", "localisation"],
    docs: ["docs", "doc", "documentation", "readme"],
    tests: ["test", "tests", "testing"],
    fixes: ["fix", "bugfix", "bug fix", "hotfix", "bug"],
    features: ["feat", "feature", "new feature", "feature request", "enhancement"],
  };
  // What the rest of the title may say, and only in words that leave no doubt: the verb comes first
  // and the thing right after it. "Add test mode", "Fix the translation cache" and "Link to the docs
  // from the error" are code changes, so they match nothing here.
  const VERBS = "(?:add|adds|added|adding|update|updates|updated|updating|improve|improves|improved|improving|fix|fixes|fixed|fixing" +
    "|clarify|clarifies|clarified|correct|corrects|corrected|expand|expands|expanded|extend|extends|extended" +
    "|rewrite|rewrites|rewrote|write|writes|wrote)";
  const KIND_TITLES = {
    translation: [
      /^translat(?:e|es|ed|ing)\b/i,
      /^(?:add|adds|added|adding|update|updates|updated|updating)\s+(?:\w+\s+){0,2}translations?\b/i,
    ],
    docs: [
      new RegExp(`^${VERBS}\\s+(?:the\\s+|an?\\s+)?(?:\\w+\\s+)?(?:docs|documentation|readme|docstrings?)\\b`, "i"),
      /^document(?:s|ed|ing)?\s+(?:how|why|when|what|where|which|the|that|an?|all|every|each)\b/i,
    ],
    tests: [
      new RegExp(`^${VERBS}\\s+(?:\\w+\\s+){0,2}(?:tests\\b|tests?\\s+(?:for|of|to|that|on|covering|around)\\b|tests?\\s*$)`, "i"),
      /\b(?:unit|integration|e2e|regression)[ -]tests?\b/i,
      /\btest coverage\b/i,
    ],
    fixes: [/^(?:fix|fixes|fixed|fixing|bug ?fix|hotfix)\b/i],
    features: [/^(?:implement|implements|implemented|implementing|introduce|introduces|introduced)\b/i, /^add(?:s|ed|ing)? support for\b/i],
  };
  const kindOfName = (name) => KINDS.find((kind) => KIND_NAMES[kind].includes(name)) || "";
  const SYMBOLS = /^[^\p{L}\p{N}[]+/u;

  // "translation", "docs", "tests", "fixes" or "features" when the pull request says so, else "".
  // The title is the author's own word, so it settles the matter when it names a kind: labels are read
  // only when it names none, because a label is often the area a change touched ("tests" on a feature),
  // and they count only when they agree on one kind. An unsure pull request is left unclassified: the
  // page would rather say less than guess.
  function classify(title, labels = []) {
    // An emoji or a space in front of "fix: ..." is decoration.
    let subject = String(title || "").replace(SYMBOLS, "");
    const found = new Set();
    const add = (kind) => { if (kind) found.add(kind); };
    // "fix(parser): ..." and "[docs] ...": the type, the words of the scope, then the rest of the title.
    const typed = /^([a-z][a-z0-9-]*)(?:\(([^)]*)\))?!?:\s/i.exec(subject);
    const bracket = typed ? null : /^\[([a-z][a-z0-9 -]*)\]/i.exec(subject);
    if (typed) {
      add(kindOfName(typed[1].toLowerCase()));
      for (const word of (typed[2] || "").toLowerCase().split(/[\s,/]+/)) add(kindOfName(word));
    }
    if (bracket) add(kindOfName(bracket[1].trim().toLowerCase()));
    if (typed || bracket) subject = subject.slice((typed || bracket)[0].length).replace(SYMBOLS, "");
    for (const kind of KINDS) {
      if (KIND_TITLES[kind].some((pattern) => pattern.test(subject))) found.add(kind);
    }
    if (found.size) return KINDS.find((kind) => found.has(kind));
    // Labels: "bug", "type: bug", "kind/documentation", "area/docs", and "documentation" with an emoji.
    for (const label of Array.isArray(labels) ? labels : []) {
      const name = String(typeof label === "string" ? label : label?.name || "").toLowerCase().replace(/[^\p{L}\p{N}:/ -]+/gu, "");
      add(kindOfName(name.trim()) || kindOfName(name.split(/[:/]/).pop().trim()));
    }
    return found.size === 1 ? [...found][0] : "";
  }

  // The author's tie to the repository where GitHub shows one publicly: a member of the organization that
  // owns it, or someone given access to it. Without one there is nothing to say: a membership that isn't
  // public looks the same from here as none.
  function roleOf(association) {
    if (association === "MEMBER") return "member";
    return association === "COLLABORATOR" ? "collaborator" : "";
  }

  // ---- The lookup ------------------------------------------------------------------------------

  // Only what the page draws, under the names the search API uses, so groupByRepo() takes a cached
  // pull request as it takes a fresh one and a few hundred of them stay small in sessionStorage.
  function slimItem(item) {
    const slim = {
      repository_url: String(item?.repository_url || ""),
      html_url: String(item?.html_url || ""),
      number: Number(item?.number) || 0,
      title: String(item?.title || "").slice(0, 300),
      created_at: typeof item?.created_at === "string" ? item.created_at : null,
      closed_at: item?.pull_request?.merged_at || item?.closed_at || null,
    };
    const kind = classify(item?.title, item?.labels);
    const role = roleOf(item?.author_association);
    if (kind) slim.kind = kind;
    if (role) slim.role = role;
    return slim;
  }

  function readCache(storage, user, now) {
    try {
      const entry = JSON.parse(storage?.getItem(CACHE_PREFIX + user.toLowerCase()) || "null");
      const age = now - entry?.at;
      return entry && Array.isArray(entry.items) && entry.pages >= 1 && age >= 0 && age < CACHE_MS ? entry : null;
    } catch (error) {
      return null;
    }
  }

  function writeCache(storage, user, entry) {
    try { storage?.setItem(CACHE_PREFIX + user.toLowerCase(), JSON.stringify(entry)); } catch (error) { /* full or blocked */ }
  }

  // The user's merged pull requests: { at, login, total, items, pages, first, incomplete } and, when an
  // older page failed, `stopped` with the reason. `login` is the name as GitHub spells it. `total` is
  // GitHub's own count, so the page can say how many there are beyond the ones it lists, and `first` is
  // the date of the first merge when the list doesn't reach it: null until GitHub was asked, "" when its
  // answer leaves the year open. A view costs one search, or two for an account with more than a page;
  // `pages` asks for older pages too, one search each. `extra` is the fetch for the date, which the page can
  // do without. What arrived is kept for 30 minutes, so a reload asks nothing. Throws LookupError when the
  // first page can't be read.
  async function loadMerged(user, {
    fetch: fetchFn = globalThis.fetch, extra = fetchFn, storage = null, now = Date.now(), pages = 1, budget = pageBudget,
  } = {}) {
    const history = radarHistory();
    if (!validUsername(user)) throw new LookupError({ kind: "invalid" });
    if (user.toLowerCase() === DELETED_USERS) throw new LookupError({ kind: "bot" });
    if (!history) throw new LookupError({ kind: "notLoaded" });
    const key = user.toLowerCase();
    const want = Math.min(Math.max(1, Number(pages) || 1), MAX_PAGES);
    const entry = readCache(storage, user, now) || { at: now, login: user, total: 0, items: [], pages: 0, first: null, incomplete: false };
    const ask = (url, fetchWith = fetchFn) => {
      const used = budget.get(key) || 0;
      if (used >= MAX_REQUESTS) throw new LookupError({ kind: "budget" });
      budget.set(key, used + 1);
      return getJson(url, fetchWith, now);
    };
    const seen = new Set(entry.items.map((item) => `${item.repository_url}#${item.number}`));
    const more = () => entry.pages === 0 || (entry.pages < want && entry.items.length < entry.total);
    let stopped = null;
    let changed = false;
    while (more()) {
      let json;
      try {
        json = await ask(searchUrl(user, entry.pages + 1));
      } catch (error) {
        // Without the first page there is nothing to show. An older page that fails leaves the list as it was.
        if (!entry.pages) throw error;
        stopped = error?.info || { kind: "failed" };
        break;
      }
      const batch = Array.isArray(json?.items) ? json.items : [];
      if (batch[0]?.user?.type === "Bot") throw new LookupError({ kind: "bot" });
      const spelled = batch[0]?.user?.login;
      if (typeof spelled === "string" && spelled.toLowerCase() === key) entry.login = spelled;
      let practice = 0;
      for (const raw of batch) {
        const item = slimItem(raw);
        // The query leaves practice repositories out; drop one that slips through, and a pull request
        // that moved onto this page because a newer one was opened between two requests.
        if (history.isPractice(history.repoName(item.repository_url))) { practice += 1; continue; }
        const id = `${item.repository_url}#${item.number}`;
        if (seen.has(id)) continue;
        seen.add(id);
        entry.items.push(item);
      }
      const total = Number.isFinite(json?.total_count) ? json.total_count - practice : entry.items.length;
      entry.total = Math.max(total, entry.items.length);
      entry.incomplete = entry.incomplete || Boolean(json?.incomplete_results);
      entry.pages += 1;
      changed = true;
      // A short page is the last one, whatever the count says.
      if (batch.length < PER_PAGE) entry.total = entry.items.length;
    }
    if (!stopped && entry.first === null && entry.items.length < entry.total) {
      try {
        entry.first = firstMerge(await ask(firstUrl(user), extra));
        changed = true;
      } catch (error) { /* the summary goes without a year */ }
    }
    // An answer GitHub cut short is asked again next time.
    if (changed && !entry.incomplete) writeCache(storage, user, entry);
    return stopped ? { ...entry, stopped } : entry;
  }

  // GitHub's word for what kind of account this is ("User", "Organization" or "Bot"), asked only when the
  // search found nothing to show, and kept with that answer so a reload asks nothing. "" when GitHub
  // doesn't say: the page then goes without the line about organizations.
  async function accountType(user, { fetch: fetchFn = globalThis.fetch, storage = null, now = Date.now() } = {}) {
    if (!validUsername(user)) return "";
    const entry = readCache(storage, user, now);
    if (entry?.type) return entry.type;
    try {
      const { type } = await getJson(`https://api.github.com/users/${encodeURIComponent(user)}`, fetchFn, now);
      if (!["User", "Organization", "Bot"].includes(type)) return "";
      if (entry) writeCache(storage, user, { ...entry, type });
      return type;
    } catch (error) {
      return "";
    }
  }

  // ---- What the page says ------------------------------------------------------------------------

  // "https://api.github.com/repos/owner/name" -> "owner/name", or "" for anything else.
  function repoName(repositoryUrl) {
    const match = /\/repos\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/?$/.exec(String(repositoryUrl || ""));
    return match ? `${match[1]}/${match[2]}` : "";
  }

  function pullUrl(item, repo) {
    const raw = String(item?.html_url || "");
    if (/^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/pull\/\d+(?:[/?#].*)?$/.test(raw)) return raw;
    const number = Number(item?.number);
    return Number.isInteger(number) && number > 0 ? `https://github.com/${repo}/pull/${number}` : "";
  }

  // The day a pull request counts on in "By month": when it was opened, or merged when the answer
  // doesn't say. "2026-12-05".
  const openedOn = (item) => String((typeof item?.created_at === "string" && item.created_at) || item?.closed_at || "").slice(0, 10);

  // One entry per repository: how many merged PRs, the first and latest merge, whether one of them was
  // opened after an earlier one had been merged (`back`: the person came back), the author's tie to it
  // where GitHub shows one (`role`), and the PRs newest first. Most PRs first, then the latest merge, then
  // the name.
  function groupByRepo(items) {
    const groups = new Map();
    for (const item of Array.isArray(items) ? items : []) {
      if (!item || typeof item !== "object") continue;
      const repo = repoName(item.repository_url);
      const closed = typeof item.closed_at === "string" ? item.closed_at : "";
      const time = Date.parse(closed);
      if (!repo || !Number.isFinite(time)) continue;
      const key = repo.toLowerCase();
      let group = groups.get(key);
      if (!group) {
        group = { repo, count: 0, first: closed, last: closed, firstTime: time, lastTime: time, lastOpened: -Infinity, role: "", prs: [] };
        groups.set(key, group);
      }
      group.count += 1;
      if (time < group.firstTime) { group.first = closed; group.firstTime = time; }
      if (time > group.lastTime) { group.last = closed; group.lastTime = time; }
      // Without the time it was opened there is no telling, so it doesn't count as coming back.
      const opened = Date.parse(typeof item.created_at === "string" ? item.created_at : "");
      if (opened > group.lastOpened) group.lastOpened = opened;
      if (item.role === "member" || (item.role === "collaborator" && !group.role)) group.role = item.role;
      group.prs.push({
        number: Number(item.number) || 0,
        title: String(item.title || ""),
        url: pullUrl(item, repo),
        merged: closed,
        time,
      });
    }
    return [...groups.values()]
      .map(({ firstTime, lastTime, lastOpened, ...group }) => ({
        ...group,
        back: lastOpened > firstTime,
        prs: group.prs
          .sort((a, b) => b.time - a.time || b.number - a.number)
          .map(({ time, ...pr }) => pr),
      }))
      .sort((a, b) => b.count - a.count || Date.parse(b.last) - Date.parse(a.last) || a.repo.localeCompare(b.repo));
  }

  function formatRange(first, last) {
    const start = month(first);
    const end = month(last);
    if (!start) return end;
    if (!end || start === end) return start;
    return `${start} – ${end}`;
  }

  function groupSummary(groups) {
    const total = groups.reduce((sum, group) => sum + group.count, 0);
    const since = groups.reduce((min, group) => (!min || Date.parse(group.first) < Date.parse(min) ? group.first : min), "");
    const latest = groups.reduce((max, group) => (!max || Date.parse(group.last) > Date.parse(max) ? group.last : max), "");
    return { total, projects: groups.length, since, latest };
  }

  // Radar's listed projects, keyed by lowercase "owner/name": GitHub repository names are case-insensitive,
  // and a contributor's repository_url may not match the case Radar stores. The page loads data/listed.json,
  // which is only the names ("repos"); data/issues.json keeps the same projects under "repositories" (issues
  // are the open ones, so some listed projects have none today), and its issues list is the last fallback.
  function radarRepos(data) {
    const repositories = data && typeof data === "object" && data.repositories;
    const names = Array.isArray(data?.repos)
      ? data.repos.filter((name) => typeof name === "string" && name.includes("/"))
      : repositories && typeof repositories === "object" && !Array.isArray(repositories)
      ? Object.keys(repositories)
      : [...new Set((Array.isArray(data?.issues) ? data.issues : [])
        .map((issue) => issue?.repo)
        .filter((name) => typeof name === "string" && name.includes("/")))];
    return new Map(names.map((name) => [name.toLowerCase(), name]));
  }

  // The listed projects that have a page of their own under /p/, as the folders the render wrote
  // ("pages" in data/listed.json): "owner/repo", all lowercase, "~" before a name that starts with a dot.
  function radarPages(data) {
    const pages = Array.isArray(data?.pages) ? data.pages : [];
    return new Set(pages.filter((folder) => typeof folder === "string" && /^[a-z0-9-]+\/~?[a-z0-9._-]+$/.test(folder)));
  }

  // The name Radar lists this repository under, else "".
  function onRadar(repo, listing) {
    if (typeof repo !== "string" || !repo.includes("/") || !listing || typeof listing.get !== "function") return "";
    return listing.get(repo.toLowerCase()) || "";
  }

  // Where an On Radar chip goes: the project's own page when the render made one, else its issues on
  // Radar. Relative, so the site also works one folder down. "" for a project Radar doesn't list.
  function radarHref(repo, listing, pages = null) {
    const listed = onRadar(repo, listing);
    if (!listed) return "";
    const folder = listed.toLowerCase().replace("/.", "/~.");
    if (pages && typeof pages.has === "function" && pages.has(folder)) return `../p/${folder}/`;
    return `../issues/?repo=${encodeURIComponent(listed)}`;
  }

  // "12 merged PRs in 5 projects since March 2025". `total` is GitHub's count: when it is more than the
  // pull requests in hand, the line leads with it and says the projects are those of the latest ones
  // only. The oldest of those is not the first merge, so the year comes from `first`, the first merge of all.
  // `own` says "your own GitHub account", for the person the page is about.
  function summaryText(items, total = 0, first = null, { own = false } = {}) {
    const { total: shown, projects, since } = groupSummary(groupByRepo(items));
    if (!shown) return "";
    const all = Math.max(Number(total) || 0, shown);
    const values = {
      prs: t("contributor.mergedCount", { count: formatNumber(all), n: all }),
      projects: t("contributor.projectCount", { count: formatNumber(projects), n: projects }),
    };
    if (all > shown) {
      const from = year(first);
      return from
        ? t(own ? "contributor.summaryMoreOwn" : "contributor.summaryMore", { ...values, shown: formatNumber(shown), year: from })
        : t(own ? "contributor.summaryMoreNoYearOwn" : "contributor.summaryMoreNoYear", { ...values, shown: formatNumber(shown) });
    }
    const start = month(since);
    return start ? t("contributor.summary", { ...values, month: start }) : "";
  }

  // The projects as Markdown, for a README or a bio. In English whatever the page's language, like most
  // places it gets pasted. When GitHub counts more pull requests than the page has read, a line says
  // that these are the latest ones, so nobody takes "3 merged PRs" for all of them.
  function cvMarkdown(user, groups, { shown = 0, total = 0 } = {}) {
    const number = (value) => (Number(value) || 0).toLocaleString("en");
    const lines = ["# Open source contributions", ""];
    if (total > shown && shown > 0) {
      lines.push(`The latest ${number(shown)} of ${number(total)} merged PRs by ${user}, by project:`, "");
    }

    for (const group of Array.isArray(groups) ? groups : []) {
      if (!group || typeof group.repo !== "string" || !group.repo) continue;

      const repo = group.repo;
      const markdownRepo = repo.replace(/([\[\]])/g, "\\$1");
      const count = Number(group.count) || 0;
      const label = `${number(count)} merged PR${count === 1 ? "" : "s"}`;

      lines.push(`- [${markdownRepo}](https://github.com/${repo}): ${label}.`);
    }

    return lines.join("\n").trimEnd();
  }

  const SORTS = ["stars", "prs", "latest"];

  // The projects in the order the reader asked for. "stars" puts the best known projects first and the
  // ones GitHub gave no star count for last; every order falls back on the next so it never flickers.
  function sortProjects(projects, mode) {
    const latest = (a, b) => Date.parse(b.last) - Date.parse(a.last);
    const name = (a, b) => a.repo.localeCompare(b.repo);
    const stars = (a, b) => (b.stars ?? -1) - (a.stars ?? -1);
    const count = (a, b) => b.count - a.count;
    const orders = {
      stars: [stars, count, latest, name],
      prs: [count, latest, name],
      latest: [latest, count, name],
    };
    const order = orders[mode] || orders.prs;
    return [...projects].sort((a, b) => {
      for (const compare of order) {
        const result = compare(a, b);
        if (result) return result;
      }
      return 0;
    });
  }

  // Merged pull requests by the month each was opened, for the twelve months up to now: the month a
  // pull request counts in on GitHub's own contribution calendar. When the list holds only the latest
  // ones, a month is shown only if the list covers all of it, which is every month after the one the
  // oldest of them was opened in. null when fewer than two of the months have a pull request: one bar
  // says nothing the summary doesn't.
  function monthsOf(items, { now = Date.now(), complete = true } = {}) {
    const opened = (Array.isArray(items) ? items : []).map(openedOn).filter((value) => /^\d{4}-\d{2}-\d{2}$/.test(value));
    if (!opened.length) return null;
    const end = new Date(now);
    const keys = [];
    for (let back = 11; back >= 0; back -= 1) {
      keys.push(new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth() - back, 1)).toISOString().slice(0, 7));
    }
    const oldest = opened.reduce((min, value) => (value < min ? value : min)).slice(0, 7);
    const shown = complete ? keys : keys.filter((key) => key > oldest);
    const counts = new Map(shown.map((key) => [key, 0]));
    for (const value of opened) {
      const key = value.slice(0, 7);
      if (counts.has(key)) counts.set(key, counts.get(key) + 1);
    }
    const max = Math.max(0, ...counts.values());
    if ([...counts.values()].filter((count) => count > 0).length < 2) return null;
    return {
      max,
      partial: shown.length < keys.length,
      rows: shown.map((key) => {
        const iso = `${key}-01T00:00:00Z`;
        return {
          key,
          count: counts.get(key),
          long: month(iso),
          short: formatDate("month-short", { month: "short" }, iso),
          narrow: formatDate("month-narrow", { month: "narrow" }, iso),
        };
      }),
      range: formatRange(`${shown[0]}-01T00:00:00Z`, `${shown[shown.length - 1]}-01T00:00:00Z`),
    };
  }

  // How many pull requests say they are each kind of work, most first, and last the ones that name
  // none of them ("other"). [] when none of them says, so the page doesn't show a chart of "other".
  function kindsOf(items) {
    const counts = new Map(KINDS.map((kind) => [kind, 0]));
    let other = 0;
    for (const item of Array.isArray(items) ? items : []) {
      if (counts.has(item?.kind)) counts.set(item.kind, counts.get(item.kind) + 1);
      else other += 1;
    }
    const rows = KINDS.map((kind) => ({ id: kind, count: counts.get(kind) })).filter((row) => row.count > 0)
      .sort((a, b) => b.count - a.count || KINDS.indexOf(a.id) - KINDS.indexOf(b.id));
    if (!rows.length) return [];
    if (other) rows.push({ id: "other", count: other });
    const max = Math.max(...rows.map((row) => row.count));
    return rows.map((row) => ({ ...row, share: row.count / max }));
  }

  const FACT_KEYS = {
    back: "contributor.factBack", stars: "contributor.factStars", languages: "contributor.factLanguages", latest: "contributor.factLatest",
  };

  // GitHub gives every repository a number of stars, so without one it told the page nothing about it.
  const hasFacts = (project) => typeof project.stars === "number";

  // The lines under the summary: plain facts, each left out when there is nothing to say.
  // `back`: projects the person came back to (groupByRepo). `stars`: projects with more than 1,000 stars.
  // `languages`: the main language of the most projects, up to three, and between two with as many projects
  // the one with more pull requests. `label` is for one language or one project. `latest`: the last merge.
  // Stars and languages say something about all the projects, so both are left out while GitHub's facts are
  // missing for one of them: a count of the rest would be too low.
  function factsOf(projects) {
    const facts = [];
    const back = projects.filter((project) => project.back).length;
    if (back) facts.push({ id: "back", value: formatNumber(back) });
    const known = projects.every(hasFacts) ? projects : [];
    const starred = known.filter((project) => project.stars > 1000).length;
    if (starred) facts.push({ id: "stars", value: formatNumber(starred) });
    const languages = new Map();
    for (const project of known) {
      if (!project.language) continue;
      const seen = languages.get(project.language) || { name: project.language, projects: 0, prs: 0 };
      languages.set(project.language, { ...seen, projects: seen.projects + 1, prs: seen.prs + project.count });
    }
    const top = [...languages.values()]
      .sort((a, b) => b.projects - a.projects || b.prs - a.prs || a.name.localeCompare(b.name))
      .slice(0, 3).map(({ name }) => name);
    if (top.length) {
      const label = projects.length === 1 ? "contributor.factLanguageProject" : top.length === 1 ? "contributor.factLanguage" : FACT_KEYS.languages;
      facts.push({ id: "languages", value: formatList(top), label });
    }
    const { latest } = groupSummary(projects);
    if (latest) facts.push({ id: "latest", value: day(latest), time: latest });
    return facts;
  }

  // Everything the page shows for one answer, as plain data: the drawing below only puts it on screen,
  // and the Copy buttons of #968 can read the same thing from current(). `facts` is what askRepos()
  // found (lowercased name -> stars, language, description), `listing` and `pages` what Radar lists.
  // `summary` is for whoever reads the page or the paper, `ownSummary` for the person it is about.
  function cvModel(result, { facts = {}, listing = null, pages = null, sort = "", now = Date.now() } = {}) {
    const history = radarHistory();
    const login = String(result?.login || "");
    const items = Array.isArray(result?.items) ? result.items : [];
    const groups = groupByRepo(items);
    const shown = groups.reduce((sum, group) => sum + group.count, 0);
    const total = Math.max(Number(result?.total) || 0, shown);
    const complete = shown >= total;
    const projects = groups.map((group) => {
      const known = facts[group.repo.toLowerCase()] || null;
      return {
        ...group,
        url: `https://github.com/${group.repo}`,
        pullsUrl: history && validUsername(login) ? history.repoPullsUrl(group.repo, login) : "",
        countText: complete
          ? t("contributor.mergedCount", { count: formatNumber(group.count), n: group.count })
          : t("contributor.ofLatest", { count: formatNumber(group.count), shown: formatNumber(shown) }),
        range: formatRange(group.first, group.last),
        radar: radarHref(group.repo, listing, pages),
        stars: typeof known?.stars === "number" ? known.stars : null,
        starsText: typeof known?.stars === "number" ? t("contributor.stars", { count: formatNumber(known.stars), n: known.stars }) : "",
        language: known?.language ? String(known.language) : "",
        about: known?.description ? String(known.description) : "",
        prs: group.prs.map((pr) => ({ ...pr, date: day(pr.merged) })),
      };
    });
    const hasStars = projects.some(hasFacts);
    const sorts = projects.length > 1 ? SORTS.filter((mode) => mode !== "stars" || hasStars) : [];
    const active = sorts.includes(sort) ? sort : hasStars ? "stars" : "prs";
    // The project of the latest merge: its pull requests are newest first.
    const newest = groups.reduce((best, group) => (!best || Date.parse(group.last) > Date.parse(best.last) ? group : best), null);
    return {
      login,
      shown,
      total,
      complete,
      summary: summaryText(items, total, result?.first || null),
      ownSummary: summaryText(items, total, result?.first || null, { own: true }),
      scope: complete ? "" : t("contributor.latestOnly", { shown: formatNumber(shown), total: formatNumber(total) }),
      facts: factsOf(projects),
      // Whether GitHub's stars, language and description are missing for a project.
      partial: !projects.every(hasFacts),
      sorts,
      sort: active,
      projects: sortProjects(projects, active),
      months: monthsOf(items, { now, complete }),
      kinds: kindsOf(items),
      // The most recently merged pull request, for "make a card for it". null without a number to point at.
      latest: newest && newest.prs[0].number > 0 ? { repo: newest.repo, number: newest.prs[0].number } : null,
      searchUrl: history && validUsername(login) ? history.searchPageUrl(login) : "",
      read: Number.isFinite(result?.at) ? t("contributor.readOn", { date: day(new Date(result.at).toISOString()) }) : "",
    };
  }

  // "14:32" in the reader's own time, or "" when GitHub gave no time or it has already passed. Rounded up:
  // at 14:31:50 the minute 14:31 is no use to anyone.
  function resetTime(reset, now = Date.now()) {
    if (!Number.isFinite(reset) || reset <= now) return "";
    return new Date(Math.ceil(reset / 60000) * 60000).toLocaleTimeString(pageLocale(), { hour: "numeric", minute: "2-digit" });
  }

  // One sentence for a lookup that did not answer: what happened and what to do about it. Nothing for
  // "budget": the page asked enough for this username, which is its own rule and not news for the reader.
  function errorText(info, user, now = Date.now()) {
    if (info?.kind === "budget") return "";
    if (info?.kind === "invalid") return t("contributor.invalid");
    if (info?.kind === "bot") return t("contributor.bot");
    if (info?.kind === "missing") return t("contributor.notFound", { login: user });
    if (info?.kind === "rate") {
      const time = resetTime(info.reset, now);
      return time ? t("contributor.rateLimitedUntil", { time }) : t("contributor.rateLimited");
    }
    if (info?.kind === "offline") return t("contributor.offline");
    if (info?.kind === "slow") return t("contributor.slow");
    if (info?.kind === "long") return t("contributor.long");
    if (info?.kind === "notLoaded") return t("contributor.notLoaded");
    return t("contributor.failed");
  }

  // The line under the summary when the list is not all there is to know: GitHub's search gave up
  // early, or a later page did not arrive. "" when the list is whole.
  function noteText(result, user, now = Date.now()) {
    const parts = [];
    if (result?.incomplete) parts.push(t("contributor.incomplete"));
    if (result?.stopped) parts.push(errorText(result.stopped, user, now));
    return parts.filter(Boolean).join(" ");
  }

  // The login this browser already gave Radar, or "": the one For you was asked to remember on this
  // device, else the one the tracker on /first-pr/ syncs with. The same order as site.js storedLogin,
  // which leaves links to this page plain when For you remembered a name, so the page restores it itself.
  function rememberedLogin(storage) {
    try {
      const remembered = JSON.parse(storage?.getItem("radar-for-you-user") || "null");
      if (validUsername(remembered?.login)) return remembered.login;
    } catch (error) { /* unreadable: try the tracker's */ }
    try {
      const tracked = storage?.getItem("radar-github-user");
      return validUsername(tracked) ? tracked : "";
    } catch (error) {
      return "";
    }
  }

  // ---- Drawing -----------------------------------------------------------------------------------

  const SVG = "http://www.w3.org/2000/svg";
  const KIND_KEYS = {
    translation: "contributor.kindTranslation", docs: "contributor.kindDocs", tests: "contributor.kindTests",
    fixes: "contributor.kindFixes", features: "contributor.kindFeatures", other: "contributor.kindOther",
  };

  // Text only ever goes in through textContent: titles, descriptions and names come from GitHub.
  function make(tag, className = "", text = null) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== null) node.textContent = text;
    return node;
  }

  function anchor(className, href, text, offsite = false) {
    const link = make("a", className, text);
    link.href = href;
    if (offsite) {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
    return link;
  }

  // A bar is an SVG rectangle, not a background color, so it is still there on paper.
  function bar(className) {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", className);
    svg.setAttribute("viewBox", "0 0 1 1");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const rect = document.createElementNS(SVG, "rect");
    rect.setAttribute("width", "1");
    rect.setAttribute("height", "1");
    svg.append(rect);
    return svg;
  }

  function projectRow(project, open) {
    const row = make("li", "contributor-project");
    const head = make("div", "contributor-project-head");
    head.append(anchor("contributor-repo", project.url, project.repo, true));
    if (project.radar) head.append(anchor("tag tag-online contributor-chip", project.radar, t("contributor.onRadar")));
    if (project.role) head.append(make("span", "tag contributor-role", t(project.role === "member" ? "contributor.member" : "contributor.collaborator")));
    if (project.back) head.append(make("span", "tag contributor-back", t("contributor.cameBack")));
    row.append(head);
    if (project.about) {
      const about = make("p", "contributor-about", project.about);
      about.setAttribute("dir", "auto");
      row.append(about);
    }
    const meta = make("p", "contributor-meta");
    if (project.language) {
      const language = make("span", "contributor-lang");
      const dot = make("span", "lang-dot");
      dot.setAttribute("data-lang", project.language);
      dot.setAttribute("aria-hidden", "true");
      language.append(dot, make("span", "", project.language));
      meta.append(language);
    }
    if (project.starsText) meta.append(make("span", "contributor-stars", project.starsText));
    meta.append(project.pullsUrl
      ? anchor("contributor-count", project.pullsUrl, project.countText, true)
      : make("span", "contributor-count", project.countText));
    meta.append(make("span", "contributor-range", project.range));
    row.append(meta);

    const details = make("details", "contributor-prs");
    const key = project.repo.toLowerCase();
    details.setAttribute("data-repo", key);
    details.open = open.has(key);
    // Every project has one of these, so read on its own it says whose it is.
    const toggle = make("summary");
    toggle.append(make("span", "", t("contributor.prs")), make("span", "visually-hidden", `: ${project.repo}`));
    details.append(toggle);
    const list = make("ul", "contributor-pr-list");
    for (const pr of project.prs) {
      const item = make("li");
      const label = pr.title || t("contributor.prNumber", { number: pr.number });
      const title = pr.url ? anchor("contributor-pr-title", pr.url, label, true) : make("span", "contributor-pr-title", label);
      title.setAttribute("dir", "auto");
      item.append(title);
      if (pr.number) item.append(make("span", "contributor-pr-num", `#${pr.number}`));
      if (pr.date) {
        const date = make("time", "contributor-pr-date", pr.date);
        date.setAttribute("datetime", String(pr.merged).slice(0, 10));
        item.append(date);
      }
      list.append(item);
    }
    details.append(list);
    row.append(details);
    return row;
  }

  // Draws one answer into the page's containers and returns what it drew (cvModel), or null when the
  // page has no containers. `all` shows every project of a long list; `open` keeps track of the
  // projects whose pull requests the reader unfolded, so sorting doesn't fold them again.
  function render(result, { facts = {}, listing = null, pages = null, sort = "", now = Date.now(), all = false, open = new Set() } = {}) {
    if (typeof document === "undefined") return null;
    const at = (name) => document.getElementById(`contributor-${name}`);
    const list = at("projects");
    const results = at("results");
    if (!list || !results) return null;
    const model = cvModel(result, { facts, listing, pages, sort, now });
    const some = model.projects.length > 0;
    const show = (node, on) => { if (node) node.hidden = !on; };
    const write = (node, text) => { if (node) node.textContent = text; };

    const factsBox = at("facts");
    if (factsBox) {
      factsBox.replaceChildren();
      for (const fact of model.facts) {
        const box = make("div", "contributor-fact");
        const value = make("dd", "contributor-fact-value");
        if (fact.time) {
          const time = make("time", "", fact.value);
          time.setAttribute("datetime", fact.time.slice(0, 10));
          value.append(time);
        } else {
          value.textContent = fact.value;
        }
        if (fact.id === "languages") value.className += " is-text";
        box.append(make("dt", "", t(fact.label || FACT_KEYS[fact.id])), value);
        factsBox.append(box);
      }
      show(factsBox, some && model.facts.length > 0);
    }

    const visible = all || model.projects.length <= ALL_UP_TO ? model.projects : model.projects.slice(0, TOP_PROJECTS);
    // Which lists the reader unfolded is read from the page as it stands, just before it is drawn again.
    for (const row of [...list.children]) {
      const details = row.querySelector?.("details");
      const key = details?.getAttribute("data-repo");
      if (!key) continue;
      if (details.open) open.add(key);
      else open.delete(key);
    }
    list.replaceChildren();
    for (const project of visible) list.append(projectRow(project, open));
    show(results, some);
    show(at("sort"), model.sorts.length > 0);
    for (const mode of SORTS) {
      const chip = at(`sort-${mode}`);
      if (!chip) continue;
      chip.hidden = !model.sorts.includes(mode);
      chip.setAttribute("aria-pressed", String(mode === model.sort));
    }
    show(at("more"), visible.length < model.projects.length);
    write(at("shown"), t("contributor.shown", { shown: formatNumber(visible.length), count: formatNumber(model.projects.length) }));
    show(at("rest"), some && !model.complete);
    const github = at("github");
    if (github && model.searchUrl) github.href = model.searchUrl;

    const months = at("months");
    const bars = at("bars");
    const rows = at("months-rows");
    if (months && bars && rows) {
      bars.replaceChildren();
      rows.replaceChildren();
      for (const entry of model.months?.rows || []) {
        const column = make("div", "contributor-bar-col");
        const track = make("div", "contributor-bar-track");
        if (entry.count) {
          const figure = bar("contributor-bar");
          // The tallest month fills the track, less the line its number sits on.
          figure.style.height = `max(3px, calc((100% - 1.25rem) * ${(entry.count / model.months.max).toFixed(4)}))`;
          track.append(make("span", "contributor-bar-value", formatNumber(entry.count)), figure);
        }
        column.append(track, make("span", "contributor-bar-month is-short", entry.short), make("span", "contributor-bar-month is-narrow", entry.narrow));
        bars.append(column);
        const line = make("tr");
        const name = make("th", "", entry.long);
        name.setAttribute("scope", "row");
        line.append(name, make("td", "", formatNumber(entry.count)));
        rows.append(line);
      }
      write(at("months-range"), model.months?.range || "");
      show(at("months-partial"), Boolean(model.months?.partial));
      show(months, some && Boolean(model.months));
    }

    const kinds = at("kinds");
    const kindList = at("kind-list");
    if (kinds && kindList) {
      kindList.replaceChildren();
      for (const kind of model.kinds) {
        const line = make("li", kind.id === "other" ? "contributor-kind is-other" : "contributor-kind");
        const track = make("span", "contributor-kind-track");
        const figure = bar("contributor-kind-bar");
        figure.style.width = `max(3px, ${(kind.share * 100).toFixed(2)}%)`;
        track.append(figure);
        line.append(make("span", "contributor-kind-name", t(KIND_KEYS[kind.id])), track, make("span", "contributor-kind-count", formatNumber(kind.count)));
        kindList.append(line);
      }
      show(kinds, some && model.kinds.length > 0);
    }

    write(at("scope"), model.scope);
    show(at("scope"), some && Boolean(model.scope));
    // How it is counted stays under an empty answer too: the page's sentence about the account rests on it.
    // A chip is explained only when there is one: "Came back" is a number above the list as well.
    write(at("read"), model.read);
    show(at("method"), some || Boolean(result?.pages));
    const back = model.projects.some((project) => project.back);
    const role = visible.some((project) => project.role);
    show(at("marks-back"), back);
    show(at("marks-role"), role);
    show(at("marks"), back || role);
    return model;
  }

  const api = {
    validUsername, parseUsername, searchUrl, firstUrl, firstMerge, patientFetch, classify, slimItem, loadMerged, groupByRepo, radarRepos, radarPages,
    onRadar, radarHref, summaryText, cvMarkdown, sortProjects, monthsOf, kindsOf, factsOf, cvModel, formatRange, resetTime, errorText,
    accountType, noteText, rememberedLogin, render, LookupError, CACHE_PREFIX, CACHE_MS, PER_PAGE, MAX_PAGES, MAX_REQUESTS, QUIET_MS, EXTRA_QUIET_MS,
    WHOLE_MS, EXTRA_WHOLE_MS,
    // What is on the page now, as cvModel() made it (login, summary, projects with their pull
    // requests, months, kinds), or null while there is nothing: the source for a "Copy as Markdown".
    current: () => null,
  };
  if (typeof window !== "undefined") window.RadarContributor = api;
  if (typeof document === "undefined") return;

  // ---- Page ----------------------------------------------------------------------------------

  const at = (name) => document.getElementById(`contributor-${name}`);
  const input = at("username");
  const summary = at("summary");
  if (!input || !summary) return;
  const root = document.documentElement;
  const storageOf = (name) => { try { return window[name] || null; } catch (error) { return null; } };
  const session = storageOf("sessionStorage");
  const local = storageOf("localStorage");

  // What the page is showing: nothing yet ("idle"), a lookup on its way, its answer, or why there is none.
  let view = { state: "idle" };
  let model = null;
  let listing = new Map();
  let pages = new Set();
  let facts = {};
  // Whether GitHub gave no answer about some of the projects, so asking again can bring their facts.
  let unanswered = false;
  let sort = "";
  let all = false;
  let titled = false;
  // Why the form refused what was typed ("invalid" or "bot"), while the page above it stays as it is.
  let typo = null;
  const open = new Set();
  api.current = () => (view.state === "done" && model?.projects.length ? model : null);

  const show = (node, on) => { if (node) node.hidden = !on; };
  const write = (node, text) => { if (node) node.textContent = text; };

  // "What next" with merged pull requests on screen: the rows for someone who has some (chrome.py stamps
  // both), and a card for the latest merge here. "Your next step" is the reader's own, whoever they look
  // up: site.js puts the login this browser knows in it, and without one it opens For you's form.
  function pointNext(latest) {
    document.documentElement.setAttribute("data-history", "");
    const card = latest && document.querySelector?.('.next li[data-dest="card"]');
    if (!card) return;
    const pr = `${latest.repo}/${latest.number}`;
    card.querySelector("a")?.setAttribute("href", `../first-pr/?pr=${encodeURIComponent(pr)}#card`);
    write(card.querySelector(".next-why"), t("contributor.cardLatest", { pr: `${latest.repo}#${latest.number}` }));
  }

  function draw() {
    const { state, login, result, info } = view;
    const cv = state === "loading" || state === "done";
    model = state === "done"
      ? render(result, { facts, listing, pages, sort, all, open })
      : render({ items: [] });
    const some = Boolean(model?.projects.length);
    const name = (state === "done" && model?.login) || login;
    // The page speaks to the person it is about when this browser knows them by that name.
    const own = Boolean(login) && rememberedLogin(local).toLowerCase() === login.toLowerCase();

    // <html data-cv> is what the stylesheet reads. The head script sets it before first paint for a
    // link with ?u=, so the form page never flashes; from here on it follows what is on the page.
    if (cv) root.setAttribute("data-cv", state === "loading" ? "loading" : some ? "done" : "none");
    else root.removeAttribute("data-cv");
    show(at("cv"), cv);
    at("cv")?.setAttribute("aria-busy", String(state === "loading"));
    if (cv) {
      write(at("name"), `@${name}`);
      const profile = at("profile");
      if (profile) profile.href = `https://github.com/${encodeURIComponent(name)}`;
      const avatar = at("avatar");
      if (avatar && avatar.getAttribute("data-login") !== login.toLowerCase()) {
        avatar.setAttribute("data-login", login.toLowerCase());
        // GitHub serves an account's picture by its login. If it doesn't arrive, the plain circle stays.
        const picture = make("img");
        picture.alt = "";
        picture.width = 72;
        picture.height = 72;
        picture.addEventListener?.("error", () => { picture.hidden = true; });
        picture.src = `https://avatars.githubusercontent.com/${encodeURIComponent(login)}?s=144`;
        avatar.replaceChildren(picture);
      }
      // On paper the page says where it lives.
      write(at("url"), `${location.host}${location.pathname}?u=${encodeURIComponent(name)}`);
      document.title = t("contributor.cvTitle", { login: name });
    } else if (titled) {
      document.title = t("contributor.metaTitle");
    }
    titled = cv;

    // The summary line is the page's live region: it says a lookup is on its way, then the sentence
    // of facts, or that the search found nothing.
    if (state === "loading") write(summary, t("contributor.loading", { login }));
    else if (state === "done" && own) write(summary, some ? model.ownSummary : t("contributor.noneOwn"));
    else if (state === "done") write(summary, some ? model.summary : t("contributor.none", { login: name }));
    else write(summary, "");
    summary.classList.toggle("is-message", !some);
    // "Your own account" is for the person in front of the screen. Paper goes to somebody else.
    const paper = own && some && model.ownSummary !== model.summary;
    write(at("summary-paper"), paper ? model.summary : "");
    summary.classList.toggle("is-screen", paper);

    const problems = state === "done" ? noteText(result, name) : "";
    write(at("note"), problems);
    show(at("note"), Boolean(problems));
    show(at("missing"), some && model.partial);
    show(at("missing-reload"), unanswered);
    show(at("actions"), some);
    const none = state === "done" && !some;
    const organization = none && view.type === "Organization";
    write(at("org"), organization ? t("contributor.orgNote", { login: name }) : "");
    show(at("org"), organization);
    show(at("zero"), none);
    if (state === "done" && some) pointNext(model.latest);

    // An older page is one more search: offered while GitHub has more and this page load may still ask.
    const older = at("older");
    const spent = login ? pageBudget.get(login.toLowerCase()) || 0 : 0;
    show(older, some && !model.complete && result.pages < MAX_PAGES && spent < MAX_REQUESTS);
    if (older) older.disabled = Boolean(view.busy);

    // What went wrong goes under the form, which is where the reader fixes it.
    const problem = typo || (state === "error" ? info : null);
    write(at("status"), problem ? errorText(problem, login) : "");
    input.setAttribute("aria-invalid", String(Boolean(problem) && ["invalid", "bot", "missing"].includes(problem.kind)));
    const button = at("submit");
    if (button) button.disabled = state === "loading";
  }

  const search = patientFetch(QUIET_MS, WHOLE_MS);
  const extra = patientFetch(EXTRA_QUIET_MS, EXTRA_WHOLE_MS);

  // The repositories' stars, language and description, in one request for the ones this tab hasn't seen in
  // the last hour. Most pull requests first, so a list too long for one request keeps the projects that
  // matter most. Kept for the tab only, like the lookup: which projects someone looked at is nobody else's
  // business on a shared computer. Never throws.
  async function loadFacts(result) {
    const names = groupByRepo(result.items).map((group) => group.repo).filter((name) => !facts[name.toLowerCase()]);
    unanswered = false;
    if (!names.length) return;
    try {
      const answer = await radarHistory().askRepos(names, { fetch: extra, storage: session });
      facts = { ...facts, ...answer.repos };
      unanswered = answer.unanswered.length > 0;
    } catch (error) {
      unanswered = true;
    }
  }

  // Which projects Radar lists, for the On Radar chips. A missing or slow data file only leaves the
  // chips off; the page is drawn without them.
  const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });
  const listed = typeof fetch === "function"
    ? fetch("../data/listed.json", { cache: "no-cache" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => { listing = radarRepos(data); pages = radarPages(data); })
      .catch(() => { /* no chips without the data file */ })
    : Promise.resolve();
  const ready = window.RadarI18n?.ready || Promise.resolve();

  // One lookup per page load: the form navigates, so another username is another page load and no
  // username is ever asked for more than three times by one page. The page is drawn once everything
  // it shows is in, so nothing moves afterwards.
  async function run(login) {
    view = { state: "loading", login };
    draw();
    try {
      const result = await loadMerged(login, { fetch: search, extra, storage: session });
      let type = "";
      if (result.items.length) await loadFacts(result);
      else type = await accountType(login, { fetch: extra, storage: session });
      if (type === "Bot") throw new LookupError({ kind: "bot" });
      await Promise.race([Promise.all([listed, ready]), wait(3000)]);
      view = { state: "done", login, result, type };
    } catch (error) {
      view = { state: "error", login, info: error?.info || { kind: "failed" } };
    }
    draw();
  }

  // One more page of older pull requests, and the facts of the projects it brings.
  async function older() {
    if (view.state !== "done" || view.busy) return;
    const { login } = view;
    view.busy = true;
    draw();
    let result = view.result;
    try {
      result = await loadMerged(login, { fetch: search, extra, storage: session, pages: result.pages + 1 });
      await loadFacts(result);
    } catch (error) {
      result = { ...result, stopped: error?.info || { kind: "failed" } };
    }
    view = { state: "done", login, result };
    draw();
    // The button is gone once there is no more to ask for: keep the keyboard where the list is.
    if (at("older")?.hidden) at("projects-title")?.focus?.();
  }

  for (const mode of SORTS) {
    at(`sort-${mode}`)?.addEventListener("click", () => {
      sort = mode;
      draw();
    });
  }
  at("all")?.addEventListener("click", () => {
    const list = at("projects");
    const before = list?.children.length || 0;
    all = true;
    draw();
    // Carry on from the first project that just appeared.
    list?.children[before]?.querySelector?.("a")?.focus?.();
  });
  at("older")?.addEventListener("click", older);
  at("print")?.addEventListener("click", () => window.print());

  const lookUp = (login) => `?u=${encodeURIComponent(login)}`;

  // The Copy buttons say "Copied" for a moment, one at a time, and keep their width so Print and the
  // other one don't move. The line next to them is for screen readers, until something goes wrong.
  let copied = null;
  let copyTimer = null;
  function copyDone() {
    clearTimeout(copyTimer);
    if (!copied) return;
    write(copied.button, t(copied.label));
    copied.button.style.minWidth = "";
    copied = null;
  }
  async function copy(button, label, done, text) {
    const status = at("copy-status");
    copyDone();
    let ok = true;
    try {
      await navigator.clipboard.writeText(text);
    } catch (error) {
      ok = false;
    }
    copyDone();
    status?.classList.toggle("visually-hidden", ok);
    write(status, t(ok ? done : "contributor.copyFailed"));
    if (ok) {
      const width = button.getBoundingClientRect?.().width;
      if (width) button.style.minWidth = `${width}px`;
      copied = { button, label };
      write(button, t("query.copied"));
    }
    copyTimer = setTimeout(() => {
      copyDone();
      write(status, "");
    }, ok ? 1500 : 6000);
  }
  at("copy-markdown")?.addEventListener("click", () => {
    const now = api.current();
    if (now) copy(at("copy-markdown"), "contributor.copyMarkdown", "query.copied", `${cvMarkdown(now.login, now.projects, now)}\n`);
  });
  at("copy-link")?.addEventListener("click", () => {
    const now = api.current();
    if (now) copy(at("copy-link"), "contributor.copyLink", "share.copied", new URL(lookUp(now.login), location.href).href);
  });

  at("form")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const parsed = parseUsername(input.value);
    typo = parsed.login ? null : { kind: parsed.error };
    draw();
    if (parsed.login) location.assign(lookUp(parsed.login));
    else input.focus();
  });

  // The locale file may arrive after the first words: say them again in the reader's language.
  ready.then?.(draw);

  const params = new URLSearchParams(location.search);
  const asked = params.get("u");
  let login = "";
  if (asked !== null && asked.trim()) {
    const parsed = parseUsername(asked);
    if (!parsed.login) {
      typo = { kind: parsed.error };
      draw();
      return;
    }
    login = parsed.login;
  } else if (!params.has("pr")) {
    // A link with ?pr= is about that pull request's card (merge-card.js), not about the reader.
    login = rememberedLogin(local);
  }
  if (!login) {
    draw();
    return;
  }
  // "@name", a pasted profile address or a remembered name: the address bar gets the plain form.
  if (login !== asked) {
    try { window.history.replaceState(null, "", lookUp(login)); } catch (error) { /* the page still works */ }
  }
  input.value = login;
  run(login);
})();
