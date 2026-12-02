import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const index = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

test("footer links to the guide glossary", () => {
  const footer = index.slice(index.indexOf("<footer"), index.indexOf("</footer>"));
  const match = footer.match(/<a href="[^"]*\/blob\/main\/(guide\/glossary\.md)"\s+data-i18n="footer\.glossary">/);
  assert.ok(match, "footer has the glossary link");
  assert.ok(existsSync(new URL(`../${match[1]}`, import.meta.url)), "glossary file exists");
});

test("every locale translates the glossary link", () => {
  const faq = (i18n.match(/"footer\.faq":/g) || []).length;
  const glossary = (i18n.match(/"footer\.glossary": "[^"]+"/g) || []).length;
  assert.ok(faq > 1);
  assert.equal(glossary, faq);
});
