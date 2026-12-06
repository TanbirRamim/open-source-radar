import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

function loadKeydown(issueCount = 3) {
  const block = app.match(/    const shortcuts = document\.getElementById\("shortcuts"\);[\s\S]*?\n    \}\);\n/)?.[0];
  assert.ok(block, "shortcuts handler is present");
  const body = { tagName: "BODY" };
  let keydown = null;
  const links = Array.from({ length: issueCount }, () => ({
    tagName: "A",
    focus() { document.activeElement = this; },
  }));
  const document = {
    activeElement: body,
    getElementById: () => ({ open: false, showModal() {}, addEventListener() {} }),
    addEventListener: (type, fn) => { if (type === "keydown") keydown = fn; },
  };
  vm.runInNewContext(block, {
    document,
    list: { querySelectorAll: () => links },
    form: { elements: { q: { tagName: "INPUT", value: "", focus() {}, blur() {} } } },
    applyFilters() {},
  });
  const press = (key) => {
    const event = { key, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    keydown(event);
    return event;
  };
  return { body, document, links, press };
}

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
  for (const key of ["title", "search", "clear", "next", "help", "close"]) {
    assert.equal([...i18n.matchAll(new RegExp(`"shortcuts\\.${key}": "`, "g"))].length, locales, key);
  }
});

test("j and k move between .issue-title links without wrapping", () => {
  const { body, document, links, press } = loadKeydown(3);

  press("k");
  assert.equal(document.activeElement, body);
  press("j");
  assert.equal(document.activeElement, links[0]);

  press("j");
  assert.equal(document.activeElement, links[1]);
  press("j");
  assert.equal(document.activeElement, links[2]);
  press("j");
  assert.equal(document.activeElement, links[2]);

  press("k");
  assert.equal(document.activeElement, links[1]);
  press("k");
  assert.equal(document.activeElement, links[0]);
  press("k");
  assert.equal(document.activeElement, links[0]);
});

test("j and k are ignored while focus is in an input, select, or textarea", () => {
  const { document, press } = loadKeydown(3);
  for (const tagName of ["INPUT", "SELECT", "TEXTAREA"]) {
    const field = { tagName };
    document.activeElement = field;
    for (const key of ["j", "k"]) {
      const event = press(key);
      assert.equal(event.defaultPrevented, false);
      assert.equal(document.activeElement, field);
    }
  }
});
