// The keyboard always has a visible place to be: menus close when focus moves on, every row of the phone menu
// can be reached on a short screen, and an action that removes what had focus hands it to something close by.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { parse, px, sheet, value } from "./css_rules.mjs";

const style = parse(sheet("style.css"));
const app = sheet("app.js");

// An element with just what these handlers touch. `inside` lists what it contains besides itself.
function el(extra = {}) {
  const classes = new Set(extra.classes);
  const node = {
    attrs: {}, listeners: {}, inside: [], open: false, hidden: false, focused: 0, textContent: "",
    classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)), contains: (name) => classes.has(name), add: (name) => classes.add(name) },
    setAttribute(name, text) { node.attrs[name] = String(text); },
    getAttribute: (name) => node.attrs[name] ?? null,
    addEventListener(type, fn) { (node.listeners[type] ||= []).push(fn); },
    fire(type, event = {}) { for (const fn of node.listeners[type] || []) fn({ preventDefault() {}, target: node, ...event }); },
    contains: (other) => other === node || node.inside.includes(other),
    focus() { node.focused += 1; },
    append(child) { node.inside.push(child); },
    querySelector: () => null, querySelectorAll: () => [], matches: () => false, closest: () => null,
    ...extra, classes,
  };
  return node;
}

function chrome({ header = null, menus = [], byId = {} } = {}) {
  const doc = el({
    documentElement: el({ style: { setProperty() {} }, hasAttribute: () => false, removeAttribute() {} }),
    body: el(),
    querySelector: (selector) => (selector === ".site-header" ? header : null),
    querySelectorAll: (selector) => (selector === "details.row-more[open]" ? menus.filter((menu) => menu.open) : []),
    getElementById: (id) => byId[id] ?? null,
    createElement: () => el(),
  });
  const timers = [];
  const window = { __radarChromeNoRun: true, addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) };
  vm.runInNewContext(sheet("site.js"), { window, document: doc, Intl, URLSearchParams, setTimeout: (fn) => timers.push(fn), clearTimeout() {} });
  return { api: window.RadarChrome, doc, timers };
}

test("the phone menu fits under the pinned header on any screen, and scrolls when its rows don't fit", () => {
  for (const [width, height] of [[320, 256], [667, 375], [844, 390], [375, 812], [1024, 600], [1200, 390]]) {
    const screen = { width, height };
    const vars = { "--header-h": value(style, [":root"], "--header-h", screen), vh: height / 100 };
    const max = px(value(style, [".site-nav"], "max-height", screen), vars);
    assert.ok(px(vars["--header-h"]) + max <= height, `the sheet ends on the screen at ${width}x${height}`);
    assert.equal(value(style, [".site-nav"], "overflow-y", screen), "auto");
    // The sheet starts lower while the announcement bar shows above the header. Scrolling past the sheet's end
    // has to move the page, or its last row stays below the screen.
    assert.equal(value(style, [".site-nav"], "overscroll-behavior", screen), null);
  }
  // The row of links on wide screens has no scroll box, which would clip the focus rings.
  assert.equal(value(style, [".site-nav"], "overflow-y", { width: 1280, height: 800 }), null);
});

test("the phone menu closes when focus leaves the header, and stays open inside it", () => {
  const theme = el();
  const toggle = el();
  const link = el();
  const outside = el();
  const header = el({ inside: [toggle, link, theme] });
  header.querySelector = (selector) => (selector === ".menu-toggle" ? toggle : selector === ".site-nav a" ? link : null);
  header.querySelectorAll = (selector) => (selector === ".site-nav a" ? [link] : []);
  const { api, doc } = chrome({ header });
  api.setupMenu(doc);
  toggle.fire("click");
  assert.equal(toggle.attrs["aria-expanded"], "true");
  doc.fire("focusin", { target: theme });
  assert.equal(toggle.attrs["aria-expanded"], "true");
  doc.fire("focusin", { target: outside });
  assert.equal(toggle.attrs["aria-expanded"], "false");
  assert.ok(!header.classes.has("menu-open"));
});

test("a row's More menu closes when focus moves past it", () => {
  const item = el();
  const menu = el({ open: true, inside: [item] });
  const { api, doc } = chrome({ menus: [menu] });
  api.run(doc);
  doc.fire("focusin", { target: item });
  assert.ok(menu.open);
  // Safari, with the mouse down on a menu row: focus goes to the list around the menu.
  doc.fire("focusin", { target: el({ inside: [menu, item], querySelector: (selector) => (selector === "details.row-more[open]" ? menu : null) }) });
  assert.ok(menu.open, "the click still has something to land on");
  doc.fire("focusin", { target: el() });
  assert.ok(!menu.open);
});

test("on a phone a row's More menu is as wide as its card, wherever the button wraps to", () => {
  for (const width of [320, 390, 640]) {
    const screen = { width, height: 800 };
    assert.equal(value(style, [".row-more"], "position", screen), "static", `the button doesn't hold the menu at ${width}`);
    assert.equal(value(style, [".issue-actions"], "position", screen), "relative", `its row does at ${width}`);
    assert.deepEqual([value(style, [".row-menu"], "left", screen), value(style, [".row-menu"], "right", screen)], ["0", "0"]);
  }
  assert.equal(value(style, [".row-more"], "position", { width: 1280, height: 800 }), "relative");
});

