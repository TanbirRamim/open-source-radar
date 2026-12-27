import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const index = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const readme = readFileSync(new URL("../README.md", import.meta.url), "utf8");

test("start box links to the README section on how issues are picked", () => {
  const start = index.slice(index.indexOf('<section class="start"'), index.indexOf("</section>", index.indexOf('<section class="start"')));
  const match = start.match(/<a href="[^"]*#([a-z-]+)"\s+data-i18n="start\.how">/);
  assert.ok(match, "start box has the how-picks link");
  const anchors = [...readme.matchAll(/^#{2,3} (.+)$/gm)].map((m) =>
    m[1].toLowerCase().replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-"));
  assert.ok(anchors.includes(match[1]), `README has a #${match[1]} heading`);
});
