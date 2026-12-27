import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/issues/index.html");
const i18n = i18nSource();

test("the footer links to the latest release notes", () => {
  const footer = index.slice(index.indexOf("<footer"), index.indexOf("</footer>"));
  assert.match(footer, /<a href="https:\/\/github.com\/TanbirRamim\/open-source-radar\/releases\/latest"><span (?:class="ext-label" )?data-i18n="footer.releases">/);
});

test("every locale has its own release notes label", () => {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  const english = context.__m.en["footer.releases"];
  for (const [locale, strings] of Object.entries(context.__m)) {
    assert.ok(strings["footer.releases"], `${locale} footer.releases`);
    if (locale !== "en") assert.notEqual(strings["footer.releases"], english, `${locale} is translated`);
  }
});
