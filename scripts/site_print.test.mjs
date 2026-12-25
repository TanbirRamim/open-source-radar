import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");

function printBlock() {
  const start = css.indexOf("@media print");
  assert.ok(start >= 0, "style.css has a print block");
  let depth = 0;
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(start, i + 1);
  }
  assert.fail("unterminated print block");
}

test("print forces dark ink on white for every theme", () => {
  const block = printBlock();
  // Must beat both dark selectors: the toggle and the system preference.
  assert.match(block, /:root\[data-theme="dark"\]/);
  assert.match(block, /:root:not\(\[data-theme=/);
  assert.match(block, /--paper:\s*#FFFFFF/i);
  assert.match(block, /--ink:\s*#000000/i);
  assert.ok(css.lastIndexOf("@media print") > css.indexOf("\n:root[data-theme=\"dark\"] {"), "print block comes after the dark theme");
});

test("print hides controls and keeps issue links readable", () => {
  const block = printBlock();
  for (const sel of [".filters-shell", ".site-nav", ".more", ".first-pr-progress"]) {
    assert.ok(block.includes(sel), `hides ${sel}`);
  }
  assert.match(block, /\.issue-title::after\s*{[^}]*attr\(href\)/);
});

test("print drops the site chrome's controls but keeps the brand and the footer meta line", () => {
  const block = printBlock();
  for (const sel of [".menu-toggle", ".nav-tools", ".site-nav", "nav.next", ".footer-map", ".untranslated"]) {
    assert.ok(block.includes(sel), `hides ${sel}`);
  }
  for (const sel of [".brand", ".footer-meta", ".site-footer"]) assert.ok(!block.includes(sel), `keeps ${sel}`);
});
