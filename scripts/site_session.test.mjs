// /session/: the deal (site/assets/session.js), the page around it and the slim data file it loads.
// The data file is written by `radar.py render`, so run that first (CI does).
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const scripts = ["pick.js", "session.js"].map((file) => read("site/assets/" + file));
const html = read("site/session/index.html");
const css = read("site/assets/css/session.css");
// What the page brings along before session.js runs: its own small script and the language chips.
const inlineScript = html.split('<main class="wrap session" id="main">')[1].match(/^\s*<script>([\s\S]*?)<\/script>/)?.[1];
const pageChips = [...html.matchAll(/<label class="chip"><input type="checkbox" name="lang" value="([^"]+)">([^<]+)<\/label>/g)].map(([, value, text]) => [value, text]);

const context = { window: {} };
for (const script of scripts) vm.runInNewContext(script, context);
const { dealIssues, groupSize, listHtml, markdown } = context.RadarSession;
const plain = (value) => JSON.parse(JSON.stringify(value));
const now = Date.parse("2026-12-27T12:00:00Z");

function fixture() {
  const repositories = {};
  const issues = [];
  for (let i = 1; i <= 12; i++) {
    const repo = "owner/project" + i;
    repositories[repo] = { language: i % 2 ? "Python" : "Go", policy: {} };
    issues.push({ repo, number: 1, title: "Issue " + i, level: "beginner", comments: 0, created: "2026-12-26" });
  }
  issues.push({ ...issues[0], number: 2, title: "Another issue in the same project" });
  issues.push({ ...issues[1], number: 3, comments: 10 });
  issues.push({ ...issues[2], number: 4, level: "intermediate" });
  return { repositories, issues };
}

test("deals reproducibly across input order and varies with the seed", () => {
  const data = fixture();
  const options = { count: 8, seed: "alpha", now };
  const first = plain(dealIssues(data, options));
  assert.deepEqual(first, plain(dealIssues({ ...data, issues: [...data.issues].reverse() }, options)));
  assert.notDeepEqual(first, plain(dealIssues(data, { ...options, seed: "beta" })));
  assert.equal(first.length, 8);
  assert.equal(new Set(first.map((issue) => issue.repo)).size, 8);
  assert.ok(first.every((issue) => issue.level === "beginner" && issue.comments < 10));
});

test("never deals an issue of a project that lets nobody in, whether its figures are old or new", () => {
  const data = fixture();
  const names = Object.keys(data.repositories);
  const none = { capped: false, merged_in_window: 0, created_in_window: 5, outside_authors: 0, median_time_to_merge_hours: null };
  data.repositories[names[0]].external_prs = { ...none, rules: 2 };
  data.repositories[names[1]].external_prs = { ...none, rules: 3, outside_openers: 4, typical_merge_hours: null };
  const dealt = plain(dealIssues(data, { count: 60, seed: "x", now })).map((issue) => issue.repo);
  assert.deepEqual([...new Set(dealt)].sort(), names.slice(2).sort());
});

test("filters languages and returns fewer when there are not enough projects", () => {
  const result = plain(dealIssues(fixture(), { languages: ["python"], count: 25, seed: "x", now }));
  assert.equal(result.length, 6);
  assert.ok(result.every((issue) => Number(issue.repo.match(/\d+$/)[0]) % 2 === 1));
  assert.equal(groupSize(2), 5);
  assert.equal(groupSize(100), 60);
  assert.equal(groupSize(null), 25);
});

test("escapes titles and rejects unsafe project names in rendered assignments", () => {
  const issue = { repo: "a/b", number: 12, title: '<script>alert("x")</script>' };
  const html = listHtml([issue, { ...issue, repo: "javascript:alert(1)" }]);
  assert.ok(html.includes("&lt;script&gt;"));
  assert.ok(!html.includes("<script>"));
  assert.ok(!html.includes("javascript:"));
  assert.ok(markdown([issue]).includes("https://github.com/a/b/issues/12"));
  assert.ok(!markdown([issue]).includes("<script>"));
});

test("skips projects that leave outside pull requests unmerged", () => {
  const data = fixture();
  data.repositories["owner/project1"].external_prs = { merged_in_window: 0, created_in_window: 5 };
  const result = plain(dealIssues(data, { count: 60, seed: "s", now }));
  assert.ok(!result.some((issue) => issue.repo === "owner/project1"));
  assert.equal(result.length, 11);
});

// ---- The page: preview tags, the hero, the language chips and the link format ----

function englishMessages() {
  const sandbox = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), sandbox);
  return sandbox.__m.en;
}

test("skips projects where only the team can open pull requests", () => {
  const data = fixture();
  const [closed] = new Set(dealIssues(data, { count: 60, seed: "s", now }).map((issue) => issue.repo));
  data.repositories[closed] = { ...data.repositories[closed], pr_access: "team" };
  for (const seed of ["s", "t", "u"]) {
    const result = plain(dealIssues(data, { count: 60, seed, now }));
    assert.ok(result.length > 0);
    assert.equal(result.some((issue) => issue.repo === closed), false);
  }
});

