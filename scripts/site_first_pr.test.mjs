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

// ---- My first PRs panel ----------------------------------------------------------------------
// A small DOM stand-in that runs the real first-pr.js and tracker.js, with storage and fetch faked.

const trackerScript = readFileSync(new URL("../site/assets/tracker.js", import.meta.url), "utf8");

class FakeNode {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.listeners = {};
    this.className = "";
    this.hidden = false;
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
  contains() { return false; }
  focus() {}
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

async function bootPanel({ storage = panelStorage(), routes = {}, blockStorage = false } = {}) {
  const panel = new FakeNode("section");
  panel.hidden = true;
  const calls = [];
  const document = {
    hidden: false,
    activeElement: null,
    querySelectorAll: () => [],
    querySelector: () => null,
    getElementById: (id) => (id === "my-prs" ? panel : null),
    createElement: (tag) => new FakeNode(tag),
    createDocumentFragment: () => new FakeNode("#fragment"),
    addEventListener() {},
  };
  const window = {
    addEventListener() {},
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
    setTimeout: () => 0, setInterval: () => 0,
  };
  vm.runInNewContext(i18n, context);
  vm.runInNewContext(trackerScript, context);
  vm.runInNewContext(script, context);
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setImmediate(resolve));
  return { panel, calls, storage };
}

const AIRFLOW_ISSUE = "https://github.com/apache/airflow/issues/70031";
const AIRFLOW_PR = "https://github.com/apache/airflow/pull/78981";
const tracked = (entry) => JSON.stringify({ [AIRFLOW_ISSUE]: { repo: "apache/airflow", title: "Filter by tag box", updated: "2026-12-17", since: "2026-12-12", ...entry } });

test("the page has a hidden panel slot above the checklist and loads tracker.js before first-pr.js", () => {
  assert.match(html, /<section class="my-prs" id="my-prs" aria-labelledby="my-prs-title" hidden><\/section>/);
  assert.ok(html.indexOf('id="my-prs"') < html.indexOf('class="steps first-pr-steps"'));
  assert.ok(html.indexOf("tracker.js") < html.indexOf("first-pr.js"));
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

test("a merged issue says so and points to For you in next-step mode for that username", async () => {
  const storage = panelStorage({
    "radar-tracked-issues": tracked({ status: "merged", pr: AIRFLOW_PR }),
    "radar-github-user": "AlessioMasala7",
  });
  const page = await bootPanel({ storage });
  const row = page.panel.find("my-pr");
  assert.equal(row.dataset.step, "merged");
  const merged = row.find("my-pr-merged");
  assert.equal(merged.find("my-pr-congrats").textContent, "Merged. Your change is part of apache/airflow now.");
  assert.equal(merged.find("strong-link").href, "../for-you/?u=AlessioMasala7&mode=next");
  assert.ok(merged.find("my-pr-share"), "share line for your own merged PR");
  assert.equal(page.calls.length, 0, "a merged issue is never checked again");
});

test("without a username the next step after a merge is plain For you", async () => {
  const page = await bootPanel({ storage: panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }) }) });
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
    source: { type: "issue", issue: { html_url: AIRFLOW_PR, state: "open", user: { login: "AlessioMasala7" }, created_at: "2026-12-14T15:27:24Z", closed_at: null, pull_request: { html_url: AIRFLOW_PR, merged_at: null } } },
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
  assert.equal(JSON.parse(storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE].status, "merged");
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

// A merged pull request by AlessioMasala7 that closes apache/airflow#70031, as GitHub's search returns it.
const searchHit = {
  number: 78981, state: "closed", draft: false,
  title: "Make multiselect filter pill and dropdown width responsive",
  body: "Instead of a fixed `460px` width the pill fits its content.\n\nCloses: #70031",
  created_at: "2026-12-14T15:27:24Z", closed_at: "2026-12-17T16:13:04Z",
  html_url: AIRFLOW_PR, user: { login: "AlessioMasala7" },
  pull_request: { html_url: AIRFLOW_PR, merged_at: "2026-12-17T16:13:04Z" },
};
const searchRoute = (items) => (url) => (url.startsWith("https://api.github.com/search/issues?") ? { total_count: items.length, items } : undefined);

test("an empty tracker offers to find your pull requests, and one search fills it", async () => {
  const page = await bootPanel({ routes: searchRoute([searchHit]) });
  const form = page.panel.find("my-prs-refill");
  assert.ok(form, "the empty state has the username form");
  form.all.find((node) => node.tagName === "INPUT").value = "AlessioMasala7";
  form.fire("submit");
  await settle();
  assert.equal(page.calls.length, 1);
  assert.match(page.calls[0], /^https:\/\/api\.github\.com\/search\/issues\?q=type%3Apr%20author%3AAlessioMasala7%20-user%3AAlessioMasala7%20created%3A%3E%3D\d{4}-\d{2}-\d{2}&sort=created&order=desc&per_page=30$/);
  assert.equal(page.storage.map.get("radar-github-user"), "AlessioMasala7");
  const row = page.panel.find("my-pr");
  assert.equal(row.dataset.step, "merged");
  assert.equal(row.find("my-pr-title").href, AIRFLOW_ISSUE);
  assert.equal(page.panel.find("my-pr-merged").find("strong-link").href, "../for-you/?u=AlessioMasala7&mode=next");
  assert.ok(JSON.parse(page.storage.map.get("radar-tracked-issues"))[AIRFLOW_ISSUE], "stored for the home page cards too");
  assert.equal(page.calls.length, 1, "the search answer counts as the first check");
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
  const form = page.panel.find("my-prs-refill");
  form.all.find((node) => node.tagName === "INPUT").value = "not a username!";
  form.fire("submit");
  await settle();
  assert.equal(page.calls.length, 0);
  assert.ok(page.panel.find("my-prs-refill").find("my-prs-error"), "error shown");
});

test("with a username set, finding your pull requests stays one click away", async () => {
  const storage = panelStorage({ "radar-tracked-issues": tracked({ status: "merged" }), "radar-github-user": "AlessioMasala7" });
  const page = await bootPanel({ storage });
  const find = page.panel.find("my-prs-user").all.find((node) => node.textContent === "Find my PRs");
  assert.ok(find, "Find my PRs next to the username");
});
