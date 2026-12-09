import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function loadHelpers() {
  const block = app.match(/  const SAVED_KEY = [\s\S]*?\n  function siteStorage/)?.[0];
  assert.ok(block, "saved-issue helpers are present");
  const context = {};
  vm.runInNewContext(`${block.replace(/\n  function siteStorage$/, "")}\nthis.loadSaved = loadSaved; this.saveSaved = saveSaved;`, context);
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
