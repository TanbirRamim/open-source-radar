// The /adopt/ page script: the language filter and ?language= (site/assets/adopt.js).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const script = read("../site/assets/adopt.js");
const radar = read("./radar.py");

function api() {
  const window = {};
  vm.runInNewContext(script, { window, URLSearchParams });
  return window.RadarAdopt;
}

// The parts of the page the script touches: the filter form, its select, the language sections and the note.
function page(search, { languages = ["C", "C#", "C++", "Python", "Rust"], hash = "", filter = true, picked = "" } = {}) {
  const element = (extra) => ({
    hidden: false,
    listeners: {},
    addEventListener(type, listener) {
      this.listeners[type] = listener;
    },
    ...extra,
  });
  const form = element();
  const select = element({ value: picked });
  const note = element({ hidden: true, textContent: "" });
  const sections = languages.map((language) => element({ dataset: { language } }));
  const urls = [];
  // A browser takes "#" and what follows for the fragment, and an empty one is only visible in href.
  const url = new URL(`/adopt/${search}${hash}`, "https://radar.example");
  const location = { href: url.href, search: url.search, pathname: url.pathname, hash: url.hash };
  const document = {
    querySelector: (css) => (filter && css === ".board-controls" ? form : null),
    getElementById: (id) => (filter ? { "adopt-language": select, "adopt-none": note }[id] ?? null : null),
    querySelectorAll: (css) => (css === ".adopt-lang[data-language]" ? sections : []),
  };
  const history = {
    replaceState(_state, _title, url) {
      urls.push(url);
      const [path, query = ""] = url.split("#")[0].split("?");
      location.pathname = path;
      location.search = query ? `?${query}` : "";
    },
  };
  vm.runInNewContext(script, { window: {}, document, location, history, URLSearchParams });
  const shown = () => sections.filter((section) => !section.hidden).map((section) => section.dataset.language);
  const choose = (language) => {
    select.value = language;
    select.listeners.change();
  };
  return { form, select, note, sections, urls, shown, choose };
}

test("?language= matches a section's language ignoring case, else all languages", () => {
  const { pickLanguage } = api();
  const languages = ["Python", "C++", "Go"];
  assert.equal(pickLanguage(languages, "python"), "Python");
  assert.equal(pickLanguage(languages, " C++ "), "C++");
  assert.equal(pickLanguage(languages, "Cobol"), "");
  assert.equal(pickLanguage(languages, null), "");
});

test("a plus at the end of ?language= is a plus, elsewhere a space", () => {
  const { languageParam } = api();
  const from = (query) => languageParam(`https://radar.example/adopt/${query}`);
  assert.equal(from("?language=C++"), "C++");
  assert.equal(from("?language=C%2B%2B"), "C++");
  assert.equal(from("?utm=x&language=C++&page=2"), "C++");
  assert.equal(from("?language=C++#maintainers"), "C++");
  assert.equal(from("?language=Jupyter+Notebook"), "Jupyter Notebook");
  assert.equal(from("?language=Jupyter%20Notebook"), "Jupyter Notebook");
  assert.equal(from("?mylanguage=C++"), "");
  assert.equal(from("?language="), "");
  assert.equal(from(""), "");
  assert.equal(from("#language=Rust"), "");
  assert.equal(languageParam(undefined), "");
  // A long run of pluses in the middle used to take a regular expression minutes.
  const started = performance.now();
  from(`?language=${"+".repeat(100_000)}x`);
  assert.ok(performance.now() - started < 1_000);
});

test("a # at the very end of ?language= belongs to the name", () => {
  const { languageParam } = api();
  const from = (query) => languageParam(`https://radar.example/adopt/${query}`);
  assert.equal(from("?language=C#"), "C#");
  assert.equal(from("?language=C%23"), "C#");
  assert.equal(from("?utm=x&language=F#"), "F#");
  assert.equal(from("?language=C#maintainers"), "C", "a real fragment");
  assert.equal(from("?language=C&utm=x#"), "C", "the # is not next to the language");
  assert.equal(from("?language=#"), "#");
  assert.equal(from("#"), "");
});

test("a link to one language shows that language only", () => {
  const view = page("?language=rust");
  assert.equal(view.select.value, "Rust");
  assert.deepEqual(view.shown(), ["Rust"]);
  assert.equal(view.note.hidden, true);
  assert.deepEqual(view.urls, [], "opening a link does not rewrite it");
});

