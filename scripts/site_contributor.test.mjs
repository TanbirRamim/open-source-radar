import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const source = readFileSync(new URL("../site/assets/contributor.js", import.meta.url), "utf8");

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
const context = { window: { RadarI18n: i18n } };
vm.runInNewContext(source, context);
const { validUsername, groupByRepo, radarRepos, onRadar, summaryText, formatRange } = context.window.RadarContributor;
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

test("accepts real GitHub usernames", () => {
  for (const name of ["a", "umesh", "7", "octocat", "user1234", "umesh-pal", "a-b-c"]) {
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
    "a b", " a", "a ", "a_b", "a.b", "@umesh", "<script>",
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
    number: 11, title: "PR 11", url: "https://github.com/Big/Project/pull/11",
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
    repo: "only/one", count: 1, first: "2026-01-02T03:04:05Z", last: "2026-01-02T03:04:05Z",
    prs: [{ number: 7, title: "PR 7", url: "https://github.com/only/one/pull/7" }],
  }]);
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
  const script = readFileSync(new URL("../site/assets/contributor.js", import.meta.url), "utf8");
  assert.match(script, /fetch\("\.\.\/data\/listed\.json"/);
  assert.doesNotMatch(script, /fetch\("\.\.\/data\/issues\.json"/);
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

test("the page has containers for the summary and project list", () => {
  const html = readFileSync(new URL("../site/contributor/index.html", import.meta.url), "utf8");
  assert.match(html, /id="contributor-results"/);
  assert.match(html, /id="contributor-summary"/);
  assert.match(html, /id="contributor-projects"/);
});

// ---- render(): the list itself, with a tiny stand-in for the DOM ----

class El {
  constructor(tag) { this.tag = tag; this.children = []; this.hidden = false; this.textContent = ""; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren() { this.children = []; }
  all(tag) { return this.children.flatMap((c) => [...(c.tag === tag ? [c] : []), ...c.all(tag)]); }
}

function page() {
  const ids = { "contributor-results": new El("section"), "contributor-summary": new El("p"), "contributor-projects": new El("ol") };
  ids["contributor-results"].hidden = true;
  const document = { getElementById: (id) => ids[id] || null, createElement: (tag) => new El(tag) };
  const ctx = { window: { RadarI18n: i18n }, document, location: { search: "" }, URLSearchParams };
  vm.runInNewContext(source, ctx);
  return { render: ctx.window.RadarContributor.render, ids };
}

test("render puts an On Radar chip on listed projects, linking to /?repo= with Radar's spelling", () => {
  const { render, ids } = page();
  const listing = radarRepos({ repositories: { "A/One": {} } });
  render([
    item("a/one", 1, "2026-01-05T00:00:00Z"),
    item("b/two", 2, "2026-02-01T00:00:00Z"),
  ], listing);
  const list = ids["contributor-projects"];
  const chips = list.all("a").filter((a) => String(a.className).includes("contributor-chip"));
  assert.equal(chips.length, 1, "only the project Radar lists gets a chip");
  assert.equal(chips[0].textContent, "On Radar");
  assert.equal(chips[0].href, "../?repo=A%2FOne");
  // Rows are sorted by PR count, then latest close: b/two is first and a/one is second.
  const headFor = (repo) => list.children.find((row) => row.children[0].children[0].textContent === repo).children[0];
  assert.deepEqual(headFor("a/one").children.map((child) => child.className || child.tag),
    ["contributor-repo", "tag tag-online contributor-chip", "contributor-count", "contributor-range"]);
  assert.equal(headFor("b/two").all("a").filter((a) => String(a.className).includes("contributor-chip")).length, 0);

  // Without a listing (data/listed.json not loaded yet) no chips are drawn.
  render([item("a/one", 1, "2026-01-05T00:00:00Z")]);
  assert.equal(list.all("a").filter((a) => String(a.className).includes("contributor-chip")).length, 0);
});

test("render shows one row per project with safe links, and hides the section when there is nothing", () => {
  const { render, ids } = page();
  render([
    item("a/one", 1, "2026-01-05T00:00:00Z"),
    item("a/one", 2, "2026-03-05T00:00:00Z"),
    item("b/two", 3, "2026-02-01T00:00:00Z", { html_url: "javascript:alert(1)" }),
  ]);
  const list = ids["contributor-projects"];
  assert.equal(ids["contributor-results"].hidden, false);
  assert.equal(ids["contributor-summary"].textContent, "3 merged PRs in 2 projects since January 2026");
  assert.equal(list.children.length, 2);
  const hrefs = list.all("a").map((a) => a.href);
  assert.deepEqual(hrefs, [
    "https://github.com/a/one",
    "https://github.com/a/one/pull/2",
    "https://github.com/a/one/pull/1",
    "https://github.com/b/two",
    "https://github.com/b/two/pull/3",
  ]);
  for (const a of list.all("a")) assert.equal(a.rel, "noopener noreferrer");

  render([]);
  assert.equal(list.children.length, 0);
  assert.equal(ids["contributor-results"].hidden, true);
  assert.equal(ids["contributor-summary"].textContent, "");
});
