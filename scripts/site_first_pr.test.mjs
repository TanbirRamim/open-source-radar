import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/first-pr/index.html", import.meta.url), "utf8");
const script = readFileSync(new URL("../site/assets/first-pr.js", import.meta.url), "utf8");
const i18n = i18nSource();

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
    focus() { this.focused = true; },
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
    createElement: (tag) => { const b = el(tag, tag); b.checked = false; return b; },
  };
  vm.runInNewContext(script, { window: {}, document, localStorage: storage, JSON });
  // Each box sits in a label at the start of the step's title; the link is the last thing in the step.
  const tick = (i) => steps[i].strong.children[0];
  return { steps, nodes, tick, box: (i) => tick(i).children[0], link: (i) => steps[i].children.at(-1) };
}

function memoryStorage() {
  const data = {};
  return { data, getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); } };
}

test("page has the progress line and loads the script after i18n", () => {
  // On the page from the start, so the steps don't move when the script counts.
  assert.match(html, /<p class="first-pr-progress" id="first-pr-progress"><span id="first-pr-count"[^>]*>0 of 7 steps done<\/span>/);
  assert.equal([...html.matchAll(/<li id="([a-z]+)"/g)].length, 7);
  assert.ok(html.indexOf("assets/i18n.js") < html.indexOf("assets/first-pr.js"));
});

test("ticking a step is remembered across visits and reset clears it", () => {
  const storage = memoryStorage();
  let page = boot(storage);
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
  // Start over hides itself, so the keyboard moves to the first step instead of falling back to the page.
  assert.equal(page.nodes["first-pr-reset"].hidden, true);
  assert.ok(page.box(0).focused);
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

test("each tick box sits in a label, so a finger has more than the 18px box to hit", () => {
  const page = boot(memoryStorage());
  page.steps.forEach((step, i) => {
    const tick = page.tick(i);
    assert.equal(tick.tag, "label");
    assert.equal(tick.className, "step-tick");
    assert.equal(tick.children.length, 1, "the label holds the box and no text");
    const box = page.box(i);
    assert.equal(box.tag, "input");
    assert.equal(box.type, "checkbox");
    assert.equal(box.className, "step-check");
    // The label has no text of its own, so the box still carries the name a screen reader says.
    assert.equal(box.attrs["aria-label"], `firstPr.stepDone: ${step.id}`);
  });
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
  const home = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const themeColors = (page) => [...page.matchAll(/<meta name="theme-color"[^>]*>/g)].map((m) => m[0]);
  const expected = themeColors(home);
  assert.equal(expected.length, 2, "home page should have a light and a dark theme-color");
  assert.ok(expected.some((tag) => tag.includes("prefers-color-scheme: light")));
  assert.ok(expected.some((tag) => tag.includes("prefers-color-scheme: dark")));
  assert.deepEqual(themeColors(html), expected);
});

test("first PR page offers user-initiated share links", () => {
  const page = readFileSync(new URL("../site/first-pr/index.html", import.meta.url), "utf8");
  const i18nSrc = i18nSource();
  const share = page.match(/<p class="first-pr-share"[\s\S]*?<\/p>/);
  assert.ok(share, "share row exists");
  for (const host of ["bsky.app/intent/compose?text=", "mastodonshare.com/?text=", "x.com/intent/post?text=", "linkedin.com/sharing/share-offsite/?url="]) {
    assert.ok(share[0].includes(host), host);
  }
  assert.ok(share[0].includes(encodeURIComponent("https://radar.tanbirramim.com/")));
  assert.doesNotMatch(share[0], /<script|onclick/);
  // Same locales that translate the rest of the page.
  assert.equal([...i18nSrc.matchAll(/"firstPr\.shareLabel": "/g)].length, [...i18nSrc.matchAll(/"firstPr\.title": "/g)].length);
});

// ---- My first PRs panel ----------------------------------------------------------------------
// A small DOM stand-in that runs the real first-pr.js and tracker.js, with storage and fetch faked.

const trackerScript = readFileSync(new URL("../site/assets/tracker.js", import.meta.url), "utf8");
const siteScript = readFileSync(new URL("../site/assets/site.js", import.meta.url), "utf8");
const asset = (path) => readFileSync(new URL(`../site/assets/${path}`, import.meta.url), "utf8");

class FakeNode {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.listeners = {};
    this.className = "";
    this.hidden = false;
    this.style = {};
    this.ownText = "";
    this.html = null;
  }
  get textContent() {
    return this.ownText + this.children.map((child) => (typeof child === "string" ? child : child.textContent)).join("");
  }
  set textContent(value) {
    this.ownText = String(value);
    this.children = [];
  }
  set innerHTML(value) {
    this.html = String(value);
    this.ownText = this.html.replace(/<[^>]+>/g, "");
    this.children = [];
  }
  append(...nodes) {
    for (const node of nodes) {
      if (node instanceof FakeNode && node.tagName === "#FRAGMENT") this.children.push(...node.children);
      else this.children.push(node);
    }
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.ownText = "";
    this.append(...nodes);
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  addEventListener(type, listener) { (this.listeners[type] ||= []).push(listener); }
  fire(type, event = {}) { for (const listener of this.listeners[type] || []) listener({ preventDefault() {}, ...event }); }
  contains(node) { return node === this || this.all.includes(node); }
  focus() { if (this.ownerDocument) this.ownerDocument.activeElement = this; }
  get all() {
    return this.children.filter((child) => child instanceof FakeNode).flatMap((child) => [child, ...child.all]);
  }
  find(className) { return this.all.find((node) => node.className.split(" ").includes(className)); }
  findAll(className) { return this.all.filter((node) => node.className.split(" ").includes(className)); }
  querySelector(selector) {
    const focus = selector.match(/^\[data-focus="(.+)"\]$/);
    if (focus) return this.all.find((node) => node.dataset.focus === focus[1]) ?? null;
    const [outer, inner] = selector.split(" ");
    const parent = this.find(outer.slice(1));
    return parent?.all.find((node) => node.tagName === inner.toUpperCase()) ?? null;
  }
}

function panelStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    map,
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
  };
}

