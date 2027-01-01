import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { i18nSource } from "./i18n_source.mjs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = i18nSource();

function loadIsStale() {
  const source = app.match(/  const STALE_AFTER_MS = [^\n]+\n  function isStale\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "isStale not found");
  return new Function(`${source}; return isStale;`)();
}

const now = Date.parse("2026-12-02T12:00:00Z");
const HOUR = 60 * 60 * 1000;

test("a list checked in the last 6 hours gets no warning", () => {
  const isStale = loadIsStale();
  assert.equal(isStale("2026-12-02T11:20:12Z", now), false);
  assert.equal(isStale("2026-12-02T06:30:12Z", now), false);
  assert.equal(isStale(new Date(now - 6 * HOUR).toISOString(), now), false);
});

test("a list last checked more than 6 hours ago is stale", () => {
  const isStale = loadIsStale();
  assert.equal(isStale(new Date(now - 6 * HOUR - 1000).toISOString(), now), true);
  assert.equal(isStale("2026-12-02T04:30:12Z", now), true);
  assert.equal(isStale("2026-11-20T00:00:00+00:00", now), true);
});

test("a missing or invalid generated_at never shows the warning", () => {
  const isStale = loadIsStale();
  for (const iso of [undefined, null, "", "not a date"]) assert.equal(isStale(iso, now), false);
});

test("the note is appended next to the <time> element, not by rewriting textContent", () => {
  assert.match(app, /if \(!isStale\(checkedAt\) \|\| updated\.querySelector\("\.stale-note"\)\) return;/);
  assert.match(app, /updated\.append\(" ", note\)/);
  assert.doesNotMatch(app, /updated\.textContent \+=/);
});

test("every locale has the stale note", () => {
  const updated = [...i18n.matchAll(/"footer\.updated": /g)].length;
  const stale = [...i18n.matchAll(/"footer\.stale": "([^"\n]+)"/g)];
  assert.ok(updated > 1);
  assert.equal(stale.length, updated);
});
