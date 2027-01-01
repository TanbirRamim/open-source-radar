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

test("data from this minute reads as now, also on a clock up to ten minutes behind", () => {
  const dataAge = loadDataAge("en");
  assert.equal(dataAge(ago(10 * 1000), now), "this minute");
  assert.equal(dataAge(ago(-5 * MINUTE), now), "this minute");
  assert.equal(dataAge(ago(-10 * MINUTE), now), "this minute");
});

test("a clock further behind gives no age, because none would be true", () => {
  const dataAge = loadDataAge("en");
  assert.equal(dataAge(ago(-11 * MINUTE), now), "");
  assert.equal(dataAge(ago(-5 * 365 * DAY), now), "");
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
  assert.match(app, /const age = dataAge\(checkedAt\);/);
  assert.match(app, /if \(age\) addAgeHint\(updated, age\);/);
  assert.doesNotMatch(app, /updated\.textContent \+=/);
});

// A tiny stand-in for the footer <p>: a list of text and <time> nodes, with just enough of the
// DOM (nextSibling, splitText, after) for addAgeHint.
function footer(parts) {
  const nodes = parts.map((part) => (part === "TIME" ? { tag: "time", text: "Dec 2, 2026" } : { nodeType: 3, data: part }));
  const handle = (node) => ({
    get nextSibling() {
      const next = nodes[nodes.indexOf(node) + 1];
      return next && next.nodeType === 3 ? textHandle(next) : next && handle(next);
    },
    after: (added) => nodes.splice(nodes.indexOf(node) + 1, 0, added),
    get textContent() {
      return node.text ?? node.textContent;
    },
    set textContent(value) {
      node.textContent = value;
    },
  });
  const textHandle = (node) => ({
    ...handle(node),
    nodeType: 3,
    data: node.data,
    splitText: (offset) => {
      nodes.splice(nodes.indexOf(node) + 1, 0, { nodeType: 3, data: node.data.slice(offset) });
      node.data = node.data.slice(0, offset);
    },
  });
  return {
    querySelector: (selector) => {
      const node = nodes.find((n) => selector === n.tag || (n.className && selector === `.${n.className}`));
      return node && handle(node);
    },
    append: (added) => nodes.push(added),
    text: () => nodes.map((n) => n.data ?? n.text ?? n.textContent).join(""),
  };
}

function loadAddAgeHint() {
  const source = app.match(/  const AFTER_DATE_UTC = [\s\S]*?\n  function addAgeHint\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "addAgeHint not found");
  globalThis.document = { createElement: () => ({ tag: "span", className: "", textContent: "" }) };
  globalThis.Node = { TEXT_NODE: 3 };
  return new Function(`${source}; return addAgeHint;`)();
}

test("the hint goes after UTC, so the date and its time zone stay together", () => {
  const element = footer(["Issues collected on ", "TIME", " UTC. The list refreshes every 12 hours."]);
  loadAddAgeHint()(element, "5 hours ago");
  assert.equal(element.text(), "Issues collected on Dec 2, 2026 UTC (5 hours ago). The list refreshes every 12 hours.");
});

test("translations with UTC followed by a word or the end keep it with the date too", () => {
  for (const [after, expected] of [
    [" UTC 从 GitHub API 收集。", "Dec 2, 2026 UTC (5 hours ago) 从 GitHub API 收集。"],
    [" UTC", "Dec 2, 2026 UTC (5 hours ago)"],
  ]) {
    const element = footer(["TIME", after]);
    loadAddAgeHint()(element, "5 hours ago");
    assert.equal(element.text(), expected);
  }
});

test("when UTC is glued to a word the hint stays right after the date", () => {
  const element = footer(["Issues ", "TIME", " UTC-তে GitHub API থেকে সংগ্রহ করা হয়েছে।"]);
  loadAddAgeHint()(element, "5 ঘণ্টা আগে");
  assert.equal(element.text(), "Issues Dec 2, 2026 (5 ঘণ্টা আগে) UTC-তে GitHub API থেকে সংগ্রহ করা হয়েছে।");
});

test("the hint follows the date when a translation puts it later in the sentence", () => {
  const element = footer(["L'elenco si aggiorna ogni 12 ore, raccolto il ", "TIME", "."]);
  loadAddAgeHint()(element, "5 ore fa");
  assert.equal(element.text(), "L'elenco si aggiorna ogni 12 ore, raccolto il Dec 2, 2026 (5 ore fa).");
});

test("without a <time> element the hint goes at the end", () => {
  const element = footer(["Issues collected on some date UTC."]);
  loadAddAgeHint()(element, "5 hours ago");
  assert.equal(element.text(), "Issues collected on some date UTC. (5 hours ago)");
});

test("the visible hint and the hover title share one dataAge, so they never disagree", () => {
  assert.equal(app.match(/function dataAge\(/g)?.length, 1);
  assert.match(app, /const age = dataAge\(isoDate\);\n    time\.title = age \? `\$\{exact\} UTC \(\$\{age\}\)` : `\$\{exact\} UTC`;/);
});

test("the hint is its own element, so a tab left open can refresh it", () => {
  const element = footer(["Issues collected on ", "TIME", " UTC."]);
  loadAddAgeHint()(element, "5 hours ago");
  const hint = element.querySelector(".age-hint");
  assert.ok(hint, "the hint is not wrapped in its own element");
  assert.equal(hint.textContent, " (5 hours ago)");
  assert.match(app, /setInterval\(\(\) => \{\n        refreshAgeHint\(updated, checkedAt\);[\s\S]*?\n      \}, 60 \* 1000\);/);
});

test("a refresh updates both the visible hint and the hover title", () => {
  const source = app.match(/  function refreshAgeHint\([\s\S]*?\n  \}\n/)?.[0];
  assert.ok(source, "refreshAgeHint not found");
  const hint = { textContent: " (5 hours ago)" };
  const time = { title: "Dec 2, 2026, 9:00 AM UTC (5 hours ago)" };
  const element = { querySelector: (selector) => (selector === "time" ? time : hint) };
  const refresh = new Function("dataAge", `${source}; return refreshAgeHint;`)(() => "7 hours ago");
  refresh(element, "2026-12-02T09:00:00Z");
  assert.equal(hint.textContent, " (7 hours ago)");
  assert.equal(time.title, "Dec 2, 2026, 9:00 AM UTC (7 hours ago)");
});
