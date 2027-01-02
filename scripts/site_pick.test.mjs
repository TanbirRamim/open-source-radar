import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const source = readFileSync(new URL("../site/assets/pick.js", import.meta.url), "utf8");
const context = { window: {} };
vm.runInNewContext(source, context);
const { mergesFast, isWelcoming, smallProject, anyKeepsContributors, mergeSpeed, signals, score, bestBets, byScore, byWelcoming, hasWelcomeScores, mergeHealth, heldBackFromPicks, demoteStalled, risks, manyAttempts, teamFirst } = context.window.RadarPick;

const NOW = Date.parse("2026-11-22T12:00:00Z");
const fast = { merged_in_window: 5, created_in_window: 6, median_time_to_merge_hours: 10, capped: false };
const stalled = { rules: 3, merged_in_window: 0, created_in_window: 30, outside_openers: 25, outside_authors: 0, median_time_to_merge_hours: null, typical_merge_hours: null, capped: false };
// Counted under the rules before: it doesn't say how many people tried.
const stalledBefore = { rules: 2, merged_in_window: 0, created_in_window: 9, outside_authors: 0, median_time_to_merge_hours: null, capped: false };

function issue(overrides = {}) {
  return {
    repo: "a/one", number: 1, title: "Fix typo", url: "https://github.com/a/one/issues/1",
    level: "beginner", created: "2026-11-20", updated: "2026-11-21", comments: 0,
    maintainer_replied: false, closed_pr: false, labels: [], ...overrides,
  };
}
const repo = (overrides = {}) => ({ language: "Python", external_prs: fast, contributing: "CONTRIBUTING.md", policy: {}, ...overrides });
const keys = (list) => [...list].map((signal) => signal.key);

test("returning contributors get a good signal only when the stats support it", () => {
  const returning = { ...fast, returning_authors: 3, outside_authors: 15 };
  const out = signals(issue(), repo({ external_prs: returning }), NOW);
  assert.equal(out.find((signal) => signal.key === "pick.returning")?.tone, "good");
  for (const stats of [undefined, { returning_authors: 2 }, { returning_authors: 3, outside_authors: 16 }]) {
    assert.ok(!keys(signals(issue(), repo({ external_prs: stats }), NOW)).includes("pick.returning"));
  }
});

test("the regulars option is hidden until a project keeps its contributors", () => {
  assert.equal(anyKeepsContributors({}), false);
  assert.equal(anyKeepsContributors(undefined), false);
  assert.equal(anyKeepsContributors({ a: { external_prs: fast }, b: { external_prs: { returning_authors: 2 } } }), false);
  assert.equal(anyKeepsContributors({ a: {}, b: { external_prs: { returning_authors: 4, outside_authors: 10 } } }), true);
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  assert.match(app, /if \(!anyKeepsContributors\(repos\)\) form\.elements\.signal\.querySelector\('option\[value="regulars"\]'\)\?\.remove\(\);/);
  // The guard has to run before restoreFromUrl, so a shared ?signal=regulars falls back to no signal.
  assert.ok(app.indexOf("!anyKeepsContributors(repos)") < app.indexOf("    restoreFromUrl();"));
});

test("the returning contributors filter and chip are translated in every locale", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="regulars" data-i18n="filters.returning">/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  for (const key of ["pick.returning", "filters.returning"]) {
    assert.equal(i18n.split(`"${key}": "`).length - 1, locales);
  }
});

test("a fresh, quiet issue in a project that merges fast gets the good signals", () => {
  assert.deepEqual(keys(signals(issue(), repo(), NOW)), ["pick.mergeDay", "pick.quiet", "pick.fresh"]);
});

test("a documentation-labelled issue gets a neutral Docs chip", () => {
  const out = signals(issue({ labels: ["documentation"] }), repo(), NOW);
  assert.deepEqual(keys(out), ["pick.mergeDay", "pick.quiet", "pick.fresh", "pick.docs"]);
  assert.equal(out.find((s) => s.key === "pick.docs")?.tone, "neutral");
});

test("the Docs chip comes after warnings so the start list never clips a warning", () => {
  const out = signals(issue({ labels: ["kind/documentation"], comments: 9 }), repo({ external_prs: stalled }), NOW);
  assert.deepEqual(keys(out), ["pick.fresh", "pick.busy", "pick.stalls", "pick.docs"]);
});

test("an issue without a docs label gets no Docs chip", () => {
  assert.ok(!keys(signals(issue({ labels: ["bug", "dockerfile"] }), repo(), NOW)).includes("pick.docs"));
});

test("an issue with a closed PR is not called quiet even without comments", () => {
  assert.deepEqual(keys(signals(issue({ closed_pr: true }), repo(), NOW)), ["pick.mergeDay", "pick.fresh"]);
});

test("busy threads and stalled projects are flagged as warnings", () => {
  const out = signals(issue({ comments: 12, created: "2026-06-01" }), repo({ external_prs: stalled }), NOW);
  assert.deepEqual(keys(out), ["pick.busy", "pick.stalls"]);
  assert.ok(out.every((signal) => signal.tone === "warn"));
});

