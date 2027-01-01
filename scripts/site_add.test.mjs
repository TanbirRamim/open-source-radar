// /add/: the check in the browser gives the answers of scripts/added.py, tells its four states apart, never
// shows GitHub's own message, and puts text from GitHub into the page as text.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const source = read("../site/assets/add.js");
const html = read("../site/add/index.html");
const cases = JSON.parse(read("added_test_cases.json"));
const pageRules = JSON.parse(html.match(/<script type="application\/json" id="add-rules">(.*?)<\/script>/s)[1]);
const rules = { ...pageRules, ...cases.rules };
const NOW = Date.parse(`${cases.today}T15:00:00Z`);

const context = { window: {}, URL, URLSearchParams };
vm.runInNewContext(source, context);
const add = context.window.RadarAdd;
const plain = (value) => JSON.parse(JSON.stringify(value));

const rest = (overrides = {}) => ({
  full_name: "owner/small", description: "A small library", archived: false, disabled: false, fork: false, private: false,
  has_issues: true, has_pull_requests: true, pull_request_creation_policy: "all",
  pushed_at: "2026-12-30T08:00:00Z", language: "Python", license: { spdx_id: "MIT" },
  ...overrides,
});
const issue = (number, overrides = {}) => ({
  number, title: `Fix number ${number}`, labels: [{ name: "good first issue" }], assignees: [], comments: 0, locked: false,
  user: { login: "someone", type: "User" }, updated_at: "2026-12-30T08:00:00Z", ...overrides,
});
const answer = (status, body, headers = {}) => ({
  ok: status < 400, status, headers: { get: (name) => headers[name] ?? null }, json: async () => body,
});
// The pull requests of a shared case as the history of an issue, the way GitHub's REST API tells it.
const events = (pulls) => pulls.flatMap((one) => {
  const from = { number: 900, state: one.state === "open" ? "open" : "closed", repository: { full_name: one.from ?? "owner/small" } };
  if (!one.issue) from.pull_request = { merged_at: one.state === "merged" ? "2026-12-30T00:00:00Z" : null };
  const event = one.by === "hand" ? { event: "connected" } : { event: "cross-referenced", source: { type: "issue", issue: from } };
  return Array(one.times ?? 1).fill(event);
});
// GitHub for one project: the repository, its labeled issues, and by number the pull requests linked to them.
function github(repo, issues = [], linked = {}, asked = []) {
  return async (url) => {
    asked.push(String(url));
    if (String(url).includes("/search/")) return answer(200, { items: issues });
    const number = String(url).match(/\/issues\/(\d+)\/timeline/)?.[1];
    return number ? answer(200, [{ event: "labeled" }, ...events(linked[number] ?? []), { event: "commented" }]) : repo;
  };
}
const OPEN = [{ state: "open" }];
// Radar's own two files: what is listed, and the lines of added-projects.txt.
const known = (listed = [], names = []) => add.readKnown(JSON.stringify({ repos: listed, added: [] }), names.join("\n"));
const missing = (result) => plain(result.answers.filter((one) => !one.met).map((one) => one.key));

test("a project is written as owner/repo, or any GitHub link to it", () => {
  for (const text of ["a/one", " a/one ", "https://github.com/a/one", "github.com/a/one/issues?q=x#top", "http://www.github.com/a/one/", "https://github.com/a/one.git", "git@github.com:a/one.git"]) {
    assert.equal(add.parseRepo(text), "a/one", text);
  }
  for (const text of ["", "a", "a/one/two", "https://gitlab.com/a/one", "https://github.com/a", "a/..", "<b>/x", "a b/c", null]) {
    assert.equal(add.parseRepo(text), null, String(text));
  }
});

