import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const site = new URL("../site/", import.meta.url);
const page = readFileSync(new URL("index.html", site), "utf8");

test("index links a valid web app manifest", () => {
  assert.match(page, /<link rel="manifest" href="manifest.webmanifest">/);
  const m = JSON.parse(readFileSync(new URL("manifest.webmanifest", site), "utf8"));
  assert.equal(m.name, "Open Source Radar");
  assert.ok(m.short_name && m.short_name.length <= 12, "short name fits under an icon");
  assert.equal(m.start_url, "/open-source-radar/");
  assert.ok(m.start_url.startsWith(m.scope), "start_url inside scope");
  assert.ok(m.icons.length > 0, "has icons");
  for (const icon of m.icons) {
    assert.ok(existsSync(new URL(icon.src, site)), `icon exists: ${icon.src}`);
  }
});