test("capped or thin merge stats say nothing rather than guess", () => {
  assert.equal(mergeHealth(repo({ external_prs: { ...stalled, capped: true } })), null);
  assert.equal(mergeHealth(repo({ external_prs: { merged_in_window: 1, created_in_window: 1, median_time_to_merge_hours: 3 } })), null);
  assert.equal(mergeHealth(repo({ external_prs: undefined })), null);
});

test("a stalled project scores below a responsive one", () => {
  assert.ok(score(issue(), repo(), NOW) > score(issue(), repo({ external_prs: stalled }), NOW));
  assert.ok(score(issue({ comments: 0 }), repo(), NOW) > score(issue({ comments: 10 }), repo(), NOW));
});

test("documentation issues get a small recommendation boost", () => {
  const ordinary = score(issue({ labels: ["bug"] }), repo(), NOW);
  assert.equal(score(issue({ labels: ["documentation"] }), repo(), NOW), ordinary + 1);
  assert.equal(score(issue({ labels: ["type: docs"] }), repo(), NOW), ordinary + 1);
  // A quiet code issue still beats a docs issue with a busy thread.
  const quietCode = score(issue({ labels: ["bug"], comments: 0 }), repo(), NOW);
  const busyDocs = score(issue({ labels: ["docs"], comments: 5 }), repo(), NOW);
  assert.ok(quietCode > busyDocs);
});

test("best bets honour language and comfort, and take one issue per owner", () => {
  const issues = [
    issue({ repo: "a/one", number: 1 }),
    issue({ repo: "a/one", number: 2 }),
    issue({ repo: "b/two", number: 3, level: "help-wanted" }),
    issue({ repo: "c/three", number: 4 }),
    issue({ repo: "d/four", number: 5 }),
  ];
  const repositories = {
    "a/one": repo(), "b/two": repo(), "c/three": repo({ language: "Rust" }),
    "d/four": repo({ external_prs: stalled }),
  };
  const picks = (options) => [...bestBets(issues, repositories, { now: NOW, ...options })].map((i) => i.number);
  assert.deepEqual(picks({ language: "Python", comfort: "new" }), [1, 5]);
  assert.deepEqual(picks({ language: "Python", comfort: "some" }), [1, 3, 5]);
  assert.deepEqual(picks({ language: "Rust" }), [4]);
  assert.deepEqual(picks({ limit: 2 }), [1, 4]);
});

test("best bets choose five distinct owners when more than one repo belongs to the same owner", () => {
  const issues = [
    issue({ repo: "org/one", number: 1 }),
    issue({ repo: "ORG/two", number: 2 }),
    issue({ repo: "b/one", number: 3 }),
    issue({ repo: "c/one", number: 4 }),
    issue({ repo: "d/one", number: 5 }),
    issue({ repo: "e/one", number: 6 }),
  ];
  const repositories = Object.fromEntries(issues.map((item) => [item.repo, repo()]));
  assert.deepEqual([...bestBets(issues, repositories, { now: NOW })].map((item) => item.number), [1, 3, 4, 5, 6]);
});

test("start picks exclude recent or uncertain claims, but not expired claims or quiet older data", () => {
  const issues = [
    issue({ repo: "a/one", number: 1, comments: 2, latest_claim_at: "2026-11-12T12:00:00Z", claim_history_complete: true }),
    issue({ repo: "b/one", number: 2, comments: 2, latest_claim_at: "2026-11-01T12:00:00Z", claim_history_complete: true }),
    issue({ repo: "c/one", number: 3, comments: 2, latest_claim_at: "2026-11-01T11:59:59Z", claim_history_complete: true }),
    issue({ repo: "d/one", number: 4, comments: 3, latest_claim_at: null, claim_history_complete: false }),
    issue({ repo: "e/one", number: 5, comments: 2 }),
    issue({ repo: "f/one", number: 6 }),
    issue({ repo: "g/one", number: 7, comments: 2, latest_claim_at: null, claim_history_complete: true }),
  ];
  const repositories = Object.fromEntries(issues.map((item) => [item.repo, repo()]));
  const picks = [...bestBets(issues, repositories, { now: NOW })].map((item) => item.number);
  assert.deepEqual(picks, [6, 3, 7]);
  // The start-only exclusion does not change the main-list ranking.
  assert.deepEqual([...issues].sort(byScore(repositories, NOW)).map((item) => item.number).sort(), [1, 2, 3, 4, 5, 6, 7]);
  assert.equal(score(issues[0], repositories["a/one"], NOW), score(issues[2], repositories["c/one"], NOW));
});

test("issues that score zero or less are never suggested", () => {
  const bad = issue({ comments: 20, created: "2026-01-01", closed_pr: true });
  const picks = bestBets([bad], { "a/one": repo({ external_prs: stalled, contributing: null }) }, { now: NOW });
  assert.equal(picks.length, 0);
});

test("stalled projects sink to the end of the list, everything else keeps its order", () => {
  const repos = { "a/one": repo(), "b/stuck": repo({ external_prs: stalled }), "c/new": repo({ external_prs: undefined }) };
  const list = [issue({ repo: "b/stuck", number: 1 }), issue({ repo: "a/one", number: 2 }), issue({ repo: "c/new", number: 3 }), issue({ repo: "b/stuck", number: 4 })];
  assert.deepEqual([...demoteStalled(list, repos)].map((item) => item.number), [2, 3, 1, 4]);
});

