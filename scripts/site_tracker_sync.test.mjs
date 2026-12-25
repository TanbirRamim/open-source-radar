// PR detection for tracked issues: URL checks, how GitHub responses map to a status,
// the username filter, the 30-minute cache, rate limits and the next-step links.
// Events, pulls and search results below are trimmed copies of real api.github.com responses
// (apache/airflow#70031 and #79263, excalidraw/excalidraw#9276, AlessioMasala7's pull requests),
// so the shapes match.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../site/assets/tracker.js", import.meta.url), "utf8");
const context = { window: {} };
vm.runInNewContext(source, context);
const T = context.window.RadarTracker;
// The script runs in its own vm realm, so compare plain data instead of object identity.
const plain = (value) => JSON.parse(JSON.stringify(value));

const ISSUE = "https://github.com/apache/airflow/issues/70031";
const MINUTE = 60 * 1000;
const NOW = Date.parse("2026-12-25T12:00:00Z");

function xref(url, { state = "open", author, created, merged = null, closed = null, pr = true } = {}) {
  const issue = {
    number: Number(url.split("/").pop()),
    html_url: url,
    state,
    user: { login: author },
    created_at: created,
    closed_at: closed,
    draft: false,
  };
  if (pr) issue.pull_request = { html_url: url, merged_at: merged };
  return { event: "cross-referenced", created_at: created, actor: { login: author }, source: { type: "issue", issue } };
}
const comment = (login) => ({ event: "commented", user: { login }, actor: { login }, created_at: "2026-12-10T09:00:00Z" });
const assigned = (login) => ({ event: "assigned", assignee: { login }, actor: { login: "github-actions[bot]" } });
const label = { event: "labeled", label: { name: "good first issue" }, actor: { login: "potiuk" } };

// apache/airflow#70031: an old closed PR, an assignment, then a merged PR.
const airflowMerged = [
  label,
  comment("SanikaKura"),
  xref("https://github.com/apache/airflow/pull/70054", { state: "closed", author: "Fury0508", created: "2026-07-17T20:42:58Z", closed: "2026-08-01T10:00:00Z" }),
  assigned("SanikaKura"),
  xref("https://github.com/apache/airflow/issues/70100", { author: "potiuk", created: "2026-07-20T10:00:00Z", pr: false }),
  xref("https://github.com/apache/airflow/pull/78981", { state: "closed", author: "AlessioMasala7", created: "2026-12-14T15:27:24Z", merged: "2026-12-17T16:13:04Z", closed: "2026-12-17T16:13:04Z" }),
  { event: "closed", actor: { login: "potiuk" }, commit_id: null },
];
// apache/airflow#79263: one open PR.
const airflowOpen = [
  comment("orlandoascanio"),
  xref("https://github.com/apache/airflow/pull/79476", { author: "orlandoascanio", created: "2026-12-21T06:15:04Z" }),
];
// excalidraw/excalidraw#9276: a PR merged in someone's own copy of the repo must not count.
const excalidraw = [
  xref("https://github.com/tdg-ninja/excalidraw-factory-ai/pull/2", { state: "closed", author: "tdg-ninja", created: "2026-07-21T20:52:12Z", merged: "2026-07-22T01:13:44Z", closed: "2026-07-22T01:13:44Z" }),
  xref("https://github.com/excalidraw/excalidraw/pull/11737", { state: "closed", author: "tdg-ninja", created: "2026-07-21T20:56:13Z", closed: "2026-07-30T08:00:00Z" }),
];
// GET /repos/apache/airflow/pulls/78981
const mergedPull = {
  html_url: "https://github.com/apache/airflow/pull/78981",
  number: 78981,
  state: "closed",
  merged: true,
  merged_at: "2026-12-17T16:13:04Z",
  closed_at: "2026-12-17T16:13:04Z",
  created_at: "2026-12-14T15:27:24Z",
  draft: false,
  user: { login: "AlessioMasala7" },
};

const entry = (status = "claimed", extra = {}) => ({ status, repo: "apache/airflow", title: "Filter by tag box", updated: "2026-12-12", since: "2026-12-12", ...extra });

// ---- URLs and usernames ---------------------------------------------------------------------

test("parsePrUrl accepts a GitHub pull request link and cleans it up", () => {
  const want = { repo: "apache/airflow", number: 78981, url: "https://github.com/apache/airflow/pull/78981" };
  assert.deepEqual(plain(T.parsePrUrl("https://github.com/apache/airflow/pull/78981")), want);
  assert.deepEqual(plain(T.parsePrUrl("  https://github.com/apache/airflow/pull/78981/files#diff-1 ")), want);
  assert.deepEqual(plain(T.parsePrUrl("https://GitHub.com/apache/airflow/pull/78981?w=1")), want);
});

