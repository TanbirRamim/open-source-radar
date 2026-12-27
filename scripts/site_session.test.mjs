import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const context = { window: {} };
for (const file of ["pick.js", "session.js"]) {
  vm.runInNewContext(readFileSync(new URL("../site/assets/" + file, import.meta.url), "utf8"), context);
}
const { dealIssues, groupSize, listHtml, markdown } = context.RadarSession;
const plain = (value) => JSON.parse(JSON.stringify(value));
const now = Date.parse("2026-12-27T12:00:00Z");

function fixture() {
  const repositories = {};
  const issues = [];
  for (let i = 1; i <= 12; i++) {
    const repo = "owner/project" + i;
    repositories[repo] = { language: i % 2 ? "Python" : "Go", policy: {} };
    issues.push({ repo, number: 1, title: "Issue " + i, level: "beginner", comments: 0, created: "2026-12-26" });
  }
  issues.push({ ...issues[0], number: 2, title: "Another issue in the same project" });
  issues.push({ ...issues[1], number: 3, comments: 10 });
  issues.push({ ...issues[2], number: 4, level: "intermediate" });
  return { repositories, issues };
}

test("deals reproducibly across input order and varies with the seed", () => {
  const data = fixture();
  const options = { count: 8, seed: "alpha", now };
  const first = plain(dealIssues(data, options));
  assert.deepEqual(first, plain(dealIssues({ ...data, issues: [...data.issues].reverse() }, options)));
  assert.notDeepEqual(first, plain(dealIssues(data, { ...options, seed: "beta" })));
  assert.equal(first.length, 8);
  assert.equal(new Set(first.map((issue) => issue.repo)).size, 8);
  assert.ok(first.every((issue) => issue.level === "beginner" && issue.comments < 10));
});

test("filters languages and returns fewer when there are not enough projects", () => {
  const result = plain(dealIssues(fixture(), { languages: ["python"], count: 25, seed: "x", now }));
  assert.equal(result.length, 6);
  assert.ok(result.every((issue) => Number(issue.repo.match(/\d+$/)[0]) % 2 === 1));
  assert.equal(groupSize(2), 5);
  assert.equal(groupSize(100), 60);
  assert.equal(groupSize(null), 25);
});

test("escapes titles and rejects unsafe project names in rendered assignments", () => {
  const issue = { repo: "a/b", number: 12, title: '<script>alert("x")</script>' };
  const html = listHtml([issue, { ...issue, repo: "javascript:alert(1)" }]);
  assert.ok(html.includes("&lt;script&gt;"));
  assert.ok(!html.includes("<script>"));
  assert.ok(!html.includes("javascript:"));
  assert.ok(markdown([issue]).includes("https://github.com/a/b/issues/12"));
  assert.ok(!markdown([issue]).includes("<script>"));
});

test("skips projects that leave outside pull requests unmerged", () => {
  const data = fixture();
  data.repositories["owner/project1"].external_prs = { merged_in_window: 0, created_in_window: 5 };
  const result = plain(dealIssues(data, { count: 60, seed: "s", now }));
  assert.ok(!result.some((issue) => issue.repo === "owner/project1"));
  assert.equal(result.length, 11);
});