test("the merges-fast filter uses the same 3-day bar as the chip", () => {
  const fast = { merged_in_window: 4, created_in_window: 5, median_time_to_merge_hours: 40 };
  assert.equal(mergesFast(repo({ external_prs: fast })), true);
  assert.equal(mergesFast(repo({ external_prs: { ...fast, median_time_to_merge_hours: 100 } })), false);
  assert.equal(mergesFast(repo({ external_prs: { ...fast, capped: true } })), false);
  assert.equal(mergesFast(repo({ external_prs: stalled })), false);
  assert.equal(mergesFast(repo({ external_prs: undefined })), false);
});

test("the signal filter offers merges-fast and every locale labels it", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="merges-fast" data-i18n="filters.mergesFast">/);
  assert.match(app, /signal === "merges-fast"\) return mergesFast\(repo\)/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"filters\.mergesFast": "/g)].length, locales);
  // The filter and the card say the same, and no language says "usually merged" of everything that came in.
  const said = (key) => [...i18n.matchAll(new RegExp(`"${key.replace(".", "\\.")}": "([^"]+)"`, "g"))].map((match) => match[1]);
  assert.deepEqual(said("filters.mergesFast"), said("pick.mergeDays"));
  assert.ok(said("pick.mergeDay").includes("When merged, usually within a day"));
  assert.ok(said("pick.mergeDays").includes("When merged, usually within 3 days"));
  assert.ok(html.includes(">When merged, usually within 3 days</option>"));
});

test("the small-projects filter keeps projects under 1,000 stars", () => {
  assert.equal(smallProject({ stars: 120 }), true);
  assert.equal(smallProject({ stars: 999 }), true);
  assert.equal(smallProject({ stars: 1000 }), false);
  assert.equal(smallProject({ stars: 52000 }), false);
  assert.equal(smallProject({}), false);
  assert.equal(smallProject(undefined), false);
});

test("the signal filter offers small projects and every locale labels it", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="small" data-i18n="filters.small">/);
  assert.match(app, /signal === "small"\) return smallProject\(repo\)/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"filters\.small": "/g)].length, locales);
});

test("the docs filter matches documentation labels but not look-alikes", () => {
  const { isDocsIssue } = context.window.RadarPick;
  for (const label of ["documentation", "Docs", "kind/documentation", "type: docs", "area/doc"]) {
    assert.equal(isDocsIssue(issue({ labels: ["good first issue", label] })), true, label);
  }
  for (const label of ["docker", "docstring-parser", "dockerfile", "bug"]) {
    assert.equal(isDocsIssue(issue({ labels: [label] })), false, label);
  }
  assert.equal(isDocsIssue(issue({ labels: undefined })), false);
});

test("the signal filter offers docs issues and every locale labels it", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="docs" data-i18n="filters.docs">Documentation issues<\/option>/);
  assert.match(app, /signal === "docs"\) return isDocsIssue\(issue\)/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"filters\.docs": "/g)].length, locales);
});

// The waits of ten real projects with made-up names (scripts/merge_times_test_cases.json), as the
// pipeline would sum them up. test_merge_times.py checks that it does.
const CASES = JSON.parse(readFileSync(new URL("./merge_times_test_cases.json", import.meta.url), "utf8")).map((one) => {
  const outside = one.people.filter((person) => !person.inside).map((person) => person.waits);
  const merged = outside.map((waits) => waits.filter((hours) => hours !== null)).filter((waits) => waits.length);
  return { ...one, stats: {
    rules: 3, capped: false, created_in_window: outside.flat().length, merged_in_window: merged.flat().length,
    outside_openers: outside.length, outside_authors: merged.length, typical_merge_hours: one.hours,
    returning_authors: merged.filter((waits) => waits.length >= 2).length, median_time_to_merge_hours: one.before,
  } };
});

test("the chip and the fastest order go by the time that counts each person once", () => {
  const chip = (stats) => keys(signals(issue({ created: "2026-01-01", comments: 3 }), repo({ external_prs: stats, stars: 5000 }), NOW))
    .filter((key) => /^pick\.(merge|stalls)/.test(key)).join();
  const chips = Object.fromEntries(CASES.map((one) => [one.project, chip(one.stats)]));
  assert.deepEqual(chips, {
    "heron/album": "", "heron/rail": "", "otter/mesh": "", "otter/voice": "", "otter/matrix": "", "wren/portal": "",
    "wren/stage": "pick.mergeDays", "finch/keys": "", "finch/fleet": "pick.mergeDays", "finch/shell": "",
  });
  // With the numbers of before, nine of the ten said "within a day".
  const before = (one) => ({ merged_in_window: 5, created_in_window: 9, median_time_to_merge_hours: one.before });
  assert.equal(CASES.filter((one) => chip(before(one)) === "pick.mergeDay").length, 9);
  const order = [...CASES].sort((a, b) => mergeSpeed(repo({ external_prs: a.stats })) - mergeSpeed(repo({ external_prs: b.stats })));
  assert.deepEqual(order.slice(0, 5).map((one) => one.project), ["finch/fleet", "wren/stage", "finch/shell", "finch/keys", "otter/voice"]);
  assert.equal(mergesFast(repo({ external_prs: CASES[0].stats })), false);
});

