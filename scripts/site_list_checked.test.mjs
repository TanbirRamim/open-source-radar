// The line above the issue list: "Last checked against GitHub 40 minutes ago."
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { i18nSource } from "./i18n_source.mjs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const i18n = i18nSource();

const now = Date.parse("2026-12-02T12:00:00Z");
const MINUTE = 60 * 1000;
const HOUR = 60 * MINUTE;
const ago = (ms) => new Date(now - ms).toISOString();

// Just enough of the DOM to see which nodes showChecked builds and how often it rebuilds them.
function fakeElement() {
  return {
    hidden: true,
    dataset: {},
    children: null,
    builds: 0,
    replaceChildren(...nodes) {
      this.children = nodes;
      this.builds += 1;
    },
    text() {
      return this.children.map((node) => (typeof node === "string" ? node : node.textContent)).join("");
    },
  };
}

function load(template = "Last checked against GitHub {age}.", locale = "en") {
  const dataAge = app.match(/  function dataAge\([\s\S]*?\n  \}\n/)?.[0];
  const isStale = app.match(/  const STALE_AFTER_MS = [^\n]+\n  function isStale\([\s\S]*?\n  \}\n/)?.[0];
  const showChecked = app.match(/  const AGE_MARK = [^\n]+\n  function showChecked\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(dataAge && isStale && showChecked, "dataAge, isStale or showChecked not found");
  const messages = { "list.checked": template, "footer.stale": "This data may be out of date." };
  const t = (key, values = {}) => messages[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
  const document = { createElement: (tag) => ({ tag, className: "", dateTime: "", textContent: "", title: "" }) };
  return new Function("t", "locale", "document", `${dataAge}${isStale}${showChecked}; return showChecked;`)(
    t,
    locale,
    document,
  );
}

test("the line says how long ago the list was checked, with the age in a <time>", () => {
  const element = fakeElement();
  load()(element, ago(40 * MINUTE), now);
  const [before, time, after] = element.children;
  assert.equal(before, "Last checked against GitHub ");
  assert.equal(time.tag, "time");
  assert.equal(time.dateTime, ago(40 * MINUTE));
  assert.equal(time.textContent, "40 minutes ago");
  assert.equal(time.title.replaceAll("\u202f", " "), "Dec 2, 2026, 11:20 AM UTC");
  assert.equal(after, ".");
  assert.equal(element.text(), "Last checked against GitHub 40 minutes ago.");
  assert.equal(element.hidden, false);
});

test("a check older than 6 hours gets the stale note, a newer one does not", () => {
  const showChecked = load();
  const fresh = fakeElement();
  showChecked(fresh, ago(6 * HOUR), now);
  assert.equal(fresh.children.length, 3);
  const old = fakeElement();
  showChecked(old, ago(6 * HOUR + MINUTE), now);
  assert.equal(old.children.length, 5);
  assert.equal(old.children[3], " ");
  assert.deepEqual(
    { tag: old.children[4].tag, className: old.children[4].className, text: old.children[4].textContent },
    { tag: "strong", className: "stale-note", text: "This data may be out of date." },
  );
  assert.equal(old.text(), "Last checked against GitHub 6 hours ago. This data may be out of date.");
});

test("a tab left open keeps the age current and is only rebuilt when the words change", () => {
  const showChecked = load();
  const element = fakeElement();
  const checked = ago(40 * MINUTE);
  showChecked(element, checked, now);
  showChecked(element, checked, now + 20 * 1000);
  assert.equal(element.builds, 1);
  showChecked(element, checked, now + MINUTE);
  assert.equal(element.builds, 2);
  assert.equal(element.text(), "Last checked against GitHub 41 minutes ago.");
  // Hours later the same tab says the data in it has grown old.
  showChecked(element, checked, now + 6 * HOUR);
  assert.equal(element.text(), "Last checked against GitHub 6 hours ago. This data may be out of date.");
});

test("with a clock far behind the line gives the date, not an age", () => {
  const element = fakeElement();
  const showChecked = load();
  showChecked(element, ago(0), now - 5 * MINUTE);
  assert.equal(element.text(), "Last checked against GitHub this minute.");
  showChecked(element, ago(0), Date.parse("2020-01-01T00:00:00Z"));
  assert.equal(element.text().replaceAll("\u202f", " "), "Last checked against GitHub Dec 2, 2026, 12:00 PM UTC.");
  assert.equal(element.hidden, false);
});

test("a missing or broken time leaves the line hidden", () => {
  const showChecked = load();
  for (const iso of [undefined, null, "", "not a date"]) {
    const element = fakeElement();
    showChecked(element, iso, now);
    assert.equal(element.hidden, true);
    assert.equal(element.children, null);
  }
});

test("a translation can put the age anywhere, and it follows the page locale", () => {
  const element = fakeElement();
  load("Zuletzt mit GitHub abgeglichen: {age}.", "de")(element, ago(3 * HOUR), now);
  assert.equal(element.text(), "Zuletzt mit GitHub abgeglichen: vor 3 Stunden.");
  const first = fakeElement();
  load("{age}: last check against GitHub")(first, ago(3 * HOUR), now);
  assert.equal(first.children[0], "");
  assert.equal(first.children[1].textContent, "3 hours ago");
  assert.equal(first.children[2], ": last check against GitHub");
});

test("the page has the line right under the count, outside the live region", () => {
  const summary = page.indexOf('<p class="summary" id="summary" aria-live="polite"');
  const line = page.indexOf('<p class="list-checked" id="list-checked" hidden></p>');
  assert.ok(summary > 0 && line > summary, "the line comes after the summary");
  assert.equal(page.slice(summary, line).split("\n").length, 2, "nothing sits between the two");
  // The age changes every minute; a live region would read it out each time.
  assert.doesNotMatch(page.slice(line, page.indexOf("</p>", line)), /aria-live/);
});

test("the line shows the last check, which a recheck moves, and every locale has the sentence", () => {
  assert.match(app, /const checkedAt = data\.checked_at \|\| data\.generated_at;/);
  // Once when the data arrives, and again every minute.
  assert.equal(app.match(/if \(listChecked\) showChecked\(listChecked, checkedAt\);/g).length, 2);
  assert.match(app, /markStale\(\);\n    if \(listChecked\) showChecked\(listChecked, checkedAt\);/);
  const messages = [...i18n.matchAll(/"list\.checked": "([^"\n]*)"/g)].map((match) => match[1]);
  const footers = [...i18n.matchAll(/"footer\.updated": /g)].length;
  assert.ok(footers > 1);
  assert.equal(messages.length, footers);
  for (const message of messages) assert.equal(message.split("{age}").length, 2, message);
});
