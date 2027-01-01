// The shared header, "What next" block and footer that scripts/chrome.py stamps on every page.
// Runs on whatever is in site/: the committed pages locally, every page after `radar.py render` in CI.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (path) => readFileSync(new URL(path, SITE), "utf8");

function pages(dir = "") {
  const out = [];
  for (const entry of readdirSync(new URL(dir || ".", SITE), { withFileTypes: true })) {
    const rel = `${dir}${entry.name}`;
    if (entry.isDirectory()) out.push(...pages(`${rel}/`));
    else if (entry.name.endsWith(".html") && !entry.name.startsWith("google")) out.push(rel);
  }
  return out.sort();
}
const PAGES = pages().map((rel) => ({ rel, html: read(rel) })).filter(({ html }) => !/<html[^>]*data-redirect/.test(html));

function messages() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m;
}
const MESSAGES = messages();

// A small HTML walk: [{ text, stack }] for every text node, where stack holds the open elements' attributes.
const VOID = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr", "path", "circle"]);
function textNodes(html) {
  const out = [];
  const stack = [];
  const token = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][\w-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>|([^<]+)/g;
  for (const match of html.matchAll(token)) {
    if (match[4] !== undefined) {
      if (match[4].trim()) out.push({ text: match[4].trim(), stack: [...stack] });
      continue;
    }
    if (!match[2]) continue;
    const tag = match[2].toLowerCase();
    if (match[1]) {
      const at = stack.map((node) => node.tag).lastIndexOf(tag);
      if (at >= 0) stack.length = at;
      continue;
    }
    if (VOID.has(tag) || match[3].trim().endsWith("/")) continue;
    stack.push({ tag, attrs: match[3] });
  }
  return out;
}

function region(html, name) {
  const match = html.match(new RegExp(`<!-- chrome:${name}\\b[^>]*-->([\\s\\S]*?)<!-- /chrome:${name} -->`));
  return match ? match[1] : null;
}

// Expected current nav entry per page: "page" on its own page, "true" for pages in its section.
function expectedCurrent(rel) {
  // The home page and the 404 page sit outside the sections, so no entry is current there.
  if (rel === "404.html" || rel === "index.html") return null;
  const own = {
    "issues/index.html": "issues", "badge/index.html": "maintainers", "programs/index.html": "programs",
    "learn/index.html": "learn", "events/index.html": "events", "resources/index.html": "resources",
    "stories/index.html": "stories", "community/index.html": "community",
  };
  if (own[rel]) return [own[rel], "page"];
  if (rel.startsWith("programs/")) return ["programs", "true"];
  if (rel.startsWith("first-pr/")) return ["learn", "true"];
  if (/^(contributor|stats)\//.test(rel)) return ["community", "true"];
  if (/^(beginner|feeds|welcoming|for-you)\//.test(rel)) return ["issues", "true"];
  return undefined;
}

test("the site has the committed pages to check", () => {
  for (const rel of ["issues/index.html", "first-pr/index.html", "for-you/index.html", "badge/index.html", "404.html"]) {
    assert.ok(PAGES.some((page) => page.rel === rel), rel);
  }
});

test("every page has one header with the nav in order and the right current entry", () => {
  const order = ["issues", "learn", "events", "programs", "resources", "stories", "community", "maintainers"];
  for (const { rel, html } of PAGES) {
    assert.equal((html.match(/<header class="site-header" id="top" data-chrome>/g) || []).length, 1, rel);
    const header = region(html, "header");
    assert.ok(header, `${rel} has the header markers`);
    assert.match(header, /<nav class="site-nav" id="site-nav" aria-label="Main"/, rel);
    const dests = [...header.matchAll(/<li[^>]*><a [^>]*data-dest="([\w-]+)"/g)].map((m) => m[1]);
    assert.deepEqual(dests, order.filter((id) => dests.includes(id)), `${rel} nav order`);
    for (const id of ["issues", "maintainers"]) assert.ok(dests.includes(id), `${rel} links ${id}`);
    const current = [...header.matchAll(/data-dest="([\w-]+)"[^>]*aria-current="(page|true)"/g)].map((m) => [m[1], m[2]]);
    assert.ok(current.length <= 1, rel);
    const expected = expectedCurrent(rel);
    if (expected !== undefined) assert.deepEqual(current[0] ?? null, expected, `${rel} current entry`);
    assert.match(header, /<a class="icon-button menu-toggle" href="#site-map"/, rel);
  }
});

test("every page has one footer site map with four groups and the meta line", () => {
  for (const { rel, html } of PAGES) {
    const footer = region(html, "footer");
    assert.ok(footer, `${rel} has the footer markers`);
    assert.equal((html.match(/<footer class="site-footer" id="site-map" data-chrome>/g) || []).length, 1, rel);
    assert.match(footer, /<nav class="footer-map" aria-label="Site map"/, rel);
    const groups = [...footer.matchAll(/<h2 data-i18n="(footer\.group\w+)">/g)].map((m) => m[1]);
    assert.deepEqual(groups, ["footer.groupFind", "footer.groupAround", "footer.groupMaintain", "footer.groupAbout"], rel);
    assert.match(footer, /<div class="wrap footer-base">/, rel);
    assert.doesNotMatch(footer, /orchez/i, rel);
  }
});

function nextBlock(html) {
  const main = html.match(/<main\b[^>]*>([\s\S]*)<\/main>/)?.[1];
  return { main, next: region(html, "next") };
}

function nextRows(next) {
  return [...next.matchAll(/<li([^>]*)><a ([^>]*)>/g)].map((m) => ({
    when: m[1].match(/data-when="([^"]+)"/)?.[1]?.split(" ") ?? [],
    unless: m[1].match(/data-unless="([^"]+)"/)?.[1]?.split(" ") ?? [],
    href: m[2].match(/href="([^"]+)"/)[1],
  }));
}

