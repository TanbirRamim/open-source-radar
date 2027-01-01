// /learn/ (with its chapter pages) and /resources/ (scripts/pages/learn.py, resources.py), plus a site-wide
// check that no page shows a raw i18n key or placeholder text. The hub pages are generated, so run
// `radar.py render` first (CI does).
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (path) => readFileSync(new URL(path, SITE), "utf8");

function htmlFiles(folder = "") {
  const out = [];
  for (const name of readdirSync(new URL(folder || ".", SITE))) {
    const rel = `${folder}${name}`;
    if (statSync(new URL(rel, SITE)).isDirectory()) out.push(...htmlFiles(`${rel}/`));
    else if (name.endsWith(".html") && !name.startsWith("google")) out.push(rel);
  }
  return out;
}

// Every message the site knows, English first: core (i18n.js) and every page dictionary.
function english() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m.en;
}
const EN = english();
const decode = (text) => text.replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'");
const visible = (html) => html.replace(/<(script|style|pre|code)\b[\s\S]*?<\/\1>/g, " ")
  .replace(/<!--[\s\S]*?-->/g, " ");

const pages = htmlFiles();
const learnPages = pages.filter((rel) => rel.startsWith("learn/"));
const resources = existsSync(new URL("resources/index.html", SITE)) ? read("resources/index.html") : null;

test("the learn and resources pages were rendered", () => {
  assert.ok(learnPages.includes("learn/index.html"), "run radar.py render first");
  assert.ok(learnPages.length >= 13, "the overview and one page per guide chapter");
  assert.ok(resources, "resources/index.html");
});

test("no page shows a raw i18n key, an empty keyed element or placeholder text", () => {
  const keys = new Set(Object.keys(EN));
  const problems = [];
  for (const rel of pages) {
    const html = read(rel);
    // A keyed element must carry real English text in the HTML, not nothing and not its own key.
    for (const match of html.matchAll(/<(\w+)[^>]*\sdata-i18n(?:-html)?="([^"]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
      const text = decode(match[3].replace(/<[^>]+>/g, "")).trim();
      if (!text) problems.push(`${rel}: empty element for ${match[2]}`);
      else if (text === match[2]) problems.push(`${rel}: shows the key ${match[2]}`);
    }
    for (const match of html.matchAll(/\splaceholder="([^"]*)"/g)) {
      if (keys.has(match[1])) problems.push(`${rel}: placeholder is the key ${match[1]}`);
    }
    // Any text between tags that is exactly a known key (nav.events, home.title1, ...).
    for (const match of visible(html).matchAll(/>\s*([a-z][A-Za-z]*\.[A-Za-z0-9.]+)\s*</g)) {
      if (keys.has(match[1])) problems.push(`${rel}: shows the key ${match[1]}`);
    }
  }
  assert.deepEqual(problems, []);
});

test("the hub pages I build hold no placeholder copy and no empty section", () => {
  for (const rel of [...learnPages, "resources/index.html"]) {
    const html = read(rel);
    const text = decode(visible(html).replace(/<[^>]+>/g, " "));
    for (const word of [/\bTODO\b/, /\bTBD\b/, /lorem ipsum/i, /content goes here/i, /coming soon/i]) {
      assert.doesNotMatch(text, word, `${rel}: ${word}`);
    }
    assert.doesNotMatch(html, /class="[^"]*\bscaffold\b/, `${rel} still has the scaffold block`);
    for (const section of html.matchAll(/<section\b([^>]*)>([\s\S]*?)<\/section>/g)) {
      // A section that starts hidden is filled in by a script: the deadline bar above the header (site.js).
      if (/\bhidden\b/.test(section[1])) continue;
      assert.ok(section[2].replace(/<[^>]+>/g, "").trim().length > 20, `${rel}: an empty section`);
    }
  }
});

