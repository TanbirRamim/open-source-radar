import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

test("filtered views get a copy-link button", () => {
  assert.match(html, /<p class="share-view" id="share-view" hidden><button type="button" class="link-button" id="share-link"/);
  assert.match(html, /id="share-status"/);
  assert.match(app, /shareView\.hidden = !hasFilter;/);
  assert.match(app, /shareLink\.addEventListener\("click"[\s\S]*?clipboard\.writeText\(location\.href\)/);
});

test("every locale translates the share button", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{/g)].length;
  assert.ok(locales >= 17);
  assert.equal([...i18n.matchAll(/"share\.copy": "/g)].length, locales);
  assert.equal([...i18n.matchAll(/"share\.copied": "/g)].length, locales);
});