// `late` is a locale whose file comes in after the page's scripts: call page.arrive() to let it in.
async function bootPanel({ storage = panelStorage(), routes = {}, blockStorage = false, chrome = false, late = null } = {}) {
  const panel = new FakeNode("section");
  const calls = [];
  const listeners = { window: {}, document: {} };
  const listen = (where) => (type, listener) => { (listeners[where][type] ||= []).push(listener); };
  const document = {
    hidden: false,
    activeElement: null,
    querySelectorAll: () => [],
    querySelector: () => null,
    getElementById: (id) => (id === "my-prs" ? panel : null),
    createElement: (tag) => Object.assign(new FakeNode(tag), { ownerDocument: document }),
    createDocumentFragment: () => new FakeNode("#fragment"),
    addEventListener: listen("document"),
  };
  panel.ownerDocument = document;
  const window = {
    innerWidth: 375,
    addEventListener: listen("window"),
    fetch: async (url) => {
      calls.push(url);
      const route = typeof routes === "function" ? routes(url) : routes[url];
      if (!route) throw new TypeError("Failed to fetch");
      return { ok: true, status: 200, headers: { get: (name) => (name === "x-ratelimit-remaining" ? "40" : null) }, json: async () => route };
    },
  };
  Object.defineProperty(window, "localStorage", {
    get() {
      if (blockStorage) throw new Error("SecurityError");
      return storage;
    },
  });
  document.documentElement = { dataset: {} };
  const context = {
    window, document, JSON, Intl, URL, CSS: { escape: (value) => value },
    navigator: { language: "en", languages: ["en"], clipboard: { writeText: async () => {} } },
    localStorage: storage,
    setTimeout: (fn) => { document.later = fn; return 0; }, setInterval: () => 0,
  };
  const file = { addEventListener(type, listener) { this[type] = listener; } };
  if (late) Object.assign(context, { RadarLocaleScript: file, navigator: { ...context.navigator, languages: [late] } });
  vm.runInNewContext(late ? asset("i18n.js") : i18n, context);
  // site.js holds the shared once-only star helper; it loads first on the real page.
  if (chrome) {
    window.__radarChromeNoRun = true;
    vm.runInNewContext(siteScript, { ...context, URLSearchParams });
  }
  vm.runInNewContext(trackerScript, context);
  vm.runInNewContext(script, context);
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setImmediate(resolve));
  const fire = (where) => (type, event = {}) => { for (const listener of listeners[where][type] || []) listener(event); };
  const arrive = () => {
    vm.runInNewContext(asset(`i18n/${late}.js`), context);
    file.load();
    fire("document")("radar:i18n-ready");
  };
  return { panel, calls, storage, document, arrive, fireWindow: fire("window"), fireDocument: fire("document") };
}

const AIRFLOW_ISSUE = "https://github.com/apache/airflow/issues/70031";
const AIRFLOW_PR = "https://github.com/apache/airflow/pull/78981";
const tracked = (entry) => JSON.stringify({ [AIRFLOW_ISSUE]: { repo: "apache/airflow", title: "Filter by tag box", updated: "2026-12-17", since: "2026-12-12", ...entry } });

const panelHtml = html.match(/<section class="my-prs" id="my-prs" aria-labelledby="my-prs-title">([\s\S]*?)<\/section>/)?.[1];

test("the page has the tracker above the checklist and loads tracker.js before first-pr.js", () => {
  assert.ok(panelHtml);
  assert.ok(html.indexOf('id="my-prs"') < html.indexOf('class="steps first-pr-steps"'));
  assert.ok(html.indexOf("assets/tracker.js") < html.indexOf("assets/first-pr.js"));
});

test("with storage blocked the panel stays hidden and nothing is fetched", async () => {
  const page = await bootPanel({ blockStorage: true });
  assert.equal(page.panel.hidden, true);
  assert.equal(page.calls.length, 0);
});

test("with nothing tracked the panel shows where to find an issue and makes no request", async () => {
  const page = await bootPanel();
  assert.equal(page.panel.hidden, false);
  const empty = page.panel.find("my-prs-empty");
  assert.ok(empty, "empty state");
  const links = empty.all.find((node) => node.html !== null).html;
  for (const href of ['href="../"', 'href="../for-you/"', 'href="../beginner/"']) assert.ok(links.includes(href), href);
  assert.equal(page.calls.length, 0);
});