test("page strings in the HTML match their English entries", () => {
  for (const rel of [...learnPages, "resources/index.html"]) {
    const html = read(rel).replace(/<!-- chrome:(head|header|next|footer)\b[\s\S]*?<!-- \/chrome:\1 -->/g, "");
    for (const match of html.matchAll(/<(\w+)([^>]*)\sdata-i18n="((?:learn|resources)\.[^"]+)"([^>]*)>([^<]*)<\/\1>/g)) {
      const key = match[3];
      assert.ok(Object.hasOwn(EN, key), `${rel}: ${key} has an English entry`);
      if (!/data-i18n-values/.test(match[2] + match[4])) assert.equal(decode(match[5]), EN[key], `${rel}: ${key}`);
    }
  }
});

test("learn and resources stay light: no issue data, only their own strings and script", () => {
  for (const rel of [...learnPages, "resources/index.html"]) {
    const html = read(rel);
    assert.doesNotMatch(html, /issues\.json/, rel);
    assert.doesNotMatch(html, /assets\/app\.js/, rel);
    const own = rel.startsWith("learn/") ? "learn" : "resources";
    assert.match(html, new RegExp(`assets/i18n/pages/${own}\\.js" defer`), rel);
    assert.match(html, new RegExp(`assets/css/${own}\\.css`), rel);
    assert.match(html, new RegExp(`assets/${own}\\.js" defer`), rel);
  }
});

