import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function loadDataAge(locale) {
  const source = app.match(/  function dataAge\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "dataAge not found");
  return new Function("locale", `${source}; return dataAge;`)(locale);
}

const now = Date.parse("2026-12-02T12:00:00Z");
const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const ago = (ms) => new Date(now - ms).toISOString();

test("the age is written in hours, minutes or days", () => {
  const dataAge = loadDataAge("en");
  assert.equal(dataAge(ago(5 * HOUR), now), "5 hours ago");
  assert.equal(dataAge(ago(5 * HOUR + 59 * MINUTE), now), "5 hours ago");
  assert.equal(dataAge(ago(20 * MINUTE), now), "20 minutes ago");
  assert.equal(dataAge(ago(1 * HOUR), now), "1 hour ago");
  assert.equal(dataAge(ago(3 * DAY), now), "3 days ago");
});

test("data from this minute, or from the future, reads as now", () => {
  const dataAge = loadDataAge("en");
  assert.equal(dataAge(ago(10 * 1000), now), "this minute");
  assert.equal(dataAge(ago(-5 * MINUTE), now), "this minute");
});

test("the text follows the page locale", () => {
  assert.equal(loadDataAge("es")(ago(5 * HOUR), now), "hace 5 horas");
  assert.equal(loadDataAge("de")(ago(3 * DAY), now), "vor 3 Tagen");
});

test("a missing or invalid generated_at gives no hint", () => {
  const dataAge = loadDataAge("en");
  for (const iso of [undefined, null, "", "not a date"]) assert.equal(dataAge(iso, now), "");
});

test("the hint is appended to the footer only when there is one", () => {
  assert.match(app, /const age = dataAge\(data\.generated_at\);/);
  assert.match(app, /if \(age\) updated\.append\(` \(\$\{age\}\)`\);/);
  assert.doesNotMatch(app, /updated\.textContent \+=/);
});

test("the visible hint and the hover title share one dataAge, so they never disagree", () => {
  assert.equal(app.match(/function dataAge\(/g)?.length, 1);
  assert.match(app, /time\.title = `\$\{exact\} UTC \(\$\{dataAge\(isoDate\)\}\)`;/);
});