// The rules at the end of style.css: [data-when] shows only under one of its flags; [data-unless] hides under any of its flags.
const visible = (rows, states) => rows.filter((row) => (!row.when.length || row.when.some((s) => states.has(s))) && !row.unless.some((s) => states.has(s)));
const STATES = [[], ["tracking"], ["history"], ["tracking", "merged"], ["tracking", "history"], ["tracking", "merged", "history"]];

test("What next is the last thing in main, with 2 to 4 rows in every state", () => {
  // The home page is the hub: its sections are the next steps, so it carries no What next block.
  for (const { rel, html } of PAGES.filter((page) => page.rel !== "index.html")) {
    const { main, next } = nextBlock(html);
    assert.ok(main && next, `${rel} has What next inside main`);
    const tail = main.replace(/<script\b[\s\S]*?<\/script>|<template\b[\s\S]*?<\/template>/g, "").trimEnd();
    assert.ok(tail.endsWith("<!-- /chrome:next -->"), `${rel}: What next is the last element in main`);
    const rows = nextRows(next);
    const top = rel === "404.html" ? 6 : 4;
    for (const states of STATES) {
      const shown = visible(rows, new Set(states));
      assert.ok(shown.length >= 2 && shown.length <= top, `${rel} [${states}] shows ${shown.length} rows`);
      assert.ok(shown.some((row) => !row.href.startsWith("https://")), `${rel} [${states}] has an on-site row`);
    }
  }
});

// English only for now: a locale may miss a key (it falls back to English), but English has them all.
test("every chrome text is keyed, and every key exists in English", () => {
  assert.equal(Object.keys(MESSAGES).length, 17);
  // Names that stay as they are: the brand, the language names, numbers filled in later.
  const exempt = /class="(?:brand|repo-stars|nav-count)"|<option|aria-hidden="true"/;
  for (const { rel, html } of PAGES) {
    const chrome = ["header", "next", "footer"].map((name) => region(html, name)).join("\n");
    for (const { text, stack } of textNodes(chrome)) {
      if (stack.some((node) => node.tag === "option" || node.tag === "script")) continue;
      const keyed = stack.some((node) => /data-i18n(?:-html)?="/.test(node.attrs));
      const skipped = stack.some((node) => exempt.test(`<${node.tag}${node.attrs}>`));
      assert.ok(keyed || skipped || text === "·", `${rel}: "${text}" has no data-i18n`);
    }
    for (const [, key] of chrome.matchAll(/data-i18n(?:-html|-aria-label|-title)?="([^"]+)"/g)) {
      assert.ok(MESSAGES.en[key]?.trim(), `en misses ${key}`);
    }
  }
});