test("a language picked before the script is in is kept, also over the one in the address", () => {
  for (const [search, url] of [["", "/adopt/?language=Rust"], ["?language=python", "/adopt/?language=Rust"], ["?language=Cobol&utm=x", "/adopt/?language=Rust&utm=x"]]) {
    const view = page(search, { picked: "Rust" });
    assert.equal(view.select.value, "Rust", search);
    assert.deepEqual(view.shown(), ["Rust"], search);
    assert.deepEqual(view.urls, [url], "the address says what the list shows");
    assert.equal(view.note.hidden, true, "nobody asks for Cobol any more");
  }
  // After a reload the browser puts the same language back into the field. That is not a new choice.
  assert.deepEqual(page("?language=rust", { picked: "Rust" }).urls, []);
});

test("a hand-typed ?language=C++ or ?language=C# opens that language, not C", () => {
  assert.deepEqual(page("?language=C++").shown(), ["C++"]);
  assert.deepEqual(page("?language=C%2B%2B").shown(), ["C++"]);
  assert.deepEqual(page("?language=C#").shown(), ["C#"]);
  assert.deepEqual(page("?language=C%23").shown(), ["C#"]);
  assert.deepEqual(page("?language=c").shown(), ["C"]);
  const view = page("?language=C#", { languages: ["C", "Rust"] });
  assert.equal(view.note.textContent, "No stalled pull requests in C# on this list. Showing every language.");
  view.choose("Rust");
  assert.equal(view.urls.at(-1), "/adopt/?language=Rust");
});

test("no ?language= shows every language", () => {
  const view = page("");
  assert.deepEqual(view.shown(), ["C", "C#", "C++", "Python", "Rust"]);
  assert.equal(view.select.value, "");
  assert.equal(view.note.hidden, true);
  assert.equal(view.note.textContent, "");
});

test("a language with no rows says so and shows every language", () => {
  const view = page("?language=Cobol");
  assert.deepEqual(view.shown(), ["C", "C#", "C++", "Python", "Rust"]);
  assert.equal(view.note.hidden, false);
  assert.equal(view.note.textContent, "No stalled pull requests in Cobol on this list. Showing every language.");
  view.choose("Python");
  assert.equal(view.note.hidden, true, "the note goes once the visitor picks a language");
});

test("what the URL asked for is only ever written as text, and cut short", () => {
  const { missingNote } = api();
  const view = page(`?language=${encodeURIComponent('<img src=x onerror="alert(1)">')}`);
  assert.equal(
    view.note.textContent,
    'No stalled pull requests in <img src=x onerror="alert(1)"> on this list. Showing every language.',
  );
  assert.equal(missingNote("x".repeat(500)), `No stalled pull requests in ${"x".repeat(40)} on this list. Showing every language.`);
  assert.equal(missingNote("  two \n words  "), "No stalled pull requests in two words on this list. Showing every language.");
  // Characters that turn the text around or hide in it would change how the sentence reads.
  assert.equal(
    missingNote("\u202eevil\u0000\u200b\u2066"),
    "No stalled pull requests in evil on this list. Showing every language.",
  );
  assert.equal(missingNote("   "), "");
  assert.equal(missingNote(null), "");
  assert.doesNotMatch(script, /innerHTML|outerHTML|insertAdjacentHTML|document\.write/);
});

test("picking a language filters the list and keeps the choice in the URL", () => {
  const view = page("?utm=x", { hash: "#maintainers" });
  view.choose("C++");
  assert.deepEqual(view.shown(), ["C++"]);
  assert.equal(view.urls.at(-1), "/adopt/?utm=x&language=C%2B%2B#maintainers");
  view.choose("Rust");
  assert.deepEqual(view.shown(), ["Rust"]);
  assert.equal(view.urls.at(-1), "/adopt/?utm=x&language=Rust#maintainers");
  view.choose("");
  assert.deepEqual(view.shown(), ["C", "C#", "C++", "Python", "Rust"]);
  assert.equal(view.urls.at(-1), "/adopt/?utm=x#maintainers");
  assert.equal(page("?language=go").urls.length, 0);
  const plain = page("?language=Rust");
  plain.choose("");
  assert.equal(plain.urls.at(-1), "/adopt/");
});

