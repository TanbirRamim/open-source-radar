import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

// Every page shares one footer, stamped by scripts/chrome.py (scripts/site_chrome.test.mjs checks the
// rest). This keeps the meta line: who made it, the license and the star link. footer.made and
// footer.openSource are English only for now; t() falls back to English per key in the chrome.
const pages = ["../site/issues/index.html", "../site/first-pr/index.html", "../site/for-you/index.html", "../site/badge/index.html", "../site/404.html"];
const keys = ["footer.made", "footer.openSource", "footer.star"];
const i18n = i18nSource();

function messages() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m;
}

test("every page has the shared footer with the translated meta line", () => {
  for (const path of pages) {
    const html = readFileSync(new URL(path, import.meta.url), "utf8");
    const start = html.indexOf('<footer class="site-footer" id="site-map" data-chrome>');
    const end = html.indexOf("</footer>", start);
    assert.notEqual(start, -1, `${path} has the site footer`);
    const footer = html.slice(start, end);
    for (const key of keys) assert.match(footer, new RegExp(`data-i18n(?:-html)?="${key.replace(".", "\\.")}"`), `${path} ${key}`);
  }
});

test("the archived Orchez line is gone from the footer and from every locale", () => {
  for (const path of pages) assert.doesNotMatch(readFileSync(new URL(path, import.meta.url), "utf8"), /orchez/i, path);
  for (const [locale, table] of Object.entries(messages())) {
    for (const key of ["footer.orchez", "footer.badge", "footer.translate"]) {
      assert.ok(!Object.hasOwn(table, key), `${locale} still has ${key}`);
    }
  }
});
