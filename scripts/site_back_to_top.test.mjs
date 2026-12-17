import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/index.html");
const app = read("../site/assets/app.js");
const css = read("../site/assets/style.css");
const i18n = read("../site/assets/i18n.js");

test("the page has a hidden back to top link after main", () => {
  assert.match(index, /<\/main>\s*<a class="back-to-top" id="back-to-top" href="#top" data-i18n="backToTop" hidden>/);
});

test("the link only shows once the reader has scrolled far down", () => {
  assert.match(app, /backToTop\.hidden = window\.scrollY < 1200/);
  assert.match(app, /prefers-reduced-motion: reduce/);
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