test("a page with one language has no filter, and the script leaves it alone", () => {
  const view = page("?language=Rust", { languages: ["Python"], filter: false });
  assert.deepEqual(view.shown(), ["Python"]);
  assert.deepEqual(view.urls, []);
});

// The Copy button next to the comment is the shared one in site.js (button[data-copy-from]).
function copyButton(field, writeText, { platform = "Win32", status = null } = {}) {
  const listeners = {};
  const selected = [];
  const timers = [];
  const page = []; // the line for screen readers that site.js adds
  const element = () => ({ setAttribute() {}, getAttribute: () => null, hasAttribute: () => false, removeAttribute() {} });
  const document = {
    ...element(),
    documentElement: element(),
    addEventListener(type, listener) {
      (listeners[type] ||= []).push(listener);
    },
    querySelectorAll: () => [],
    querySelector: () => null,
    getElementById: (id) => (id === "ask-comment" ? field : id === "radar-say" ? page[0] ?? null : null),
    createElement: element,
    body: { append: (node) => page.push(node) },
  };
  const window = {
    __radarChromeNoRun: true,
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    addEventListener() {},
    getSelection: () => ({ selectAllChildren: (node) => selected.push(node) }),
  };
  const context = { window, document, navigator: { clipboard: { writeText }, platform }, URLSearchParams, Intl };
  context.setTimeout = (callback) => timers.push(callback);
  context.clearTimeout = () => {};
  vm.runInNewContext(read("../site/assets/site.js"), context);
  window.RadarChrome.run(document);
  const button = { dataset: { copyFrom: "ask-comment" }, textContent: "Copy comment" };
  button.parentElement = { querySelector: (css) => (css === "[data-copy-status]" ? status : null) };
  const target = { closest: (css) => (css === "button[data-copy-from]" ? button : null) };
  const click = () => Promise.all(listeners.click.map((listener) => listener({ target })));
  return { button, click, selected, timers, page };
}

test("Copy comment copies the comment, and selects it when the clipboard is blocked", async () => {
  const comment = { textContent: "Hi, are you still working on this?" };
  const written = [];
  const works = copyButton(comment, async (text) => written.push(text));
  await works.click();
  assert.deepEqual(written, ["Hi, are you still working on this?"]);
  assert.equal(works.button.textContent, "Copied");
  assert.deepEqual(works.selected, []);
  works.timers.forEach((callback) => callback());
  assert.equal(works.button.textContent, "Copy comment");

  // No clipboard (an old browser, a blocked permission): the button asks for Ctrl+C, so the comment has
  // to be selected. A paragraph has no select() of its own, unlike the fields on project pages.
  const blocked = copyButton(comment, async () => {
    throw new Error("NotAllowedError");
  });
  await blocked.click();
  assert.equal(blocked.button.textContent, "Press Ctrl+C to copy");
  assert.deepEqual(blocked.selected, [comment]);

  let selectedItself = 0;
  const field = { value: "[![badge](...)](...)", select: () => (selectedItself += 1) };
  const snippet = copyButton(field, async () => {
    throw new Error("NotAllowedError");
  });
  await snippet.click();
  assert.equal(selectedItself, 1);
  assert.deepEqual(snippet.selected, [], "a field still selects itself");
});

test("a screen reader hears what Copy comment did, and a Mac is told its own keys", async () => {
  const comment = { textContent: "Hi, are you still working on this?" };
  const status = { textContent: "" };
  const works = copyButton(comment, async () => {}, { status });
  await works.click();
  assert.equal(status.textContent, "Copied");
  works.timers.forEach((callback) => callback());
  assert.equal(status.textContent, "", "so the next copy is a change again");
  assert.equal(works.page.length, 0, "and hears it once");

  // The snippets on project pages have no status of their own, so the page's line says it.
  const snippet = copyButton({ value: "[![badge](...)](...)" }, async () => {});
  await snippet.click();
  assert.equal(snippet.button.textContent, "Copied");
  snippet.timers.forEach((callback) => callback());
  assert.deepEqual(snippet.page.map((line) => line.textContent), ["Copied"]);

  for (const [platform, keys] of [["MacIntel", "Cmd+C"], ["iPhone", "Cmd+C"], ["Linux x86_64", "Ctrl+C"], [undefined, "Ctrl+C"]]) {
    const blocked = copyButton(comment, async () => {
      throw new Error("NotAllowedError");
    }, { platform: platform ?? "", status });
    await blocked.click();
    assert.equal(blocked.button.textContent, `Press ${keys} to copy`);
    assert.equal(status.textContent, `Press ${keys} to copy`);
  }
});

