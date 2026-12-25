// Merged pull requests a GitHub user has in other people's projects, from one public search call.
// /for-you/ uses it to tell a first-timer from someone looking for a next step, and the contributor
// page (#959) can reuse it: the query, parsing, grouping and summary helpers are pure, so
// scripts/site_history.test.mjs runs them in Node, and load() adds the fetch and a per-tab cache.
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
  // Search rejects queries longer than 256 characters.
  const MAX_QUERY = 250;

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

  function searchUrl(login, { page = 1, perPage = PER_PAGE } = {}) {
    const url = new URL("/search/issues", API);
    url.searchParams.set("q", query(login));
    url.searchParams.set("per_page", String(perPage));
    url.searchParams.set("sort", "created");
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

  // Stars and language for a few repositories in one request: repository search takes several
  // repo: qualifiers and returns any of them. Names past the query length limit are left out.
  function reposUrl(names) {
    const parts = [];
    let length = 0;
    for (const name of names || []) {
      const part = `repo:${name}`;
      if (length + part.length + 1 > MAX_QUERY) break;
      parts.push(part);
      length += part.length + 1;
    }
    if (!parts.length) return "";
    const url = new URL("/search/repositories", API);
    url.searchParams.set("q", parts.join(" "));
    url.searchParams.set("per_page", String(parts.length));
    return url.toString();
  }

  function parseRepos(json) {
    const out = {};
    for (const item of Array.isArray(json?.items) ? json.items : []) {
      if (!item?.full_name) continue;
      out[item.full_name.toLowerCase()] = {
        name: item.full_name, stars: Number(item.stargazers_count) || 0, language: item.language || null,
      };
    }
    return out;
  }

  // Lowercased name -> { name, stars, language }, cached per repository. Never throws: stars are
  // extra, so a failed or rate-limited request just returns what the cache already had.
  async function loadRepos(names, { fetch: fetchFn = globalThis.fetch, storage = null, now = Date.now(), maxAge = HOUR } = {}) {
    const cache = readJson(storage, REPOS_KEY) || {};
    const fresh = (name) => cache[name.toLowerCase()] && now - cache[name.toLowerCase()].at < maxAge;
    const missing = (names || []).filter((name) => !fresh(name));
    const url = reposUrl(missing);
    if (url) {
      try {
        const response = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" } });
        if (response.ok) {
          const found = parseRepos(await response.json());
          // Asked but not returned (renamed, private, gone): remember that too, as a miss.
          for (const part of new URL(url).searchParams.get("q").split(" ")) {
            const name = part.slice("repo:".length);
            cache[name.toLowerCase()] = { ...(found[name.toLowerCase()] || { name, stars: null, language: null }), at: now };
          }
          writeJson(storage, REPOS_KEY, cache);
        }
      } catch (error) { /* offline: keep what's cached */ }
    }
    const out = {};
    for (const name of names || []) {
      const entry = cache[name.toLowerCase()];
      if (entry && typeof entry.stars === "number") out[name.toLowerCase()] = { name: entry.name, stars: entry.stars, language: entry.language };
    }
    return out;
  }

  const api = {
    query, searchUrl, searchPageUrl, repoPullsUrl, openIssuesUrl, repoName, slimPr, parseSearch, groupByRepo, byRepo, summarize,
    apiError, load, reposUrl, parseRepos, loadRepos, isPractice, HistoryError, CACHE_PREFIX, PER_PAGE, PRACTICE_REPOS,
  };
  if (typeof window !== "undefined") window.RadarHistory = api;
  if (typeof globalThis !== "undefined") globalThis.RadarHistory = api;
})();