test("fewer than three people are no reason for a merge time or for a warning", () => {
  const few = { rules: 3, merged_in_window: 21, created_in_window: 22, outside_openers: 2, outside_authors: 2, median_time_to_merge_hours: 0.1, typical_merge_hours: null };
  const none = { ...few, merged_in_window: 0, outside_authors: 0, median_time_to_merge_hours: null };
  assert.equal(mergeHealth(repo({ external_prs: few })), null);
  assert.equal(mergeHealth(repo({ external_prs: none })), null);
  // Nobody of 19 got in: one change landed by hand would make that 1 in 19.
  assert.equal(mergeHealth(repo({ external_prs: { ...none, outside_openers: 19 } })), null);
  assert.equal(mergeHealth(repo({ external_prs: { ...none, created_in_window: 19, outside_openers: 20 } })), null);
  assert.equal(mergeHealth(repo({ external_prs: { ...none, outside_openers: 20 } })).kind, "stalls");
  assert.equal(mergeHealth(repo({ external_prs: { ...none, outside_openers: 20, capped: true } })), null);
  // Some merged, but from too few people: that is no stalled project.
  assert.equal(mergeHealth(repo({ external_prs: { ...few, outside_openers: 9 } })), null);
  // The start picks and "Best match" treat such a project like one with no numbers.
  assert.equal(score(issue(), repo({ external_prs: few }), NOW), score(issue(), repo({ external_prs: undefined }), NOW));
  assert.equal(demoteStalled([issue(), issue({ repo: "a/two" })], { "a/one": repo({ external_prs: few }), "a/two": repo() })[0].repo, "a/one");
});

test("rarely merged needs few of the pull requests and few of the people", () => {
  const kind = (merged, created, openers, more = {}) => mergeHealth(repo({ external_prs: { rules: 3, capped: false, merged_in_window: merged, created_in_window: created, outside_openers: openers, outside_authors: merged, median_time_to_merge_hours: merged ? 5 : null, typical_merge_hours: null, ...more } }))?.kind;
  assert.equal(kind(1, 419, 300), "stalls");
  // With one more merged from one more person it has to be true as well.
  assert.equal(kind(1, 40, 40), "stalls");
  assert.equal(kind(2, 60, 60), "stalls");
  for (const [merged, created, openers] of [[2, 40, 40], [1, 39, 40], [1, 40, 39], [1, 50, 19], [1, 50, 2], [0, 2, 2]]) assert.equal(kind(merged, created, openers), undefined);
  // 6 of 128 people, and a seventh whose change the team landed by hand.
  assert.equal(kind(8, 182, 128, { outside_authors: 6, typical_merge_hours: 231.6 }), "merges");
  assert.equal(kind(1, 419, 300, { capped: true }), undefined);
  // The same limit when three or more got in, however fast: 4 of 206 is not "usually".
  assert.equal(kind(4, 206, 115, { typical_merge_hours: 58 }), "stalls");
  assert.equal(kind(4, 100, 100, { typical_merge_hours: 58 }), "stalls");
  assert.equal(kind(4, 99, 99, { typical_merge_hours: 58 }), "merges");
  // Few of the pull requests, but more than one in twenty of the people: a team that lands most by hand looks like this.
  assert.equal(kind(4, 96, 32, { typical_merge_hours: 162.7 }), "merges");
  assert.equal(kind(1, 50, 40, { outside_authors: undefined }), undefined);
  // Few of the people, but one of them landed a lot.
  assert.equal(kind(3, 60, 58, { outside_authors: 1 }), undefined);
  assert.equal(kind(1, 419, 300, { lands_elsewhere: true }), undefined);
  const one = repo({ external_prs: { rules: 3, capped: false, merged_in_window: 1, created_in_window: 50, outside_openers: 41, outside_authors: 1, median_time_to_merge_hours: 2, typical_merge_hours: null } });
  assert.ok(keys(signals(issue(), one, NOW)).includes("pick.stalls"));
  assert.equal(mergesFast(one), false);
  assert.equal(mergeSpeed(one), Infinity);
  assert.equal(demoteStalled([issue(), issue({ repo: "a/two" })], { "a/one": one, "a/two": repo() })[0].repo, "a/two");
  // The pages use the same share.
  const share = readFileSync(new URL("./pages/common.py", import.meta.url), "utf8").match(/^RARE_SHARE = ([\d.]+)$/m)[1];
  assert.ok(readFileSync(new URL("../site/assets/pick.js", import.meta.url), "utf8").includes(`count + 1 <= all * ${share};`));
});

test("older figures keep their time, and no card calls a project rarely merged because of them", () => {
  assert.equal(mergeHealth(repo({ external_prs: { ...fast, rules: 2 } })).hours, 10);
  for (const created_in_window of [3, 9, 400]) {
    const before = repo({ external_prs: { ...stalledBefore, created_in_window } });
    assert.equal(mergeHealth(before), null);
    assert.ok(!keys(signals(issue(), before, NOW)).includes("pick.stalls"));
  }
});

