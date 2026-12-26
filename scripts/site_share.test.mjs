import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = i18nSource();

test("filtered views get a copy-link button", () => {
  assert.match(html, /<p class="share-view" id="share-view" hidden><button type="button" class="link-button" id="share-link"/);
  assert.match(html, /id="share-status"/);
  assert.match(app, /shareView\.hidden = !hasFilter;/);
  assert.match(app, /shareLink\.addEventListener\("click"[\s\S]*?clipboard\.writeText\(location\.href\)/);
});

test("every locale translates the share button", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.ok(locales >= 17);
  assert.equal([...i18n.matchAll(/"share\.copy": "/g)].length, locales);
  assert.equal([...i18n.matchAll(/"share\.copied": "/g)].length, locales);
});
