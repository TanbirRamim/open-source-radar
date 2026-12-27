import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/issues/index.html");
const app = read("../site/assets/app.js");
const site = read("../site/assets/site.js");
const css = read("../site/assets/style.css");
const i18n = i18nSource();

test("the page has a hidden back to top link after main, before the footer", () => {
  assert.match(index, /<\/main>[\s\S]*?<a class="back-to-top" id="back-to-top" href="#top" data-i18n="backToTop" hidden>[\s\S]*?<footer/);
});

test("site.js shows it only far down a long page, and app.js no longer handles it", () => {
  assert.match(site, /link\.hidden = !tall \|\| y < 1200/);
  assert.match(site, /scrollHeight > 3 \* window\.innerHeight/);
  assert.match(site, /prefers-reduced-motion: reduce/);
  // On phones it waits for the reader to scroll back up, and stays off the What next block and footer.
  assert.match(site, /peak - y < 300/);
  assert.match(site, /nav\.next, footer\.site-footer/);
  assert.doesNotMatch(app, /back-to-top/);
});

test("the link is fixed on screen and left out of print", () => {
  assert.match(css, /\.back-to-top \{\s*position: fixed;/);
  assert.match(css, /dialog, \.back-to-top \{ display: none !important; \}/);
});

test("every locale translates the back to top label", () => {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  const english = context.__m.en.backToTop;
  assert.equal(english, "Back to top");
  for (const [locale, strings] of Object.entries(context.__m)) {
    assert.ok(strings.backToTop, `${locale} backToTop`);
    if (locale !== "en") assert.notEqual(strings.backToTop, english, `${locale} is translated`);
  }
});
