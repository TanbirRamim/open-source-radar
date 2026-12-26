import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

test("empty results list one-filter removals", () => {
  assert.match(html, /<div class="empty-hints" id="empty-hints" hidden>[\s\S]*?<ul id="empty-hints-list"><\/ul>/);
  assert.match(app, /renderEmptyHints\(values, matches\);/);
  assert.match(app, /data\.issues\.filter\(\(issue\) => matches\(issue, key\)\)/);
  assert.match(app, /emptyHintsWrap\.hidden = hints\.length === 0;/);
});

test("every filter in the predicate can be skipped", () => {
  const keys = JSON.parse(app.match(/const FILTER_KEYS = (\[[^\]]+\])/)[1]);
  const predicate = app.match(/const matches = \(issue, skip\) => \{([\s\S]*?)\n    \};/)[1];
  // No filter may bypass on(); otherwise a hint would promise issues that never appear.
  assert.doesNotMatch(predicate, /if \(values\./);
  for (const key of keys) assert.match(predicate, new RegExp(`on\\("${key}"\\)`), key);
});
