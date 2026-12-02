import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

test("issue titles are capped at three lines", () => {
  const rule = css.match(/\n\.issue-title \{([^}]*)\}/)?.[1] ?? "";
  assert.match(rule, /-webkit-line-clamp: 3;/);
  assert.match(rule, /\bline-clamp: 3;/);
  assert.match(rule, /display: -webkit-box;/);
  assert.match(rule, /overflow: hidden;/);
});

test("clamped titles keep the full text in a tooltip", () => {
  assert.match(app, /title\.title = `\$\{displayTitle\(issue\.title\)\} #\$\{issue\.number\}`;/);
});
