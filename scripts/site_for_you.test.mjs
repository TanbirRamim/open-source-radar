import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const context = { window: {}, URL, Intl };
vm.runInNewContext(read("../site/assets/pick.js"), context);
vm.runInNewContext(read("../site/assets/history.js"), context);
vm.runInNewContext(read("../site/assets/for-you.js"), context);
const {
  parseUsername, slimRepo, buildProfile, rankIssues, rankKnown, filterPicks, parseOnly, groupPicks, offerHelpWanted, whyParts, apiError, shareUrl, isGenericTopic,
  isMetaIssue, decideMode, parseMode, modeSettings, monthLabel, sinceLabel,
} = context.window.RadarForYou;
const history = context.window.RadarHistory;
const pick = context.window.RadarPick;
const { mergeHealth } = pick;
// Values made inside the vm have their own Array/Object prototypes, so compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));

const NOW = Date.parse("2026-12-25T12:00:00Z");
const daysAgo = (days) => new Date(NOW - days * 86400000).toISOString();
const own = (name, language, overrides = {}) => ({
  name: `me/${name}`, language, topics: [], fork: false, archived: false, pushed: daysAgo(10), ...overrides,
});
const fast = { merged_in_window: 5, created_in_window: 6, median_time_to_merge_hours: 40, capped: false };
const stalled = { merged_in_window: 0, created_in_window: 9, median_time_to_merge_hours: null, capped: false };
// Nobody of four people got in: too thin for a word about it on a card, but nothing to recommend.
const noneYet = { ...stalled, rules: 3, outside_openers: 4, outside_authors: 0, typical_merge_hours: null };
const repo = (language, overrides = {}) => ({
  language, topics: [], stars: 500, url: "https://github.com/x/y", external_prs: fast, contributing: "CONTRIBUTING.md",
  policy: {}, ...overrides,
});
const issue = (name, overrides = {}) => ({
  repo: name, number: 1, title: "Fix it", url: `https://github.com/${name}/issues/1`, level: "beginner",
  created: "2026-12-20", updated: "2026-12-22", comments: 0, maintainer_replied: false, closed_pr: false, labels: [],
  ...overrides,
});

test("parses usernames, @handles and profile URLs, and rejects anything else", () => {
  assert.equal(parseUsername(" octocat "), "octocat");
  assert.equal(parseUsername("@TanbirRamim"), "TanbirRamim");
  assert.equal(parseUsername("https://github.com/sindresorhus?tab=repositories"), "sindresorhus");
  assert.equal(parseUsername("github.com/some-user/"), "some-user");
  assert.equal(parseUsername("-leading"), "");
  assert.equal(parseUsername("double--hyphen"), "");
  assert.equal(parseUsername("a".repeat(40)), "");
  assert.equal(parseUsername("<script>"), "");
  assert.equal(parseUsername(""), "");
});

test("slimRepo keeps only what the profile needs", () => {
  const slim = slimRepo({
    full_name: "me/app", language: "Go", topics: ["cli"], fork: false, archived: true, pushed_at: "2026-12-01T00:00:00Z",
    owner: { login: "me" }, description: "dropped", stargazers_count: 4,
  });
  assert.deepEqual(plain(slim), { name: "me/app", language: "Go", topics: ["cli"], fork: false, archived: true, pushed: "2026-12-01T00:00:00Z" });
});

test("recent repos count more than old ones, and forks barely count", () => {
  const profile = buildProfile([
    own("a", "Python", { pushed: daysAgo(500) }),
    own("b", "Python", { pushed: daysAgo(500) }),
    own("c", "TypeScript"),
    own("d", "Rust", { fork: true }),
    own("e", "Rust", { fork: true }),
    own("f", null),
  ], [], { now: NOW });
  const names = profile.languages.map((entry) => entry.name);
  assert.deepEqual(plain(names), ["TypeScript", "Python", "Rust"]);
  const rust = profile.languages.find((entry) => entry.name === "Rust");
  assert.equal(rust.repos, 0, "forks are not counted as repos you write");
  assert.ok(Math.abs(profile.languages.reduce((sum, entry) => sum + entry.share, 0) - 1) < 1e-9);
});

test("stars add a little weight and generic topics are ignored", () => {
  const profile = buildProfile(
    [own("a", "Go", { topics: ["cli", "hacktoberfest", "good-first-issue", "hacktoberfest2023"] })],
    [{ name: "Other/Thing", language: "Elixir", topics: ["phoenix"], fork: false, archived: false, pushed: null }],
    { now: NOW },
  );
  assert.deepEqual(plain(profile.languages.map((entry) => [entry.name, entry.repos, entry.starred])), [["Go", 1, 0], ["Elixir", 0, 1]]);
  assert.deepEqual(plain(profile.topics), ["cli", "phoenix"]);
  assert.ok(profile.starred.has("other/thing"));
  assert.ok(isGenericTopic("hacktoberfest-2024"));
  assert.ok(!isGenericTopic("cli"));
});

function data(entries) {
  const out = { issues: [], repositories: {} };
  for (const [name, repoData, issueOverrides = {}] of entries) {
    out.repositories[name] = repoData;
    out.issues.push(issue(name, issueOverrides));
  }
  return out;
}

test("ranks by language first, then topics, and skips the user's own and stalled projects", () => {
  const profile = buildProfile(
    [own("a", "TypeScript", { topics: ["cli", "terminal"] }), own("b", "TypeScript"), own("c", "Python")],
    [],
    { now: NOW, login: "me" },
  );
  const radarData = data([
    ["x/py", repo("Python")],
    ["x/ts", repo("TypeScript")],
    ["x/ts-cli", repo("TypeScript", { topics: ["cli"] })],
    ["x/go-cli", repo("Go", { topics: ["cli", "terminal"] })],
    ["x/go-one-topic", repo("Go", { topics: ["terminal"] })],
    ["x/java", repo("Java")],
    ["x/stalled", repo("TypeScript", { external_prs: stalled })],
    ["x/none-yet", repo("TypeScript", { external_prs: noneYet })],
    ["me/own", repo("TypeScript")],
  ]);
  const picks = rankIssues(radarData, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((pick) => pick.issue.repo)), ["x/ts-cli", "x/ts", "x/py", "x/go-cli"]);
  assert.deepEqual(plain(picks[3].topics), ["cli", "terminal"], "a topic-only match needs two shared topics");
  assert.equal(picks[3].language, null);
});

