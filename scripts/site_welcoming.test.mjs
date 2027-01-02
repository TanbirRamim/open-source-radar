// The /welcoming/ page script: language filter and the ?repo= project panel (site/assets/welcoming.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const script = read("../site/assets/welcoming.js");
const radar = read("./radar.py");

function api() {
  const window = {};
  vm.runInNewContext(script, { window });
  return window.RadarWelcoming;
}

test("merge times read the same as merge_time_words() in radar.py", () => {
  const { mergeWords } = api();
  assert.equal(mergeWords(null), "");
  assert.equal(mergeWords(0.2), "in under an hour");
  assert.equal(mergeWords(1.4), "in about 1 hour");
  assert.equal(mergeWords(9), "in about 9 hours");
  assert.equal(mergeWords(23.6), "in about 1 day");
  assert.equal(mergeWords(105.3), "in about 4 days");
  // Halves round up on both sides (test_merge_time_words_round_half_up_like_javascript).
  assert.equal(mergeWords(2.5), "in about 3 hours");
  assert.equal(mergeWords(60), "in about 3 days");
  assert.equal(mergeWords(36), "in about 2 days");
});

test("issue counts read the same as _issues_words() in radar.py", () => {
  const { issuesWords } = api();
  assert.equal(issuesWords(2, 3), "2 beginner issues, 3 help wanted");
  assert.equal(issuesWords(1, 0), "1 beginner issue");
  assert.equal(issuesWords(0, 1), "1 help wanted issue");
  assert.equal(issuesWords(0, 0), "no open issues");
});

test("?repo= accepts owner/name or a GitHub URL and is matched lowercased", () => {
  const { repoKey } = api();
  assert.equal(repoKey(" GyulyVGC/Sniffnet "), "gyulyvgc/sniffnet");
  assert.equal(repoKey("https://github.com/rust-lang/rust.git"), "rust-lang/rust");
  assert.equal(repoKey("not a repo"), "");
  assert.equal(repoKey('a/"><img src=x>'), "");
  assert.equal(repoKey(null), "");
});

test("?language= matches a section's language ignoring case, else all languages", () => {
  const { pickLanguage } = api();
  const languages = ["Python", "C++", "Go"];
  assert.equal(pickLanguage(languages, "python"), "Python");
  assert.equal(pickLanguage(languages, "C++"), "C++");
  assert.equal(pickLanguage(languages, "Cobol"), "");
  assert.equal(pickLanguage(languages, null), "");
});

test("a scored project says where it ranks and how it merges", () => {
  const { describe } = api();
  const project = { name: "a/b", language: "Rust", score: 89, rank: 1, ranked: 22, prs: 24, merged: 18, hours: 105.3, capped: false };
  assert.deepEqual(JSON.parse(JSON.stringify(describe(project, 10))), {
    state: "scored",
    score: 89,
    where: "1st of 22 scored Rust projects",
    facts: ["Merged 18 of the 24 opened in 90 days", "When merged, usually in about 4 days"],
  });
});

