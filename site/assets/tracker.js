// Open Source Radar: the claim tracker for issues you are working on.
// Pure functions over a storage object so scripts/site_tracker.test.mjs can run them in Node.
(() => {
  "use strict";

  const KEY = "radar-tracked-issues";
  const STATUSES = ["claimed", "forked", "pr", "merged"];

  function isPlainObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  const DATE = /^\d{4}-\d{2}-\d{2}$/;

  // Missing, broken or non-object JSON means nothing is tracked yet.
  function load(storage) {
    try {
      const state = JSON.parse(storage.getItem(KEY) || "{}");
      if (!isPlainObject(state)) return {};
      // Drop entries a hand edit or an older version left behind, so the UI only sees known statuses.
      const clean = {};
      for (const [url, entry] of Object.entries(state)) {
        if (!isPlainObject(entry) || !STATUSES.includes(entry.status)) continue;
        // Entries saved before `since` existed date from their last change (never earlier than
        // tracking started), or from the first time this code sees them. The next save keeps it.
        clean[url] = DATE.test(entry.since) ? entry : { ...entry, since: DATE.test(entry.updated) ? entry.updated : today() };
      }
      return clean;
    } catch (e) {
      return {};
    }
  }

  // Tracking an issue that is already tracked keeps its progress instead of resetting it.
  // `since` is the day tracking started: without a username, only pull requests opened from
  // then on can be yours.
  function track(state, issue, today) {
    const next = { ...state };
    if (!issue || !issue.url || next[issue.url]) return next;
    next[issue.url] = {
      status: STATUSES[0],
      repo: issue.repo || "",
      title: issue.title || "",
      updated: today,
      since: today,
    };
    return next;
  }

  // An unknown status or an untracked issue leaves the copy alone, so stale UI can't corrupt the list.
  function setStatus(state, url, status, today) {
    const next = { ...state };
    if (!next[url] || !STATUSES.includes(status)) return next;
    next[url] = { ...next[url], status, updated: today };
    return next;
  }

  function untrack(state, url) {
    const next = { ...state };
    delete next[url];
    return next;
  }

  // Next step in the PR flow, or null once the issue is merged (or unknown).
  function nextStatus(status) {
    const index = STATUSES.indexOf(status);
    return index >= 0 && index < STATUSES.length - 1 ? STATUSES[index + 1] : null;
  }

  // The local calendar day as YYYY-MM-DD. toISOString() would give UTC, which is yesterday
  // for anyone east of UTC who tracks something just after midnight.
  function today(date = new Date()) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  // An empty tracker removes the key, the way saved issues drop theirs.
  // Writing the same value again is skipped, so other tabs aren't woken for nothing.
  // The page's own header count and "What next" rows (site.js) listen for radar:tracker; other tabs
  // hear the storage event.
  function save(storage, state) {
    try {
      const value = JSON.stringify(state);
      if (!Object.keys(state).length) storage.removeItem(KEY);
      else if (storage.getItem(KEY) !== value) storage.setItem(KEY, value);
    } catch (e) { /* storage unavailable */ }
    try {
      if (typeof document !== "undefined" && typeof CustomEvent === "function") {
        document.dispatchEvent(new CustomEvent("radar:tracker"));
      }
    } catch (e) { /* no DOM events */ }
  }

  // Another tab (the home page, /for-you/ or a second /first-pr/) may have written since this page
  // loaded its list, so every change starts from what is stored now and touches only its own
  // issue. With storage blocked, the change applies to the list the page already has.
  function readable(storage, key = KEY) {
    try {
      storage.getItem(key);
      return true;
    } catch (e) {
      return false;
    }
  }
  function update(storage, change, current = {}) {
    const next = change(storage && readable(storage) ? load(storage) : { ...current });
    save(storage, next);
    return next;
  }

  // Done by your own say-so: kept apart from a merge GitHub confirms, so the tracker never claims
  // a merged pull request it didn't find.
  function markDone(state, url, today) {
    const next = { ...state };
    if (!next[url]) return next;
    next[url] = { ...next[url], done: true, updated: today };
    return next;
  }

  // ---- Pull request checks -------------------------------------------------------------------
  // /first-pr/ asks GitHub how each tracked issue is going. Without a token GitHub allows 60
  // requests an hour per network, so an issue costs one request (two past 100 timeline events),
  // at most every 30 minutes, and a run stops at the first sign of the rate limit.

  const CHECKS_KEY = "radar-tracker-checks";
  const API = "https://api.github.com";
  const CHECK_EVERY = 30 * 60 * 1000;
  const MAX_PER_RUN = 10;
  const DAY = 24 * 60 * 60 * 1000;
  // Steps shown on /first-pr/. "closed" (a pull request closed without merge) sits where merged would.
  const STEPS = ["tracked", "engaged", "pr", "merged"];
  const PR_STATES = ["open", "closed", "merged"];
  const LOGIN = /^[a-z\d](?:[a-z\d]|-(?=[a-z\d])){0,38}$/i;
  const PR_URL = /^https:\/\/github\.com\/([\w.-]+)\/([\w.-]+)\/pull\/([1-9]\d*)(?:[/?#].*)?$/i;
  const ISSUE_URL = /^https:\/\/github\.com\/([\w.-]+)\/([\w.-]+)\/issues\/([1-9]\d*)$/i;
  const lower = (value) => String(value ?? "").toLowerCase();
  const dotsOnly = (name) => /^\.+$/.test(name);

  // Only https://github.com/<owner>/<repo>/pull/<n>; /files, ?query and #anchor are dropped.
  function parsePrUrl(input) {
    const match = typeof input === "string" ? input.trim().match(PR_URL) : null;
    if (!match || dotsOnly(match[1]) || dotsOnly(match[2])) return null;
    const repo = `${match[1]}/${match[2]}`;
    const number = Number(match[3]);
    return { repo, number, url: `https://github.com/${repo}/pull/${number}` };
  }

  function parseIssueUrl(input) {
    const match = typeof input === "string" ? input.match(ISSUE_URL) : null;
    if (!match || dotsOnly(match[1]) || dotsOnly(match[2])) return null;
    return { repo: `${match[1]}/${match[2]}`, number: Number(match[3]) };
  }

  // Same rules as the For you page: a bare name, @name or a github.com profile link.
  function parseLogin(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/^@/, "")
      .replace(/[/?#].*$/, "");
    return LOGIN.test(value) ? value : "";
  }

  function slimPr(url, author, state, created, closed, merged) {
    const parsed = parsePrUrl(url);
    if (!parsed) return null;
    return {
      url: parsed.url,
      number: parsed.number,
      state: merged ? "merged" : state === "open" ? "open" : "closed",
      author: String(author || ""),
      created: created || null,
      at: merged || closed || created || null,
    };
  }

  // GET /repos/{repo}/issues/{n}/timeline: pull requests that mention the issue, in this repo only
  // (PRs in someone's own copy of the repo mention it too), plus who commented or got assigned.
  function fromTimeline(events, repo) {
    const prs = [];
    const people = new Set();
    for (const event of Array.isArray(events) ? events : []) {
      if (!isPlainObject(event)) continue;
      if (event.event === "commented" && event.user?.login) people.add(lower(event.user.login));
      if (event.event === "assigned" && event.assignee?.login) people.add(lower(event.assignee.login));
      const issue = event.event === "cross-referenced" ? event.source?.issue : null;
      if (!isPlainObject(issue) || !isPlainObject(issue.pull_request)) continue;
      const pr = slimPr(issue.html_url, issue.user?.login, issue.state, issue.created_at, issue.closed_at, issue.pull_request.merged_at);
      if (!pr || lower(parsePrUrl(pr.url).repo) !== lower(repo) || prs.some((seen) => seen.url === pr.url)) continue;
      prs.push(pr);
    }
    return { prs, people: [...people] };
  }

  // GET /repos/{repo}/pulls/{n}, for a pull request link the user pasted.
  function fromPull(pull) {
    if (!isPlainObject(pull)) return { prs: [], people: [] };
    const pr = slimPr(pull.html_url, pull.user?.login, pull.state, pull.created_at, pull.closed_at, pull.merged_at);
    return { prs: pr ? [pr] : [], people: [] };
  }

  // What went wrong, from the status, headers and GitHub's message. A rate limit stops the run:
  // the hourly one says when it resets, the short-term one sends retry-after or says so in the
  // message (wait a minute, as GitHub's docs ask). Any other 403, like a repo blocked for this
  // visitor, is a failure of that one issue.
  function apiError(status, headers = {}, now = Date.now(), message = "") {
    if (status === 403 || status === 429) {
      const reset = Number(headers["x-ratelimit-reset"]);
      if (headers["x-ratelimit-remaining"] === "0" && reset > 0) return { kind: "rate", reset: reset * 1000 };
      const wait = Number(headers["retry-after"]);
      if (wait > 0) return { kind: "rate", reset: now + wait * 1000 };
      if (status === 429 || /rate limit/i.test(String(message))) return { kind: "rate", reset: now + 60 * 1000 };
      return { kind: "failed", status };
    }
    if (status === 404 || status === 410) return { kind: "missing" };
    return { kind: "failed", status };
  }

  const newestFirst = (a, b) => (Date.parse(b.at) || 0) - (Date.parse(a.at) || 0);

  // Where a tracked issue stands: tracked, engaged (claimed or commented), pr, merged, closed
  // (the pull request was closed without merge) or done (finished by your own say-so: Mark done
  // here, or Merged set by hand on a card, with no merged pull request found). `base` is the step
  // GitHub's answer gives on its own. With a username only that user's pull requests count;
  // without one, those opened since tracking started (a day of slack for time zones), and none
  // for an entry with no tracking date. A pasted pull request link counts, unless GitHub couldn't
  // find it (`badPr`). `other` is someone else's merged PR for the issue.
  function derive(entry, check, login) {
    const me = lower(parseLogin(login));
    const status = entry?.status;
    const link = parsePrUrl(entry?.pr)?.url || null;
    const badPr = link && check?.badPr === link ? link : null;
    const pasted = badPr ? null : link;
    const since = Date.parse(`${entry?.since}T00:00:00Z`);
    const prs = Array.isArray(check?.prs) ? check.prs : [];
    const people = Array.isArray(check?.people) ? check.people : [];
    const recent = (pr) => !Number.isNaN(since) && !(Date.parse(pr.created) < since - DAY);
    const isMine = (pr) => pr.url === pasted || (me !== "" && lower(pr.author) === me);
    const counts = (pr) => isMine(pr) || (me === "" && recent(pr));
    const ours = prs.filter(counts);
    const newest = (state) => ours.filter((pr) => pr.state === state).sort(newestFirst)[0];
    // A pasted or saved PR link counts before GitHub has been asked about it, as an open one:
    // only GitHub's answer can say it merged.
    const stored = pasted && !prs.some((item) => item.url === pasted)
      ? { url: pasted, number: parsePrUrl(pasted).number, state: "open", author: "", created: null, at: null }
      : null;
    const pr = newest("merged") || newest("open") || newest("closed") || stored;

    let base = "tracked";
    if (pr) base = pr.state === "merged" ? "merged" : pr.state === "open" ? "pr" : "closed";
    else if (status === "pr" || status === "merged") base = "pr";
    else if (status === "forked" || (me !== "" && people.includes(me))) base = "engaged";
    const finished = entry?.done === true || status === "merged";
    const step = base === "merged" ? "merged" : finished ? "done" : base;

    const other = me !== "" && step !== "merged"
      ? prs.filter((item) => item.state === "merged" && !counts(item)).sort(newestFirst)[0] || null
      : null;
    return { step, base, pr, mine: pr ? isMine(pr) : false, other, badPr };
  }

  // Your own open or merged pull request moves the stored status forward (never back) and is kept
  // as `pr`, so the card on the home page shows it and later checks ask about just that PR.
  function sync(state, url, derived, today) {
    const next = { ...state };
    const entry = next[url];
    const pr = derived?.pr;
    if (!entry || !derived.mine || !pr || pr.state === "closed") return next;
    const target = pr.state === "merged" ? "merged" : "pr";
    const forward = STATUSES.indexOf(target) > STATUSES.indexOf(entry.status);
    if (!forward && entry.pr === pr.url) return next;
    next[url] = { ...entry, pr: pr.url, ...(forward ? { status: target, updated: today } : {}) };
    return next;
  }

  // Finished issues (merged or done) are looked at once, so a merge marked by hand can still be
  // confirmed. Everything else is checked again after 30 minutes, or right away on Check now.
  // An issue GitHub failed on waits 30 minutes, then twice as long after each failure, up to a day.
  function due(entry, cached, now, force) {
    if (!entry) return false;
    if (entry.done === true || entry.status === "merged") return !cached;
    if (!force && Number.isFinite(cached?.failedAt) && now - cached.failedAt < backoff(cached.failures)) return false;
    return Boolean(force) || !cached || !Number.isFinite(cached.at) || !(now - cached.at < CHECK_EVERY);
  }
  function backoff(failures) {
    return Math.min(CHECK_EVERY * 2 ** Math.max(0, (Number(failures) || 1) - 1), DAY);
  }
  // When an issue was last looked at, successfully or not.
  function lastLook(check) {
    return Math.max(Number.isFinite(check?.at) ? check.at : 0, Number.isFinite(check?.failedAt) ? check.failedAt : 0);
  }

  // Issues to check this run, longest-unchecked first. Nothing while GitHub's limit is used up.
  function plan(state, cache = {}, now = Date.now(), { force = false, limit = 0, max = MAX_PER_RUN } = {}) {
    if (limit > now) return [];
    return Object.keys(state)
      .filter((url) => parseIssueUrl(url) && due(state[url], cache[url], now, force))
      .sort((a, b) => lastLook(cache[a]) - lastLook(cache[b]))
      .slice(0, max);
  }

  function lookupError(info) {
    const error = new Error(info.kind);
    error.info = info;
    return error;
  }

  async function getJson(fetchFn, url, now) {
    let response;
    try {
      response = await fetchFn(url, { headers: { Accept: "application/vnd.github+json" } });
    } catch (e) {
      throw lookupError({ kind: "network" });
    }
    const headers = {};
    for (const name of ["x-ratelimit-remaining", "x-ratelimit-reset", "retry-after", "link"]) {
      const value = response.headers?.get?.(name);
      if (value !== null && value !== undefined) headers[name] = value;
    }
    if (!response.ok) {
      let message = "";
      try { message = (await response.json())?.message || ""; } catch (e) { message = ""; }
      throw lookupError(apiError(response.status, headers, now, message));
    }
    let body = null;
    try { body = await response.json(); } catch (e) { body = null; }
    return { body, headers };
  }

  // The rel="last" page of a paginated response, if it is another api.github.com URL.
  function lastPage(link) {
    const match = /<([^>]+)>;\s*rel="last"/.exec(String(link || ""));
    return match && match[1].startsWith(`${API}/`) ? match[1] : null;
  }

  // One issue: its pasted pull request if there is one, else its timeline. An issue with more than
  // 100 events also gets its last page, where a recent pull request most likely shows up. A link
  // GitHub can't find is flagged as `badPr` and the timeline is read instead from then on.
  async function checkOne(url, entry, fetchFn, now, previous) {
    const pasted = parsePrUrl(entry?.pr);
    const flagged = pasted && previous?.badPr === pasted.url ? pasted.url : null;
    if (pasted && !flagged) {
      try {
        const { body, headers } = await getJson(fetchFn, `${API}/repos/${pasted.repo}/pulls/${pasted.number}`, now);
        return { result: fromPull(body), headers };
      } catch (problem) {
        if (problem?.info?.kind !== "missing") throw problem;
        return { result: { prs: [], people: [], badPr: pasted.url }, headers: {} };
      }
    }
    const issue = parseIssueUrl(url);
    const first = await getJson(fetchFn, `${API}/repos/${issue.repo}/issues/${issue.number}/timeline?per_page=100`, now);
    let events = Array.isArray(first.body) ? first.body : [];
    let headers = first.headers;
    const last = headers["x-ratelimit-remaining"] === "0" ? null : lastPage(headers.link);
    if (last) {
      const more = await getJson(fetchFn, last, now);
      events = events.concat(Array.isArray(more.body) ? more.body : []);
      headers = more.headers;
    }
    return { result: { ...fromTimeline(events, issue.repo), ...(flagged ? { badPr: flagged } : {}) }, headers };
  }

  // Checks the issues that are due, one at a time with a short gap. Returns the updated cache,
  // the error that stopped the run (rate or network) and when GitHub's limit resets. A 404 (issue
  // deleted or moved to a private repo) is noted on the issue, and any other failure of one issue
  // (a 5xx, a 451, a blocked repo) puts that issue on a growing wait; either way the run goes on.
  async function checkAll(state, cache = {}, options = {}) {
    const { fetch: fetchFn, now = Date.now(), force = false, limit = 0, gap = 400, max = MAX_PER_RUN } = options;
    const sleep = options.sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
    const next = { ...cache };
    if (limit > now) return { cache: next, error: { kind: "rate", reset: limit }, limit };
    let error = null;
    let until = limit;
    const urls = plan(state, cache, now, { force, limit, max });
    for (let i = 0; i < urls.length; i += 1) {
      if (i && gap) await sleep(gap);
      try {
        const { result, headers } = await checkOne(urls[i], state[urls[i]], fetchFn, now, cache[urls[i]]);
        next[urls[i]] = { at: now, ...result };
        const reset = Number(headers["x-ratelimit-reset"]) * 1000;
        if (headers["x-ratelimit-remaining"] === "0" && reset > 0) {
          until = reset;
          break;
        }
      } catch (problem) {
        const info = problem?.info || { kind: "network" };
        if (info.kind === "missing") {
          next[urls[i]] = { at: now, missing: true, prs: [], people: [] };
          continue;
        }
        if (info.kind === "failed") {
          const before = isPlainObject(cache[urls[i]]) ? cache[urls[i]] : { prs: [], people: [] };
          next[urls[i]] = { ...before, failedAt: now, failures: (Number(before.failures) || 0) + 1 };
          continue;
        }
        error = info;
        if (info.kind === "rate" && info.reset) until = info.reset;
        break;
      }
    }
    return { cache: next, error, limit: until };
  }

  // The cache of checks, keyed by issue URL. Anything malformed reads as never checked.
  function loadChecks(storage) {
    try {
      const raw = JSON.parse(storage.getItem(CHECKS_KEY) || "{}");
      if (!isPlainObject(raw)) return {};
      const clean = {};
      for (const [url, check] of Object.entries(raw)) {
        const looked = Number.isFinite(check?.at) || Number.isFinite(check?.failedAt);
        if (!isPlainObject(check) || !looked || !Array.isArray(check.prs) || !Array.isArray(check.people)) continue;
        const prs = check.prs.filter((pr) => isPlainObject(pr) && parsePrUrl(pr.url)?.url === pr.url && PR_STATES.includes(pr.state));
        clean[url] = { ...check, prs, people: check.people.filter((name) => typeof name === "string") };
      }
      return clean;
    } catch (e) {
      return {};
    }
  }

  function saveChecks(storage, checks) {
    try {
      const value = JSON.stringify(checks);
      if (!Object.keys(checks).length) storage.removeItem(CHECKS_KEY);
      else if (storage.getItem(CHECKS_KEY) !== value) storage.setItem(CHECKS_KEY, value);
    } catch (e) { /* storage unavailable */ }
  }

  // Like update(): start from the stored checks, since another tab may have checked meanwhile.
  function updateChecks(storage, change, current = {}) {
    const next = change(storage && readable(storage, CHECKS_KEY) ? loadChecks(storage) : { ...current });
    saveChecks(storage, next);
    return next;
  }
  // Two tabs may check at once: per issue, the newer look wins.
  function newerChecks(base, incoming) {
    const next = { ...base };
    for (const [url, check] of Object.entries(incoming || {})) {
      if (isPlainObject(check) && (!next[url] || lastLook(check) >= lastLook(next[url]))) next[url] = check;
    }
    return next;
  }

  // What to do next for an issue at this step.
  function nextStep(url, entry, derived) {
    const base = `https://github.com/${parseIssueUrl(url)?.repo || entry?.repo}`;
    const prUrl = derived.pr ? derived.pr.url : `${base}/pulls`;
    if (derived.step === "tracked") return { kind: "comment", href: url };
    if (derived.step === "engaged") {
      return entry?.status === "forked" ? { kind: "compare", href: `${base}/compare` } : { kind: "fork", href: `${base}/fork` };
    }
    if (derived.step === "pr") return { kind: "review", href: prUrl };
    if (derived.step === "closed") return { kind: "closed", href: prUrl };
    if (derived.step === "done") return { kind: "done", href: null };
    return { kind: "merged", href: null };
  }

  // After a merge: For you in next-step mode (issues in projects you already know).
  function forYouUrl(login, base = "../for-you/") {
    const name = parseLogin(login);
    return name ? `${base}?u=${encodeURIComponent(name)}&mode=next` : base;
  }

  // ---- Refill from a GitHub username ---------------------------------------------------------
  // Browser storage belongs to one web address, so a tracker can come up empty. One search
  // request finds the user's pull requests from the last 3 months to repos they don't own (their
  // own repos would crowd out the contributions); the issues those fix, by GitHub's closing
  // keywords, are tracked again.
  const IMPORT_DAYS = 90;
  const IMPORT_MAX = 10;
  // "Fixes #12", "closes: owner/repo#12", "Resolved https://github.com/owner/repo/issues/12".
  const CLOSING = /\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?):?[ \t]+(?:#(\d+)|([\w.-]+\/[\w.-]+)#(\d+)|https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/issues\/(\d+))\b/gi;

  function importUrl(login, todayValue) {
    const name = parseLogin(login);
    if (!name) return null;
    const from = new Date(Date.parse(`${todayValue}T00:00:00Z`) - IMPORT_DAYS * DAY).toISOString().slice(0, 10);
    const query = `type:pr author:${name} -user:${name} created:>=${from}`;
    return `${API}/search/issues?q=${encodeURIComponent(query)}&sort=created&order=desc&per_page=30`;
  }

  // The first issue in the same repo that the body says it fixes, or null.
  function closingIssue(body, repo) {
    for (const match of String(body || "").matchAll(CLOSING)) {
      const [, plainRef, otherRepo, otherRef, urlRepo, urlRef] = match;
      const named = otherRepo || urlRepo;
      if (named && lower(named) !== lower(repo)) continue;
      const number = Number(plainRef || otherRef || urlRef);
      if (number > 0) return number;
    }
    return null;
  }

  // Search results (newest first) -> tracker entries plus a first check for each, so nothing
  // needs asking again right away. Open and merged pull requests only; one entry per issue.
  function fromSearch(items, now, todayValue) {
    const found = new Map();
    for (const item of Array.isArray(items) ? items : []) {
      if (!isPlainObject(item) || !isPlainObject(item.pull_request)) continue;
      const parsed = parsePrUrl(item.html_url);
      if (!parsed) continue;
      const pr = slimPr(item.html_url, item.user?.login, item.state, item.created_at, item.closed_at, item.pull_request.merged_at);
      if (pr.state === "closed") continue;
      const number = closingIssue(item.body, parsed.repo);
      if (!number || number === parsed.number) continue;
      const issueUrl = `https://github.com/${parsed.repo}/issues/${number}`;
      if (!found.has(issueUrl)) {
        if (found.size >= IMPORT_MAX) continue;
        found.set(issueUrl, { repo: parsed.repo, prs: [] });
      }
      found.get(issueUrl).prs.push(pr);
    }
    const entries = {};
    const checks = {};
    for (const [issueUrl, group] of found) {
      const best = group.prs.find((pr) => pr.state === "merged") || group.prs[0];
      const first = group.prs.map((pr) => pr.created).filter(Boolean).sort()[0];
      entries[issueUrl] = {
        status: best.state === "merged" ? "merged" : "pr",
        repo: group.repo,
        // The issue's own title comes from issueTitles(); the PR's title would mislabel the row.
        title: "",
        updated: String(best.at || todayValue).slice(0, 10),
        since: first ? first.slice(0, 10) : todayValue,
        pr: best.url,
      };
      checks[issueUrl] = { at: now, prs: group.prs, people: [] };
    }
    return { entries, checks };
  }

  async function importPrs(login, { fetch: fetchFn, now = Date.now(), today: todayValue = today() } = {}) {
    const url = importUrl(login, todayValue);
    if (!url) return { entries: {}, checks: {}, error: { kind: "failed" } };
    try {
      const { body } = await getJson(fetchFn, url, now);
      return { ...fromSearch(body?.items, now, todayValue), error: null };
    } catch (problem) {
      return { entries: {}, checks: {}, error: problem?.info || { kind: "failed" } };
    }
  }

  // Titles for the issues a refill found (search only knows the pull requests): one request each,
  // in order, stopping at the rate limit or when offline. Issues GitHub can't give are skipped.
  async function issueTitles(urls, options = {}) {
    const { fetch: fetchFn, now = Date.now(), limit = 0, gap = 400 } = options;
    const sleep = options.sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
    const titles = {};
    if (limit > now) return { titles, error: { kind: "rate", reset: limit }, limit };
    let until = limit;
    const issues = (Array.isArray(urls) ? urls : []).filter((url) => parseIssueUrl(url));
    for (let i = 0; i < issues.length; i += 1) {
      const issue = parseIssueUrl(issues[i]);
      if (i && gap) await sleep(gap);
      try {
        const { body, headers } = await getJson(fetchFn, `${API}/repos/${issue.repo}/issues/${issue.number}`, now);
        if (typeof body?.title === "string" && body.title.trim()) titles[issues[i]] = body.title;
        const reset = Number(headers["x-ratelimit-reset"]) * 1000;
        if (headers["x-ratelimit-remaining"] === "0" && reset > 0) {
          until = reset;
          break;
        }
      } catch (problem) {
        const info = problem?.info || { kind: "network" };
        if (info.kind === "missing" || info.kind === "failed") continue;
        if (info.kind === "rate" && info.reset) until = info.reset;
        return { titles, error: info, limit: until };
      }
    }
    return { titles, error: null, limit: until };
  }

  // Found issues join the tracker; ones already tracked keep what they have.
  function addFound(state, entries) {
    const next = { ...state };
    for (const [url, entry] of Object.entries(entries || {})) {
      if (!next[url] && parseIssueUrl(url)) next[url] = entry;
    }
    return next;
  }

  const api = {
    KEY, STATUSES, load, track, setStatus, untrack, nextStatus, today, save, update, markDone,
    STEPS, CHECK_EVERY, parsePrUrl, parseIssueUrl, parseLogin, fromTimeline, fromPull, apiError,
    derive, sync, due, plan, checkAll, loadChecks, saveChecks, updateChecks, newerChecks, nextStep, forYouUrl,
    importUrl, closingIssue, fromSearch, importPrs, issueTitles, addFound,
  };
  if (typeof window !== "undefined") window.RadarTracker = api;
  if (typeof globalThis !== "undefined") globalThis.RadarTracker = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