test("the page judges a project like the pipeline", () => {
  for (const one of cases.projects) {
    const answers = add.judge({ ...cases.ready, ...one.repo }, rules, NOW);
    assert.deepEqual(plain(answers.filter((a) => !a.met).map((a) => a.key)), one.missing, one.name);
    if (one.sentence) assert.equal(add.sentence(answers.find((a) => !a.met), rules), one.sentence);
    if (one.fine) assert.equal(add.sentence(answers.find((a) => a.met && a.key === one.fine[0]), rules), one.fine[1], one.name);
  }
});

test("the page judges an issue like the pipeline", () => {
  const patterns = add.compile(pageRules.patterns);
  for (const [name, pattern] of Object.entries(patterns)) assert.notEqual(pattern.source, "(?!)", `${name} can be read`);
  for (const one of cases.issues) {
    const why = add.whyNot(issue(1, { title: one.title, labels: one.labels.map((name) => ({ name })), comments: one.comments ?? 0 }), "a/one", rules, patterns, NOW);
    assert.equal(why, one.task ? null : "task", one.title);
  }
});

test("an issue somebody has is left out, with the reason", () => {
  const patterns = add.compile(pageRules.patterns);
  const own = { ...rules, excludedIssues: ["a/one#9"] };
  const why = (overrides, number = 1) => add.whyNot(issue(number, overrides), "A/One", own, patterns, NOW);
  assert.equal(why({}), null);
  assert.equal(why({ locked: true }), "locked");
  assert.equal(why({ user: { login: "x", type: "Bot" } }), "bot");
  assert.equal(why({ user: { login: "snyk-bot", type: "User" } }), "bot");
  assert.equal(why({ assignees: [{ login: "x" }] }), "assigned");
  assert.equal(why({ updated_at: "2026-01-01T00:00:00Z" }), "stale");
  assert.equal(why({}, 9), "task");
});

test("the list is sorted the same way in the browser and in Python", () => {
  assert.deepEqual([...cases.sorted].reverse().sort(add.compareNames), cases.sorted);
  assert.match(add.placeWords(["a/one", "c/three"], "b/two"), /between a\/one and c\/three/);
  assert.match(add.placeWords(["a/one"], "b/two"), /at the end, after a\/one/);
  assert.match(add.placeWords(["b/two"], "a/one"), /first, before b\/two/);
  assert.match(add.placeWords([], "a/one"), /Yours is the first/);
  assert.match(add.placeWords(null, "a/one"), /alphabet/);
  assert.deepEqual(plain(add.parseList("# top\r\n\r\na/one\r\nnot a line\r\n")), ["a/one"]);
});

test("fine: the line is offered, for one request more than it has candidates and one search", async () => {
  const asked = [];
  const result = await add.look("owner/small", rules, github(answer(200, rest()), [issue(1), issue(2), issue(3, { assignees: [{}] })], { 2: OPEN }, asked), NOW);
  assert.equal(result.state, "fine");
  assert.deepEqual(plain(result.issues), [{ number: 1, title: "Fix number 1" }]);
  assert.deepEqual(asked.map((url) => new URL(url).pathname), ["/repos/owner/small", "/search/issues", "/repos/owner/small/issues/1/timeline", "/repos/owner/small/issues/2/timeline"]);
  const says = add.verdict(result);
  assert.deepEqual([says.verdict, says.line], ["Ready to add", true]);
  assert.match(add.sentence(result.answers.at(-1), rules), /^It has one issue that could be listed\.$/);
  // As many issues as the scan reads of a project.
  assert.equal(new URL(asked[1]).searchParams.get("per_page"), String(rules.perRepo));
});

test("a pull request takes an issue on the page exactly when it does in the scan and in the check", async () => {
  for (const one of cases.linked) {
    const result = await add.look("owner/small", rules, github(answer(200, rest()), [issue(1)], { 1: one.pulls }), NOW);
    const free = one.page ?? one.free;
    assert.deepEqual([result.state, plain(result.issues.map((each) => each.number))], free ? ["fine", [1]] : ["missing", []], one.name);
    if (!free) assert.match(add.sentence(result.answers.at(-1), rules), /: 1 has a pull request\./);
  }
});

