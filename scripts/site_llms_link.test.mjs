import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/issues/index.html");
const i18n = i18nSource();

test("footer links to llms.txt", () => {
  const footer = index.slice(index.indexOf("<footer"), index.indexOf("</footer>"));
  assert.match(footer, /<a href="\.\.\/llms\.txt"><span data-i18n="footer\.llms">/);
});

test("every locale translates the llms.txt label and keeps the file name", () => {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  const english = context.__m.en["footer.llms"];
  for (const [locale, strings] of Object.entries(context.__m)) {
    const label = strings["footer.llms"];
    assert.ok(label?.includes("llms.txt"), `${locale} footer.llms names llms.txt`);
    if (locale !== "en") assert.notEqual(label, english, `${locale} is translated`);
  }
});
