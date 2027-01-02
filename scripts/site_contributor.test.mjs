import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const source = read("../site/assets/contributor.js");
// The page loads history.js first: it builds the search, reads GitHub's error answers and fetches the
// repositories' stars, language and description.
const historySource = read("../site/assets/history.js");
const html = read("../site/contributor/index.html");
const css = read("../site/assets/css/contributor.css");

// The English i18n the page loads in the browser, without the ready promise or DOM wiring.
function englishI18n() {
  const select = { value: "", addEventListener() {} };
  const context = {
    window: {},
    navigator: { language: "en" },
    localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: {
      documentElement: { dataset: {} },
      getElementById: () => select,
      querySelectorAll: () => [],
    },
  };
  vm.runInNewContext(i18nSource(), context);
  const { locale, t, messages } = context.window.RadarI18n;
  return { locale, t, messages };
}

const i18n = englishI18n();
const context = { window: { RadarI18n: i18n }, URL };
vm.runInNewContext(historySource, context);
vm.runInNewContext(source, context);
const {
  validUsername, parseUsername, searchUrl, firstUrl, firstMerge, classify, slimItem, loadMerged, groupByRepo, radarRepos, radarPages,
  onRadar, radarHref, summaryText, cvMarkdown, sortProjects, monthsOf, kindsOf, factsOf, cvModel, formatRange, resetTime, errorText,
  accountType, noteText, rememberedLogin, CACHE_PREFIX, CACHE_MS, MAX_PAGES, MAX_REQUESTS, QUIET_MS, EXTRA_QUIET_MS, WHOLE_MS, EXTRA_WHOLE_MS,
} = context.window.RadarContributor;
const radarHistory = context.window.RadarHistory;
// Values made inside the vm have their own Array/Object prototypes, so compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));
const item = (repo, number, closed, overrides = {}) => ({
  repository_url: `https://api.github.com/repos/${repo}`,
  html_url: `https://github.com/${repo}/pull/${number}`,
  number,
  title: `PR ${number}`,
  closed_at: closed,
  ...overrides,
});
const NOW = Date.parse("2027-01-01T12:00:00Z");

// ---- Usernames -------------------------------------------------------------------------------

test("accepts real GitHub usernames", () => {
  for (const name of ["a", "umesh", "7", "octocat", "user1234", "umesh-pal", "a-b-c", "OctoCat", "99octo"]) {
    assert.equal(validUsername(name), true, name);
  }
});

test("accepts a username with the maximum length of 39 characters", () => {
  assert.equal(validUsername("a".repeat(39)), true);
});

test("rejects usernames with invalid hyphens", () => {
  for (const name of ["-a", "a-", "a--b", "--a", "a--"]) {
    assert.equal(validUsername(name), false, name);
  }
});

test("rejects spaces and special characters", () => {
  for (const name of [
    "a b", " a", "a ", "a_b", "a.b", "@umesh", "<script>", "dependabot[bot]",
  ]) {
    assert.equal(validUsername(name), false, name);
  }
});

test("rejects empty and over-long usernames", () => {
  assert.equal(validUsername(""), false);
  assert.equal(validUsername("a".repeat(40)), false);
});

test("rejects non-string values", () => {
  for (const name of [null, undefined, 123, true, {}, []]) {
    assert.equal(validUsername(name), false, String(name));
  }
});

test("the field takes a name, @name or a profile address, and tells a bot from a typo", () => {
  for (const [text, login] of [
    ["octocat", "octocat"], ["  octocat  ", "octocat"], ["@octocat", "octocat"], ["7", "7"],
    ["https://github.com/octocat", "octocat"], ["github.com/octocat/", "octocat"],
    ["http://www.github.com/octocat?tab=repositories", "octocat"],
    ["https://github.com/octocat/Hello-World/pull/1", "octocat"],
    ["https://github.com/orgs/kubernetes/people", "kubernetes"], ["https://github.com/sponsors/octocat", "octocat"],
    ["https://github.com/stars/octocat/lists/tools", "octocat"], ["github.com/users/octocat/projects/1", "octocat"],
    // The word alone can be somebody's name; only as a GitHub address is it a page of GitHub's own.
    ["explore", "explore"],
  ]) {
    assert.deepEqual(plain(parseUsername(text)), { login }, text);
  }
  // An app's account opens pull requests, but it is not a person: say so instead of "no such user". The
  // account GitHub puts in place of people who deleted theirs holds the work of many.
  for (const text of ["dependabot[bot]", "@renovate[bot]", "github-actions[BOT]", "https://github.com/apps/dependabot",
    "ghost", "@Ghost", "https://github.com/ghost"]) {
    assert.deepEqual(plain(parseUsername(text)), { error: "bot" }, text);
  }
  for (const text of ["", "   ", "a b", "a--b", "<script>", "octo_cat", "https://example.com/octocat", "a".repeat(40), null, undefined,
    // A page of GitHub's own is nobody's profile.
    "https://github.com/settings/profile", "github.com/pulls", "https://github.com/features/actions", "https://github.com/search?q=octocat",
    "https://github.com/orgs", "https://github.com/sponsors/"]) {
    assert.deepEqual(plain(parseUsername(text)), { error: "invalid" }, String(text));
  }
});

// ---- Kinds of work ---------------------------------------------------------------------------

test("a pull request's kind is what its title says, and its labels only when the title names none", () => {
  const cases = [
    // The type in front, and the scope that narrows it.
    ["docs: add a page about caching", [], "docs"],
    ["Docs: describe the rules card", [], "docs"],
    ["fix(parser): keep chunk alignment", [], "fixes"],
    ["fix(docs): repair the breadcrumb links", [], "docs"],
    ["feat: add a provider", [], "features"],
    ["feat!: drop the old API", [], "features"],
    ["feat(i18n): add French", [], "translation"],
    ["test(api): cover the plan helpers", [], "tests"],
    ["[docs] explain the cache", [], "docs"],
    ["🐛 fix(expose): reserve the startup file names", [], "fixes"],
    // The rest of the title, in words that leave no doubt.
    ["feat: add tests for the parser", [], "tests"],
    ["chore: update the README", [], "docs"],
    ["Translate guide chapter 6 to Arabic (#558)", [], "translation"],
    ["Add Italian translation", [], "translation"],
    ["Add tests for the copy and exec commands", [], "tests"],
    ["Fix failing test for the sort", [], "tests"],
    ["Add a regression test for the empty file", [], "tests"],
    ["Fix search Delete removing a whole group", [], "fixes"],
    ["Update the README", [], "docs"],
    ["Improve the API documentation", [], "docs"],
    ["Add docstring to tower_builder", [], "docs"],
    ["Document how maintainers handle two requests at once", [], "docs"],
    ["Implement retries for uploads", [], "features"],
    ["Add support for YAML config", [], "features"],
    // Labels, when the title says nothing.
    ["Keep the window open when Collapse All closes every tab", ["bug"], "fixes"],
    ["Show how long ago the data was collected", [{ name: "kind/documentation" }], "docs"],
    ["Rename SmokeOutcome", [{ name: "type: enhancement" }], "features"],
    ["Correct the overflow claim", [{ name: "documentation📝" }], "docs"],
    // The title wins over a label that only names the area it touched.
    ["feat(web): show large counts in a compact form", ["web", "tests"], "features"],
  ];
  for (const [title, labels, kind] of cases) assert.equal(classify(title, labels), kind, title);
});

test("a pull request that doesn't say what it is stays unclassified", () => {
  const cases = [
    ["Add a contributor page username form", []],
    ["Bump lodash from 4.17.20 to 4.17.21", [{ name: "dependencies" }]],
    ["chore(deps): restore the lockfile", ["dependencies"]],
    ["refactor: remove duplication in truncate", []],
    ["Report: small fixes", []],
    // Words that look like a kind but are about code.
    ["Add test mode to the CLI", []],
    ["Fixture cleanup", []],
    ["Add link to documentation in the error message", []],
    ["Documents upload fails on Safari", []],
    ["Address translation for guest pages", []],
    ["Speed up the translation cache", []],
    // Labels that disagree are no answer.
    ["Order review refuses IDs that start with #", ["bug", "enhancement", "tests"]],
    ["", []],
    [null, null],
    [undefined, "bug"],
  ];
  for (const [title, labels] of cases) assert.equal(classify(title, labels), "", String(title));
});

// ---- The search and what the page keeps of it -------------------------------------------------

const API_Q = "type:pr author:octocat is:merged -user:octocat";

function memoryStorage() {
  const map = new Map();
  return { map, getItem: (key) => (map.has(key) ? map.get(key) : null), setItem: (key, value) => map.set(key, String(value)) };
}

// A request nobody ever answers.
const SILENCE = Symbol("silence");

// An answer that comes in pieces, whenever the test sends one, and ends when the test ends it.
function trickle() {
  let line;
  const body = new ReadableStream({ start(controller) { line = controller; } });
  return { pieces: new Response(body, { status: 200 }), send: (text) => line.enqueue(new TextEncoder().encode(text)), end: () => line.close() };
}

// Timers that only move when the test says so.
function handTimers() {
  let now = 0;
  let last = 0;
  const waiting = new Map();
  return {
    setTimeout: (fn, ms) => { last += 1; waiting.set(last, { at: now + ms, fn }); return last; },
    clearTimeout: (id) => waiting.delete(id),
    async pass(ms) {
      now += ms;
      for (const [id, { at, fn }] of [...waiting]) if (at <= now) { waiting.delete(id); fn(); }
      await settle();
    },
    get size() { return waiting.size; },
  };
}

// A fetch that answers from a list of { status, body, headers } (or throws an Error from it) and records every URL.
function fakeFetch(answers) {
  const calls = [];
  const fn = async (url) => {
    calls.push(String(url));
    const answer = answers.shift();
    assert.ok(answer, `an unexpected request: ${url}`);
    if (answer instanceof Error) throw answer;
    if (answer === SILENCE) return new Promise(() => {});
    if (answer.pieces) return answer.pieces;
    const headers = new Map(Object.entries(answer.headers || {}));
    return {
      ok: answer.status >= 200 && answer.status < 300,
      status: answer.status,
      headers: { get: (name) => headers.get(name) ?? null },
      json: async () => answer.body,
    };
  };
  fn.calls = calls;
  return fn;
}

// One page of search results: `count` merged PRs numbered from `from` down, spread over seven projects.
function results(count, total, from = 1000, extra = {}) {
  const items = Array.from({ length: count }, (_, i) => item(`org${(from - i) % 7}/repo`, from - i, "2026-06-01T00:00:00Z", {
    pull_request: { merged_at: "2026-06-02T00:00:00Z" },
  }));
  return { status: 200, body: { total_count: total, incomplete_results: false, items, ...extra } };
}
const oldest = { status: 200, body: { total_count: 1352, incomplete_results: false, items: [item("first/one", 1, "2024-03-05T00:00:00Z", { created_at: "2024-03-01T00:00:00Z" })] } };
const rateLimited = { status: 403, headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": String(NOW / 1000 + 42) }, body: {} };

test("the search is the one history.js builds for /for-you/, one page at a time", () => {
  assert.equal(searchUrl("octocat"), radarHistory.searchUrl("octocat"));
  const first = new URL(searchUrl("octocat"));
  assert.equal(first.origin + first.pathname, "https://api.github.com/search/issues");
  assert.ok(first.searchParams.get("q").startsWith(`${API_Q} -repo:`), "merged, not in the user's own repositories, practice ones left out");
  assert.equal(first.searchParams.get("per_page"), "100");
  assert.equal(first.searchParams.get("sort"), "created");
  assert.equal(first.searchParams.get("page"), null);
  assert.equal(new URL(searchUrl("octocat", 2)).searchParams.get("page"), "2");
  assert.equal(new URL(searchUrl("octocat", 3)).searchParams.get("q"), first.searchParams.get("q"));
  for (const odd of [0, -1, 1.5, "2", null]) assert.equal(searchUrl("octocat", odd), searchUrl("octocat"), String(odd));
  // Nothing that isn't a username ever reaches a URL.
  for (const bad of ["", "a b", "octo cat&per_page=1", "../x", "a--b", null]) assert.equal(searchUrl(bad), "", String(bad));

  const oldestUrl = new URL(firstUrl("octocat"));
  assert.equal(oldestUrl.searchParams.get("q"), first.searchParams.get("q"), "the same pull requests");
  assert.equal(oldestUrl.searchParams.get("order"), "asc");
  assert.equal(oldestUrl.searchParams.get("per_page"), "30");
  assert.equal(firstUrl("not a name"), "");
});

test("only what the page draws is kept of a pull request, with its kind and GitHub's word for the author", () => {
  const raw = {
    repository_url: "https://api.github.com/repos/a/b", html_url: "https://github.com/a/b/pull/3", number: 3, title: "fix: a crash on start",
    created_at: "2026-01-01T08:00:00Z", closed_at: "2026-01-03T00:00:00Z", pull_request: { merged_at: "2026-01-02T00:00:00Z" },
    author_association: "MEMBER", labels: [{ name: "bug" }], user: { login: "octocat", avatar_url: "https://avatars.githubusercontent.com/u/1" },
    body: "A long description nobody needs in the cache.",
  };
  assert.deepEqual(plain(slimItem(raw)), {
    repository_url: "https://api.github.com/repos/a/b", html_url: "https://github.com/a/b/pull/3", number: 3, title: "fix: a crash on start",
    created_at: "2026-01-01T08:00:00Z", closed_at: "2026-01-02T00:00:00Z", kind: "fixes", role: "member",
  }, "the merge date, the day it was opened, and no body, labels or user");
  assert.equal(slimItem({ ...raw, author_association: "COLLABORATOR" }).role, "collaborator");
  for (const outside of ["CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE", "OWNER", undefined]) {
    assert.equal("role" in slimItem({ ...raw, author_association: outside }), false, String(outside));
  }
  assert.equal("kind" in slimItem({ ...raw, title: "Keep the window open", labels: [] }), false, "no kind is stored for a guess");
  assert.equal(slimItem({ ...raw, title: "x".repeat(500) }).title.length, 300);
  assert.deepEqual(plain(slimItem(null)), { repository_url: "", html_url: "", number: 0, title: "", created_at: null, closed_at: null });
});

test("a view costs one search, and a second only for an account with more than a page", async () => {
  const small = fakeFetch([results(7, 7)]);
  const seven = await loadMerged("octocat", { fetch: small, storage: memoryStorage(), now: NOW, budget: new Map() });
  assert.deepEqual(small.calls, [searchUrl("octocat")]);
  assert.equal(seven.items.length, 7);
  assert.equal(seven.total, 7);
  assert.equal(seven.pages, 1);
  assert.equal(seven.first, null, "the list holds the first merge itself");
  assert.deepEqual(plain(seven.items[0]), {
    repository_url: "https://api.github.com/repos/org6/repo", html_url: "https://github.com/org6/repo/pull/1000",
    number: 1000, title: "PR 1000", created_at: null, closed_at: "2026-06-02T00:00:00Z",
  });

  const big = fakeFetch([results(100, 1352), oldest]);
  const many = await loadMerged("octocat", { fetch: big, storage: memoryStorage(), now: NOW, budget: new Map() });
  assert.deepEqual(big.calls, [searchUrl("octocat"), firstUrl("octocat")], "the newest hundred, then the oldest one for its date");
  assert.equal(many.items.length, 100);
  assert.equal(many.total, 1352, "GitHub's own count, so the page can say how many it doesn't list");
  assert.equal(many.first, "2024-03-05T00:00:00.000Z");
});

test("since when is the first merge, not the merge of the one opened first, and only when the year is certain", async () => {
  const answer = (...pairs) => ({ items: pairs.map(([created, merged], i) => item("a/b", i + 1, merged, { created_at: created })) });
  // The one opened first was merged a month after the next one, in another year.
  assert.equal(firstMerge(answer(["2012-12-20T00:00:00Z", "2013-01-30T00:00:00Z"], ["2012-12-27T00:00:00Z", "2012-12-28T00:00:00Z"], ["2013-05-01T00:00:00Z", "2013-05-02T00:00:00Z"])),
    "2012-12-28T00:00:00.000Z");
  // The ones the answer leaves out were opened after its last one. Here that was in 2019, and the earliest
  // merge in hand is from 2021: one of the others may have been merged in 2019 or 2020.
  assert.equal(firstMerge(answer(["2018-01-01T00:00:00Z", "2022-01-01T00:00:00Z"], ["2019-01-01T00:00:00Z", "2021-01-01T00:00:00Z"])), "");
  // Later in the same year changes nothing about the year.
  assert.equal(firstMerge(answer(["2018-01-01T00:00:00Z", "2018-09-01T00:00:00Z"], ["2018-02-01T00:00:00Z", "2018-10-01T00:00:00Z"])), "2018-09-01T00:00:00.000Z");
  assert.equal(firstMerge({ ...answer(["2018-01-01T00:00:00Z", "2018-09-01T00:00:00Z"]), incomplete_results: true }), "", "GitHub stopped early");
  assert.equal(firstMerge(answer([null, "2018-09-01T00:00:00Z"])), "", "no telling when it was opened");
  for (const nothing of [null, {}, { items: [] }, { items: "nonsense" }]) assert.equal(firstMerge(nothing), "");

  // An answer that leaves the year open is an answer: a reload doesn't spend a request on the same question.
  const storage = memoryStorage();
  const open = { status: 200, body: answer(["2018-01-01T00:00:00Z", "2022-01-01T00:00:00Z"]) };
  const fetch = fakeFetch([results(100, 1352), open]);
  assert.equal((await loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map() })).first, "");
  assert.equal((await loadMerged("octocat", { fetch, storage, now: NOW + 1000, budget: new Map() })).first, "");
  assert.equal(fetch.calls.length, 2);
  // A refusal is not: the next view asks again.
  const later = memoryStorage();
  const refused = fakeFetch([results(100, 1352), rateLimited, oldest]);
  assert.equal((await loadMerged("octocat", { fetch: refused, storage: later, now: NOW, budget: new Map() })).first, null);
  assert.equal((await loadMerged("octocat", { fetch: refused, storage: later, now: NOW + 1000, budget: new Map() })).first, "2024-03-05T00:00:00.000Z");
});

