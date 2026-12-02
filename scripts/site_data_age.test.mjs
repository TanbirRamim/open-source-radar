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

test("the hint is added to the footer only when there is one", () => {
  assert.match(app, /const age = dataAge\(data\.generated_at\);/);
  assert.match(app, /const ageHint = age \? addAgeHint\(updated, age\) : null;/);
  assert.doesNotMatch(app, /updated\.textContent \+=/);
  assert.match(app, /ageHint\.textContent/);
  assert.match(app, /60 \* 1000/);
});

// A tiny stand-in for the footer <p>: a list of text and <time> nodes.
function footer(parts) {
  const nodes = parts.map((part) => (part === "TIME" ? { tag: "time", text: "Dec 2, 2026" } : part));
  const element = {
    ownerDocument: { createElement: () => ({ tag: "span", textContent: "", after: (text) => nodes.splice(nodes.indexOf(element.querySelector("time")) + 1, 0, text) }) },
    querySelector: (tag) => {
      const node = nodes.find((n) => n.tag === tag);
      return node && { after: (text) => nodes.splice(nodes.indexOf(node) + 1, 0, text) };
    },
    append: (text) => nodes.push(text),
    text: () => nodes.map((n) => (typeof n === "string" ? n : (n.textContent || n.text || ""))).join(""),
  };
  return element;
}

function loadAddAgeHint(element) {
  const source = app.match(/  function addAgeHint\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "addAgeHint not found");
  return new Function("document", `${source}; return addAgeHint;`)(element.ownerDocument);
}

test("the hint sits right after the date, not at the end of the footer", () => {
  const element = footer(["Issues collected on ", "TIME", " UTC. The list refreshes every 12 hours."]);
  loadAddAgeHint(element)(element, "5 hours ago");
  assert.equal(element.text(), "Issues collected on Dec 2, 2026 (5 hours ago) UTC. The list refreshes every 12 hours.");
});

test("the hint follows the date when a translation puts it later in the sentence", () => {
  const element = footer(["L'elenco si aggiorna ogni 12 ore, raccolto il ", "TIME", "."]);
  loadAddAgeHint(element)(element, "5 ore fa");
  assert.equal(element.text(), "L'elenco si aggiorna ogni 12 ore, raccolto il Dec 2, 2026 (5 ore fa).");
});

test("without a <time> element the hint goes at the end", () => {
  const element = footer(["Issues collected on some date UTC."]);
  loadAddAgeHint(element)(element, "5 hours ago");
  assert.equal(element.text(), "Issues collected on some date UTC. (5 hours ago)");
});

test("the visible hint and the hover title share one dataAge, so they never disagree", () => {
  assert.equal(app.match(/function dataAge\(/g)?.length, 1);
  assert.match(app, /time\.title = `\$\{exact\} UTC \(\$\{dataAge\(isoDate\)\}\)`;/);
});