test("the page ships the empty tracker as the script draws it, so the steps below hold still", async () => {
  const drawn = (await bootPanel()).panel.children[0];
  // Every element in order with its class, and the text of those that hold no other element we list.
  const script = drawn.all.map((node) => [node.tagName.toLowerCase(), node.className, node.all.length ? "" : node.html ?? node.ownText]);
  const page = [...panelHtml.replace(/^\s*<div>/, "").matchAll(/<(div|h2|p|form|label|input|button)\b([^>]*)>(?:([^<]*(?:<a [^>]*>[^<]*<\/a>[^<]*)*)(?=<\/\1>))?/g)]
    .map(([, tag, attributes, content]) => [tag, attributes.match(/class="([^"]*)"/)?.[1] ?? "", content ?? ""]);
  assert.deepEqual(page, script);
  const input = drawn.all.find((node) => node.tagName === "INPUT");
  for (const name of ["id", "type", "autocomplete", "placeholder"]) assert.ok(panelHtml.includes(` ${name}="${input[name]}"`), name);
  // It is text until the script takes over, with no name that would put a typed username in the address.
  assert.doesNotMatch(panelHtml, /<input[^>]* name=/);
});

test("someone who tracks an issue gets the height of their list back, not the empty state", async () => {
  const small = html.match(/<script>\s*\/\/ Someone who tracks issues[\s\S]*?<\/script>/)?.[0].replace(/<\/?script>/g, "");
  assert.ok(small, "the small script below the panel");
  const hold = (saved, tracking, innerWidth = 375) => {
    const style = {};
    const document = { documentElement: { dataset: tracking ? { tracking } : {} }, getElementById: () => ({ style }) };
    vm.runInNewContext(small, { document, innerWidth, localStorage: { getItem: () => saved } });
    return style.minHeight;
  };
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }), "radar-tracker-checks": mergedCheck() });
  const page = await bootPanel({ storage });
  assert.equal(page.panel.style.minHeight, "", "the script lets go once the list is drawn");
  assert.equal(page.panel.dataset.ready, "");
  page.panel.offsetHeight = 412;
  page.fireWindow("pagehide");
  const saved = storage.map.get("radar-my-prs-height");
  assert.equal(hold(saved, "1"), "412px");
  assert.equal(hold(saved, "1", 768), undefined, "another width has another height");
  assert.equal(hold(saved, ""), undefined, "tracking nothing: the empty state is on the page");
  assert.equal(hold(null, "1"), undefined);
  assert.equal(hold("375x<b>", "1"), "0px", "only ever a number");
  storage.map.delete("radar-tracked-issues");
  page.fireWindow("storage", { key: "radar-tracked-issues" });
  page.fireWindow("pagehide");
  assert.equal(storage.map.has("radar-my-prs-height"), false);
});

// GitHub's answer for apache/airflow#70031 once radar-demo-ana's pull request merged.
const mergedCheck = (author = "radar-demo-ana") => JSON.stringify({
  [AIRFLOW_ISSUE]: { at: Date.now() - 60 * 60 * 1000, people: [], prs: [{ url: AIRFLOW_PR, number: 78981, state: "merged", author, created: "2026-12-14T15:27:24Z", at: "2026-12-17T16:13:04Z" }] },
});

test("a merged issue says so and points to For you in next-step mode for that username", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "merged", pr: AIRFLOW_PR }),
    "radar-tracker-checks": mergedCheck(),
    "radar-github-user": "radar-demo-ana",
  });
  const page = await bootPanel({ storage });
  const row = page.panel.find("my-pr");
  assert.equal(row.dataset.step, "merged");
  const merged = row.find("my-pr-merged");
  assert.equal(merged.find("my-pr-congrats").textContent, "Merged. Your change is part of apache/airflow now.");
  assert.equal(merged.find("strong-link").href, "../for-you/?u=radar-demo-ana&mode=next");
  assert.ok(merged.find("my-pr-share"), "share line for your own merged PR");
  assert.equal(page.calls.length, 0, "a merged issue is never checked again");
});

test("without a username the next step after a merge is plain For you", async () => {
  const page = await bootPanel({ storage: panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }), "radar-tracker-checks": mergedCheck() }) });
  assert.equal(page.panel.find("my-pr-merged").find("strong-link").href, "../for-you/");
});

test("on load only issues due for a check are fetched, and a pull request found that way shows up", async () => {
  const fresh = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now() - 5 * 60 * 1000, prs: [], people: [] } }),
  });
  assert.equal((await bootPanel({ storage: fresh })).calls.length, 0);

  const stale = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now() - 40 * 60 * 1000, prs: [], people: [] } }),
  });
  const timeline = [{
    event: "cross-referenced",
    created_at: "2026-12-14T15:27:24Z",
    source: { type: "issue", issue: { html_url: AIRFLOW_PR, state: "open", user: { login: "radar-demo-ana" }, created_at: "2026-12-14T15:27:24Z", closed_at: null, pull_request: { html_url: AIRFLOW_PR, merged_at: null } } },
  }];
  const page = await bootPanel({ storage: stale, routes: { "https://api.github.com/repos/apache/airflow/issues/70031/timeline?per_page=100": timeline } });
  assert.deepEqual(page.calls, ["https://api.github.com/repos/apache/airflow/issues/70031/timeline?per_page=100"]);
  const row = page.panel.find("my-pr");
  assert.equal(row.dataset.step, "pr");
  assert.equal(row.find("my-pr-pr").all[0].href, AIRFLOW_PR);
});

