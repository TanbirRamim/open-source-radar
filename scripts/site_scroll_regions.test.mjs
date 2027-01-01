import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// Wide tables (stats, report, welcoming) scroll sideways in a .table-scroll box on phones. axe flags a
// box like that when the keyboard can't reach it (scrollable-region-focusable), so site.js makes the
// overflowing ones focusable, names them after the nearest heading and leaves the rest alone.
const site = readFileSync(new URL("../site/assets/site.js", import.meta.url), "utf8");

class Node {
  constructor(tagName, { text = "", scrollWidth = 0, clientWidth = 0 } = {}) {
    Object.assign(this, { tagName, textContent: text, scrollWidth, clientWidth, attrs: {}, listeners: {} });
    this.parentElement = null;
    this.previousElementSibling = null;
  }
  getAttribute(name) { return this.attrs[name] ?? null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  hasAttribute(name) { return name in this.attrs; }
  removeAttribute(name) { delete this.attrs[name]; }
  querySelector() { return null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
}

function run(boxes, extra = {}) {
  const doc = new Node("#document");
  doc.documentElement = new Node("HTML");
  doc.querySelectorAll = (sel) => (sel === ".table-scroll" ? boxes : []);
  doc.querySelector = () => null;
  doc.getElementById = () => null;
  const window = {
    __radarChromeNoRun: true,
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    listeners: {},
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    ...extra,
  };
  vm.runInNewContext(site, { window, document: doc, URLSearchParams, Intl });
  window.RadarChrome.run(doc);
  return { doc, window };
}

function inSection(heading, box) {
  const section = new Node("SECTION");
  const h2 = new Node("H2", { text: ` ${heading} ` });
  const intro = new Node("P", { text: "Some words." });
  intro.previousElementSibling = h2;
  box.previousElementSibling = intro;
  box.parentElement = section;
  return box;
}

test("a table box that overflows gets focus, a group role and the heading as its name", () => {
  const box = inSection("Languages with the most free beginner issues", new Node("DIV", { scrollWidth: 620, clientWidth: 335 }));
  run([box]);
  assert.equal(box.getAttribute("tabindex"), "0");
  // A region would be a second landmark with the name of the section around it.
  assert.equal(box.getAttribute("role"), "group");
  assert.equal(box.getAttribute("aria-label"), "Languages with the most free beginner issues");
});

test("a table box that fits stays out of the tab order", () => {
  const box = inSection("Languages", new Node("DIV", { scrollWidth: 1200, clientWidth: 1200 }));
  run([box]);
  assert.equal(box.getAttribute("tabindex"), null);
  assert.equal(box.getAttribute("role"), null);
});

test("it updates when the window resizes or a details element opens", () => {
  const box = inSection("Months", new Node("DIV", { scrollWidth: 0, clientWidth: 0 }));
  const { doc, window } = run([box]);
  assert.equal(box.getAttribute("tabindex"), null);
  box.scrollWidth = 700;
  box.clientWidth = 335;
  doc.listeners.toggle.forEach((fn) => fn({ target: new Node("DETAILS") }));
  assert.equal(box.getAttribute("tabindex"), "0");
  box.scrollWidth = 335;
  window.listeners.resize.forEach((fn) => fn());
  assert.equal(box.getAttribute("tabindex"), null);
  assert.equal(box.getAttribute("aria-label"), null);
});

test("with ResizeObserver it watches each box and its table, so a late font swap is caught too", () => {
  const observers = [];
  class ResizeObserver {
    constructor(callback) { this.callback = callback; this.targets = []; observers.push(this); }
    observe(target) { this.targets.push(target); }
  }
  const box = inSection("Month by month", new Node("DIV", { scrollWidth: 335, clientWidth: 335 }));
  const table = new Node("TABLE");
  box.querySelector = (sel) => (sel === "table" ? table : null);
  run([box], { ResizeObserver });
  assert.equal(box.getAttribute("tabindex"), null);
  const mine = observers.find((o) => o.targets.includes(box));
  assert.ok(mine, "the box is observed");
  assert.ok(mine.targets.includes(table), "its table is observed");
  // The web font arrives and the table grows by a pixel or two past the box.
  box.scrollWidth = 338;
  mine.callback([]);
  assert.equal(box.getAttribute("tabindex"), "0");
  assert.equal(box.getAttribute("aria-label"), "Month by month");
});