test("the render publishes the page and the two lists behind it", () => {
  const html = read("../site/adopt/index.html");
  assert.match(html, /<html lang="en" data-i18n-fragments>/, "English only, so i18n.js must leave lang alone");
  assert.ok(html.includes('<link rel="stylesheet" href="../assets/css/adopt.css">'));
  assert.ok(html.includes('<script src="../assets/adopt.js" defer></script>'));
  assert.ok(html.includes('<h2 class="h2" id="maintainers-title">Projects asking for maintainers</h2>'));
  const pulls = JSON.parse(read("../site/data/adopt.json"));
  const wanted = JSON.parse(read("../site/data/maintainer-wanted.json"));
  for (const [file, rows] of [[pulls, pulls.pull_requests], [wanted, wanted.projects]]) {
    assert.ok(Array.isArray(rows));
    // No scan yet: no date and no rows. The page then says "No list yet" instead of dating an empty list.
    assert.ok(file.generated_at === null ? rows.length === 0 : !Number.isNaN(Date.parse(file.generated_at)));
  }
  // The page folds and caps; every pull request and project it links is in the published files.
  const listed = new Set(pulls.pull_requests.map((pull) => pull.url));
  const linked = [...html.matchAll(/<p class="irow-title"><a href="(https:\/\/github\.com\/[^"]+\/pull\/\d+)"/g)];
  assert.ok(linked.length <= listed.size);
  for (const [, url] of linked) assert.ok(listed.has(url), `${url} is on the page but not in adopt.json`);
  const projects = new Set(wanted.projects.map((project) => `https://github.com/${project.repo}`));
  const asking = [...html.matchAll(/<p class="irow-title"><a href="(https:\/\/github\.com\/[^"/]+\/[^"/]+)">/g)];
  assert.equal(asking.length, projects.size);
  for (const [, url] of asking) assert.ok(projects.has(url), `${url} is on the page but not in maintainer-wanted.json`);
  for (const pull of pulls.pull_requests) {
    assert.ok(["changes_requested", "project_replied", "label"].includes(pull.waiting), `${pull.url} has no reason`);
  }
  // Every listed pull request is on the page once: as a row, in a row's fold, or named as one for the same
  // issue. Only the ones over the limit of five rows per project are missing, and the page counts them.
  const hidden = Number(/\(([\d,]+) more not shown\)/.exec(html)?.[1].replaceAll(",", "") ?? 0);
  const list = html.slice(0, html.indexOf('id="maintainers"'));
  const missing = [...listed].filter((url) => !list.includes(`href="${url}"`));
  assert.equal(missing.length, hidden);
  // In each language the rows where the project only replied come last, in a list of their own. The line above
  // it is there when the language has the other kind too, and no list holds anything but rows.
  for (const section of list.split('<section class="board adopt-lang"').slice(1)) {
    const lists = [...section.matchAll(/<ol class="irows"[\s\S]*?<\/ol>/g)].map(([part]) => part);
    const kinds = lists.map((part) => {
      const rows = part.split('<li class="irow adopt-row">').slice(1);
      assert.equal(part.match(/^ {8}<li/gm).length, rows.length, "only rows in the list");
      return [...new Set(rows.map((row) => /<span class="tag">([^<]+)</.exec(row)[1] === "Project replied last"))];
    });
    assert.ok(["[[false]]", "[[true]]", "[[false],[true]]"].includes(JSON.stringify(kinds)), JSON.stringify(kinds));
    assert.equal(section.split('class="adopt-replied"').length - 1, kinds.length - 1);
  }
  for (const row of [...pulls.pull_requests, ...wanted.projects]) {
    assert.equal(row.author, undefined, "the published lists name no people");
  }
});

test("the rendered page has the hooks the script needs", () => {
  for (const hook of [
    '<form class="board-controls">',
    '<select id="adopt-language" name="language">',
    '<p class="board-note adopt-none" id="adopt-none" role="status" hidden></p>',
    '<section class="board adopt-lang" id="{anchor}" ',
    'data-language="',
    'scripts=("adopt.js",)',
    "data-copy-status",
  ]) {
    assert.ok(radar.includes(hook), `radar.py no longer renders ${hook}`);
  }
});