test("only beginner issues, no 20-comment threads, one per project, and hidden projects stay hidden", () => {
  const profile = buildProfile([own("a", "Rust")], [], { now: NOW });
  const radarData = data([["x/one", repo("Rust")], ["x/two", repo("Rust")]]);
  radarData.issues.push(issue("x/one", { number: 2, created: "2026-12-24", url: "https://github.com/x/one/issues/2" }));
  radarData.issues.push(issue("x/two", { number: 3, level: "help-wanted" }));
  radarData.issues.push(issue("x/one", { number: 4, created: "2026-12-25", comments: 25, url: "https://github.com/x/one/issues/4" }));
  const picks = rankIssues(radarData, profile, { now: NOW, pick, hidden: new Set(["x/two"]) });
  assert.deepEqual(plain(picks.map((pick) => [pick.issue.repo, pick.issue.number])), [["x/one", 2]]);
});

test("a project whose team takes you in first is in neither list, however well it matches", () => {
  const profile = buildProfile([own("a", "Rust")], [], { now: NOW });
  const radarData = data([["x/open", repo("Rust")], ["x/team", repo("Rust", { pr_access: "team" })]]);
  const names = (matches) => plain(matches.map((match) => match.issue.repo));
  assert.deepEqual(names(rankIssues(radarData, profile, { now: NOW, pick })), ["x/open"]);
  assert.deepEqual(names(rankIssues(radarData, profile, { now: NOW, pick, levels: ["beginner", "help-wanted"] })), ["x/open"]);
  const known = new Map(["x/open", "x/team"].map((name) => [name, { count: 2, last: "2026-12-01T00:00:00Z" }]));
  assert.deepEqual(names(rankKnown(radarData, known, profile, { now: NOW, pick })), ["x/open"]);
});

test("a dropped language is left out, even for starred projects, and related languages still match", () => {
  const profile = buildProfile(
    [own("a", "TypeScript"), own("b", "Python")],
    [{ name: "x/starred-py", language: "Python", topics: [], fork: false, archived: false, pushed: null }],
    { now: NOW },
  );
  const radarData = data([["x/js", repo("JavaScript")], ["x/py", repo("Python")], ["x/starred-py", repo("Python")]]);
  const all = rankIssues(radarData, profile, { now: NOW, pick });
  assert.equal(all[0].issue.repo, "x/starred-py", "a starred project gets a boost");
  const js = all.find((pick) => pick.issue.repo === "x/js");
  assert.equal(js.language.related, "TypeScript");
  const withoutPython = rankIssues(radarData, profile, { now: NOW, pick, skip: new Set(["Python"]) });
  assert.deepEqual(plain(withoutPython.map((pick) => pick.issue.repo)), ["x/js"]);
  const withoutTs = rankIssues(radarData, profile, { now: NOW, pick, skip: new Set(["TypeScript", "Python"]) });
  assert.deepEqual(plain(withoutTs), [], "JavaScript no longer matches once TypeScript is dropped too");
});

test("tracker, umbrella and roadmap issues are not picks, but a task that mentions one is", () => {
  for (const title of [
    "Contributor tracker: 59 scoped issues from the 2026-11-04 deep review",
    "[Tracking] Port the CLI to clap 4",
    "[TRACKER] Community contributors tasks",
    "[Tracking Issue] Integration with big data ecosystem",
    "Tracking issue: Rust gRPC",
    "Clang/LLVM tracking issue",
    "Meta issue for symlink failures on Debian",
    "Meta: docs cleanup",
    "Hacktoberfest Umbrella Issue",
    "Release dependency management improvements umbrella",
    "[Epic] Requested 3D formats",
    "Epic: offline mode",
    "Roadmap and ideas for Molly.jl development",
    "kew roadmap: \"Project Joy\"",
    "Checklist: v2 release",
    "Product addition (tracker)",
    "List of formats planning to add support",
    ":pushpin: [Tracking] Translations",
    "📌 Umbrella issue: accessibility",
  ]) assert.ok(isMetaIssue(title), title);
  for (const title of [
    "Fix tracker crash",
    "Tracker crashes on empty input",
    "[Bug] Exodus app shows the wrong tracker's number",
    "Backticks on Roadmap on landing page are messed up",
    "Add a checklist to the PR template",
    "Meta tags missing on the docs site",
    "Epic-games launcher detection fails",
    "Track widget rebuild counts",
    "Tracking openrocket in downstream package ecosystem",
    "[Task] Establish performance baselines and optimization tracking",
    "Fix 2 issues in the parser",
    "openstack_sd_config: be able to pass a list of regions",
    "List of supported languages is out of date",
    "Topic Tracker: Topic Segmentation & Indexing",
    "",
  ]) assert.ok(!isMetaIssue(title), title);

  const profile = buildProfile([own("a", "TypeScript")], [], { now: NOW });
  const radarData = data([
    ["x/one", repo("TypeScript"), { title: "Contributor tracker: 59 scoped issues from the deep review", created: "2026-12-24" }],
    ["x/two", repo("TypeScript"), { title: "[Tracking] Everything for v2" }],
  ]);
  radarData.issues.push(issue("x/one", { number: 2, title: "Fix tracker crash", url: "https://github.com/x/one/issues/2" }));
  const picks = rankIssues(radarData, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((match) => [match.issue.repo, match.issue.number])), [["x/one", 2]],
    "the tracker is skipped, the real task in the same project is picked, and a tracker-only project drops out");
});

test("quick filters intersect across languages without changing rank or the input", () => {
  const picks = [
    { issue: { labels: ["kind/documentation"], comments: 0 }, repo: { language: "Go", stars: 999 } },
    { issue: { labels: ["docs"], comments: 1 }, repo: { language: "Python", stars: 2 } },
    { issue: { labels: ["bug"], comments: 0 }, repo: { language: "Go", stars: 1000 } },
    { issue: { labels: ["docs"] }, repo: { language: "Python" } },
  ];
  const apply = (...keys) => filterPicks(picks, new Set(keys), pick);
  assert.deepEqual(apply("docs"), [picks[0], picks[1], picks[3]]);
  assert.deepEqual(apply("quiet"), [picks[0], picks[2]]);
  assert.deepEqual(apply("small"), [picks[0], picks[1]]);
  assert.deepEqual(apply("docs", "quiet", "small"), [picks[0]]);
  assert.deepEqual(apply(), picks);
  assert.equal(picks.length, 4);
});

