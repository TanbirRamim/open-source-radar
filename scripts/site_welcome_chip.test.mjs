// The welcomeness chip on issue cards (#987): pick.js helpers, the chip and its breakdown in app.js,
// and the strings it needs in every locale.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const app = read("../site/assets/app.js");
const css = read("../site/assets/style.css");

function pick() {
  const context = { window: {} };
  vm.runInNewContext(read("../site/assets/pick.js"), context);
  return context.window.RadarPick;
}

function i18n() {
  const window = {};
  const document = { querySelectorAll: () => [], getElementById: () => null, documentElement: {} };
  vm.runInNewContext(i18nSource(), {
    window, document, navigator: { languages: ["en"] }, localStorage: { getItem: () => null }, Intl,
  });
  return window.RadarI18n;
}

// The source of one top-level function in app.js, so it can run on its own with a fake DOM.
function appFunction(name) {
  const start = app.indexOf(`  function ${name}(`);
  assert.ok(start >= 0, `app.js has ${name}`);
  let depth = 0;
  for (let i = app.indexOf("{", start); i < app.length; i++) {
    if (app[i] === "{") depth++;
    if (app[i] === "}" && --depth === 0) return app.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}

class FakeNode {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.listeners = {};
    this.parent = null;
    this.hidden = false;
    this.textContent = "";
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  adopt(nodes) {
    return nodes.map((node) => {
      if (typeof node === "string") return { text: node };
      node.parent = this;
      return node;
    });
  }
  append(...nodes) { this.children.push(...this.adopt(nodes)); }
  prepend(...nodes) { this.children.unshift(...this.adopt(nodes)); }
  after(node) {
    const siblings = this.parent.children;
    siblings.splice(siblings.indexOf(this) + 1, 0, ...this.parent.adopt([node]));
  }
  addEventListener(type, listener) { (this.listeners[type] ??= []).push(listener); }
  click() { for (const listener of this.listeners.click ?? []) listener(); }
  get text() {
    return this.textContent + this.children.map((child) => child.text ?? "").join("");
  }
}

function renderWelcomeHarness(weights) {
  const { welcomeScore, welcomeTone, welcomeParts } = pick();
  const context = {
    document: { createElement: (tag) => new FakeNode(tag) },
    t: i18n().t,
    numberFormat: new Intl.NumberFormat("en"),
    data: weights === undefined ? {} : { welcome_weights: weights },
    welcomeScore,
    welcomeTone,
    welcomeParts,
    welcomePanels: 0,
    fromRoot: (href) => href,
  };
  vm.runInNewContext(`${appFunction("welcomeLink")}\n${appFunction("renderWelcome")}`, context);
  return (repo, name = "Owner/Repo") => {
    const card = new FakeNode("div");
    const list = new FakeNode("ul");
    card.append(list);
    context.renderWelcome(list, { repo: name }, repo);
    return { card, list };
  };
}

const WEIGHTS = { merge_rate: 40, merge_speed: 20, replies: 15, recent_commit: 15, contributing: 10 };
const scored = {
  welcome: { score: 87, parts: { merge_rate: 33, merge_speed: 17, replies: 12, recent_commit: 15, contributing: 10 } },
};

test("welcomeScore reads a numeric score and nothing else", () => {
  const { welcomeScore } = pick();
  assert.equal(welcomeScore(null), null);
  assert.equal(welcomeScore({}), null);
  assert.equal(welcomeScore({ welcome: null }), null);
  assert.equal(welcomeScore({ welcome: {} }), null);
  assert.equal(welcomeScore({ welcome: { score: "87" } }), null);
  assert.equal(welcomeScore({ welcome: { score: Number.NaN } }), null);
  assert.equal(welcomeScore({ welcome: { score: 0 } }), 0);
  assert.equal(welcomeScore(scored), 87);
});

test("welcomeTone gives the good dot from 60, the welcoming filter's bar", () => {
  const { welcomeTone } = pick();
  assert.equal(welcomeTone(0), "neutral");
  assert.equal(welcomeTone(59), "neutral");
  assert.equal(welcomeTone(60), "good");
  assert.equal(welcomeTone(100), "good");
  assert.equal(welcomeTone(null), "neutral");
});

test("welcomeParts lists the five parts in README order with their points and maximum", () => {
  const { welcomeParts } = pick();
  assert.deepEqual(
    [...welcomeParts(scored.welcome, WEIGHTS)].map((part) => [part.field, part.key, part.points, part.max]),
    [
      ["merge_rate", "mergeRate", 33, 40],
      ["merge_speed", "mergeSpeed", 17, 20],
      ["replies", "replies", 12, 15],
      ["recent_commit", "recentCommit", 15, 15],
      ["contributing", "contributing", 10, 10],
    ],
  );
});

test("welcomeParts counts a missing part as 0 and falls back to the README weights", () => {
  const { welcomeParts, WELCOME_WEIGHTS } = pick();
  assert.deepEqual({ ...WELCOME_WEIGHTS }, WEIGHTS);
  // Spread: arrays made inside the vm sandbox have another Array prototype.
  const sparse = [...welcomeParts({ score: 40, parts: { merge_rate: 40 } })];
  assert.deepEqual(sparse.map((part) => part.points), [40, 0, 0, 0, 0]);
  assert.deepEqual(sparse.map((part) => part.max), [40, 20, 15, 15, 10]);
  assert.deepEqual([...welcomeParts(null, null)].map((part) => part.points), [0, 0, 0, 0, 0]);
  // Weights from the data win; a missing or broken one keeps the README number.
  const custom = [...welcomeParts(scored.welcome, { merge_rate: 50, merge_speed: "20" })];
  assert.deepEqual(custom.map((part) => part.max), [50, 20, 15, 15, 10]);
});

test("the chip leads the signals and its breakdown sits right after them, closed", () => {
  const render = renderWelcomeHarness(WEIGHTS);
  const { card, list } = render(scored);
  const [item] = list.children;
  assert.equal(item.className, "welcome good");
  const chip = item.children[0];
  assert.equal(chip.tagName, "BUTTON");
  assert.equal(chip.type, "button");
  assert.equal(chip.textContent, "Welcoming · 87");
  assert.equal(chip.getAttribute("aria-expanded"), "false");
  assert.equal(
    chip.title,
    "Why this score: Merge rate 33/40 · Merge speed 17/20 · Maintainer replies 12/15 · "
      + "Commits in the last 30 days 15/15 · Contributing guide 10/10",
  );

  assert.equal(card.children.length, 2, "the breakdown is the next sibling of the signals list");
  const panel = card.children[1];
  assert.equal(panel.className, "welcome-why");
  assert.equal(chip.getAttribute("aria-controls"), panel.id);
  assert.equal(panel.hidden, true);
  const [lead, parts, how] = panel.children;
  assert.equal(lead.textContent, "Why this score");
  assert.deepEqual(parts.children.map((row) => row.text), [
    "Merge rate 33/40",
    "Merge speed 17/20",
    "Maintainer replies 12/15",
    "Commits in the last 30 days 15/15",
    "Contributing guide 10/10",
  ]);
  assert.equal(how.textContent, "How the score works");
  // It opens the explanation; the repo card's score link opens the project's own breakdown.
  assert.equal(how.href, "welcoming/#how");
});

test("the chip opens and closes its breakdown and says so", () => {
  const { card, list } = renderWelcomeHarness(WEIGHTS)(scored);
  const chip = list.children[0].children[0];
  const panel = card.children[1];
  chip.click();
  assert.equal(panel.hidden, false);
  assert.equal(chip.getAttribute("aria-expanded"), "true");
  chip.click();
  assert.equal(panel.hidden, true);
  assert.equal(chip.getAttribute("aria-expanded"), "false");
});

test("unscored projects get no chip and no breakdown", () => {
  const render = renderWelcomeHarness(WEIGHTS);
  for (const repo of [{}, { welcome: null }, { welcome: { parts: {} } }]) {
    const { card, list } = render(repo);
    assert.equal(list.children.length, 0);
    assert.equal(card.children.length, 1);
  }
});

test("a low score is neutral, and every card gets its own breakdown id", () => {
  const render = renderWelcomeHarness(undefined);
  const first = render({ welcome: { score: 45, parts: { merge_rate: 20 } } });
  const second = render(scored);
  assert.equal(first.list.children[0].className, "welcome neutral");
  assert.notEqual(first.card.children[1].id, second.card.children[1].id);
  // No welcome_weights in the data: the maximum points still come from the README weights.
  assert.match(first.list.children[0].children[0].title, /Merge rate 20\/40 · Merge speed 0\/20/);
});

test("renderIssue adds the chip before renderSignals, which drops an empty list", () => {
  const body = appFunction("renderIssue");
  const chip = body.indexOf("renderWelcome(signalsList, issue, repo)");
  const signals = body.indexOf("renderSignals(signalsList, issue, repo)");
  assert.ok(chip > 0 && signals > chip, "renderWelcome runs first, on the same list");
});

test("the repo card links its score to the welcoming page", () => {
  const body = appFunction("renderRepoCard");
  assert.match(body, /welcomeScore\(repo\)/);
  assert.match(body, /welcomeLink\(name\)/);
  assert.match(body, /t\("welcome\.repoFact", \{ score:/);
});

test("the chip stays a quiet signal and is left out of print", () => {
  assert.match(css, /\.signals \.welcome-chip \{[^}]*border: 0;[^}]*background: none;[^}]*text-decoration: underline dotted;/);
  const print = css.slice(css.indexOf("@media print"));
  assert.match(print, /\.signals \.welcome, \.welcome-why/);
});

test("every locale has the chip strings and keeps {score}", () => {
  const { messages } = i18n();
  const keys = [
    "welcome.chip", "welcome.why", "welcome.how", "welcome.repoFact", "welcome.part.mergeRate",
    "welcome.part.mergeSpeed", "welcome.part.replies", "welcome.part.recentCommit", "welcome.part.contributing",
  ];
  assert.equal(Object.keys(messages).length, 17);
  for (const [locale, table] of Object.entries(messages)) {
    for (const key of keys) assert.ok(typeof table[key] === "string" && table[key].trim(), `${locale} misses ${key}`);
    for (const key of ["welcome.chip", "welcome.repoFact"]) {
      assert.match(table[key], /\{score\}/, `${locale} ${key} keeps {score}`);
    }
  }
});
