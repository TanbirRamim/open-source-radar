import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const i18n = i18nSource();

function loadKeydown(issueCount = 3, storage = new Map()) {
  const block = app.match(/    const shortcuts = document\.getElementById\("shortcuts"\);[\s\S]*?document\.addEventListener\("keydown",[\s\S]*?\n    \}\);\n/)?.[0];
  assert.ok(block, "shortcuts handler is present");
  const body = { tagName: "BODY" };
  let keydown = null;
  const links = Array.from({ length: issueCount }, (_, i) => ({
    tagName: "A",
    textContent: `Issue ${i}`,
    focus() { document.activeElement = this; },
  }));
  // Each card holds its title link plus a label link, like the real issue template.
  const cards = links.map((link) => {
    const label = { tagName: "A", focus() { document.activeElement = this; } };
    const hide = { tagName: "BUTTON", hidden: false, clicks: 0, click() { this.clicks += 1; } };
    const onlyRepo = { tagName: "BUTTON", hidden: false, clicks: 0, click() { this.clicks += 1; } };
    const save = {
      tagName: "BUTTON", hidden: false, clicks: 0, pressed: false,
      click() { this.clicks += 1; this.pressed = !this.pressed; },
      getAttribute(name) { return name === "aria-pressed" ? String(this.pressed) : null; },
    };
    return {
      label,
      hide,
      onlyRepo,
      save,
      contains: (el) => el === link || el === label,
      querySelector: (selector) => (
        selector === ".hide-repo" ? hide
          : selector === ".only-repo" ? onlyRepo
            : selector === ".save-issue" ? save
              : link
      ),
    };
  });
  const hideStatus = { textContent: "" };
  const dialog = { open: false, showModal() { this.open = true; }, addEventListener() {} };
  const toggle = {
    checked: true,
    addEventListener(type, handler) { if (type === "change") this.change = handler; },
  };
  const document = {
    activeElement: body,
    getElementById: (id) => id === "shortcuts-enabled" ? toggle : dialog,
    addEventListener: (type, fn) => { if (type === "keydown") keydown = fn; },
  };
  const form = {
    resets: 0,
    reset() { this.resets += 1; },
    elements: { q: { tagName: "INPUT", value: "", focus() { document.activeElement = this; }, blur() { document.activeElement = body; } } },
  };
  vm.runInNewContext(block, {
    document,
    siteStorage: () => ({ getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) }),
    list: { children: cards },
    form,
    hideStatus,
    t: (key, { title }) => `${key}:${title}`,
    applyFilters() {},
  });
  const press = (key, modifiers = {}) => {
    const event = { key, ...modifiers, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    keydown(event);
    return event;
  };
  return { body, cards, dialog, document, form, hideStatus, links, press, toggle };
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
  const { document, dialog, press } = loadKeydown();

  const editable = { tagName: "DIV", isContentEditable: true };
  document.activeElement = editable;

  for (const key of ["/", "?"]) {
    assert.equal(press(key).defaultPrevented, false);
    assert.equal(document.activeElement, editable);
    assert.equal(dialog.open, false);
  }
  document.activeElement = { tagName: "BODY" };
  assert.equal(press("?").defaultPrevented, true);
  assert.equal(dialog.open, true);
});

test("single-key shortcuts do nothing inside a contenteditable", () => {
  const { document, press } = loadKeydown(3);
  const editable = { tagName: "DIV", isContentEditable: true };
  document.activeElement = editable;
  for (const key of ["j", "k", "h", "p", "s", "r"]) {
    assert.equal(press(key).defaultPrevented, false, key);
    assert.equal(document.activeElement, editable, key);
  }
});

test("every locale translates the dialog", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  assert.ok(locales >= 17);
  for (const key of ["title", "search", "clear", "next", "hide", "project", "save", "reset", "help", "close", "enabled"]) {
    assert.equal([...i18n.matchAll(new RegExp(`"shortcuts\\.${key}": "`, "g"))].length, locales, key);
  }
});