test("a share link restores only recognized quick filters alongside languages and mode", () => {
  const base = "https://example.com/for-you/?only=small";
  const only = parseOnly("quiet,unknown,docs,quiet");
  const params = new URL(shareUrl(base, "octocat", ["Go"], "next", only)).searchParams;
  assert.equal(params.get("only"), "docs,quiet");
  assert.deepEqual([...parseOnly(params.get("only"))], ["docs", "quiet"]);
  assert.equal(params.get("skip"), "Go");
  assert.equal(params.get("mode"), "next");
  assert.equal(new URL(shareUrl(base, "octocat", [], null, parseOnly(null))).searchParams.has("only"), false);
});

test("groups follow the user's languages, with topic-only matches last", () => {
  const profile = buildProfile(
    [own("a", "Python", { topics: ["cli", "tui"] }), own("b", "Python"), own("c", "Go")],
    [],
    { now: NOW },
  );
  const radarData = data([
    ["x/go", repo("Go")], ["x/py", repo("Python")], ["x/py2", repo("Python")], ["x/rust-cli", repo("Rust", { topics: ["cli", "tui"] })],
    ["x/notebook", repo("Jupyter Notebook", { stars: 5000 })],
  ]);
  const groups = groupPicks(rankIssues(radarData, profile, { now: NOW, pick }));
  assert.deepEqual(
    plain(groups.map((group) => [group.language, group.picks.length])),
    [["Python", 2], ["Go", 1], ["Jupyter Notebook", 1], [null, 1]],
    "languages you write first, then close relatives, then topic-only matches",
  );
});

test("the why line says what matched and how fast the project merges", () => {
  const profile = buildProfile(
    [own("a", "TypeScript", { topics: ["cli", "terminal"] }), own("b", "TypeScript")],
    [{ name: "x/ts", language: "Go", topics: [], fork: false, archived: false, pushed: null }],
    { now: NOW },
  );
  const radarData = data([["x/ts", repo("TypeScript", { topics: ["cli", "terminal", "tui"] })]]);
  const [match] = rankIssues(radarData, profile, { now: NOW, pick });
  const parts = whyParts(match, mergeHealth);
  assert.deepEqual(plain(parts.map((part) => part.key)), ["forYou.whyLanguage", "forYou.whyStarred", "forYou.whyTopics"]);
  assert.deepEqual(plain(parts[0].values), { language: "TypeScript", count: 2, n: 2 });
  assert.equal(parts[2].values.topics, "cli, terminal");

  const languageOnly = { ...match, starred: false, topics: [] };
  const speed = whyParts(languageOnly, mergeHealth);
  assert.deepEqual(plain(speed.map((part) => part.key)), ["forYou.whyLanguage", "forYou.whyMergeDays"]);
  assert.equal(speed[1].values.count, 2);
  const sameDay = whyParts({ ...languageOnly, repo: repo("TypeScript", { external_prs: { ...fast, median_time_to_merge_hours: 5 } }) }, mergeHealth);
  assert.equal(sameDay[1].key, "forYou.whyMergeDay");
});

test("a related-language or starred-language match says so", () => {
  const profile = buildProfile([own("a", "TypeScript")], [
    { name: "o/a", language: "Ruby", topics: [], fork: false, archived: false, pushed: null },
  ], { now: NOW });
  const radarData = data([["x/js", repo("JavaScript", { external_prs: null })], ["x/rb", repo("Ruby", { external_prs: null })]]);
  const picks = rankIssues(radarData, profile, { now: NOW, pick });
  const byRepo = Object.fromEntries(picks.map((pick) => [pick.issue.repo, whyParts(pick, mergeHealth)]));
  assert.deepEqual(plain(byRepo["x/js"][0].values), { language: "JavaScript", related: "TypeScript" });
  assert.equal(byRepo["x/rb"][0].key, "forYou.whyStarredLanguage");
});

test("GitHub errors map to rate limit, missing user or a plain failure", () => {
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798201641" })),
    { kind: "rate", reset: 1798201641000 });
  assert.equal(apiError(429, {}).kind, "rate");
  assert.equal(apiError(404).kind, "missing");
  assert.deepEqual(plain(apiError(403, { "x-ratelimit-remaining": "12" })), { kind: "failed", status: 403 });
  assert.equal(apiError(500).kind, "failed");
});

test("the share link carries the username and any dropped languages, nothing else", () => {
  const base = "https://radar.tanbirramim.com/for-you/?u=old#x";
  assert.equal(shareUrl(base, "octocat"), "https://radar.tanbirramim.com/for-you/?u=octocat");
  assert.equal(
    shareUrl(base, "octocat", new Set(["Shell", "C++"])),
    "https://radar.tanbirramim.com/for-you/?u=octocat&skip=C%2B%2B%2CShell",
  );
});

test("with starred repos left out, a language only the stars had is gone and the link says stars=0", () => {
  const repos = [own("a", "Go", { topics: ["cli"] })];
  const starred = [{ name: "Other/Thing", language: "Elixir", topics: ["phoenix"], fork: false, archived: false, pushed: null }];
  const listed = data([["someone/elixir", repo("Elixir")], ["other/thing", repo("Rust")], ["someone/go", repo("Go")]]);
  const names = (profile) => plain(rankIssues(listed, profile, { now: NOW, pick }).map((match) => match.issue.repo)).sort();
  const everything = buildProfile(repos, starred, { now: NOW });
  const ownOnly = buildProfile(repos, [], { now: NOW });
  assert.deepEqual(plain(everything.languages.map((entry) => entry.name)), ["Go", "Elixir"]);
  assert.deepEqual(plain(ownOnly.languages.map((entry) => entry.name)), ["Go"]);
  assert.deepEqual(plain(ownOnly.topics), ["cli"]);
  assert.deepEqual(names(everything), ["other/thing", "someone/elixir", "someone/go"]);
  assert.deepEqual(names(ownOnly), ["someone/go"], "a project they starred isn't a pick for that alone either");

  const base = "https://radar.tanbirramim.com/for-you/?u=old&stars=0#x";
  assert.equal(shareUrl(base, "octocat"), "https://radar.tanbirramim.com/for-you/?u=octocat", "on is the default and adds nothing");
  assert.equal(shareUrl(base, "octocat", ["Go"], "next", new Set(), false),
    "https://radar.tanbirramim.com/for-you/?u=octocat&skip=Go&mode=next&stars=0");
});

