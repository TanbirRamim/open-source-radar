import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

test("filtered page title uses pipe separators instead of middle dots", () => {
  const match = app.match(/document\.title = scope[\s\S]*?;/);
  assert.ok(match, "expected filtered document.title assignment in site/assets/app.js");
  const block = match[0];
  assert.match(block, /`\$\{scope\} \| \$\{countLabel\} \| Open Source Radar`/);
  assert.match(block, /`\$\{countLabel\} \| Open Source Radar`/);
  assert.doesNotMatch(block, /·/);
});

test("the home page's feed link title uses the same separator", () => {
  const index = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const feed = index.match(/<link rel="alternate" type="application\/rss\+xml" title="([^"]*)"/);
  assert.ok(feed, "expected the RSS autodiscovery link in site/issues/index.html");
  assert.equal(feed[1], "All beginner issues | Open Source Radar");
});