test("parsePrUrl rejects everything that is not a GitHub pull request link", () => {
  for (const bad of [
    "", null, undefined, 42,
    "https://github.com/apache/airflow/issues/70031",
    "https://github.com/apache/airflow/pull/abc",
    "https://github.com/apache/airflow/pull/0",
    "http://github.com/apache/airflow/pull/1",
    "https://gitlab.com/apache/airflow/pull/1",
    "https://github.com.evil.example/apache/airflow/pull/1",
    "javascript:alert(1)//github.com/a/b/pull/1",
    "https://github.com/apache/pull/1",
  ]) {
    assert.equal(T.parsePrUrl(bad), null, String(bad));
  }
});

test("parseIssueUrl reads the repo and number from an issue link only", () => {
  assert.deepEqual(plain(T.parseIssueUrl(ISSUE)), { repo: "apache/airflow", number: 70031 });
  assert.equal(T.parseIssueUrl("https://github.com/apache/airflow/pull/78981"), null);
  assert.equal(T.parseIssueUrl("https://example.com/apache/airflow/issues/1"), null);
});

test("parseLogin takes a username, @name or profile link and rejects junk", () => {
  assert.equal(T.parseLogin("octocat"), "octocat");
  assert.equal(T.parseLogin(" @Octo-Cat "), "Octo-Cat");
  assert.equal(T.parseLogin("https://github.com/octocat?tab=repositories"), "octocat");
  for (const bad of ["", "-octocat", "octo--cat", "octo cat", "<b>x</b>", "a".repeat(40)]) {
    assert.equal(T.parseLogin(bad), "", bad);
  }
});

// ---- Mapping API responses ------------------------------------------------------------------

test("fromTimeline keeps pull requests from the same repo with their state", () => {
  const result = plain(T.fromTimeline(airflowMerged, "apache/airflow"));
  assert.deepEqual(result.prs, [
    { url: "https://github.com/apache/airflow/pull/70054", number: 70054, state: "closed", author: "Fury0508", created: "2026-07-17T20:42:58Z", at: "2026-08-01T10:00:00Z" },
    { url: "https://github.com/apache/airflow/pull/78981", number: 78981, state: "merged", author: "AlessioMasala7", created: "2026-12-14T15:27:24Z", at: "2026-12-17T16:13:04Z" },
  ]);
  assert.deepEqual(result.people, ["sanikakura"]);
});

test("fromTimeline maps an open pull request", () => {
  const result = plain(T.fromTimeline(airflowOpen, "apache/airflow"));
  assert.deepEqual(result.prs, [
    { url: "https://github.com/apache/airflow/pull/79476", number: 79476, state: "open", author: "orlandoascanio", created: "2026-12-21T06:15:04Z", at: "2026-12-21T06:15:04Z" },
  ]);
});

test("fromTimeline ignores pull requests in other repos, even merged ones", () => {
  const result = plain(T.fromTimeline(excalidraw, "Excalidraw/Excalidraw"));
  assert.deepEqual(result.prs.map((pr) => pr.url), ["https://github.com/excalidraw/excalidraw/pull/11737"]);
  assert.equal(result.prs[0].state, "closed");
});

test("fromTimeline lists a pull request once even if it referenced the issue twice", () => {
  const twice = [...airflowOpen, xref("https://github.com/apache/airflow/pull/79476", { author: "orlandoascanio", created: "2026-12-21T06:15:04Z" })];
  assert.equal(T.fromTimeline(twice, "apache/airflow").prs.length, 1);
});

test("fromTimeline with no pull requests, or with junk, finds nothing", () => {
  assert.deepEqual(plain(T.fromTimeline([label, comment("someone")], "apache/airflow")).prs, []);
  for (const junk of [null, {}, "x", [null, 1, { event: "cross-referenced" }, { event: "cross-referenced", source: {} }]]) {
    assert.deepEqual(plain(T.fromTimeline(junk, "apache/airflow")), { prs: [], people: [] });
  }
});

test("fromPull maps merged, open and closed pull requests", () => {
  assert.deepEqual(plain(T.fromPull(mergedPull)).prs, [
    { url: "https://github.com/apache/airflow/pull/78981", number: 78981, state: "merged", author: "AlessioMasala7", created: "2026-12-14T15:27:24Z", at: "2026-12-17T16:13:04Z" },
  ]);
  const open = { ...mergedPull, state: "open", merged: false, merged_at: null, closed_at: null };
  assert.equal(T.fromPull(open).prs[0].state, "open");
  const closed = { ...mergedPull, merged: false, merged_at: null };
  assert.equal(T.fromPull(closed).prs[0].state, "closed");
  assert.deepEqual(plain(T.fromPull(null)), { prs: [], people: [] });
});