test("a request is given up when nothing arrives for a while, not when the whole answer takes long", async () => {
  assert.deepEqual([QUIET_MS, EXTRA_QUIET_MS, WHOLE_MS, EXTRA_WHOLE_MS], [60000, 5000, 300000, 15000]);
  const timers = handTimers();
  const ctx = { window: { RadarI18n: i18n }, URL, AbortController, TextDecoder, setTimeout: timers.setTimeout, clearTimeout: timers.clearTimeout };
  vm.runInNewContext(historySource, ctx);
  vm.runInNewContext(source, ctx);
  const { patientFetch, loadMerged: load } = ctx.window.RadarContributor;
  const follow = (promise) => {
    const end = { state: "waiting" };
    promise.then((value) => Object.assign(end, { state: "answered", value }), (error) => Object.assign(end, { state: "gave up", error }));
    return end;
  };

  // No answer at all.
  let signal;
  const silent = follow(patientFetch(60000, 300000, (url, options) => { signal = options.signal; return new Promise(() => {}); })("https://api.github.com/x", { headers: { Accept: "x" } }));
  await timers.pass(59999);
  assert.deepEqual([silent.state, signal.aborted], ["waiting", false]);
  await timers.pass(1);
  assert.deepEqual([silent.state, silent.error.name, signal.aborted], ["gave up", "TimeoutError", true]);
  assert.equal(timers.size, 0);

  // A big answer on a slow line: a piece every 50 seconds, four minutes in all. "é" is cut in half on the way.
  const bytes = new TextEncoder().encode('{"title":"caf\u00e9 é"}');
  let line;
  const slowly = () => Promise.resolve(new Response(new ReadableStream({ start(controller) { line = controller; } }), { status: 200, headers: { "x-ratelimit-remaining": "7" } }));
  const slow = follow(patientFetch(60000, 300000, slowly)("https://api.github.com/x"));
  const cut = bytes.length - 3;
  for (const piece of [bytes.slice(0, 4), bytes.slice(4, 9), bytes.slice(9, cut), bytes.slice(cut)]) {
    await timers.pass(50000);
    assert.equal(slow.state, "waiting");
    line.enqueue(piece);
    await settle();
  }
  line.close();
  await settle();
  assert.equal(slow.state, "answered");
  assert.deepEqual([slow.value.ok, slow.value.status, slow.value.headers.get("x-ratelimit-remaining")], [true, 200, "7"]);
  assert.equal((await slow.value.json()).title, "café é");
  assert.equal(timers.size, 0, "no timer is left behind");

  // One that stops halfway.
  const stuck = follow(patientFetch(60000, 300000, slowly)("https://api.github.com/x"));
  await settle();
  line.enqueue(bytes.slice(0, 9));
  await timers.pass(60000);
  assert.deepEqual([stuck.state, stuck.error.gaveUp], ["gave up", "slow"]);

  // One that keeps coming and never ends: a byte every 50 seconds is no silence, but five minutes are enough.
  const dripping = (url, options) => { signal = options.signal; return slowly(); };
  const endless = follow(patientFetch(60000, 300000, dripping)("https://api.github.com/x"));
  for (let at = 50000; at < 300000; at += 50000) {
    await timers.pass(50000);
    line.enqueue(new Uint8Array([32]));
    await settle();
  }
  await timers.pass(49999);
  assert.deepEqual([endless.state, signal.aborted], ["waiting", false]);
  await timers.pass(1);
  assert.deepEqual([endless.state, endless.error.gaveUp, signal.aborted], ["gave up", "long", true]);

  // The lookup calls the one "slow" and the other "long", and a broken connection still "offline".
  const late = follow(load("octocat", { fetch: patientFetch(600000, 300000, () => new Promise(() => {})), budget: new Map() }));
  await timers.pass(300000);
  assert.equal(late.error.info.kind, "long");
  const lookup = follow(load("octocat", { fetch: patientFetch(60000, 300000, () => new Promise(() => {})), budget: new Map() }));
  await timers.pass(60000);
  assert.equal(lookup.error.info.kind, "slow");
  const broken = follow(load("octocat", { fetch: patientFetch(60000, 300000, () => Promise.reject(new TypeError("Failed to fetch"))), budget: new Map() }));
  await settle();
  assert.equal(broken.error.info.kind, "offline");
});

test("the name is spelled the way GitHub spells it", async () => {
  const answer = results(2, 2);
  answer.body.items[0].user = { login: "OctoCat" };
  const found = await loadMerged("octocat", { fetch: fakeFetch([answer]), now: NOW, budget: new Map() });
  assert.equal(found.login, "OctoCat");
  // Someone else's name in the answer is not ours, and no pull requests means the typed name stays.
  const other = results(2, 2);
  other.body.items[0].user = { login: "hubot" };
  assert.equal((await loadMerged("octocat", { fetch: fakeFetch([other]), now: NOW, budget: new Map() })).login, "octocat");
  const none = fakeFetch([{ status: 200, body: { total_count: 0, items: [] } }]);
  assert.equal((await loadMerged("Kubernetes", { fetch: none, now: NOW, budget: new Map() })).login, "Kubernetes");
});

test("older pages come one search at a time, and one page load never spends more than three on a username", async () => {
  assert.equal(MAX_REQUESTS, 3);
  assert.equal(MAX_PAGES, 3);
  const storage = memoryStorage();
  const budget = new Map();
  const fetch = fakeFetch([results(100, 1352, 1000), oldest, results(100, 1352, 900)]);
  await loadMerged("octocat", { fetch, storage, now: NOW, budget });
  const two = await loadMerged("octocat", { fetch, storage, now: NOW + 1000, budget, pages: 2 });
  assert.deepEqual(fetch.calls, [searchUrl("octocat"), firstUrl("octocat"), searchUrl("octocat", 2)]);
  assert.equal(two.items.length, 200);
  assert.equal(two.pages, 2);
  // A fourth search for the same username in the same page load is never sent.
  const blocked = await loadMerged("OctoCat", { fetch, storage, now: NOW + 2000, budget, pages: 3 });
  assert.equal(fetch.calls.length, 3);
  assert.equal(blocked.items.length, 200);
  assert.equal(blocked.stopped.kind, "budget");
  await assert.rejects(loadMerged("octocat", { fetch, storage: memoryStorage(), now: NOW, budget }), (error) => error.info.kind === "budget");
  assert.equal(fetch.calls.length, 3);

  // After a reload the two pages come from the tab's cache, and the third is one more search. There is no fourth.
  const reload = fakeFetch([results(100, 1352, 800)]);
  const three = await loadMerged("octocat", { fetch: reload, storage, now: NOW + 3000, budget: new Map(), pages: 9 });
  assert.deepEqual(reload.calls, [searchUrl("octocat", 3)]);
  assert.equal(three.items.length, 300);
  assert.equal(three.pages, 3);
  assert.equal(three.total, 1352);
});

test("a repeated pull request counts once, and a short page ends the list", async () => {
  const again = results(100, 150, 1000);
  const rest = results(50, 150, 902);
  const fetch = fakeFetch([again, { status: 200, body: { total_count: 0, items: [] } }, rest]);
  const storage = memoryStorage();
  const one = await loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map() });
  assert.equal(one.first, "", "GitHub gave no oldest one, so the summary goes without a year");
  const all = await loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map(), pages: 2 });
  // Numbers 901 and 902 were on both pages: a pull request opened between the two requests moved them along.
  assert.equal(all.items.length, 148);
  assert.equal(all.total, 148, "a short page is the last one, whatever the count said");
  assert.equal(new Set(all.items.map((pr) => pr.number)).size, 148);
});

test("the answer is kept for 30 minutes under radar-contributor:<login>, whatever the case", async () => {
  const storage = memoryStorage();
  const fetch = fakeFetch([results(3, 3), results(4, 4)]);
  await loadMerged("OctoCat", { fetch, storage, now: NOW, budget: new Map() });
  assert.deepEqual([...storage.map.keys()], [`${CACHE_PREFIX}octocat`]);
  assert.equal(CACHE_PREFIX, "radar-contributor:");
  assert.equal(CACHE_MS, 30 * 60 * 1000);
  const again = await loadMerged("octocat", { fetch, storage, now: NOW + CACHE_MS - 1, budget: new Map() });
  assert.equal(fetch.calls.length, 1, "a reload asks GitHub nothing");
  assert.equal(again.items.length, 3);
  assert.equal(again.at, NOW);
  const later = await loadMerged("octocat", { fetch, storage, now: NOW + CACHE_MS, budget: new Map() });
  assert.equal(fetch.calls.length, 2, "after half an hour it asks again");
  assert.equal(later.items.length, 4);
  // A cache from the future, or one that isn't ours, is not an answer.
  storage.setItem(`${CACHE_PREFIX}octocat`, JSON.stringify({ at: NOW + 10 * CACHE_MS, items: [], pages: 1 }));
  storage.setItem(`${CACHE_PREFIX}hubot`, "{broken");
  const fresh = fakeFetch([results(1, 1), results(2, 2)]);
  assert.equal((await loadMerged("octocat", { fetch: fresh, storage, now: NOW, budget: new Map() })).items.length, 1);
  assert.equal((await loadMerged("hubot", { fetch: fresh, storage, now: NOW, budget: new Map() })).items.length, 2);
  // No storage at all (private mode) still answers.
  assert.equal((await loadMerged("octocat", { fetch: fakeFetch([results(5, 5)]), now: NOW, budget: new Map() })).items.length, 5);
});

test("no merged pull requests is an answer, and it is kept too", async () => {
  const storage = memoryStorage();
  const fetch = fakeFetch([{ status: 200, body: { total_count: 0, incomplete_results: false, items: [] } }]);
  const none = await loadMerged("kubernetes", { fetch, storage, now: NOW, budget: new Map() });
  assert.deepEqual(plain(none), { at: NOW, login: "kubernetes", total: 0, items: [], pages: 1, first: null, incomplete: false });
  await loadMerged("kubernetes", { fetch, storage, now: NOW + 1000, budget: new Map() });
  assert.equal(fetch.calls.length, 1);
});

test("each failure says what happened, and nothing that failed is kept", async () => {
  const cases = [
    [{ status: 422, body: { message: "Validation Failed" } }, { kind: "missing" }],
    [rateLimited, { kind: "rate", reset: NOW + 42000 }],
    [{ status: 429, headers: { "retry-after": "30" }, body: {} }, { kind: "rate", reset: NOW + 30000 }],
    [{ status: 403, headers: { "retry-after": "60", "x-ratelimit-reset": String(NOW / 1000 + 5) }, body: {} }, { kind: "rate", reset: NOW + 60000 }],
    [new TypeError("Failed to fetch"), { kind: "offline" }],
    [{ status: 500, body: {} }, { kind: "failed", status: 500 }],
    [{ status: 403, body: { message: "Forbidden" } }, { kind: "failed", status: 403 }],
  ];
  for (const [answer, info] of cases) {
    const storage = memoryStorage();
    const fetch = fakeFetch([answer, results(2, 2)]);
    await assert.rejects(loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map() }), (error) => {
      assert.deepEqual(plain(error.info), info);
      return true;
    });
    assert.equal(fetch.calls.length, 1, "one request, not a retry loop");
    assert.equal(storage.map.size, 0);
    const retry = await loadMerged("octocat", { fetch, storage, now: NOW + 1000, budget: new Map() });
    assert.equal(retry.items.length, 2, "the next page load asks again");
  }
  // A body that isn't JSON (a proxy's error page) is a failure as well.
  const broken = async () => ({ ok: true, status: 200, headers: { get: () => null }, json: async () => { throw new SyntaxError("Unexpected token <"); } });
  await assert.rejects(loadMerged("octocat", { fetch: broken, now: NOW, budget: new Map() }), (error) => error.info.kind === "failed");
  // Something that isn't a username never reaches GitHub.
  const unused = fakeFetch([]);
  for (const bad of ["", "a b", "dependabot[bot]", "-a", null]) {
    await assert.rejects(loadMerged(bad, { fetch: unused, now: NOW, budget: new Map() }), (error) => error.info.kind === "invalid");
  }
  await assert.rejects(loadMerged("Ghost", { fetch: unused, now: NOW, budget: new Map() }), (error) => error.info.kind === "bot");
  assert.equal(unused.calls.length, 0);
});

test("a page whose history.js didn't load says that, and doesn't blame GitHub", async () => {
  const alone = { window: { RadarI18n: i18n }, URL };
  vm.runInNewContext(source, alone);
  const unused = fakeFetch([]);
  await assert.rejects(alone.window.RadarContributor.loadMerged("octocat", { fetch: unused, now: NOW, budget: new Map() }),
    (error) => error.info.kind === "notLoaded");
  assert.equal(unused.calls.length, 0);
});

test("an account GitHub calls a bot is refused, however its name is written", async () => {
  const storage = memoryStorage();
  const answer = results(3, 3);
  for (const pull of answer.body.items) pull.user = { login: "octo-helper", type: "Bot" };
  await assert.rejects(loadMerged("octo-helper", { fetch: fakeFetch([answer]), storage, now: NOW, budget: new Map() }),
    (error) => error.info.kind === "bot");
  assert.equal(storage.map.size, 0);
});

test("what kind of account it is comes from one request, is kept with the empty answer, and a refusal leaves it unsaid", async () => {
  const empty = { status: 200, body: { total_count: 0, incomplete_results: false, items: [] } };
  for (const type of ["Organization", "User", "Bot"]) {
    const storage = memoryStorage();
    const fetch = fakeFetch([empty, { status: 200, body: { login: "kubernetes", type } }]);
    await loadMerged("kubernetes", { fetch, storage, now: NOW, budget: new Map() });
    assert.equal(await accountType("kubernetes", { fetch, storage, now: NOW }), type);
    assert.equal(fetch.calls[1], "https://api.github.com/users/kubernetes");
    assert.equal(await accountType("Kubernetes", { fetch, storage, now: NOW + 1000 }), type);
    assert.equal(fetch.calls.length, 2, "asked once");
    const kept = await loadMerged("kubernetes", { fetch, storage, now: NOW + 1000, budget: new Map() });
    assert.deepEqual([kept.total, kept.type], [0, type]);
  }
  for (const refusal of [rateLimited, { status: 404, body: {} }, { status: 500, body: {} }, new TypeError("Failed to fetch"),
    { status: 200, body: {} }, { status: 200, body: { type: "<b>Organization</b>" } }]) {
    assert.equal(await accountType("kubernetes", { fetch: fakeFetch([refusal]), storage: memoryStorage(), now: NOW }), "");
  }
  const unused = fakeFetch([]);
  assert.equal(await accountType("a/b", { fetch: unused, now: NOW }), "");
  assert.equal(unused.calls.length, 0);
});

test("an older page that fails leaves the list as it was, and says why", async () => {
  const storage = memoryStorage();
  const fetch = fakeFetch([results(100, 250, 1000), oldest, rateLimited]);
  await loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map() });
  const partial = await loadMerged("octocat", { fetch, storage, now: NOW + 1000, budget: new Map(), pages: 2 });
  assert.equal(partial.items.length, 100);
  assert.equal(partial.pages, 1);
  assert.deepEqual(plain(partial.stopped), { kind: "rate", reset: NOW + 42000 });
  assert.equal(JSON.parse(storage.getItem(`${CACHE_PREFIX}octocat`)).items.length, 100, "the first page is still there for a reload");
  assert.match(noteText(partial, "octocat", NOW + 1000), /^GitHub lets a browser search only a few times a minute without signing in, and that limit is used up\. Try again after \d/);
});

test("a practice repository that slips through is left out of the list and of the count", async () => {
  const answer = results(3, 3);
  answer.body.items.push(item("firstcontributions/first-contributions", 9, "2026-01-01T00:00:00Z"));
  answer.body.total_count = 4;
  const found = await loadMerged("octocat", { fetch: fakeFetch([answer]), now: NOW, budget: new Map() });
  assert.equal(found.items.length, 3);
  assert.equal(found.total, 3);
});

test("an answer GitHub cut short is shown with a note and asked again next time", async () => {
  const storage = memoryStorage();
  const fetch = fakeFetch([results(3, 3, 1000, { incomplete_results: true }), results(4, 4)]);
  const short = await loadMerged("octocat", { fetch, storage, now: NOW, budget: new Map() });
  assert.equal(short.incomplete, true);
  assert.equal(noteText(short, "octocat"), "GitHub's search stopped early, so some pull requests may be missing. Try again in a minute.");
  assert.equal(storage.map.size, 0);
  assert.equal((await loadMerged("octocat", { fetch, storage, now: NOW + 1000, budget: new Map() })).items.length, 4);
  assert.equal(noteText({ items: [], incomplete: false }, "octocat"), "");
});

// ---- Projects ----------------------------------------------------------------------------------

test("groups merged PRs by repository, most PRs first, then latest close", () => {
  const items = [
    item("small/one", 1, "2026-12-01T00:00:00Z"),
    item("big/project", 10, "2025-03-01T00:00:00Z"),
    item("Big/Project", 11, "2026-10-15T00:00:00Z", { html_url: "https://github.com/Big/Project/pull/11" }),
    item("big/project", 12, "2025-07-04T00:00:00Z"),
    item("tie/older", 2, "2026-02-01T00:00:00Z"),
    item("tie/newer", 3, "2026-11-30T00:00:00Z"),
  ];
  const groups = plain(groupByRepo(items));
  assert.deepEqual(groups.map((group) => [group.repo, group.count]),
    [["big/project", 3], ["small/one", 1], ["tie/newer", 1], ["tie/older", 1]],
    "same repository in another case counts once; ties go to the latest close");
  assert.equal(groups[0].first, "2025-03-01T00:00:00Z");
  assert.equal(groups[0].last, "2026-10-15T00:00:00Z");
  assert.deepEqual(groups[0].prs.map((pr) => pr.number), [11, 12, 10], "newest PR first");
  assert.deepEqual(groups[0].prs[0], {
    number: 11, title: "PR 11", url: "https://github.com/Big/Project/pull/11", merged: "2026-10-15T00:00:00Z",
  });
});

test("grouping returns one project for a single PR and nothing for empty or malformed input", () => {
  assert.deepEqual(plain(groupByRepo([])), []);
  assert.deepEqual(plain(groupByRepo(undefined)), []);
  assert.deepEqual(plain(groupByRepo([
    null,
    { repository_url: "https://api.github.com/users/octocat", closed_at: "2026-01-01T00:00:00Z" },
    { repository_url: "https://api.github.com/repos/only/one", closed_at: null },
  ])), []);
  assert.deepEqual(plain(groupByRepo([item("only/one", 7, "2026-01-02T03:04:05Z")])), [{
    repo: "only/one", count: 1, first: "2026-01-02T03:04:05Z", last: "2026-01-02T03:04:05Z", role: "", back: false,
    prs: [{ number: 7, title: "PR 7", url: "https://github.com/only/one/pull/7", merged: "2026-01-02T03:04:05Z" }],
  }]);
});