test("a link with stars=0 starts without the starred repos, and a remembered lookup keeps the choice", () => {
  const { initialLookup, loadRemembered, saveRemembered } = context.window.RadarForYou;
  const counted = (query, remembered = null) => initialLookup(new URLSearchParams(query), remembered).includeStarred;
  assert.equal(counted("u=octocat"), true);
  assert.equal(counted("u=octocat&stars=0"), false);
  assert.equal(counted("u=octocat&stars=1"), true);
  // What shareUrl writes is what the page reads back.
  assert.equal(counted(new URL(shareUrl("https://example.com/for-you/", "octocat", [], null, new Set(), false)).search), false);

  const storage = memoryStorage();
  saveRemembered(storage, "octocat", ["Shell"], true, false);
  const remembered = loadRemembered(storage);
  assert.deepEqual(plain(remembered), { login: "octocat", skip: ["Shell"], includeStarred: false });
  assert.equal(initialLookup(new URLSearchParams(), remembered).includeStarred, false);
  assert.equal(counted("u=OctoCat", remembered), false, "the bare link of the same account");
  assert.equal(counted("u=octocat&stars=1", remembered), true, "the link decides when it says something");
  assert.equal(counted("u=another", remembered), true, "somebody else's link starts with the stars in");
  saveRemembered(storage, "octocat", ["Shell"], true);
  assert.equal(storage.getItem("radar-for-you-user"), '{"login":"octocat","skip":["Shell"]}', "nothing extra is kept for the default");
});

test("the page only talks to GitHub and its own data file", () => {
  const source = read("../site/assets/for-you.js");
  const urls = [...source.matchAll(/https?:\/\/[^\s"'`)]+/g)].map((match) => match[0]);
  // Owner logos are images from GitHub's avatar host; everything fetched is api.github.com or our data.
  for (const url of urls) assert.match(url, /^https:\/\/((api\.)?github\.com|avatars\.githubusercontent\.com)(\/|$)/, url);
  assert.match(source, /fetch\("\.\.\/data\/issues\.json"/);
  assert.doesNotMatch(source, /Authorization|access_token/);
});

function memoryStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  const writes = [];
  return {
    writes,
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => { writes.push([key, value]); values.set(key, value); },
    removeItem: (key) => { writes.push([key]); values.delete(key); },
  };
}

test("remembering a lookup requires opt-in and unticking removes it", () => {
  const { loadRemembered, saveRemembered, forgetRemembered } = context.window.RadarForYou;
  const storage = memoryStorage();
  assert.equal(loadRemembered(storage), null);
  saveRemembered(storage, "octocat", ["Shell"]);
  saveRemembered(storage, "octocat", ["Shell"], false);
  assert.deepEqual(storage.writes, []);
  saveRemembered(storage, "@octocat", ["Shell", "C++", "Shell"], true);
  assert.deepEqual(plain(loadRemembered(storage)), { login: "octocat", skip: ["C++", "Shell"], includeStarred: true });
  assert.equal(storage.writes[0][0], "radar-for-you-user");
  forgetRemembered(storage);
  assert.equal(loadRemembered(storage), null);
});

test("remembered lookups tolerate blocked or malformed storage", () => {
  const { loadRemembered, saveRemembered, forgetRemembered } = context.window.RadarForYou;
  const broken = {
    getItem() { throw new Error("blocked"); },
    setItem() { throw new Error("blocked"); },
    removeItem() { throw new Error("blocked"); },
  };
  for (const raw of ["{broken", "null", "[]", '{"login":"<bad>"}']) {
    assert.equal(loadRemembered(memoryStorage({ "radar-for-you-user": raw })), null);
  }
  assert.deepEqual(plain(loadRemembered(memoryStorage({
    "radar-for-you-user": '{"login":"@octocat","skip":[" Shell ","Shell",null,42,""]}',
  }))), { login: "octocat", skip: ["Shell"], includeStarred: true });
  assert.equal(loadRemembered(broken), null);
  assert.doesNotThrow(() => saveRemembered(broken, "octocat", [], true));
  assert.doesNotThrow(() => forgetRemembered(broken));
  const storage = memoryStorage();
  saveRemembered(storage, "<bad>", [], true);
  assert.deepEqual(storage.writes, []);
});

test("a URL username takes precedence over a remembered lookup", () => {
  const { initialLookup } = context.window.RadarForYou;
  const remembered = { login: "octocat", skip: ["Shell"] };
  assert.deepEqual(plain(initialLookup(new URLSearchParams(), remembered)), remembered);
  assert.deepEqual(plain(initialLookup(new URLSearchParams("u=another&skip=C%2B%2B%2C+Shell"), remembered)),
    { login: "another", skip: ["C++", "Shell"], includeStarred: true });
  assert.equal(initialLookup(new URLSearchParams("u="), remembered), null);
  assert.equal(initialLookup(new URLSearchParams("u=%3Cbad%3E"), remembered), null);
  assert.equal(initialLookup(new URLSearchParams(), null), null);
});

// ---- Already starred: no star line -------------------------------------------------------------

// The real helpers from site.js, which every page loads before its own script.
function radarChrome() {
  const window = { __radarChromeNoRun: true };
  vm.runInNewContext(read("../site/assets/site.js"), { window, URLSearchParams, Intl });
  return window.RadarChrome;
}
const starsOf = (...names) => names.map((full_name) => slimRepo({ full_name, language: "Python" }));

test("looking up your own account that has starred Radar turns both star lines off", () => {
  const { noteStarred } = context.window.RadarForYou;
  const chrome = radarChrome();
  // GitHub spells the name with capitals; the profile keeps names in lower case.
  const fan = buildProfile([own("octocat/site", "Go")], starsOf("rust-lang/rust", "TanbirRamim/open-source-radar"), { now: NOW, login: "octocat" });
  const storage = memoryStorage();
  assert.equal(noteStarred(fan, true, storage, chrome), true);
  assert.equal(chrome.claimStarNudge(storage), false, "no note on /issues/ after a save");
  assert.equal(chrome.claimStarNudge(storage, "merged"), false, "no line at a merge");
  // What stays on the device is what a shown line leaves. It doesn't name the account, but it does stay,
  // so the privacy note under the form says so, in every language that has the page.
  assert.deepEqual(storage.writes, [["radar-star-nudge", "shown"], ["radar-star-merged", "shown"]]);
});

test("the privacy note says that the starred check leaves something in the browser", () => {
  const note = (source) => source.match(/"forYou\.privacy": "((?:[^"\\]|\\.)*)"/)?.[1];
  const english = note(read("../site/assets/i18n.js"));
  assert.match(english, / If the account you look up has starred Radar, this browser keeps a note not to ask for a star\.$/);
  const shown = read("../site/for-you/index.html").match(/data-i18n="forYou\.privacy">([^<]+)</)[1].replace(/\s+/g, " ").trim();
  assert.equal(shown, english);
  // The locales that have the page say it as well.
  assert.match(note(read("../site/assets/i18n/es.js")), /este navegador guarda una nota para no pedírtela\.$/);
  assert.match(note(read("../site/assets/i18n/hi.js")), /यह ब्राउज़र एक नोट रखता है, ताकि आपसे स्टार न माँगा जाए।$/);
});

test("a shared link to someone else's picks, or an account that hasn't starred Radar, changes nothing", () => {
  const { noteStarred } = context.window.RadarForYou;
  const chrome = radarChrome();
  const fan = buildProfile([], starsOf("TanbirRamim/open-source-radar"), { now: NOW, login: "octocat" });
  const shared = memoryStorage();
  assert.equal(noteStarred(fan, false, shared, chrome), false);
  assert.deepEqual(shared.writes, []);
  assert.equal(chrome.claimStarNudge(shared, "merged"), true, "the person who opened the link is still asked once");

  // A fork or a repository with a longer name is not Radar.
  for (const stars of [[], starsOf("rust-lang/rust"), starsOf("someone/open-source-radar", "tanbirramim/open-source-radar-notes")]) {
    const storage = memoryStorage();
    assert.equal(noteStarred(buildProfile([], stars, { now: NOW, login: "octocat" }), true, storage, chrome), false);
    assert.deepEqual(storage.writes, []);
  }
  // No site.js or blocked storage: nothing to remember, and no error.
  assert.equal(noteStarred(fan, true, memoryStorage(), undefined), false);
  assert.equal(noteStarred(fan, true, null, chrome), false);
  assert.equal(noteStarred(fan, true, { getItem() { throw new Error("blocked"); } }, chrome), false);
  assert.equal(noteStarred(null, true, memoryStorage(), chrome), false);
});

test("the page checks the stars it already fetched, and only for the visitor's own lookup", () => {
  const source = read("../site/assets/for-you.js");
  // Own means typed into the form, remembered on this device, or the login the tracker knows.
  // A bare ?u= link is someone else's picks until one of those says otherwise.
  assert.match(source, /run\(login, \{[^}]*rememberResult: true[^}]*\}\)/, "typed into the form");
  assert.match(source, /const own = Boolean\(remembered\) && [^\n]+\n\s+run\(initial\.login, \{[^}]*rememberResult: own[^}]*\}\)/, "remembered");
  assert.match(source, /const ownLookup = rememberResult \|\| trackerLogin\?\.toLowerCase\(\) === String\(entry\.login\)\.toLowerCase\(\);/);
  assert.match(source, /const trackerLogin = window\.RadarChrome\?\.storedLogin\?\.\(storage\);/);
  assert.match(source, /noteStarred\(profile, ownLookup, storage, window\.RadarChrome\);/);
  // The stars are the ones the matching already asks GitHub for: the check costs no request of its own.
  assert.equal(source.match(/\/starred\?/g).length, 1);
});

