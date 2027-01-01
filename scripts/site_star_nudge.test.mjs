import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = i18nSource();

// The helper lives in site.js (every page loads it first); app.js, merge-card.js and first-pr.js call it.
const site = readFileSync(new URL("../site/assets/site.js", import.meta.url), "utf8");
function claim() {
  const window = { __radarChromeNoRun: true };
  vm.runInNewContext(site, { window, URLSearchParams, Intl });
  assert.equal(typeof window.RadarChrome.claimStarNudge, "function", "star nudge helper is present");
  assert.equal(window.RadarChrome.STAR_NUDGE_KEY, "radar-star-nudge");
  assert.match(app, /window\.RadarChrome\?\.claimStarNudge\?\.\(storage\)/, "app.js uses the shared helper");
  return window.RadarChrome.claimStarNudge;
}

function memoryStorage(initial = {}) {
  const items = { ...initial };
  return {
    items,
    getItem: (key) => (key in items ? items[key] : null),
    setItem: (key, value) => { items[key] = String(value); },
  };
}

test("the nudge can only be claimed once per device", () => {
  const claimStarNudge = claim();
  const storage = memoryStorage();
  assert.equal(claimStarNudge(storage), true);
  assert.equal(storage.items["radar-star-nudge"], "shown");
  assert.equal(claimStarNudge(storage), false);
});

test("no storage or blocked storage never shows the nudge", () => {
  const claimStarNudge = claim();
  assert.equal(claimStarNudge(null), false);
  assert.equal(claimStarNudge({ getItem() { throw new Error("blocked"); } }), false);
  assert.equal(claimStarNudge({ getItem: () => null, setItem() { throw new Error("quota"); } }), false);
});

test("it starts hidden and only appears after saving an issue, never after hiding a project", () => {
  assert.match(html, /<p class="hidden-repos star-nudge" id="star-nudge" hidden>/);
  assert.match(html, /id="star-nudge-dismiss" data-i18n="starNudge.dismiss"/);
  const calls = app.match(/maybeShowStarNudge\(\)/g) ?? [];
  assert.equal(calls.length, 2, "defined once, called from save");
  assert.match(app, /if \(savedIssues\.has\(issue\.url\)\) maybeShowStarNudge\(\);/);
  assert.doesNotMatch(app, /hidden\.announcement[^\n]*\n    maybeShowStarNudge\(\);/);
});

test("every locale translates the nudge", () => {
  for (const key of ["starNudge.engaged", "starNudge.dismiss"]) {
    assert.equal(i18n.split(`"${key}": `).length - 1, 17, key);
  }
  const links = i18n.match(/"starNudge\.engaged": "[^\n]*"/g);
  for (const line of links) assert.match(line, /<a href=\\"https:\/\/github\.com\/TanbirRamim\/open-source-radar\\">/);
});
