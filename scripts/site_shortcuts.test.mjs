import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

test("shortcuts dialog lists every key the page handles", () => {
  const dialog = html.match(/<dialog class="shortcuts" id="shortcuts"[\s\S]*?<\/dialog>/)?.[0];
  assert.ok(dialog, "dialog is present");
  const listed = [...dialog.matchAll(/<kbd>([^<]+)<\/kbd>/g)].map((m) => m[1]);
  const handled = [...app.matchAll(/event\.key === "([^"]+)"/g)].map((m) => (m[1] === "Escape" ? "Esc" : m[1]));
  assert.deepEqual([...new Set(handled)].sort(), listed.sort());
  assert.match(dialog, /<form method="dialog">/);
});

test("? and the footer button open the dialog, not while typing", () => {
  assert.match(html, /id="shortcuts-open"/);
  assert.match(app, /getElementById\("shortcuts-open"\)\.addEventListener\("click", \(\) => shortcuts\.showModal\(\)\)/);
  assert.match(app, /event\.key === "\?" &&\s*!shortcuts\.open &&\s*!\["INPUT", "SELECT", "TEXTAREA"\]/);
});

test("every locale translates the dialog", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{/g)].length;
  assert.ok(locales >= 17);
  for (const key of ["title", "search", "clear", "help", "close"]) {
    assert.equal([...i18n.matchAll(new RegExp(`"shortcuts\\.${key}": "`, "g"))].length, locales, key);
  }
});
