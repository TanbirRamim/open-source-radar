import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { i18nSource } from "./i18n_source.mjs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = i18nSource();

// A tiny stand-in for the DOM: just enough to see which nodes setUpdated builds.
function fakeDocument() {
  return {
    createElement: (tag) => ({ tag, dateTime: "", textContent: "", title: "" }),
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

function load(template, locale = "en", nowMs = Date.parse("2026-12-02T09:30:12Z")) {
  const source = app.match(/  function dataAge\([\s\S]*?\n  \}\n[\s\S]*?  const DATE_MARK = [^\n]+\n  function setUpdated\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "setUpdated not found");
  const t = (key, values) => template.replace(/\{(\w+)\}/g, (_, name) => values[name]);
  class FakeDate extends Date {
    static now() {
      return nowMs;
    }
  }
  return new Function("t", "locale", "document", "Date", `${source}; return setUpdated;`)(
    t,
    locale,
    fakeDocument(),
    FakeDate,
  );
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
  // The time of the last check, which a recheck moves; data from before the recheck has only generated_at.
  assert.match(app, /const checkedAt = data\.checked_at \|\| data\.generated_at;/);
  assert.match(app, /setUpdated\(updated, checkedAt, /);
  assert.doesNotMatch(app, /updated\.textContent = t\("footer\.updated"/);
  const messages = [...i18n.matchAll(/"footer\.updated": "([^"\n]*)"/g)].map((m) => m[1]);
  assert.ok(messages.length > 1);
  for (const message of messages) assert.match(message, /\{date\}/);
});

test("the footer <time> gets an exact UTC and relative-age title tooltip", () => {
  const setUpdated = load(
    "Issues collected on {date} UTC.",
    "en",
    Date.parse("2026-12-02T09:30:12Z"),
  );
  const element = fakeElement();
  setUpdated(element, "2026-12-02T04:30:12Z", "Dec 2, 2026, 4:30 AM");
  const title = element.children[1].title.replaceAll("\u202f", " ");
  assert.equal(title, "Dec 2, 2026, 4:30 AM UTC (5 hours ago)");
});

test("the tooltip handles minutes, days, and sub-minute or slightly future timestamps", () => {
  const cases = [
    ["2026-12-02T08:45:12Z", "2026-12-02T09:30:12Z", "45 minutes ago"],
    ["2026-11-29T09:30:12Z", "2026-12-02T09:30:12Z", "3 days ago"],
    ["2026-12-02T09:30:00Z", "2026-12-02T09:30:12Z", "this minute"],
    ["2026-12-02T09:30:22Z", "2026-12-02T09:30:12Z", "this minute"],
    ["2026-12-01T09:30:12Z", "2026-12-02T09:30:12Z", "1 day ago"],
  ];
  for (const [iso, nowIso, expectedAgo] of cases) {
    const setUpdated = load("Issues collected on {date} UTC.", "en", Date.parse(nowIso));
    const element = fakeElement();
    setUpdated(element, iso, "Dec 2, 2026");
    assert.ok(
      element.children[1].title.includes(`(${expectedAgo})`),
      `expected "${element.children[1].title}" to contain "(${expectedAgo})"`,
    );
    assert.ok(!/\bin \d/.test(element.children[1].title), "a future timestamp must not read as \"in ...\"");
  }
});

test("with a clock far behind the tooltip is the exact time alone", () => {
  const element = fakeElement();
  load("Issues collected on {date} UTC.", "en", Date.parse("2020-01-01T00:00:00Z"))(element, "2026-12-02T04:30:12Z", "Dec 2, 2026");
  assert.equal(element.children[1].title.replaceAll("\u202f", " "), "Dec 2, 2026, 4:30 AM UTC");
});

test("the tooltip uses the current locale for both date and relative age", () => {
  const enElement = fakeElement();
  load("Issues collected on {date} UTC.", "en", Date.parse("2026-12-02T09:30:12Z"))(
    enElement,
    "2026-12-02T04:30:12Z",
    "Dec 2, 2026, 4:30 AM",
  );
  for (const locale of ["es", "pl"]) {
    const element = fakeElement();
    load("Issues collected on {date} UTC.", locale, Date.parse("2026-12-02T09:30:12Z"))(
      element,
      "2026-12-02T04:30:12Z",
      "...",
    );
    const title = element.children[1].title;
    const expectedAgo = new Intl.RelativeTimeFormat(locale, { numeric: "always" }).format(-5, "hour");
    assert.notEqual(title, enElement.children[1].title);
    assert.ok(title.includes("UTC"), `${locale} title should include UTC: ${title}`);
    assert.ok(title.includes(`(${expectedAgo})`), `${locale} title missing ${expectedAgo}: ${title}`);
  }
});

test("the main footer links to the stats archive", () => {
  const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const footer = page.match(/<footer\b[^>]*>([\s\S]*?)<\/footer>/)?.[1];
  assert.match(footer, /<a href="\.\.\/stats\/"><span data-i18n="footer\.stats">/);
});