test("apiError reads rate limits, missing issues and other failures", () => {
  assert.deepEqual(plain(T.apiError(403, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798209891" }, NOW)), { kind: "rate", reset: 1798209891000 });
  assert.deepEqual(plain(T.apiError(429, { "retry-after": "60" }, NOW)), { kind: "rate", reset: NOW + 60 * 1000 });
  assert.deepEqual(plain(T.apiError(403, {}, NOW)), { kind: "rate", reset: null });
  assert.deepEqual(plain(T.apiError(404, {}, NOW)), { kind: "missing" });
  assert.deepEqual(plain(T.apiError(500, {}, NOW)), { kind: "failed", status: 500 });
});

// ---- Status ---------------------------------------------------------------------------------

test("without a check, the stored status decides the step", () => {
  assert.equal(T.derive(entry("claimed"), null, "").step, "tracked");
  assert.equal(T.derive(entry("forked"), null, "").step, "engaged");
  assert.equal(T.derive(entry("pr"), null, "").step, "pr");
  assert.equal(T.derive(entry("merged"), null, "").step, "merged");
});

test("a merged pull request by the user means merged", () => {
  const check = { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") };
  const result = plain(T.derive(entry(), check, "alessiomasala7"));
  assert.equal(result.step, "merged");
  assert.equal(result.pr.number, 78981);
  assert.equal(result.mine, true);
});

test("with a username, other people's pull requests don't count", () => {
  const check = { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") };
  const result = plain(T.derive(entry(), check, "someone-else"));
  assert.equal(result.step, "tracked");
  assert.equal(result.pr, null);
  // ...but a merged one is worth knowing about, so you don't keep working on a fixed issue.
  assert.equal(result.other.number, 78981);
});

test("with a username, a comment or an assignment counts as claimed or commented", () => {
  const check = { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") };
  assert.equal(T.derive(entry(), check, "SanikaKura").step, "engaged");
  assert.equal(T.derive(entry(), { at: NOW, prs: [], people: ["octocat"] }, "octocat").step, "engaged");
  assert.equal(T.derive(entry(), { at: NOW, prs: [], people: ["octocat"] }, "").step, "tracked");
});

test("without a username, pull requests opened since you started tracking count", () => {
  const check = { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") };
  const result = plain(T.derive(entry(), check, ""));
  assert.equal(result.step, "merged");
  assert.equal(result.pr.number, 78981);
  assert.equal(result.mine, false);
  // Tracked after the merge: that PR was someone else's work, not yours.
  assert.equal(T.derive(entry("claimed", { since: "2026-12-20" }), check, "").step, "tracked");
});

test("an open pull request means PR opened, and beats a closed one", () => {
  const check = { at: NOW, ...T.fromTimeline(airflowOpen, "apache/airflow") };
  assert.equal(T.derive(entry(), check, "orlandoascanio").step, "pr");
  const both = {
    at: NOW,
    prs: [
      { url: "https://github.com/apache/airflow/pull/1", number: 1, state: "closed", author: "me", created: "2026-12-13T00:00:00Z", at: "2026-12-14T00:00:00Z" },
      { url: "https://github.com/apache/airflow/pull/2", number: 2, state: "open", author: "me", created: "2026-12-15T00:00:00Z", at: "2026-12-15T00:00:00Z" },
    ],
    people: [],
  };
  const result = T.derive(entry(), both, "me");
  assert.equal(result.step, "pr");
  assert.equal(result.pr.number, 2);
});

test("a pull request closed without merge shows as closed", () => {
  const check = { at: NOW, ...T.fromTimeline(excalidraw, "excalidraw/excalidraw") };
  const result = T.derive({ ...entry(), repo: "excalidraw/excalidraw", since: "2026-07-01" }, check, "tdg-ninja");
  assert.equal(result.step, "closed");
  assert.equal(result.pr.number, 11737);
});

test("a pasted pull request link counts as yours whoever the username is", () => {
  const check = { at: NOW, ...T.fromPull(mergedPull) };
  const result = T.derive(entry("pr", { pr: "https://github.com/apache/airflow/pull/78981" }), check, "octocat");
  assert.equal(result.step, "merged");
  assert.equal(result.mine, true);
});

test("a stored pull request link counts before its first check", () => {
  const pr = "https://github.com/apache/airflow/pull/78981";
  const merged = plain(T.derive(entry("merged", { pr }), null, ""));
  assert.equal(merged.step, "merged");
  assert.equal(merged.pr.url, pr);
  assert.equal(merged.pr.number, 78981);
  assert.equal(merged.mine, true);
  const opened = plain(T.derive(entry("pr", { pr }), null, "octocat"));
  assert.equal(opened.step, "pr");
  assert.equal(opened.pr.state, "open");
});

test("marking an issue done by hand wins over a closed pull request", () => {
  const check = { at: NOW, ...T.fromTimeline(excalidraw, "excalidraw/excalidraw") };
  assert.equal(T.derive({ ...entry("merged"), repo: "excalidraw/excalidraw" }, check, "tdg-ninja").step, "merged");
});

test("sync moves the stored status forward for your own pull request, never back", () => {
  const state = { [ISSUE]: entry("claimed") };
  const merged = T.derive(state[ISSUE], { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") }, "AlessioMasala7");
  const next = plain(T.sync(state, ISSUE, merged, "2026-12-25"));
  assert.equal(next[ISSUE].status, "merged");
  assert.equal(next[ISSUE].pr, "https://github.com/apache/airflow/pull/78981");
  assert.equal(next[ISSUE].updated, "2026-12-25");
  assert.equal(state[ISSUE].status, "claimed", "input is not mutated");

  const opened = T.derive(state[ISSUE], { at: NOW, ...T.fromTimeline(airflowOpen, "apache/airflow") }, "orlandoascanio");
  assert.equal(T.sync(state, ISSUE, opened, "2026-12-25")[ISSUE].status, "pr");
  // Someone else's PR (no username given) is shown but never written into your tracker.
  const theirs = T.derive(state[ISSUE], { at: NOW, ...T.fromTimeline(airflowMerged, "apache/airflow") }, "");
  assert.deepEqual(plain(T.sync(state, ISSUE, theirs, "2026-12-25")), plain(state));
  const done = { [ISSUE]: entry("merged") };
  assert.equal(T.sync(done, ISSUE, opened, "2026-12-25")[ISSUE].status, "merged");
});

test("track remembers the day you started, so older pull requests can be told apart", () => {
  const state = T.track({}, { url: ISSUE, repo: "apache/airflow", title: "Filter" }, "2026-12-12");
  assert.equal(state[ISSUE].since, "2026-12-12");
});

// ---- Cache and throttling -------------------------------------------------------------------

test("an issue is checked again only after 30 minutes, unless you ask", () => {
  const fresh = { at: NOW - 29 * MINUTE, prs: [], people: [] };
  const stale = { at: NOW - 31 * MINUTE, prs: [], people: [] };
  assert.equal(T.due(entry(), undefined, NOW, false), true);
  assert.equal(T.due(entry(), fresh, NOW, false), false);
  assert.equal(T.due(entry(), stale, NOW, false), true);
  assert.equal(T.due(entry(), fresh, NOW, true), true);
  // Merged is the end of the road: nothing left to check.
  assert.equal(T.due(entry("merged"), undefined, NOW, true), false);
});

test("plan checks nothing when nothing is tracked or GitHub asked us to wait", () => {
  assert.deepEqual(plain(T.plan({}, {}, NOW, { force: true })), []);
  const state = { [ISSUE]: entry() };
  assert.deepEqual(plain(T.plan(state, {}, NOW, { force: true, limit: NOW + 5 * MINUTE })), []);
  assert.deepEqual(plain(T.plan(state, {}, NOW, { limit: NOW - 1 })), [ISSUE]);
});

test("plan checks the longest-unchecked issues first and caps each run", () => {
  const urls = [1, 2, 3, 4].map((n) => `https://github.com/a/b/issues/${n}`);
  const state = Object.fromEntries(urls.map((url) => [url, entry()]));
  const cache = {
    [urls[0]]: { at: NOW - 40 * MINUTE, prs: [], people: [] },
    [urls[1]]: { at: NOW - 90 * MINUTE, prs: [], people: [] },
    [urls[3]]: { at: NOW - 5 * MINUTE, prs: [], people: [] },
  };
  assert.deepEqual(plain(T.plan(state, cache, NOW, {})), [urls[2], urls[1], urls[0]]);
  assert.deepEqual(plain(T.plan(state, cache, NOW, { max: 2 })), [urls[2], urls[1]]);
});

// A fetch stand-in that answers from a table and records every request.
function fakeFetch(routes) {
  const calls = [];
  const fetch = async (url) => {
    calls.push(url);
    const route = routes[url];
    if (!route) throw new TypeError("Failed to fetch");
    const headers = { "x-ratelimit-remaining": "40", ...(route.headers || {}) };
    return {
      ok: (route.status ?? 200) < 400,
      status: route.status ?? 200,
      headers: { get: (name) => headers[name.toLowerCase()] ?? null },
      json: async () => route.body,
    };
  };
  return { fetch, calls };
}
const timelineUrl = (repo, n, page = "") => `https://api.github.com/repos/${repo}/issues/${n}/timeline?per_page=100${page}`;
const noSleep = async () => {};

test("checkAll costs one timeline request per issue and caches the result", async () => {
  const OPEN = "https://github.com/apache/airflow/issues/79263";
  const state = { [ISSUE]: entry(), [OPEN]: entry() };
  const { fetch, calls } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: { body: airflowMerged },
    [timelineUrl("apache/airflow", 79263)]: { body: airflowOpen },
  });
  const run = await T.checkAll(state, {}, { fetch, now: NOW, sleep: noSleep });
  assert.equal(calls.length, 2);
  assert.equal(run.error, null);
  assert.equal(run.cache[ISSUE].at, NOW);
  assert.equal(run.cache[OPEN].prs[0].number, 79476);

  // Ten minutes later nothing is due, so no request at all.
  const again = await T.checkAll(state, run.cache, { fetch, now: NOW + 10 * MINUTE, sleep: noSleep });
  assert.equal(calls.length, 2);
  assert.deepEqual(plain(again.cache), plain(run.cache));
  // "Check now" goes to GitHub again.
  await T.checkAll(state, run.cache, { fetch, now: NOW + 10 * MINUTE, force: true, sleep: noSleep });
  assert.equal(calls.length, 4);
});

test("checkAll makes no request when nothing is tracked", async () => {
  const { fetch, calls } = fakeFetch({});
  const run = await T.checkAll({}, {}, { fetch, now: NOW, force: true, sleep: noSleep });
  assert.equal(calls.length, 0);
  assert.equal(run.error, null);
});

test("checkAll waits between requests", async () => {
  const OPEN = "https://github.com/apache/airflow/issues/79263";
  const { fetch } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: { body: airflowMerged },
    [timelineUrl("apache/airflow", 79263)]: { body: airflowOpen },
  });
  const waits = [];
  await T.checkAll({ [ISSUE]: entry(), [OPEN]: entry() }, {}, { fetch, now: NOW, gap: 500, sleep: async (ms) => { waits.push(ms); } });
  assert.deepEqual(waits, [500]);
});

test("checkAll uses the pull request endpoint when the PR link is known", async () => {
  const { fetch, calls } = fakeFetch({
    "https://api.github.com/repos/apache/airflow/pulls/78981": { body: mergedPull },
  });
  const state = { [ISSUE]: entry("pr", { pr: "https://github.com/apache/airflow/pull/78981" }) };
  const run = await T.checkAll(state, {}, { fetch, now: NOW, sleep: noSleep });
  assert.deepEqual(calls, ["https://api.github.com/repos/apache/airflow/pulls/78981"]);
  assert.equal(T.derive(state[ISSUE], run.cache[ISSUE], "").step, "merged");
});

test("checkAll reads the last timeline page too when an issue has more than 100 events", async () => {
  const last = "https://api.github.com/repositories/33884891/issues/70031/timeline?per_page=100&page=3";
  const { fetch, calls } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: {
      body: [label, comment("SanikaKura")],
      headers: { link: `<https://api.github.com/repositories/33884891/issues/70031/timeline?per_page=100&page=2>; rel="next", <${last}>; rel="last"` },
    },
    [last]: { body: airflowMerged.slice(2) },
  });
  const run = await T.checkAll({ [ISSUE]: entry() }, {}, { fetch, now: NOW, sleep: noSleep });
  assert.deepEqual(calls, [timelineUrl("apache/airflow", 70031), last]);
  assert.equal(T.derive(entry(), run.cache[ISSUE], "AlessioMasala7").step, "merged");
  assert.deepEqual(plain(run.cache[ISSUE].people), ["sanikakura"]);
});

test("checkAll stops at the rate limit and remembers when it resets", async () => {
  const OPEN = "https://github.com/apache/airflow/issues/79263";
  const { fetch, calls } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: {
      status: 403,
      body: { message: "API rate limit exceeded" },
      headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798209891" },
    },
    [timelineUrl("apache/airflow", 79263)]: { body: airflowOpen },
  });
  const run = await T.checkAll({ [ISSUE]: entry(), [OPEN]: entry() }, {}, { fetch, now: NOW, sleep: noSleep });
  assert.equal(calls.length, 1);
  assert.deepEqual(plain(run.error), { kind: "rate", reset: 1798209891000 });
  assert.equal(run.limit, 1798209891000);
  assert.deepEqual(plain(run.cache), {});
});

test("checkAll stops after the last request GitHub allows this hour", async () => {
  const OPEN = "https://github.com/apache/airflow/issues/79263";
  const { fetch, calls } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: { body: airflowMerged, headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798209891" } },
    [timelineUrl("apache/airflow", 79263)]: { body: airflowOpen },
  });
  const run = await T.checkAll({ [ISSUE]: entry(), [OPEN]: entry() }, {}, { fetch, now: NOW, sleep: noSleep });
  assert.equal(calls.length, 1);
  assert.equal(run.cache[ISSUE].at, NOW);
  assert.equal(run.limit, 1798209891000);
});