test("a person came back to a project when a pull request was opened after an earlier one had been merged", () => {
  const opened = (created_at) => ({ created_at });
  const groups = groupByRepo([
    item("a/back", 1, "2026-03-10T00:00:00Z", opened("2026-03-01T10:00:00Z")),
    item("a/back", 2, "2026-03-20T00:00:00Z", opened("2026-03-11T09:00:00Z")),
    // Opened on two days, but both before anything was merged: that is one visit.
    item("b/one-visit", 3, "2026-04-20T00:00:00Z", opened("2026-04-01T08:00:00Z")),
    item("b/one-visit", 4, "2026-04-21T00:00:00Z", opened("2026-04-05T08:00:00Z")),
    // Merged within the hour, and the next one opened the same day.
    item("c/same-day", 5, "2026-05-01T09:00:00Z", opened("2026-05-01T08:00:00Z")),
    item("c/same-day", 6, "2026-05-02T00:00:00Z", opened("2026-05-01T15:00:00Z")),
    // The one opened later was merged first, and the other had been open all along.
    item("d/crossed", 7, "2026-06-30T00:00:00Z", opened("2026-06-01T00:00:00Z")),
    item("d/crossed", 8, "2026-06-20T00:00:00Z", opened("2026-06-10T00:00:00Z")),
    item("e/once", 9, "2026-05-01T00:00:00Z", opened("2026-04-20T00:00:00Z")),
    // Without the time it was opened there is no telling.
    item("f/undated", 10, "2026-05-01T00:00:00Z"),
    item("f/undated", 11, "2026-06-01T00:00:00Z"),
  ]);
  assert.deepEqual(Object.fromEntries(groups.map((group) => [group.repo, group.back])),
    { "a/back": true, "b/one-visit": false, "c/same-day": true, "d/crossed": false, "e/once": false, "f/undated": false });
});

test("a project carries the tie GitHub shows publicly: member before collaborator, and nothing when it shows none", () => {
  const groups = groupByRepo([
    item("org/team", 1, "2026-01-01T00:00:00Z", { role: "collaborator" }),
    item("org/team", 2, "2026-01-02T00:00:00Z", { role: "member" }),
    item("org/team", 3, "2026-01-03T00:00:00Z"),
    item("x/given", 4, "2026-01-01T00:00:00Z", { role: "collaborator" }),
    item("y/none", 5, "2026-01-01T00:00:00Z"),
    item("z/odd", 6, "2026-01-01T00:00:00Z", { role: "owner" }),
  ]);
  assert.deepEqual(Object.fromEntries(groups.map((group) => [group.repo, group.role])),
    { "org/team": "member", "x/given": "collaborator", "y/none": "", "z/odd": "" });
});

test("radarRepos and onRadar match a listed project regardless of case and return Radar's spelling", () => {
  const listing = radarRepos({ repositories: { "Big/Project": {}, "small/one": {} } });
  assert.equal(onRadar("big/project", listing), "Big/Project");
  assert.equal(onRadar("BIG/PROJECT", listing), "Big/Project");
  assert.equal(onRadar("small/one", listing), "small/one");
  assert.equal(onRadar("not/listed", listing), "");
  for (const bad of ["", "no-slash", null, undefined, 42]) assert.equal(onRadar(bad, listing), "", String(bad));
  assert.equal(onRadar("big/project", null), "");
  assert.equal(onRadar("big/project", new Set(["big/project"])), "", "a plain Set is not a listing");

  // Fixtures with only issues still count; duplicates collapse and malformed names are ignored.
  const fromIssues = radarRepos({
    issues: [{ repo: "x/one" }, { repo: "x/one" }, { repo: "y/two" }, { repo: "broken" }, null],
  });
  assert.deepEqual(plain([...fromIssues.keys()]), ["x/one", "y/two"]);
  assert.equal(fromIssues.get("x/one"), "x/one");
  for (const empty of [null, undefined, "text", [], { repositories: [] }, { repos: [] }]) assert.equal(radarRepos(empty).size, 0);
});

