import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/issues/index.html");
const app = read("../site/assets/app.js");
const css = read("../site/assets/style.css");
const i18n = i18nSource();

// One visible target per row (the claim button); Fork leads the row's More menu.
test("issue cards have a fork link first in the More menu, after the claim button", () => {
  assert.match(index, /claim-copy[\s\S]*?<details class="row-more">\s*<summary data-i18n="issue\.more">More<\/summary>\s*<div class="row-menu">\s*<a class="fork-repo" target="_blank" rel="noopener" data-i18n="issue\.fork">Fork<\/a>/);
});

test("the fork link points at the project's GitHub fork page", () => {
  const match = app.match(/  function forkUrl\(repo\) \{[\s\S]*?\n  \}/);
  assert.ok(match, "forkUrl() in app.js");
  const context = {};
  vm.runInNewContext(`${match[0]}\nthis.forkUrl = forkUrl;`, context);
  assert.equal(context.forkUrl({ url: "https://github.com/acme/widget" }), "https://github.com/acme/widget/fork");
  assert.match(app, /fork\.href = forkUrl\(repo\)/);
  assert.match(app, /t\("issue\.forkTitle", \{ name: issue\.repo \}\)/);
});

test("the fork link is styled small and left out of print", () => {
  assert.match(css, /\.fork-repo \{ font-size: var\(--step--1\)/);
  assert.match(css, /\.save-issue, \.fork-repo, \.hidden-repos/);
});

test("every locale has the fork label and a tooltip that names the project", () => {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  assert.equal(context.__m.en["issue.fork"], "Fork");
  for (const [locale, strings] of Object.entries(context.__m)) {
    assert.ok(strings["issue.fork"], `${locale} issue.fork`);
    assert.match(strings["issue.forkTitle"] || "", /\{name\}/, `${locale} issue.forkTitle`);
  }
});