test("holding a project back from the picks needs less proof than the words on its card", () => {
  const people = (merged, created, authors, openers, more = {}) => ({ ...stalled, merged_in_window: merged, created_in_window: created, outside_authors: authors, outside_openers: openers, ...more });
  const older = (merged, created) => ({ ...stalledBefore, merged_in_window: merged, created_in_window: created });
  const cases = [
    // [figures, the card says "rarely merged", held back from the picks]
    [older(0, 3), false, true],
    [older(0, 400), false, true],
    [older(0, 2), false, false],
    [older(1, 400), false, false],
    [people(0, 3, 0, 3), false, true],
    [people(0, 3, 0, 2), false, false],
    [people(0, 20, 0, 20), true, true],
    [people(8, 182, 6, 128, { typical_merge_hours: 231.6 }), false, true],
    [people(4, 96, 4, 32, { typical_merge_hours: 162.7 }), false, false],
    [people(5, 60, 1, 56), false, false],
    [people(0, 100, 0, 50, { capped: true }), false, false],
    [people(0, 100, 0, 50, { lands_elsewhere: true }), false, false],
    [{ ...older(0, 100), lands_elsewhere: true }, false, false],
  ];
  for (const [external_prs, says, held] of cases) {
    const project = repo({ external_prs }), about = JSON.stringify(external_prs);
    assert.equal(keys(signals(issue(), project, NOW)).includes("pick.stalls"), says, about);
    assert.equal(heldBackFromPicks(project), held, about);
  }
  // The few that got in may have been quick. That is no bonus for a project that is held back.
  const quick = repo({ external_prs: people(8, 182, 6, 128, { typical_merge_hours: 5 }) });
  assert.equal(score(issue(), quick, NOW), score(issue(), repo({ external_prs: undefined }), NOW) - 4);
  assert.equal(heldBackFromPicks(repo({ external_prs: people(0, 100, 0, 50), pr_access: "team" })), false);
  assert.equal(heldBackFromPicks(repo({ external_prs: null })), false);
});

test("with old and new figures in one file the picks hold both kinds back", () => {
  const repos = {
    "a/old": repo({ external_prs: stalledBefore }), "b/new-few": repo({ external_prs: { ...stalled, created_in_window: 4, outside_openers: 4 } }),
    "c/new": repo({ external_prs: stalled }), "d/fine": repo({ external_prs: { ...fast, rules: 2 } }), "e/fine": repo({ external_prs: { ...fast, rules: 3, outside_openers: 6, outside_authors: 5, typical_merge_hours: 10 } }),
  };
  const issues = Object.keys(repos).map((name) => issue({ repo: name, url: `https://github.com/${name}/issues/1` }));
  const says = issues.filter((one) => keys(signals(one, repos[one.repo], NOW)).includes("pick.stalls")).map((one) => one.repo);
  assert.deepEqual(says, ["c/new"]);
  assert.deepEqual([...demoteStalled(issues, repos)].map((one) => one.repo), ["d/fine", "e/fine", "a/old", "b/new-few", "c/new"]);
  // All three lose the same points, whether their card says something or not.
  const points = Object.fromEntries(issues.map((one) => [one.repo, score(one, repos[one.repo], NOW)]));
  assert.equal(points["a/old"], points["c/new"]);
  assert.equal(points["b/new-few"], points["c/new"]);
  assert.equal(points["c/new"], score(issue(), repo({ external_prs: undefined }), NOW) - 4);
  assert.equal(points["d/fine"], points["e/fine"]);
});

test("mergeSpeed returns the median merge hours, or Infinity when we can't tell", () => {
  assert.equal(mergeSpeed(repo()), 10);
  assert.equal(mergeSpeed(repo({ external_prs: stalled })), Infinity);
  assert.equal(mergeSpeed(repo({ external_prs: { ...fast, capped: true } })), Infinity);
  assert.equal(mergeSpeed(repo({ external_prs: undefined })), Infinity);
  assert.equal(mergeSpeed(undefined), Infinity);
});

test("the merges sort puts fast projects first and unknown ones last", () => {
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const line = app.match(/^\s*merges: \(a, b\) => .*$/m);
  assert.ok(line, "expected a merges sorter in app.js");
  const sorter = vm.runInNewContext(`(repos) => ({ ${line[0].trim().replace(/,$/, "")} }).merges`, { mergeSpeed })(
    {
      "a/slow": repo({ external_prs: { ...fast, median_time_to_merge_hours: 90 } }),
      "a/fast": repo(),
      "a/unknown": repo({ external_prs: stalled }),
      "a/none": repo({ external_prs: undefined }),
    },
  );
  const list = [
    issue({ repo: "a/unknown", updated: "2026-11-21" }),
    issue({ repo: "a/none", updated: "2026-11-22" }),
    issue({ repo: "a/slow" }),
    issue({ repo: "a/fast" }),
  ];
  assert.deepEqual(list.sort(sorter).map((i) => i.repo), ["a/fast", "a/slow", "a/none", "a/unknown"]);
});

