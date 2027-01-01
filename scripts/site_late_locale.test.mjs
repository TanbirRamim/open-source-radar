// The locale file (assets/i18n/<code>.js) can come in before or after the page's own scripts have run.
// When it is late, i18n.js writes the page's text again, and nothing a script has done may get lost.
// The real i18n.js, locale files and first-pr.js run here on a small page stand-in.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(`../site/${path}`, import.meta.url), "utf8");
const i18nScript = read("assets/i18n.js");
const firstPrScript = read("assets/first-pr.js");
const shippedSteps = [...read("first-pr/index.html").matchAll(/<li id="([a-z]+)" data-i18n-html="(firstPr\.[a-z]+)">([\s\S]*?)<\/li>/g)];

// Elements with children, text, focus and the innerHTML of our own messages (strong, a and code).
function makePage() {
  const document = { activeElement: null, listeners: {} };
  class Node {
    constructor(tag, text = "") {
      Object.assign(this, { tag, own: text, children: [], parent: null, dataset: {}, attrs: {}, listeners: {}, checked: false, hidden: false });
      const classes = new Set();
      this.classList = { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)), contains: (name) => classes.has(name) };
    }
    get textContent() { return this.own + this.children.map((child) => child.textContent).join(""); }
    set textContent(text) { this.clear(); this.own = text; }
    set innerHTML(html) {
      this.clear();
      for (const [, tag, inside, text] of html.matchAll(/<(strong|a|code)\b[^>]*>([\s\S]*?)<\/\1>|([^<]+)/g)) this.append(new Node(tag ?? "#text", inside ?? text));
    }
    clear() {
      // A browser takes focus away from anything that leaves the page.
      if (document.activeElement && document.activeElement !== this && this.contains(document.activeElement)) document.activeElement = null;
      for (const child of this.children) child.parent = null;
      this.children = [];
      this.own = "";
    }
    all() { return this.children.flatMap((child) => [child, ...child.all()]); }
    contains(node) { return node === this || this.all().includes(node); }
    adopt(node) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = this; }
    prepend(node) { this.adopt(node); this.children.unshift(node); }
    append(node) { this.adopt(node); this.children.push(node); }
    querySelector(tag) { return this.all().find((node) => node.tag === tag) ?? null; }
    querySelectorAll(list) { return this.all().filter((node) => list.split(",").some((part) => part.trim().startsWith(node.tag))); }
    closest(selector) {
      for (let node = this; node; node = node.parent) if (selector === "[data-i18n-html]" ? node.dataset.i18nHtml : selector === "[data-chrome]" ? node.chrome : node.tag === selector) return node;
      return null;
    }
    setAttribute(name, value) { this.attrs[name] = value; }
    addEventListener(type, listener) { this.listeners[type] = listener; }
    get isConnected() { return steps.some((step) => step.contains(this)); }
    focus(options) { document.activeElement = this; document.focusOptions = options; }
  }
  const steps = shippedSteps.map(([, id, key, html]) => Object.assign(new Node("li"), { id, dataset: { i18nHtml: key }, innerHTML: html }));
  const title = Object.assign(new Node("h1", "You picked an issue. Now what?"), { dataset: { i18n: "firstPr.title" } });
  const status = Object.assign(new Node("p", "Loading issues…"), { dataset: { i18n: "summary.loading" } });
  const ids = { "first-pr-progress": new Node("p"), "first-pr-count": new Node("span"), "first-pr-reset": new Node("button") };
  const extra = []; // what a script adds to the page, and the footer
  Object.assign(document, {
    documentElement: { dataset: {} },
    getElementById: (id) => ids[id] ?? null,
    querySelector: () => null,
    querySelectorAll(selector) {
      if (selector === ".first-pr-steps > li[id]") return steps;
      return [title, status, ...steps, ...extra].filter((node) => (selector.includes("[data-i18n]") && node.dataset.i18n) || (selector.includes("[data-i18n-html]") && node.dataset.i18nHtml));
    },
    createElement: (tag) => new Node(tag),
    addEventListener(type, listener) { (this.listeners[type] ??= []).push(listener); },
    dispatchEvent(event) { for (const listener of this.listeners[event.type] ?? []) listener(event); },
  });
  return { document, steps, title, status, ids, extra };
}

