// /add/: an owner types a project and reads what Radar would say about it, before there is a pull request.
// Radar's own list comes first, from this site. Then the browser asks GitHub, without a token: one request for
// the repository, one search for its labeled issues, and then the history of those that look free, where the
// pull requests are. Without a token a network has 60 requests an hour, so it stops at ENOUGH free issues and
// never makes more than REQUESTS. The rules and the sentences are the pipeline's own (radar.listing_rules(), in the page as
// JSON), and scripts/added_test_cases.json holds this page to the answers of the scan and of the check.
// Names, titles and labels come from strangers: they go into the page as text only. GitHub's own error
// texts are never shown, because the one for its limit has the visitor's network address in it.
// Everything above "Page" is pure, so scripts/site_add.test.mjs runs it in Node.
(() => {
  "use strict";

  const API = "https://api.github.com";
  const REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const DAY = 86400000;
  // Nothing the owner can change soon, or a reason to talk first: then a line in the list would do nothing.
  const NO_LINE = new Set(["excluded", "archived", "fork", "language", "language_none"]);
  const TITLES = 10;
  // Free issues to find before the page stops reading histories.
  const ENOUGH = 3;
  // All requests of one look: the repository, the search, and histories with the rest. The search has a limit of
  // its own at GitHub, so this is 11 of the 60 at most.
  const REQUESTS = 12;

  // "owner/repo" from that, a GitHub link to any page of the project, or a clone address. null for the rest.
  function parseRepo(input) {
    let text = String(input ?? "").trim().replace(/^git@github\.com:/i, "");
    const link = text.match(/^(?:https?:\/\/)?(?:www\.)?github\.com\/([^?#]*)/i);
    if (link) text = link[1].split("/").slice(0, 2).join("/");
    else if (/^[a-z]+:\/\//i.test(text)) return null;
    text = text.replace(/\/+$/, "").replace(/\.git$/i, "");
    return REPO.test(text) && !/\/\.\.?$/.test(text) ? text : null;
  }

  // A pattern this browser can't read (lookbehind in an old Safari) matches nothing: the refresh still has it.
  function compile(patterns = {}) {
    const ready = {};
    for (const [name, source] of Object.entries(patterns)) {
      try {
        ready[name] = new RegExp(source, "iu");
      } catch {
        ready[name] = /(?!)/;
      }
    }
    return ready;
  }

  // ---- The same answers as added.judge() ----

  const utcDay = (value) => {
    const time = Date.parse(`${String(value ?? "").slice(0, 10)}T00:00:00Z`);
    return Number.isFinite(time) ? time : null;
  };
  const words = (time) => {
    const date = new Date(time);
    return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
  };

  // GitHub's REST answer in the fields of the GraphQL one, which the pipeline and the shared cases use.
  function fromRest(repo) {
    return {
      nameWithOwner: repo.full_name,
      description: repo.description,
      isArchived: Boolean(repo.archived || repo.disabled),
      isFork: repo.fork,
      hasIssuesEnabled: repo.has_issues,
      hasPullRequestsEnabled: repo.has_pull_requests,
      pullRequestCreationPolicy: String(repo.pull_request_creation_policy ?? "").toUpperCase(),
      pushedAt: repo.pushed_at,
      primaryLanguage: repo.language ? { name: repo.language } : null,
      licenseInfo: repo.license ? { spdxId: repo.license.spdx_id } : null,
    };
  }

  function judge(repo, rules, now = Date.now()) {
    const name = String(repo.nameWithOwner).toLowerCase();
    const owner = name.split("/")[0];
    const today = utcDay(new Date(now).toISOString());
    const answers = [];
    const add = (key, met, values = {}) => answers.push({ key, met, values });
    if (rules.excluded.includes(name) || rules.excluded.includes(`${owner}/*`)) add("excluded", false);
    add("archived", !repo.isArchived);
    if (repo.isFork === true) add("fork", false);
    if (compile({ legacy: rules.patterns.legacy }).legacy.test(repo.description ?? "")) add("legacy", false);
    if (repo.hasIssuesEnabled === false) add("issues_off", false);
    if (repo.hasPullRequestsEnabled === false) add("pulls_off", false);
    if (repo.pullRequestCreationPolicy === "COLLABORATORS_ONLY" && !rules.teamFirst.includes(name)) add("pulls_team", false);
    const pushed = utcDay(repo.pushedAt);
    add("pushed", pushed !== null && pushed >= today - rules.pushedDays * DAY, {
      date: pushed === null ? "an unknown day" : words(pushed),
      days: String(rules.pushedDays),
    });
    const license = repo.licenseInfo?.spdxId;
    if (repo.licenseInfo && (license == null || license === "NOASSERTION")) add("license_unknown", true);
    else add("license", Boolean(license), { license: String(license || "") });
    const language = repo.primaryLanguage?.name;
    if (language) add("language", rules.languages.includes(language), { language });
    else add("language_none", false);
    return answers;
  }

  function sentence({ key, met, values = {} }, rules) {
    const text = rules.sentences[key]?.[met ? "fine" : "missing"] ?? "";
    return text.replace(/\{(\w+)\}/g, (whole, name) => values[name] ?? whole);
  }

  // ---- Its issues ----

  const labelKey = (name) => String(name).toLowerCase().replaceAll("’", "'").replace(/:[a-z0-9_+-]+:/g, " ").replace(/[^\p{L}\p{N}']+/gu, " ").trim();

  // Why an issue would stay off the list, as a key of REASONS in added.py, or null. Comments are not read.
  // Its pull requests are not in the answer of the search: hasPull() reads those.
  function whyNot(issue, name, rules, patterns, now = Date.now()) {
    const login = String(issue.user?.login ?? "").toLowerCase();
    if (issue.locked) return "locked";
    if (issue.user?.type === "Bot" || login.endsWith("[bot]") || rules.scanners.includes(login)) return "bot";
    if (issue.assignee || issue.assignees?.length) return "assigned";
    if (!(Date.parse(issue.updated_at) >= now - rules.issueDays * DAY)) return "stale";
    if (rules.excludedIssues.includes(`${name}#${issue.number}`.toLowerCase())) return "task";
    const labels = (issue.labels ?? []).map((label) => String(label?.name ?? label));
    const keys = labels.map(labelKey);
    const title = String(issue.title ?? "");
    const plain = title.replaceAll("’", "'");
    const any = (pattern) => keys.some((key) => pattern.test(key));
    const work = any(patterns.work);
    const beginner = labels.some((label) => !patterns.negation.test(label) && patterns.beginner.test(label));
    const off = any(patterns.waiting) || any(patterns.closed) || any(patterns.trackerLabel) || patterns.trackerTitle.test(title)
      || (!work && (patterns.question.test(title) || any(patterns.support)))
      || patterns.ask.test(plain) || patterns.form.test(plain) || patterns.standing.test(plain)
      || (!work && beginner && (issue.comments ?? 0) >= rules.longThread);
    return off ? "task" : null;
  }

  // True when an open or merged pull request is linked to an issue, or mentions it, wherever that pull request is.
  // One that was closed without merging takes nothing. The same 20 events as radar.build_repo_query() reads.
  function hasPull(events) {
    return events.filter((one) => one?.event === "connected" || one?.event === "cross-referenced").slice(-20).some((one) => {
      // Linked by hand. GitHub doesn't say here which pull request that is, so it counts.
      if (one.event === "connected") return true;
      const from = one.source?.issue;
      return Boolean(from?.pull_request) && (from.state === "open" || Boolean(from.pull_request.merged_at));
    });
  }

  function reasonWords(reasons, rules) {
    return Object.entries(reasons)
      .sort(([a, x], [b, y]) => y - x || (a < b ? -1 : 1))
      .map(([key, count]) => `${count} ${rules.reasons[key][count === 1 ? 0 : 1].replace("{days}", rules.issueDays)}`)
      .join(", ");
  }

  // "Up to": the refresh also reads the comments, where somebody may have taken one.
  // And the ones whose history nobody read count too, so it is never fewer than there are.
  const countIssues = (count) => (count === 1 ? "one issue" : `up to ${count} issues`);

  // ---- The list file ----

  const sortKey = (name) => name.toLowerCase().split("/");
  function compareNames(a, b) {
    const [x, y] = [sortKey(a), sortKey(b)];
    for (const part of [0, 1]) if (x[part] !== y[part]) return x[part] < y[part] ? -1 : 1;
    return 0;
  }

  function parseList(text) {
    return String(text).split(/\r\n|\r|\n/).map((line) => line.trim()).filter((line) => REPO.test(line));
  }

  // Where the line goes, in words. null for a list that could not be read.
  function placeWords(names, name) {
    if (!names) return "Put it where the alphabet wants it, on a line of its own.";
    const others = names.filter((other) => other.toLowerCase() !== name.toLowerCase()).sort(compareNames);
    const after = others.find((other) => compareNames(other, name) > 0);
    const before = others.filter((other) => compareNames(other, name) < 0).pop();
    if (before && after) return `The list is alphabetical: it goes between ${before} and ${after}.`;
    if (before) return `The list is alphabetical: it goes at the end, after ${before}.`;
    if (after) return `The list is alphabetical: it goes first, before ${after}.`;
    return "It goes below the comment lines. Yours is the first.";
  }

  // ---- Asking GitHub ----

  // {ok, data} or {ok: false, kind, reset}. kind is "missing", "limit", "refused" (GitHub won't search it) or
  // "failed". GitHub's own message is read for the one word "rate limit" and then dropped.
  async function ask(url, fetchImpl) {
    let response;
    try {
      response = await fetchImpl(url, { headers: { Accept: "application/vnd.github+json" } });
    } catch {
      return { ok: false, kind: "failed" };
    }
    const header = (name) => response.headers?.get?.(name);
    if (response.status === 403 || response.status === 429) {
      const body = await response.json().catch(() => null);
      const limited = response.status === 429 || header("x-ratelimit-remaining") === "0" || header("retry-after")
        || /rate limit/i.test(String(body?.message ?? ""));
      if (!limited) return { ok: false, kind: "failed" };
      const reset = Number(header("x-ratelimit-reset")) * 1000;
      const wait = Number(header("retry-after")) * 1000;
      return { ok: false, kind: "limit", reset: wait > 0 ? Date.now() + wait : reset > 0 ? reset : null };
    }
    if (response.status === 404 || response.status === 451) return { ok: false, kind: "missing" };
    if (response.status === 422) return { ok: false, kind: "refused" };
    if (!response.ok) return { ok: false, kind: "failed" };
    const data = await response.json().catch(() => null);
    const last = String(header("link") ?? "").match(/<(https:\/\/api\.github\.com\/[^>]+)>; rel="last"/)?.[1];
    return data && typeof data === "object" ? { ok: true, data, last } : { ok: false, kind: "failed" };
  }

  function searchUrl(name, rules) {
    const labels = rules.labels.map((label) => `"${label}"`).join(",");
    const query = new URLSearchParams({ q: `repo:${name} is:issue is:open label:${labels}`, per_page: String(rules.perRepo), sort: "updated" });
    return `${API}/search/issues?${query}`;
  }

  // The history of an issue, oldest first. A long one has more pages, and the newest events are on the last.
  // Each request asks spend() first. null when that says no before the newest events are here.
  async function history(name, number, spend, fetchImpl) {
    if (!spend()) return null;
    const first = await ask(`${API}/repos/${name}/issues/${Number(number)}/timeline?per_page=100`, fetchImpl);
    if (!first.ok || !first.last) return first;
    if (!spend()) return null;
    const last = await ask(first.last, fetchImpl);
    return last.ok ? { ok: true, data: [...first.data, ...last.data] } : last;
  }

  // Everything about one project. state: "fine", "missing", "part" (no free issue among those it read, and it
  // didn't read all), "none" (no such project), "limit" or "failed". An answer has met: null when it is open.
  // A limit or a failure after the first answer keeps what is known: `answers` is then there, `issues` null.
  async function look(name, rules, fetchImpl, now = Date.now()) {
    const first = await ask(`${API}/repos/${name}`, fetchImpl);
    if (!first.ok) return { state: { missing: "none", limit: "limit" }[first.kind] ?? "failed", name, reset: first.reset };
    const repo = fromRest(first.data);
    if (!REPO.test(String(repo.nameWithOwner)) || first.data.private) return { state: "none", name };
    const result = { name: repo.nameWithOwner, asked: name, answers: judge(repo, rules, now), issues: null };
    const missing = () => (result.answers.some((answer) => answer.met === false) ? "missing" : "fine");
    if (repo.hasIssuesEnabled === false || repo.isArchived) return { ...result, state: missing() };
    const stopped = (failed) => ({ ...result, issues: null, state: failed.kind === "limit" ? "limit" : "failed", reset: failed.reset });
    const all = await ask(searchUrl(result.name, rules), fetchImpl);
    if (!all.ok) return stopped(all);
    const patterns = compile(rules.patterns);
    const reasons = {};
    const count = (why) => { reasons[why] = (reasons[why] ?? 0) + 1; };
    const open = [];
    for (const issue of all.data.items ?? []) {
      const why = whyNot(issue, result.name, rules, patterns, now);
      if (why) count(why);
      else open.push({ number: issue.number, title: String(issue.title ?? "") });
    }
    result.issues = [];
    // Issues whose history nobody read: they look free, and may have a pull request.
    result.unread = 0;
    let left = REQUESTS - 2;
    const spend = () => left > 0 && Boolean(left--);
    while (open.length && left > 0 && result.issues.length < ENOUGH) {
      // No more at once than could all be long, or some of the requests would be for nothing.
      const some = open.splice(0, Math.min(ENOUGH - result.issues.length, Math.max(1, left >> 1)));
      const histories = await Promise.all(some.map((issue) => history(result.name, issue.number, spend, fetchImpl)));
      const failed = histories.find((one) => one && !one.ok && one.kind !== "missing");
      if (failed) return stopped(failed);
      some.forEach((issue, index) => {
        if (!histories[index]) result.unread += 1;
        else if (!histories[index].ok) return;
        else if (hasPull(histories[index].data)) count("linked_pr");
        else result.issues.push(issue);
      });
    }
    result.unread += open.length;
    const up = result.issues.length + result.unread;
    if (result.issues.length) result.answers.push({ key: "free", met: true, values: { issues: countIssues(up) } });
    else if (result.unread) {
      const more = result.unread === 1 ? "1 more issue" : `${result.unread} more issues`;
      result.answers.push({ key: "part", met: null, values: { reasons: reasonWords(reasons, rules), more } });
      return { ...result, state: missing() === "fine" ? "part" : "missing" };
    } else if (Object.keys(reasons).length) result.answers.push({ key: "free", met: false, values: { reasons: reasonWords(reasons, rules) } });
    else result.answers.push({ key: "labels", met: false });
    return { ...result, state: missing() };
  }

  function clock(reset, now = Date.now()) {
    if (!reset || reset <= now) return "in a few minutes";
    return `at ${new Date(Math.ceil(reset / 60000) * 60000).toLocaleTimeString("en", { hour: "numeric", minute: "2-digit" })}`;
  }

  const isExcluded = (name, rules) => rules.excluded.includes(name.toLowerCase()) || rules.excluded.includes(`${name.toLowerCase().split("/")[0]}/*`);

  // What Radar's own files say, without asking GitHub: {listed, added, names, unread}. ``known`` is null when
  // they could not be read.
  function whereIs(name, known) {
    const lower = name.toLowerCase();
    return {
      listed: Boolean(known?.listed.has(lower)),
      added: Boolean(known?.names?.some((other) => other.toLowerCase() === lower)),
      names: known?.names ?? null,
      unread: !known,
    };
  }

  // The whole answer: Radar's own list first, then GitHub, if there is still something to ask. GitHub may know the
  // project under a new name, so the list is looked at again with that.
  async function answer(name, rules, known, fetchImpl, now = Date.now()) {
    const where = whereIs(name, known);
    if (isExcluded(name, rules)) return { result: { name, state: "missing", answers: [{ key: "excluded", met: false, values: {} }], issues: null }, where };
    if (where.listed) return { result: { name: known.listed.get(name.toLowerCase()), state: "fine", answers: [], issues: null }, where };
    const result = await look(name, rules, fetchImpl, now);
    return { result, where: whereIs(result.name, known) };
  }

  // What the page says above the list: {verdict, explain, line}. line: whether the line to add is shown. Never
  // when something could not be looked at: then the page knows too little to advise it.
  function verdict(result, { listed = false, added = false, unread = false } = {}, now = Date.now()) {
    const { state, name } = result;
    const limit = `GitHub limits how much a network can ask without sign-in, and yours has reached that limit. It works again ${clock(result.reset, now)}.`;
    const inList = "It's in the list already, so there is nothing to add.";
    if (state === "none") {
      const explain = `GitHub has no public project called ${name}. Check the spelling. A private one has to be public first.`;
      return { verdict: "No such project", explain: added ? `It's in the list, but ${explain}` : explain, line: false };
    }
    if (!result.answers) {
      const why = state === "limit" ? `${limit} Check it again then.` : "Check your connection and try again.";
      if (added) return { verdict: "It's in the list already", explain: `There is nothing to add. What it still needs isn't checked. ${why}`, line: false };
      return { verdict: state === "limit" ? "GitHub's limit is used up" : "GitHub didn't answer", explain: why, line: false };
    }
    const renamed = result.asked && result.asked.toLowerCase() !== name.toLowerCase() ? `${result.asked} is called ${name} now. ` : "";
    const open = result.answers.filter((answer) => !answer.met);
    if (open.some((answer) => answer.key === "excluded")) {
      return { verdict: "Left out", explain: `${renamed}There is no line to add: the check of the pull request would turn it down.`, line: false };
    }
    const line = !added && !open.some((answer) => NO_LINE.has(answer.key));
    if (listed) {
      return { verdict: "It's on Radar already", explain: `${renamed}There is nothing to add. ${added ? "" : "Radar's own search found it. "}`.trim(), line: false, listed: true };
    }
    if (state === "limit" || state === "failed") {
      const why = state === "limit" ? `${limit} Check it again then.` : "GitHub didn't answer the question about its issues. Try again in a moment.";
      return { verdict: "Its issues aren't checked yet", explain: `${renamed}${added ? `${inList} ` : ""}${why}`, line: false };
    }
    if (unread && !open.some((answer) => NO_LINE.has(answer.key))) {
      return { verdict: "Radar's list didn't load", explain: `${renamed}So this page can't say whether the project is in it already. Load the page again. Here is what GitHub says.`, line: false };
    }
    if (state === "missing") {
      const then = added
        ? `${inList} It shows up on the first full refresh after this is put right.`
        : line
          ? "You can add it now and put this right later. Once both are done, the next full refresh lists it."
          : "Radar can't list it as it is, so there is no line to add yet.";
      return { verdict: "Not ready yet", explain: `${renamed}${then}`, line };
    }
    if (state === "part" && !added) {
      return { verdict: "Nothing missing so far", explain: `${renamed}You can add it now. The check of the pull request tells you the rest.`, line };
    }
    return added
      ? { verdict: "It's in the list already", explain: `${renamed}There is nothing to add. The next full refresh lists its free issues.`, line: false }
      : { verdict: "Ready to add", explain: `${renamed}This page finds nothing missing.`, line: true };
  }

  // listed.json and added-projects.txt as {listed, names}, null when neither says anything. The list on GitHub is
  // the newer one; the copy on this site is as old as the site.
  function readKnown(listedText, listText) {
    let own = null;
    try {
      own = JSON.parse(listedText);
    } catch { /* not there */ }
    if (!Array.isArray(own?.repos)) own = null;
    const names = listText === null ? own?.added ?? null : parseList(listText);
    if (!own) return null;
    return { listed: new Map(own.repos.map((name) => [String(name).toLowerCase(), String(name)])), names };
  }

  const api = { parseRepo, compile, fromRest, judge, sentence, labelKey, whyNot, hasPull, reasonWords, compareNames, parseList, placeWords, ask, searchUrl, look, clock, verdict, whereIs, answer, readKnown };
  if (typeof window !== "undefined") window.RadarAdd = api;
  if (typeof document === "undefined") return;

  // ---- Page ----

  const $ = (id) => document.getElementById(id);
  const form = $("add-form");
  const input = $("add-repo");
  const button = $("add-run");
  if (!form || !input || !button) return;
  const RULES = JSON.parse($("add-rules").textContent);
  const ICONS = { ok: "M3 8.5 6.5 12 13 4.5", tip: "M8 3.5v6M8 12.5v.5" };

  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    svg.append(document.createElementNS("http://www.w3.org/2000/svg", "path"));
    svg.firstChild.setAttribute("d", ICONS[name]);
    const box = element("span", "issue-check-icon");
    box.append(svg);
    return box;
  }

  // `good first issue` in a sentence becomes a <code>.
  function withCode(text) {
    const node = element("span", "issue-check-body");
    text.split("`").forEach((part, index) => part && node.append(index % 2 ? element("code", "", part) : part));
    return node;
  }

  function row(answer) {
    const text = sentence(answer, RULES);
    if (!text) return null;
    const item = element("li", `issue-check-row ${answer.met ? "is-ok" : "is-tip"}`);
    const body = withCode(text);
    const more = answer.met ? null : RULES.links[answer.key];
    if (more) {
      const link = element("a", "", more[0]);
      link.href = more[1];
      body.append(" ", link);
    }
    item.append(icon(answer.met ? "ok" : "tip"), element("span", "visually-hidden", answer.met ? "Fine:" : answer.met === null ? "Not known yet:" : "Missing:"), body);
    return item;
  }

  function issueRow(issue, name) {
    const item = element("li");
    const link = element("a", "", issue.title || `#${issue.number}`);
    link.href = `https://github.com/${name}/issues/${Number(issue.number)}`;
    item.append(link, element("span", "meta", ` #${Number(issue.number)}`));
    return item;
  }

  const fill = (id, nodes) => {
    $(id).replaceChildren(...nodes.filter(Boolean));
  };

  function show(result, where) {
    const says = verdict(result, where);
    $("add-verdict").textContent = says.verdict;
    const explain = $("add-explain");
    explain.textContent = says.explain;
    if (says.listed) {
      const link = element("a", "", "See its issues on Radar");
      link.href = `../issues/?repo=${encodeURIComponent(result.name)}`;
      const badge = element("a", "", "get its badge");
      badge.href = `../badge/?repo=${encodeURIComponent(result.name)}`;
      explain.append(" ", link, " or ", badge, ".");
    }
    const answers = says.listed ? [] : [...(result.answers ?? [])].sort((a, b) => a.met - b.met);
    fill("add-checks", answers.map(row));
    $("add-checks").hidden = !answers.length;
    const issues = says.listed ? [] : result.issues ?? [];
    const rows = issues.slice(0, TITLES).map((issue) => issueRow(issue, result.name));
    const more = issues.length - Math.min(issues.length, TITLES) + (result.unread ?? 0);
    if (rows.length && more) rows.push(element("li", "", `and up to ${more} more`));
    fill("add-issue-list", rows);
    $("add-issues").hidden = !rows.length || result.answers.some((answer) => !answer.met);
    $("add-step").hidden = !says.line;
    $("add-line").textContent = says.line ? result.name : "";
    $("add-place").textContent = says.line ? placeWords(where.names, result.name) : "";
    $("add-result").hidden = false;
    $("add-status").textContent = `${says.verdict}. ${says.explain}`;
  }

  // Radar's own two files. What didn't load is asked for again with the next check.
  let files = null;
  const text = (url) => fetch(url).then((reply) => (reply.ok ? reply.text() : null), () => null);
  async function known() {
    files ??= Promise.all([text("../data/listed.json"), text(RULES.raw)]);
    const both = readKnown(...await files);
    if (!both) files = null;
    return both;
  }

  let turn = 0;
  async function run() {
    const mine = ++turn;
    const name = parseRepo(input.value);
    input.setAttribute("aria-invalid", String(!name));
    if (!name) {
      $("add-result").hidden = true;
      $("add-hint").textContent = "That doesn't look like a project. Write it as owner/repo, or paste its GitHub link.";
      $("add-status").textContent = $("add-hint").textContent;
      input.focus();
      return;
    }
    $("add-hint").textContent = `Asking GitHub about ${name}…`;
    $("add-status").textContent = $("add-hint").textContent;
    button.setAttribute("aria-disabled", "true");
    const { result, where } = await answer(name, RULES, await known(), (...args) => fetch(...args));
    if (mine !== turn) return;
    button.removeAttribute("aria-disabled");
    $("add-hint").textContent = `This is about ${result.name}. Changed something on GitHub? Check it again.`;
    show(result, where);
  }

  // Another name in the field: the answer and the line below belong to the old one.
  input.addEventListener("input", () => {
    $("add-result").hidden = true;
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (button.getAttribute("aria-disabled") !== "true") run();
  });
  // A link with the project in it, from the pull request check or a README: /add/?repo=owner/repo.
  const wanted = new URLSearchParams(location.search).get("repo");
  if (wanted) {
    input.value = wanted;
    run();
  }
})();