test("ten real projects get the answer of the scan and of the check on the page too", async () => {
  assert.equal(cases.seen.length, 10);
  for (const one of cases.seen) {
    const issues = one.issues.map((each) => issue(each.number, {
      title: each.title ?? "Fix the parser",
      labels: each.labels.map((name) => ({ name })),
      assignees: each.assigned ? [{}] : [],
      comments: each.comments ?? 0,
      user: { login: "someone", type: each.bot ? "Bot" : "User" },
      updated_at: each.old ? "2024-01-01T00:00:00Z" : "2026-12-19T00:00:00Z",
    }));
    const linked = Object.fromEntries(one.issues.map((each) => [each.number, (each.pulls ?? []).map((pull) => (typeof pull === "string" ? { state: pull } : pull))]));
    const result = await add.look("owner/small", rules, github(answer(200, rest()), issues, linked), NOW);
    const free = one.page ?? one.free;
    assert.equal(result.state, free.length ? "fine" : "missing", one.repo);
    assert.deepEqual([plain(result.issues.map((each) => each.number)), result.unread], [free, 0], one.repo);
  }
});

test("many issues: it stops at three free ones, and never asks more than twelve times", async () => {
  const many = Array.from({ length: 25 }, (_, index) => issue(index + 1));
  const all = Object.fromEntries(many.map((one) => [one.number, OPEN]));
  const look = async (issues, linked, repo = {}) => {
    const asked = [];
    const result = await add.look("owner/small", rules, github(answer(200, rest(repo)), issues, linked, asked), NOW);
    return { ...result, requests: asked.length, numbers: plain(result.issues.map((one) => one.number)), last: add.sentence(result.answers.at(-1), rules) };
  };
  // The repository, the search, three histories and one more for the one that is taken.
  const found = await look(many, { 1: OPEN });
  assert.deepEqual([found.requests, found.numbers, found.unread, found.state], [6, [2, 3, 4], 21, "fine"]);
  assert.equal(found.last, "It has up to 24 issues that could be listed.");
  // All read, fewer than three free.
  const few = await look(many.slice(0, 5), { 1: OPEN, 2: OPEN, 3: OPEN });
  assert.deepEqual([few.requests, few.numbers, few.unread, few.last], [7, [4, 5], 0, "It has up to 2 issues that could be listed."]);
  const none = await look(many.slice(0, 10), all);
  assert.deepEqual([none.requests, none.unread, none.state], [12, 0, "missing"]);
  assert.match(none.last, /: 10 have a pull request\./);
  // It stopped before it read all, and none was free: that is no "missing", and the check of the pull request knows.
  const part = await look(many, all);
  assert.deepEqual([part.requests, part.unread, part.state], [12, 15, "part"]);
  assert.equal(part.last, "No free issue so far: 10 have a pull request. This page stops there. 15 more issues could be free, and the check of the pull request looks at those too.");
  const says = add.verdict(part);
  assert.deepEqual([says.verdict, says.line], ["Nothing missing so far", true]);
  assert.match((await look(many.slice(0, 11), all)).last, /\. 1 more issue could be free,/);
  assert.deepEqual([add.verdict(part, { added: true }).verdict, add.verdict(part, { added: true }).line], ["It's in the list already", false]);
  assert.equal(add.verdict(part, { unread: true }).line, false);
  // Something else is missing: that is what the page says.
  const both = await look(many, all, { license: null });
  assert.deepEqual([both.state, add.verdict(both).verdict], ["missing", "Not ready yet"]);
  const closed = await look(many, all, { language: "TeX" });
  assert.deepEqual([closed.state, add.verdict(closed).line], ["missing", false]);
});