// ---- Next step ---------------------------------------------------------------------------------

// English messages, read the way the page reads them (i18n.js wants a document, so give it a bare one).
const i18nContext = {
  window: {}, navigator: { language: "en" }, localStorage: { getItem: () => "en", setItem() { } }, location: { reload() { } },
  document: { documentElement: { dataset: {} }, getElementById: () => null, querySelectorAll: () => [] },
};
vm.runInNewContext(i18nSource(), i18nContext);
const { t } = i18nContext.window.RadarI18n;
const say = (parts) => parts.map((part) => t(part.key, part.values)).join(" · ");

const merged = (repo, count, last) => Array.from({ length: count }, (_, i) => ({
  repository_url: `https://api.github.com/repos/${repo}`, number: i + 1, title: `PR ${i + 1}`,
  html_url: `https://github.com/${repo}/pull/${i + 1}`, closed_at: last, pull_request: { merged_at: last },
}));
const knownFrom = (items) => history.byRepo(history.parseSearch({ total_count: items.length, items }));

test("the view follows the history: none or an organization means First issues, one merged PR means Next step", () => {
  assert.equal(decideMode(null), "first");
  assert.equal(decideMode({ total: 0, prs: [] }), "first");
  assert.equal(decideMode({ total: 1, prs: [] }), "next");
  assert.equal(decideMode({ total: 40, prs: [] }, { isOrg: true }), "first", "organizations skip history");
  assert.equal(parseMode("next"), "next");
  assert.equal(parseMode("all"), "all");
  assert.equal(parseMode("first"), "first");
  assert.equal(parseMode("everything"), null);
  assert.equal(parseMode(null), null);
});

test("each view sets which levels the language lists take and how much help wanted is lifted", () => {
  assert.deepEqual(plain(modeSettings("first", 50)), { levels: ["beginner"], known: false, levelBoost: 0 });
  assert.deepEqual(plain(modeSettings("next", 1)), { levels: ["beginner", "help-wanted"], known: true, levelBoost: 1.5 });
  assert.deepEqual(plain(modeSettings("next", 3)), { levels: ["beginner", "help-wanted"], known: true, levelBoost: 3 });
  assert.deepEqual(plain(modeSettings("all", 30)), { levels: ["beginner", "help-wanted"], known: true, levelBoost: 0 });
});

test("the override travels in the link as &mode=, and nothing else is added", () => {
  const base = "https://radar.tanbirramim.com/for-you/?u=old&mode=all#x";
  assert.equal(shareUrl(base, "octocat", [], "next"), "https://radar.tanbirramim.com/for-you/?u=octocat&mode=next");
  assert.equal(shareUrl(base, "octocat", new Set(["Go"]), "first"),
    "https://radar.tanbirramim.com/for-you/?u=octocat&skip=Go&mode=first");
  assert.equal(shareUrl(base, "octocat", [], null), "https://radar.tanbirramim.com/for-you/?u=octocat",
    "the automatic view needs no parameter");
  assert.equal(shareUrl(base, "octocat", [], "bogus"), "https://radar.tanbirramim.com/for-you/?u=octocat");
});