test("an unscored project says why, and never shows a made-up score", () => {
  const { describe } = api();
  // reason is welcome_gap() in scripts/radar.py.
  const few = describe({ name: "a/b", score: null, reason: "few", prs: 4, merged: 1, hours: 3, capped: false }, 10);
  assert.equal(few.state, "few");
  assert.match(few.note, /opened 4 pull requests there in the last 90 days\. A score needs at least 10/);
  assert.equal(few.score, undefined);
  const one = describe({ name: "a/b", score: null, reason: "few", prs: 1, merged: 0, hours: null, capped: false }, 10);
  assert.match(one.note, /opened 1 pull request there/);
  const none = describe({ name: "a/b", score: null, reason: "none_merged", prs: 38, merged: 0, hours: null }, 10);
  assert.equal(none.state, "none");
  assert.match(none.note, /^None of the 38 pull requests outside contributors opened there in the last 90 days got merged/);
  assert.deepEqual([...none.facts], ["Merged 0 of the 38 opened in 90 days"]);
  // Three pull requests and none merged is too thin to say about a project: the file leaves the number out.
  const thin = describe({ name: "a/b", score: null, reason: "few", prs: 3, merged: null, hours: null, capped: false }, 10);
  assert.deepEqual([...thin.facts], []);
  assert.equal(thin.note, "Outside contributors opened 3 pull requests there in the last 90 days. A score needs at least 10, so for now it has none.");
  const busy = describe({ name: "a/b", score: null, reason: "capped", prs: 100, merged: 70, hours: 5, capped: true }, 10);
  assert.equal(busy.state, "capped");
  assert.deepEqual([...busy.facts], [], "partial numbers from a capped search are not shown");
  const pending = describe({ name: "a/b", score: null, reason: "pending", prs: null, merged: null, hours: null }, 10);
  assert.equal(pending.state, "pending");
  assert.equal(pending.note, "No score right now. Radar counts its outside pull requests again at one of the next scans.");
  assert.deepEqual([...pending.facts], []);
  const unknown = describe({ name: "a/b", score: null, reason: "no_data", prs: null, merged: null, hours: null, capped: false }, 10);
  assert.equal(unknown.state, "unknown");
  const missing = describe(undefined, 10);
  assert.equal(missing.state, "missing");
  assert.match(missing.note, /isn't listed on Radar right now/);
});

test("a busy project, one that lands changes elsewhere and one with too few people each say so fairly", () => {
  const { describe } = api();
  // astral-sh/uv: 1,697 pull requests in 90 days, 100 read. No number from a partial read is shown.
  const busy = describe({ name: "a/b", score: null, reason: "capped", prs: 39, merged: 0, hours: null, capped: true }, 10, 3);
  assert.equal(busy.state, "capped");
  assert.deepEqual([...busy.facts], []);
  assert.match(busy.note, /^It gets more pull requests in 90 days than Radar reads for one project/);
  assert.match(busy.note, /not enough data, not a bad project\.$/);
  assert.doesNotMatch(busy.note, /\b(?:39|100|0)\b|none/i);
  // golang/go: closed by a bot once the change has landed through Gerrit.
  const gerrit = describe({ name: "a/b", score: null, reason: "lands_elsewhere", prs: 99, merged: 0, hours: null, capped: true }, 10, 3);
  assert.equal(gerrit.state, "elsewhere");
  assert.deepEqual([...gerrit.facts], []);
  assert.match(gerrit.note, /^Changes from outside can land there without GitHub's merge button, /);
  assert.match(gerrit.note, /No score here means no data, not a bad project\.$/);
  // The same when its 90 days were read in full: "Merged 0 of the 30" would be a verdict on nothing.
  const whole = describe({ name: "a/b", score: null, reason: "lands_elsewhere", prs: 30, merged: 0, hours: null, capped: false }, 10, 3);
  assert.deepEqual([...whole.facts], []);
  // hackforla/website: only the team can open pull requests. "Merged 0 of the 0" would say nothing true.
  const team = describe({ name: "a/b", score: null, reason: "team", prs: 0, merged: 0, hours: null, capped: false }, 10, 3);
  assert.equal(team.state, "team");
  assert.deepEqual([...team.facts], []);
  assert.equal(team.note, "Only its own team can open pull requests, so there are none from outside to measure. No score here means no data, not a bad project.");
  // jenkins-x/jx: 21 of 22 merged, all from one account. The facts stay, the score waits for more people.
  const regular = describe({ name: "a/b", score: null, reason: "few_authors", prs: 22, merged: 21, hours: 0.1, authors: 1, capped: false }, 10, 3);
  assert.equal(regular.state, "few-authors");
  assert.equal(regular.score, undefined);
  assert.deepEqual([...regular.facts], ["Merged 21 of the 22 opened in 90 days", "When merged, usually in under an hour"]);
  assert.equal(regular.note, "Its merged pull requests from outside the team came from 1 person in the last 90 days. A score needs at least 3, so for now it has none.");
  const two = describe({ name: "a/b", score: null, reason: "few_authors", prs: 16, merged: 15, hours: 90.7, authors: 2, capped: false }, 10, 4);
  assert.match(two.note, /came from 2 people in the last 90 days\. A score needs at least 4,/);
});

test("the page passes the minimum number of people from projects.json", () => {
  assert.match(script, /describe\(project, data\.min_prs, data\.min_authors\)/);
  assert.match(radar, /"min_authors": WELCOME_MIN_AUTHORS,/);
});

test("ordinals", () => {
  const { ordinal } = api();
  assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 22, 101, 111].map(ordinal),
    ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "101st", "111th"]);
});

