import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const index = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

test("footer links to the guide glossary", () => {
  const footer = index.slice(index.indexOf("<footer"), index.indexOf("</footer>"));
  // The footer is stamped by scripts/chrome.py: the label is a keyed span inside the link.
  const match = footer.match(/<a href="[^"]*\/blob\/main\/(guide\/glossary\.md)"><span (?:class="ext-label" )?data-i18n="footer\.glossary">/);
  assert.ok(match, "footer has the glossary link");
  assert.ok(existsSync(new URL(`../${match[1]}`, import.meta.url)), "glossary file exists");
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