test("help wanted issues only join the language lists in Next step and Everything", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = data([["x/hw", repo("Go"), { level: "help-wanted" }], ["x/b", repo("Go")]]);
  const first = rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings("first") });
  assert.deepEqual(plain(first.map((match) => match.issue.repo)), ["x/b"]);
  const next = rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings("next", 1) });
  assert.deepEqual(plain(next.map((match) => match.issue.repo).sort()), ["x/b", "x/hw"]);
  assert.deepEqual(plain(rankIssues(radarData, profile, { now: NOW, pick }).map((match) => match.issue.repo)), ["x/b"],
    "the default is still beginner only, so First issues is unchanged");
});

test("with both levels, a beginner issue ranks above a help wanted one from the same project", () => {
  const profile = buildProfile([own("a", "Elixir")], [], { now: NOW, login: "me" });
  const levels = ["beginner", "help-wanted"];
  const radarData = data([["x/both", repo("Elixir"), { level: "help-wanted", number: 1 }], ["x/hw", repo("Elixir"), { level: "help-wanted" }]]);
  radarData.issues.push(issue("x/both", { number: 2 }));
  const picks = rankIssues(radarData, profile, { now: NOW, pick, levels });
  assert.deepEqual(plain(picks.map((match) => [match.issue.repo, match.issue.number, match.issue.level])),
    [["x/both", 2, "beginner"], ["x/hw", 1, "help-wanted"]]);

  const skipped = data([
    ["x/busy", repo("Elixir"), { level: "help-wanted", comments: 20 }],
    ["x/stalled", repo("Elixir", { external_prs: stalled }), { level: "help-wanted" }],
  ]);
  assert.equal(rankIssues(skipped, profile, { now: NOW, pick, levels }).length, 0, "busy threads and stalled projects stay out");
});

test("only groups with fewer than three beginner picks offer help wanted issues", () => {
  const profile = buildProfile([own("a", "Go"), own("b", "Go"), own("c", "Go"), own("d", "Elixir"), own("e", "Elixir"), own("f", "Zig")],
    [], { now: NOW, login: "me" });
  const hw = { level: "help-wanted" };
  const radarData = data([
    ["x/go1", repo("Go")], ["x/go2", repo("Go")], ["x/go3", repo("Go")], ["x/go-hw", repo("Go"), hw],
    ["x/ex", repo("Elixir")], ["x/ex-hw", repo("Elixir"), hw], ["x/zig-hw", repo("Zig"), hw],
  ]);
  radarData.issues.push(issue("x/ex", { number: 2, ...hw }));
  const groups = groupPicks(rankIssues(radarData, profile, { now: NOW, pick }));
  const exclude = new Set(groups.flatMap((group) => group.picks.map((match) => match.issue.repo)));
  const wanted = rankIssues(radarData, profile, { now: NOW, pick, levels: ["help-wanted"], exclude });
  const names = (picks) => picks.map((match) => match.issue.repo);
  const shape = (list) => plain(list.map((group) => [group.language, group.picks.length, names(group.wanted)]));
  assert.deepEqual(shape(offerHelpWanted(groups, wanted)), [
    ["Go", 3, []], ["Elixir", 1, ["x/ex-hw"]], ["Zig", 0, ["x/zig-hw"]],
  ], "three picks need no button, one gets it, and a language with none still shows up");
  assert.deepEqual(shape(offerHelpWanted(groups, wanted, { maxGroups: 2 })).map(([language]) => language), ["Go", "Elixir"],
    "an empty group never pushes out one with picks");
  assert.deepEqual(shape(offerHelpWanted(groups, [])), [["Go", 3, []], ["Elixir", 1, []]], "nothing to offer, nothing added");
});

test("from three merged PRs, bigger issues move ahead of beginner ones", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  // Same project signals and thread; only the level differs.
  const radarData = data([["x/hw", repo("Go"), { level: "help-wanted" }], ["x/b", repo("Go")]]);
  const order = (mode, count) => plain(rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings(mode, count) })
    .map((match) => match.issue.repo));
  assert.deepEqual(order("all", 10), ["x/b", "x/hw"], "Everything keeps Radar's usual order, beginner first");
  assert.deepEqual(order("next", 1), ["x/b", "x/hw"], "with one or two merges help wanted is lifted, not ahead");
  const big = rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings("next", 3) });
  assert.equal(big[0].score, big[1].score, "with three it's level with beginner on the same signals");
  const weaker = data([["x/hw", repo("Go"), { level: "help-wanted" }], ["x/b", repo("Go"), { comments: 2 }]]);
  assert.deepEqual(plain(rankIssues(weaker, profile, { now: NOW, pick, ...modeSettings("next", 3) }).map((m) => m.issue.repo)),
    ["x/hw", "x/b"], "so a quieter help wanted issue now wins");
  assert.deepEqual(plain(rankIssues(weaker, profile, { now: NOW, pick, ...modeSettings("next", 2) }).map((m) => m.issue.repo)),
    ["x/b", "x/hw"], "but not before the third merge");
});