test("while GitHub's limit is used up the panel says when it resets and asks nothing", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-github-limit": String(Date.now() + 20 * 60 * 1000),
  });
  const page = await bootPanel({ storage });
  assert.equal(page.calls.length, 0);
  assert.match(page.panel.find("my-prs-note").textContent, /^GitHub's limit of 60 lookups an hour is used up\. Radar checks again after \d/);
  assert.equal(page.panel.querySelector('[data-focus="check"]').getAttribute("aria-disabled"), "true");
  page.panel.querySelector('[data-focus="check"]').fire("click");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(page.calls.length, 0, "Check now waits for the reset too");
});

test("issue titles are put on the page as text, never as HTML", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "merged", title: '<img src=x onerror="alert(1)">' }) });
  const page = await bootPanel({ storage });
  const title = page.panel.find("my-pr-title");
  assert.equal(title.textContent, '<img src=x onerror="alert(1)">');
  assert.equal(title.html, null);
});

test("remove and mark done change the stored tracker", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "pr" }), "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }) });
  const page = await bootPanel({ storage });
  const buttons = page.panel.find("my-pr-actions").all;
  const markDone = buttons.find((node) => node.textContent === "Mark done");
  markDone.fire("click");
  const done = JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE];
  assert.equal(done.done, true);
  assert.equal(done.status, "pr", "the status the card shows isn't turned into a merge");
  const remove = page.panel.find("my-pr-actions").all.find((node) => node.textContent === "Remove");
  remove.fire("click");
  assert.equal(storage.map.has("radar-tracked-issues"), false);
  assert.ok(page.panel.find("my-prs-empty"), "back to the empty state");
});

const settle = async () => { for (let i = 0; i < 8; i += 1) await new Promise((resolve) => setImmediate(resolve)); };
const syncText = (page) => page.panel.find("my-prs-sync").all[0].textContent;

test("the last check reads as just now, then in minutes", async () => {
  const at = (ms) => panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now() - ms, prs: [], people: [] } }),
  });
  assert.equal(syncText(await bootPanel({ storage: at(5 * 1000) })), "Checked just now");
  assert.equal(syncText(await bootPanel({ storage: at(10 * 60 * 1000) })), "Checked 10 minutes ago");
});

test("the list is drawn again in the reader's language when that comes in late", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "claimed" }), "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }) });
  const hindi = await bootPanel({ storage, late: "hi" });
  const since = (page) => page.panel.find("my-pr").textContent;
  assert.equal(hindi.panel.find("my-prs-head").all[0].textContent, "My first PRs");
  assert.match(since(hindi), /Dec 12/);
  hindi.arrive();
  assert.match(hindi.panel.find("my-prs-head").all[0].textContent, /^मेरे/);
  assert.match(since(hindi), /12 दिस/, "the dates too");
  // German has no translation of this page, so the English list is left alone.
  const german = await bootPanel({ storage, late: "de" });
  const row = german.panel.find("my-pr");
  german.arrive();
  assert.equal(german.panel.find("my-pr"), row);
});

test("a username half typed when the language comes in is not lost", async () => {
  const page = await bootPanel({ late: "hi" });
  const input = page.panel.find("my-prs-refill").all.find((node) => node.tagName === "INPUT");
  input.value = "octo";
  input.focus();
  page.arrive();
  assert.equal(page.document.activeElement, input);
  assert.ok(page.panel.contains(input), "the field is still the same one");
});

// A merged pull request by radar-demo-ana that closes apache/airflow#70031, as GitHub's search returns it.
const searchHit = {
  number: 78981, state: "closed", draft: false,
  title: "Make multiselect filter pill and dropdown width responsive",
  body: "Instead of a fixed `460px` width the pill fits its content.\n\nCloses: #70031",
  created_at: "2026-12-14T15:27:24Z", closed_at: "2026-12-17T16:13:04Z",
  html_url: AIRFLOW_PR, user: { login: "radar-demo-ana" },
  pull_request: { html_url: AIRFLOW_PR, merged_at: "2026-12-17T16:13:04Z" },
};
const searchRoute = (items) => (url) => {
  if (url.startsWith("https://api.github.com/search/issues?")) return { total_count: items.length, items };
  if (url === "https://api.github.com/repos/apache/airflow/issues/70031") return { number: 70031, title: "Filter by tag box", state: "closed" };
  return undefined;
};

