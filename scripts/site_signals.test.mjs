import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

const context = {
  mergesFast: (repo) => Boolean(repo.fast),
  keepsContributors: (repo) => Boolean(repo.returning),
  smallProject: (repo) => Boolean(repo.small),
  isDocsIssue: (issue) => Boolean(issue.docs),
  savedIssues: new Set(["https://github.com/owner/repo/issues/1"]),
};

vm.runInNewContext(extractFunction(appSource, "matchesSignal"), context);
const { matchesSignal } = context;

test("regulars matches only projects that keep outside contributors", () => {
  assert.equal(matchesSignal({}, { returning: true }, "regulars"), true);
  assert.equal(matchesSignal({}, {}, "regulars"), false);
});

test("no-comments matches only issues with zero comments", () => {
  assert.equal(matchesSignal({ comments: 0 }, {}, "no-comments"), true);
  assert.equal(matchesSignal({ comments: 1 }, {}, "no-comments"), false);
  assert.equal(matchesSignal({}, {}, "no-comments"), false);
});

test("maintainer-replied matches only when maintainer_replied is strictly true", () => {
  assert.equal(matchesSignal({ maintainer_replied: true }, {}, "maintainer-replied"), true);
  assert.equal(matchesSignal({ maintainer_replied: false }, {}, "maintainer-replied"), false);
  assert.equal(matchesSignal({}, {}, "maintainer-replied"), false);
});

test("no-closed-pr rejects issues with a closed unmerged PR", () => {
  assert.equal(matchesSignal({ closed_pr: false }, {}, "no-closed-pr"), true);
  assert.equal(matchesSignal({}, {}, "no-closed-pr"), true);
  assert.equal(matchesSignal({ closed_pr: true }, {}, "no-closed-pr"), false);
});

test("merges-fast delegates to mergesFast(repo)", () => {
  assert.equal(matchesSignal({}, { fast: true }, "merges-fast"), true);
  assert.equal(matchesSignal({}, { fast: false }, "merges-fast"), false);
});

test("small delegates to smallProject(repo)", () => {
  assert.equal(matchesSignal({}, { small: true }, "small"), true);
  assert.equal(matchesSignal({}, { small: false }, "small"), false);
});

test("docs delegates to isDocsIssue(issue)", () => {
  assert.equal(matchesSignal({ docs: true }, {}, "docs"), true);
  assert.equal(matchesSignal({ docs: false }, {}, "docs"), false);
});

test("saved checks savedIssues membership by issue.url", () => {
  assert.equal(matchesSignal({ url: "https://github.com/owner/repo/issues/1" }, {}, "saved"), true);
  assert.equal(matchesSignal({ url: "https://github.com/owner/repo/issues/2" }, {}, "saved"), false);
});

test("empty or unknown signal returns true", () => {
  assert.equal(matchesSignal({}, {}, ""), true);
  assert.equal(matchesSignal({}, {}, "unknown-signal"), true);
});

test("every option in the Signals select has a branch in matchesSignal", () => {
  const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const select = html.match(/<select name="signal">([\s\S]*?)<\/select>/);
  assert.ok(select, "expected the signal select in site/issues/index.html");
  const values = [...select[1].matchAll(/<option value="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(values.length >= 7);
  const source = extractFunction(appSource, "matchesSignal");
  for (const value of values) {
    assert.ok(source.includes(`signal === "${value}"`), `${value} falls through to "match everything"`);
  }
});