test("long histories take two requests each, and the twelve stay twelve", async () => {
  const next = "https://api.github.com/repositories/1/timeline?per_page=100&page=2";
  const small = github(answer(200, rest()), Array.from({ length: 30 }, (_, index) => issue(index + 1)));
  // All long, or the first one short: then the last request goes to a history whose end is not read any more.
  // That issue is unread, not free.
  for (const short of ["", "/issues/1/"]) {
    let asked = 0;
    const result = await add.look("owner/small", rules, async (url) => {
      asked += 1;
      if (String(url) === next || (short && String(url).includes(short))) return answer(200, events(OPEN));
      if (String(url).includes("/timeline")) return answer(200, [], { link: `<${next}>; rel="last"` });
      return small(url);
    }, NOW);
    assert.deepEqual([asked, result.issues.length, result.unread, result.state], [12, 0, 25, "part"], short);
    assert.match(add.sentence(result.answers.at(-1), rules), /^No free issue so far: 5 have a pull request\./);
  }
});

test("a long history: the newest events are on its last page", async () => {
  const next = "https://api.github.com/repositories/1/issues/1/timeline?per_page=100&page=3";
  const small = github(answer(200, rest()), [issue(1)]);
  for (const [last, state] of [[OPEN, "missing"], [[{ state: "closed" }], "fine"]]) {
    const result = await add.look("owner/small", rules, async (url) => {
      if (String(url) === next) return answer(200, events(last));
      if (String(url).includes("/timeline")) return answer(200, [{ event: "labeled" }], { link: `<${next.replace("=3", "=2")}>; rel="next", <${next}>; rel="last"` });
      return small(url);
    }, NOW);
    assert.equal(result.state, state);
  }
  // Only GitHub's own API is followed.
  const away = await add.ask("https://api.github.com/x", async () => answer(200, [], { link: '<https://evil.example/x>; rel="last"' }));
  assert.equal(away.last, undefined);
});

test("an issue that moved away meanwhile is just not there", async () => {
  const small = github(answer(200, rest()), [issue(1), issue(2)]);
  const result = await add.look("owner/small", rules, async (url) => (String(url).includes("/issues/1/") ? answer(404, {}) : small(url)), NOW);
  assert.deepEqual([result.state, plain(result.issues.map((one) => one.number))], ["fine", [2]]);
});

test("something missing: it says what, and the line is still there when it can be put right", async () => {
  const none = await add.look("owner/small", rules, github(answer(200, rest({ license: null }))), NOW);
  assert.equal(none.state, "missing");
  assert.deepEqual(missing(none), ["license", "labels"]);
  assert.equal(add.verdict(none).line, true);
  const unnamed = await add.look("owner/small", rules, github(answer(200, rest({ license: { spdx_id: "NOASSERTION" } })), [issue(1)]), NOW);
  assert.equal(unnamed.state, "fine");
  const taken = await add.look("owner/small", rules, github(answer(200, rest()), [issue(1), issue(2, { assignees: [{}] })], { 1: OPEN }), NOW);
  assert.match(add.sentence(taken.answers.find((one) => !one.met), rules), /1 is assigned, 1 has a pull request/);
  for (const overrides of [{ fork: true }, { archived: true }, { language: "TeX" }, { language: null }]) {
    const result = await add.look("owner/small", rules, github(answer(200, rest(overrides)), [issue(1)]), NOW);
    assert.deepEqual([result.state, add.verdict(result).line], ["missing", false], JSON.stringify(overrides));
  }
});

test("no such project, also for a private one", async () => {
  for (const repo of [answer(404, { message: "Not Found" }), answer(200, rest({ private: true }))]) {
    const says = add.verdict(await add.look("gone/away", rules, github(repo), NOW));
    assert.deepEqual([says.verdict, says.line], ["No such project", false]);
  }
});