test("an empty tracker offers to find your pull requests, and one search fills it", async () => {
  const page = await bootPanel({ routes: searchRoute([searchHit]) });
  const form = page.panel.find("my-prs-refill");
  assert.ok(form, "the empty state has the username form");
  form.all.find((node) => node.tagName === "INPUT").value = "radar-demo-ana";
  form.fire("submit");
  await settle();
  assert.equal(page.calls.length, 2);
  assert.match(page.calls[0], /^https:\/\/api\.github\.com\/search\/issues\?q=type%3Apr%20author%3Aradar-demo-ana%20-user%3Aradar-demo-ana%20created%3A%3E%3D\d{4}-\d{2}-\d{2}&sort=created&order=desc&per_page=30$/);
  assert.equal(page.storage.map.get("radar-github-user"), "radar-demo-ana");
  const row = page.panel.find("my-pr");
  assert.equal(row.dataset.step, "merged");
  assert.equal(row.find("my-pr-title").href, AIRFLOW_ISSUE);
  assert.notEqual(row.find("my-pr-title").textContent, searchHit.title, "the PR's title isn't used for the issue");
  assert.equal(page.panel.find("my-pr-merged").find("strong-link").href, "../for-you/?u=radar-demo-ana&mode=next");
  assert.ok(JSON.parse(page.storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE], "stored for the home page cards too");
  assert.deepEqual(page.calls.slice(1), ["https://api.github.com/repos/apache/airflow/issues/70031"], "then one request for the issue's title, no check");
  assert.equal(row.find("my-pr-title").textContent, "Filter by tag box");
});

test("when none of your pull requests fixes an issue the empty tracker says so and keeps the form", async () => {
  const page = await bootPanel({ routes: searchRoute([]) });
  const form = page.panel.find("my-prs-refill");
  form.all.find((node) => node.tagName === "INPUT").value = "octocat";
  form.fire("submit");
  await settle();
  assert.equal(page.calls.length, 1);
  assert.ok(page.panel.find("my-prs-refill"), "the form stays");
  assert.equal(page.panel.find("my-prs-empty").find("my-prs-note").textContent, "Radar found no pull requests by octocat from the last 3 months that fix an issue in another project.");
});

test("a username that is not one asks for a fix and searches nothing", async () => {
  const page = await bootPanel({ routes: searchRoute([searchHit]) });
  // An empty field too: the button must not look dead.
  for (const typed of ["not a username!", "", "  "]) {
    const form = page.panel.find("my-prs-refill");
    form.all.find((node) => node.tagName === "INPUT").value = typed;
    form.fire("submit");
    await settle();
    assert.equal(page.calls.length, 0);
    assert.ok(page.panel.find("my-prs-refill").find("my-prs-error"), `error shown for ${JSON.stringify(typed)}`);
    assert.equal(page.panel.find("my-prs-refill").all.find((node) => node.tagName === "INPUT").getAttribute("aria-invalid"), "true");
  }
});

test("with a username set, finding your pull requests stays one click away", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }), "radar-github-user": "radar-demo-ana" });
  const page = await bootPanel({ storage });
  const find = page.panel.find("my-prs-user").all.find((node) => node.textContent === "Find my PRs");
  assert.ok(find, "Find my PRs next to the username");
});

// ---- Review fixes --------------------------------------------------------------------------

const OPEN_ISSUE = "https://github.com/apache/airflow/issues/79263";
const OPEN_PR = "https://github.com/apache/airflow/pull/79476";
const rowOf = (page, url) => page.panel.findAll("my-pr").find((row) => row.dataset.url === url);
const actionOf = (page, url, label) => rowOf(page, url).find("my-pr-actions").all.find((node) => node.textContent === label);
const twoIssues = () => panelStorage({
  "radar-tracked-issues": JSON.stringify({
    [AIRFLOW_ISSUE]: { status: "pr", repo: "apache/airflow", title: "Filter by tag box", updated: "2026-12-17", since: "2026-12-12" },
    [OPEN_ISSUE]: { status: "claimed", repo: "apache/airflow", title: "Docs for agents", updated: "2026-12-19", since: "2026-12-19" },
  }),
  "radar-tracker-checks": JSON.stringify({
    [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] },
    [OPEN_ISSUE]: { at: Date.now(), prs: [], people: [] },
  }),
});

test("two tabs: a stale tab's write keeps the other tab's change, and the other tab redraws", async () => {
  const storage = twoIssues();
  const stale = await bootPanel({ storage, routes: searchRoute([searchHit]) });
  const other = await bootPanel({ storage });
  actionOf(other, OPEN_ISSUE, "Mark done").fire("click");
  // The first tab never heard about it and finds your pull requests.
  stale.panel.querySelector('[data-focus="user-input"]').value = "radar-demo-ana";
  stale.panel.find("my-prs-user").fire("submit");
  stale.panel.querySelector('[data-focus="user-find"]').fire("click");
  await settle();
  const stored = JSON.parse(storage.map.get("radar-tracked-issues"));
  assert.equal(stored[OPEN_ISSUE].done, true, "the other tab's Mark done survives");
  // The other tab redraws from the storage event.
  other.fireWindow("storage", { key: "radar-tracked-issues" });
  assert.equal(rowOf(other, AIRFLOW_ISSUE).dataset.step, "merged");
});

