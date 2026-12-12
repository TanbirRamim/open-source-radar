import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../site/first-pr/index.html", import.meta.url), "utf8");
const script = readFileSync(new URL("../site/assets/first-pr.js", import.meta.url), "utf8");
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");

// Tiny DOM stand-in: enough for first-pr.js (querySelector, prepend, classList, events).
function el(id, tag = "li") {
  const listeners = {};
  const classes = new Set();
  return {
    id, tag, hidden: tag === "p" || tag === "button", textContent: "", children: [], attrs: {},
    classList: { toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)), contains: (c) => classes.has(c) },
    setAttribute(k, v) { this.attrs[k] = v; },
    prepend(child) { this.children.unshift(child); },
    append(child) { this.children.push(child); },
    querySelector() { return this.strong; },
    addEventListener(type, fn) { listeners[type] = fn; },
    fire(type) { listeners[type]?.(); },
  };
}

function boot(storage) {
  const ids = [...html.matchAll(/<li id="([a-z]+)"/g)].map((m) => m[1]);
  const steps = ids.map((id) => {
    const step = el(id);
    step.strong = { ...el(id + "-title", "strong"), textContent: id };
    return step;
  });
  const nodes = {
    "first-pr-progress": el("p", "p"),
    "first-pr-count": el("c", "span"),
    "first-pr-reset": el("r", "button"),
    "first-pr-done": el("first-pr-done", "section"),
  };
  const document = {
    querySelectorAll: () => steps,
    querySelector: (selector) => (selector === ".first-pr-done" ? nodes["first-pr-done"] : null),
    getElementById: (id) => nodes[id],
    createElement: () => { const b = el("box", "input"); b.checked = false; return b; },
  };
  vm.runInNewContext(script, { window: {}, document, localStorage: storage, JSON });
  return { steps, nodes, box: (i) => steps[i].strong.children[0], link: (i) => steps[i].children.at(-1) };
}

function memoryStorage() {
  const data = {};
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); } };
}

test("page has the progress line and loads the script after i18n", () => {
  assert.match(html, /id="first-pr-progress" hidden/);
  assert.ok(html.indexOf("i18n.js") < html.indexOf("first-pr.js"));
});

test("ticking a step is remembered across visits and reset clears it", () => {
  const storage = memoryStorage();
  let page = boot(storage);
  assert.equal(page.nodes["first-pr-progress"].hidden, false);
  assert.equal(page.steps.length, 7);
  assert.equal(page.nodes["first-pr-reset"].hidden, true);
  page.box(0).checked = true;
  page.box(0).fire("change");
  page.box(2).checked = true;
  page.box(2).fire("change");
  assert.deepEqual(JSON.parse(storage.data["radar-first-pr-done"]), ["claim", "fork"]);

  page = boot(storage);
  assert.equal(page.box(0).checked, true);
  assert.equal(page.box(1).checked, false);
  assert.ok(page.steps[2].classList.contains("done"));
  assert.equal(page.nodes["first-pr-count"].textContent, "firstPr.progress");
  assert.equal(page.nodes["first-pr-reset"].hidden, false);

  page.nodes["first-pr-reset"].fire("click");
  assert.equal(storage.data["radar-first-pr-done"], "[]");
  assert.equal(page.box(0).checked, false);
});

test("the share row is highlighted only when every step is checked", () => {
  const page = boot(memoryStorage());
  const finished = page.nodes["first-pr-done"];
  assert.equal(finished.classList.contains("all-done"), false);

  page.steps.forEach((_, i) => {
    page.box(i).checked = true;
    page.box(i).fire("change");
  });
  assert.ok(finished.classList.contains("all-done"));

  page.box(3).checked = false;
  page.box(3).fire("change");
  assert.equal(finished.classList.contains("all-done"), false);

  page.steps.forEach((_, i) => {
    page.box(i).checked = true;
    page.box(i).fire("change");
  });
  assert.ok(finished.classList.contains("all-done"));
});

test("a returning visitor who finished sees the highlight right away, and reset drops it", () => {
  assert.match(html, /<section class="first-pr-done">/);
  const storage = memoryStorage();
  let page = boot(storage);
  page.steps.forEach((_, i) => {
    page.box(i).checked = true;
    page.box(i).fire("change");
  });

  page = boot(storage);
  assert.ok(page.nodes["first-pr-done"].classList.contains("all-done"));
  page.nodes["first-pr-reset"].fire("click");
  assert.equal(page.nodes["first-pr-done"].classList.contains("all-done"), false);
});

test("broken or blocked storage doesn't break the page", () => {
  const page = boot({ getItem: () => "{not json", setItem: () => { throw new Error("quota"); } });
  page.box(1).checked = true;
  page.box(1).fire("change");
  assert.ok(page.steps[1].classList.contains("done"));
});

test("every locale with the first-pr page translates the checklist", () => {
  const pages = [...i18n.matchAll(/"firstPr\.title": "/g)].length;
  for (const key of ["progress", "reset", "stepDone", "stepLink"]) {
    assert.equal([...i18n.matchAll(new RegExp(`"firstPr\\.${key}": "`, "g"))].length, pages, key);
  }
  assert.match(i18n, /"firstPr\.progress": "\{done\} of \{total\} steps done"/);
});

test("each step gets a # link to its own anchor so it can be shared", () => {
  const page = boot(memoryStorage());
  page.steps.forEach((step, i) => {
    const link = page.link(i);
    assert.equal(link.className, "step-link");
    assert.equal(link.href, `#${step.id}`);
    assert.equal(link.attrs["aria-label"], `firstPr.stepLink: ${step.id}`);
  });
});

test("theme-color tags match the home page so the bar color can't drift", () => {
  const home = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
  const themeColors = (page) => [...page.matchAll(/<meta name="theme-color"[^>]*>/g)].map((m) => m[0]);
  const expected = themeColors(home);
  assert.equal(expected.length, 2, "home page should have a light and a dark theme-color");
  assert.ok(expected.some((tag) => tag.includes("prefers-color-scheme: light")));
  assert.ok(expected.some((tag) => tag.includes("prefers-color-scheme: dark")));
  assert.deepEqual(themeColors(html), expected);
});

test("first PR page offers user-initiated share links", () => {
  const page = readFileSync(new URL("../site/first-pr/index.html", import.meta.url), "utf8");
  const i18nSrc = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");
  const share = page.match(/<p class="first-pr-share"[\s\S]*?<\/p>/);
  assert.ok(share, "share row exists");
  for (const host of ["bsky.app/intent/compose?text=", "mastodonshare.com/?text=", "x.com/intent/post?text=", "linkedin.com/sharing/share-offsite/?url="]) {
    assert.ok(share[0].includes(host), host);
  }
  assert.ok(share[0].includes(encodeURIComponent("https://tanbirramim.github.io/open-source-radar/")));
  assert.doesNotMatch(share[0], /<script|onclick/);
  // Same locales that translate the rest of the page.
  assert.equal([...i18nSrc.matchAll(/"firstPr\.shareLabel": "/g)].length, [...i18nSrc.matchAll(/"firstPr\.title": "/g)].length);
});
