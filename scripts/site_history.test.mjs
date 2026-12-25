import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const context = { window: {}, URL };
vm.runInNewContext(read("../site/assets/history.js"), context);
const {
  query, searchUrl, searchPageUrl, repoPullsUrl, openIssuesUrl, repoName, slimPr, parseSearch, groupByRepo, byRepo,
  summarize, apiError, load, reposUrl, parseRepos, loadRepos, HistoryError, isPractice, PRACTICE_REPOS,
} = context.window.RadarHistory;
// Values made inside the vm have their own Array/Object prototypes, so compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));

const NOW = Date.parse("2026-12-25T12:00:00Z");
const item = (repo, number, merged, overrides = {}) => ({
  repository_url: `https://api.github.com/repos/${repo}`,
  number,
  title: `PR ${number}`,
  html_url: `https://github.com/${repo}/pull/${number}`,
  closed_at: merged,
  pull_request: { merged_at: merged },
  user: { login: "someone" },
  ...overrides,
});

function memoryStorage() {
  const map = new Map();
  return {
    map,
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
  };
}

// A fetch that answers from a list of { status, body, headers } and records every URL.
function fakeFetch(answers) {
  const calls = [];
  const fn = async (url) => {
    calls.push(url);
    const answer = answers.shift();
    if (answer instanceof Error) throw answer;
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

test("the search asks for merged PRs outside the user's own and practice repositories, the latest 100", () => {
  const q = query("octocat");
  assert.ok(q.startsWith("type:pr author:octocat is:merged -user:octocat -repo:"), q);
  assert.ok(PRACTICE_REPOS.length >= 2);
  for (const name of PRACTICE_REPOS) assert.ok(q.includes(` -repo:${name}`), `leaves out ${name}`);
  assert.ok(q.includes(" -repo:firstcontributions/first-contributions") && q.includes(" -repo:fork-commit-merge/fork-commit-merge"));
  const url = new URL(searchUrl("octocat"));
  assert.equal(url.origin + url.pathname, "https://api.github.com/search/issues");
  assert.equal(url.searchParams.get("q"), q);
  assert.equal(url.searchParams.get("per_page"), "100");
  assert.equal(url.searchParams.get("sort"), "created", "newest opened first, so a late comment on an old PR doesn't count as latest");
  assert.equal(url.searchParams.get("page"), null, "page 1 needs no parameter");
  assert.equal(new URL(searchUrl("octocat", { page: 2 })).searchParams.get("page"), "2", "#966 can page with the same helper");
});

test("links for people go to github.com with the same search", () => {
  assert.equal(new URL(searchPageUrl("octocat")).searchParams.get("q"), query("octocat"));
  assert.equal(new URL(searchPageUrl("octocat")).searchParams.get("type"), "pullrequests");
  const pulls = new URL(repoPullsUrl("rust-lang/rust", "octocat"));
  assert.equal(pulls.pathname, "/rust-lang/rust/pulls");
  assert.equal(pulls.searchParams.get("q"), "is:pr is:merged author:octocat");
  const issues = new URL(openIssuesUrl(["a/one", "b/two"]));
  assert.equal(issues.searchParams.get("q"), "is:issue is:open no:assignee repo:a/one repo:b/two");
  const many = new URL(openIssuesUrl(Array.from({ length: 40 }, (_, i) => `some-owner/repository-${i}`)));
  assert.ok(many.searchParams.get("q").length <= 250, "stays under GitHub's 256 character query limit");
});

test("repository names come from repository_url", () => {
  assert.equal(repoName("https://api.github.com/repos/rust-lang/rust"), "rust-lang/rust");
  assert.equal(repoName("https://api.github.com/repos/Some.Org/my-repo.js/"), "Some.Org/my-repo.js");
  assert.equal(repoName("https://api.github.com/users/octocat"), "");
  assert.equal(repoName(undefined), "");
});

test("parsing keeps the true total and slim PRs, merged_at first and closed_at as the fallback", () => {
  const parsed = parseSearch({
    total_count: 250,
    incomplete_results: true,
    items: [
      item("a/one", 3, "2026-10-05T10:00:00Z"),
      item("a/one", 4, null, { closed_at: "2026-11-01T09:00:00Z", pull_request: {} }),
      item("b/two", 9, "2025-03-02T00:00:00Z"),
      { number: 5, title: "no repository", closed_at: "2026-01-01T00:00:00Z" },
    ],
  });
  assert.equal(parsed.total, 250, "total_count, not the 3 items on this page");
  assert.equal(parsed.incomplete, true);
  assert.deepEqual(plain(parsed.prs[0]), {
    repo: "a/one", number: 3, title: "PR 3", url: "https://github.com/a/one/pull/3", merged: "2026-10-05T10:00:00Z",
  });
  assert.equal(parsed.prs[1].merged, "2026-11-01T09:00:00Z");
  assert.equal(parsed.prs.length, 3, "an item without a repository is dropped");
  assert.deepEqual(plain(parseSearch({ total_count: 0, items: [] })), { total: 0, prs: [], incomplete: false });
  assert.deepEqual(plain(parseSearch(null)), { total: 0, prs: [], incomplete: false });
  assert.equal(slimPr({}).repo, "");
});

test("practice repos are left out even when search returns them, and the total drops them too", () => {
  assert.equal(isPractice("FirstContributions/First-Contributions"), true, "in any case");
  assert.equal(isPractice("fork-commit-merge/fork-commit-merge"), true);
  assert.equal(isPractice("rust-lang/rust"), false);
  assert.equal(isPractice(undefined), false);
  const mixed = parseSearch({
    total_count: 5,
    items: [
      item("fork-commit-merge/fork-commit-merge", 1, "2026-10-01T00:00:00Z"),
      item("firstcontributions/first-contributions", 2, "2026-09-01T00:00:00Z"),
      item("Fork-Commit-Merge/Fork-Commit-Merge", 3, "2026-10-02T00:00:00Z"),
      item("real/project", 4, "2026-11-01T00:00:00Z"),
      item("real/project", 5, "2026-11-02T00:00:00Z"),
    ],
  });
  assert.equal(mixed.total, 2);
  assert.deepEqual(plain(mixed.prs.map((pr) => pr.number)), [4, 5]);
  const practiceOnly = parseSearch({ total_count: 3, items: [1, 2, 3].map((n) => item("fork-commit-merge/fork-commit-merge", n, "2026-10-01T00:00:00Z")) });
  assert.deepEqual(plain(practiceOnly), { total: 0, prs: [], incomplete: false });
  assert.deepEqual(plain(summarize(practiceOnly)).projects, 0);
});

test("grouping counts PRs per project with the first and last merge, most PRs first", () => {
  const { prs } = parseSearch({
    total_count: 6,
    items: [
      item("small/one", 1, "2026-12-01T00:00:00Z"),
      item("big/project", 10, "2026-03-01T00:00:00Z"),
      item("Big/Project", 11, "2026-10-15T00:00:00Z"),
      item("big/project", 12, "2025-07-04T00:00:00Z"),
      item("tie/older", 2, "2026-02-01T00:00:00Z"),
      item("tie/newer", 3, "2026-11-30T00:00:00Z"),
    ],
  });
  const groups = groupByRepo(prs);
  assert.deepEqual(plain(groups.map((group) => [group.repo, group.count])),
    [["big/project", 3], ["small/one", 1], ["tie/newer", 1], ["tie/older", 1]],
    "same repository in another case counts once; ties go to the latest merge");
  assert.equal(groups[0].first, "2025-07-04T00:00:00Z");
  assert.equal(groups[0].last, "2026-10-15T00:00:00Z");
  assert.deepEqual(plain(groups[0].prs.map((pr) => pr.number)), [11, 10, 12], "newest merge first");
  assert.deepEqual(plain(groupByRepo([])), []);
  const map = byRepo({ prs });
  assert.equal(map.get("big/project").count, 3);
  assert.equal(map.get("tie/older").last, "2026-02-01T00:00:00Z");
});

test("the summary has a since date only when every PR was fetched", () => {
  const items = [
    item("a/one", 1, "2024-05-01T00:00:00Z"), item("a/one", 2, "2026-12-01T00:00:00Z"),
    item("b/two", 3, "2026-06-01T00:00:00Z"), item("c/three", 4, "2026-07-01T00:00:00Z"),
    item("d/four", 5, "2026-08-01T00:00:00Z"),
  ];
  const complete = summarize(parseSearch({ total_count: 5, items }));
  assert.deepEqual(plain({ ...complete, groups: undefined, top: complete.top.map((group) => group.repo) }), {
    total: 5, shown: 5, projects: 4, complete: true, since: "2024-05-01T00:00:00Z", top: ["a/one", "d/four", "c/three"],
  });
  const capped = summarize(parseSearch({ total_count: 1200, items }));
  assert.equal(capped.total, 1200);
  assert.equal(capped.shown, 5);
  assert.equal(capped.complete, false);
  assert.equal(capped.since, null, "the oldest of the latest 100 isn't the first merge");
  assert.equal(summarize(parseSearch({ total_count: 0, items: [] })).projects, 0);
});

test("API errors map to a missing user, a rate limit with its reset time, or a plain failure", () => {
  assert.deepEqual(plain(apiError(422)), { kind: "missing" }, "search answers 422 for a login it can't search");
  assert.deepEqual(plain(apiError(404)), { kind: "missing" });
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798201641" })),
    { kind: "rate", reset: 1798201641000 });
  assert.deepEqual(plain(apiError(429, {})), { kind: "rate", reset: null });
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "7", "retry-after": "30" }, NOW)),
    { kind: "rate", reset: NOW + 30000 }, "a secondary limit says when through retry-after");
  const soon = String(Math.floor(NOW / 1000) + 10);
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "7", "x-ratelimit-reset": soon, "retry-after": "60" }, NOW)),
    { kind: "rate", reset: NOW + 60000 }, "a secondary wait that outlasts the bucket's reset wins");
  const later = String(Math.floor(NOW / 1000) + 600);
  assert.deepEqual(plain(apiError(429, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": later, "retry-after": "60" }, NOW)),
    { kind: "rate", reset: Number(later) * 1000 }, "and the bucket's reset wins when it's later");
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "7" })), { kind: "failed", status: 403 });
  assert.deepEqual(plain(apiError(500)), { kind: "failed", status: 500 });
});