test("each chapter page has the chapter list, the pager and a link to its source", () => {
  for (const rel of learnPages.filter((page) => page !== "learn/index.html")) {
    const html = read(rel);
    assert.match(html, /<nav class="ch-nav"/, rel);
    assert.equal((html.match(/aria-current="page">/g) || []).length >= 1, true, rel);
    assert.match(html, /<nav class="pager"/, rel);
    assert.match(html, /blob\/main\/guide\/[\w-]+\.md"/, rel);
    assert.match(html, /<h1 class="page-title">[^<]+<\/h1>/, rel);
  }
});

test("the resources filters are in the page, hidden without JavaScript, with an empty state", () => {
  assert.match(resources, /<form class="res-filters" role="search" aria-label="Filter resources">/);
  for (const name of ["q", "category", "kind", "lang", "free"]) assert.match(resources, new RegExp(`name="${name}"`), name);
  assert.match(resources, /data-level="first-timer"/);
  assert.match(resources, /<div class="empty-state res-empty" hidden>\s*<p class="h3"[^>]*>Nothing matches/);
  // Every item says when its link was checked.
  const items = resources.match(/<li class="res-item"[\s\S]*?<\/li>/g) || [];
  assert.ok(items.length > 0);
  for (const item of items) assert.match(item, /checked <time datetime="\d{4}-\d{2}-\d{2}">/);
});

// ---- resources.js, run against a tiny fake page ------------------------------------------------

function fakeResources(search, early = {}) {
  const listeners = {};
  const el = (props = {}) => ({
    hidden: false, dataset: {}, attrs: {}, children: [], classList: { add() {} },
    setAttribute(name, value) { this.attrs[name] = value; }, removeAttribute(name) { delete this.attrs[name]; },
    addEventListener(type, fn) { (this.listeners ??= {})[type] = fn; }, querySelector: () => null, append() {},
    ...props,
  });
  const select = (values) => el({ value: "", options: values.map((value) => ({ value })) });
  const item = (category, level, kind, free, langs, text) =>
    el({ dataset: { category, level, kind, free, langs, search: text } });
  const items = [
    item("git", "first-timer", "guide", "1", "en de", "pro git book"),
    item("git", "intermediate", "video", "1", "en", "missing semester"),
    item("books", "maintainer", "book", "0", "en", "working in public"),
  ];
  const groups = ["git", "books"].map((category) => el({
    dataset: { category },
    querySelectorAll: () => items.filter((i) => i.dataset.category === category),
    querySelector: () => null,
  }));
  const fields = { q: el({ value: "" }), category: select(["", "git", "books"]), kind: select(["", "guide", "video", "book"]), lang: select(["", "de"]), free: el({ checked: false }) };
  for (const [name, value] of Object.entries(early)) fields[name][name === "free" ? "checked" : "value"] = value;
  const levels = ["", "first-timer", "intermediate", "maintainer"].map((level) => el({ dataset: { level } }));
  const count = el({ dataset: { topics: "2" }, textContent: "" });
  const empty = el({ hidden: true });
  const form = el({ elements: fields, querySelectorAll: () => levels });
  const layout = el({
    dataset: { fold: "6" },
    querySelectorAll: (sel) => (sel === ".res-group" ? groups : sel === ".res-item" ? items : []),
    querySelector: (sel) => (sel === ".res-count" ? count : sel === ".res-empty" ? empty : null),
  });
  const urls = [];
  const context = {
    window: {}, matchMedia: () => ({ matches: true }), URLSearchParams,
    location: { search, pathname: "/resources/", hash: "" },
    history: { replaceState: (a, b, url) => urls.push(url) },
    document: {
      querySelector: (sel) => (sel === ".res-layout" ? layout : sel === ".res-filters" ? form : null),
      addEventListener(type, fn) { listeners[type] = fn; }, activeElement: null,
    },
  };
  vm.runInNewContext(readFileSync(new URL("assets/resources.js", SITE), "utf8"), context);
  return { items, groups, fields, levels, count, empty, form, urls };
}

test("resources.js reads the filters from the URL and shows only matching resources", () => {
  const page = fakeResources("?category=git&level=first-timer");
  assert.deepEqual(page.items.map((i) => i.hidden), [false, true, true]);
  assert.deepEqual(page.groups.map((g) => g.hidden), [false, true]);
  assert.equal(page.count.textContent, "1 of 3 resources matches.");
  assert.equal(page.fields.category.value, "git");
});

test("resources.js filters by language, free and search, and shows the empty state when nothing is left", () => {
  assert.deepEqual(fakeResources("?lang=de").items.map((i) => i.hidden), [false, true, true]);
  assert.deepEqual(fakeResources("?free=1").items.map((i) => i.hidden), [false, false, true]);
  assert.deepEqual(fakeResources("?q=public").items.map((i) => i.hidden), [true, true, false]);
  const none = fakeResources("?q=nothing-like-this");
  assert.equal(none.empty.hidden, false);
  assert.equal(none.count.hidden, true);
  const all = fakeResources("?category=unknown&level=nope");
  assert.deepEqual(all.items.map((i) => i.hidden), [false, false, false], "unknown values are ignored");
  assert.equal(all.count.textContent, "3 resources in 2 topics.");
});

test("what was typed or picked on /resources/ before the script is in is kept, also over the address", () => {
  for (const [early, hidden, query] of [
    [{ q: "public" }, [true, true, false], "q=public"],
    [{ q: " Semester" }, [true, false, true], "q=Semester"],
    [{ category: "books" }, [true, true, false], "category=books"],
    [{ kind: "video" }, [true, false, true], "kind=video"],
    [{ lang: "de" }, [false, true, true], "lang=de"],
    [{ free: true }, [false, false, true], "free=1"],
  ]) {
    const [[name, value]] = Object.entries(early);
    const view = fakeResources("", early);
    assert.deepEqual(view.items.map((i) => i.hidden), hidden, name);
    assert.equal(view.fields[name][name === "free" ? "checked" : "value"], value, `${name} stays as it was typed`);
    assert.deepEqual(view.urls, [`/resources/?${query}`], "the address says what the list shows");
  }
  // The rest of a shared link still counts.
  const both = fakeResources("?category=git&q=book", { q: "semester" });
  assert.deepEqual(both.items.map((i) => i.hidden), [true, false, true]);
  assert.deepEqual(both.urls, ["/resources/?category=git&q=semester"]);
  // Nothing typed, or the same again after a reload: the address stays as it is.
  assert.deepEqual(fakeResources("?q=public").urls, []);
  assert.deepEqual(fakeResources("?q=public", { q: "public" }).urls, []);
});

test("the empty corner of a comparison table looks like the rest of its header row", () => {
  const css = readFileSync(new URL("../site/assets/css/learn.css", import.meta.url), "utf8");
  // The corner is a <td>, because a header with nothing in it is read out as an empty header.
  assert.match(css, /\.prose th, \.prose thead td \{ background: var\(--sunken\);/);
});