test("the announcement bar is a named region, in every language that translates the bar", () => {
  // The bar sits above the header and outside <main>: in no landmark unless it is one itself.
  const label = MESSAGES.en["announce.label"];
  assert.ok(label?.trim(), "en names the bar");
  let bars = 0;
  for (const { rel, html } of PAGES) {
    const header = region(html, "header");
    const opening = header.match(/<(\w+) class="announce"[^>]*>/);
    if (!opening) continue; // No programs page in this checkout yet, so chrome.py leaves the bar out.
    bars++;
    assert.equal(opening[1], "section", rel);
    assert.ok(opening[0].includes(` aria-label="${label}" data-i18n-aria-label="announce.label" `), `${rel}: ${opening[0]}`);
    assert.ok(header.indexOf(opening[0]) < header.indexOf("<header "), `${rel}: the bar comes before the header`);
    assert.equal((html.match(/ class="announce"/g) || []).length, 1, rel);
  }
  assert.ok(bars > 0, "the committed pages carry the bar");
  // A locale that has its own "All deadlines" link names the region too, so the bar is never half translated.
  for (const [locale, table] of Object.entries(MESSAGES)) {
    if (table["announce.all"]) assert.ok(table["announce.label"]?.trim(), `${locale} translates the bar but not its name`);
  }
});