test("checkAll stops quietly when offline", async () => {
  const { fetch, calls } = fakeFetch({});
  const run = await T.checkAll({ [ISSUE]: entry() }, {}, { fetch, now: NOW, sleep: noSleep });
  assert.equal(calls.length, 1);
  assert.deepEqual(plain(run.error), { kind: "network" });
  assert.deepEqual(plain(run.cache), {});
});

test("checkAll notes an issue GitHub can't find and moves on", async () => {
  const OPEN = "https://github.com/apache/airflow/issues/79263";
  const { fetch, calls } = fakeFetch({
    [timelineUrl("apache/airflow", 70031)]: { status: 404, body: { message: "Not Found" } },
    [timelineUrl("apache/airflow", 79263)]: { body: airflowOpen },
  });
  const run = await T.checkAll({ [ISSUE]: entry(), [OPEN]: entry() }, {}, { fetch, now: NOW, sleep: noSleep });
  assert.equal(calls.length, 2);
  assert.equal(run.error, null);
  assert.deepEqual(plain(run.cache[ISSUE]), { at: NOW, missing: true, prs: [], people: [] });
  assert.equal(run.cache[OPEN].prs.length, 1);
});

test("checks are saved per issue and broken cache data reads as empty", () => {
  const map = new Map();
  const storage = { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, v), removeItem: (k) => map.delete(k) };
  T.saveChecks(storage, { [ISSUE]: { at: NOW, prs: [], people: [] } });
  assert.equal(T.loadChecks(storage)[ISSUE].at, NOW);
  map.set("radar-tracker-checks", "{nope");
  assert.deepEqual(plain(T.loadChecks(storage)), {});
  map.set("radar-tracker-checks", JSON.stringify({ [ISSUE]: { at: "soon" }, x: null }));
  assert.deepEqual(plain(T.loadChecks(storage)), {});
  assert.deepEqual(plain(T.loadChecks(null)), {});
});