test("the link previews in a chat, and the page stays out of search", () => {
  const head = html.split("</head>")[0];
  assert.match(head, /<meta name="robots" content="noindex">/);
  // The dealt list is in the query. Safari and Chrome share a page's canonical address from their Share
  // button, and Facebook files a link under its og:url, so a bare address in either would lose the list.
  assert.doesNotMatch(head, /<link rel="canonical"|<meta property="og:url"/);
  for (const tag of [
    '<meta property="og:title" data-i18n-content="session.title" content="Deal issues for a session">',
    '<meta property="og:type" content="website">',
    '<meta property="og:image" content="https://radar.tanbirramim.com/assets/og.png">',
    '<meta property="og:image:width" content="1200">',
    '<meta property="og:image:height" content="630">',
    '<meta name="twitter:card" content="summary_large_image">',
  ]) assert.ok(head.includes(tag), tag);
  assert.match(head, /<meta property="og:description" data-i18n-content="session\.ogDescription"\s+content="[^"]{40,}">/);
});

test("the session HTML matches the English messages", () => {
  const messages = englishMessages();
  const squash = (text) => text.replace(/\s+/g, " ").trim();
  const keys = [];
  for (const [, , key, text] of html.matchAll(/<(\w+)[^>]*data-i18n="(session\.[^"]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
    assert.equal(squash(text), messages[key], key);
    keys.push(key);
  }
  for (const [, key, text] of html.matchAll(/<meta[^>]*data-i18n-content="(session\.[^"]+)"\s+content="([^"]*)"/g)) {
    assert.equal(text, messages[key], key);
    keys.push(key);
  }
  for (const key of ["session.metaTitle", "session.ogDescription", "session.title", "session.lede", "session.languages", "session.loading", "session.below", "session.noList", "session.deal"]) {
    assert.ok(keys.includes(key), key);
  }
  // A shared link deals from the current data, so the page must not promise the same list for good. It
  // does not say how often that data changes either: refreshes come late or fail, and an organiser who
  // plans around a number would be caught out. Copying or printing is what keeps a list.
  const kit = read("docs/session-kit.md").split("\n").find((line) => line.includes("radar.tanbirramim.com/session/"));
  for (const text of [messages["session.lede"], kit]) {
    assert.match(text, /when Radar checks the issues again|until Radar checks the issues again/);
    assert.match(text, /copy or print/i);
    assert.doesNotMatch(text, /\b(once|twice|times|every|daily|hourly|hours?)\b/i);
  }
});

test("the page has the shared hero, a group of checkboxes for the languages, and a note for no JavaScript", () => {
  assert.match(html, /<section class="hero">\s*<h1 data-i18n="session\.title">/);
  // A <select multiple> needs Ctrl or Cmd to pick a second language, and says so nowhere.
  assert.doesNotMatch(html, /<select[^>]*\bmultiple\b/);
  assert.match(html, /<fieldset class="session-languages">\s*<legend><span data-i18n="session\.languages">[^<]+<\/span>/);
  assert.ok(pageChips.length > 20, "the languages are in the page");
  // Without JavaScript nothing can be dealt, so the form stays away and a note above it points to the
  // static lists. The head script sets html.js before the first paint.
  assert.match(css, /\.session-controls\[hidden\], html:not\(\.js\) \.session-controls \{ display: none; \}/);
  const note = html.match(/<noscript>([\s\S]*?)<\/noscript>/);
  assert.ok(note, "noscript note");
  assert.ok(html.indexOf("<noscript>") < html.indexOf('id="session-form"'), "the note comes before the form");
  assert.match(note[1], /class="noscript-note"/);
  assert.match(note[1], /href="\.\.\/beginner\/"/);
});

