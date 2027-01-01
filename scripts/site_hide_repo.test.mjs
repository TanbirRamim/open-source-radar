import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function loadHelpers() {
  const block = app.match(/  const HIDDEN_KEY = [\s\S]*?\n  function siteStorage/)?.[0];
  assert.ok(block, "hidden-project helpers are present");
  const context = {};
  vm.runInNewContext(`${block.replace(/\n  function siteStorage$/, "")}\nthis.loadHidden = loadHidden; this.saveHidden = saveHidden;`, context);
  return context;
}

function memoryStorage(initial = {}) {
  const items = { ...initial };
  return {
    items,
    getItem: (key) => (key in items ? items[key] : null),
    setItem: (key, value) => { items[key] = String(value); },
    removeItem: (key) => { delete items[key]; },
  };
}

test("hidden projects round-trip through storage, sorted", () => {
  const { loadHidden, saveHidden } = loadHelpers();
  const storage = memoryStorage();
  saveHidden(storage, new Set(["b/two", "a/one"]));
  assert.equal(storage.items["radar-hidden-repos"], '["a/one","b/two"]');
  assert.deepEqual([...loadHidden(storage)], ["a/one", "b/two"]);
});

test("showing everything again clears the stored key", () => {
  const { saveHidden } = loadHelpers();
  const storage = memoryStorage({ "radar-hidden-repos": '["a/one"]' });
  saveHidden(storage, new Set());
  assert.equal("radar-hidden-repos" in storage.items, false);
});

test("broken or blocked storage hides nothing", () => {
  const { loadHidden, saveHidden } = loadHelpers();
  assert.equal(loadHidden(memoryStorage({ "radar-hidden-repos": "not json" })).size, 0);
  assert.equal(loadHidden(memoryStorage({ "radar-hidden-repos": '{"a":1}' })).size, 0);
  assert.deepEqual([...loadHidden(memoryStorage({ "radar-hidden-repos": '["a/one", 3, null]' }))], ["a/one"]);
  assert.equal(loadHidden(null).size, 0);
  assert.doesNotThrow(() => saveHidden(null, new Set(["a/one"])));
  const throwing = { setItem() { throw new Error("quota"); }, removeItem() { throw new Error("quota"); } };
  assert.doesNotThrow(() => saveHidden(throwing, new Set(["a/one"])));
});

test("the filter skips hidden projects unless that project is picked", () => {
  assert.match(app, /if \(!values\.repo && hiddenRepos\.has\(issue\.repo\)\) return false;/);
});

test("the start picks skip hidden projects and projects whose team takes you in first", () => {
  const block = app.match(/  function renderStart\(\) \{[\s\S]*?\n  \}/)?.[0];
  assert.ok(block, "renderStart is present");
  const shelf = { window: {} };
  vm.runInNewContext(readFileSync(new URL("../site/assets/pick.js", import.meta.url), "utf8"), shelf);
  const dealt = [];
  const context = {
    FormData: class { entries() { return [["language", ""], ["comfort", "new"]]; } },
    startForm: {}, startList: { replaceChildren() {} }, startEmpty: {},
    teamFirst: shelf.window.RadarPick.teamFirst,
    bestBets: (issues) => { dealt.push(...issues.map((issue) => issue.repo)); return []; },
    hiddenRepos: new Set(["b/hidden"]),
    data: {
      repositories: { "a/open": {}, "b/hidden": {}, "c/team": { pr_access: "team" } },
      issues: ["a/open", "b/hidden", "c/team", "d/unknown"].map((repo) => ({ repo })),
    },
  };
  vm.runInNewContext(`${block}\nrenderStart();`, context);
  assert.deepEqual(dealt, ["a/open", "d/unknown"]);
});

test("each card has a hide button and the page has a way back", () => {
  assert.match(html, /class="link-button hide-repo" data-i18n="issue.hideProject"/);
  assert.match(html, /<div class="hidden-repos" id="hidden-repos" hidden>/);
  assert.match(html, /id="hidden-repos-show" data-i18n="hidden.show"/);
  assert.match(app, /hideRepo\.addEventListener\("click", \(\) => hideProject\(issue\)\)/);
});

