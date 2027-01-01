import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { parse, sheet, value } from "./css_rules.mjs";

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

test("print sets every colour of the page, not only the older names", () => {
  // A dark token that print leaves alone puts a dark slab on the paper once "Background graphics" is on.
  const rules = parse(css);
  const own = (selector, print) => {
    const names = {};
    for (const rule of rules) {
      if (rule.selectors.includes(selector) && rule.media.includes("print") === print) Object.assign(names, rule.declarations);
    }
    return names;
  };
  const dark = own(':root[data-theme="dark"]', false);
  const paper = own(':root[data-theme="dark"]', true);
  const light = (hex) => [1, 3, 5].reduce((sum, at) => sum + parseInt(hex.slice(at, at + 2), 16), 0) / 765;
  // Fills that only controls use, and controls don't print.
  const controls = ["--accent-hover", "--focus", "--amber"];
  for (const [name, colour] of Object.entries(dark)) {
    if (!/^#/.test(colour) || controls.includes(name)) continue;
    assert.ok(name in paper, `print leaves ${name} at ${colour}`);
    const fill = /^--(bg|paper|surface|raised|sunken|on-accent)$|-(soft|wash)$/.test(name) && name !== "--ink-soft";
    if (fill) assert.equal(paper[name].toUpperCase(), "#FFFFFF", `${name} is paper`);
    else assert.ok(light(paper[name]) < 0.75, `${name} is dark enough to read`);
  }
});

test("a printed guide chapter is its text and commands, with no line cut off", () => {
  const learn = parse(sheet("css/learn.css"));
  const paper = { width: 718, height: 1000, print: true };
  for (const selector of [".ch-nav", ".ch-toc", ".code-copy", ".pager"]) assert.equal(value(learn, [selector], "display", paper), "none", selector);
  for (const selector of [".announce", ".crumbs"]) assert.equal(value(parse(css), [selector], "display", paper), "none", selector);
  for (const selector of ["h2", "h3"]) assert.equal(value(parse(css), [selector], "break-after", paper), "avoid", "a heading stays with its text");
  assert.equal(value(parse(css), [".res-item"], "break-inside", paper), "avoid", "a topic on /resources/ has a resource below it");
  assert.equal(value(parse(css), [".irow"], "break-inside", paper), "avoid", "a language on /adopt/ has a pull request below it");
  for (const selector of [".prose pre", ".prose pre code"]) {
    assert.equal(value(learn, [selector], "white-space", paper), "pre-wrap", selector);
    assert.equal(value(learn, [selector], "overflow-wrap", paper), "anywhere", selector);
  }
});

test("print hides controls and keeps issue links readable", () => {
  const block = printBlock();
  for (const sel of [".filters-shell", ".site-nav", ".more", ".first-pr-progress", ".my-pr-removed"]) {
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