test("Remove can be undone: the row comes back where it was, with its pull request and status", async () => {
  const storage = twoIssues();
  const list = JSON.parse(storage.map.get("radar-tracked-issues"));
  list[AIRFLOW_ISSUE] = { ...list[AIRFLOW_ISSUE], title: "Filter by tag {title} $&", pr: AIRFLOW_PR, status: "pr" };
  storage.map.set("radar-tracked-issues", JSON.stringify(list));
  const page = await bootPanel({ storage });
  const before = { list: storage.map.get("radar-tracked-issues"), rows: page.panel.find("my-prs-list").children.map((row) => row.dataset.step) };
  const checksBefore = JSON.parse(storage.map.get("radar-tracker-checks"));
  const at = page.panel.find("my-prs-list").children.indexOf(rowOf(page, AIRFLOW_ISSUE));
  actionOf(page, AIRFLOW_ISSUE, "Remove").fire("click");
  assert.equal(Object.hasOwn(JSON.parse(storage.map.get("radar-tracked-issues")), AIRFLOW_ISSUE), false);
  const line = page.panel.find("my-pr-removed");
  assert.equal(page.panel.find("my-prs-list").children.indexOf(line), at, "the line stands where the row was");
  assert.equal(line.textContent, "Removed Filter by tag {title} $&. Undo");
  const undo = page.document.activeElement;
  assert.equal(undo.dataset.focus, "undo", "the keyboard is on Undo");
  assert.equal(undo.getAttribute("aria-label"), "Undo: Filter by tag {title} $&");
  undo.fire("click");
  assert.deepEqual(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE], list[AIRFLOW_ISSUE]);
  assert.deepEqual(JSON.parse(storage.map.get("radar-tracker-checks")), checksBefore, "no new request to GitHub");
  assert.deepEqual(page.panel.find("my-prs-list").children.map((row) => row.dataset.step), before.rows);
  assert.equal(page.document.activeElement.dataset.focus, `title:${AIRFLOW_ISSUE}`);
  assert.equal(page.panel.find("my-pr-removed"), undefined);
});

test("Undo keeps the order of issues from the same day, and says it worked", async () => {
  const urls = [1, 2, 3, 4].map((n) => `https://github.com/apache/airflow/issues/${n}`);
  const storage = panelStorage({ "radar-tracked-issues": JSON.stringify(Object.fromEntries(urls.map((url, n) => [url, { status: "claimed", repo: "apache/airflow", title: `Issue ${n + 1}`, updated: "2026-12-12", since: "2026-12-12" }]))) });
  const page = await bootPanel({ storage });
  const order = () => page.panel.findAll("my-pr-title").map((node) => node.textContent);
  assert.deepEqual(order(), ["Issue 4", "Issue 3", "Issue 2", "Issue 1"]);
  for (const url of [urls[1], urls[3]]) {
    actionOf(page, url, "Remove").fire("click");
    page.panel.find("my-pr-removed").all.find((node) => node.textContent === "Undo").fire("click");
    assert.deepEqual(order(), ["Issue 4", "Issue 3", "Issue 2", "Issue 1"]);
    assert.deepEqual(Object.keys(JSON.parse(storage.map.get("radar-tracked-issues"))), urls);
  }
  page.document.later();
  assert.equal(page.panel.all.find((node) => node.getAttribute("aria-live")).textContent, "Issue 4 is back in your list.");
});

test("the last issue can come back too, and one tracked again in another tab needs no Undo", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "claimed" }), "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }) });
  const page = await bootPanel({ storage });
  const entry = JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE];
  actionOf(page, AIRFLOW_ISSUE, "Remove").fire("click");
  assert.ok(page.panel.find("my-prs-empty"));
  page.panel.find("my-pr-removed").all.find((node) => node.textContent === "Undo").fire("click");
  assert.deepEqual(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE], entry);
  actionOf(page, AIRFLOW_ISSUE, "Remove").fire("click");
  storage.map.set("radar-tracked-issues", tracked({ status: "pr" }));
  page.fireWindow("storage", { key: "radar-tracked-issues" });
  assert.equal(page.panel.find("my-pr-removed"), undefined);
  assert.equal(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].status, "pr");
});

test("a background redraw keeps keyboard focus on the same control", async () => {
  const storage = twoIssues();
  const page = await bootPanel({ storage });
  const remove = actionOf(page, OPEN_ISSUE, "Remove");
  remove.focus();
  page.fireDocument("visibilitychange");
  const active = page.document.activeElement;
  assert.notEqual(active, remove, "the list was drawn again");
  assert.equal(active.dataset.focus, `remove:${OPEN_ISSUE}`);
  assert.ok(page.panel.contains(active));
  // Another tab removes that issue: focus goes to the heading, not the page body.
  const list = JSON.parse(storage.map.get("radar-tracked-issues"));
  delete list[OPEN_ISSUE];
  storage.map.set("radar-tracked-issues", JSON.stringify(list));
  page.fireWindow("storage", { key: "radar-tracked-issues" });
  assert.equal(page.document.activeElement.dataset.focus, "heading");
});