test("Stop tracking leaves the keyboard on the row's More button", () => {
  for (const file of ["app.js", "for-you.js"]) {
    const stop = sheet(file).match(/\n      trackStop\.addEventListener\("click", (\(\) => \{[\s\S]*?\n      \})\);/)?.[1];
    assert.ok(stop, file);
    const summary = el();
    const trackButton = el({ closest: () => el({ querySelector: (selector) => (selector === "summary" ? summary : null) }) });
    const tracker = { update: () => ({}), untrack: () => ({}), load: () => ({}), save() {} };
    vm.runInNewContext(`(${stop})()`, { tracker, trackedIssues: {}, storage: {}, siteStorage() {}, renderTrack() {}, issue: { url: "" }, trackButton });
    assert.deepEqual([summary.focused, trackButton.focused], [1, 0], `${file}: a button in a closed menu takes no focus`);
  }
});

test("a copy button's result is said aloud on pages with no status line of their own", () => {
  const byId = {};
  const { api, doc, timers } = chrome({ byId });
  api.say(doc, "Copied");
  const line = doc.body.inside[0];
  assert.equal(line.attrs["aria-live"], "polite");
  assert.equal(line.className, "visually-hidden");
  assert.equal(line.textContent, "", "the region is on the page before its text");
  timers.forEach((fn) => fn());
  assert.equal(line.textContent, "Copied");
  byId["radar-say"] = line;
  api.say(doc, "Copied");
  assert.equal(doc.body.inside.length, 1, "one region, used again");
  for (const file of ["learn.js", "badge.js"]) assert.match(sheet(file), /window\.RadarChrome\?\.say\?\.\(document, button\.textContent\)/, file);
});

test("after the issue list is drawn again, focus that lost its element goes to the list", () => {
  const keepFocus = app.match(/\n  function keepFocus\(focused\) \{[\s\S]*?\n  \}\n/)?.[0];
  assert.ok(keepFocus, "keepFocus is in app.js");
  let top = 200;
  let scrolled = 0;
  const results = el({ getBoundingClientRect: () => ({ top }), scrollIntoView: () => (scrolled += 1) });
  const context = { window: { innerHeight: 390 }, document: { getElementById: (id) => (id === "results" ? results : null) } };
  vm.runInNewContext(keepFocus, context);
  const moves = (node) => { const before = results.focused; context.keepFocus(node); return results.focused > before; };
  assert.ok(moves(el({ isConnected: false })), "a label in a row that was drawn again");
  assert.ok(moves(el({ isConnected: true, disabled: true })), "Clear filters turned itself off");
  assert.ok(moves(el({ isConnected: true, closest: (selector) => (selector === "[hidden]" ? el() : null) })), "the empty state hid");
  assert.ok(!moves(el({ isConnected: true })), "a filter keeps its place");
  assert.ok(!moves(null));
  assert.equal(scrolled, 0, "a list on the screen stays where it is");
  top = 596;
  assert.ok(moves(el({ isConnected: false })));
  assert.equal(scrolled, 1, "one below a low window is brought up");
  // Every change to the list goes through applyFilters: it looks before it draws and checks after.
  const apply = app.match(/\n  function applyFilters\([\s\S]*?\n  \}\n/)[0];
  assert.ok(apply.indexOf("const focused = document.activeElement;") < apply.indexOf("list.replaceChildren()"));
  assert.ok(apply.trimEnd().endsWith("keepFocus(focused);\n  }"));
});

test("More filters, opened with a key, moves focus to the first filter it opened", () => {
  const handler = app.match(/moreFiltersButton\?\.addEventListener\("click", (\(event\) => \{[\s\S]*?\n  \})\);/)?.[1];
  assert.ok(handler);
  const first = el();
  let open = false;
  const context = { form: { classList: { toggle: () => (open = !open) }, querySelector: (selector) => (selector === ".field-advanced select" ? first : null) }, updateMoreFilters() {} };
  const click = vm.runInNewContext(`(${handler})`, context);
  click({ detail: 0 });
  assert.equal(first.focused, 1);
  click({ detail: 0 });
  assert.equal(first.focused, 1, "closing leaves focus on the button");
  click({ detail: 1 });
  assert.equal(first.focused, 1, "a tap doesn't jump into a select");
});

test("the guide's chapter list is a tab stop only where it folds", () => {
  for (const [narrow, tabIndex] of [[true, 0], [false, -1]]) {
    const summary = el();
    const fold = el({ open: true, querySelector: (selector) => (selector === "summary" ? summary : null) });
    const document = el({ readyState: "complete", querySelector: (selector) => (selector === ".ch-nav-fold" ? fold : null) });
    const window = { matchMedia: () => ({ matches: narrow, addEventListener() {} }) };
    vm.runInNewContext(sheet("learn.js"), { window, document, navigator: {}, localStorage: { getItem: () => null, setItem() {} } });
    assert.equal(fold.open, !narrow);
    assert.equal(summary.tabIndex, tabIndex);
  }
});

// Every page, rendered or committed.
function pages(dir = new URL("../site/", import.meta.url)) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory()
    ? pages(new URL(`${entry.name}/`, dir))
    : entry.name.endsWith(".html") ? [readFileSync(new URL(entry.name, dir), "utf8")] : []));
}

test("the line that says a page is in English sits below the pinned header, not in it", () => {
  const withHeader = pages().filter((html) => html.includes('<header class="site-header"'));
  assert.ok(withHeader.length >= 6);
  for (const html of withHeader) {
    const header = html.match(/<header class="site-header"[\s\S]*?<\/header>/)[0];
    assert.doesNotMatch(header, /untranslated/);
    // data-chrome: i18n.js writes it in the reader's language though the page is not.
    assert.match(html, /<\/header>\s*<aside class="untranslated" data-chrome hidden>\s*<p class="wrap" data-i18n-html="chrome\.untranslated">/);
  }
  assert.equal(value(style, [".untranslated"], "position", { width: 375, height: 812 }), null);
});
