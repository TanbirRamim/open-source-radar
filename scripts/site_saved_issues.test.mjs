import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const i18n = i18nSource();
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function loadHelpers() {
  const block = app.match(/  const SAVED_KEY = [\s\S]*?\n  function siteStorage/)?.[0];
  assert.ok(block, "saved-issue helpers are present");
  const context = {};
  vm.runInNewContext(`${block.replace(/\n  function siteStorage$/, "")}\nthis.loadSaved = loadSaved; this.saveSaved = saveSaved; this.staleSaved = staleSaved;`, context);
  return context;
}

function memoryStorage(initial = {}) {
  const items = { ...initial };
  return {
    items,
    getItem: (key) => (key in items ? items[key] : null),
    setItem: (key, value) => { items[key] = String(value); },
    removeItem: (key) => { delete items[key]; },
  };
}

test("saved issues round-trip through storage, sorted", () => {
  const { loadSaved, saveSaved } = loadHelpers();
  const storage = memoryStorage();
  saveSaved(storage, new Set(["https://github.com/b/two/issues/2", "https://github.com/a/one/issues/1"]));
  assert.equal(storage.items["radar-saved-issues"],
    '["https://github.com/a/one/issues/1","https://github.com/b/two/issues/2"]');
  assert.deepEqual([...loadSaved(storage)],
    ["https://github.com/a/one/issues/1", "https://github.com/b/two/issues/2"]);
});

test("unsaving the last issue clears the stored key", () => {
  const { saveSaved } = loadHelpers();
  const storage = memoryStorage({ "radar-saved-issues": '["x"]' });
  saveSaved(storage, new Set());
  assert.equal("radar-saved-issues" in storage.items, false);
});

test("broken or blocked storage saves nothing and never throws", () => {
  const { loadSaved, saveSaved } = loadHelpers();
  assert.equal(loadSaved(memoryStorage({ "radar-saved-issues": "not json" })).size, 0);
  assert.equal(loadSaved(memoryStorage({ "radar-saved-issues": '{"a":1}' })).size, 0);
  assert.deepEqual([...loadSaved(memoryStorage({ "radar-saved-issues": '["u", 3, null]' }))], ["u"]);
  assert.equal(loadSaved(null).size, 0);
  assert.doesNotThrow(() => saveSaved(null, new Set(["u"])));
  const throwing = { setItem() { throw new Error("quota"); }, removeItem() { throw new Error("quota"); } };
  assert.doesNotThrow(() => saveSaved(throwing, new Set(["u"])));
});

test("each card has a toggle button and Signals can show saved issues", () => {
  assert.match(html, /<button type="button" class="link-button save-issue" aria-pressed="false" data-i18n="issue.save">/);
  assert.match(html, /<option value="saved" data-i18n="filters.saved">Saved issues<\/option>/);
  assert.match(app, /if \(signal === "saved"\) return savedIssues\.has\(issue\.url\);/);
  assert.match(app, /save\.setAttribute\("aria-pressed", String\(on\)\)/);
});

test("staleSaved returns saved URLs that are no longer in the listed issues", () => {
  const { staleSaved } = loadHelpers();
  const issues = [
    { url: "https://github.com/a/one/issues/1" },
    { url: "https://github.com/b/two/issues/2" },
  ];
  const saved = new Set([
    "https://github.com/a/one/issues/1",
    "https://github.com/c/three/issues/3",
    "https://github.com/d/four/issues/4",
  ]);
  assert.deepEqual([...staleSaved(saved, issues)], [
    "https://github.com/c/three/issues/3",
    "https://github.com/d/four/issues/4",
  ]);
  assert.deepEqual([...staleSaved(new Set(["https://github.com/a/one/issues/1"]), issues)], []);
  assert.deepEqual([...staleSaved(new Set(), issues)], []);
  assert.deepEqual([...staleSaved(null, issues)], []);
  assert.deepEqual([...staleSaved(saved, [])], [...saved]);
});

test("saved-unlisted notice and forget button are wired up", () => {
  assert.match(html, /id="saved-unlisted" hidden/);
  assert.match(html, /id="saved-unlisted-forget" data-i18n="saved\.forget"/);
  assert.match(app, /values\.signal === "saved" \? staleSaved\(savedIssues, data\.issues\) : \[\]/);
  assert.match(app, /t\("saved\.unlisted", \{ n: staleUrls\.length \}\)/);
  assert.match(app, /getElementById\("saved-unlisted-forget"\)\.addEventListener\("click"/);
});

test("Forget them keeps focus on the results and announces the count", () => {
  const handler = app.match(/getElementById\("saved-unlisted-forget"\)\.addEventListener\("click", \(\) => \{[\s\S]*?\n  \}\);/)?.[0];
  assert.ok(handler, "forget handler is present");
  assert.match(handler, /savedIssues = new Set\(/, "replaces the set like the card toggle does");
  assert.match(handler, /getElementById\("results"\)\.focus\(\)/);
  assert.match(handler, /hideStatus\.textContent = t\("saved\.forgotten", \{ n: stale\.size \}\)/);
});

test("every locale translates the notice, the button and the announcement", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.ok(locales >= 17);
  for (const key of ["unlisted", "forget", "forgotten"]) {
    assert.equal([...i18n.matchAll(new RegExp(`"saved\\.${key}": `, "g"))].length, locales, key);
  }
});