test("marked done reads as done by you, never as a merge", async () => {
  const page = await bootPanel({ storage: twoIssues() });
  actionOf(page, AIRFLOW_ISSUE, "Mark done").fire("click");
  const row = rowOf(page, AIRFLOW_ISSUE);
  assert.equal(row.dataset.step, "done");
  assert.equal(row.find("my-pr-merged"), undefined);
  assert.doesNotMatch(row.textContent, /Your change is part of/);
  assert.equal(row.find("my-pr-done").textContent, "You marked this done. Find another issue");
  const steps = row.find("my-pr-steps").all.map((node) => node.textContent);
  assert.deepEqual(steps, ["Tracked", "Claimed", "PR opened", "Done"]);
});

test("a newly tracked issue links to the GitHub issue to claim it", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "tracked" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }),
  });
  const row = (await bootPanel({ storage })).panel.find("my-pr");
  const [link] = row.find("my-pr-next").all;
  assert.equal(link.textContent, "Next: comment to claim it");
  assert.equal(link.href, AIRFLOW_ISSUE);
});

test("step names match the home page cards", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "forked" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }),
  });
  const steps = (await bootPanel({ storage })).panel.find("my-pr-steps").all.map((node) => node.textContent);
  assert.deepEqual(steps, ["Tracked", "Forked", "PR opened", "Merged"]);
});

test("action buttons are named after their visible label", async () => {
  const page = await bootPanel({ storage: twoIssues() });
  for (const button of rowOf(page, AIRFLOW_ISSUE).find("my-pr-actions").all) {
    const name = button.getAttribute("aria-label") ?? button.textContent;
    assert.ok(name.startsWith(button.textContent), `"${name}" starts with "${button.textContent}"`);
    assert.ok(name.includes("Filter by tag box"), "and says which issue");
  }
});

test("without a username a pull request found for the issue isn't called yours", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), people: [], prs: [{ url: AIRFLOW_PR, number: 78981, state: "open", author: "radar-demo-ben", created: "2026-12-14T15:27:24Z", at: "2026-12-14T15:27:24Z" }] } }),
  });
  const row = (await bootPanel({ storage })).panel.find("my-pr");
  assert.equal(row.find("my-pr-next").all[0].textContent, "Next: watch the linked PR for review comments");
  assert.match(row.find("my-pr-pr").textContent, /by radar-demo-ben/);
});

test("a pasted link GitHub can't find says so and can be changed or removed", async () => {
  const BAD = "https://github.com/apache/airflow/pull/99999";
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "pr", pr: BAD }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [], badPr: BAD } }),
  });
  const page = await bootPanel({ storage });
  const bad = page.panel.find("my-pr-bad-link");
  assert.match(bad.textContent, /^GitHub can't find a pull request at that link\./);
  assert.equal(page.panel.find("my-prs-note"), undefined, "the issue isn't called missing");
  assert.equal(page.panel.find("my-pr-next"), undefined, "no 'watch the linked PR' when there is no PR to watch");
  bad.all.find((node) => node.textContent === "Change the link").fire("click");
  assert.equal(page.panel.find("my-prs-form").all.find((node) => node.tagName === "INPUT").value, BAD);
  page.panel.find("my-pr-bad-link").all.find((node) => node.textContent === "Remove the link").fire("click");
  assert.equal(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].pr, undefined);
});

test("an issue GitHub can't find offers no steps that lead to it", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), missing: true, prs: [], people: [] } }),
  });
  const row = (await bootPanel({ storage })).panel.find("my-pr");
  assert.equal(row.find("my-pr-next"), undefined);
  assert.equal(row.find("my-pr-title").href, undefined, "the title isn't a dead link");
  assert.deepEqual(row.find("my-pr-actions").all.map((node) => node.textContent), ["Remove"]);
  assert.ok(row.all.some((node) => node.textContent === "Find another issue"));
});

test("an issue GitHub keeps failing on says Radar will try again", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "claimed" }),
    "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { failedAt: Date.now(), failures: 1, prs: [], people: [] } }),
  });
  const page = await bootPanel({ storage });
  assert.equal(page.calls.length, 0, "it waits before asking again");
  assert.equal(page.panel.find("my-prs-note").textContent, "GitHub didn't answer for this issue. Radar tries again later.");
});

// ---- The one-time star line when a tracked issue first merges ----------------------------------

const mergedTimeline = [{
  event: "cross-referenced",
  created_at: "2026-12-14T15:27:24Z",
  source: { type: "issue", issue: { html_url: AIRFLOW_PR, state: "closed", user: { login: "radar-demo-ana" }, created_at: "2026-12-14T15:27:24Z", closed_at: "2026-12-17T16:13:04Z", pull_request: { html_url: AIRFLOW_PR, merged_at: "2026-12-17T16:13:04Z" } } },
}];
const TIMELINE = "https://api.github.com/repos/apache/airflow/issues/70031/timeline?per_page=100";
const aboutToMerge = (extra = {}) => panelStorage({
  "radar-tracked-issues": tracked({ status: "pr" }),
  "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now() - 40 * 60 * 1000, prs: [], people: [] } }),
  "radar-github-user": "radar-demo-ana",
  ...extra,
});