test("the form and the status line have their room from the first paint", () => {
  // The form is in the page and visible, chips included, so nothing below it moves when the issues arrive.
  assert.match(html, /<form id="session-form" class="session-controls" autocomplete="off">/);
  assert.match(html, /<div class="chips" id="session-languages">\s*<label class="chip">/);
  assert.match(css, /#session-status \{ min-height: 1\.6em;/);
  // "Loading issues…" sits outside the flow, so the legend's line is the same height without it.
  assert.match(css, /\.session-load \{ position: absolute;/);
  // A dealt link also holds a screen for its list. Only a script in the page can know that before the paint.
  assert.match(css, /\.is-dealt #session-status \{[^}]*min-height: 100svh;/);
  assert.ok(html.indexOf(inlineScript) < html.indexOf('<section class="hero">'), "the script runs before anything is drawn under it");
});

// A small DOM stand-in: enough for the page half of session.js (ids, chips, events, history, fetch).
function element(tag = "div") {
  const listeners = {};
  const classes = new Set();
  return {
    tag, children: [], className: "", title: "", hidden: false, disabled: false, checked: false, value: "", textContent: "", innerHTML: "",
    dataset: {},
    classList: {
      add: (name) => classes.add(name), contains: (name) => classes.has(name),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      toggle: (name, on) => { if (on) classes.add(name); else classes.delete(name); },
    },
    style: {}, top: 0, bottom: 0,
    getBoundingClientRect() { return this.hidden ? { top: 0, bottom: 0 } : { top: this.top, bottom: this.bottom }; },
    scrolls: [],
    scrollIntoView(options) { this.scrolls.push(options); },
    focused: [],
    focus(options) { this.focused.push(options ?? null); },
    append(...nodes) {
      for (const node of nodes) if (typeof node === "object") node.parentElement = this;
      this.children.push(...nodes);
    },
    querySelectorAll(selector) {
      const found = [];
      const walk = (node) => {
        for (const child of node.children ?? []) {
          if (child.tag === selector) found.push(child);
          walk(child);
        }
      };
      walk(this);
      return found;
    },
    addEventListener(type, listener) { listeners[type] = listener; },
    fire(type) { return listeners[type]?.({ preventDefault() {} }); },
    reportValidity: () => true,
    select() {},
  };
}

// Opens the page at ?search with `data` as the file the server returns (null: the request fails).
// `during` runs while the file is still on its way: what the visitor does on a slow network. Texts are
// their keys unless `english` is set.
async function openPage(search, data, { during = () => {}, arrival = "navigate", english = false } = {}) {
  const nodes = {};
  const byId = (id) => (nodes[id] ??= element());
  // The states the HTML starts in.
  byId("session-deal").disabled = true;
  byId("session-results").hidden = true;
  byId("session-results").top = 1153; // where the list starts on a phone, 812px tall
  byId("session-below").hidden = true;
  byId("session-count").value = "25";
  for (const [value, text] of pageChips) {
    const label = element("label");
    label.className = "chip";
    label.append(Object.assign(element("input"), { type: "checkbox", name: "lang", value }), text);
    byId("session-languages").append(label);
  }
  const location = { search };
  const pushed = [];
  const fetched = [];
  const onWindow = {};
  const window = {
    addEventListener: (type, listener) => { onWindow[type] = listener; },
    removeEventListener: (type, listener) => { if (onWindow[type] === listener) delete onWindow[type]; },
    print() {}, scrollY: 0, innerHeight: 812,
    performance: { getEntriesByType: (type) => (type === "navigation" ? [{ type: arrival }] : []) },
  };
  let answer;
  const sandbox = {
    window,
    document: { getElementById: byId, createElement: element },
    location,
    history: { pushState(_state, _title, url) { pushed.push(url); location.search = url; } },
    fetch(...request) {
      fetched.push(request);
      return new Promise((resolve) => { answer = () => resolve({ ok: data !== null, json: async () => data }); });
    },
    URLSearchParams,
  };
  if (english) {
    const messages = englishMessages();
    sandbox.RadarI18n = { t: (key, values) => messages[key].replace(/\{(\w+)\}/g, (_, name) => values[name]) };
  }
  for (const script of [inlineScript, ...scripts]) vm.runInNewContext(script, sandbox);
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  const boxes = () => nodes["session-languages"].querySelectorAll("input");
  const page = {
    nodes, pushed, fetched, boxes, window,
    box: (name) => boxes().find((box) => box.value === name),
    ticked: () => plain(boxes().filter((box) => box.checked).map((box) => box.value)),
    dealt: () => (nodes["session-list"].innerHTML.match(/<li>/g) || []).length,
    act: (type) => onWindow[type]?.({ type }),
    goTo(url) { location.search = url; onWindow.popstate(); },
  };
  await settle();
  during(page);
  answer();
  await settle();
  return page;
}

test("the page loads the slim file and switches off the languages with no issues", async () => {
  const data = fixture();
  // A language the page has no chip for yet (added to the config after this page was written).
  data.repositories["owner/project12"].language = "<b>Crystal</b>";
  let waiting;
  const page = await openPage("", data, {
    during({ nodes, boxes }) {
      waiting = { deal: nodes["session-deal"].disabled, loading: nodes["session-load"].hidden, off: boxes().filter((box) => box.disabled).length };
    },
  });
  // no-cache: a phone that was here before asks again, so a whole room deals from the same issues.
  assert.deepEqual(plain(page.fetched), [["../data/session.json", { cache: "no-cache" }]]);
  assert.deepEqual(waiting, { deal: true, loading: false, off: 0 }, "the chips can be used while the issues load, Deal can't");
  assert.deepEqual(plain(page.boxes().filter((box) => !box.disabled).map((box) => box.value)), ["Go", "Python", "<b>Crystal</b>"]);
  // Every chip the page came with is still there, in place, so none of the others moved.
  assert.deepEqual(plain(page.boxes().map((box) => box.value)), [...pageChips.map(([value]) => value), "<b>Crystal</b>"]);
  const zig = page.box("Zig");
  assert.deepEqual([zig.disabled, zig.parentElement.className, zig.parentElement.title], [true, "chip is-off", "session.off"]);
  assert.equal(page.box("Go").parentElement.className, "chip");
  // It looks switched off as well, also where the system sets the colours.
  assert.match(css, /\.chip\.is-off \{[^}]*color: var\(--ink-3\);/);
  assert.match(css, /@media \(forced-colors: active\) \{ [^{]*\.chip\.is-off \{[^}]*color: GrayText;/);
  // A new chip is a label around a real checkbox, with the name added as text: nothing from the data is parsed as HTML.
  const added = page.nodes["session-languages"].children.at(-1);
  assert.deepEqual(plain([added.tag, added.className, added.children[0].type, added.children[0].name, added.children[1]]), ["label", "chip", "checkbox", "lang", "<b>Crystal</b>"]);
  assert.equal(added.innerHTML, "");
  assert.equal(page.nodes["session-deal"].disabled, false);
  assert.equal(page.nodes["session-load"].hidden, true);
  assert.equal(page.nodes["session-results"].hidden, true);
  assert.equal(page.nodes["session-status"].textContent, "");
  assert.equal(page.nodes["session-note"].textContent, "");
});

test("a share link made with the old picker still ticks its languages and deals the same list", async () => {
  const data = fixture();
  const page = await openPage("?lang=python,go&n=7&seed=demo", data);
  assert.deepEqual(page.ticked(), ["Go", "Python"]);
  assert.equal(page.nodes["session-count"].value, 7);
  assert.equal(page.nodes["session-results"].hidden, false);
  assert.equal(page.nodes["session-list"].innerHTML, listHtml(dealIssues(data, { languages: ["python", "go"], count: 7, seed: "demo" })));
  assert.equal(page.dealt(), 7);

  const onlyGo = await openPage("?lang=go&n=5&seed=demo", data);
  assert.deepEqual(onlyGo.ticked(), ["Go"]);
  assert.equal(onlyGo.nodes["session-list"].innerHTML, listHtml(dealIssues(data, { languages: ["go"], count: 5, seed: "demo" })));
  assert.ok(!onlyGo.nodes["session-list"].innerHTML.includes("owner/project1#"), "no Python project in a Go deal");
});

test("a dealt link opens on its list, and Back and Forward leave the page where it is", async () => {
  // The chips put the list more than a screen down on a phone. Someone who opens a shared link and sees
  // only the form might press Deal and get a different list from the rest of the group.
  const shared = await openPage("?lang=go&n=5&seed=demo", fixture());
  const heading = shared.nodes["session-results-title"];
  assert.deepEqual(plain(shared.nodes["session-status"].scrolls), [{ block: "start" }]);
  assert.equal(shared.nodes["session-status"].textContent, "session.ready");
  // Keyboard focus goes to the list's heading, so Tab does not start again above the chips. The scroll
  // already put the page where it should be, so the focus must not scroll it a second time.
  assert.equal(heading.tabIndex, -1);
  assert.deepEqual(plain(heading.focused), [{ preventScroll: true }]);
  // A heading is not a control, so it takes the focus without a ring.
  assert.match(css, /\.session h2:focus \{ outline: none; \}/);
  shared.goTo("");
  shared.goTo("?lang=go&n=5&seed=demo");
  assert.equal(shared.nodes["session-status"].scrolls.length, 1);
  assert.equal(heading.focused.length, 1);
  // The list went into the same history entry, so one Back leaves the page.
  assert.deepEqual(shared.pushed, []);

  // A page with no list to show stays at the top, where the form is: opened blank, a link that deals
  // nothing, or a failed load.
  const busy = fixture();
  for (const issue of busy.issues) issue.comments = 10;
  const blank = await openPage("", fixture());
  const empty = await openPage("?n=5&seed=demo", busy);
  assert.equal(empty.nodes["session-note"].textContent, "session.fewer", "said at the top, where the page is");
  assert.equal(empty.nodes["session-status"].textContent, "");
  // After Deal the visitor is at the button, so there the same message stays under it.
  empty.nodes["session-form"].fire("submit");
  assert.deepEqual([empty.nodes["session-note"].textContent, empty.nodes["session-status"].textContent], ["", "session.fewer"]);
  empty.nodes["session-status"].scrolls.pop();
  assert.equal(empty.nodes["session-results"].hidden, true, "no heading and no buttons over an empty list");
  const gone = await openPage("?lang=zig&n=5&seed=demo", fixture());
  const failed = await openPage("?lang=go&n=5&seed=demo", null);
  for (const page of [blank, empty, gone, failed]) {
    for (const node of Object.values(page.nodes)) {
      assert.deepEqual(node.scrolls, []);
      assert.deepEqual(node.focused, []);
    }
  }
});

test("once the visitor has done something, a late list appears without moving the page or the focus", async () => {
  const untouched = (page, why) => {
    assert.equal(page.dealt(), 5, why + ": the list is there");
    assert.equal(page.nodes["session-results"].hidden, false, why);
    assert.deepEqual(page.nodes["session-status"].scrolls, [], why);
    assert.deepEqual(page.nodes["session-results-title"]?.focused ?? [], [], why);
  };
  // A key, a tap or a click (the menu, a chip), the wheel, a scroll that may be back at the top by now,
  // and focus moved by anything else. The page's own script listens, so it counts before session.js runs too.
  for (const type of ["keydown", "pointerdown", "click", "wheel", "scroll", "focusin"]) {
    untouched(await openPage("?lang=go&n=5&seed=demo", fixture(), { during: (page) => page.act(type) }), type);
  }
  untouched(await openPage("?lang=go&n=5&seed=demo", fixture(), { during: (page) => { page.window.scrollY = 300; } }), "already scrolled");
  // On Back and on a reload the browser restores the position itself.
  for (const arrival of ["back_forward", "reload"]) {
    untouched(await openPage("?lang=go&n=5&seed=demo", fixture(), { arrival }), arrival);
  }
});

test("when the page stays where it is, a link at the top says that the list is below", async () => {
  const search = "?lang=go&n=5&seed=demo";
  const open = (top, options) => openPage(search, fixture(), {
    ...options, during: (page) => { page.nodes["session-results"].top = top; page.act("pointerdown"); },
  });
  const tapped = await open(1153);
  const { "session-below": below, "session-results": results, "session-status": status, "session-results-title": title } = tapped.nodes;
  const moved = () => [status.scrolls.length, title?.focused.length ?? 0, below.focused.length];
  assert.equal(below.hidden, false);
  assert.deepEqual(moved(), [0, 0, 0], "it moves neither the page nor the focus");
  // A few rows of chips further down it is still there, and it goes when the list's heading comes up.
  results.top = 800;
  tapped.act("scroll");
  assert.equal(below.hidden, false);
  results.top = 771;
  tapped.act("scroll");
  assert.equal(below.hidden, true);
  results.top = 1153;
  tapped.act("scroll");
  assert.equal(below.hidden, true, "the list has been seen, so the link doesn't come back");

  // It goes to the list the way an untouched page does, without an entry in the history.
  const followed = await open(1153);
  followed.nodes["session-below"].fire("click");
  assert.deepEqual(plain(followed.nodes["session-status"].scrolls), [{ block: "start" }]);
  assert.deepEqual(plain(followed.nodes["session-results-title"].focused), [{ preventScroll: true }]);
  assert.equal(followed.nodes["session-below"].hidden, true);
  assert.deepEqual(followed.pushed, []);
  // The list stops below the header by the page's own scroll-padding (site_steady_scroll.test.mjs).
  assert.equal(followed.nodes["session-status"].style.scrollMarginTop, undefined);

  // A new deal is shown where the button is, so the link about the old one goes for good.
  const again = await open(1153);
  again.nodes["session-form"].fire("submit");
  again.act("scroll");
  assert.equal(again.nodes["session-below"].hidden, true);

  // Also after a reload at the top of the page. Not when the page went to the list, when the list is on
  // the screen or already behind the visitor, and not without a list.
  assert.equal((await openPage(search, fixture(), { arrival: "reload" })).nodes["session-below"].hidden, false);
  const without = [await openPage(search, fixture()), await open(700), await open(-300), await openPage("", fixture()),
    await openPage("?lang=go&n=5", fixture()), await openPage("?lang=zig&n=5&seed=demo", fixture()), await openPage(search, null)];
  for (const page of without) assert.equal(page.nodes["session-below"].hidden, true);

  // It takes no room of its own, so showing it moves nothing.
  assert.match(html, /<a class="session-below" id="session-below" href="#session-results-title" data-i18n="session\.below" hidden>/);
  const rule = css.match(/\.session-below \{([^}]*)\}/)[1];
  assert.match(rule, /position: sticky;/);
  const [height, above, under] = rule.match(/\n  height: ([\d.]+)rem;\n  margin-block: (-[\d.]+)rem (-[\d.]+)rem;/).slice(1).map(Number);
  assert.equal(height + above + under, 0);
  assert.match(css, /\.session-below\[hidden\] \{ display: none; \}/);
});

test("a link that lost its seed says that it has no list", async () => {
  // The text is in the page, over the form, and a class on <main> shows it.
  const text = html.match(/<p class="session-note session-no-list" data-i18n="session\.noList">([^<]+)<\/p>/);
  assert.equal(text[1], "There is no list in this link. Ask for the full link, or make a new list with the form below.");
  assert.ok(text.index < html.indexOf('id="session-form"'));
  assert.match(css, /\.session:not\(\.is-cut\) \.session-no-list \{ display: none; \}/);
  const says = (page) => page.nodes.main.classList.contains("is-cut");

  // Cut off in a chat, cut off inside the last part, and with each & turned into &amp; on the way.
  for (const search of ["?lang=go%2Cpython&n=6", "?lang=go%2Cpython&n=6&seed=", "?lang=go%2Cpython&amp;n=6&amp;seed=demo", "?n=6"]) {
    let waiting;
    const page = await openPage(search, fixture(), { during: (loading) => { waiting = says(loading); } });
    assert.equal(waiting, true, "said from the first paint, so the form doesn't move for it later");
    assert.equal(says(page), true, search);
    assert.deepEqual(page.ticked(), search === "?n=6" ? [] : ["Go", "Python"]);
    assert.equal(page.dealt(), 0);
    page.nodes["session-form"].fire("submit");
    assert.equal(says(page), false, "the new list has its own link");
    page.goTo(search);
    assert.equal(says(page), true, "Back to the link");
  }
  // A page opened without a link, or with a whole one, and a page that lost its form, don't say it.
  for (const [search, data] of [["", fixture()], ["?utm_source=chat", fixture()], ["?lang=go&n=5&seed=demo", fixture()], ["?lang=go&n=5", null]]) {
    assert.equal(says(await openPage(search, data)), false, search);
  }
});

test("what someone ticks and types while the issues load stays as they left it", async () => {
  const page = await openPage("?lang=go&n=5&seed=demo", fixture(), {
    during({ box, nodes, act }) {
      act("pointerdown");
      box("Python").checked = true;
      nodes["session-count"].value = "30";
    },
  });
  assert.deepEqual(page.ticked(), ["Go", "Python"]);
  assert.equal(page.nodes["session-count"].value, "30");
  // The list is still the one in the link: five Go issues.
  const shared = await openPage("?lang=go&n=5&seed=demo", fixture());
  assert.equal(page.nodes["session-list"].innerHTML, shared.nodes["session-list"].innerHTML);

  // A chip that turns out to have nothing is unticked, and the page says which one it was.
  const zig = await openPage("", fixture(), { during: ({ box }) => { box("Zig").checked = true; } });
  assert.deepEqual(zig.ticked(), []);
  assert.equal(zig.nodes["session-status"].textContent, "session.none");
});

test("a dealt link holds its room only while the list is on its way", async () => {
  const held = [];
  const during = ({ nodes }) => held.push(nodes.main.classList.contains("is-dealt"));
  const pages = [
    await openPage("?lang=go&n=5&seed=demo", fixture(), { during }),
    await openPage("?lang=go&n=5&seed=demo", null, { during }),
    await openPage("?lang=go&n=5", fixture(), { during }),
    await openPage("?lang=go&seed=", fixture(), { during }),
    await openPage("", fixture(), { during }),
  ];
  assert.deepEqual(held, [true, true, false, false, false]);
  for (const page of pages) assert.equal(page.nodes.main.classList.contains("is-dealt"), false);
});

test("a language with no issues is named, and the list comes from the other languages in the link", async () => {
  const says = async (search, options) => {
    const page = await openPage(search, fixture(), { english: true, ...options });
    return { page, status: page.nodes["session-status"].textContent, note: page.nodes["session-note"].textContent };
  };
  const onlyGo = await openPage("?lang=go&n=5&seed=demo", fixture());

  // Zig is a language Radar knows with nothing in this data; cobol is not on the list at all.
  const zig = await says("?lang=zig%2Cgo&n=5&seed=demo");
  assert.equal(zig.status, "Dealt 5 issues, one per project. No open beginner issues in Zig right now.");
  assert.equal(zig.note, "");
  assert.equal(zig.page.nodes["session-list"].innerHTML, onlyGo.nodes["session-list"].innerHTML);
  assert.deepEqual(zig.page.ticked(), ["Go"]);
  const two = await says("?lang=cobol,ZIG,go&n=5&seed=demo");
  assert.equal(two.status, "Dealt 5 issues, one per project. No open beginner issues in cobol or Zig right now.");

  // None left: nothing is dealt, least of all every language, and the page asks for a choice above the chips.
  for (const [search, names] of [["?lang=zig&n=5&seed=demo", "Zig"], ["?lang=cobol&n=5&seed=demo", "cobol"], ["?lang=zig", "Zig"]]) {
    const gone = await says(search);
    assert.equal(gone.note, `No open beginner issues in ${names} right now. Pick another language and press Deal.`);
    assert.equal(gone.status, "");
    assert.equal(gone.page.dealt(), 0);
    assert.equal(gone.page.nodes["session-results"].hidden, true);
    assert.deepEqual(gone.page.ticked(), []);
    // The next deal is the visitor's own choice, and the message goes.
    gone.page.box("Python").checked = true;
    gone.page.nodes["session-form"].fire("submit");
    assert.equal(gone.page.nodes["session-note"].textContent, "");
    assert.equal(gone.page.nodes["session-results"].hidden, false);
  }
  assert.ok(html.indexOf('id="session-note" role="status"') < html.indexOf('id="session-form"'));

  // A link that names no language still means every language.
  for (const search of ["?n=12&seed=demo", "?lang=&n=12&seed=demo"]) {
    const all = await says(search);
    assert.equal(all.status, "Dealt 12 issues, one per project.");
    assert.equal(all.page.dealt(), 12);
  }

  // Typed by hand, the plus signs of c++ arrive as spaces. It must not turn into C.
  const plus = fixture();
  plus.repositories["owner/project1"].language = "C++";
  plus.repositories["owner/project2"].language = "C";
  for (const search of ["?lang=c++&n=5&seed=demo", "?lang=c%2B%2B&n=5&seed=demo"]) {
    const page = await openPage(search, plus);
    assert.deepEqual(page.ticked(), ["C++"]);
    assert.equal(page.dealt(), 1);
  }
  assert.equal((await says("?lang=c++&n=5&seed=demo")).note, "No open beginner issues in C++ right now. Pick another language and press Deal.");

  // The address is anyone's text: a long name is cut, a long list is counted, and it only ever becomes text.
  const long = await says("?lang=" + "x".repeat(500) + "&n=5&seed=demo");
  assert.match(long.note, /^No open beginner issues in x{30} right now\./);
  const many = await says("?lang=m,n,o,p,q,s,t,go&n=5&seed=demo");
  assert.match(many.status, / No open beginner issues in m, n, o, p or 3 more right now\.$/);
  const markup = await says("?lang=%3Cimg%20src%3Dx%3E&n=5&seed=demo");
  assert.equal(markup.page.nodes["session-note"].innerHTML, "");
  assert.match(markup.note, /in <img src=x> right now/);
});

test("Deal writes the ticked languages into the link in the same format, and Back ticks them again", async () => {
  const page = await openPage("", fixture());
  const [go, python] = [page.box("Go"), page.box("Python")];
  page.nodes["session-count"].value = "7";
  python.checked = true;
  page.nodes["session-form"].fire("submit");
  assert.match(page.pushed[0], /^\?lang=python&n=7&seed=[0-9a-z]+$/);
  go.checked = true;
  page.nodes["session-form"].fire("submit");
  assert.match(page.pushed[1], /^\?lang=go%2Cpython&n=7&seed=[0-9a-z]+$/);
  // No box ticked means every language, and the link leaves lang out.
  go.checked = false;
  python.checked = false;
  page.nodes["session-form"].fire("submit");
  assert.match(page.pushed[2], /^\?n=7&seed=[0-9a-z]+$/);
  assert.equal(page.nodes["session-status"].textContent, "session.ready");
  // Each Deal brings its result into view, and no further: with the button at the bottom of the screen the
  // list would start below it. The scroll margin is the room for the heading and the first rows.
  assert.deepEqual(plain(page.nodes["session-status"].scrolls), Array(3).fill({ block: "nearest" }));
  assert.match(css, /#session-status \{[^}]*scroll-margin-bottom: 12rem;/);

  page.goTo(page.pushed[0]);
  assert.deepEqual(page.ticked(), ["Python"]);
  page.goTo("");
  assert.deepEqual(page.ticked(), []);
  assert.equal(page.nodes["session-results"].hidden, true);
});

test("when the issues do not load, or are not what they should be, the page says so and puts the form away", async () => {
  const noLanguages = { generated_at: "2026-12-27T12:00:00Z", repositories: {}, issues: [] };
  for (const data of [null, {}, [], noLanguages, { ...fixture(), repositories: undefined }, { ...fixture(), issues: { a: 1 } }]) {
    const page = await openPage("?lang=go&n=5&seed=demo", data);
    assert.equal(page.nodes["session-form"].hidden, true);
    assert.equal(page.nodes["session-results"].hidden, true);
    assert.equal(page.nodes["session-status"].textContent, "session.loadFailed");
    assert.equal(page.nodes["session-note"].textContent, "");
  }
});

test("print shows the list and nothing else of the page", () => {
  const hidden = css.split("@media print {")[1].split("{ display: none !important; }")[0];
  for (const part of [".session-controls", ".session-below", ".session-note", ".session-actions", "#session-status"]) {
    assert.ok(hidden.split(",").map((name) => name.trim()).includes(part), part);
  }
});

// ---- The slim data file (session_payload in scripts/radar.py) ----

// The test below only sees a missing field once some project in the data has it. This one reads the code.
test("the slim file keeps every field pick.js judges a project's merging by", () => {
  const body = (name) => read("site/assets/pick.js").match(new RegExp(`\\n  function ${name}\\([^]*?\\n  }\\n`))[0];
  const radar = read("scripts/radar.py");
  const quoted = (pattern) => [...radar.match(pattern)[1].matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  const stats = quoted(/SESSION_REPO_PARTS = \{\s*"external_prs": \(([^)]*)\)/);
  const judges = ["measured", "countsPeople", "mayCallRarelyMerged", "heldBackFromPicks", "mergeHealth"];
  const used = new Set(judges.flatMap((name) => [...body(name).matchAll(/\bstats\.([a-z_]+)/g)].map((match) => match[1])));
  assert.ok(used.size >= 5, [...used].join());
  assert.deepEqual([...used].filter((field) => !stats.includes(field)), []);
  const own = [...body("teamFirst").matchAll(/\brepo\??\.([a-z_]+)/g)].map((match) => match[1]);
  assert.ok(own.length);
  assert.deepEqual(own.filter((field) => !quoted(/SESSION_REPO_FIELDS = \(([^)]*)\)/).includes(field)), []);
});

// The figures the next refresh writes (rules 3), from ten real projects with made-up names, so this
// doesn't wait for data that has them.
test("a project's merging looks the same from the slim file when the figures count people", () => {
  const radar = read("scripts/radar.py").match(/SESSION_REPO_PARTS = \{\s*"external_prs": \(([^)]*)\)/)[1];
  const fields = [...radar.matchAll(/"([a-z_]+)"/g)].map((match) => match[1]);
  const kinds = new Set();
  const cases = JSON.parse(read("scripts/merge_times_test_cases.json")).map(({ hours, before }) => ({ typical_merge_hours: hours, median_time_to_merge_hours: before, merged_in_window: 30, created_in_window: 60, outside_openers: 40, outside_authors: 20 }));
  for (const stats of [...cases, { ...cases[0], merged_in_window: 0, outside_authors: 0 }, { ...cases[0], merged_in_window: 0, outside_authors: 0, outside_openers: 2 }, { ...cases[2], merged_in_window: 3, outside_authors: 2 }, { ...cases[2], merged_in_window: 3, outside_authors: 3 }, { ...cases[2], lands_elsewhere: true }]) {
    const slim = Object.fromEntries(Object.entries(stats).filter(([field]) => fields.includes(field)));
    const full = plain(context.RadarPick.mergeHealth({ external_prs: stats }));
    assert.deepEqual(plain(context.RadarPick.mergeHealth({ external_prs: slim })), full, JSON.stringify(stats));
    assert.equal(context.RadarPick.heldBackFromPicks({ external_prs: slim }), context.RadarPick.heldBackFromPicks({ external_prs: stats }), JSON.stringify(stats));
    kinds.add(full?.kind ?? "nothing");
  }
  assert.deepEqual([...kinds].sort(), ["merges", "nothing", "stalls"]);
});

test("the slim file deals exactly what the full issue list would", () => {
  for (const file of ["site/data/issues.json", "site/data/session.json"]) {
    assert.ok(existsSync(new URL("../" + file, import.meta.url)), file + " is missing: run `python scripts/radar.py render` first");
  }
  const full = JSON.parse(read("site/data/issues.json"));
  const slim = JSON.parse(read("site/data/session.json"));
  const name = (issue) => issue.repo + "#" + issue.number;
  const beginner = full.issues.filter((issue) => issue.level === "beginner");
  assert.ok(beginner.length > 0, "the data has beginner issues");
  assert.equal(slim.generated_at, full.generated_at);
  assert.deepEqual(slim.issues.map(name), beginner.map(name));
  assert.deepEqual(Object.keys(slim.repositories).sort(), [...new Set(beginner.map((issue) => issue.repo))].sort());

  // Every issue scores the same from the slim records as from the full ones, so a field that
  // pick.js starts reading can't go missing from the slim file without this failing.
  const { score, mergeHealth, heldBackFromPicks } = context.RadarPick;
  const now = Date.parse(full.generated_at);
  beginner.forEach((issue, index) => {
    const repo = full.repositories[issue.repo];
    const slimIssue = slim.issues[index];
    const slimRepo = slim.repositories[issue.repo];
    assert.equal(score(slimIssue, slimRepo, now), score(issue, repo, now), name(issue));
    assert.deepEqual(plain(mergeHealth(slimRepo)), plain(mergeHealth(repo)), issue.repo);
    assert.equal(heldBackFromPicks(slimRepo), heldBackFromPicks(repo), issue.repo);
    assert.equal(slimRepo.language, repo.language, issue.repo);
    assert.equal(slimIssue.title, issue.title, name(issue));
    assert.equal(slimIssue.comments, issue.comments, name(issue));
  });
  for (const languages of [[], ["python"], ["go", "rust"], ["c#", "c++"]]) {
    for (const seed of ["demo", "1a2b3c", "z"]) {
      const options = { languages, count: 60, seed };
      assert.deepEqual(dealIssues(slim, options).map(name), dealIssues(full, options).map(name), JSON.stringify(options));
    }
  }

  // And it stays slim: nothing but the fields the deal reads. A small partial run may not have all of them
  // (labels are kept only when they mark documentation work), so this checks for extras, not for an exact set.
  const extras = (records, allowed) => [...new Set(records.flatMap((record) => Object.keys(record)))].filter((key) => !allowed.includes(key));
  assert.deepEqual(extras(slim.issues, ["closed_pr", "comments", "created", "labels", "level", "maintainer_replied", "number", "repo", "title"]), []);
  assert.deepEqual(extras(Object.values(slim.repositories), ["contributing", "external_prs", "language", "policy", "pr_access"]), []);
  assert.deepEqual(extras([slim], ["generated_at", "issues", "repositories"]), []);
});

test("a failed load leaves what is below the form where it was", async () => {
  // Where the form starts, where the line under it ends, and how much of that the message has to hold.
  for (const [top, bottom, height] of [[364, 757, 393], [428, 1129, 384], [-200, 500, 700]]) {
    const page = await openPage("", null, {
      during({ nodes }) {
        Object.assign(nodes["session-form"], { top, bottom: bottom - 60 });
        Object.assign(nodes["session-status"], { top: bottom - 26, bottom });
      },
    });
    assert.equal(page.nodes["session-status"].style.minHeight, height + "px", "on a screen 812px high");
  }
});

test("a short list of a dealt link keeps what follows off the screen until the next deal", async () => {
  const landed = (page) => page.nodes.main.classList.contains("is-landed");
  const page = await openPage("?n=5&seed=demo", fixture());
  assert.equal(landed(page), true);
  page.nodes["session-count"].value = "5";
  page.nodes["session-form"].fire("submit");
  assert.equal(landed(page), false, "a deal from the form has no gap under it");
  assert.equal(landed(await openPage("", fixture())), false, "no list, no gap");
  assert.match(css, /\n\.is-landed #session-results \{[^}]*min-height: calc\(100svh - 10rem\);/);
  assert.match(css.split("@media print")[1], /\.is-landed #session-results \{ min-height: 0; \}/, "no empty page on paper");
});
