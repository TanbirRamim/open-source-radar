import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { i18nSource } from "./i18n_source.mjs";

const index = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const i18n = i18nSource();

test("footer links to the guide glossary", () => {
  const footer = index.slice(index.indexOf("<footer"), index.indexOf("</footer>"));
  // The footer is stamped by scripts/chrome.py: the label is a keyed span inside the link.
  // The glossary is rendered on the site as learn/glossary/ from guide/glossary.md.
  const match = footer.match(/<a href="(?:\.\.\/)*(learn\/glossary\/)"><span data-i18n="footer\.glossary">/);
  assert.ok(match, "footer has the glossary link");
  assert.ok(existsSync(new URL("../guide/glossary.md", import.meta.url)), "glossary source exists");
  assert.ok(existsSync(new URL(`../site/${match[1]}index.html`, import.meta.url)), "glossary page exists");
});

test("every locale translates the glossary link", () => {
  const faq = (i18n.match(/"footer\.faq":/g) || []).length;
  const glossary = (i18n.match(/"footer\.glossary": "[^"]+"/g) || []).length;
  assert.ok(faq > 1);
  assert.equal(glossary, faq);
});

test("every localized glossary folder the site links to exists", () => {
  const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
  const folders = app.match(/const GLOSSARY_FOLDERS = \{([^}]*)\}/);
  assert.ok(folders, "GLOSSARY_FOLDERS in site/assets/app.js");
  const names = [...folders[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  assert.ok(names.includes("pl"), "Polish visitors get the Polish glossary");
  for (const name of names) {
    assert.ok(existsSync(new URL(`../guide/${name}/glossary.md`, import.meta.url)), `guide/${name}/glossary.md exists`);
  }
});