// ---- Next steps -----------------------------------------------------------------------------

test("nextStep points to the issue, the fork, the compare page or the PR", () => {
  const prUrl = "https://github.com/apache/airflow/pull/79476";
  const pr = { url: prUrl, number: 79476, state: "open", author: "me" };
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("claimed"), { step: "tracked", pr: null })), { kind: "comment", href: ISSUE });
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("claimed"), { step: "engaged", pr: null })), { kind: "fork", href: "https://github.com/apache/airflow/fork" });
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("forked"), { step: "engaged", pr: null })), { kind: "compare", href: "https://github.com/apache/airflow/compare" });
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("pr"), { step: "pr", pr })), { kind: "review", href: prUrl });
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("pr"), { step: "pr", pr: null })), { kind: "review", href: "https://github.com/apache/airflow/pulls" });
  assert.deepEqual(plain(T.nextStep(ISSUE, entry("pr"), { step: "closed", pr: { ...pr, state: "closed" } })), { kind: "closed", href: prUrl });
});

test("after a merge the next step is For you in next-step mode", () => {
  assert.equal(T.forYouUrl("octocat"), "../for-you/?u=octocat&mode=next");
  assert.equal(T.forYouUrl(""), "../for-you/");
  assert.equal(T.forYouUrl("<script>"), "../for-you/");
  assert.equal(T.forYouUrl("Octo-Cat", "../../for-you/"), "../../for-you/?u=Octo-Cat&mode=next");
});