test("every sort option in index.html has an English label and a sorter", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const select = html.match(/<select name="sort">([\s\S]*?)<\/select>/)[1];
  const values = [...select.matchAll(/value="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(values.includes("merges"));
  for (const value of values) assert.match(app, new RegExp(`\\n\\s*${value}: \\(a, b\\) =>`), `no sorter for ${value}`);
});

test("the rules filter offers no-dco and every locale labels it", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="no-dco" data-i18n="filters.noDco">No DCO detected<\/option>/);
  assert.match(app, /rule === "no-dco"\) return !policy\.dco/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"filters\.noDco": "/g)].length, locales);
  const english = [...i18n.matchAll(/"filters\.noDco": "No DCO detected"/g)].length;
  assert.equal(english, 1, "only the English locale should use the English label");
});

test("byScore ranks the whole list like the start picks", () => {
  const repos = { "a/one": repo(), "b/two": repo({ external_prs: stalled }) };
  const busy = issue({ number: 2, url: "u2", comments: 9 });
  const good = issue({ number: 1, url: "u1" });
  const slow = issue({ repo: "b/two", number: 3, url: "u3" });
  const out = [slow, busy, good].sort(byScore(repos, NOW));
  assert.deepEqual([...out].map((i) => i.number), [1, 2, 3]);
});

test("byScore breaks ties by newer issue and puts unknown projects last", () => {
  const repos = { "a/one": repo() };
  const older = issue({ number: 1, created: "2026-11-19" });
  const newer = issue({ number: 2, created: "2026-11-20" });
  const orphan = issue({ repo: "gone/repo", number: 3 });
  assert.deepEqual([orphan, older, newer].sort(byScore(repos, NOW)).map((i) => i.number), [2, 1, 3]);
});

test("the Sort menu offers Best match and every locale labels it", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="best" data-i18n="filters.best">/);
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"filters\.best": "/g)].length, locales);
});

test("a small project gets the small-project chip and a big one doesn't", () => {
  const small = signals(issue(), repo({ stars: 500 }), NOW);
  const big = signals(issue(), repo({ stars: 5000 }), NOW);
  assert.ok(keys(small).includes("pick.small"));
  assert.equal(small.find((s) => s.key === "pick.small")?.tone, "neutral");
  assert.ok(!keys(big).includes("pick.small"));
  assert.ok(!keys(signals(issue(), repo(), NOW)).includes("pick.small"), "no star count, no chip");
  // Same cut-off as the "Smaller projects" filter: 999 is small, 1,000 is not.
  assert.ok(keys(signals(issue(), repo({ stars: 999 }), NOW)).includes("pick.small"));
  assert.ok(!keys(signals(issue(), repo({ stars: 1000 }), NOW)).includes("pick.small"));
});

