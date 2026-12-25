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
    facts: ["Merges outside PRs in about 4 days", "Merged 18 of the 24 opened in 90 days"],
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
  const busy = describe({ name: "a/b", score: null, reason: "capped", prs: 100, merged: 70, hours: 5, capped: true }, 10);
  assert.equal(busy.state, "capped");
  assert.deepEqual([...busy.facts], [], "partial numbers from a capped search are not shown");
  const pending = describe({ name: "a/b", score: null, reason: "pending", prs: null, merged: null, hours: null }, 10);
  assert.equal(pending.state, "pending");
  assert.match(pending.note, /after the next refresh/);
  assert.deepEqual([...pending.facts], []);
  const unknown = describe({ name: "a/b", score: null, reason: "no_data", prs: null, merged: null, hours: null, capped: false }, 10);
  assert.equal(unknown.state, "unknown");
  const missing = describe(undefined, 10);
  assert.equal(missing.state, "missing");
  assert.match(missing.note, /isn't listed on Radar right now/);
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

test("the rendered page has the hooks the script needs", () => {
  for (const hook of [
    'class="board-controls" hidden',
    'id="board-language"',
    'class="board-project" id="board-project" hidden',
    'data-language="',
    "data-repo=",
    '<script src="../assets/welcoming.js" defer></script>',
  ]) {
    assert.ok(radar.includes(hook), `radar.py no longer renders ${hook}`);
  }
});