test("projects you already know: any level, up to three each, best of every project first", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = { issues: [], repositories: {} };
  const add = (name, repoData, list) => {
    radarData.repositories[name] = repoData;
    list.forEach((overrides, i) => radarData.issues.push(issue(name, { number: i + 1, url: `https://github.com/${name}/issues/${i + 1}`, ...overrides })));
  };
  add("deep/project", repo("Rust"), [
    { level: "help-wanted", created: "2026-12-24" }, { level: "help-wanted", created: "2026-12-23" },
    { created: "2026-12-22" }, { level: "help-wanted", created: "2026-12-21" },
  ]);
  add("once/project", repo("Python"), [{ level: "help-wanted" }, {}]);
  add("me/own", repo("Go"), [{}]);
  add("deep/stalled", repo("Go", { external_prs: stalled }), [{}]);
  add("deep/tracker", repo("Go"), [{ title: "[Tracking] everything for v2" }]);
  add("not/known", repo("Go"), [{}]);
  const known = knownFrom([
    ...merged("deep/project", 6, "2026-11-20T00:00:00Z"), ...merged("once/project", 1, "2025-02-01T00:00:00Z"),
    ...merged("me/own", 2, "2026-12-01T00:00:00Z"), ...merged("deep/stalled", 3, "2026-12-01T00:00:00Z"),
    ...merged("deep/tracker", 3, "2026-12-01T00:00:00Z"),
  ]);
  const picks = rankKnown(radarData, known, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((match) => `${match.issue.repo}#${match.issue.number}`)), [
    "deep/project#1", "once/project#1", "deep/project#2", "once/project#2", "deep/project#3",
  ], "three from the project you merged in most, never your own, stalled or tracker issues, and no language needed");
  assert.deepEqual(plain(picks[0].known), { count: 6, last: "2026-11-20T00:00:00Z" });
  assert.ok(picks.some((match) => match.issue.level === "help-wanted") && picks.some((match) => match.issue.level === "beginner"));
  const hidden = rankKnown(radarData, known, profile, { now: NOW, pick, hidden: new Set(["deep/project"]) });
  assert.deepEqual(plain([...new Set(hidden.map((match) => match.issue.repo))]), ["once/project"], "a hidden project stays hidden");
  const noRust = rankKnown(radarData, known, profile, { now: NOW, pick, skip: new Set(["Rust"]) });
  assert.ok(noRust.every((match) => match.repo.language !== "Rust"), "a language you switched off stays off here too");
  assert.equal(rankKnown(radarData, new Map(), profile, { now: NOW, pick }).length, 0);

  const exclude = new Set(picks.map((match) => match.issue.repo.toLowerCase()));
  const lists = rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings("next", 6), exclude });
  assert.deepEqual(plain(lists.map((match) => match.issue.repo)), ["not/known"],
    "projects already shown above don't come back in the language lists, which keep one issue per project");
});

test("projects where outside contributors come back get a lift and say so, once the data has it", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const stays = { ...fast, returning_authors: 4, outside_authors: 10 };
  const radarData = data([["x/stays", repo("Go", { external_prs: stays })], ["x/plain", repo("Go")]]);
  const [first, second] = rankIssues(radarData, profile, { now: NOW, pick });
  assert.equal(first.issue.repo, "x/stays");
  assert.equal(first.score - second.score, 2);
  assert.deepEqual(plain(whyParts(first, mergeHealth, { keepsContributors: pick.keepsContributors }).map((part) => part.key)),
    ["forYou.whyLanguage", "forYou.whyComesBack", "forYou.whyMergeDays"]);
  assert.ok(!whyParts(second, mergeHealth, { keepsContributors: pick.keepsContributors }).some((part) => part.key === "forYou.whyComesBack"));

  // Without returning_authors (today's data) nothing changes: same score, no line.
  const today = data([["x/a", repo("Go")], ["x/b", repo("Go")]]);
  const [a, b] = rankIssues(today, profile, { now: NOW, pick });
  assert.equal(a.score, b.score);
  assert.equal(pick.keepsContributors(repo("Go")), false);
  assert.equal(pick.keepsContributors(repo("Go", { external_prs: { ...fast, returning_authors: 2, outside_authors: 4 } })), false);
  assert.equal(pick.keepsContributors(repo("Go", { external_prs: { ...fast, returning_authors: 3, outside_authors: 20 } })), false,
    "3 of 20 is under a fifth");
  assert.equal(pick.keepsContributors(repo("Go", { external_prs: { ...fast, returning_authors: 3 } })), true);
});

test("why lines for projects you know say how many PRs and when", () => {
  const month = (iso) => monthLabel(iso, { now: NOW, locale: "en" });
  const card = (count, last) => ({ repo: repo("Go"), language: null, topics: [], starred: false, known: { count, last } });
  assert.equal(say(whyParts(card(3, "2026-10-05T08:00:00Z"), null, { month })), "3 of your PRs were merged here, last in October");
  assert.equal(say(whyParts(card(1, "2025-03-02T08:00:00Z"), null, { month })), "Your PR was merged here in March 2025");
  assert.equal(say(whyParts(card(2, "2026-12-01T00:00:00Z"), mergeHealth, { month })),
    "2 of your PRs were merged here, last in December · When merged, usually in about 2 days");
  assert.equal(t("forYou.whyMergeDays", { count: "1", n: 1 }), "When merged, usually in about 1 day");
  assert.equal(t("forYou.whyMergeDay"), "When merged, usually within a day");
  assert.equal(sinceLabel("2024-06-01T00:00:00Z", { now: NOW }), "2024");
  assert.equal(sinceLabel("2026-03-14T00:00:00Z", { now: NOW }), "March");
  assert.equal(t("forYou.history", { prs: t("forYou.prs", { count: "23", n: 23 }), projects: t("forYou.projects", { count: "9", n: 9 }), since: "2024" }),
    "23 merged PRs in 9 projects since 2024.");
  assert.equal(t("forYou.prs", { count: "1", n: 1 }), "1 merged PR");
});

test("with more merged PRs than one search returns, counts say they're from the latest ones", () => {
  const month = (iso) => monthLabel(iso, { now: NOW, locale: "en" });
  const items = [...merged("big/project", 60, "2026-12-01T00:00:00Z"), ...merged("other/project", 40, "2026-11-01T00:00:00Z")];
  const summary = history.summarize(history.parseSearch({ total_count: 250, items }));
  assert.equal(summary.complete, false);
  assert.equal(summary.shown, 100);
  const card = (count, last) => ({ repo: repo("Go"), language: null, topics: [], starred: false, known: { count, last } });
  assert.equal(say(whyParts(card(60, "2026-12-01T00:00:00Z"), null, { month, latest: summary.shown })),
    "60 of your latest 100 PRs were merged here, last in December");
  assert.equal(say(whyParts(card(1, "2026-10-05T00:00:00Z"), null, { month, latest: 100 })), "1 of your latest 100 PRs was merged here, in October");
  const prs = t("forYou.prs", { count: "250", n: 250 });
  assert.equal(t("forYou.historyCapped", { prs, projects: t("forYou.projects", { count: "2", n: 2 }), shown: "100" }),
    "250 merged PRs outside your own GitHub account. The latest 100 are in 2 projects.");
  assert.equal(t("forYou.projectPrsLatest", { count: "60", shown: "100" }), "60 of the latest 100");
  assert.equal(t("forYou.knownNoneLatest", { count: "2", n: 2, shown: "100" }),
    "Radar has nothing to suggest from the 2 projects of your latest 100 merged PRs right now.");
  for (const key of ["forYou.hintFirst", "forYou.hintNextNew", "forYou.hintAllNew"]) {
    assert.doesNotMatch(t(key), /merged/, `${key} is shown to people with no merged PRs`);
  }
});