test("every locale labels the small-project chip", () => {
  const i18n = i18nSource();
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.equal([...i18n.matchAll(/"pick\.small": "/g)].length, locales);
  // Every chip lives under pick.*, so the label sits with its neighbours.
  assert.ok(!i18n.includes('"signal.'));
});

test("every locale defines the welcomeness score strings", () => {
  const i18n = i18nSource();
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  const welcomeKeys = [
    "welcome.chip",
    "welcome.why",
    "welcome.part.mergeRate",
    "welcome.part.mergeSpeed",
    "welcome.part.replies",
    "welcome.part.recentCommit",
    "welcome.part.contributing",
    "filters.welcoming",
  ];
  for (const key of welcomeKeys) {
    const escaped = key.replace(/\./g, "\\.");
    assert.equal(
      [...i18n.matchAll(new RegExp(`"${escaped}": "`, "g"))].length,
      locales,
      `every locale defines ${key}`,
    );
  }
  assert.equal(
    [...i18n.matchAll(/"welcome\.chip": "[^"]*\{score\}[^"]*"/g)].length,
    locales,
    "every welcome.chip keeps the {score} placeholder",
  );
});

test("byWelcoming puts scored projects first, highest score first", () => {
  const repositories = {
    "a/one": { welcome: { score: 40 } },
    "a/two": { welcome: { score: 90 } },
    "a/three": { welcome: { score: 61 } },
    "a/none": {},
    "a/null": { welcome: null },
  };
  const rows = [
    { repo: "a/none", created: "2026-11-01" },
    { repo: "a/one", created: "2026-11-02" },
    { repo: "a/null", created: "2026-11-03" },
    { repo: "a/two", created: "2026-11-04" },
    { repo: "a/three", created: "2026-11-05" },
  ];
  const sorted = [...rows].sort(byWelcoming(repositories));
  assert.deepEqual(sorted.map((row) => row.repo), ["a/two", "a/three", "a/one", "a/none", "a/null"]);
});

test("byWelcoming keeps the incoming order when nothing is scored", () => {
  const repositories = { "a/one": {}, "a/two": { welcome: null } };
  const rows = [{ repo: "a/two", created: "2026-11-01" }, { repo: "a/one", created: "2026-11-02" }];
  assert.deepEqual([...rows].sort(byWelcoming(repositories)).map((row) => row.repo), ["a/two", "a/one"]);
});

test("byWelcoming treats a missing score the same as no welcome object", () => {
  const repositories = { "a/one": { welcome: {} }, "a/two": { welcome: { score: 0 } } };
  const rows = [{ repo: "a/one", created: "2026-11-01" }, { repo: "a/two", created: "2026-11-02" }];
  assert.deepEqual([...rows].sort(byWelcoming(repositories)).map((row) => row.repo), ["a/two", "a/one"]);
});

test("hasWelcomeScores is false until a project has a numeric score", () => {
  assert.equal(hasWelcomeScores({}), false);
  assert.equal(hasWelcomeScores({ "a/one": {}, "a/two": { welcome: null }, "a/three": { welcome: {} } }), false);
  assert.equal(hasWelcomeScores({ "a/one": {}, "a/two": { welcome: { score: 0 } } }), true);
});

test("welcoming projects require a score of at least 60", () => {
  assert.equal(isWelcoming({ welcome: { score: 59 } }), false);
  assert.equal(isWelcoming({ welcome: { score: 60 } }), true);
  assert.equal(isWelcoming({ welcome: { score: 100 } }), true);
  assert.equal(isWelcoming({ welcome: null }), false);
  assert.equal(isWelcoming({}), false);
  // Junk scores never pass, the same way the welcome chip ignores them.
  assert.equal(isWelcoming({ welcome: { score: "80" } }), false);
  assert.equal(isWelcoming({ welcome: { score: Number.NaN } }), false);
  assert.equal(isWelcoming({ welcome: { score: Number.POSITIVE_INFINITY } }), false);
  assert.equal(isWelcoming(undefined), false);
});

test("the welcoming-only option is hidden until a project has a score", () => {
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const guard = app.match(/if \(!hasWelcomeScores\(repos\)\) \{([\s\S]*?)\n {4}\}/);
  assert.ok(guard, "app.js should guard the welcoming options with hasWelcomeScores");
  assert.match(guard[1], /option\[value="welcoming"\]'\)\?\.remove\(\)/);
  assert.match(guard[1], /option\[value="welcoming-only"\]'\)\?\.remove\(\)/);
  // A shared ?signal=welcoming-only on data without scores falls back to no signal, not a blank select.
  assert.match(app, /if \(form\.elements\.signal\.selectedIndex < 0\) form\.elements\.signal\.value = "";/);
});

test("the welcoming signal is wired into the issue filter", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const i18n = i18nSource();
  assert.match(html, /<option value="welcoming-only" data-i18n="filters.welcomingOnly">/);
  assert.match(app, /signal === "welcoming-only"\) return isWelcoming\(repo\)/);
  assert.match(i18n, /"filters.welcomingOnly": "Welcoming projects only"/);
});

test("a project that lands its changes outside GitHub's merge button gets no merge chip", () => {
  // golang/go: a bot closes each pull request once the change has landed through Gerrit. Read in full
  // or in part, zero merges there say nothing, so the card must not say the project stalls.
  const gerrit = { ...stalled, created_in_window: 30, lands_elsewhere: { closed: 76, merged: 0 } };
  assert.equal(mergeHealth(repo({ external_prs: stalled })).kind, "stalls");
  assert.equal(mergeHealth(repo({ external_prs: gerrit })), null);
  assert.ok(!keys(signals(issue(), repo({ external_prs: gerrit }), NOW)).includes("pick.stalls"));
  assert.equal(mergesFast(repo({ external_prs: { ...fast, lands_elsewhere: { closed: 40, merged: 0 } } })), false);
});

test("a project that takes pull requests from its own team only gets no merge chip", () => {
  // Nobody outside the team can open one there, so "outside PRs rarely merged" would blame the project
  // for its own setting.
  const team = repo({ external_prs: stalled, pr_access: "team" });
  assert.equal(mergeHealth(team), null);
  assert.ok(!keys(signals(issue(), team, NOW)).includes("pick.stalls"));
  assert.equal(mergesFast(repo({ external_prs: fast, pr_access: "team" })), false);
});

test("a busy project read in full gets its merge chip, and one read in part gets none", () => {
  // Radar reads up to 500 pull requests per project now, so capped is left for the very busy ones.
  // activist-org/activist on 1 January 2027: 51 of 70 merged, median 7.2 h, out of 160 pull requests.
  const busy = { merged_in_window: 51, created_in_window: 70, median_time_to_merge_hours: 7.2, capped: false };
  assert.deepEqual(keys(signals(issue(), repo({ external_prs: busy }), NOW)).slice(0, 1), ["pick.mergeDay"]);
  const partial = { ...busy, capped: true, read: 100, total: 1697 };
  assert.equal(mergeHealth(repo({ external_prs: partial })), null);
  assert.ok(!keys(signals(issue(), repo({ external_prs: partial }), NOW)).some((key) => /^pick\.(merge|stalls)/.test(key)));
});

test("three or more closed pull requests show as a warning with their count", () => {
  assert.equal(manyAttempts(issue({ closed_pr: true, closed_prs: 3 })), true);
  assert.equal(manyAttempts(issue({ closed_pr: true, closed_prs: 2 })), false);
  // Fewer than three have no count in the data, and junk never counts.
  for (const value of [undefined, null, "7", 3.5, Number.NaN]) {
    assert.equal(manyAttempts(issue({ closed_pr: true, closed_prs: value })), false, String(value));
  }
  assert.equal(manyAttempts(undefined), false);
  // actualbudget/actual#3536 had several closed attempts behind one "Earlier PR closed" chip.
  const out = signals(issue({ closed_pr: true, closed_prs: 7 }), repo(), NOW);
  const attempts = out.find((signal) => signal.key === "pick.attempts");
  assert.deepEqual({ ...attempts, values: { ...attempts.values } }, { key: "pick.attempts", tone: "warn", values: { count: "7" } });
  assert.ok(!keys(signals(issue({ closed_pr: true, closed_prs: 2 }), repo(), NOW)).includes("pick.attempts"));
});

test("a maintainer asking people to wait shows as a warning", () => {
  const out = signals(issue({ wait: true }), repo(), NOW);
  assert.equal(out.find((signal) => signal.key === "pick.wait")?.tone, "warn");
  for (const value of [undefined, false, "true", 1]) {
    assert.ok(!keys(signals(issue({ wait: value }), repo(), NOW)).includes("pick.wait"), String(value));
  }
  assert.deepEqual(keys(risks(issue({ wait: true, closed_prs: 4 }))), ["pick.attempts", "pick.wait"]);
  assert.deepEqual([...risks(issue())], []);
});

test("warnings come before the neutral Docs chip", () => {
  const out = signals(issue({ labels: ["documentation"], wait: true, closed_pr: true, closed_prs: 3 }), repo(), NOW);
  assert.deepEqual(keys(out), ["pick.mergeDay", "pick.fresh", "pick.attempts", "pick.wait", "pick.docs"]);
});

test("the warnings say what the pipeline saw and change no order", () => {
  const plain = issue();
  const flagged = issue({ number: 2, wait: true, closed_pr: true, closed_prs: 5 });
  const unflagged = issue({ number: 2, closed_pr: true });
  // The same score as the same issue without the two fields: ranking is not this change's business.
  assert.equal(score(flagged, repo(), NOW), score(unflagged, repo(), NOW));
  const repos = { "a/one": repo() };
  const order = (list) => [...list].sort(byScore(repos, NOW)).map((i) => i.number);
  assert.deepEqual(order([flagged, plain]), order([unflagged, plain]));
  assert.deepEqual(order([plain, flagged]), order([plain, unflagged]));
});

test("teamFirst reads the project's pull request access", () => {
  assert.equal(teamFirst({ pr_access: "team" }), true);
  for (const value of [{}, { pr_access: "open" }, { pr_access: true }, undefined, null]) assert.equal(teamFirst(value), false);
});

test("the card shows the team-first chip and swaps the closed-PR chip for the count", () => {
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  // The chip opens the guide that says how to join, and its tooltip says why.
  assert.match(app, /if \(teamFirst\(repo\)\) badge\(badges, t\("badge\.teamFirst"\), guide \? fileUrl\(guide\) : repo\.url, null, t\("badge\.teamFirstTitle"\)\);/);
  assert.ok(app.indexOf('t("badge.teamFirst")') < app.indexOf('t("badge.guide")'), "team first comes before the guide chip");
  // From three closed pull requests up the warning among the signals says it, so the chip isn't repeated.
  assert.match(app, /if \(issue\.closed_pr && !manyAttempts\(issue\)\) badge\(badges, t\("badge\.closedPr"\), issue\.url\);/);
  // Chip text is set with textContent, never as markup.
  const badge = app.match(/  function badge\(listElement, text, href, className, title\) \{[\s\S]*?\n  \}/)[0];
  assert.match(badge, /inner\.textContent = text;/);
  assert.doesNotMatch(badge, /innerHTML/);
});

test("every locale has the new chips, and the count keeps its placeholder", () => {
  const window = {};
  const document = { querySelectorAll: () => [], getElementById: () => null, documentElement: {} };
  vm.runInNewContext(i18nSource(), { window, document, navigator: { languages: ["en"] }, localStorage: { getItem: () => null }, Intl });
  const all = window.RadarI18n.messages;
  assert.equal(Object.keys(all).length, 17);
  assert.equal(all.en["pick.attempts"], "{count} earlier PRs for this were closed");
  assert.equal(all.en["pick.wait"], "A maintainer asked to wait");
  assert.equal(all.en["badge.teamFirst"], "Join the team first");
  for (const [locale, table] of Object.entries(all)) {
    for (const key of ["pick.attempts", "pick.wait", "badge.teamFirst", "badge.teamFirstTitle"]) {
      assert.ok(typeof table[key] === "string" && table[key].trim(), `${locale} misses ${key}`);
      if (locale !== "en") assert.notEqual(table[key], all.en[key], `${locale} has ${key} in English`);
      assert.doesNotMatch(table[key], /[<>]|\u2014/, `${locale} ${key}`);
    }
    assert.ok(table["pick.attempts"].includes("{count}"), `${locale} pick.attempts lost {count}`);
  }
});
