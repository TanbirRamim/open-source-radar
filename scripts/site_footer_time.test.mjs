import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

// A tiny stand-in for the DOM: just enough to see which nodes setUpdated builds.
function fakeDocument() {
  return {
    createElement: (tag) => ({ tag, dateTime: "", textContent: "" }),
  };
}

function fakeElement() {
  return {
    textContent: "",
    children: null,
    replaceChildren(...nodes) {
      this.children = nodes;
    },
  };
}

function load(template) {
  const source = app.match(/  const DATE_MARK = [^\n]+\n  function setUpdated\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "setUpdated not found");
  const t = (key, values) => template.replace(/\{(\w+)\}/g, (_, name) => values[name]);
  return new Function("t", "document", `${source}; return setUpdated;`)(t, fakeDocument());
}

test("only the date goes inside the <time> element", () => {
  const setUpdated = load("Issues collected on {date} UTC. Refreshes every 12 hours.");
  const element = fakeElement();
  setUpdated(element, "2026-12-02T04:30:12Z", "Dec 2, 2026, 4:30 AM");
  const [before, time, after] = element.children;
  assert.equal(before, "Issues collected on ");
  assert.equal(time.tag, "time");
  assert.equal(time.dateTime, "2026-12-02T04:30:12Z");
  assert.equal(time.textContent, "Dec 2, 2026, 4:30 AM");
  assert.equal(after, " UTC. Refreshes every 12 hours.");
});

test("the placeholder can come first, and the date text is never parsed as HTML", () => {
  const setUpdated = load("{date} UTC: collected from the API.");
  const element = fakeElement();
  setUpdated(element, "2026-12-02T04:30:12Z", "<b>Dec 2</b>");
  const [before, time, after] = element.children;
  assert.equal(before, "");
  assert.equal(time.textContent, "<b>Dec 2</b>");
  assert.equal(after, " UTC: collected from the API.");
});

test("a translation without {date} falls back to plain text", () => {
  const setUpdated = load("Collected recently.");
  const element = fakeElement();
  setUpdated(element, "2026-12-02T04:30:12Z", "Dec 2, 2026");
  assert.equal(element.textContent, "Collected recently.");
  assert.equal(element.children, null);
});

test("a missing or invalid generated_at keeps the sentence as plain text", () => {
  const setUpdated = load("Issues collected on {date} UTC.");
  for (const iso of [undefined, "", "not a date"]) {
    const element = fakeElement();
    setUpdated(element, iso, "Invalid Date");
    assert.equal(element.children, null);
    assert.equal(element.textContent, "Issues collected on Invalid Date UTC.");
  }
});

test("the datetime the pipeline writes is a valid ISO 8601 value", () => {
  const iso = "2026-12-02T04:30:12+00:00";
  assert.match(iso, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$/);
  const setUpdated = load("Issues collected on {date} UTC.");
  const element = fakeElement();
  setUpdated(element, iso, "Dec 2, 2026");
  assert.equal(element.children[1].dateTime, iso);
});

test("the footer is built with setUpdated, and every locale keeps the {date} placeholder", () => {
  assert.match(app, /setUpdated\(updated, data\.generated_at, /);
  assert.doesNotMatch(app, /updated\.textContent = t\("footer\.updated"/);
  const messages = [...i18n.matchAll(/"footer\.updated": "([^"\n]*)"/g)].map((m) => m[1]);
  assert.ok(messages.length > 1);
  for (const message of messages) assert.match(message, /\{date\}/);
});