// Opens /first-pr/ for a reader of `locale`. `meanwhile` runs after the page's scripts and, when the file
// is late, before it is in. With `atStart` it runs before them, and what it returns runs after.
function open(locale, arrival, meanwhile = () => {}, atStart = false) {
  const page = makePage();
  if (atStart) meanwhile = meanwhile(page) || (() => {});
  const saved = { "radar-locale": locale, "radar-first-pr-done": '["rules"]' };
  const file = { listeners: {}, addEventListener(type, listener) { this.listeners[type] = listener; } };
  const context = {
    window: {}, document: page.document, navigator: { language: locale }, location: { reload() {} }, RadarLocaleScript: file,
    CustomEvent: class { constructor(type, init) { Object.assign(this, { type }, init); } },
    localStorage: { getItem: (key) => saved[key] ?? null, setItem: (key, value) => { saved[key] = value; } },
  };
  vm.createContext(context);
  const load = () => vm.runInContext(read(`assets/i18n/${locale}.js`), context);
  if (arrival === "early") load();
  vm.runInContext(i18nScript, context);
  vm.runInContext(firstPrScript, context);
  const boxes = page.steps.map((step) => step.querySelector("input"));
  const around = boxes.map((box) => box.parent.tag);
  Object.assign(page, { boxes, around, saved, tick(i) { boxes[i].checked = !boxes[i].checked; boxes[i].listeners.change(); } });
  meanwhile(page);
  if (arrival === "late") { load(); file.listeners.load(); }
  if (arrival === "failed") file.listeners.error();
  return { ...page, messages: context.window.RadarI18n.messages };
}

// de, fr and ja have no translation of this page, so it stays English there.
const READERS = [["hi", "hi"], ["es", "es"], ["de", "en"], ["fr", "en"], ["ja", "en"]];

test("every step keeps its tick box and its link, whenever the language comes in", () => {
  assert.equal(shippedSteps.length, 7);
  for (const [locale, shown] of READERS) for (const arrival of ["early", "late", "failed"]) {
    const page = open(locale, arrival);
    const lang = arrival === "failed" ? "en" : shown;
    const where = `${locale}, ${arrival}`;
    assert.equal(page.document.documentElement.lang, lang, where);
    assert.equal(page.title.textContent, page.messages[lang]["firstPr.title"], where);
    page.steps.forEach((step, i) => {
      const inputs = step.all().filter((node) => node.tag === "input");
      const own = step.children.filter((node) => node.className === "step-link");
      assert.deepEqual([inputs.length, own.length], [1, 1], `${where}: ${step.id}`);
      assert.equal(inputs[0], page.boxes[i], "the same box, so its tick and its listener are still there");
      assert.ok(step.querySelector("strong").contains(inputs[0]) && step.querySelector("strong").children[0].contains(inputs[0]), "in front of the title");
      assert.equal(step.children.at(-1), own[0], "after the text");
      assert.equal(inputs[0].parent.tag, page.around[i], "with the label around it, where it has one: that is the tap target");
      // What a screen reader says is in the language of the page.
      const title = page.messages[lang][step.dataset.i18nHtml].match(/<strong>([\s\S]*?)<\/strong>/)[1];
      assert.equal(inputs[0].attrs["aria-label"], `${page.messages[lang]["firstPr.stepDone"]}: ${title}`, where);
      assert.equal(own[0].attrs["aria-label"], `${page.messages[lang]["firstPr.stepLink"]}: ${title}`, where);
    });
    assert.equal(page.ids["first-pr-reset"].textContent, page.messages[lang]["firstPr.reset"], where);
  }
});

test("ticks stay when the language comes in late, and the boxes still work", () => {
  for (const [locale, lang] of READERS) {
    const page = open(locale, "late", ({ tick }) => { tick(3); tick(1); tick(6); });
    assert.deepEqual(page.boxes.map((box) => box.checked), [false, false, false, true, false, false, true], locale);
    page.tick(0);
    assert.deepEqual(JSON.parse(page.saved["radar-first-pr-done"]), ["run", "review", "claim"]);
    const progress = page.messages[lang]["firstPr.progress"];
    const words = typeof progress === "object" ? progress.other : progress;
    assert.equal(page.ids["first-pr-count"].textContent, words.replace("{done}", 3).replace("{total}", 7));
  }
});

test("the keyboard's place stays when the language comes in late", () => {
  for (const [locale] of READERS) {
    const onBox = open(locale, "late", ({ boxes }) => boxes[4].focus());
    assert.equal(onBox.document.activeElement, onBox.boxes[4], `${locale}: on a box`);
    // The guide link in the text is a new one in Hindi, so its place counts: first link of the second step.
    const onLink = open(locale, "late", ({ steps }) => steps[1].querySelector("a").focus());
    assert.equal(onLink.document.activeElement, onLink.steps[1].querySelector("a"), `${locale}: on a link in the text`);
    assert.equal(open(locale, "late").document.activeElement, null, `${locale}: nobody's focus is moved`);
  }
});

