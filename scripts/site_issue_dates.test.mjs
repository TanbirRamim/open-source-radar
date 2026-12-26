import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

test("issue dates are <time> elements in the row template", () => {
  const template = html.match(/<template id="issue-template">([\s\S]*?)<\/template>/)?.[1] ?? "";
  assert.match(template, /<time class="updated"><\/time>/);
  assert.match(template, /<time class="opened"><\/time>/);
});

test("both relative dates get datetime and an exact-date tooltip", () => {
  assert.match(app, /setAgo\(node\.querySelector\("\.updated"\), issue\.updated,/);
  assert.match(app, /setAgo\(node\.querySelector\("\.opened"\), issue\.created,/);
  const body = app.match(/function setAgo\(element, isoDate, text\) \{([^}]*)\}/)?.[1] ?? "";
  assert.match(body, /element\.dateTime = isoDate;/);
  assert.match(body, /element\.title = exactDate\(isoDate\);/);
});

test("exactDate keeps the calendar day in UTC", () => {
  const source = app.match(/function exactDate\(isoDate\) \{[\s\S]*?\n  \}/)?.[0];
  assert.ok(source, "exactDate not found");
  const exactDate = new Function("locale", `${source}; return exactDate;`)("en-US");
  assert.equal(exactDate("2026-11-29"), "Nov 29, 2026");
  assert.equal(exactDate("2026-01-01"), "Jan 1, 2026");
});