test("the chips come from data/listed.json, the names only, not the whole issue list", () => {
  const listing = radarRepos({ generated_at: "2026-12-31T00:00:00Z", repos: ["Big/Project", "small/one", "broken", 7, null] });
  assert.deepEqual(plain([...listing.values()]), ["Big/Project", "small/one"]);
  assert.equal(onRadar("big/project", listing), "Big/Project");
  // "repos" wins over the other shapes when a file has both.
  assert.deepEqual(plain([...radarRepos({ repos: ["a/b"], repositories: { "c/d": {} } }).values()]), ["a/b"]);
  assert.match(source, /fetch\("\.\.\/data\/listed\.json"/);
  assert.doesNotMatch(source, /fetch\("\.\.\/data\/issues\.json"/);
});

test("an On Radar chip goes to the project's page when Radar has one, else to its issues on Radar", () => {
  const listing = radarRepos({ repos: ["Big/Project", "small/one", "dot/.github"] });
  const pages = radarPages({ pages: ["big/project", "dot/~.github", "Bad/Case", "../evil", "a/b/c", 7, null] });
  assert.deepEqual([...pages].sort(), ["big/project", "dot/~.github"], "only folders the render can have written");
  assert.equal(radarHref("BIG/project", listing, pages), "../p/big/project/");
  assert.equal(radarHref("dot/.github", listing, pages), "../p/dot/~.github/", "a ~ before a name that starts with a dot");
  // Listed, but without a free beginner issue today: no page of its own, so the chip filters the issue list.
  assert.equal(radarHref("small/one", listing, pages), "../issues/?repo=small%2Fone");
  // The data file not in yet, or an older one without "pages": the issue list always exists.
  assert.equal(radarHref("big/project", listing), "../issues/?repo=Big%2FProject");
  assert.equal(radarHref("big/project", listing, radarPages({})), "../issues/?repo=Big%2FProject");
  assert.equal(radarHref("not/listed", listing, pages), "");
  for (const empty of [null, undefined, "text", [], { pages: "big/project" }]) assert.equal(radarPages(empty).size, 0);
});

test("summary and date range use long month names", () => {
  const items = [
    item("a/four", 1, "2025-03-12T00:00:00Z"), item("a/four", 2, "2025-04-01T00:00:00Z"),
    item("a/four", 3, "2026-01-01T00:00:00Z"), item("a/four", 4, "2026-02-01T00:00:00Z"),
    item("b/three", 5, "2025-05-01T00:00:00Z"), item("b/three", 6, "2025-06-01T00:00:00Z"),
    item("b/three", 7, "2026-03-01T00:00:00Z"),
    item("c/two", 8, "2025-07-01T00:00:00Z"), item("c/two", 9, "2026-04-01T00:00:00Z"),
    item("d/two", 10, "2025-08-01T00:00:00Z"), item("d/two", 11, "2026-05-01T00:00:00Z"),
    item("e/one", 12, "2026-06-01T00:00:00Z"),
  ];
  assert.equal(summaryText(items), "12 merged PRs in 5 projects since March 2025");
  assert.equal(summaryText([item("only/one", 7, "2026-01-02T00:00:00Z")]),
    "1 merged PR in 1 project since January 2026");
  assert.equal(summaryText([]), "");
  assert.equal(formatRange("2025-03-10T00:00:00Z", "2025-03-30T00:00:00Z"), "March 2025");
  assert.equal(formatRange("2025-03-10T00:00:00Z", "2026-11-01T00:00:00Z"), "March 2025 – November 2026");
});

test("the summary leads with GitHub's count when the list doesn't hold them all", () => {
  const items = Array.from({ length: 100 }, (_, i) => item(`org${i % 45}/repo`, i + 1, "2026-12-01T00:00:00Z"));
  assert.equal(summaryText(items, 1352, "2024-03-05T00:00:00Z"),
    "1,352 merged PRs outside their own GitHub account since 2024. The latest 100 are in 45 projects.");
  assert.equal(summaryText(items, 154), "154 merged PRs outside their own GitHub account. The latest 100 are in 45 projects.",
    "no year when the first one isn't known: the oldest of the latest hundred isn't the first merge");
  // The same for the person the page is about.
  assert.equal(summaryText(items, 1352, "2024-03-05T00:00:00Z", { own: true }),
    "1,352 merged PRs outside your own GitHub account since 2024. The latest 100 are in 45 projects.");
  assert.equal(summaryText(items, 154, "", { own: true }), "154 merged PRs outside your own GitHub account. The latest 100 are in 45 projects.");
  assert.equal(summaryText(items, 100, null, { own: true }), summaryText(items, 100));
  assert.equal(summaryText(items, 100), "100 merged PRs in 45 projects since December 2026", "all of them: the month of the first");
  assert.equal(summaryText(items, 3), "100 merged PRs in 45 projects since December 2026", "a count below the list is ignored");
});

test("cvMarkdown handles zero projects", () => {
  assert.equal(
    cvMarkdown("SUP-18", []),
    "# Open source contributions"
  );
});

test("cvMarkdown handles one project", () => {
  assert.equal(
    cvMarkdown("SUP-18", [
      { repo: "owner/project", count: 1 },
    ]),
    "# Open source contributions\n\n- [owner/project](https://github.com/owner/project): 1 merged PR."
  );
});

test("cvMarkdown handles multiple projects and escapes brackets", () => {
  assert.equal(
    cvMarkdown("SUP-18", [
      { repo: "owner/project-one", count: 3 },
      { repo: "owner/project-two", count: 5 },
      { repo: "owner/project[three]", count: 2 },
    ]),
    "# Open source contributions\n\n- [owner/project-one](https://github.com/owner/project-one): 3 merged PRs.\n- [owner/project-two](https://github.com/owner/project-two): 5 merged PRs.\n- [owner/project\\[three\\]](https://github.com/owner/project[three]): 2 merged PRs."
  );
});

test("cvMarkdown says so when it only has the latest pull requests", () => {
  const projects = [{ repo: "owner/project", count: 1000 }];
  assert.equal(
    cvMarkdown("octocat", projects, { shown: 1000, total: 3214 }),
    "# Open source contributions\n\nThe latest 1,000 of 3,214 merged PRs by octocat, by project:\n\n- [owner/project](https://github.com/owner/project): 1,000 merged PRs."
  );
  assert.equal(cvMarkdown("octocat", projects, { shown: 1000, total: 1000 }), cvMarkdown("octocat", projects), "all of them: nothing to add");
});

test("projects sort by stars, by pull requests or by the latest merge, and ties never flicker", () => {
  const projects = [
    { repo: "a/few-stars", count: 5, last: "2026-01-01T00:00:00Z", stars: 10 },
    { repo: "b/many-stars", count: 1, last: "2026-02-01T00:00:00Z", stars: 9000 },
    { repo: "c/unknown", count: 7, last: "2026-03-01T00:00:00Z", stars: null },
    { repo: "d/tie", count: 1, last: "2026-04-01T00:00:00Z", stars: 9000 },
    { repo: "e/none", count: 2, last: "2026-03-15T00:00:00Z", stars: 0 },
  ];
  const names = (mode) => sortProjects(projects, mode).map((project) => project.repo.slice(0, 1)).join("");
  assert.equal(names("stars"), "dbaec", "most stars first; a project GitHub gave no count for comes after one with none");
  assert.equal(names("prs"), "caedb");
  assert.equal(names("latest"), "decba");
  assert.equal(names("nonsense"), names("prs"));
  assert.equal(projects[0].repo, "a/few-stars", "the list it was given is left as it was");
});

// ---- By month, kinds of work, facts --------------------------------------------------------------

const opened = (date, overrides = {}) => item("a/b", Number(date.replace(/-/g, "")), `${date}T12:00:00Z`, { created_at: `${date}T09:00:00Z`, ...overrides });

test("by month counts the last twelve months by the month each pull request was opened", () => {
  const months = monthsOf([
    opened("2026-03-05"), opened("2026-03-20"), opened("2026-12-31"), opened("2027-01-01"),
    opened("2026-01-31"), // thirteen months back: not in the chart
    // Opened in September, merged in November: it counts in September.
    item("a/b", 1, "2026-11-02T00:00:00Z", { created_at: "2026-09-30T23:00:00Z" }),
  ], { now: NOW });
  assert.equal(months.rows.length, 12);
  assert.deepEqual(plain(months.rows.map((row) => row.key)), [
    "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01",
  ]);
  assert.deepEqual(plain(months.rows.filter((row) => row.count).map((row) => [row.key, row.count])),
    [["2026-03", 2], ["2026-09", 1], ["2026-12", 1], ["2027-01", 1]]);
  assert.deepEqual(plain(months.rows[1]), { key: "2026-03", count: 2, long: "March 2026", short: "Mar", narrow: "M" });
  assert.equal(months.max, 2);
  assert.equal(months.partial, false);
  assert.equal(months.range, "February 2026 – January 2027");
});

test("with only the latest pull requests in hand, by month shows the months they cover in full", () => {
  // The oldest one in the list was opened in October: October may have more that the list doesn't hold.
  const latest = [opened("2026-10-15"), opened("2026-11-03"), opened("2026-11-20"), opened("2026-12-09")];
  const months = monthsOf(latest, { now: NOW, complete: false });
  assert.deepEqual(plain(months.rows.map((row) => [row.key, row.count])), [["2026-11", 2], ["2026-12", 1], ["2027-01", 0]]);
  assert.equal(months.partial, true);
  assert.equal(months.range, "November 2026 – January 2027");
  // The same list, when it is all there is, shows the whole year.
  assert.equal(monthsOf(latest, { now: NOW }).rows.length, 12);
  // A hundred pull requests all opened last month cover no month in full.
  assert.equal(monthsOf([opened("2026-12-01"), opened("2026-12-20")], { now: NOW, complete: false }), null);
  assert.equal(monthsOf([opened("2026-11-30"), opened("2026-12-20")], { now: NOW, complete: false }), null, "one full month is not a chart");
});

test("by month is left out when it would be one bar or none", () => {
  assert.equal(monthsOf([opened("2026-12-01"), opened("2026-12-20")], { now: NOW }), null, "one month says nothing the summary doesn't");
  assert.equal(monthsOf([opened("2025-06-01"), opened("2025-07-01")], { now: NOW }), null, "nothing in the last twelve months");
  assert.equal(monthsOf([], { now: NOW }), null);
  assert.equal(monthsOf(undefined, { now: NOW }), null);
  assert.equal(monthsOf([{ repository_url: "x", closed_at: null }], { now: NOW }), null);
  assert.notEqual(monthsOf([opened("2026-11-30"), opened("2026-12-01")], { now: NOW }), null);
});

test("kinds of work counts what the pull requests say, most first, and the rest as other", () => {
  const kinds = (list) => plain(kindsOf(list.map((kind) => (kind ? { kind } : {}))));
  assert.deepEqual(kinds(["fixes", "fixes", "docs", "", "unknown"]), [
    { id: "fixes", count: 2, share: 1 }, { id: "docs", count: 1, share: 0.5 }, { id: "other", count: 2, share: 1 },
  ]);
  // The bars are measured against the longest one, which may be "other".
  assert.deepEqual(kinds(["tests", "", "", "", ""]), [{ id: "tests", count: 1, share: 0.25 }, { id: "other", count: 4, share: 1 }]);
  assert.deepEqual(kinds(["tests", "docs", "translation"]).map((row) => row.id), ["translation", "docs", "tests"], "ties keep one order");
  assert.deepEqual(kinds(["features", "features"]), [{ id: "features", count: 2, share: 1 }], "no other when every one says");
  assert.deepEqual(kinds(["", "", ""]), [], "nothing to show when none of them says");
  assert.deepEqual(plain(kindsOf(null)), []);
});

test("the facts are counts and dates, each left out when there is nothing to say", () => {
  const project = (repo, last, extra) => ({ repo, count: 1, first: "2026-01-01T00:00:00Z", last, back: false, stars: null, language: "", ...extra });
  const facts = factsOf([
    project("a/a", "2026-03-01T00:00:00Z", { back: true, stars: 12000, language: "Python" }),
    project("b/b", "2026-06-02T00:00:00Z", { stars: 1000, language: "Go" }),
    project("c/c", "2026-05-01T00:00:00Z", { back: true, stars: 0 }),
    project("d/d", "2026-04-01T00:00:00Z", { stars: 1001, language: "Python" }),
    project("e/e", "2026-04-01T00:00:00Z", { stars: 3, language: "Rust" }),
    project("f/f", "2026-04-01T00:00:00Z", { stars: 3, language: "C" }),
  ]);
  assert.deepEqual(plain(facts), [
    { id: "back", value: "2" },
    { id: "stars", value: "2" },
    { id: "languages", value: "Python, C, and Go", label: "contributor.factLanguages" },
    { id: "latest", value: "Jun 2, 2026", time: "2026-06-02T00:00:00Z" },
  ], "over 1,000 stars means more than 1,000; the three languages of the most projects");
  assert.deepEqual(plain(factsOf([project("a/a", "2026-03-01T00:00:00Z")])), [{ id: "latest", value: "Mar 1, 2026", time: "2026-03-01T00:00:00Z" }]);
  // One project GitHub gave no facts for: a count of the others could be too low, so there is none.
  const some = factsOf([project("a/a", "2026-03-01T00:00:00Z", { back: true, stars: 12000, language: "Python" }), project("b/b", "2026-06-02T00:00:00Z")]);
  assert.deepEqual(plain(some.map((fact) => fact.id)), ["back", "latest"]);
  assert.deepEqual(plain(factsOf([])), []);
  for (const fact of facts) assert.doesNotMatch(`${fact.id} ${fact.value}`, /score|rank|streak|level|%/i);
});

test("languages with as many projects are ordered by pull requests, and the label says one where there is one", () => {
  const project = (repo, count, language) => ({ repo, count, first: "2026-01-01T00:00:00Z", last: "2026-01-02T00:00:00Z", back: false, stars: 5, language });
  const languages = (...projects) => {
    const { value, label } = factsOf(projects).find((fact) => fact.id === "languages");
    return [i18n.t(label), value];
  };
  assert.deepEqual(languages(project("a/a", 1, "Ada"), project("b/b", 9, "Zig"), project("c/c", 4, "Go"), project("d/d", 2, "C")),
    ["Main languages of these projects", "Zig, Go, and C"], "one project each: the alphabet decides only between equals");
  assert.deepEqual(languages(project("a/a", 1, "Go"), project("b/b", 1, "Go"), project("c/c", 50, "Rust")),
    ["Main languages of these projects", "Go and Rust"], "projects come first");
  assert.deepEqual(languages(project("a/a", 2, "Go"), project("b/b", 2, "C")), ["Main languages of these projects", "C and Go"]);
  assert.deepEqual(languages(project("a/a", 2, "Go"), project("b/b", 2, "Go")), ["Main language of these projects", "Go"]);
  assert.deepEqual(languages(project("a/a", 2, "Go"), project("b/b", 2, "")), ["Main language of these projects", "Go"]);
  assert.deepEqual(languages(project("a/a", 2, "Go")), ["Main language of this project", "Go"]);
});

// ---- Everything the page says about one answer ---------------------------------------------------

const small = {
  at: NOW, login: "OctoCat", total: 3, pages: 1, first: null, incomplete: false,
  items: [
    item("Big/Project", 11, "2026-10-15T00:00:00Z", { created_at: "2026-10-10T00:00:00Z", title: "fix: a crash on start", kind: "fixes", role: "member" }),
    item("big/project", 10, "2026-03-01T00:00:00Z", { created_at: "2026-02-20T00:00:00Z", title: "docs: explain the cache", kind: "docs" }),
    item("small/one", 1, "2026-12-01T00:00:00Z", { created_at: "2026-11-30T00:00:00Z", title: "Keep the window open" }),
  ],
};
const smallFacts = {
  "big/project": { name: "Big/Project", stars: 5200, language: "Rust", description: "A big project" },
  "small/one": { name: "small/one", stars: 0, language: null, description: "" },
};
const { "big/project": bigFacts } = smallFacts;
const smallListing = () => ({ listing: radarRepos({ repos: ["Big/Project"] }), pages: radarPages({ pages: ["big/project"] }) });

test("the page's model holds the summary, facts, projects, months and kinds for a small account", () => {
  const model = plain(cvModel(small, { facts: smallFacts, ...smallListing(), now: NOW }));
  assert.equal(model.login, "OctoCat");
  assert.deepEqual([model.shown, model.total, model.complete], [3, 3, true]);
  assert.equal(model.summary, "3 merged PRs in 2 projects since March 2026");
  assert.equal(model.scope, "");
  assert.deepEqual(model.sorts, ["stars", "prs", "latest"]);
  assert.equal(model.sort, "stars");
  assert.deepEqual(model.projects[0], {
    repo: "Big/Project", count: 2, first: "2026-03-01T00:00:00Z", last: "2026-10-15T00:00:00Z", role: "member", back: true,
    url: "https://github.com/Big/Project",
    pullsUrl: "https://github.com/Big/Project/pulls?q=is%3Apr+is%3Amerged+author%3AOctoCat",
    countText: "2 merged PRs", range: "March 2026 – October 2026", radar: "../p/big/project/",
    stars: 5200, starsText: "5,200 stars", language: "Rust", about: "A big project",
    prs: [
      { number: 11, title: "fix: a crash on start", url: "https://github.com/Big/Project/pull/11", merged: "2026-10-15T00:00:00Z", date: "Oct 15, 2026" },
      { number: 10, title: "docs: explain the cache", url: "https://github.com/big/project/pull/10", merged: "2026-03-01T00:00:00Z", date: "Mar 1, 2026" },
    ],
  });
  assert.deepEqual(model.facts.map((fact) => [fact.id, fact.value]),
    [["back", "1"], ["stars", "1"], ["languages", "Rust"], ["latest", "Dec 1, 2026"]]);
  assert.equal(model.partial, false);
  assert.equal(model.ownSummary, model.summary, "all of them are on the page: nothing to say about whose projects");
  // A project GitHub's repository search said nothing about is drawn without those facts, and the page
  // doesn't count stars or languages then.
  const some = plain(cvModel(small, { facts: { "big/project": bigFacts }, now: NOW }));
  const bare = some.projects[1];
  assert.deepEqual([bare.repo, bare.countText, bare.range, bare.radar, bare.stars, bare.starsText, bare.language, bare.about],
    ["small/one", "1 merged PR", "December 2026", "", null, "", "", ""]);
  assert.equal(some.projects[0].starsText, "5,200 stars");
  assert.deepEqual([some.partial, some.facts.map((fact) => fact.id)], [true, ["back", "latest"]]);
  assert.deepEqual(model.months.rows.filter((row) => row.count).map((row) => [row.key, row.count]), [["2026-02", 1], ["2026-10", 1], ["2026-11", 1]]);
  assert.deepEqual(model.kinds.map((kind) => [kind.id, kind.count]), [["docs", 1], ["fixes", 1], ["other", 1]]);
  assert.deepEqual(model.latest, { repo: "small/one", number: 1 }, "the most recently merged one, for a card");
  // Something at the front of the answer that is not a pull request changes nothing, and a pull request
  // without a number can't be pointed at.
  assert.deepEqual(plain(cvModel({ ...small, items: [{ closed_at: null }, ...small.items] }, { now: NOW }).latest), { repo: "small/one", number: 1 });
  assert.equal(cvModel({ ...small, items: [item("a/b", 0, "2026-12-05T00:00:00Z")] }, { now: NOW }).latest, null);
  assert.equal(model.searchUrl, radarHistory.searchPageUrl("OctoCat"));
  assert.equal(model.read, "Read from GitHub on Jan 1, 2027.");
});

test("the order follows the reader's choice, and most stars is offered only when GitHub gave star counts", () => {
  const order = (options) => plain(cvModel(small, { now: NOW, ...options }).projects.map((project) => project.repo));
  assert.deepEqual(order({ facts: { ...smallFacts, "small/one": { stars: 9, language: null } } }), ["Big/Project", "small/one"]);
  assert.deepEqual(order({ facts: { ...smallFacts, "small/one": { stars: 90000, language: null } } }), ["small/one", "Big/Project"]);
  assert.deepEqual(order({ facts: smallFacts, sort: "latest" }), ["small/one", "Big/Project"]);
  assert.deepEqual(order({ facts: smallFacts, sort: "prs" }), ["Big/Project", "small/one"]);
  assert.equal(cvModel(small, { facts: smallFacts, sort: "nonsense", now: NOW }).sort, "stars");
  // The repository request failed or was rate limited: the page still has its projects, most PRs first.
  const bare = plain(cvModel(small, { now: NOW }));
  assert.deepEqual(bare.sorts, ["prs", "latest"]);
  assert.equal(bare.sort, "prs");
  assert.equal(cvModel(small, { now: NOW, sort: "stars" }).sort, "prs", "a stale choice falls back");
  assert.deepEqual(bare.projects.map((project) => project.repo), ["Big/Project", "small/one"]);
  assert.deepEqual(bare.facts.map((fact) => fact.id), ["back", "latest"]);
  // One project has nothing to sort.
  assert.deepEqual(plain(cvModel({ ...small, items: small.items.slice(2) }, { facts: smallFacts, now: NOW }).sorts), []);
});

test("for a very active account the model says what the rest of the page covers", () => {
  const many = {
    at: NOW, login: "octocat", total: 1352, pages: 1, first: "2024-03-05T00:00:00Z", incomplete: false,
    items: Array.from({ length: 100 }, (_, i) => item(`org${i % 45}/repo`, i + 1, "2026-12-20T00:00:00Z", { created_at: "2026-12-10T00:00:00Z" })),
  };
  const model = cvModel(many, { now: NOW });
  assert.deepEqual([model.shown, model.total, model.complete], [100, 1352, false]);
  assert.equal(model.summary, "1,352 merged PRs outside their own GitHub account since 2024. The latest 100 are in 45 projects.");
  assert.equal(model.ownSummary, "1,352 merged PRs outside your own GitHub account since 2024. The latest 100 are in 45 projects.");
  assert.equal(model.scope, "The rest of this page covers the latest pull requests only: 100 of 1,352.");
  assert.equal(model.projects.length, 45);
  assert.equal(model.projects[0].countText, "3 of the latest 100", "a project's count is of the ones in hand, and says so");
  assert.equal(model.months, null, "a hundred pull requests from one month are not a year");
  // An empty answer is a model too.
  const none = plain(cvModel({ at: NOW, login: "kubernetes", total: 0, items: [] }, { now: NOW }));
  assert.deepEqual([none.shown, none.total, none.complete, none.summary, none.scope], [0, 0, true, "", ""]);
  assert.deepEqual([none.projects, none.facts, none.kinds, none.months, none.latest, none.sorts, none.partial], [[], [], [], null, null, [], false]);
});

test("what went wrong is said in one plain sentence, with the time the limit resets", () => {
  assert.equal(errorText({ kind: "invalid" }, ""), "That doesn't look like a GitHub username. They use letters, numbers and single hyphens.");
  assert.equal(errorText({ kind: "bot" }, ""), "That isn't a person's account. This page is for pull requests people opened.");
  assert.equal(errorText({ kind: "missing" }, "no-such-user"), "GitHub's search can't find a user called no-such-user. Check the spelling and try again.");
  assert.equal(errorText({ kind: "offline" }, "octocat"), "Couldn't reach GitHub. Check your connection and try again.");
  assert.equal(errorText({ kind: "slow" }, "octocat"), "GitHub sent nothing for a minute. Check your connection and try again.");
  assert.equal(errorText({ kind: "long" }, "octocat"), "GitHub's answer wasn't complete after 5 minutes. Check your connection and try again.");
  assert.equal(errorText({ kind: "failed", status: 500 }, "octocat"), "GitHub didn't answer properly. Try again in a minute.");
  assert.equal(errorText(undefined, "octocat"), "GitHub didn't answer properly. Try again in a minute.");
  assert.equal(errorText({ kind: "notLoaded" }, "octocat"), "Part of this page didn't load. Check your connection and reload the page.");
  assert.equal(errorText({ kind: "budget" }, "octocat"), "", "the page's own limit is not news for the reader");
  const limit = "GitHub lets a browser search only a few times a minute without signing in, and that limit is used up.";
  const reset = NOW + 42000;
  const clock = new Date(NOW + 60000).toLocaleTimeString("en", { hour: "numeric", minute: "2-digit" });
  assert.equal(resetTime(reset, NOW), clock, "42 seconds past noon is 12:01: at 12:00 the limit is still used up");
  assert.equal(resetTime(NOW + 60000, NOW), clock);
  assert.notEqual(resetTime(NOW + 60001, NOW), clock);
  assert.equal(errorText({ kind: "rate", reset }, "octocat", NOW), `${limit} Try again after ${clock}.`);
  // No reset time from GitHub, or one that has passed: say a minute, which is how long the search limit lasts.
  assert.equal(errorText({ kind: "rate", reset: null }, "octocat", NOW), `${limit} Try again in a minute.`);
  assert.equal(errorText({ kind: "rate", reset: NOW - 1 }, "octocat", NOW), `${limit} Try again in a minute.`);
});

test("a visit without ?u= uses the name this browser already gave Radar", () => {
  const storage = (entries) => ({ getItem: (key) => entries[key] ?? null });
  assert.equal(rememberedLogin(storage({ "radar-for-you-user": JSON.stringify({ login: "octocat", skip: ["Go"] }) })), "octocat");
  assert.equal(rememberedLogin(storage({ "radar-github-user": "hubot" })), "hubot");
  assert.equal(rememberedLogin(storage({ "radar-for-you-user": JSON.stringify({ login: "octocat" }), "radar-github-user": "hubot" })), "octocat",
    "the same order as site.js");
  assert.equal(rememberedLogin(storage({ "radar-for-you-user": "{broken", "radar-github-user": "hubot" })), "hubot");
  for (const junk of [{}, { "radar-for-you-user": JSON.stringify({ login: "<script>" }) }, { "radar-github-user": "a b" }, { "radar-for-you-user": "null" }]) {
    assert.equal(rememberedLogin(storage(junk)), "");
  }
  assert.equal(rememberedLogin(null), "");
  assert.equal(rememberedLogin({ getItem() { throw new Error("blocked"); } }), "");
});

test("text from GitHub and from the address bar only ever becomes text", () => {
  assert.doesNotMatch(source, /innerHTML|outerHTML|insertAdjacentHTML|document\.write/);
  const urls = [...source.matchAll(/https?:\/\/[^\s"'`)]+/g)].map((match) => match[0]);
  assert.ok(urls.length > 0);
  // GitHub, its API (the shape of a repository's address in an answer), its avatar host, and the SVG
  // namespace, which is a name and never a request.
  for (const url of urls) assert.match(url, /^(https:\/\/(github\.com|api\.github\.com|avatars\.githubusercontent\.com)(\/|$)|http:\/\/www\.w3\.org\/2000\/svg$)/, url);
  assert.doesNotMatch(source, /Authorization|access_token/);
  // The one address outside search: what kind of account it is, asked when there is nothing to show.
  assert.equal([...source.matchAll(/api\.github\.com\/(?!repos\/)/g)].length, 1);
  assert.match(source, /`https:\/\/api\.github\.com\/users\/\$\{encodeURIComponent\(user\)\}`/);
});

// ---- render(): one answer on the page, with a small stand-in for the DOM ---------------------------

class El {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.hidden = false;
    this.text = "";
    this.className = "";
    this.attrs = {};
    this.style = {};
    this.listeners = {};
    this.value = "";
    this.disabled = false;
    this.open = false;
    const names = new Set();
    this.classList = { toggle: (name, on) => { if (on) names.add(name); else names.delete(name); }, contains: (name) => names.has(name) };
  }
  get textContent() { return this.children.length ? this.children.map((child) => child.textContent).join("") : this.text; }
  set textContent(value) { this.children = []; this.text = String(value); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; this.text = ""; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  removeAttribute(name) { delete this.attrs[name]; }
  hasAttribute(name) { return name in this.attrs; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type, event = {}) { for (const fn of this.listeners[type] || []) fn(event); }
  all(tag) { return this.children.flatMap((child) => [...(child.tag === tag ? [child] : []), ...child.all(tag)]); }
  // Descendants that carry a class.
  find(name) { return this.children.flatMap((child) => [...(String(child.className).split(" ").includes(name) ? [child] : []), ...child.find(name)]); }
  // The first descendant with that tag, or with that class for ".name".
  querySelector(what) { return (what.startsWith(".") ? this.find(what.slice(1)) : this.all(what))[0] || null; }
  focus() { El.focused = this; }
}

const IDS = [
  "cv", "avatar", "profile", "name", "url", "summary", "summary-paper", "actions", "print", "copy-markdown", "copy-link", "copy-status", "scope", "note", "missing", "missing-reload", "zero", "org", "facts", "results",
  "projects-title", "sort", "sort-stars", "sort-prs", "sort-latest", "projects", "more", "shown", "all", "rest", "older", "github",
  "months", "months-range", "bars", "months-rows", "months-partial", "kinds", "kind-list", "method", "read", "marks", "marks-back",
  "marks-role", "form", "username", "submit", "status",
];
// What the HTML hides until the script has something for it.
const HIDDEN = [
  "cv", "actions", "scope", "note", "missing", "zero", "org", "facts", "results", "sort", "more", "rest", "months", "months-partial", "kinds", "method",
  "marks", "marks-back", "marks-role",
];

function elements() {
  const ids = Object.fromEntries(IDS.map((id) => [id, new El("div")]));
  for (const id of HIDDEN) ids[id].hidden = true;
  return ids;
}

function page() {
  const ids = elements();
  delete ids.username; // render() alone: the page wiring below the pure part stays off
  const document = {
    getElementById: (id) => ids[id.replace("contributor-", "")] || null,
    createElement: (tag) => new El(tag),
    createElementNS: (namespace, tag) => Object.assign(new El(tag), { namespace }),
  };
  const ctx = { window: { RadarI18n: i18n }, document, location: { search: "" }, URLSearchParams, URL };
  vm.runInNewContext(historySource, ctx);
  vm.runInNewContext(source, ctx);
  return { render: ctx.window.RadarContributor.render, ids };
}

test("render draws a row per project: name, what it is, its facts, and the pull requests folded away", () => {
  const { render, ids } = page();
  const model = render(small, { facts: { "big/project": bigFacts }, ...smallListing(), now: NOW });
  assert.equal(model.summary, "3 merged PRs in 2 projects since March 2026", "it returns what it drew");
  const list = ids.projects;
  assert.equal(ids.results.hidden, false);
  assert.equal(list.children.length, 2);

  const [row, bare] = list.children;
  const [head, about, meta, details] = row.children;
  assert.deepEqual(head.children.map((child) => child.className),
    ["contributor-repo", "tag tag-online contributor-chip", "tag contributor-role", "tag contributor-back"]);
  const [repo, chip, role, back] = head.children;
  assert.deepEqual([repo.textContent, repo.href, repo.target, repo.rel], ["Big/Project", "https://github.com/Big/Project", "_blank", "noopener noreferrer"]);
  assert.deepEqual([chip.textContent, chip.href, chip.target], ["On Radar", "../p/big/project/", undefined], "Radar's own page opens in this tab");
  assert.equal(role.textContent, "Member");
  assert.equal(back.textContent, "Came back");
  assert.deepEqual([about.className, about.textContent, about.attrs.dir], ["contributor-about", "A big project", "auto"]);
  assert.deepEqual(meta.children.map((child) => child.className), ["contributor-lang", "contributor-stars", "contributor-count", "contributor-range"]);
  const [language, stars, count, range] = meta.children;
  assert.equal(language.textContent, "Rust");
  assert.deepEqual([language.children[0].className, language.children[0].attrs["data-lang"], language.children[0].attrs["aria-hidden"]], ["lang-dot", "Rust", "true"]);
  assert.equal(stars.textContent, "5,200 stars");
  assert.deepEqual([count.tag, count.textContent, count.href], ["a", "2 merged PRs", "https://github.com/Big/Project/pulls?q=is%3Apr+is%3Amerged+author%3AOctoCat"]);
  assert.equal(range.textContent, "March 2026 – October 2026");

  assert.deepEqual([details.tag, details.className, details.open], ["details", "contributor-prs", false]);
  assert.equal(details.children[0].tag, "summary");
  const toggle = details.children[0].children;
  assert.deepEqual(toggle.map((child) => [child.className, child.textContent]), [["", "Pull requests"], ["visually-hidden", ": Big/Project"]],
    "every project has this toggle, so read on its own it says whose it is");
  const prs = details.children[1].children;
  assert.equal(prs.length, 2);
  const [title, number, date] = prs[0].children;
  assert.deepEqual([title.tag, title.textContent, title.href, title.rel, title.attrs.dir],
    ["a", "fix: a crash on start", "https://github.com/Big/Project/pull/11", "noopener noreferrer", "auto"]);
  assert.equal(number.textContent, "#11");
  assert.deepEqual([date.tag, date.textContent, date.attrs.datetime], ["time", "Oct 15, 2026", "2026-10-15"], "the day it was merged");

  // A project without facts, a chip, a role or a second visit is just its name, its count and its month.
  assert.deepEqual(bare.children.map((child) => child.className), ["contributor-project-head", "contributor-meta", "contributor-prs"]);
  assert.deepEqual(bare.children[0].children.map((child) => child.className), ["contributor-repo"]);
  assert.deepEqual(bare.children[1].children.map((child) => child.textContent), ["1 merged PR", "December 2026"]);
});

test("render marks a collaborator, and draws no chip without Radar's list", () => {
  const { render, ids } = page();
  render({ ...small, items: [item("x/given", 4, "2026-01-01T00:00:00Z", { role: "collaborator" })] }, { now: NOW });
  assert.deepEqual(ids.projects.find("contributor-role").map((tag) => tag.textContent), ["Collaborator"]);
  render(small, { facts: smallFacts, now: NOW });
  assert.equal(ids.projects.find("contributor-chip").length, 0);
  assert.equal(ids.projects.find("contributor-role").length, 1);
});

test("render only links to GitHub and to Radar's own pages, whatever the answer holds", () => {
  const { render, ids } = page();
  render({
    at: NOW, login: "octocat", total: 4,
    items: [
      item("a/one", 1, "2026-01-05T00:00:00Z"),
      item("a/one", 2, "2026-03-05T00:00:00Z", { html_url: "https://evil.example/a/one/pull/2" }),
      item("b/two", 3, "2026-02-01T00:00:00Z", { html_url: "javascript:alert(1)", title: "<img src=x onerror=alert(1)>" }),
      item("c/three", 0, "2026-01-15T00:00:00Z", { html_url: "", title: "" }),
    ],
  }, { listing: radarRepos({ repos: ["a/one"] }), now: NOW });
  const list = ids.projects;
  const hrefs = list.all("a").map((a) => a.href);
  assert.deepEqual(hrefs, [
    "https://github.com/a/one", "../issues/?repo=a%2Fone", "https://github.com/a/one/pulls?q=is%3Apr+is%3Amerged+author%3Aoctocat",
    "https://github.com/a/one/pull/2", "https://github.com/a/one/pull/1",
    "https://github.com/b/two", "https://github.com/b/two/pulls?q=is%3Apr+is%3Amerged+author%3Aoctocat", "https://github.com/b/two/pull/3",
    "https://github.com/c/three", "https://github.com/c/three/pulls?q=is%3Apr+is%3Amerged+author%3Aoctocat",
  ], "an address that is not a pull request on github.com is rebuilt from the repository and the number");
  for (const link of list.all("a").filter((a) => a.href.startsWith("https://"))) assert.equal(link.rel, "noopener noreferrer");
  assert.equal(list.find("contributor-pr-title")[2].textContent, "<img src=x onerror=alert(1)>", "a title is text");
  // No address and no number: the row is still there, as text.
  const last = list.find("contributor-pr-title")[3];
  assert.deepEqual([last.tag, last.textContent], ["span", "Pull request #0"]);
});

test("render shows the sort switch with the order in use pressed", () => {
  const { render, ids } = page();
  render(small, { facts: smallFacts, now: NOW });
  assert.equal(ids.sort.hidden, false);
  const pressed = () => ["stars", "prs", "latest"].map((mode) => ids[`sort-${mode}`].attrs["aria-pressed"]);
  assert.deepEqual(pressed(), ["true", "false", "false"]);
  assert.equal(ids["sort-stars"].hidden, false);
  render(small, { facts: smallFacts, sort: "latest", now: NOW });
  assert.deepEqual(pressed(), ["false", "false", "true"]);
  assert.equal(ids.projects.children[0].children[0].children[0].textContent, "small/one");
  // No star counts: the page opens on most PRs and doesn't offer an order it can't make.
  render(small, { now: NOW });
  assert.equal(ids["sort-stars"].hidden, true);
  assert.deepEqual(pressed(), ["false", "true", "false"]);
  // One project: no switch at all.
  render({ ...small, items: small.items.slice(2) }, { now: NOW });
  assert.equal(ids.sort.hidden, true);
});

test("render opens a long list on its first twelve projects, and all of them on request", () => {
  const { render, ids } = page();
  const spread = (count) => ({ at: NOW, login: "octocat", total: count, items: Array.from({ length: count }, (_, i) => item(`org${i}/repo`, i + 1, "2026-06-01T00:00:00Z")) });
  render(spread(16), { now: NOW });
  assert.equal(ids.projects.children.length, 12);
  assert.equal(ids.more.hidden, false);
  assert.equal(ids.shown.textContent, "Showing 12 of 16.");
  render(spread(16), { now: NOW, all: true });
  assert.equal(ids.projects.children.length, 16);
  assert.equal(ids.more.hidden, true);
  // Up to fifteen there is nothing to fold.
  render(spread(15), { now: NOW });
  assert.equal(ids.projects.children.length, 15);
  assert.equal(ids.more.hidden, true);
});

test("render keeps a project's pull requests unfolded across a new sort", () => {
  const { render, ids } = page();
  const open = new Set(["big/project"]);
  render(small, { facts: smallFacts, now: NOW, open });
  const details = () => ids.projects.find("contributor-prs");
  assert.deepEqual(details().map((node) => node.open), [true, false]);
  assert.deepEqual(details().map((node) => node.attrs["data-repo"]), ["big/project", "small/one"]);
  // The reader folds it again and unfolds the other one. The next draw reads that from the page itself,
  // so it holds even when the new order is asked for before the browser has sent its toggle event.
  details()[0].open = false;
  details()[1].open = true;
  render(small, { facts: smallFacts, now: NOW, sort: "latest", open });
  assert.deepEqual([...open], ["small/one"]);
  assert.deepEqual(details().map((node) => node.open), [true, false], "small/one is first now, and still unfolded");
  // A draw that shows fewer projects keeps what it knows about the ones it leaves out.
  render({ ...small, items: small.items.filter((entry) => !entry.repository_url.endsWith("/small/one")) }, { facts: smallFacts, now: NOW, open });
  render(small, { facts: smallFacts, now: NOW, open });
  assert.deepEqual(details().map((node) => node.open), [false, true]);
});

test("render writes the facts, the months as bars and as a table, and the kinds", () => {
  const { render, ids } = page();
  render(small, { facts: smallFacts, ...smallListing(), now: NOW });
  assert.equal(ids.facts.hidden, false);
  assert.deepEqual(ids.facts.children.map((box) => [box.className, box.children[0].tag, box.children[0].textContent, box.children[1].tag, box.children[1].textContent]), [
    ["contributor-fact", "dt", "Projects they came back to", "dd", "1"],
    ["contributor-fact", "dt", "Projects with over 1,000 stars", "dd", "1"],
    ["contributor-fact", "dt", "Main language of these projects", "dd", "Rust"],
    ["contributor-fact", "dt", "Latest merge", "dd", "Dec 1, 2026"],
  ]);
  const latest = ids.facts.children[3].children[1].children[0];
  assert.deepEqual([latest.tag, latest.attrs.datetime], ["time", "2026-12-01"]);

  assert.equal(ids.months.hidden, false);
  assert.equal(ids["months-range"].textContent, "February 2026 – January 2027");
  assert.equal(ids["months-partial"].hidden, true);
  assert.equal(ids.bars.children.length, 12);
  const [february, march] = ids.bars.children;
  assert.deepEqual(february.children.map((child) => child.className), ["contributor-bar-track", "contributor-bar-month is-short", "contributor-bar-month is-narrow"]);
  assert.deepEqual(february.children.slice(1).map((child) => child.textContent), ["Feb", "F"]);
  const [value, bar] = february.children[0].children;
  assert.equal(value.textContent, "1");
  assert.deepEqual([bar.tag, bar.namespace, bar.attrs.class, bar.attrs["aria-hidden"]], ["svg", "http://www.w3.org/2000/svg", "contributor-bar", "true"]);
  assert.match(bar.style.height, /\* 1\.0000\)\)$/, "the tallest month fills the track");
  assert.equal(march.children[0].children.length, 0, "an empty month has no bar and no number");
  // The same numbers for people who don't see the bars, every month, zeros included.
  assert.equal(ids["months-rows"].children.length, 12);
  assert.deepEqual(ids["months-rows"].children.slice(0, 2).map((row) => row.children.map((cell) => [cell.tag, cell.textContent, cell.attrs.scope])),
    [[["th", "February 2026", "row"], ["td", "1", undefined]], [["th", "March 2026", "row"], ["td", "0", undefined]]]);

  assert.equal(ids.kinds.hidden, false);
  assert.deepEqual(ids["kind-list"].children.map((row) => [row.className, row.children[0].textContent, row.children[2].textContent]), [
    ["contributor-kind", "Documentation", "1"], ["contributor-kind", "Fixes", "1"], ["contributor-kind is-other", "Other", "1"],
  ]);
  assert.equal(ids["kind-list"].children[0].children[1].children[0].style.width, "max(3px, 100.00%)");
  assert.equal(ids.scope.hidden, true);
  assert.equal(ids.method.hidden, false);
  assert.equal(ids.read.textContent, "Read from GitHub on Jan 1, 2027.");
  assert.equal(ids.rest.hidden, true, "nothing older to ask for");
});

test("render explains a chip only when the page has one", () => {
  const { render, ids } = page();
  const marks = (items) => {
    render({ ...small, items }, { now: NOW });
    return ["marks", "marks-back", "marks-role"].map((id) => !ids[id].hidden);
  };
  const [second, firstOne, once] = small.items;
  assert.deepEqual(marks([second, firstOne]), [true, true, true]);
  assert.deepEqual(marks([{ ...second, role: "" }, firstOne]), [true, true, false]);
  assert.deepEqual(marks([second]), [true, false, true]);
  assert.deepEqual(marks([once]), [false, false, false]);
  // In a long list the chip may sit on a row that is still folded away.
  const many = Array.from({ length: 20 }, (_, n) => item(`org/p${String(n).padStart(2, "0")}`, n + 1, "2026-12-01T00:00:00Z", n === 19 ? { role: "member" } : {}));
  for (const all of [false, true]) {
    render({ ...small, items: many }, { now: NOW, all });
    assert.equal(ids.projects.find("tag").length > 0, all);
    assert.equal(ids["marks-role"].hidden, !all);
  }
});

test("render says so when the page covers only the latest pull requests, and links to all of them", () => {
  const { render, ids } = page();
  const many = {
    at: NOW, login: "octocat", total: 1352, pages: 1, first: "2024-03-05T00:00:00Z",
    items: [opened("2026-10-15"), opened("2026-11-03"), opened("2026-11-20", { kind: "docs" }), opened("2026-12-09")],
  };
  render(many, { now: NOW });
  assert.equal(ids.scope.hidden, false);
  assert.equal(ids.scope.textContent, "The rest of this page covers the latest pull requests only: 4 of 1,352.");
  assert.equal(ids.rest.hidden, false);
  assert.equal(ids.github.href, radarHistory.searchPageUrl("octocat"));
  assert.equal(ids["months-partial"].hidden, false);
  assert.equal(ids.bars.children.length, 3, "only the months the list covers in full");
  assert.equal(ids.projects.find("contributor-count")[0].textContent, "4 of the latest 4");
});

test("render hides every part of an empty answer", () => {
  const { render, ids } = page();
  render(small, { facts: smallFacts, now: NOW });
  const model = render({ at: NOW, login: "kubernetes", total: 0, items: [], pages: 1 }, { now: NOW });
  assert.deepEqual(plain(model.projects), []);
  assert.equal(ids.projects.children.length, 0);
  for (const id of ["results", "facts", "sort", "more", "rest", "months", "kinds", "scope", "marks"]) assert.equal(ids[id].hidden, true, id);
  assert.equal(ids.method.hidden, false, "how it is counted stays");
  assert.equal(ids.read.textContent, "Read from GitHub on Jan 1, 2027.");
  render(null, { now: NOW });
  assert.equal(ids.method.hidden, true, "nothing was counted");
  assert.equal(ids.bars.children.length + ids["months-rows"].children.length + ids["kind-list"].children.length + ids.facts.children.length, 0);
});

// ---- The page: the script's own wiring against a fake document, a fake GitHub and a fixed clock ------

const settle = async () => { for (let i = 0; i < 30; i += 1) await new Promise((resolve) => setImmediate(resolve)); };
const repos = (...entries) => ({ status: 200, body: { items: entries.map(([full_name, stargazers_count, language, description = null]) => ({ full_name, stargazers_count, language, description })) } });
const SEVEN = ["org6/repo", "org5/repo", "org4/repo", "org3/repo", "org2/repo", "org1/repo", "org0/repo"];

// Runs the page script against ?u=<search> and waits until it has nothing left to do.
// The "What next" rows as scripts/chrome.py stamps them on this page, by data-dest.
function nextRows() {
  const row = (href, why, user) => {
    const link = new El("a");
    link.attrs.href = href;
    if (user) link.attrs["data-user"] = "";
    const reason = Object.assign(new El("span"), { className: "next-why" });
    reason.textContent = why;
    link.append(Object.assign(new El("span"), { className: "next-name" }), reason);
    const item = new El("li");
    item.append(link);
    return item;
  };
  return {
    "next-step": row("../for-you/?mode=next", "Bigger issues in projects you know", true),
    card: row("../first-pr/#card", "An image to download and post", false),
    adopt: row("../adopt/", "Finish a fix someone else started", false),
  };
}
// Where a row leads and what it says under its name.
const nextRow = (rows, dest) => {
  const link = rows[dest].querySelector("a");
  return [link.attrs.href, "data-user" in link.attrs, rows[dest].querySelector(".next-why").textContent];
};

async function open(search, answers, { listed = { repos: [], pages: [] }, listedFails = false, session = memoryStorage(), local = memoryStorage(), now = NOW, next = nextRows(), timers = null, writeText = async () => {} } = {}) {
  const ids = elements();
  const root = new El("html");
  const states = [];
  // Every state the page goes through, once each: drawing the same state again is not a change.
  root.setAttribute = (name, value) => {
    root.attrs[name] = String(value);
    if (name === "data-cv" && states.at(-1) !== String(value)) states.push(String(value));
  };
  const seen = [];
  Object.defineProperty(ids.summary, "textContent", { get() { return this.text; }, set(value) { this.text = String(value); if (value) seen.push(String(value)); } });
  const github = fakeFetch(answers);
  const fetched = [];
  const fetch = async (url, options) => {
    if (String(url).startsWith("https://api.github.com/")) return github(url, options);
    fetched.push(String(url));
    return listedFails ? { ok: false, status: 404, json: async () => ({}) } : { ok: true, status: 200, json: async () => listed };
  };
  class Clock extends Date {
    constructor(...args) { super(...(args.length ? args : [now])); }
    static now() { return now; }
  }
  const document = {
    documentElement: root,
    title: "The page's own title",
    getElementById: (id) => ids[id.replace("contributor-", "")] || null,
    createElement: (tag) => new El(tag),
    createElementNS: (namespace, tag) => Object.assign(new El(tag), { namespace }),
    querySelector: (selector) => next?.[/^\.next li\[data-dest="([\w-]+)"\]$/.exec(selector)?.[1]] || null,
  };
  const location = { search, href: `https://radar.tanbirramim.com/contributor/${search}`, host: "radar.tanbirramim.com", pathname: "/contributor/", assigned: [], assign(url) { this.assigned.push(url); } };
  const replaced = [];
  const window = {
    RadarI18n: { ...i18n, ready: Promise.resolve("en") }, sessionStorage: session, localStorage: local, printed: 0,
    history: { replaceState: (state, title, url) => replaced.push(url) },
    print() { window.printed += 1; },
  };
  // The page waits a few seconds at most for Radar's list: never keep the test run open for that.
  const timer = timers?.setTimeout || ((fn, ms) => setTimeout(fn, ms).unref());
  const ctx = {
    window, document, location, URLSearchParams, URL, fetch, setTimeout: timer, clearTimeout: timers?.clearTimeout || clearTimeout,
    AbortController, TextDecoder, Date: Clock, navigator: { clipboard: { writeText } },
  };
  vm.runInNewContext(historySource, ctx);
  vm.runInNewContext(source, ctx);
  await settle();
  return { ids, root, states, seen, calls: github.calls, fetched, location, replaced, window, document, next, api: window.RadarContributor };
}

test("a link with ?u= looks the username up, says so while it waits, and then draws the page once", async () => {
  const visit = await open("?u=octocat", [results(7, 7), repos(["org6/repo", 4200, "Go", "Six"], ["org5/repo", 12, null])],
    { listed: { repos: ["Org6/Repo"], pages: ["org6/repo"] } });
  const { ids } = visit;
  assert.equal(visit.calls.length, 2, "two searches: the pull requests, then the repositories in one");
  assert.equal(visit.calls[0], searchUrl("octocat"));
  const asked = new URL(visit.calls[1]);
  assert.equal(asked.origin + asked.pathname, "https://api.github.com/search/repositories");
  assert.deepEqual(asked.searchParams.get("q").split(" ").sort(), ["fork:true", ...SEVEN.map((name) => `repo:${name}`)].sort(), "every project, once, and forks too");
  assert.equal(visit.calls[1], radarHistory.reposUrl([...SEVEN].sort()));
  assert.deepEqual(visit.fetched, ["../data/listed.json"]);
  assert.deepEqual(visit.states, ["loading", "done"]);
  assert.equal(visit.seen[0], "Reading octocat's merged pull requests from GitHub…");
  assert.equal(ids.summary.textContent, "7 merged PRs in 7 projects since June 2026");
  assert.equal(ids.summary.classList.contains("is-message"), false);
  assert.deepEqual([ids.cv.hidden, ids.cv.attrs["aria-busy"]], [false, "false"]);
  assert.equal(ids.name.textContent, "@octocat");
  assert.equal(ids.profile.href, "https://github.com/octocat");
  const picture = ids.avatar.children[0];
  assert.deepEqual([picture.tag, picture.src, picture.alt], ["img", "https://avatars.githubusercontent.com/octocat?s=144", ""]);
  assert.equal(ids.url.textContent, "radar.tanbirramim.com/contributor/?u=octocat", "where the page lives, for a printed copy");
  assert.equal(visit.document.title, "octocat: open source CV | Open Source Radar");
  assert.equal(ids.results.hidden, false);
  assert.equal(ids.projects.children.length, 7);
  assert.equal(ids.projects.children[0].children[0].children[0].textContent, "org6/repo", "most stars first");
  assert.deepEqual(ids.projects.find("contributor-stars").map((node) => node.textContent), ["4,200 stars", "12 stars"]);
  assert.deepEqual(ids.projects.find("contributor-chip").map((chip) => chip.href), ["../p/org6/repo/"]);
  assert.equal(ids.actions.hidden, false);
  assert.deepEqual([ids.zero.hidden, ids.note.hidden, ids.scope.hidden, ids.months.hidden], [true, true, true, true]);
  // GitHub answered, and said nothing about five of the seven: asking again would bring the same.
  assert.deepEqual([ids.missing.hidden, ids["missing-reload"].hidden], [false, true]);
  assert.deepEqual(ids.facts.children.map((box) => box.children[0].textContent), ["Latest merge"]);
  assert.equal(ids.status.textContent, "");
  assert.equal(ids.submit.disabled, false);
  assert.equal(ids.username.value, "octocat");
  assert.equal(ids.username.attrs["aria-invalid"], "false");
  assert.deepEqual(visit.replaced, [], "the address is already the plain one");
  // What is on the page, for whoever builds the Copy buttons.
  const current = visit.api.current();
  assert.deepEqual([current.login, current.summary, current.projects.length], ["octocat", "7 merged PRs in 7 projects since June 2026", 7]);
});

test("the page shows the name the way GitHub spells it, and tidies an address that was pasted into ?u=", async () => {
  const answer = results(2, 2);
  answer.body.items[0].user = { login: "OctoCat" };
  const spelled = await open("?u=octocat", [answer, repos()]);
  assert.equal(spelled.ids.name.textContent, "@OctoCat");
  assert.equal(spelled.ids.profile.href, "https://github.com/OctoCat");
  assert.equal(spelled.ids.url.textContent, "radar.tanbirramim.com/contributor/?u=OctoCat");
  assert.equal(spelled.document.title, "OctoCat: open source CV | Open Source Radar");

  const pasted = await open("?u=https%3A%2F%2Fgithub.com%2Foctocat", [results(2, 2), repos()]);
  assert.deepEqual(pasted.replaced, ["?u=octocat"]);
  assert.equal(pasted.calls[0], searchUrl("octocat"));
  const at = await open("?u=%40octocat", [results(2, 2), repos()]);
  assert.deepEqual(at.replaced, ["?u=octocat"]);
});

test("the second view of an account asks GitHub nothing, and what was looked up stays in the tab", async () => {
  const session = memoryStorage();
  const local = memoryStorage();
  const first = await open("?u=octocat", [results(7, 7), repos(["org6/repo", 4200, "Go", "Six"])], { session, local });
  assert.equal(first.calls.length, 2);
  assert.deepEqual([...session.map.keys()].sort(), ["radar-contributor:octocat", "radar-history-repos"]);
  assert.equal(local.map.size, 0, "nobody else at this computer finds out who was looked up");

  const reload = await open("?u=octocat", [], { session, local, now: NOW + 60 * 1000 });
  assert.deepEqual(reload.calls, [], "a reload costs nothing");
  assert.equal(reload.ids.projects.children.length, 7);
  assert.deepEqual(reload.ids.projects.find("contributor-stars").map((node) => node.textContent), ["4,200 stars"]);
  assert.deepEqual(reload.ids.projects.find("contributor-about").map((node) => node.textContent), ["Six"]);
  assert.equal(reload.ids.read.textContent, "Read from GitHub on Jan 1, 2027.", "the day the answer was read, not the day of the reload");

  // Another tab starts from nothing.
  const nextTab = await open("?u=octocat", [results(7, 7), repos(["org6/repo", 4300, "Go", "Six"])], { session: memoryStorage(), local, now: NOW + 60 * 1000 });
  assert.equal(nextTab.calls.length, 2);
  assert.deepEqual(nextTab.ids.projects.find("contributor-stars").map((node) => node.textContent), ["4,300 stars"]);
});

test("the pull requests are drawn even when the repository request fails, is rate limited, or Radar's list is missing", async () => {
  for (const failure of [rateLimited, { status: 500, body: {} }, new TypeError("Failed to fetch"), { status: 200, body: { items: "nonsense" } }]) {
    const visit = await open("?u=octocat", [results(7, 7), failure], { listedFails: true });
    const { ids } = visit;
    assert.equal(visit.calls.length, 2, "one try, no retry");
    assert.equal(ids.summary.textContent, "7 merged PRs in 7 projects since June 2026");
    assert.equal(ids.projects.children.length, 7);
    assert.equal(ids.projects.find("contributor-stars").length + ids.projects.find("contributor-about").length + ids.projects.find("contributor-chip").length, 0);
    assert.equal(ids["sort-stars"].hidden, true);
    assert.equal(ids["sort-prs"].attrs["aria-pressed"], "true");
    assert.deepEqual([ids.note.hidden, ids.status.textContent], [true, ""], "the list itself is whole");
    assert.deepEqual([ids.missing.hidden, ids["missing-reload"].hidden], [false, false], "what is missing, and that a reload asks again");
    assert.deepEqual(ids.facts.children.map((box) => box.children[0].textContent), ["Latest merge"]);
  }
});

const everyRepo = (names, stars = 4200) => repos(...names.map((name) => [name, stars, "Go"]));
const factLines = (ids) => ids.facts.children.map((box) => [box.children[0].textContent, box.children[1].textContent]);

test("stars and languages are counted only when GitHub's facts are in for every project", async () => {
  const whole = await open("?u=octocat", [results(7, 7), everyRepo(SEVEN)]);
  assert.deepEqual(factLines(whole.ids), [["Projects with over 1,000 stars", "7"], ["Main language of these projects", "Go"], ["Latest merge", "Jun 2, 2026"]]);
  assert.equal(whole.ids.missing.hidden, true);

  // GitHub stopped its own search early: what came is drawn, nothing is counted, and the next view asks again.
  const session = memoryStorage();
  const early = everyRepo(SEVEN.slice(1));
  early.body.incomplete_results = true;
  const cut = await open("?u=octocat", [results(7, 7), early], { session });
  assert.equal(cut.ids.projects.find("contributor-stars").length, 6);
  assert.deepEqual(factLines(cut.ids), [["Latest merge", "Jun 2, 2026"]]);
  assert.deepEqual([cut.ids.missing.hidden, cut.ids["missing-reload"].hidden], [false, false]);
  const again = await open("?u=octocat", [everyRepo(SEVEN.slice(0, 1))], { session, now: NOW + 60000 });
  assert.equal(new URL(again.calls[0]).searchParams.get("q"), `repo:${SEVEN[0]} fork:true`, "only the one that is missing");
  assert.equal(factLines(again.ids)[0][1], "7");
  assert.equal(again.ids.missing.hidden, true);
});

test("older projects whose facts GitHub refused take the counts off the page, and a reload brings them back", async () => {
  const session = memoryStorage();
  const older = results(100, 1352, 900);
  for (const [i, pull] of older.body.items.entries()) pull.repository_url = `https://api.github.com/repos/older/repo${i % 3}`;
  const visit = await open("?u=octocat", [results(100, 1352, 1000), oldest, everyRepo(SEVEN), older, rateLimited], { session });
  const { ids } = visit;
  assert.deepEqual(factLines(ids).slice(0, 2), [["Projects with over 1,000 stars", "7"], ["Main language of these projects", "Go"]]);
  ids.older.dispatch("click");
  await settle();
  assert.equal(ids.projects.children.length, 10);
  const asked = new URL(visit.calls.at(-1)).searchParams.get("q");
  assert.deepEqual(asked.split(" ").sort(), ["fork:true", "repo:older/repo0", "repo:older/repo1", "repo:older/repo2"], "only the new ones are asked about");
  assert.deepEqual(factLines(ids), [["Latest merge", "Jun 2, 2026"]], "7 would be too low now");
  assert.deepEqual([ids.missing.hidden, ids["missing-reload"].hidden, ids.note.hidden], [false, false, true]);
  assert.equal(ids.projects.find("contributor-stars").length, 7, "what is known stays on the rows");

  const reload = await open("?u=octocat", [everyRepo(["older/repo0", "older/repo1", "older/repo2"])], { session, now: NOW + 60000 });
  assert.equal(reload.calls.length, 1, "the lists come from the tab, the three missing ones from GitHub");
  assert.equal(reload.ids.projects.children.length, 10);
  assert.deepEqual(factLines(reload.ids).slice(0, 2), [["Projects with over 1,000 stars", "10"], ["Main language of these projects", "Go"]]);
  assert.equal(reload.ids.missing.hidden, true);
  // Refused again: still no number.
  const refused = memoryStorage();
  refused.setItem("radar-contributor:octocat", session.getItem("radar-contributor:octocat"));
  const bare = await open("?u=octocat", [rateLimited], { session: refused, now: NOW + 60000 });
  assert.deepEqual(factLines(bare.ids), [["Latest merge", "Jun 2, 2026"]]);
  assert.equal(bare.ids.missing.hidden, false);
});

test("a search nobody answers ends after a quiet minute, and the form works again", async () => {
  const timers = handTimers();
  const visit = await open("?u=octocat", [SILENCE], { timers });
  const { ids, root } = visit;
  await timers.pass(59000);
  assert.deepEqual([root.attrs["data-cv"], ids.submit.disabled, ids.status.textContent], ["loading", true, ""]);
  await timers.pass(1000);
  assert.equal(ids.status.textContent, "GitHub sent nothing for a minute. Check your connection and try again.");
  assert.deepEqual([root.hasAttribute("data-cv"), ids.cv.hidden, ids.submit.disabled, ids.username.value], [false, true, false, "octocat"]);
  assert.equal(ids.username.attrs["aria-invalid"], "false", "the name was fine");
  ids.username.value = "hubot";
  ids.form.dispatch("submit", { preventDefault() {} });
  assert.deepEqual(visit.location.assigned, ["?u=hubot"]);

  // What the page can do without is waited for a few seconds only: the year, then the stars.
  const extras = handTimers();
  const session = memoryStorage();
  const many = await open("?u=octocat", [results(100, 1352), SILENCE, SILENCE], { timers: extras, session });
  await extras.pass(5000);
  await extras.pass(5000);
  assert.equal(many.root.attrs["data-cv"], "done");
  assert.equal(many.ids.summary.textContent, "1,352 merged PRs outside their own GitHub account. The latest 100 are in 7 projects.");
  assert.equal(many.ids.missing.hidden, false);

  // An older page that never comes: the list stays, and says so.
  const last = handTimers();
  const waiting = await open("?u=octocat", [results(100, 1352), oldest, everyRepo(SEVEN), SILENCE], { timers: last });
  waiting.ids.older.dispatch("click");
  await last.pass(59000);
  assert.deepEqual([waiting.ids.older.disabled, waiting.ids.note.hidden], [true, true]);
  await last.pass(1000);
  assert.deepEqual([waiting.ids.note.textContent, waiting.ids.projects.children.length],
    ["GitHub sent nothing for a minute. Check your connection and try again.", 7]);
  assert.equal(factLines(waiting.ids)[0][1], "7", "nothing new came, so the counts are still whole");
});

test("an answer that keeps coming but never ends is given up too: five minutes for the pull requests, 15 seconds for the rest", async () => {
  // The pull requests, a byte every 50 seconds.
  const timers = handTimers();
  const drip = trickle();
  const { ids, root } = await open("?u=octocat", [drip], { timers });
  for (let at = 50000; at < WHOLE_MS; at += 50000) {
    await timers.pass(50000);
    drip.send(" ");
    await settle();
  }
  await timers.pass(49000);
  assert.deepEqual([root.attrs["data-cv"], ids.submit.disabled], ["loading", true]);
  await timers.pass(1000);
  assert.equal(ids.status.textContent, "GitHub's answer wasn't complete after 5 minutes. Check your connection and try again.");
  assert.deepEqual([root.hasAttribute("data-cv"), ids.cv.hidden, ids.submit.disabled, ids.username.value], [false, true, false, "octocat"]);

  // Every pull request at once, then the repositories' facts, a byte every 4 seconds.
  const extras = handTimers();
  const facts = trickle();
  const page = await open("?u=octocat", [results(5, 5), facts], { timers: extras });
  for (let at = 4000; at < EXTRA_WHOLE_MS; at += 4000) {
    await extras.pass(4000);
    facts.send(" ");
    await settle();
  }
  assert.equal(page.root.attrs["data-cv"], "loading");
  await extras.pass(3000);
  assert.equal(page.root.attrs["data-cv"], "done");
  assert.ok(page.ids.projects.children.length > 0);
  assert.deepEqual([page.ids.missing.hidden, page.ids["missing-reload"].hidden], [false, false]);

  // The kind of account, the same way: the page is drawn without the line about organizations.
  const kind = handTimers();
  const account = trickle();
  const empty = await open("?u=octocat", [results(0, 0), account], { timers: kind });
  for (let at = 4000; at < EXTRA_WHOLE_MS; at += 4000) {
    await kind.pass(4000);
    account.send(" ");
    await settle();
  }
  assert.equal(empty.root.attrs["data-cv"], "loading");
  await kind.pass(3000);
  assert.equal(empty.root.attrs["data-cv"], "none");
  assert.equal(empty.ids.org.hidden, true);
});

test("the button for older pull requests may break its line, so a long language fits a narrow phone", () => {
  // Every button keeps its words on one line, which is 10px too much for the French one at 320px.
  assert.match(read("../site/assets/style.css"), /\n\.btn \{[^}]*white-space: nowrap;/);
  assert.match(html, /<p class="contributor-rest"[^>]*>\s*<button class="btn [^"]*"[^>]* id="contributor-older"/);
  assert.match(css, /\n\.contributor-rest \.btn \{[^}]*white-space: normal;/);
});

test("your own page says your own account on screen, and their own account on paper", async () => {
  const local = memoryStorage();
  local.setItem("radar-github-user", "OctoCat");
  const answers = () => [results(100, 1352, 1000), oldest, everyRepo(SEVEN)];
  const yours = "1,352 merged PRs outside your own GitHub account since 2024. The latest 100 are in 7 projects.";
  const theirs = "1,352 merged PRs outside their own GitHub account since 2024. The latest 100 are in 7 projects.";
  const own = await open("?u=octocat", answers(), { local });
  assert.equal(own.ids.summary.textContent, yours);
  assert.equal(own.ids.summary.classList.contains("is-screen"), true);
  assert.equal(own.ids["summary-paper"].textContent, theirs);
  assert.equal(own.api.current().summary, theirs, "what gets copied is for someone else too");
  // Somebody else's page, or nobody this browser knows.
  local.setItem("radar-github-user", "hubot");
  for (const options of [{ local }, {}]) {
    const other = await open("?u=octocat", answers(), options);
    assert.equal(other.ids.summary.textContent, theirs);
    assert.deepEqual([other.ids.summary.classList.contains("is-screen"), other.ids["summary-paper"].textContent], [false, ""]);
  }
  const nothing = await open("?u=hubot", [NOTHING, { status: 200, body: { type: "User" } }], { local });
  assert.equal(nothing.ids.summary.textContent, "GitHub's search finds no public merged pull requests by you outside your own GitHub account.");
  // The sheet follows the class: the second line is for paper only.
  assert.match(css, /\n\.contributor-summary\.is-paper \{ display: none; \}/);
  const print = css.slice(css.indexOf("@media print"));
  assert.match(print, /\.contributor-summary\.is-screen, #contributor-missing-reload \{ display: none; \}/);
  assert.match(print, /\.contributor-summary\.is-screen \+ \.contributor-summary\.is-paper \{ display: block; \}/);
  assert.match(article, /id="contributor-summary"[^>]*><\/p>\s*<!--[^>]*-->\s*<p class="contributor-summary is-paper" id="contributor-summary-paper"><\/p>/);
});

const NOTHING = { status: 200, body: { total_count: 0, items: [] } };

test("when the search finds nothing the page says what was looked at, how it was counted, and two ways to start", async () => {
  const session = memoryStorage();
  const none = await open("?u=octocat", [NOTHING, { status: 200, body: { type: "User" } }], { session });
  const { ids } = none;
  assert.deepEqual(none.calls, [searchUrl("octocat"), "https://api.github.com/users/octocat"], "no repositories to ask about");
  assert.deepEqual(none.states, ["loading", "none"]);
  assert.equal(ids.summary.textContent, "GitHub's search finds no public merged pull requests by octocat outside their own GitHub account.");
  assert.equal(ids.summary.classList.contains("is-message"), true);
  assert.equal(ids.zero.hidden, false);
  assert.deepEqual([ids.org.hidden, ids.org.textContent], [true, ""]);
  assert.deepEqual([ids.cv.hidden, ids.results.hidden, ids.actions.hidden, ids.facts.hidden], [false, true, true, true]);
  assert.deepEqual([ids.method.hidden, ids.marks.hidden, ids.read.textContent], [false, true, "Read from GitHub on Jan 1, 2027."]);
  assert.equal(ids.name.textContent, "@octocat");
  assert.equal(none.api.current(), null, "nothing to copy");
  const reload = await open("?u=octocat", [], { session, now: NOW + 1000 });
  assert.deepEqual([reload.calls.length, reload.states], [0, ["loading", "none"]], "a reload costs nothing");
});

test("an empty answer GitHub cut short says so, and is asked again next time", async () => {
  const session = memoryStorage();
  const short = { status: 200, body: { total_count: 0, incomplete_results: true, items: [] } };
  const visit = await open("?u=octocat", [short, { status: 200, body: { type: "User" } }], { session });
  assert.deepEqual([visit.ids.note.hidden, visit.ids.note.textContent],
    [false, "GitHub's search stopped early, so some pull requests may be missing. Try again in a minute."]);
  assert.equal(session.map.size, 0);
});

test("the line about organizations is there only when GitHub says the account is one", async () => {
  const organization = await open("?u=kubernetes", [NOTHING, { status: 200, body: { type: "Organization" } }]);
  assert.deepEqual([organization.ids.org.hidden, organization.ids.org.textContent],
    [false, "kubernetes is an organization, and organizations don't open pull requests."]);
  for (const refusal of [rateLimited, { status: 404, body: {} }, new TypeError("Failed to fetch")]) {
    const unsaid = await open("?u=kubernetes", [NOTHING, refusal]);
    assert.deepEqual([unsaid.ids.org.hidden, unsaid.ids.org.textContent, unsaid.ids.status.textContent, unsaid.states.at(-1)], [true, "", "", "none"]);
    assert.equal(unsaid.calls.length, 2, "one try");
  }
  // A page with pull requests on it never asks.
  const some = await open("?u=octocat", [results(2, 2), repos()]);
  assert.ok(some.calls.every((url) => !url.includes("/users/")));
});

test("an account that isn't a person's gets that sentence instead of a page", async () => {
  const ghost = await open("?u=ghost", []);
  assert.deepEqual([ghost.calls.length, ghost.ids.cv.hidden], [0, true]);
  const byAnswer = results(2, 2);
  for (const pull of byAnswer.body.items) pull.user = { login: "octo-helper", type: "Bot" };
  const author = await open("?u=octo-helper", [byAnswer]);
  const nothing = await open("?u=octo-helper", [NOTHING, { status: 200, body: { type: "Bot" } }]);
  for (const visit of [ghost, author, nothing]) {
    assert.equal(visit.ids.status.textContent, "That isn't a person's account. This page is for pull requests people opened.");
    assert.equal(visit.root.hasAttribute("data-cv"), false);
  }
});

test("a lookup that fails comes back to the form and says why under the field", async () => {
  const unknown = await open("?u=no-such-user", [{ status: 422, body: {} }]);
  assert.equal(unknown.ids.status.textContent, "GitHub's search can't find a user called no-such-user. Check the spelling and try again.");
  assert.equal(unknown.ids.username.attrs["aria-invalid"], "true");
  assert.equal(unknown.ids.username.value, "no-such-user", "ready to be corrected");
  assert.deepEqual(unknown.states, ["loading"]);
  assert.equal(unknown.root.hasAttribute("data-cv"), false, "the form page is back");
  assert.deepEqual([unknown.ids.cv.hidden, unknown.ids.summary.textContent, unknown.ids.zero.hidden], [true, "", true]);
  assert.equal(unknown.document.title, i18n.t("contributor.metaTitle"));
  assert.equal(unknown.calls.length, 1);
  assert.equal(unknown.ids.submit.disabled, false);

  const limited = await open("?u=octocat", [rateLimited]);
  const clock = new Date(NOW + 60000).toLocaleTimeString("en", { hour: "numeric", minute: "2-digit" });
  assert.equal(limited.ids.status.textContent,
    `GitHub lets a browser search only a few times a minute without signing in, and that limit is used up. Try again after ${clock}.`);
  assert.equal(limited.ids.username.attrs["aria-invalid"], "false", "the name was fine");
  assert.equal(limited.ids.cv.hidden, true);
  const throttled = await open("?u=octocat", [{ status: 429, body: {} }]);
  assert.match(throttled.ids.status.textContent, /that limit is used up\. Try again in a minute\.$/);

  const offline = await open("?u=octocat", [new TypeError("Failed to fetch")]);
  assert.equal(offline.ids.status.textContent, "Couldn't reach GitHub. Check your connection and try again.");
  const broken = await open("?u=octocat", [{ status: 502, body: {} }]);
  assert.equal(broken.ids.status.textContent, "GitHub didn't answer properly. Try again in a minute.");
  for (const visit of [limited, throttled, offline, broken]) assert.equal(visit.calls.length, 1);
});

test("an address that is not a username is refused without asking GitHub, and a plain visit asks nothing", async () => {
  const bad = await open("?u=%3Cscript%3E", []);
  assert.equal(bad.ids.status.textContent, "That doesn't look like a GitHub username. They use letters, numbers and single hyphens.");
  assert.equal(bad.ids.username.value, "", "nothing from the address is echoed");
  assert.equal(bad.ids.username.attrs["aria-invalid"], "true");
  assert.deepEqual([bad.calls.length, bad.states.length], [0, 0]);

  const bot = await open("?u=dependabot%5Bbot%5D", []);
  assert.equal(bot.ids.status.textContent, "That isn't a person's account. This page is for pull requests people opened.");
  assert.equal(bot.calls.length, 0);

  for (const search of ["", "?u=", "?u=%20%20", "?other=1"]) {
    const plainVisit = await open(search, []);
    assert.deepEqual([plainVisit.calls.length, plainVisit.states.length, plainVisit.ids.status.textContent, plainVisit.ids.summary.textContent], [0, 0, "", ""], search);
    assert.equal(plainVisit.ids.cv.hidden, true);
    assert.equal(plainVisit.document.title, "The page's own title", "a form page keeps the title it was served with");
  }
});

test("a visit without ?u= opens on the name this browser already gave Radar", async () => {
  const local = memoryStorage();
  local.setItem("radar-for-you-user", JSON.stringify({ login: "octocat", skip: [] }));
  const visit = await open("", [results(2, 2), repos()], { local });
  assert.equal(visit.calls[0], searchUrl("octocat"));
  assert.deepEqual(visit.replaced, ["?u=octocat"], "the address becomes one that can be shared");
  assert.equal(visit.ids.name.textContent, "@octocat");
  // A name in the address wins over the remembered one.
  const other = await open("?u=hubot", [results(2, 2), repos()], { local });
  assert.equal(other.calls[0], searchUrl("hubot"));
  // A link to a card (?pr=, drawn by merge-card.js) is about that pull request: the address stays as it is.
  const card = await open("?pr=octo-org/octo-repo/12", [], { local });
  assert.deepEqual([card.calls, card.replaced, card.states, card.ids.cv.hidden], [[], [], [], true]);
  const both = await open("?u=hubot&pr=octo-org/octo-repo/12", [results(2, 2), repos()], { local });
  assert.equal(both.ids.name.textContent, "@hubot");
});

test("the form takes what people paste and loads that account's address", async () => {
  const visit = await open("", []);
  const { ids, location } = visit;
  let prevented = 0;
  const submit = (value) => {
    ids.username.value = value;
    ids.form.dispatch("submit", { preventDefault() { prevented += 1; } });
  };
  submit("  @hubot ");
  submit("https://github.com/OctoCat/Hello-World");
  assert.deepEqual(location.assigned, ["?u=hubot", "?u=OctoCat"]);
  assert.equal(prevented, 2, "the page builds the address itself");
  assert.equal(ids.status.textContent, "");

  El.focused = null;
  submit("not a name");
  assert.equal(ids.status.textContent, "That doesn't look like a GitHub username. They use letters, numbers and single hyphens.");
  assert.equal(ids.username.attrs["aria-invalid"], "true");
  assert.equal(El.focused, ids.username, "back in the field to fix it");
  submit("renovate[bot]");
  assert.equal(ids.status.textContent, "That isn't a person's account. This page is for pull requests people opened.");
  assert.equal(location.assigned.length, 2);
  assert.equal(visit.calls.length, 0, "nothing is asked until the new address loads");
});

test("a typo in the form under an account's page leaves that page where it is", async () => {
  const visit = await open("?u=octocat", [results(7, 7), repos()]);
  const { ids } = visit;
  const submit = (value) => {
    ids.username.value = value;
    ids.form.dispatch("submit", { preventDefault() {} });
  };
  submit("not a name");
  assert.equal(ids.status.textContent, "That doesn't look like a GitHub username. They use letters, numbers and single hyphens.");
  assert.equal(ids.username.attrs["aria-invalid"], "true");
  assert.deepEqual([ids.cv.hidden, ids.projects.children.length, visit.root.attrs["data-cv"]], [false, 7, "done"]);
  assert.equal(ids.summary.textContent, "7 merged PRs in 7 projects since June 2026");
  assert.equal(visit.document.title, "octocat: open source CV | Open Source Radar");
  assert.equal(visit.calls.length, 2);
  // The next good name clears the message and loads.
  submit("hubot");
  assert.equal(ids.status.textContent, "");
  assert.equal(ids.username.attrs["aria-invalid"], "false");
  assert.deepEqual(visit.location.assigned, ["?u=hubot"]);
});

const STAMPED = {
  "next-step": ["../for-you/?mode=next", true, "Bigger issues in projects you know"],
  card: ["../first-pr/#card", false, "An image to download and post"],
  adopt: ["../adopt/", false, "Finish a fix someone else started"],
};

test("What next turns to the rows for someone with merged pull requests, with a card for the latest one here", async () => {
  const answer = results(7, 7);
  answer.body.items[2].pull_request.merged_at = "2026-09-09T00:00:00Z";
  const visit = await open("?u=octocat", [answer, repos()]);
  assert.ok(visit.root.hasAttribute("data-history"), "style.css shows the next step and the card then");
  // The newest merge, in the form merge-card.js reads from ?pr=, with #card so the card is drawn at once.
  assert.deepEqual(nextRow(visit.next, "card"), ["../first-pr/?pr=org4%2Frepo%2F998#card", false, "For the latest merge here: org4/repo#998"]);
  assert.deepEqual(nextRow(visit.next, "adopt"), STAMPED.adopt);

  // Sorting and the rest redraw the page: the rows stay as they are.
  visit.ids["sort-latest"].dispatch("click");
  assert.deepEqual(nextRow(visit.next, "card"), ["../first-pr/?pr=org4%2Frepo%2F998#card", false, "For the latest merge here: org4/repo#998"]);

  // A build without these rows (chrome.py stamps fallbacks then) draws the page all the same.
  const bare = await open("?u=octocat", [results(7, 7), repos()], { next: null });
  assert.equal(bare.ids.projects.children.length, 7);
});

test("What next stays as stamped until there are merged pull requests to go on from", async () => {
  const same = (visit, why) => {
    for (const [dest, row] of Object.entries(STAMPED)) assert.deepEqual(nextRow(visit.next, dest), row, `${why}: ${dest}`);
    assert.equal(visit.root.hasAttribute("data-history"), false, `${why}: no row for someone with merged pull requests`);
  };
  same(await open("", []), "the form");
  same(await open("?u=octocat", [results(0, 0), { status: 200, body: { type: "User" } }]), "no merged pull requests");
  same(await open("?u=octocat", [{ status: 422, body: {} }]), "no such user");
  same(await open("?u=octocat", [rateLimited]), "rate limited");
  same(await open("?u=a--b", []), "not a username");
});

test("Your next step is the reader's own, whoever is on the page", async () => {
  // The link stays as stamped with data-user: site.js puts the login this browser knows in it, and only that.
  for (const reader of ["", "hubot", "OCTOCAT"]) {
    const local = memoryStorage();
    if (reader) local.setItem("radar-github-user", reader);
    const visit = await open("?u=octocat", [results(7, 7), repos()], { local });
    assert.deepEqual(nextRow(visit.next, "next-step"), STAMPED["next-step"], reader || "nobody");
    // The card is about the page, whoever reads it.
    assert.equal(nextRow(visit.next, "card")[2], "For the latest merge here: org0/repo#994");
  }
});

test("older pull requests come on a click, one page for one search, and the button goes when the budget is spent", async () => {
  const visit = await open("?u=octocat", [results(100, 1352, 1000), oldest, everyRepo(SEVEN), results(100, 1352, 900)]);
  const { ids } = visit;
  assert.equal(visit.calls.length, 3, "a view of a very active account: the newest hundred, the oldest one, the repositories");
  assert.equal(ids.summary.textContent, "1,352 merged PRs outside their own GitHub account since 2024. The latest 100 are in 7 projects.");
  assert.equal(ids.scope.textContent, "The rest of this page covers the latest pull requests only: 100 of 1,352.");
  assert.deepEqual([ids.rest.hidden, ids.older.hidden], [false, false]);
  assert.equal(ids.github.href, radarHistory.searchPageUrl("octocat"));

  El.focused = null;
  ids.older.dispatch("click");
  await settle();
  assert.deepEqual(visit.calls.slice(3), [searchUrl("octocat", 2)], "one more search; the seven repositories are known already");
  assert.equal(ids.summary.textContent, "1,352 merged PRs outside their own GitHub account since 2024. The latest 200 are in 7 projects.");
  assert.equal(ids.scope.textContent, "The rest of this page covers the latest pull requests only: 200 of 1,352.");
  assert.equal(ids.older.hidden, true, "three searches for this username is all one page load spends");
  assert.equal(ids.rest.hidden, false, "the link to all of them on GitHub stays");
  assert.equal(El.focused, ids["projects-title"], "the keyboard is not left on a button that is gone");
  // Whatever else is clicked, no fourth search goes out.
  ids.older.dispatch("click");
  await settle();
  assert.equal(visit.calls.length, 4);
  assert.equal(ids.note.hidden, true);
});

test("an older page that can't be read leaves the page as it was and says why", async () => {
  const visit = await open("?u=octocat", [results(100, 250, 1000), oldest, repos(), rateLimited]);
  visit.ids.older.dispatch("click");
  await settle();
  assert.equal(visit.ids.projects.children.length, 7);
  assert.equal(visit.ids.note.hidden, false);
  assert.match(visit.ids.note.textContent, /that limit is used up\. Try again after /);
  assert.equal(visit.ids.status.textContent, "", "the page is still this account's");
  assert.deepEqual(visit.states.at(-1), "done");
});

test("the sort switch, show all and print act on the page without asking GitHub again", async () => {
  const sixteen = { status: 200, body: { total_count: 16, items: Array.from({ length: 16 }, (_, i) => item(`org${String(i).padStart(2, "0")}/repo`, i + 1, `2026-06-${String(i + 1).padStart(2, "0")}T00:00:00Z`)) } };
  const visit = await open("?u=octocat", [sixteen, repos(["org03/repo", 900, "Go"], ["org07/repo", 50, "Go"])]);
  const { ids } = visit;
  const first = () => ids.projects.children[0].children[0].children[0].textContent;
  assert.equal(ids.projects.children.length, 12);
  assert.equal(first(), "org03/repo");
  ids["sort-latest"].dispatch("click");
  assert.equal(first(), "org15/repo");
  assert.deepEqual(["stars", "prs", "latest"].map((mode) => ids[`sort-${mode}`].attrs["aria-pressed"]), ["false", "false", "true"]);

  El.focused = null;
  ids.all.dispatch("click");
  assert.equal(ids.projects.children.length, 16);
  assert.equal(ids.more.hidden, true);
  assert.equal(El.focused, ids.projects.children[12].children[0].children[0], "on the first project that just appeared");
  ids["sort-prs"].dispatch("click");
  assert.equal(ids.projects.children.length, 16, "a new order keeps the whole list");

  // A list the reader unfolded stays unfolded in the next order, wherever its project lands.
  const unfolded = () => ids.projects.find("contributor-prs").filter((details) => details.open).map((details) => details.attrs["data-repo"]);
  assert.deepEqual(unfolded(), []);
  ids.projects.children[2].querySelector("details").open = true;
  const which = ids.projects.children[2].querySelector("details").attrs["data-repo"];
  ids["sort-stars"].dispatch("click");
  assert.deepEqual(unfolded(), [which]);
  assert.notEqual(ids.projects.children[2].querySelector("details").attrs["data-repo"], which, "it moved");

  ids.print.dispatch("click");
  assert.equal(visit.window.printed, 1);
  assert.equal(visit.calls.length, 2);
});

test("the Copy buttons copy what is on the page, and say so for a moment", async () => {
  const written = [];
  const visit = await open("?u=%40octocat&utm_source=mail", [results(2, 2), repos()], { writeText: async (text) => written.push(text) });
  const { ids } = visit;
  ids["copy-markdown"].textContent = "Copy Markdown";
  ids["copy-link"].textContent = "Copy link";
  ids["copy-markdown"].dispatch("click");
  await settle();
  const { projects } = visit.api.current();
  assert.equal(written[0], `${cvMarkdown("octocat", projects)}\n`);
  for (const project of projects) assert.ok(written[0].includes(`- [${project.repo}](https://github.com/${project.repo}): 1 merged PR.`), project.repo);
  assert.equal(ids["copy-markdown"].textContent, "Copied");
  assert.equal(ids["copy-status"].textContent, "Copied");

  // The plain link to this page, whatever else the address held. Only one button says "Copied".
  ids["copy-link"].dispatch("click");
  await settle();
  assert.equal(written[1], "https://radar.tanbirramim.com/contributor/?u=octocat");
  assert.deepEqual([ids["copy-markdown"].textContent, ids["copy-link"].textContent], ["Copy Markdown", "Copied"]);
  assert.equal(ids["copy-status"].textContent, "Link copied");
  assert.equal(ids["copy-status"].classList.contains("visually-hidden"), true, "the button already says it");
});

test("a blocked clipboard is said on the page, and with nothing on it the Copy buttons do nothing", async () => {
  let asked = 0;
  const writeText = async () => { asked += 1; throw new Error("NotAllowedError"); };
  const visit = await open("?u=octocat", [results(2, 2), repos()], { writeText });
  visit.ids["copy-link"].textContent = "Copy link";
  visit.ids["copy-link"].dispatch("click");
  await settle();
  assert.equal(asked, 1);
  assert.equal(visit.ids["copy-link"].textContent, "Copy link");
  assert.match(visit.ids["copy-status"].textContent, /^Couldn't copy\./);
  assert.equal(visit.ids["copy-status"].classList.contains("visually-hidden"), false);

  const form = await open("", [], { writeText });
  form.ids["copy-markdown"].dispatch("click");
  form.ids["copy-link"].dispatch("click");
  await settle();
  assert.equal(asked, 1);
});

// ---- The page itself ---------------------------------------------------------------------------

const article = html.match(/<article class="contributor-cv"[\s\S]*?<\/article>/)[0];

test("the page loads history.js before its own script and keeps one live line for the lookup", () => {
  assert.ok(html.indexOf('src="../assets/history.js"') > 0 && html.indexOf('src="../assets/history.js"') < html.indexOf('src="../assets/contributor.js"'));
  assert.match(html, /<link rel="stylesheet" href="\.\.\/assets\/css\/contributor\.css">/);
  assert.match(article, /<p class="contributor-summary" id="contributor-summary" role="status" aria-live="polite"><\/p>/);
  // The summary and copy feedback each have their own live region.
  assert.equal([...article.matchAll(/aria-live=/g)].length, 2);
  // The form's own message is the other one, under the field it is about.
  assert.match(html, /aria-describedby="contributor-status"/);
  assert.match(html, /<p class="contributor-status" id="contributor-status" role="status" aria-live="polite"><\/p>/);
  for (const id of IDS) assert.match(html, new RegExp(`id="contributor-${id}"`), id);
});

test("every part of an account's page stays hidden until the script has something for it", () => {
  assert.match(html, /<article class="contributor-cv" id="contributor-cv" aria-labelledby="contributor-name" hidden>/);
  for (const id of HIDDEN) assert.match(html, new RegExp(`id="contributor-${id}"[^>]*\\shidden>`), id);
  assert.match(css, /\.contributor-page \[hidden\] \{ display: none; \}/);
  // Two lines with nothing between them look like a mistake: the notes drop theirs when no chart is shown.
  assert.match(css, /\.contributor-charts:not\(:has\(> :not\(\[hidden\]\)\)\) \+ \.contributor-method \{[^}]*border-top: 0;/);
  // The picture is made by the script: an <img> without a source in the markup would ask for the page itself.
  assert.doesNotMatch(article, /<img/);
});

test("the head script opens an account's page before first paint, and gives way if the script can't load", () => {
  const head = html.slice(0, html.indexOf("</head>"));
  assert.match(head, /setAttribute\("data-cv", "loading"\)/);
  assert.match(head, /radar-for-you-user/);
  assert.match(head, /radar-github-user/);
  assert.match(head, /<script src="\.\.\/assets\/contributor\.js" defer onerror="document\.documentElement\.removeAttribute\('data-cv'\)"><\/script>/);
  assert.match(css, /html\[data-cv\] \.contributor-hero,\s*html:not\(\[data-cv\]\) \.contributor-again \{ display: none; \}/);
});

test("an empty answer points to the issue list and the first PR walkthrough", () => {
  const zero = article.match(/<div class="contributor-zero"[\s\S]*?<\/div>/)[0];
  assert.match(zero, /href="\.\.\/issues\/"/);
  assert.match(zero, /href="\.\.\/first-pr\/"/);
});

test("the months have the same numbers in a table, and the bars are hidden from screen readers", () => {
  const months = article.match(/<section class="contributor-block" id="contributor-months"[\s\S]*?<\/section>/)[0];
  assert.match(months, /<div class="contributor-bars" id="contributor-bars" aria-hidden="true"><\/div>/);
  assert.match(months, /<div class="visually-hidden">\s*<table>\s*<caption data-i18n="contributor\.monthsNote">/);
  assert.match(months, /<th scope="col" data-i18n="contributor\.month">Month<\/th><th scope="col" data-i18n="contributor\.prs">Pull requests<\/th>/);
  assert.match(months, /<tbody id="contributor-months-rows"><\/tbody>/);
});

test("the sort switch is three buttons in a labelled group", () => {
  const sort = article.match(/<div class="contributor-sort"[\s\S]*?<\/div>/)[0];
  assert.match(sort, /role="group" aria-labelledby="contributor-sort-label"/);
  assert.deepEqual([...sort.matchAll(/<button class="chip" type="button" id="contributor-sort-(\w+)" aria-pressed="false"/g)].map((match) => match[1]), ["stars", "prs", "latest"]);
});

test("the contributor page includes both copy buttons", () => {
  const actions = article.match(/<div class="contributor-actions"[\s\S]*?<\/div>/)[0];

  assert.match(actions, /id="contributor-print"/);
  assert.match(actions, /id="contributor-copy-markdown"/);
  assert.match(actions, /id="contributor-copy-link"/);
  assert.match(actions, /aria-live="polite"/);
  assert.match(source, /navigator\.clipboard\.writeText/);
});

// Runs the script in the page's head the way a browser does, before anything is drawn.
function head(search, stored = {}) {
  const code = [...html.split("</head>")[0].matchAll(/<script>([\s\S]*?)<\/script>/g)].map((match) => match[1]).find((text) => text.includes("data-cv"));
  const robots = [];
  const canonical = { removed: false, remove() { this.removed = true; } };
  const root = new El("html");
  const document = {
    documentElement: root,
    head: { appendChild: (node) => robots.push([node.tag, node.name, node.content]) },
    createElement: (tag) => new El(tag),
    querySelector: (selector) => (selector === 'link[rel="canonical"]' ? canonical : null),
  };
  const localStorage = { getItem: (key) => stored[key] ?? null };
  vm.runInNewContext(code, { document, location: { search }, localStorage, URLSearchParams });
  return { robots, canonical: !canonical.removed, cv: root.getAttribute("data-cv") };
}

test("a page about one account is never for search, and the page itself is", () => {
  const noindex = [["meta", "robots", "noindex"]];
  for (const search of ["?u=octocat", "?u=@octocat", "?utm_source=x&u=octocat", "?u=https%3A%2F%2Fgithub.com%2Foctocat", "?u=no_such_name", "?u=ghost", "?u=",
    // The card form on this page writes this address, and the card names the person who wrote the pull request.
    "?pr=octo-org/octo-repo/123", "?pr=", "?utm_source=x&pr=octo-org%2Focto-repo%2F123"]) {
    const { robots, canonical } = head(search);
    assert.deepEqual([robots, canonical], [noindex, false], search);
  }
  // A name this browser remembers opens that account's page, and ?u= is put in the address.
  assert.deepEqual(head("", { "radar-github-user": "octocat" }), { robots: noindex, canonical: false, cv: "loading" });
  for (const search of ["", "?", "?utm_source=x", "?user=octocat"]) {
    assert.deepEqual(head(search), { robots: [], canonical: true, cv: null }, search || "the page itself");
  }
  // A link to a card is about that card: the reader's own page doesn't open over it.
  assert.deepEqual(head("?pr=octo-org/octo-repo/123", { "radar-github-user": "octocat" }), { robots: noindex, canonical: false, cv: null });
  assert.equal(head("?u=octocat&pr=octo-org/octo-repo/123").cv, "loading");
  // Blocking the address in robots.txt would keep crawlers from ever reading the noindex.
  assert.doesNotMatch(read("../site/robots.txt"), /Disallow:\s*\/(contributor|\*\?)/);
});

test("the page is open to search and says what it is for any username, since every ?u= link previews the same", () => {
  const head = html.split("</head>")[0];
  assert.doesNotMatch(head, /<meta name="robots"/);
  assert.match(head, /<link rel="canonical" href="https:\/\/radar\.tanbirramim\.com\/contributor\/">/);
  // scripts/chrome.py and the render read this attribute: it turns on the footer and "What next" links,
  // the sitemap entry and the llms.txt line.
  assert.match(html, /<main class="wrap badge-page contributor-page" id="main" data-contributor-ready>/);
  const title = "Open source CV from a GitHub username";
  const description = "For any GitHub username: merged pull requests outside their own GitHub account, by project. "
    + "Read from GitHub in your browser, ready to share or print.";
  assert.match(head, new RegExp(`<title data-i18n="contributor.metaTitle">${title} \\| Open Source Radar</title>`));
  assert.match(head, new RegExp(`<meta property="og:title" data-i18n-content="contributor.ogTitle" content="${title}">`));
  for (const name of ['name="description" data-i18n-content="contributor.metaDescription"', 'property="og:description" data-i18n-content="contributor.ogDescription"']) {
    assert.match(head, new RegExp(`<meta ${name}\\s+content="${description}">`), name);
  }
  const page = JSON.parse(head.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)[1])["@graph"][0];
  // One name for the page wherever a visitor reads it.
  assert.equal(page.breadcrumb.itemListElement[1].name, "Open source CV");
  assert.match(html, /<h1 data-i18n="contributor\.title">Open source CV<\/h1>/);
  assert.match(html, /<a href="\.\.\/contributor\/" data-user><span data-i18n="go\.contributor">Your open source CV<\/span><\/a>/);
  assert.doesNotMatch(html.replace(/<!--[\s\S]*?-->/g, ""), /contributor page/i);
  assert.deepEqual([page.name, page.description], [`${title} | Open Source Radar`, description]);
  // No name and no number in them: a preview can't know whose page the link opens.
  assert.doesNotMatch(`${title} ${description}`, /\d|@/);
});

test("the stamped What next rows: a next step and a card with merged pull requests, else a first match", () => {
  const next = html.match(/<nav class="next"[\s\S]*?<\/nav>/)[0];
  assert.deepEqual([...next.matchAll(/<li[^>]* data-dest="([\w-]+)"(?: data-when="([\w ]+)")?(?: data-unless="([\w ]+)")?/g)].map((match) => match.slice(1)), [
    ["next-step", "merged history", undefined], ["my-prs", "tracking", "merged history"], ["for-you", undefined, "merged history tracking"],
    ["card", "merged history", undefined], ["welcoming", undefined, "merged history"], ["adopt", undefined, undefined],
  ]);
  assert.match(next, /data-dest="next-step"[^>]*><a href="\.\.\/for-you\/\?mode=next" data-user>/);
  assert.match(next, /data-dest="card"[^>]*><a href="\.\.\/first-pr\/#card">.*<span class="next-why" data-i18n="go\.cardWhy">An image to download and post<\/span>/);
  assert.match(next, /data-dest="adopt"><a href="\.\.\/adopt\/">/);
  // style.css shows a row for either of its states.
  const site = read("../site/assets/style.css");
  assert.match(site, /html\[data-merged\] \[data-when~="merged"\],\s*html\[data-history\] \[data-when~="history"\] \{ display: list-item; \}/);
  assert.match(site, /html\[data-merged\] \[data-unless~="merged"\],\s*html\[data-history\] \[data-unless~="history"\] \{ display: none; \}/);
  // The selectors in the script match that markup.
  assert.match(source, /querySelector\?\.\('\.next li\[data-dest="card"\]'\)/);
  assert.match(source, /card\.querySelector\("\.next-why"\)/);
  // The card link is the address merge-card.js reads: ?pr=owner/repo/number, and #card to draw it at once.
  const mergeCard = read("../site/assets/merge-card.js");
  assert.match(mergeCard, /searchParams\.set\("pr", `\$\{pr\.repo\}\/\$\{pr\.number\}`\)/);
  assert.match(read("../site/first-pr/index.html"), /<section class="merge-card" id="card"/);
});

test("the page says plainly where the data comes from and how it is counted", () => {
  assert.match(html, /Your browser asks GitHub for this directly\. It is public data, and Radar keeps no copy of it on any server\./);
  assert.match(article, /Only public pull requests are counted: those GitHub's search finds merged in repositories this account doesn't own\. Practice repositories made for first pull requests are left out\./);
  // classify() leaves a pull request alone when it isn't sure, so the page must not say that Other names no kind.
  assert.match(article, /Read from pull request titles and labels\. Only clear cases are given a kind\. Everything else is under Other\./);
  assert.match(article, /Stars, languages and descriptions are incomplete, because GitHub didn't send all of them\./);
  assert.match(article, /Merged pull requests, by the month each one was opened\.<\/span>\s*<span[^>]*>Every other pull request date on this page is a merge date\./);
  assert.match(article, /Member and Collaborator are shown where GitHub says so publicly:/);
});

test("in every language, an account with nothing found gets a sentence about the search, not about the person", () => {
  const { messages } = i18n;
  const locales = Object.keys(messages);
  assert.equal(locales.length, 17);
  assert.equal(i18n.t("contributor.none", { login: "octocat" }), "GitHub's search finds no public merged pull requests by octocat outside their own GitHub account.");
  for (const locale of locales) {
    const text = messages[locale]["contributor.none"];
    assert.match(text, /GitHub/, `${locale} says who looked`);
    assert.match(text, /\{login\}/, locale);
    assert.ok(!text.startsWith("{login}"), `${locale} starts with the person`);
  }
  // A word such as "yet", "noch" or "まだ" would promise something the search can't know.
  const yet = /\byet\b|\bnoch\b|todavía|\bencore\b|\bancora\b|\bainda\b|\bjeszcze\b| ще |\bbelum\b|\bhenüz\b|chưa|এখনও|अभी|まだ|아직|还没|ยังไม่/i;
  for (const locale of locales) assert.doesNotMatch(messages[locale]["contributor.none"], yet, locale);
});

test("nothing on the page says whose projects they are, in any language: a person's own organization isn't other people's", () => {
  const { messages } = i18n;
  const others = /other people|someone else|অন্যদের|fremd|anderer|otras personas|d'autres|दूसर|orang lain|altre persone|ほかの人|다른 사람|cudz|outras pessoas|คนอื่น|başkalar|чуж|người khác|别人/i;
  for (const [locale, strings] of Object.entries(messages)) {
    for (const [key, text] of Object.entries(strings)) {
      if (!/^(contributor\.|forYou\.historyCapped$)/.test(key)) continue;
      assert.doesNotMatch(typeof text === "string" ? text : Object.values(text).join(" "), others, `${locale} ${key}`);
    }
    // The two ways to say whose account it is are never the same sentence.
    for (const key of ["contributor.summaryMore", "contributor.summaryMoreNoYear", "contributor.none"]) {
      assert.notEqual(strings[key], strings[`${key}Own`], `${locale} ${key}`);
      assert.match(strings[key], /GitHub/, `${locale} ${key}`);
      assert.match(strings[`${key}Own`], /GitHub/, `${locale} ${key}Own`);
    }
  }
  for (const path of ["../site/contributor/index.html", "../site/first-pr/index.html", "../site/assets/merge-card.js", "../site/assets/contributor.js"]) {
    assert.doesNotMatch(read(path), /other people's (?:public )?projects|someone else's project/i, path);
  }
});

test("Japanese and Chinese put no space after a full stop", () => {
  for (const locale of ["ja", "zh"]) {
    for (const [key, text] of Object.entries(i18n.messages[locale]).filter(([key]) => key.startsWith("contributor."))) {
      for (const form of typeof text === "string" ? [text] : Object.values(text)) assert.doesNotMatch(form, /[。、，！？] /, `${locale} ${key}`);
    }
  }
});

test("the page states facts about people: no scores, ranks, streaks or badges", () => {
  const words = /\b(score[sd]?|rank(?:s|ed|ing)?|streaks?|leaderboards?|levels?|points|badges?|top \d+%?)\b/i;
  const visible = article.replace(/<!--[\s\S]*?-->/g, " ").replace(/<[^>]+>/g, " ");
  assert.doesNotMatch(visible, words);
  const english = Object.entries(i18n.messages.en).filter(([key]) => key.startsWith("contributor."));
  assert.ok(english.length > 40);
  for (const [key, value] of english) {
    for (const text of typeof value === "string" ? [value] : Object.values(value)) {
      assert.doesNotMatch(text, words, key);
      assert.doesNotMatch(text, /—/, `${key} has an em dash`);
    }
  }
});

test("the small link to a project's pull requests is still a 24px target", () => {
  // Without stars and a language before it (the repository request failed), the link sits right above
  // the "Pull requests" toggle: its own height has to carry the target size (WCAG 2.2, 2.5.8).
  const screen = css.slice(0, css.indexOf("@media print"));
  assert.match(screen, /a\.contributor-count \{[^}]*display: inline-flex;[^}]*min-height: 1\.5rem;/);
  assert.match(css.slice(css.indexOf("@media print")), /a\.contributor-count \{ min-height: 0; \}/, "paper needs no tap target");
});

test("paper gets dark text on white, whatever the theme and the system setting", () => {
  const site = read("../site/assets/style.css");
  const tokens = (block) => Object.fromEntries([...block.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim()]));
  const dark = tokens(site.match(/\n:root\[data-theme="dark"\] \{([^}]*)\}/)[1]);
  // The same rule for both ways into the dark theme: the switch in the header, and the system's setting.
  const onPaper = /@media print \{[\s\S]*?:root:not\(\[data-theme="x"\]\),\s*:root\[data-theme="dark"\] \{([^}]*)\}/;
  const print = { ...tokens(site.match(onPaper)[1]), ...tokens(css.match(onPaper)[1]) };
  assert.ok(site.search(onPaper) > site.indexOf('\n:root[data-theme="dark"]'), "after the dark theme, so it wins");
  const luminance = (hex) => {
    const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const used = new Set([...css.matchAll(/var\((--[\w-]+)/g)].map((match) => match[1]).filter((name) => name in dark));
  for (const name of ["--ink", "--ink-2", "--ink-3", "--accent", "--accent-ink", "--line", "--bg", ...used]) {
    assert.match(print[name] || "", /^#[0-9A-F]{6}$/, `${name} keeps its dark value on paper`);
    if (name.includes("ink") || name === "--accent") assert.ok(1.05 / (luminance(print[name]) + 0.05) >= 7, `${name} ${print[name]} is too light for paper`);
  }
  assert.equal(print["--bg"], "#FFFFFF");
});

test("print leaves the site's chrome out and shows the addresses", () => {
  const print = css.slice(css.indexOf("@media print"));
  assert.ok(print.length > 500);
  assert.match(print, /@page \{ size: A4; margin: [^}]+\}/);
  const hidden = print.match(/([^{}]+)\{ display: none !important; \}/)[1];
  for (const selector of [".site-header", ".site-footer", ".announce", ".next", ".contributor-lookup", ".merge-card", ".contributor-actions", ".contributor-sort", ".contributor-rest"]) {
    assert.ok(hidden.includes(selector), `${selector} is not printed`);
  }
  assert.match(print, /\.contributor-url \{[^}]*display: block;/, "the page's own address");
  assert.match(print, /\.contributor-name a::after \{ content: "  " attr\(href\);/, "the GitHub profile");
  assert.match(print, /\.contributor-repo::before \{ content: "github\.com\/";/, "each project");
  assert.match(print, /a\.contributor-pr-title::after \{ content: " \(" attr\(href\) "\)";/, "each pull request the reader unfolded");
  assert.match(print, /\.contributor-prs:not\(\[open\]\)/, "folded lists stay out");
  // Bars are SVG shapes, so they are still there when the browser drops background colors.
  assert.match(css, /\.contributor-bar \{[^}]*fill: var\(--accent\);/);
  assert.doesNotMatch(css, /\.contributor-bar \{[^}]*background/);
});