test("the keyboard keeps its place in a step that has fewer links in the reader's language", () => {
  // Steps 3 and 4. In English both have two guide links, in Hindi step 3 has one, in Bengali both have one.
  const guides = (step) => step.all().filter((node) => node.tag === "a" && node.className !== "step-link");
  for (const [locale, i] of [["hi", 2], ["bn", 2], ["bn", 3]]) {
    const where = `${locale}, step ${i + 1}`;
    let stepLink = null;
    const onStepLink = open(locale, "late", ({ steps }) => { stepLink = steps[i].children.at(-1); stepLink.focus(); });
    assert.deepEqual([guides(makePage().steps[i]).length, guides(onStepLink.steps[i]).length], [2, 1], where);
    assert.equal(stepLink.className, "step-link");
    assert.equal(onStepLink.document.activeElement, stepLink, `${where}: on the step link`);
    assert.deepEqual({ ...onStepLink.document.focusOptions }, { preventScroll: true }, "the page doesn't jump");
    // The second guide link is gone, so focus goes to what is in the step now, never to the top of the page.
    const onGone = open(locale, "late", ({ steps }) => guides(steps[i])[1].focus());
    assert.ok(onGone.steps[i].contains(onGone.document.activeElement), `${where}: on a link that is gone`);
  }
  // Something a script puts back in another place still has the focus it had.
  let moved = null;
  const onMoved = open("hi", "late", ({ document, steps }) => {
    moved = document.createElement("button");
    steps[2].prepend(moved);
    document.addEventListener("radar:i18n-ready", () => steps[2].append(moved));
    moved.focus();
  });
  assert.equal(onMoved.document.activeElement, moved);
  // And when so much is gone that nothing has its place, the last control of the step gets it.
  const onLast = open("hi", "late", ({ document, steps }) => {
    for (let n = 0; n < 4; n += 1) steps[2].append(document.createElement("button"));
    steps[2].children.at(-1).focus();
  });
  assert.equal(onLast.document.activeElement, onLast.steps[2].children.at(-1));
});

test("where the page stays English, nothing in its text is touched", () => {
  // A script that knows nothing about the language: what it adds has to stay without its help.
  const note = (page) => page.steps[2].append(Object.assign(page.document.createElement("button"), { own: "Copy" }));
  for (const [locale, arrival] of [["de", "late"], ["ja", "late"], ["hi", "failed"]]) {
    const page = open(locale, arrival, note);
    assert.equal(page.steps[2].children.at(-1).tag, "button", `${locale}, ${arrival}`);
  }
});

test("text a script has replaced is not written back when the language comes in late", () => {
  // /issues/ waits 4 seconds for the file and then shows the number of issues.
  const counted = (page) => { page.status.textContent = "6,217 issues"; };
  for (const [locale] of READERS) assert.equal(open(locale, "late", counted).status.textContent, "6,217 issues", locale);
  // The footer is in the reader's language on every page, and /issues/ fills a line in it as well.
  const footer = (text) => (page) => {
    page.footer = Object.assign(page.document.createElement("p"), { chrome: true, own: "Data is collected from the GitHub API", dataset: { i18n: "footer.loading" } });
    page.extra.push(page.footer);
    return text && (() => { page.footer.textContent = text; });
  };
  for (const [locale] of READERS) {
    const said = open(locale, "late", footer("Updated today"), true);
    assert.equal(said.footer.textContent, "Updated today", locale);
    const quiet = open(locale, "late", footer(), true);
    assert.equal(quiet.footer.textContent, quiet.messages[locale]["footer.loading"], locale);
  }
  const hindi = open("hi", "late");
  assert.equal(hindi.status.textContent, hindi.messages.hi["summary.loading"], "still loading: in the reader's language");
});

test("what a script adds does not turn a translated page back to English", () => {
  // /issues/ in German: the cards have a "More" that German has no word for yet.
  const card = (page) => page.extra.push(Object.assign(page.document.createElement("summary"), { own: "More", dataset: { i18n: "test.noSuchKey" } }));
  const page = open("hi", "late", card);
  assert.equal(page.document.documentElement.lang, "hi");
  assert.equal(page.title.textContent, page.messages.hi["firstPr.title"]);
});

// i18n.js keeps text that a script has written, so a script that writes in the reader's language has to do it
// again once that language is in. These scripts don't, because nobody has translated their texts: adding a
// translation for one of them fails here until it listens for radar:i18n-ready.
test("every script with translated texts writes them again when the language comes in late", () => {
  const englishOnly = ["issue-check.js", "learn.js", "resources.js", "session.js", "stories.js"];
  const assets = new URL("../site/assets/", import.meta.url);
  const messages = {};
  for (const file of readdirSync(new URL("i18n/", assets)).filter((name) => name.endsWith(".js"))) {
    const context = {};
    vm.runInNewContext(read(`assets/i18n/${file}`), vm.createContext(context));
    Object.assign(messages, context.RadarLocales);
  }
  assert.ok(Object.keys(messages).length >= 16);
  const silent = [];
  for (const file of readdirSync(assets).filter((name) => name.endsWith(".js") && name !== "i18n.js")) {
    const script = read(`assets/${file}`).replace(/^\s*\/\/.*$/gm, "");
    if (!script.includes("RadarI18n") || /radar:i18n-ready|RadarI18n\??\.ready/.test(script)) continue;
    silent.push(file);
    for (const [, key] of script.matchAll(/["'`]([a-z]\w*\.[a-zA-Z]\w*)["'`]/g)) {
      const spoken = Object.keys(messages).filter((locale) => Object.hasOwn(messages[locale], key));
      assert.deepEqual(spoken, [], `${file} has to write ${key} again for these readers`);
    }
  }
  assert.deepEqual(silent.sort(), englishOnly);
});