function focusFixture(issues, pageSize = 50) {
  const block = app.match(/  function hideProject\(issue\) \{[\s\S]*?\n  \}/)?.[0];
  assert.ok(block, "hide handler is present");
  const focused = [];
  const hideStatus = { textContent: "" };
  const list = { children: [] };
  const context = {
    filtered: issues,
    shown: issues.length,
    hiddenRepos: new Set(),
    hideStatus,
    maybeShowStarNudge: () => {},
    list,
    document: {
      getElementById(id) {
        assert.equal(id, "results");
        return { focus: () => focused.push("results") };
      },
    },
    t(key, { name }) {
      assert.equal(key, "hidden.announcement");
      return name + " hidden.";
    },
    setHidden(next) {
      context.hiddenRepos = next;
      context.filtered = issues.filter((issue) => !next.has(issue.repo));
      context.shown = 0;
      list.children = [];
      context.renderMore();
    },
    renderMore() {
      const page = context.filtered.slice(context.shown, context.shown + pageSize);
      list.children.push(...page.map((issue) => ({
        querySelector(selector) {
          assert.equal(selector, ".issue-title");
          return { focus: () => focused.push(issue.title) };
        },
      })));
      context.shown += page.length;
    },
  };
  vm.runInNewContext(block, context);
  return { context, focused, hideStatus };
}

const card = (repo, title) => ({ repo, title });

test("hiding announces the project and focuses the next surviving card", () => {
  const hidden = card("team/hide", "Selected");
  const otherHidden = card("team/hide", "Also removed");
  const { context, focused, hideStatus } = focusFixture([
    card("team/before", "Previous"), hidden, otherHidden, card("team/after", "Next"),
  ]);
  context.hideProject(hidden);
  assert.deepEqual(focused, ["Next"]);
  assert.equal(hideStatus.textContent, "team/hide hidden.");
  assert.deepEqual([...context.hiddenRepos], ["team/hide"]);
});

test("hiding the last surviving position focuses the previous card", () => {
  const hidden = card("team/hide", "Last");
  const { context, focused } = focusFixture([
    card("team/hide", "Also removed"), card("team/keep", "Previous"), hidden,
  ]);
  context.hideProject(hidden);
  assert.deepEqual(focused, ["Previous"]);
});

test("hiding the only project focuses the results region", () => {
  const hidden = card("team/hide", "Only");
  const { context, focused } = focusFixture([hidden]);
  context.hideProject(hidden);
  assert.deepEqual(focused, ["results"]);
  assert.match(html, /aria-live="polite"[^>]*id="hide-status"/);
  assert.match(html, /id="results"[^>]*tabindex="-1"/);
});

test("focus can reach a surviving issue beyond the first rendered page", () => {
  const hidden = card("team/hide", "Selected");
  const previous = Array.from({ length: 50 }, (_, i) => card("team/keep", "Earlier " + i));
  const { context, focused } = focusFixture([...previous, hidden, card("team/keep", "Next page")]);
  context.hideProject(hidden);
  assert.deepEqual(focused, ["Next page"]);
  assert.equal(context.shown, 51);
});

test("hiding a card that left the current results still hides the project", () => {
  const stale = card("team/gone", "Stale");
  const { context, focused, hideStatus } = focusFixture([card("team/keep", "Kept")]);
  context.hideProject(stale);
  assert.deepEqual([...context.hiddenRepos], ["team/gone"]);
  assert.deepEqual(focused, ["results"]);
  assert.equal(hideStatus.textContent, "team/gone hidden.");
});

function element(tag) {
  return {
    tag,
    children: [],
    attributes: {},
    append(...kids) { this.children.push(...kids); },
    replaceChildren() { this.children = []; },
    setAttribute(key, value) { this.attributes[key] = value; },
    addEventListener(type, handler) { this[type] = handler; },
    querySelector(selector) {
      assert.equal(selector, "button");
      return this.children[0]?.children[1] ?? null;
    },
    focus() { focused.push(this.id ?? this.attributes["aria-label"]); },
  };
}
let focused = [];