// ---- Refill from a GitHub username ------------------------------------------------------------
// Browser storage belongs to one web address, so a tracker can come up empty. One search request
// finds the user's recent pull requests; the issues they fix are tracked again.

function searchItem(number, { state = "open", merged = null, created, closed = null, title, body, repo = "apache/airflow" }) {
  const url = `https://github.com/${repo}/pull/${number}`;
  return {
    number, state, title, body, draft: false,
    created_at: created, closed_at: closed,
    html_url: url,
    repository_url: `https://api.github.com/repos/${repo}`,
    user: { login: "AlessioMasala7" },
    pull_request: { html_url: url, merged_at: merged },
  };
}
const searchItems = [
  searchItem(79767, { created: "2026-12-24T09:27:36Z", title: "Keep format=password masking from created_dag_version on unversioned bundles", body: "Keeps the masking when a bundle has no version." }),
  searchItem(79194, { created: "2026-12-16T17:52:16Z", title: "Fix/issue 79193 xcom missing ti", body: "<!--\n* closes: #ISSUE\n-->" }),
  searchItem(79061, { created: "2026-12-15T12:09:49Z", title: "Avoid PostgreSQL 65,535 bind parameter limit in API authorization filters (#78779)", body: "Fixes #78779.\n\nCloses: #78779" }),
  searchItem(79048, { state: "closed", created: "2026-12-15T11:31:20Z", closed: "2026-12-15T12:00:43Z", title: "Fix blocking synchronous calls in OpenAI and Teradata triggers (#78995)", body: "Fixes #78995." }),
  searchItem(78981, { state: "closed", merged: "2026-12-17T16:13:04Z", created: "2026-12-14T15:27:24Z", closed: "2026-12-17T16:13:04Z", title: "Make multiselect filter pill and dropdown width responsive", body: "Instead of a fixed `460px` width the pill fits its content.\n\nCloses: #70031" }),
];
const TODAY = "2026-12-25";
const MERGED_ISSUE = "https://github.com/apache/airflow/issues/70031";
const OPEN_ISSUE = "https://github.com/apache/airflow/issues/78779";

