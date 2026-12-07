import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function loadHelpers() {
  const block = app.match(/  const HIDDEN_KEY = [\s\S]*?\n  function siteStorage/)?.[0];
  assert.ok(block, "hidden-project helpers are present");
  const context = {};
  vm.runInNewContext(`${block.replace(/\n  function siteStorage$/, "")}\nthis.loadHidden = loadHidden; this.saveHidden = saveHidden;`, context);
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

test("hidden projects round-trip through storage, sorted", () => {
  const { loadHidden, saveHidden } = loadHelpers();
  const storage = memoryStorage();
  saveHidden(storage, new Set(["b/two", "a/one"]));
  assert.equal(storage.items["radar-hidden-repos"], '["a/one","b/two"]');
  assert.deepEqual([...loadHidden(storage)], ["a/one", "b/two"]);
});

test("showing everything again clears the stored key", () => {
  const { saveHidden } = loadHelpers();
  const storage = memoryStorage({ "radar-hidden-repos": '["a/one"]' });
  saveHidden(storage, new Set());
  assert.equal("radar-hidden-repos" in storage.items, false);
});

test("broken or blocked storage hides nothing", () => {
  const { loadHidden, saveHidden } = loadHelpers();
  assert.equal(loadHidden(memoryStorage({ "radar-hidden-repos": "not json" })).size, 0);
  assert.equal(loadHidden(memoryStorage({ "radar-hidden-repos": '{"a":1}' })).size, 0);
  assert.deepEqual([...loadHidden(memoryStorage({ "radar-hidden-repos": '["a/one", 3, null]' }))], ["a/one"]);
  assert.equal(loadHidden(null).size, 0);
  assert.doesNotThrow(() => saveHidden(null, new Set(["a/one"])));
  const throwing = { setItem() { throw new Error("quota"); }, removeItem() { throw new Error("quota"); } };
  assert.doesNotThrow(() => saveHidden(throwing, new Set(["a/one"])));
});

test("the filter skips hidden projects unless that project is picked", () => {
  assert.match(app, /if \(!values\.repo && hiddenRepos\.has\(issue\.repo\)\) return false;/);
  assert.match(app, /const visible = data\.issues\.filter\(\(issue\) => !hiddenRepos\.has\(issue\.repo\)\);/);
});

test("each card has a hide button and the page has a way back", () => {
  assert.match(html, /class="link-button hide-repo" data-i18n="issue.hideProject"/);
  assert.match(html, /<p class="hidden-repos" id="hidden-repos" hidden>/);
  assert.match(html, /id="hidden-repos-show" data-i18n="hidden.show"/);
});
