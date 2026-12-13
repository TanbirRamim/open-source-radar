import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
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
  assert.match(app, /const visible = data\.issues\.filter\(\(issue\) => !hiddenRepos\.has\(issue\.repo\)\);/);
});

test("each card has a hide button and the page has a way back", () => {
  assert.match(html, /class="link-button hide-repo" data-i18n="issue.hideProject"/);
  assert.match(html, /<p class="hidden-repos" id="hidden-repos" hidden>/);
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

function hiddenReposFixture(names) {
  const start = app.indexOf("function renderHiddenRepos(names)");
  const end = app.indexOf("function setHidden(next)", start);

  assert.ok(start !== -1, "hidden project renderer is present");
  assert.ok(end > start, "renderer ending is present");

  const block = app.slice(start, end).trim();

  assert.ok(block, "hidden project renderer is present");

  function createElement(tag) {
    return {
      tag,
      children: [],
      attributes: {},

      append(...children) {
        this.children.push(...children);
      },

      replaceChildren() {
        this.children = [];
      },

      setAttribute(key, value) {
        this.attributes[key] = value;
      },

      addEventListener(type, handler) {
        this[type] = handler;
      },

      querySelector() {
        return this.children[0]?.children[1];
      },

      focus() {},
    };
  }

  const hiddenReposList = createElement("span");

  const context = {
    hiddenReposList,
    hiddenRepos: new Set(names),

    document: {
      createElement,
      getElementById: () => createElement("div"),
    },

    t(key, { name }) {
      assert.equal(key, "issue.unhideAria");
      return `Show ${name} again`;
    },

    setHidden(next) {
      context.hiddenRepos = next;
      context.renderHiddenRepos([...next]);
    },
  };

  vm.runInNewContext(block, context);

  return context;
}

test("hidden project names are displayed", () => {
  const context = hiddenReposFixture([
    "facebook/react",
    "microsoft/vscode",
  ]);

  context.renderHiddenRepos([...context.hiddenRepos]);

  const chips = context.hiddenReposList.children;

  assert.equal(chips.length, 2);
  assert.equal(chips[0].children[0].textContent, "facebook/react");
  assert.equal(chips[1].children[0].textContent, "microsoft/vscode");
});

test("unhiding one project preserves other hidden projects", () => {
  const context = hiddenReposFixture([
    "facebook/react",
    "microsoft/vscode",
  ]);

  context.renderHiddenRepos([...context.hiddenRepos]);

  const button =
    context.hiddenReposList.children[0].children[1];

  button.click();

  assert.deepEqual(
    [...context.hiddenRepos],
    ["microsoft/vscode"]
  );

  assert.equal(context.hiddenReposList.children.length, 1);
});

test("each unhide button has an accessible project name", () => {
  const context = hiddenReposFixture(["facebook/react"]);

  context.renderHiddenRepos([...context.hiddenRepos]);

  const button =
    context.hiddenReposList.children[0].children[1];

  assert.equal(
    button.attributes["aria-label"],
    "Show facebook/react again"
  );

  assert.equal(button.textContent, "×");
  assert.equal(button.type, "button");
});

test("rendering hidden projects twice does not duplicate chips", () => {
  const context = hiddenReposFixture(["facebook/react"]);

  context.renderHiddenRepos([...context.hiddenRepos]);
  context.renderHiddenRepos([...context.hiddenRepos]);

  assert.equal(context.hiddenReposList.children.length, 1);
});

test("unhiding the last project clears the hidden list", () => {
  const context = hiddenReposFixture(["facebook/react"]);

  context.renderHiddenRepos([...context.hiddenRepos]);

  context.hiddenReposList.children[0].children[1].click();

  assert.equal(context.hiddenRepos.size, 0);
  assert.equal(context.hiddenReposList.children.length, 0);
});