test("the refill asks GitHub's search for one user's last 3 months of pull requests to other people's repos", () => {
  assert.equal(
    T.importUrl("Octo-Cat", TODAY),
    "https://api.github.com/search/issues?q=type%3Apr%20author%3AOcto-Cat%20-user%3AOcto-Cat%20created%3A%3E%3D2026-09-26&sort=created&order=desc&per_page=30",
  );
  assert.equal(T.importUrl("https://github.com/octocat", TODAY), T.importUrl("octocat", TODAY));
  assert.equal(T.importUrl("<script>", TODAY), null);
  assert.equal(T.importUrl("", TODAY), null);
});

test("the issue a pull request fixes comes from GitHub's closing keywords, in the same repo only", () => {
  const repo = "apache/airflow";
  assert.equal(T.closingIssue("Closes: #70031", repo), 70031);
  assert.equal(T.closingIssue("Fixes #78779.\n\nCloses: #78779", repo), 78779);
  assert.equal(T.closingIssue("Fixed #1. Also fixes #2", repo), 1);
  assert.equal(T.closingIssue("resolves Apache/Airflow#12", repo), 12);
  assert.equal(T.closingIssue("Resolved: https://github.com/apache/airflow/issues/9", repo), 9);
  assert.equal(T.closingIssue("fixes other/repo#5", repo), null);
  assert.equal(T.closingIssue("Fixes https://github.com/other/repo/issues/5", repo), null);
  assert.equal(T.closingIssue("* closes: #ISSUE", repo), null);
  assert.equal(T.closingIssue("Instead of a fixed `460px` width", repo), null);
  assert.equal(T.closingIssue("Prefixes #12, related: #13", repo), null);
  assert.equal(T.closingIssue("", repo), null);
  assert.equal(T.closingIssue(null, repo), null);
});

