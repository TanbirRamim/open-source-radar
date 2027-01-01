// What a visitor sees after scrolling: the header stays pinned, so everything else that sticks has to stop
// below it, and every jump has to land below it. On 26 December the header became sticky while the filter
// bar on /issues/ still stuck at top: 0, and the bar slid under it. Unscrolled, the page looked fine.
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { parse, px, sheet, value } from "./css_rules.mjs";

const style = parse(sheet("style.css"));
const pages = readdirSync(new URL("../site/assets/css/", import.meta.url)).filter((name) => name.endsWith(".css")).sort();
const sheets = [["style.css", style], ...pages.map((name) => [`css/${name}`, parse(sheet(`css/${name}`))])];

const at = (width, height) => ({ width, height });
const SCREENS = [at(320, 600), at(375, 812), at(768, 1024), at(844, 390), at(1024, 768), at(1152, 900), at(1153, 721), at(1153, 720), at(1200, 900), at(1201, 900), at(1280, 600), at(1280, 720), at(1280, 800), at(1366, 768), at(1440, 900)];
const label = (screen) => `${screen.width}x${screen.height}`;
const space = Object.fromEntries(Object.entries(style.find((rule) => rule.selectors.includes(":root")).declarations).filter(([name]) => name.startsWith("--space-")));
const varsOn = (screen) => ({ ...space, "--header-h": value(style, [":root"], "--header-h", screen), vh: screen.height / 100 });

test("--header-h is the height of the pinned header at every width", () => {
  for (const screen of SCREENS) {
    assert.equal(value(style, [".site-header"], "position", screen), "sticky", label(screen));
    assert.equal(value(style, [".site-header"], "top", screen), "0", label(screen));
    const border = Number.parseFloat(value(style, [".site-header"], "border-bottom", screen));
    const height = px(value(style, [".header-inner"], "min-height", screen)) + border;
    assert.equal(px(varsOn(screen)["--header-h"]), height, label(screen));
  }
});

test("everything else that sticks stops below the header, on every page", () => {
  const sticky = [];
  for (const [name, rules] of sheets) {
    for (const rule of rules.filter((one) => one.declarations.position === "sticky")) {
      for (const selector of rule.selectors.filter((one) => one !== ".site-header")) sticky.push([name, rules, selector]);
    }
  }
  const names = sticky.map(([, , selector]) => selector).sort();
  assert.deepEqual(names, [".adopt-ask", ".ch-nav", ".ch-toc", ".filters-shell", ".lp-short", ".res-side", ".session-below"], "a new sticky element belongs in this list");
  for (const [name, rules, selector] of sticky) {
    const pinned = SCREENS.filter((screen) => value(rules, [selector], "position", screen) === "sticky");
    assert.ok(pinned.length, `${name}: ${selector} sticks somewhere`);
    for (const screen of pinned) {
      const top = px(value(rules, [selector], "top", screen), varsOn(screen));
      const header = px(varsOn(screen)["--header-h"]);
      assert.ok(top >= header, `${name}: ${selector} sticks at ${top}px under the ${header}px header at ${label(screen)}`);
      // A list with its own scroll box ends on the screen, or its last entries could never be reached.
      const max = value(rules, [selector], "max-height", screen);
      const oneLine = selector === ".session-below"; // "Your list is below"
      if (!max && !oneLine && selector !== ".filters-shell") assert.ok(screen.height > 720, `${name}: ${selector} has no scroll box, so it sticks on tall screens only`);
      if (max && max !== "none") assert.ok(top + px(max, varsOn(screen)) <= screen.height, `${name}: ${selector} ends on the screen at ${label(screen)}`);
    }
  }
});

test("the filter bar is pinned only where the screen is wide and tall enough, and scrolls away elsewhere", () => {
  const pinned = SCREENS.filter((screen) => value(style, [".filters-shell"], "position", screen) === "sticky").map(label);
  assert.deepEqual(pinned, ["1153x721", "1200x900", "1201x900", "1280x800", "1366x768", "1440x900"]);
});

test("a jump into the issue list stops below the header, and below the filter bar where that is pinned", () => {
  for (const screen of SCREENS) {
    const vars = varsOn(screen);
    const padding = px(value(style, ["html"], "scroll-padding-top", screen), vars);
    const header = px(vars["--header-h"]);
    assert.ok(padding > header, `a jump clears the header at ${label(screen)}`);
    const bar = value(style, [".filters-shell"], "position", screen) === "sticky";
    for (const selector of [".results", ".issue-list", ".results :is(a, button, summary)"]) {
      const margin = value(style, [selector], "scroll-margin-top", screen);
      if (!bar) {
        assert.equal(margin, null, `${selector} leaves no gap for a bar that is not there at ${label(screen)}`);
        continue;
      }
      // Two rows of fields: each a label line, a gap and a 2.5rem control. Plus the gap, the padding and two borders.
      const row = 0.8125 * 1.6 + 0.25 + 2.5;
      const height = (2 * 0.75 + 2 * row + 0.5) * 16 + 2;
      const stop = padding + px(margin);
      assert.ok(stop >= header + height && stop <= header + height + 24, `${selector} stops at ${stop}px, the bar ends at ${header + height}px at ${label(screen)}`);
    }
  }
});

test("site.js measures the header, because long labels wrap its nav in some languages", () => {
  const set = {};
  const observers = [];
  let height = 65;
  const header = { getBoundingClientRect: () => ({ height }), querySelector: () => null, querySelectorAll: () => [] };
  const doc = {
    documentElement: { style: { setProperty: (name, text) => { set[name] = text; } }, setAttribute() {}, removeAttribute() {}, hasAttribute: () => false },
    querySelector: (selector) => (selector === ".site-header" ? header : null),
    querySelectorAll: () => [], getElementById: () => null, addEventListener() {},
  };
  class ResizeObserver {
    constructor(callback) { this.callback = callback; this.targets = []; observers.push(this); }
    observe(target) { this.targets.push(target); }
  }
  const window = { __radarChromeNoRun: true, ResizeObserver, addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) };
  vm.runInNewContext(sheet("site.js"), { window, document: doc, URLSearchParams, Intl });
  window.RadarChrome.run(doc);
  const mine = observers.find((one) => one.targets.includes(header));
  assert.ok(mine, "the header is watched");
  mine.callback([]);
  assert.equal(set["--header-h"], "65px");
  height = 101;
  mine.callback([]);
  assert.equal(set["--header-h"], "101px");
});

test("a topic picked on /resources/ stops below the header", () => {
  const pick = sheet("resources.js").match(/topics\.forEach\(\(link\) => link\.addEventListener\("click", (\(event\) => \{[\s\S]*?\n  \})\)\);/)?.[1];
  assert.ok(pick);
  let top = null;
  const context = {
    link: { dataset: { category: "git" } }, state: {}, update() {}, layout: {}, parseFloat,
    document: { documentElement: {}, getElementById: () => ({ getBoundingClientRect: () => ({ top: -900 }) }) },
    getComputedStyle: () => ({ scrollPaddingTop: "99px" }), matchMedia: () => ({ matches: true }),
    window: { scrollY: 2000, scrollTo: (to) => { top = to.top; } },
  };
  vm.runInNewContext(`(${pick})`, context)({ preventDefault() {} });
  assert.equal(top, 2000 - 900 - 99);
});
