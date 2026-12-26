import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");

test("index has a no-JS fallback in the results area", () => {
  const results = page.slice(page.indexOf('id="results"'));
  const block = results.match(/<noscript>([\s\S]*?)<\/noscript>/);
  assert.ok(block, "noscript inside results");
  assert.ok(block[1].includes('href="../beginner/"'), "links static beginner pages");
  assert.ok(block[1].includes("open-source-radar/tree/main/issues"), "links GitHub issue lists");
  assert.ok(existsSync(new URL("../issues", import.meta.url)), "issues dir exists");
});