test("a refill tracks the issues your open and merged pull requests fix, newest first", () => {
  const found = plain(T.fromSearch(searchItems, NOW, TODAY));
  // 79767 links no issue, 79194 kept the template placeholder, 79048 closed without a merge.
  assert.deepEqual(Object.keys(found.entries), [OPEN_ISSUE, MERGED_ISSUE]);
  assert.deepEqual(found.entries[MERGED_ISSUE], {
    status: "merged",
    repo: "apache/airflow",
    title: "Make multiselect filter pill and dropdown width responsive",
    // The day of the last real change (merged, else opened), so the panel lists newest first.
    updated: "2026-12-17",
    since: "2026-12-14",
    pr: "https://github.com/apache/airflow/pull/78981",
  });
  assert.equal(found.entries[OPEN_ISSUE].status, "pr");
  assert.equal(found.entries[OPEN_ISSUE].pr, "https://github.com/apache/airflow/pull/79061");
  assert.equal(found.entries[OPEN_ISSUE].updated, "2026-12-15");
  // GitHub's answer doubles as the first check, so the refill costs no further requests.
  assert.deepEqual(found.checks[MERGED_ISSUE], {
    at: NOW,
    people: [],
    prs: [{ url: "https://github.com/apache/airflow/pull/78981", number: 78981, state: "merged", author: "AlessioMasala7", created: "2026-12-14T15:27:24Z", at: "2026-12-17T16:13:04Z" }],
  });
  assert.equal(T.derive(found.entries[MERGED_ISSUE], found.checks[MERGED_ISSUE], "AlessioMasala7").step, "merged");
  assert.equal(T.derive(found.entries[OPEN_ISSUE], found.checks[OPEN_ISSUE], "AlessioMasala7").step, "pr");
});

test("a refill keeps one entry per issue, prefers the merged pull request and stops at ten", () => {
  const retry = searchItem(80100, { created: "2026-12-22T10:00:00Z", title: "Second try at the filter width", body: "Fixes #70031" });
  const one = plain(T.fromSearch([retry, searchItems[4]], NOW, TODAY));
  assert.deepEqual(Object.keys(one.entries), [MERGED_ISSUE]);
  assert.equal(one.entries[MERGED_ISSUE].status, "merged");
  assert.equal(one.entries[MERGED_ISSUE].pr, "https://github.com/apache/airflow/pull/78981");
  assert.equal(one.entries[MERGED_ISSUE].since, "2026-12-14");
  assert.deepEqual(one.checks[MERGED_ISSUE].prs.map((pr) => pr.number), [80100, 78981]);

  const many = Array.from({ length: 14 }, (_, i) =>
    searchItem(80000 + i, { created: `2026-12-${String(20 - i).padStart(2, "0")}T10:00:00Z`, title: `Change ${i}`, body: `Fixes #${70100 + i}` }));
  const capped = T.fromSearch(many, NOW, TODAY);
  assert.equal(Object.keys(capped.entries).length, 10);
  assert.ok(capped.entries["https://github.com/apache/airflow/issues/70100"], "the newest are kept");
  assert.deepEqual(plain(T.fromSearch([], NOW, TODAY)), { entries: {}, checks: {} });
  assert.deepEqual(plain(T.fromSearch([{ number: 3, state: "open", body: "Fixes #2" }], NOW, TODAY)), { entries: {}, checks: {} });
});

test("a refill costs one search request, and a used-up limit or no network is reported", async () => {
  const url = T.importUrl("AlessioMasala7", TODAY);
  const ok = fakeFetch({ [url]: { body: { total_count: 5, incomplete_results: false, items: searchItems } } });
  const found = plain(await T.importPrs("AlessioMasala7", { fetch: ok.fetch, now: NOW, today: TODAY }));
  assert.deepEqual(ok.calls, [url]);
  assert.equal(found.error, null);
  assert.deepEqual(Object.keys(found.entries), [OPEN_ISSUE, MERGED_ISSUE]);

  const limited = fakeFetch({
    [url]: { status: 403, body: { message: "API rate limit exceeded" }, headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798209891" } },
  });
  const stopped = plain(await T.importPrs("AlessioMasala7", { fetch: limited.fetch, now: NOW, today: TODAY }));
  assert.deepEqual(stopped.error, { kind: "rate", reset: 1798209891000 });
  assert.deepEqual(stopped.entries, {});

  const offline = plain(await T.importPrs("AlessioMasala7", { fetch: fakeFetch({}).fetch, now: NOW, today: TODAY }));
  assert.equal(offline.error.kind, "network");

  const none = fakeFetch({});
  const bad = plain(await T.importPrs("<script>", { fetch: none.fetch, now: NOW, today: TODAY }));
  assert.equal(bad.error.kind, "failed");
  assert.equal(none.calls.length, 0);
});

test("a refill adds new issues and leaves the ones you already track alone", () => {
  const mine = { [MERGED_ISSUE]: entry("claimed") };
  const found = T.fromSearch(searchItems, NOW, TODAY);
  const next = plain(T.addFound(mine, found.entries));
  assert.deepEqual(next[MERGED_ISSUE], plain(mine[MERGED_ISSUE]));
  assert.equal(next[OPEN_ISSUE].status, "pr");
  assert.deepEqual(Object.keys(next).sort(), [MERGED_ISSUE, OPEN_ISSUE].sort());
});