// Runs the real renderHiddenRepos/unhideProject/setHidden with saveHidden and a stub
// applyFilters that redraws the list the way the page does.
function hiddenListFixture(names) {
  focused = [];
  const { saveHidden } = loadHelpers();
  const start = app.indexOf("  function renderHiddenRepos(names)");
  const end = app.indexOf("  function hideProject(issue)", start);
  assert.ok(start !== -1 && end > start, "hidden project list code is present");
  const storage = memoryStorage();
  const hiddenReposList = element("ul");
  const results = Object.assign(element("section"), { id: "results" });
  const context = {
    hiddenReposList,
    hideStatus: { textContent: "" },
    saveHidden,
    siteStorage: () => storage,
    renderStart() {},
    document: { createElement: element, getElementById: (id) => (assert.equal(id, "results"), results) },
    t: (key, { name }) => `${key}:${name}`,
    applyFilters() { context.renderHiddenRepos([...context.hiddenRepos]); },
  };
  vm.runInNewContext(
    `let hiddenRepos = new Set(${JSON.stringify(names)});\n${app.slice(start, end)}\n` +
      "this.renderHiddenRepos = renderHiddenRepos; Object.defineProperty(this, 'hiddenRepos', { get: () => hiddenRepos });",
    context,
  );
  saveHidden(storage, context.hiddenRepos);
  context.renderHiddenRepos(names);
  return { context, storage, list: hiddenReposList };
}

const chipNames = (list) => list.children.map((chip) => chip.children[0].textContent);

test("hidden projects are listed as sorted list items with labelled buttons", () => {
  const { list } = hiddenListFixture(["zed/b", "acme/a"]);
  assert.deepEqual(chipNames(list), ["acme/a", "zed/b"]);
  assert.ok(list.children.every((chip) => chip.tag === "li"));
  const button = list.children[0].children[1];
  assert.equal(button.tag, "button");
  assert.equal(button.type, "button");
  assert.equal(button.attributes["aria-label"], "issue.unhideAria:acme/a");
});

test("the hidden list is a labelled list inside the note", () => {
  assert.match(html, /<ul id="hidden-repos-list" class="hidden-repos-list" role="list" aria-labelledby="hidden-repos-text"><\/ul><\/div>/);
});

test("unhiding one project updates storage, the list, focus and the announcement", () => {
  const { context, storage, list } = hiddenListFixture(["acme/a", "zed/b", "mid/c"]);
  list.children[0].children[1].click();
  assert.deepEqual([...context.hiddenRepos].sort(), ["mid/c", "zed/b"]);
  assert.equal(storage.items["radar-hidden-repos"], '["mid/c","zed/b"]');
  assert.deepEqual(chipNames(list), ["mid/c", "zed/b"]);
  assert.deepEqual(focused, ["issue.unhideAria:mid/c"]);
  assert.equal(context.hideStatus.textContent, "hidden.unhidden:acme/a");
});

test("unhiding the last project clears storage and moves focus to the results", () => {
  const { context, storage, list } = hiddenListFixture(["acme/a"]);
  list.children[0].children[1].click();
  assert.equal(context.hiddenRepos.size, 0);
  assert.equal("radar-hidden-repos" in storage.items, false);
  assert.equal(list.children.length, 0);
  assert.deepEqual(focused, ["results"]);
});

test("re-rendering the hidden list does not duplicate items", () => {
  const { context, list } = hiddenListFixture(["acme/a"]);
  context.renderHiddenRepos(["acme/a"]);
  assert.equal(list.children.length, 1);
});

test("every locale translates the unhide label and announcement", () => {
  const i18n = i18nSource();
  for (const key of ["issue.unhideAria", "hidden.unhidden"]) {
    const values = [...i18n.matchAll(new RegExp(`"${key.replace(".", "\\.")}": "([^"]*)"`, "g"))].map((m) => m[1]);
    assert.equal(values.length, 17, key);
    assert.equal(new Set(values).size, 17, `${key} has an untranslated locale`);
    assert.ok(values.every((v) => v.includes("{name}")), key);
  }
});