test("practice repos don't make a next step and never show up as a project you know", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = data([["fork-commit-merge/fork-commit-merge", repo("Go")], ["x/go", repo("Go")]]);
  const practice = merged("fork-commit-merge/fork-commit-merge", 3, "2026-12-01T00:00:00Z");
  const practiceOnly = history.parseSearch({ total_count: 3, items: practice });
  assert.equal(decideMode(practiceOnly), "first");
  assert.equal(rankKnown(radarData, history.byRepo(practiceOnly), profile, { now: NOW, pick }).length, 0);
  const withReal = history.parseSearch({ total_count: 4, items: [...practice, ...merged("x/go", 1, "2026-11-01T00:00:00Z")] });
  assert.equal(withReal.total, 1);
  assert.equal(decideMode(withReal), "next");
  assert.deepEqual(plain(rankKnown(radarData, history.byRepo(withReal), profile, { now: NOW, pick }).map((match) => match.issue.repo)), ["x/go"]);
});

test("a project shown under projects you know doesn't come back in the language lists", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  // Both match the profile's language, so only the exclusion keeps the known one out.
  const radarData = data([["Known/GoLib", repo("Go")], ["other/golib", repo("Go")]]);
  const known = knownFrom(merged("known/golib", 2, "2026-12-01T00:00:00Z"));
  const picks = rankKnown(radarData, known, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((match) => match.issue.repo)), ["Known/GoLib"]);
  const settings = modeSettings("next", 2);
  const without = rankIssues(radarData, profile, { now: NOW, pick, ...settings });
  assert.deepEqual(plain(without.map((match) => match.issue.repo).sort()), ["Known/GoLib", "other/golib"]);
  const exclude = new Set(picks.map((match) => match.issue.repo.toLowerCase()));
  const lists = rankIssues(radarData, profile, { now: NOW, pick, ...settings, exclude });
  assert.deepEqual(plain(lists.map((match) => match.issue.repo)), ["other/golib"], "matched in any case");
});

test("a project you know is found whatever the case of its name in Radar's data", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = data([["Rust-Lang/Rustlings", repo("Rust")]]);
  const known = knownFrom(merged("rust-lang/rustlings", 2, "2026-12-01T00:00:00Z"));
  const picks = rankKnown(radarData, known, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((match) => match.issue.repo)), ["Rust-Lang/Rustlings"]);
  assert.equal(picks[0].known.count, 2);
});

// Same signals, quality decided by the issue: 8 comments (-3), older than 120 days (-1) and a
// closed PR (-2) on a fast-merging project with a CONTRIBUTING file (+4), and a project that
// restricts AI help (-1) for the one that falls under the bar. A help wanted issue lacks the +3
// beginner label bonus, so the bar has to add it back or decent help wanted issues never show.
const worn = { level: "help-wanted", created: "2026-06-01", comments: 8, closed_pr: true };
const restricted = { policy: { ai: "restricted" } };

test("the language lists use one quality bar for both levels", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = data([
    ["x/decent", repo("Go"), worn],
    ["x/worse", repo("Go", restricted), worn],
    ["x/beginner-decent", repo("Go"), { ...worn, level: "beginner" }],
    ["x/beginner-worse", repo("Go", restricted), { ...worn, level: "beginner" }],
  ]);
  const score = (name) => pick.score(radarData.issues.find((entry) => entry.repo === name), radarData.repositories[name], NOW);
  assert.deepEqual([score("x/decent"), score("x/worse"), score("x/beginner-decent"), score("x/beginner-worse")], [-2, -3, 1, 0]);
  const shown = rankIssues(radarData, profile, { now: NOW, pick, ...modeSettings("all") });
  assert.deepEqual(plain(shown.map((match) => match.issue.repo).sort()), ["x/beginner-decent", "x/decent"],
    "a help wanted issue that would pass with a beginner label passes, and the worse ones of both levels don't");
});

test("projects you know only offer issues that pass the same quality bar", () => {
  const profile = buildProfile([own("a", "Go")], [], { now: NOW, login: "me" });
  const radarData = data([["k/decent", repo("Go"), worn], ["k/worse", repo("Go", restricted), worn]]);
  const known = knownFrom([...merged("k/decent", 2, "2026-12-01T00:00:00Z"), ...merged("k/worse", 5, "2026-12-01T00:00:00Z")]);
  const picks = rankKnown(radarData, known, profile, { now: NOW, pick });
  assert.deepEqual(plain(picks.map((match) => match.issue.repo)), ["k/decent"],
    "more merged PRs don't carry an issue under the bar, and the bar doesn't drop decent help wanted issues");
});

test("the share link stays on the address the page was opened from", () => {
  // radar.tanbirramim.com serves the site at the root; a github.io project site (a fork, or this repo
  // before the custom domain) serves it one folder down.
  for (const root of ["https://radar.tanbirramim.com/", "https://octocat.github.io/open-source-radar/"]) {
    const link = new URL(shareUrl(`${root}for-you/?u=old&skip=Go#results`, "octocat"));
    assert.equal(`${link.origin}${link.pathname}`, `${root}for-you/`);
    assert.equal(link.search, "?u=octocat");
    assert.equal(link.hash, "");
  }
});

test("the privacy note says as much in every language as in English", () => {
  const note = (source) => source.match(/"forYou\.privacy": "([^"]+)"/)?.[1];
  const sentences = (text) => text.split(/[.।](?:\s|$)/).filter(Boolean).length;
  const english = sentences(note(read("../site/assets/i18n.js")));
  const found = readdirSync(new URL("../site/assets/i18n/", import.meta.url)).filter((file) => file.endsWith(".js"))
    .map((file) => [file, note(read(`../site/assets/i18n/${file}`))]).filter(([, text]) => text);
  assert.ok(found.length >= 3);
  for (const [file, text] of found) assert.ok(sentences(text) >= english, `${file} leaves a sentence out`);
});