test("the limit: own words and the time it resets, never GitHub's message with the visitor's address", async () => {
  const message = "API rate limit exceeded for 203.0.113.7. (But here's the good news: ...)";
  const reset = String(Date.now() / 1000 + 1800);
  const limits = [
    answer(403, { message }, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": reset }),
    answer(429, { message }, { "retry-after": "60" }),
    answer(403, { message }),
  ];
  for (const limited of limits) {
    assert.deepEqual(Object.keys(await add.ask("https://api.github.com/repos/a/b", async () => limited)).sort(), ["kind", "ok", "reset"]);
    const atOnce = await add.look("owner/small", rules, async () => limited, NOW);
    const later = await add.look("owner/small", rules, async (url) => (String(url).includes("/search/") ? limited : answer(200, rest())), NOW);
    const small = github(answer(200, rest()), [issue(1), issue(2)]);
    const last = await add.look("owner/small", rules, async (url) => (String(url).includes("/issues/2/") ? limited : small(url)), NOW);
    assert.deepEqual([atOnce.state, later.state, last.state, last.issues], ["limit", "limit", "limit", null]);
    assert.equal(add.verdict(atOnce).verdict, "GitHub's limit is used up");
    assert.equal(add.verdict(later).verdict, "Its issues aren't checked yet");
    assert.equal(add.verdict(last).verdict, "Its issues aren't checked yet");
    assert.ok(later.answers.length >= 4, "what is known stays");
    for (const result of [atOnce, later, last]) {
      // Nobody is told to add a line when the page could not look.
      assert.equal(add.verdict(result).line, false);
      assert.doesNotMatch(add.verdict(result).explain, /add/);
      assert.match(add.verdict(result).explain, /It works again (at \d|in a few minutes)/);
      assert.doesNotMatch(JSON.stringify([result, add.verdict(result)]), /203\.0\.113|good news/);
    }
  }
});

test("no answer is not the project's fault", async () => {
  for (const reply of [async () => { throw new TypeError("offline"); }, async () => answer(502, null), async () => answer(403, { message: "Blocked for 203.0.113.7" })]) {
    const result = await add.look("owner/small", rules, reply, NOW);
    assert.equal(result.state, "failed");
    assert.equal(add.verdict(result).line, false);
    assert.doesNotMatch(JSON.stringify([result, add.verdict(result)]), /203\.0/);
  }
});

test("a project that is here already needs no line", async () => {
  const result = await add.look("owner/small", rules, github(answer(200, rest()), [issue(1)]), NOW);
  assert.deepEqual([add.verdict(result, { listed: true }).line, add.verdict(result, { listed: true }).listed], [false, true]);
  assert.deepEqual([add.verdict(result, { added: true }).verdict, add.verdict(result, { added: true }).line], ["It's in the list already", false]);
  const open = await add.look("owner/small", rules, github(answer(200, rest({ license: null })), [issue(1)]), NOW);
  assert.deepEqual([add.verdict(open, { added: true }).verdict, add.verdict(open, { added: true }).line], ["Not ready yet", false]);
});

test("Radar's own list comes first: what is in it needs no answer from GitHub", async () => {
  const limit = async () => answer(403, { message: "API rate limit exceeded for 203.0.113.7." }, { "x-ratelimit-remaining": "0" });
  const offline = async () => { throw new TypeError("offline"); };
  const look = async (name, own, fetchImpl) => {
    const { result, where } = await add.answer(name, rules, own, fetchImpl, NOW);
    return { ...add.verdict(result, where, NOW), name: result.name, answers: result.answers };
  };
  let asked = 0;
  const nobody = async () => { asked += 1; return answer(200, rest()); };
  // Listed: GitHub isn't asked at all, and the name is written as in the list.
  const here = await look("OWNER/small", known(["Owner/Small"]), nobody);
  assert.deepEqual([here.verdict, here.line, here.listed, here.name], ["It's on Radar already", false, true, "Owner/Small"]);
  // In the list of added projects, and GitHub doesn't answer.
  for (const silent of [limit, offline]) {
    const added = await look("owner/small", known([], ["a/one", "Owner/Small"]), silent);
    assert.deepEqual([added.verdict, added.line], ["It's in the list already", false]);
    assert.match(added.explain, /^There is nothing to add\. What it still needs isn't checked\./);
    // In neither: no advice.
    const unknown = await look("owner/small", known([], ["a/one"]), silent);
    assert.equal(unknown.line, false);
    assert.doesNotMatch(unknown.explain, /add/);
  }
  // Left out: the reason is a link, never a guess.
  for (const name of ["asked/out", "Whole/Thing"]) {
    const out = await look(name, known(), nobody);
    assert.deepEqual([out.verdict, out.line, missing(out)], ["Left out", false, ["excluded"]]);
  }
  assert.equal(asked, 0);
  assert.match(pageRules.links.excluded[1], /^https:\/\/github\.com\/TanbirRamim\/open-source-radar\/blob\/main\/scripts\/config\.toml#L\d+$/);
  // Its own files didn't load: the page doesn't know whether the project is in them.
  const blind = await look("owner/small", null, github(answer(200, rest()), [issue(1)]));
  assert.deepEqual([blind.verdict, blind.line], ["Radar's list didn't load", false]);
  // An old name of a project that is listed or left out under its new one.
  const moved = github(answer(200, rest({ full_name: "new/name" })), [issue(1)]);
  assert.match((await look("old/name", known(["new/name"]), moved)).explain, /^old\/name is called new\/name now\. There is nothing to add\./);
  const gone = await look("old/name", known(), github(answer(200, rest({ full_name: "asked/out" })), [issue(1)]));
  assert.deepEqual([gone.verdict, gone.line], ["Left out", false]);
});

test("the copy of the list on this site is used when GitHub's doesn't load", () => {
  const listed = JSON.stringify({ repos: ["Big/One"], added: ["small/one"] });
  assert.deepEqual(plain(add.readKnown(listed, null).names), ["small/one"]);
  assert.deepEqual(plain(add.readKnown(listed, "# top\nsmall/two\n").names), ["small/two"]);
  assert.equal(add.readKnown(listed, null).listed.get("big/one"), "Big/One");
  for (const broken of [null, "", "<html>", "{}", "[]"]) assert.equal(add.readKnown(broken, "small/two\n"), null);
});

test("a renamed project gets its new name", async () => {
  const result = await add.look("old/name", rules, github(answer(200, rest({ full_name: "new/name" })), [issue(1)]), NOW);
  assert.equal(result.name, "new/name");
  assert.match(add.verdict(result).explain, /^old\/name is called new\/name now\./);
});

test("nothing from GitHub goes into the page as HTML", () => {
  assert.doesNotMatch(source, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function/);
  // The rules can't end their own script element.
  assert.doesNotMatch(html.match(/id="add-rules">(.*?)<\/script>/s)[1], /</);
});

test("the page works without the script: the rules, the list and the form are links and text", () => {
  for (const href of ["https://github.com/TanbirRamim/open-source-radar/edit/main/added-projects.txt", "https://github.com/TanbirRamim/open-source-radar/blob/main/added-projects.txt", "https://github.com/TanbirRamim/open-source-radar/issues/new?template=add-project.yml"]) {
    assert.ok(html.includes(`href="${href}"`), href);
  }
  assert.match(html, /a push in the last \d+ days/);
  for (const button of ["Fork this repository", "Commit changes...", "Propose changes", "Create pull request"]) assert.ok(html.includes(`"${button}"`), button);
  assert.match(html, /<html lang="en" data-i18n-fragments>/);
  const words = html.replace(/<script[\s\S]*?<\/script>/g, "").match(/<main[\s\S]*<\/main>/)[0];
  assert.doesNotMatch(words, /—/);
  // Nothing promises contributors, or says that somebody reads along.
  assert.doesNotMatch(`${words} ${JSON.stringify(pageRules.sentences)}`, /brings people|newcomers find|\bwe\b|we'll|person reads/i);
  // A private membership is not for GitHub to show, so the page doesn't say who belongs to a project.
  assert.match(words, /If GitHub doesn't show that you belong to the project, say in the pull request how you do\./);
  assert.doesNotMatch(words, /only somebody who belongs/i);
});
