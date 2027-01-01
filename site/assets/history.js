// Merged pull requests a GitHub user has outside their own account, from one public search call.
// /for-you/ uses it to tell a first-timer from someone looking for a next step, and /contributor/
// builds its page on the same query and on askRepos(). The query, parsing, grouping and summary
// helpers are pure, so scripts/site_history.test.mjs runs them in Node, and load() adds the fetch
// and a per-tab cache.
(() => {
  "use strict";

  const API = "https://api.github.com";
  const HOUR = 60 * 60 * 1000;
  // Same convention as the For you lookup cache: a prefix plus the lowercased login, an `at`
  // timestamp, and an hour before it's fetched again. sessionStorage forgets it with the tab.
  const CACHE_PREFIX = "radar-history:";
  const REPOS_KEY = "radar-history-repos";
  // GitHub's search answers at most 100 items per page: the latest PRs, newest opened first.
  // total_count still says how many there are, so a summary can stay honest about the rest.
  const PER_PAGE = 100;
  // Search rejects queries longer than 256 characters. Qualifiers such as repo: don't count towards
  // that on the API, but the github.com search page that openIssuesUrl() links to is kept short.
  const MAX_QUERY = 250;
  // One repository search answers for a full page of repositories. 100 long names in one query of
  // 4,250 characters came back complete, so a request stays under both.
  const MAX_REPOS = 100;
  const MAX_REPOS_QUERY = 4000;
  // The repository cache keeps the newest of these and forgets the rest.
  const MAX_CACHED_REPOS = 400;
  const MAX_DESCRIPTION = 240;

  // Repositories that exist so people can practise opening a pull request, mostly by adding their
  // name to a list. A merged PR there is a good first step but not experience in a project, so the
  // search leaves them out: they don't count, don't switch For you to Next step and never show up
  // as a project you already know. parseSearch drops them too, in case one slips through.
  const PRACTICE_REPOS = [
    "firstcontributions/first-contributions",
    "fork-commit-merge/fork-commit-merge",
    "alisolanki/Welcome-to-Open-Source",
    "zero-to-mastery/start-here-guidelines",
    "Syknapse/Contribute-To-This-Project",
    "ossamamehmood/Hacktoberfest",
    "rishabh-bansal/GitStart",
    "Clueless-Community/first-contribution",
  ];
  const practice = new Set(PRACTICE_REPOS.map((name) => name.toLowerCase()));
  const isPractice = (repo) => practice.has(String(repo || "").toLowerCase());

  // Merged PRs by the user, minus the repositories the user owns and the practice ones. Excluded
  // qualifiers don't count towards search's 256 character limit.
  const query = (login) => [`type:pr author:${login} is:merged -user:${login}`, ...PRACTICE_REPOS.map((name) => `-repo:${name}`)].join(" ");

  // Newest opened first. order: "asc" turns it round, so perPage 30 is the 30 that were opened first.
  function searchUrl(login, { page = 1, perPage = PER_PAGE, order = "desc" } = {}) {
    const url = new URL("/search/issues", API);
    url.searchParams.set("q", query(login));
    url.searchParams.set("per_page", String(perPage));
    url.searchParams.set("sort", "created");
    if (order === "asc") url.searchParams.set("order", "asc");
    if (page > 1) url.searchParams.set("page", String(page));
    return url.toString();
  }

  // The same search on github.com, for a "see them all" link.
  function searchPageUrl(login) {
    const url = new URL("https://github.com/search");
    url.searchParams.set("q", query(login));
    url.searchParams.set("type", "pullrequests");
    return url.toString();
  }

  // One project's merged PRs by the user, on github.com.
  function repoPullsUrl(repo, login) {
    const url = new URL(`https://github.com/${repo}/pulls`);
    url.searchParams.set("q", `is:pr is:merged author:${login}`);
    return url.toString();
  }

  // Open issues nobody is assigned to, across several projects, on github.com. For projects Radar
  // doesn't list; repositories past the query length limit are left out.
  function openIssuesUrl(repos) {
    let q = "is:issue is:open no:assignee";
    for (const repo of repos || []) {
      if (q.length + repo.length + 6 > MAX_QUERY) break;
      q += ` repo:${repo}`;
    }
    const url = new URL("https://github.com/search");
    url.searchParams.set("q", q);
    url.searchParams.set("type", "issues");
    url.searchParams.set("s", "updated");
    url.searchParams.set("o", "desc");
    return url.toString();
  }

  // "https://api.github.com/repos/owner/name" -> "owner/name", or "" for anything else.
  function repoName(repositoryUrl) {
    const match = /\/repos\/([^/\s]+\/[^/\s]+?)\/?$/.exec(String(repositoryUrl || ""));
    return match ? match[1] : "";
  }

  // Only what the helpers need, so the cache stays small. merged_at is on every merged PR in the
  // search results; closed_at is the fallback the brief asked for and is the same moment for a merge.
  function slimPr(item) {
    return {
      repo: repoName(item?.repository_url),
      number: Number(item?.number) || 0,
      title: String(item?.title || ""),
      url: String(item?.html_url || ""),
      merged: item?.pull_request?.merged_at || item?.closed_at || null,
    };
  }

  function parseSearch(json) {
    const found = (Array.isArray(json?.items) ? json.items : []).map(slimPr).filter((pr) => pr.repo && pr.merged);
    const prs = found.filter((pr) => !isPractice(pr.repo));
    const total = Number.isFinite(json?.total_count) ? json.total_count - (found.length - prs.length) : prs.length;
    return { total: Math.max(total, prs.length), prs, incomplete: Boolean(json?.incomplete_results) };
  }

  // One entry per repository: how many merged PRs, the first and last merge, and the PRs newest
  // first. Most PRs first, then the most recent merge, then the name, so the order is stable.
  function groupByRepo(prs) {
    const groups = new Map();
    for (const pr of prs || []) {
      if (!pr?.repo || !pr.merged) continue;
      const key = pr.repo.toLowerCase();
      if (!groups.has(key)) groups.set(key, { repo: pr.repo, count: 0, first: pr.merged, last: pr.merged, prs: [] });
      const group = groups.get(key);
      group.count += 1;
      if (pr.merged < group.first) group.first = pr.merged;
      if (pr.merged > group.last) group.last = pr.merged;
      group.prs.push({ number: pr.number, title: pr.title, url: pr.url, merged: pr.merged });
    }
    for (const group of groups.values()) group.prs.sort((a, b) => b.merged.localeCompare(a.merged));
    return [...groups.values()].sort((a, b) =>
      b.count - a.count || b.last.localeCompare(a.last) || a.repo.localeCompare(b.repo));
  }

  // Lowercased "owner/name" -> group, for looking up issues by repository.
  function byRepo(history) {
    return new Map(groupByRepo(history?.prs).map((group) => [group.repo.toLowerCase(), group]));
  }

  // The numbers for a "N merged PRs in M projects since ..." line. When GitHub has more than the
  // 100 PRs we fetched, complete is false: projects counts only those 100 and there's no since date,
  // because the oldest of the latest 100 isn't the first merge.
  function summarize(history, { top = 3 } = {}) {
    const groups = groupByRepo(history?.prs);
    const shown = groups.reduce((sum, group) => sum + group.count, 0);
    const total = Math.max(Number(history?.total) || 0, shown);
    const complete = shown >= total;
    const first = groups.reduce((min, group) => (!min || group.first < min ? group.first : min), null);
    return { total, shown, projects: groups.length, complete, since: complete ? first : null, top: groups.slice(0, top), groups };
  }

  // What went wrong, from the status and rate-limit headers. Search has its own bucket of 10
  // requests a minute; a secondary limit answers 403 with retry-after instead of remaining 0, and
  // its wait can outlast the bucket's reset, so the later of the two is when to try again.
  // 422 is what search says for a login that doesn't exist or can't be searched.
  function apiError(status, headers = {}, now = Date.now()) {
    const remaining = headers["x-ratelimit-remaining"];
    const retryAfter = Number(headers["retry-after"]);
    if (status === 429 || ((status === 403) && (remaining === "0" || retryAfter > 0))) {
      const reset = Number(headers["x-ratelimit-reset"]);
      const times = [];
      if (Number.isFinite(reset) && reset > 0) times.push(reset * 1000);
      if (retryAfter > 0) times.push(now + retryAfter * 1000);
      return { kind: "rate", reset: times.length ? Math.max(...times) : null };
    }
    if (status === 422 || status === 404) return { kind: "missing" };
    return { kind: "failed", status };
  }

  class HistoryError extends Error {
    constructor(info) {
      super(info.kind);
      this.info = info;
    }
  }

  function readJson(storage, key) {
    try {
      return JSON.parse(storage?.getItem(key) || "null");
    } catch (e) {
      return null;
    }
  }

  function writeJson(storage, key, value) {
    try { storage?.setItem(key, JSON.stringify(value)); } catch (e) { /* full or blocked */ }
  }

  function headersOf(response) {
    const headers = {};
    for (const name of ["x-ratelimit-remaining", "x-ratelimit-reset", "retry-after"]) headers[name] = response.headers.get(name);
    return headers;
  }

  // One search request per login per hour and tab. Throws HistoryError with { kind } from apiError,
  // or { kind: "network" }. A failed request isn't cached, so the next lookup tries again.
  async function load(login, { fetch: fetchFn = globalThis.fetch, storage = null, now = Date.now(), maxAge = HOUR } = {}) {
    const key = CACHE_PREFIX + String(login).toLowerCase();
    const hit = readJson(storage, key);
    if (hit && Array.isArray(hit.prs) && now - hit.at < maxAge) return hit;
    let response;
    try {
      response = await fetchFn(searchUrl(login), { headers: { Accept: "application/vnd.github+json" } });
    } catch (error) {
      throw new HistoryError({ kind: "network" });
    }
    if (!response.ok) throw new HistoryError(apiError(response.status, headersOf(response), now));
    const entry = { at: now, login: String(login), ...parseSearch(await response.json()) };
    writeJson(storage, key, entry);
    return entry;
  }

  // Stars, language and description for up to 100 repositories in one request: repository search
  // takes many repo: qualifiers and returns any of them, forks only when asked for them. Names past the
  // limits are left out, so put the ones that matter most first.
  function reposUrl(names) {
    const parts = [];
    let length = 0;
    for (const name of names || []) {
      const part = `repo:${name}`;
      if (parts.length >= MAX_REPOS || length + part.length + 1 > MAX_REPOS_QUERY) break;
      parts.push(part);
      length += part.length + 1;
    }
    if (!parts.length) return "";
    const url = new URL("/search/repositories", API);
    url.searchParams.set("q", `${parts.join(" ")} fork:true`);
    url.searchParams.set("per_page", String(parts.length));
    return url.toString();
  }

  // GitHub's own one-line description, cut at a word when it runs long. "" when there is none.
  function shortDescription(text) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    if (clean.length <= MAX_DESCRIPTION) return clean;
    return `${clean.slice(0, MAX_DESCRIPTION).replace(/\s+\S*$/, "")}…`;
  }

  function parseRepos(json) {
    const out = {};
    for (const item of Array.isArray(json?.items) ? json.items : []) {
      if (!item?.full_name) continue;
      out[item.full_name.toLowerCase()] = {
        name: item.full_name, stars: Number(item.stargazers_count) || 0, language: item.language || null,
        description: shortDescription(item.description),
      };
    }
    return out;
  }

  // Entries older than maxAge would be asked for again anyway, so they go, and so do the oldest
  // past MAX_CACHED_REPOS: a tab that looks up one account after another doesn't fill its storage.
  function pruneRepos(cache, now, maxAge) {
    const kept = Object.entries(cache).filter(([, entry]) => entry && now - entry.at < maxAge);
    kept.sort((a, b) => b[1].at - a[1].at);
    return Object.fromEntries(kept.slice(0, MAX_CACHED_REPOS));
  }

  // { repos, unanswered }. `repos`: lowercased name -> { name, stars, language, description }, cached per
  // repository. `unanswered`: the names GitHub gave no answer for, because the request was refused, was cut
  // short or had no room for them; they are asked for again next time. Never throws: these are extra, so a
  // failed or rate-limited request just returns what the cache already had.
  async function askRepos(names, { fetch: fetchFn = globalThis.fetch, storage = null, now = Date.now(), maxAge = HOUR } = {}) {
    let cache = readJson(storage, REPOS_KEY);
    if (!cache || typeof cache !== "object" || Array.isArray(cache)) cache = {};
    const fresh = (name) => cache[name.toLowerCase()] && now - cache[name.toLowerCase()].at < maxAge;
    const missing = (names || []).filter((name) => !fresh(name));
    const url = reposUrl(missing);
    const answered = new Set();
    if (url) {
      try {
        const response = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" } });
        const json = response.ok ? await response.json() : null;
        if (Array.isArray(json?.items)) {
          const found = parseRepos(json);
          for (const part of new URL(url).searchParams.get("q").split(" ")) {
            if (!part.startsWith("repo:")) continue;
            const name = part.slice("repo:".length);
            const key = name.toLowerCase();
            // Asked but not returned (renamed, private, gone): remember that too, as a miss, unless GitHub
            // says it stopped early.
            if (!found[key] && json.incomplete_results) continue;
            cache[key] = { ...(found[key] || { name, stars: null, language: null }), at: now };
            answered.add(key);
          }
          cache = pruneRepos(cache, now, maxAge);
          writeJson(storage, REPOS_KEY, cache);
        }
      } catch (error) { /* offline: keep what's cached */ }
    }
    const out = {};
    for (const name of names || []) {
      const entry = cache[name.toLowerCase()];
      if (entry && typeof entry.stars === "number") {
        out[name.toLowerCase()] = { name: entry.name, stars: entry.stars, language: entry.language, description: entry.description || "" };
      }
    }
    return { repos: out, unanswered: missing.filter((name) => !answered.has(name.toLowerCase())) };
  }

  // For a page that only adds what is known.
  const loadRepos = async (names, options) => (await askRepos(names, options)).repos;

  const api = {
    query, searchUrl, searchPageUrl, repoPullsUrl, openIssuesUrl, repoName, slimPr, parseSearch, groupByRepo, byRepo, summarize,
    apiError, load, reposUrl, parseRepos, askRepos, loadRepos, isPractice, HistoryError, CACHE_PREFIX, PER_PAGE, PRACTICE_REPOS,
  };
  if (typeof window !== "undefined") window.RadarHistory = api;
  if (typeof globalThis !== "undefined") globalThis.RadarHistory = api;
})();
