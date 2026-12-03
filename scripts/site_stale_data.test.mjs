import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

function loadIsStale() {
  const source = app.match(/  const STALE_AFTER_MS = [^\n]+\n  function isStale\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "isStale not found");
  return new Function(`${source}; return isStale;`)();
}

const now = Date.parse("2026-12-02T12:00:00Z");
const DAY = 24 * 60 * 60 * 1000;

test("fresh data gets no warning", () => {
  const isStale = loadIsStale();
  assert.equal(isStale("2026-12-02T04:30:12Z", now), false);
  assert.equal(isStale(new Date(now - 2 * DAY).toISOString(), now), false);
});

test("data older than 2 days is stale", () => {
  const isStale = loadIsStale();
  assert.equal(isStale(new Date(now - 2 * DAY - 1000).toISOString(), now), true);
  assert.equal(isStale("2026-11-20T00:00:00+00:00", now), true);
});

test("a missing or invalid generated_at never shows the warning", () => {
  const isStale = loadIsStale();
  for (const iso of [undefined, null, "", "not a date"]) assert.equal(isStale(iso, now), false);
});

test("the note is appended next to the <time> element, not by rewriting textContent", () => {
  assert.match(app, /if \(isStale\(data\.generated_at\)\)/);
  assert.match(app, /updated\.append\(" ", note\)/);
  assert.doesNotMatch(app, /updated\.textContent \+=/);
});

test("every locale has the stale note", () => {
  const updated = [...i18n.matchAll(/"footer\.updated": /g)].length;
  const stale = [...i18n.matchAll(/"footer\.stale": "([^"\n]+)"/g)];
  assert.ok(updated > 1);
  assert.equal(stale.length, updated);
});