test("load asks once per session and keeps the answer in sessionStorage", async () => {
  const storage = memoryStorage();
  const fetch = fakeFetch([{ status: 200, body: { total_count: 1, items: [item("a/one", 1, "2026-12-01T00:00:00Z")] } }]);
  const first = await load("Octocat", { fetch, storage, now: NOW });
  assert.equal(first.total, 1);
  assert.equal(first.login, "Octocat");
  assert.ok(storage.map.has("radar-history:octocat"), "cached under the lowercased login");
  const again = await load("octocat", { fetch, storage, now: NOW + 30 * 60 * 1000 });
  assert.equal(again.prs[0].repo, "a/one");
  assert.equal(fetch.calls.length, 1, "the second lookup in the hour is served from the cache");
  assert.equal(new URL(fetch.calls[0]).searchParams.get("q"), query("Octocat"));
});

test("load refetches after an hour and reports each kind of failure without caching it", async () => {
  const storage = memoryStorage();
  storage.setItem("radar-history:octocat", JSON.stringify({ at: NOW - 2 * 60 * 60 * 1000, login: "octocat", total: 9, prs: [] }));
  const reset = String(Math.floor(NOW / 1000) + 60);
  const fetch = fakeFetch([
    { status: 403, headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": reset }, body: {} },
    { status: 422, body: { message: "Validation Failed" } },
    new Error("offline"),
    { status: 502, body: {} },
    { status: 200, body: { total_count: 0, items: [] } },
  ]);
  const failures = [];
  for (let i = 0; i < 4; i += 1) {
    await assert.rejects(load("octocat", { fetch, storage, now: NOW }), (error) => {
      assert.ok(error instanceof HistoryError);
      failures.push(plain(error.info));
      return true;
    });
  }
  assert.deepEqual(failures, [
    { kind: "rate", reset: Number(reset) * 1000 }, { kind: "missing" }, { kind: "network" }, { kind: "failed", status: 502 },
  ]);
  const fresh = await load("octocat", { fetch, storage, now: NOW });
  assert.equal(fresh.total, 0, "nothing failed was cached, so the next try asks again");
  assert.equal(fetch.calls.length, 5);
});

test("stars for a few projects come from one repository search, cached per project", async () => {
  const url = new URL(reposUrl(["a/one", "b/two"]));
  assert.equal(url.pathname, "/search/repositories");
  assert.equal(url.searchParams.get("q"), "repo:a/one repo:b/two");
  assert.equal(reposUrl([]), "");
  const long = new URL(reposUrl(Array.from({ length: 30 }, (_, i) => `an-owner/a-long-repository-name-${i}`)));
  assert.ok(long.searchParams.get("q").length <= 250);
  assert.deepEqual(plain(parseRepos({ items: [{ full_name: "A/One", stargazers_count: 1200, language: "Go" }] })),
    { "a/one": { name: "A/One", stars: 1200, language: "Go" } });

  const storage = memoryStorage();
  const fetch = fakeFetch([
    { status: 200, body: { items: [{ full_name: "a/one", stargazers_count: 1200, language: "Go" }] } },
    { status: 403, headers: { "x-ratelimit-remaining": "0" }, body: {} },
  ]);
  const found = await loadRepos(["a/one", "gone/repo"], { fetch, storage, now: NOW });
  assert.deepEqual(plain(found), { "a/one": { name: "a/one", stars: 1200, language: "Go" } });
  const cachedOnly = await loadRepos(["a/one", "gone/repo"], { fetch, storage, now: NOW + 1000 });
  assert.equal(cachedOnly["a/one"].stars, 1200);
  assert.equal(fetch.calls.length, 1, "a project the search didn't return is remembered too, so nothing is asked twice");
  const limited = await loadRepos(["a/one", "new/one"], { fetch, storage, now: NOW + 2000 });
  assert.deepEqual(Object.keys(limited), ["a/one"], "a rate-limited request falls back to the cache");
});

test("the module only talks to GitHub and never sends a token", () => {
  const source = read("../site/assets/history.js");
  const urls = [...source.matchAll(/https?:\/\/[^\s"'`)]+/g)].map((match) => match[0]);
  assert.ok(urls.length > 0);
  for (const url of urls) assert.match(url, /^https:\/\/(api\.)?github\.com(\/|$)/, url);
  assert.doesNotMatch(source, /Authorization|access_token|innerHTML/);
});
