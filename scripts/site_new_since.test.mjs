import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");

function loadNewSince() {
  const block = app.match(/  const SEEN_KEY = [\s\S]*?\n  let sinceDate = null;/)?.[0];
  assert.ok(block, "new-since helper is present");
  const context = {};
  vm.runInNewContext(`${block}\nthis.newSince = newSince;`, context);
  return context.newSince;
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

test("the first visit marks nothing and remembers the data date", () => {
  const newSince = loadNewSince();
  const storage = memoryStorage();
  assert.equal(newSince(storage, "2026-12-08T06:33:28+00:00"), null);
  assert.equal(storage.items["radar-last-seen"], "2026-12-08");
});

test("a later visit compares against the previous data date", () => {
  const newSince = loadNewSince();
  const storage = memoryStorage({ "radar-last-seen": "2026-12-05" });
  assert.equal(newSince(storage, "2026-12-08T06:33:28+00:00"), "2026-12-05");
  assert.equal(storage.items["radar-last-seen"], "2026-12-08");
});

test("reloading on the same data date keeps the same baseline", () => {
  const newSince = loadNewSince();
  const storage = memoryStorage({ "radar-last-seen": "2026-12-05" });
  newSince(storage, "2026-12-08T06:33:28+00:00");
  assert.equal(newSince(storage, "2026-12-08T17:00:00+00:00"), "2026-12-05");
});

test("broken or missing storage marks nothing", () => {
  const newSince = loadNewSince();
  assert.equal(newSince(null, "2026-12-08T06:33:28+00:00"), null);
  assert.equal(newSince(memoryStorage({ "radar-last-seen": "junk" }), "2026-12-08T06:33:28+00:00"), null);
  assert.equal(newSince(memoryStorage({ "radar-last-seen": "2026-12-05" }), "not a date"), null);
  const throwing = { getItem() { throw new Error("blocked"); } };
  assert.equal(newSince(throwing, "2026-12-08T06:33:28+00:00"), null);
});

test("cards opened after the baseline get the chip", () => {
  assert.match(app, /if \(sinceDate && issue\.created > sinceDate\) \{/);
  assert.match(app, /fresh\.textContent = t\("issue\.newSinceVisit"\);/);
  assert.match(css, /\.new-since \{/);
});