test("part labels match the page rows rendered by radar.py", () => {
  const { PART_LABELS } = api();
  for (const [field, label] of Object.entries(PART_LABELS)) {
    assert.match(radar, new RegExp(`"${field}": "${label}"`), `${field} label differs from WELCOME_PART_LABELS`);
  }
});

// The page with the script run on it. `picked` is what the filter says by then, because it shows before the script
// is in. `during` runs while projects.json is on its way.
async function open(search, { picked = "", project = null, during = () => {} } = {}) {
  const element = (extra) => ({ hidden: false, children: [], classList: { add() {}, remove() {} }, setAttribute() {}, append() {}, replaceChildren() {}, ...extra });
  const select = element({ value: picked, addEventListener(type, listener) { this[type] = listener; } });
  const sections = ["", "Go", "Python", "Rust"].map((language) => element({ dataset: { language } }));
  const panel = element({ hidden: true });
  const urls = [];
  const document = {
    createElement: () => element(),
    getElementById: (id) => ({ "board-project": panel, "board-language": select })[id] ?? null,
    querySelector: (css) => (css === ".board-controls" ? element({ addEventListener() {} }) : null),
    querySelectorAll: (css) => (css === ".board[data-language]" ? sections : []),
  };
  const choose = (language) => { select.value = language; select.change(); };
  const fetch = async () => { during(choose, select); return { ok: true, json: async () => ({ projects: { "a/b": project }, min_prs: 10, min_authors: 3 }) }; };
  vm.runInNewContext(script, { window: {}, document, location: { search, pathname: "/welcoming/", hash: "" }, history: { replaceState: (_state, _title, url) => urls.push(url) }, URLSearchParams, CSS: { escape: String }, fetch });
  await new Promise((resolve) => setTimeout(resolve, 0));
  return { select, panel, urls, shown: sections.filter((section) => !section.hidden).map((section) => section.dataset.language) };
}

test("a language picked on /welcoming/ before the script is in is kept, also over the one in the address", async () => {
  for (const search of ["", "?language=go"]) {
    const view = await open(search, { picked: "Rust" });
    assert.deepEqual([view.select.value, view.shown, view.urls], ["Rust", ["Rust"], ["/welcoming/?language=Rust"]], search);
  }
  const linked = await open("?language=go");
  assert.deepEqual([linked.select.value, linked.shown, linked.urls], ["Go", ["Go"], []], "opening a link does not rewrite it");
  const plain = await open("");
  assert.deepEqual([plain.select.value, plain.shown, plain.urls], ["", [""], []]);
});

test("a link to one project opens its language, but not over one the visitor picked", async () => {
  const project = { name: "a/b", language: "Python", score: null, reason: "few", prs: 2 };
  const view = await open("?repo=a/b", { project });
  assert.deepEqual([view.panel.hidden, view.select.value, view.shown], [false, "Python", ["Python"]]);
  const early = await open("?repo=a/b", { project, picked: "Rust" });
  assert.deepEqual([early.panel.hidden, early.select.value, early.shown], [false, "Rust", ["Rust"]], "picked before the script");
  const waiting = await open("?repo=a/b", { project, during: (choose) => choose("Go") });
  assert.deepEqual([waiting.panel.hidden, waiting.select.value, waiting.shown], [false, "Go", ["Go"]], "picked while the project loads");
  const all = await open("?repo=a/b", { project, during: (choose) => choose("") });
  assert.deepEqual([all.select.value, all.shown], ["", [""]], "every language is a choice too");
  // A browser that fills the field in by itself after Back picks nothing. The list has to follow all the same.
  const back = await open("?repo=a/b", { project, during: (_choose, select) => { select.value = "Python"; } });
  assert.deepEqual([back.select.value, back.shown, back.urls], ["Python", ["Python"], []]);
});

test("the rendered page has the hooks the script needs", () => {
  for (const hook of [
    '<form class="board-controls" autocomplete="off">',
    'id="board-language"',
    'class="board-project" id="board-project" hidden',
    'data-language="',
    "data-repo=",
    '<script src="../assets/welcoming.js" defer></script>',
  ]) {
    assert.ok(radar.includes(hook), `radar.py no longer renders ${hook}`);
  }
});
