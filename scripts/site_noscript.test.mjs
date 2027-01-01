import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { parse, sheet, value } from "./css_rules.mjs";

const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");

test("index has a no-JS fallback in the results area", () => {
  const results = page.slice(page.indexOf('id="results"'));
  const block = results.match(/<noscript>([\s\S]*?)<\/noscript>/);
  assert.ok(block, "noscript inside results");
  assert.ok(block[1].includes('href="../beginner/"'), "links static beginner pages");
  assert.ok(block[1].includes("open-source-radar/tree/main/issues"), "links GitHub issue lists");
  assert.ok(existsSync(new URL("../issues", import.meta.url)), "issues dir exists");
});

test("without JavaScript the issue page shows no dead control above the note and nothing that loads for ever", () => {
  const css = parse(sheet("style.css"));
  const gone = css.find((rule) => rule.selectors.some((one) => one.startsWith("html:not(.js) :is(.filters-shell")))?.selectors[0];
  assert.ok(gone, "one rule hides them");
  assert.equal(value(css, [gone], "display", { width: 375, height: 812 }), "none");
  const parts = gone.match(/:is\((.*)\)$/)[1].split(", ");
  // Each of them is on the page, and none of them holds the note.
  for (const [selector, tag] of Object.entries({
    ".filters-shell": '<section class="filters-shell"',
    "section.start": '<section class="start"',
    ".query": '<div class="query"',
    "#summary": 'id="summary"',
    ".locale-picker": 'class="locale-picker"',
    "#shortcuts-open": 'id="shortcuts-open"',
  })) {
    assert.ok(parts.includes(selector), selector);
    assert.ok(page.includes(tag), tag);
  }
  // The home page has a #start of its own, with links that work without JavaScript.
  assert.ok(!parts.includes("#start"));
});

test("the badge page says what it needs JavaScript for", () => {
  const badge = readFileSync(new URL("../site/badge/index.html", import.meta.url), "utf8");
  const note = badge.match(/<noscript>([\s\S]*?)<\/noscript>/);
  assert.ok(note && badge.indexOf(note[0]) < badge.indexOf('id="badge-repo"'), "a note above the form");
  assert.match(note[1], /needs JavaScript/);
  assert.match(note[1], /href="\.\.\/welcoming\/"/);
});
