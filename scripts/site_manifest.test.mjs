import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const site = new URL("../site/", import.meta.url);
const page = readFileSync(new URL("index.html", site), "utf8");
const m = JSON.parse(readFileSync(new URL("manifest.webmanifest", site), "utf8"));

test("index links a valid web app manifest", () => {
  assert.match(page, /<link rel="manifest" href="manifest.webmanifest">/);
  assert.equal(m.name, "Open Source Radar");
  assert.ok(m.short_name && m.short_name.length <= 12, "short name fits under an icon");
  assert.ok(m.icons.length > 0, "has icons");
  for (const icon of m.icons) {
    assert.ok(existsSync(new URL(icon.src, site)), `icon exists: ${icon.src}`);
  }
});

test("manifest start_url and scope are the site root wherever the site is served", () => {
  // Both resolve against the manifest's own URL, so "./" is the folder the site lives in: the
  // domain root on radar.tanbirramim.com, /<repo>/ on a github.io project site.
  assert.equal(m.start_url, "./");
  assert.equal(m.scope, "./");
  for (const root of ["https://radar.tanbirramim.com/", "https://octocat.github.io/open-source-radar/"]) {
    const manifestUrl = new URL("manifest.webmanifest", root);
    const start = new URL(m.start_url, manifestUrl).href;
    const scope = new URL(m.scope, manifestUrl).href;
    assert.equal(start, root);
    assert.equal(scope, root);
    assert.ok(start.startsWith(scope), "start_url inside scope");
  }
});
