// At 320px (a small phone, or a laptop at 400% zoom) a long word, name or button must break instead of pushing
// the page sideways: "Dokumentations-Issues" in the German footer, a Portuguese button, a long repository name.
import assert from "node:assert/strict";
import test from "node:test";
import { parse, sheet, value } from "./css_rules.mjs";

const style = parse(sheet("style.css"));
const home = parse(sheet("css/home.css"));
const small = { width: 320, height: 568 };

test("long words in the footer, the language picker and issue rows can break at 320px", () => {
  assert.equal(value(style, [".footer-map ul"], "grid-template-columns", small), "minmax(0, 1fr)", "a column never grows past its half");
  for (const selector of [".footer-map a", ".footer-map .link-button"]) {
    assert.equal(value(style, [selector], "overflow-wrap", small), "break-word");
    assert.equal(value(style, [selector], "hyphens", small), "auto");
  }
  assert.equal(value(style, [".locale-picker"], "flex-wrap", small), "wrap");
  assert.equal(value(style, [".locale-picker select"], "max-width", small), "100%");
  assert.equal(value(style, [".signals li"], "white-space", small), "normal");
  assert.equal(value(style, [".irow-meta a"], "overflow-wrap", small), "anywhere");
});

test("the two big buttons on the home page take a second line when a language needs it", () => {
  assert.equal(value(home, [".hero-actions .btn"], "white-space", small), "normal");
  assert.equal(value(home, [".hero-actions .btn"], "min-width", small), "0");
});

test("signals in an issue row stay whole on wider screens", () => {
  for (const width of [361, 375, 768, 1280]) assert.equal(value(style, [".signals li"], "white-space", { width, height: 800 }), "nowrap");
});