const CHROME_KEYS = [...new Set(PAGES.flatMap(({ html }) =>
  [...["header", "next", "footer"].map((name) => region(html, name)).join("").matchAll(/data-i18n(?:-html)?="([^"]+)"/g)].map((m) => m[1])))];

test("English chrome strings have no em dash and no emoji", () => {
  for (const key of CHROME_KEYS) {
    const text = MESSAGES.en[key];
    assert.doesNotMatch(text, /—/, key);
    assert.doesNotMatch(text, /\p{Extended_Pictographic}/u, key);
  }
});

// Width units: wide scripts (CJK, Hangul, fullwidth) count 2.
const units = (text) => [...text].reduce((sum, ch) => sum + (/[ᄀ-ᅟ⺀-꓏가-힣豈-﫿︰-﹏＀-｠￠-￦]/.test(ch) ? 2 : 1), 0);

test("the nav labels fit one row and What next names stay short in every locale", () => {
  const navKeys = ["nav.issues", "nav.forYou", "nav.firstPr", "nav.programs", "nav.maintainers"];
  // Every entry name in scripts/chrome.py, including the ones for pages this checkout hasn't built.
  const chromePy = readFileSync(new URL("chrome.py", import.meta.url), "utf8");
  const nextNames = [...new Set([...chromePy.matchAll(/Dest\(\s*(?:f?"[^"]*"|\S+),\s*"([\w.]+)"/g)].map((m) => m[1]))];
  assert.ok(nextNames.length > 30, "found the entries in chrome.py");
  // Footer-only entries sit in a narrow column of their own and may wrap.
  const footerOnly = new Set(["footer.allIssues", "footer.releases", "footer.translateRadar", "nav.projects", "nav.quickstarts", "footer.llms", "footer.faq", "footer.glossary", "nav.guide", "footer.feeds"]);
  for (const [locale, table] of Object.entries(MESSAGES)) {
    const width = navKeys.reduce((sum, key) => sum + units(table[key] ?? MESSAGES.en[key]), 0);
    assert.ok(width <= 84, `${locale} nav labels are ${width} units`);
    for (const key of nextNames.filter((name) => !footerOnly.has(name))) assert.ok(units(table[key] ?? MESSAGES.en[key]) <= 40, `${locale} ${key}`);
  }
});

test("every footer links the stalled pull requests page", () => {
  for (const { rel, html } of PAGES) {
    const footer = html.split("<footer")[1] ?? "";
    assert.match(footer, /<a href="[^"]*adopt\/"><span data-i18n="footer\.adopt">/, rel);
  }
});

test("site.js and i18n.js load in head, site.js first, with a working skip link and main#main", () => {
  for (const { rel, html } of PAGES) {
    const head = html.split("</head>")[0];
    const site = head.search(/<script src="[^"]*assets\/site\.js" defer><\/script>/);
    const i18n = head.search(/<script src="[^"]*assets\/i18n\.js" defer><\/script>/);
    assert.ok(site > -1 && i18n > site, `${rel} loads site.js then i18n.js in head`);
    assert.equal((html.match(/assets\/i18n\.js/g) || []).length, 1, `${rel} loads i18n.js once`);
    const body = html.split(/<body[^>]*>/)[1].trimStart();
    const skip = body.match(/^<a class="skip" href="#([\w-]+)"/);
    assert.ok(skip, `${rel} starts with the skip link`);
    assert.match(html, new RegExp(`\\bid="${skip[1]}"`), `${rel} skip link target exists`);
    assert.match(html, /<main\b[^>]*\bid="main"/, rel);
  }
});

const CSS = read("assets/style.css");
const CHROME_CSS = CSS.slice(CSS.indexOf("/* ---- Site chrome"), CSS.indexOf("/* ---- Programs timeline"));
const media = (css, query) => [...css.matchAll(new RegExp(`@media \\(${query}\\) \\{([\\s\\S]*?)\\n\\}`, "g"))].map((m) => m[1]).join("\n");

test("CSS: a phone gets the Menu bar, big tap targets, and the chrome has no gradients", () => {
  // Below 1200px the eight links fold behind the Menu button.
  const phone = media(CHROME_CSS, "max-width: 75rem");
  assert.match(phone, /\.site-nav \{ display: none;/);
  assert.match(phone, /\.menu-toggle \{ display: inline-flex; \}/);
  assert.match(phone, /\.nav-list a \{[^}]*min-height: 3rem;/);
  assert.match(CHROME_CSS, /\.footer-map a \{[^}]*min-height: 24px;/);
  assert.doesNotMatch(CHROME_CSS, /(?:linear|radial)-gradient/);
  assert.doesNotMatch(CHROME_CSS, /border-radius: (?:999|50%|9999)/, "no pills");
});

// ---- site.js behaviour, with a tiny DOM stub ----

class El {
  constructor(attrs = {}) { this.attrs = { ...attrs }; this.listeners = {}; this.classes = new Set(); this.textContent = ""; this.focused = false; this.children = []; }
  getAttribute(name) { return this.attrs[name] ?? null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  hasAttribute(name) { return name in this.attrs; }
  removeAttribute(name) { delete this.attrs[name]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type, event = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, ...event }); }
  focus() { this.focused = true; }
  get classList() { const c = this.classes; return { toggle: (n, on) => (on ? c.add(n) : c.delete(n)), contains: (n) => c.has(n), add: (n) => c.add(n) }; }
  querySelector(sel) { return this.children.find((child) => child.matches?.(sel)) ?? null; }
  querySelectorAll(sel) { return this.children.filter((child) => child.matches?.(sel)); }
}

function loadSite({ store = {}, throws = false, root = new El(), elements = {} } = {}) {
  const media = [];
  const storage = throws
    ? { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } }
    : { getItem: (key) => store[key] ?? null, setItem: (key, value) => { store[key] = value; } };
  const doc = new El();
  doc.documentElement = root;
  doc.querySelectorAll = (sel) => elements[sel] ?? [];
  doc.querySelector = (sel) => (elements[sel] ?? [])[0] ?? null;
  doc.getElementById = () => null;
  const window = {
    __radarChromeNoRun: true, localStorage: storage,
    matchMedia: (query) => { const m = { query, matches: false, listeners: [], addEventListener(_t, fn) { m.listeners.push(fn); } }; media.push(m); return m; },
  };
  const context = { window, document: doc, URLSearchParams, Intl };
  vm.runInNewContext(read("assets/site.js"), context);
  return { api: window.RadarChrome, doc, media, window, storage };
}

test("Menu toggles aria-expanded, closes on Escape with focus back, and closes when the screen widens", () => {
  const toggle = new El({ class: "menu-toggle", href: "#site-map" });
  const link = new El();
  const header = new El();
  header.querySelector = (sel) => (sel === ".menu-toggle" ? toggle : null);
  header.querySelectorAll = (sel) => (sel === ".site-nav a" ? [link] : []);
  const { api, doc, media } = loadSite({ elements: { ".site-header": [header] } });
  api.setupMenu(doc);
  assert.equal(toggle.getAttribute("role"), "button");
  assert.equal(toggle.getAttribute("aria-controls"), "site-nav");
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  toggle.fire("click");
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  doc.fire("keydown", { key: "Escape" });
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  assert.ok(toggle.focused);
  toggle.fire("keydown", { key: " " });
  assert.equal(toggle.getAttribute("aria-expanded"), "true");
  media.find((m) => m.query.includes("min-width"))?.listeners.forEach((fn) => fn({ matches: true }));
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
  toggle.fire("click");
  link.fire("click");
  assert.equal(toggle.getAttribute("aria-expanded"), "false");
});

test("the tracked count and the next step fill from radar-tracked-issues", () => {
  const count = new El();
  const label = new El();
  const step = new El();
  const link = new El({ href: "../first-pr/", "data-tracking-href": "../first-pr/#my-prs" });
  const elements = { "[data-tracked-count]": [count], "[data-tracked-label]": [label], "[data-next-step]": [step], "[data-tracking-href]": [link] };
  const state = {
    a: { status: "claimed", updated: "2026-12-01" },
    b: { status: "pr", updated: "2026-12-20" },
    c: { status: "merged", updated: "2026-12-24" },
    d: { status: "bogus" },
    e: { status: "tracked", updated: "2026-12-25" },
  };
  const { api, doc, storage } = loadSite({ store: { "radar-tracked-issues": JSON.stringify(state) }, elements });
  api.fillTracking(doc, storage);
  assert.equal(count.textContent, "4");
  assert.equal(label.textContent, "Tracked issues: 4");
  assert.equal(step.textContent, "Next: comment to claim it");
  assert.equal(link.getAttribute("href"), "../first-pr/#my-prs");
});

test("the icon-only tracked link still names itself for a pointer, and drops the name when nothing is tracked", () => {
  const link = new El({ class: "tracked-link" });
  const label = new El();
  label.closest = (sel) => (sel === ".tracked-link" ? link : null);
  const store = { "radar-tracked-issues": JSON.stringify({ a: { status: "pr" }, b: { status: "claimed" } }) };
  const { api, doc, storage } = loadSite({ store, elements: { "[data-tracked-label]": [label] } });
  api.fillTracking(doc, storage);
  assert.equal(label.textContent, "Tracked issues: 2");
  assert.equal(link.getAttribute("title"), "Tracked issues: 2");
  store["radar-tracked-issues"] = "{}";
  api.fillTracking(doc, storage);
  assert.equal(link.getAttribute("title"), null);
});

test("Star is a real button on every page: glyph, a visible word and the count slot", () => {
  for (const { rel, html } of PAGES) {
    const header = region(html, "header");
    const star = header.match(/<a href="https:\/\/github\.com\/TanbirRamim\/open-source-radar" class="icon-button repo-link star-cta"[^>]*>([\s\S]*?)<\/a>/)?.[1];
    assert.ok(star, `${rel} has the Star button`);
    assert.match(star, /^<svg class="star-glyph"[^>]*aria-hidden="true"/, `${rel} starts with the star glyph`);
    assert.match(star, /<span class="star-label" data-i18n="nav\.star">Star<\/span>/, `${rel} shows the word Star`);
    assert.doesNotMatch(star, /visually-hidden/, `${rel} Star label is not visually hidden`);
    assert.doesNotMatch(star, /gh-icon/, `${rel} no bare GitHub mark`);
    assert.match(star, /<span class="repo-stars" id="repo-stars">[^<]*<\/span>$/, `${rel} count slot last`);
  }
  // Below 40rem only the count goes; nothing hides the button itself at any width.
  assert.match(media(CHROME_CSS, "max-width: 40rem"), /\.star-cta \.repo-stars \{ display: none; \}/);
  assert.doesNotMatch(CHROME_CSS, /\.star-cta \{[^}]*display: none/);
  assert.doesNotMatch(CHROME_CSS, /\.star-label \{[^}]*display: none/);
});

test("the theme button sits in the Menu sheet, not in the phone bar, and is still the one .theme-toggle", () => {
  for (const { rel, html } of PAGES) {
    const header = region(html, "header");
    assert.equal((header.match(/class="icon-button theme-toggle"/g) || []).length, 1, `${rel} one theme button`);
    const nav = header.match(/<nav class="site-nav"[\s\S]*?<\/nav>/)?.[0] ?? "";
    assert.match(nav, /<div class="nav-theme">\s*<button class="icon-button theme-toggle" type="button"/, `${rel} theme button in the sheet`);
    assert.match(nav, /<span class="theme-label" data-i18n="theme">Switch color theme<\/span><\/button>/, `${rel} labelled row`);
    const tools = header.match(/<div class="nav-tools" id="nav-tools">[\s\S]*?\n\s*<\/div>/)?.[0] ?? "";
    assert.doesNotMatch(tools, /theme-toggle/, `${rel} no theme button in the bar`);
  }
  const phone = media(CHROME_CSS, "max-width: 75rem");
  assert.match(phone, /\.nav-theme \.theme-toggle \{[^}]*width: 100%;[^}]*min-height: 3rem;/);
  assert.match(phone, /\.theme-label \{ display: inline; \}/);
  assert.match(CHROME_CSS, /\.theme-label \{ display: none; \}/, "icon only on wide screens");
});

test("the tracked link is an icon that can't collapse, a count, and a label for screen readers", () => {
  for (const { rel, html } of PAGES) {
    const header = region(html, "header");
    const link = header.match(/<a class="tracked-link"[^>]*>([\s\S]*?)<\/a>/)?.[1];
    if (!link) continue;
    assert.match(link, /^<svg class="track-icon"[^>]*aria-hidden="true"/, rel);
    assert.match(link, /<span aria-hidden="true"><span class="tracked-word" data-i18n="nav\.tracked">Tracked<\/span> <span class="nav-count" data-tracked-count><\/span><\/span>/, rel);
    assert.match(link, /<span class="visually-hidden" data-tracked-label><\/span>$/, rel);
  }
  assert.match(CHROME_CSS, /\.track-icon \{ flex: none; width: 1rem; height: 1rem;/);
  assert.match(media(CHROME_CSS, "max-width: 40rem"), /\.tracked-word \{ display: none; \}/);
  // The brand shortens to "Radar" where the phone row would not fit; the link keeps the full name.
  assert.match(CHROME_CSS, /@media \(max-width: 23rem\) \{ \.brand-long \{ display: none; \} \}/);
  assert.match(CHROME_CSS, /@media \(max-width: 27rem\) \{ html\[data-tracking\] \.brand-long \{ display: none; \} \}/);
  for (const { rel, html } of PAGES) {
    assert.match(region(html, "header"), /<a class="brand" [^>]*aria-label="Open Source Radar home"[^>]*>[\s\S]*?<span><span class="brand-long">Open Source <\/span>Radar<\/span><\/a>/, rel);
  }
});

test("the step line maps tracked, claimed, forked and pr", () => {
  const { api } = loadSite();
  const key = (status) => api.nextStepKey([["u", { status }]]);
  assert.equal(key("tracked"), "go.stepClaim");
  assert.equal(key("claimed"), "go.stepPr");
  assert.equal(key("forked"), "go.stepPr");
  assert.equal(key("pr"), "go.stepReview");
  assert.equal(key("merged"), null);
});

test("nothing shows for empty JSON, broken JSON or storage that throws", () => {
  for (const options of [{ store: { "radar-tracked-issues": "{}" } }, { store: { "radar-tracked-issues": "{nope" } }, { store: { "radar-tracked-issues": "[1]" } }, { throws: true }]) {
    const count = new El();
    const step = new El();
    const link = new El({ href: "../first-pr/", "data-tracking-href": "../first-pr/#my-prs" });
    const elements = { "[data-tracked-count]": [count], "[data-next-step]": [step], "[data-tracking-href]": [link] };
    const { api, doc, storage } = loadSite({ ...options, elements });
    api.fillTracking(doc, options.throws ? null : storage);
    assert.equal(count.textContent, "");
    assert.equal(step.textContent, "Where each one stands and what to do next");
    assert.equal(link.getAttribute("href"), "../first-pr/");
  }
});

test("u= is encoded, an invalid login is ignored, and mode=next needs data-merged", () => {
  const { api } = loadSite();
  assert.equal(api.withLogin("../for-you/", "octo-cat", false), "../for-you/?u=octo-cat");
  assert.equal(api.withLogin("../for-you/?mode=next#x", "a", false), "../for-you/?mode=next&u=a#x");
  const tracker = (login) => ({ getItem: (key) => (key === "radar-github-user" ? login : null) });
  assert.equal(api.storedLogin(tracker("octo-cat")), "octo-cat");
  assert.equal(api.storedLogin(tracker("a&b=c")), null);
  assert.equal(api.storedLogin(tracker("-bad")), null);

  for (const merged of [false, true]) {
    const root = new El(merged ? { "data-merged": "1" } : {});
    const forYou = new El({ href: "../for-you/", "data-user": "", "data-mode-next": "" });
    const plain = new El({ href: "../for-you/", "data-user": "" });
    const { api: chrome, doc } = loadSite({ root, elements: { "a[data-user]": [forYou, plain] } });
    chrome.fillLogin(doc, tracker("octo"));
    assert.equal(forYou.getAttribute("href"), merged ? "../for-you/?u=octo&mode=next" : "../for-you/?u=octo");
    assert.equal(plain.getAttribute("href"), "../for-you/?u=octo");
  }
});

test("a lookup For you remembered keeps its skipped languages after a click on the header link", () => {
  const saved = { login: "octocat", skip: ["Java", "PHP"] };
  const store = {
    getItem: (key) => ({ "radar-for-you-user": JSON.stringify(saved), "radar-github-user": "someone-else" })[key] ?? null,
  };
  // site.js leaves the links plain: For you restores the remembered lookup itself.
  const { api } = loadSite();
  assert.equal(api.storedLogin(store), null);
  const link = new El({ href: "../for-you/", "data-user": "", "data-mode-next": "" });
  const { api: chrome, doc } = loadSite({ elements: { "a[data-user]": [link] } });
  chrome.fillLogin(doc, store);
  assert.equal(link.getAttribute("href"), "../for-you/");

  // On /for-you/, the lookup that page starts from that link (and from an older u= link) keeps the skip list.
  const context = { window: {}, URL, Intl };
  for (const file of ["pick.js", "history.js", "for-you.js"]) vm.runInNewContext(read(`assets/${file}`), context);
  const { loadRemembered, initialLookup } = context.window.RadarForYou;
  const remembered = loadRemembered({ getItem: () => JSON.stringify(saved) });
  const query = (href) => new URLSearchParams(href.split("?")[1] || "");
  for (const href of [link.getAttribute("href"), "../for-you/?u=octocat", "../for-you/?u=OctoCat&mode=next"]) {
    assert.deepEqual(JSON.parse(JSON.stringify(initialLookup(query(href), remembered).skip)), ["Java", "PHP"], href);
  }
  // A shared link with its own skip= still wins.
  assert.deepEqual(JSON.parse(JSON.stringify(initialLookup(query("?u=octocat&skip=Go"), remembered).skip)), ["Go"]);
});

test("exactly one theme click handler: site.js has it, app.js no longer binds .theme-toggle", () => {
  assert.match(read("assets/site.js"), /querySelectorAll\("\.theme-toggle"\)/);
  assert.doesNotMatch(read("assets/app.js"), /theme-toggle/);
});

test("site.js and the head script use tracker.js's key and statuses", () => {
  const tracker = read("assets/tracker.js");
  const statuses = JSON.parse(tracker.match(/const STATUSES = (\[[^\]]*\]);/)[1]);
  const key = tracker.match(/const KEY = "([^"]+)";/)[1];
  const { api } = loadSite();
  assert.deepEqual([...api.STATUSES], statuses);
  assert.equal(api.TRACKER_KEY, key);
  for (const { rel, html } of PAGES) {
    const head = region(html, "head");
    assert.ok(head.includes(`localStorage.getItem("${key}")`), rel);
    assert.ok(head.includes(JSON.stringify(statuses).replaceAll(",", ", ")), `${rel} head lists ${statuses}`);
  }
});

// ---- i18n.js and the chrome ----

function runI18n(saved, page) {
  const context = {
    window: {}, navigator: { language: "en" },
    localStorage: { getItem: (key) => (key === "radar-locale" ? saved : null), setItem() {} },
    location: { reload() {} },
    document: {
      documentElement: page.root,
      getElementById: () => null,
      querySelectorAll: (selector) => {
        if (selector === "[data-chrome]") return page.chrome;
        if (selector === ".untranslated") return page.untranslated ?? [];
        return page.elements.filter((element) =>
          (selector.includes("[data-i18n]") && element.dataset.i18n) || (selector.includes("[data-i18n-html]") && element.dataset.i18nHtml));
      },
    },
  };
  vm.runInNewContext(i18nSource(), context);
  return context.window.RadarI18n;
}

function chromeEl(dataset, chrome) {
  return { dataset, closest: (sel) => (sel === "[data-chrome]" && chrome ? chrome : null) };
}

test("the chrome follows the reader's locale on an English-only page and says so with lang", () => {
  const header = { attrs: {}, setAttribute(name, value) { this.attrs[name] = value; } };
  const nav = chromeEl({ i18n: "nav.issues" }, header);
  const body = chromeEl({ i18n: "firstPr.title" }, null);
  const note = { hidden: true };
  const page = { root: { dataset: {} }, chrome: [header], elements: [nav, body], untranslated: [note] };
  const { messages } = runI18n("de", page);
  assert.ok(!Object.hasOwn(messages.de, "firstPr.title"), "de has no first-pr page translation");
  assert.equal(page.root.lang, "en");
  assert.equal(body.textContent, messages.en["firstPr.title"]);
  assert.equal(nav.textContent, messages.de["nav.issues"]);
  assert.equal(header.attrs.lang, "de");
  assert.equal(note.hidden, false, "the untranslated line shows on a page meant to be translated");
});

test("the untranslated line stays hidden on fragment pages, and a translated page needs no lang on the chrome", () => {
  const header = { attrs: {}, setAttribute(name, value) { this.attrs[name] = value; } };
  const note = { hidden: true };
  const fragment = { root: { lang: "en", dataset: { i18nFragments: "" } }, chrome: [header], elements: [chromeEl({ i18n: "nav.issues" }, header)], untranslated: [note] };
  runI18n("ja", fragment);
  assert.equal(note.hidden, true);
  assert.equal(header.attrs.lang, "ja");

  const home = { attrs: {}, setAttribute(name, value) { this.attrs[name] = value; } };
  const translated = { root: { dataset: {} }, chrome: [home], elements: [chromeEl({ i18n: "nav.issues" }, home), chromeEl({ i18n: "skip" }, null)], untranslated: [{ hidden: true }] };
  runI18n("ja", translated);
  assert.equal(translated.root.lang, "ja");
  assert.equal(home.attrs.lang, undefined);
  assert.equal(translated.untranslated[0].hidden, true);
});

test("on a page with <base> (404.html), in-page links are pointed back at the page itself", () => {
  const skip = new El({ href: "#main" });
  const top = new El({ href: "#top" });
  const { api, doc, window } = loadSite({ elements: { "base[href]": [new El({ href: "/" })], 'a[href^="#"]': [skip, top] } });
  window.location = { pathname: "/no/such/page", search: "?x=1" };
  api.fixFragmentLinks(doc);
  assert.equal(skip.getAttribute("href"), "/no/such/page?x=1#main");
  assert.equal(top.getAttribute("href"), "/no/such/page?x=1#top");
  const plain = new El({ href: "#main" });
  const other = loadSite({ elements: { 'a[href^="#"]': [plain] } });
  other.api.fixFragmentLinks(other.doc);
  assert.equal(plain.getAttribute("href"), "#main");
});

test("tracking on the page updates the flags, the count and the links without a reload", () => {
  const store = {};
  const root = new El();
  const count = new El();
  const link = new El({ href: "../first-pr/", "data-tracking-href": "../first-pr/#my-prs" });
  const forYou = new El({ href: "../for-you/", "data-user": "", "data-mode-next": "" });
  const elements = { "[data-tracked-count]": [count], "[data-tracking-href]": [link], "a[data-user]": [forYou] };
  const { api, doc, storage, window } = loadSite({ store, root, elements });
  window.addEventListener = (type, fn) => { (window.listeners ||= {})[type] = fn; };
  api.run(doc);
  assert.equal(root.hasAttribute("data-tracking"), false);
  store["radar-tracked-issues"] = JSON.stringify({ a: { status: "merged" }, b: { status: "pr" } });
  doc.fire("radar:tracker");
  assert.equal(root.getAttribute("data-tracking"), "2");
  assert.equal(root.getAttribute("data-merged"), "1");
  assert.equal(count.textContent, "2");
  assert.equal(link.getAttribute("href"), "../first-pr/#my-prs");
  assert.equal(forYou.getAttribute("href"), "../for-you/?mode=next");
  // Another tab untracks everything: back to the plain links.
  store["radar-tracked-issues"] = "{}";
  window.listeners.storage({ key: "radar-tracked-issues" });
  assert.equal(root.hasAttribute("data-tracking"), false);
  assert.equal(root.hasAttribute("data-merged"), false);
  assert.equal(count.textContent, "");
  assert.equal(link.getAttribute("href"), "../first-pr/");
  assert.equal(forYou.getAttribute("href"), "../for-you/");
  void storage;
});

test("tracker.js tells the page when it saves", () => {
  const events = [];
  const document = { dispatchEvent: (event) => events.push(event.type) };
  const window = {};
  class CustomEvent { constructor(type) { this.type = type; } }
  vm.runInNewContext(read("assets/tracker.js"), { window, document, CustomEvent });
  window.RadarTracker.save({ getItem: () => null, setItem() {}, removeItem() {} }, { u: { status: "claimed" } });
  assert.deepEqual(events, ["radar:tracker"]);
});

test("Back to top focuses the filters on home, the top of the page elsewhere", () => {
  const site = read("assets/site.js");
  assert.match(site, /target = doc\.getElementById\("top"\);\s*target\?\.setAttribute\("tabindex", "-1"\);/);
});