test("the p shortcut label is translated, not copied from English", () => {
  const english = "Show only the focused issue's project";
  assert.equal(i18n.split(`"shortcuts.project": "${english}"`).length - 1, 1);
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

test("j moves on from the card that holds focus, not back to the top", () => {
  const { cards, document, links, press } = loadKeydown(3);
  cards[1].label.focus();
  press("j");
  assert.equal(document.activeElement, links[2]);
  cards[1].label.focus();
  press("k");
  assert.equal(document.activeElement, links[0]);
});

test("j and k do nothing while the shortcuts dialog is open or in an editable element", () => {
  const { body, dialog, document, press } = loadKeydown(3);
  dialog.open = true;
  assert.equal(press("j").defaultPrevented, false);
  assert.equal(document.activeElement, body);
  dialog.open = false;
  const editable = { tagName: "DIV", isContentEditable: true };
  document.activeElement = editable;
  assert.equal(press("j").defaultPrevented, false);
  assert.equal(document.activeElement, editable);
});

test("j and k with a modifier key are left to the browser", () => {
  const { body, document, press } = loadKeydown(3);
  for (const modifier of ["ctrlKey", "metaKey", "altKey"]) {
    assert.equal(press("j", { [modifier]: true }).defaultPrevented, false, modifier);
    assert.equal(document.activeElement, body, modifier);
  }
});

test("h hides the project of the focused card", () => {
  const { cards, links, press } = loadKeydown(3);
  links[1].focus();
  assert.equal(press("h").defaultPrevented, true);
  assert.deepEqual(cards.map((card) => card.hide.clicks), [0, 1, 0]);
  cards[2].label.focus();
  press("h");
  assert.equal(cards[2].hide.clicks, 1);
});

test("h does nothing without a focused card, in a field, or when the button is hidden", () => {
  const { cards, document, links, press } = loadKeydown(2);
  assert.equal(press("h").defaultPrevented, false);
  document.activeElement = { tagName: "INPUT" };
  press("h");
  cards[0].hide.hidden = true;
  links[0].focus();
  assert.equal(press("h").defaultPrevented, false);
  assert.equal(press("h", { ctrlKey: true }).defaultPrevented, false);
  assert.deepEqual(cards.map((card) => card.hide.clicks), [0, 0]);
});

test("p filters to the project of the focused card", () => {
  const { cards, links, press } = loadKeydown(3);
  links[1].focus();
  assert.equal(press("p").defaultPrevented, true);
  assert.deepEqual(cards.map((card) => card.onlyRepo.clicks), [0, 1, 0]);
  cards[2].label.focus();
  press("p");
  assert.equal(cards[2].onlyRepo.clicks, 1);
});

test("p does nothing without a focused card, while typing in search, with the dialog open, or when hidden", () => {
  const { cards, dialog, document, form, links, press } = loadKeydown(2);
  assert.equal(press("p").defaultPrevented, false);
  document.activeElement = form.elements.q;
  assert.equal(press("p").defaultPrevented, false);
  links[0].focus();
  dialog.open = true;
  assert.equal(press("p").defaultPrevented, false);
  dialog.open = false;
  cards[0].onlyRepo.hidden = true;
  assert.equal(press("p").defaultPrevented, false);
  cards[0].onlyRepo.hidden = false;
  assert.equal(press("p", { ctrlKey: true }).defaultPrevented, false);
  assert.deepEqual(cards.map((card) => card.onlyRepo.clicks), [0, 0]);
});

test("s toggles save on the focused card", () => {
  const { cards, links, press } = loadKeydown(3);
  links[1].focus();
  assert.equal(press("s").defaultPrevented, true);
  assert.deepEqual(cards.map((card) => card.save.clicks), [0, 1, 0]);
  cards[2].label.focus();
  press("s");
  assert.equal(cards[2].save.clicks, 1);
});

test("s announces the new saved state", () => {
  const { hideStatus, links, press } = loadKeydown(2);
  links[0].focus();
  press("s");
  assert.equal(hideStatus.textContent, "saved.announceOn:Issue 0");
  press("s");
  assert.equal(hideStatus.textContent, "saved.announceOff:Issue 0");
});

test("every locale announces save and unsave", () => {
  const locales = [...i18n.matchAll(/\n    ([a-z]{2}): \{|\.RadarLocales \|\| \{\}\)\.([a-z]{2}) = \{/g)].length;
  for (const key of ["announceOn", "announceOff"]) {
    const values = [...i18n.matchAll(new RegExp(`"saved\\.${key}": "([^"]+)"`, "g"))];
    assert.equal(values.length, locales, key);
    for (const [, value] of values) assert.match(value, /\{title\}/);
  }
});

test("s does nothing without a focused card, in a field, with the dialog open, or with a modifier", () => {
  const { cards, dialog, document, links, press } = loadKeydown(2);
  assert.equal(press("s").defaultPrevented, false);
  document.activeElement = { tagName: "INPUT" };
  press("s");
  links[0].focus();
  dialog.open = true;
  assert.equal(press("s").defaultPrevented, false);
  dialog.open = false;
  assert.equal(press("s", { ctrlKey: true }).defaultPrevented, false);
  assert.deepEqual(cards.map((card) => card.save.clicks), [0, 0]);
});

test("r resets every filter, but not while typing or with the dialog open", () => {
  const { dialog, document, form, links, press } = loadKeydown(2);
  assert.equal(press("r").defaultPrevented, true);
  links[1].focus();
  press("r");
  assert.equal(form.resets, 2);
  assert.equal(press("r", { metaKey: true }).defaultPrevented, false);
  dialog.open = true;
  press("r");
  dialog.open = false;
  for (const tagName of ["INPUT", "SELECT", "TEXTAREA"]) {
    document.activeElement = { tagName };
    assert.equal(press("r").defaultPrevented, false, tagName);
  }
  assert.equal(form.resets, 2);
  assert.match(app, /addEventListener\("reset", \(\) => setTimeout\(\(\) => \{\s*form\.elements\.repo\.value = "";/);
});

test("the checkbox disables all character shortcuts and remembers the preference", () => {
  const storage = new Map();
  const initial = loadKeydown(2, storage);
  assert.equal(initial.toggle.checked, true);
  initial.toggle.checked = false;
  initial.toggle.change();
  const reloaded = loadKeydown(2, storage);
  assert.equal(reloaded.toggle.checked, false);
  reloaded.links[0].focus();
  for (const key of ["?", "/", "j", "k", "h", "p", "s", "r"]) {
    assert.equal(reloaded.press(key).defaultPrevented, false, key);
    assert.equal(reloaded.document.activeElement, reloaded.links[0], key);
  }
  reloaded.form.elements.q.focus();
  reloaded.form.elements.q.value = "query";
  assert.equal(reloaded.press("Escape").defaultPrevented, true);
  assert.equal(reloaded.form.elements.q.value, "");
  reloaded.toggle.checked = true;
  reloaded.toggle.change();
  assert.equal(loadKeydown(2, storage).press("/").defaultPrevented, true);
});

test("the shortcut list fades while character shortcuts are off", () => {
  const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");
  assert.match(css, /\.shortcuts:has\(#shortcuts-enabled:not\(:checked\)\) dl \{ opacity: 0\.55; \}/);
});