test("the first time a tracked issue turns merged, Your PRs shows one star line, and never again", async () => {
  const storage = aboutToMerge();
  const page = await bootPanel({ storage, chrome: true, routes: { [TIMELINE]: mergedTimeline } });
  assert.equal(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].status, "merged");
  const star = page.panel.find("my-prs-star");
  assert.ok(star, "star line");
  assert.match(star.all[0].html, /<a href="https:\/\/github.com\/TanbirRamim\/open-source-radar">star<\/a>/);
  assert.match(star.textContent, /Starring is never needed for a claim, review or merge\./);
  assert.equal(storage.map.get("radar-star-merged"), "shown", "claimed the moment it shows");
  assert.equal(storage.map.get("radar-star-nudge"), undefined, "the note on /issues/ keeps its own turn");
  // It stays through redraws until dismissed, then focus goes to the heading.
  page.fireDocument("visibilitychange");
  assert.ok(page.panel.find("my-prs-star"));
  page.panel.querySelector('[data-focus="star-dismiss"]').fire("click");
  assert.equal(page.panel.find("my-prs-star"), undefined);
  assert.equal(page.document.activeElement.dataset.focus, "heading");
  // A reload (already merged, key set) shows nothing.
  const again = await bootPanel({ storage, chrome: true });
  assert.equal(again.panel.find("my-prs-star"), undefined);
});

test("the note on /issues/ doesn't use up the tracker's star line", async () => {
  // This browser saw the one-time note after saving an issue. Its first tracked merge still gets a line.
  const storage = aboutToMerge({ "radar-star-nudge": "shown" });
  const page = await bootPanel({ storage, chrome: true, routes: { [TIMELINE]: mergedTimeline } });
  assert.equal(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].status, "merged");
  assert.ok(page.panel.find("my-prs-star"), "star line");
  assert.equal(storage.map.get("radar-star-merged"), "shown");
});

test("no tracker star line once a merge line has shown, or for an issue that was merged already", async () => {
  // The merge card shares the merge key, and an account known to have starred Radar has it set as well.
  const seen = aboutToMerge({ "radar-star-merged": "shown" });
  const page = await bootPanel({ storage: seen, chrome: true, routes: { [TIMELINE]: mergedTimeline } });
  assert.equal(JSON.parse(seen.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].status, "merged");
  assert.equal(page.panel.find("my-prs-star"), undefined);

  const before = panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }), "radar-tracker-checks": mergedCheck() });
  assert.equal((await bootPanel({ storage: before, chrome: true })).panel.find("my-prs-star"), undefined);
  for (const key of ["radar-star-merged", "radar-star-nudge"]) assert.equal(before.map.get(key), undefined, "nothing claimed");
});

test("a merge marked in another tab shows the star line here too", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "pr" }), "radar-tracker-checks": JSON.stringify({ [AIRFLOW_ISSUE]: { at: Date.now(), prs: [], people: [] } }) });
  const page = await bootPanel({ storage, chrome: true });
  assert.equal(page.panel.find("my-prs-star"), undefined);
  storage.map.set("radar-tracked-issues", tracked({ status: "merged" }));
  page.fireWindow("storage", { key: "radar-tracked-issues" });
  assert.ok(page.panel.find("my-prs-star"));
});

// Runs the head's own script the way a browser does, before anything is drawn.
function searchHead(search) {
  const code = [...html.split("</head>")[0].matchAll(/<script>([\s\S]*?)<\/script>/g)].map((match) => match[1]).find((text) => text.includes('"robots"'));
  assert.ok(code, "the head has the script");
  const robots = [];
  const canonical = { removed: false, remove() { this.removed = true; } };
  const document = {
    head: { appendChild: (node) => robots.push([node.tag, node.name, node.content]) },
    createElement: (tag) => ({ tag }),
    querySelector: (selector) => (selector === 'link[rel="canonical"]' ? canonical : null),
  };
  vm.runInNewContext(code, { document, location: { search }, URLSearchParams });
  return { robots, canonical: !canonical.removed };
}

test("a card of one pull request is never for search, and the page itself is", () => {
  for (const search of ["?pr=apache/airflow/78981", "?pr=apache%2Fairflow%2F78981", "?utm_source=x&pr=apache/airflow/78981", "?pr=https%3A%2F%2Fgithub.com%2Fapache%2Fairflow%2Fpull%2F78981", "?pr=nonsense", "?pr="]) {
    assert.deepEqual(searchHead(search), { robots: [["meta", "robots", "noindex"]], canonical: false }, search);
  }
  for (const search of ["", "?", "?utm_source=x", "?prs=1", "?q=pr"]) {
    assert.deepEqual(searchHead(search), { robots: [], canonical: true }, search || "the page itself");
  }
  const head = html.split("</head>")[0];
  assert.doesNotMatch(head, /<meta name="robots"/);
  assert.match(head, /<link rel="canonical" href="https:\/\/radar\.tanbirramim\.com\/first-pr\/">/);
  // Blocking the address in robots.txt would keep crawlers from ever reading the noindex.
  const robots = readFileSync(new URL("../site/robots.txt", import.meta.url), "utf8");
  assert.doesNotMatch(robots, /Disallow:\s*\/(first-pr|\*\?)/);
  // The address the card's own Copy link gives out is one of these.
  assert.match(readFileSync(new URL("../site/assets/merge-card.js", import.meta.url), "utf8"), /first-pr\/\?pr=\$\{pr\.repo\}/);
});
