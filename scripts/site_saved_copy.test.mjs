import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const indexHtml = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

const context = {};
vm.runInNewContext(
  [
    "const LEADING_SHORTCODES = /^(?::[a-z0-9_+-]+:\\s+)+/;",
    extractFunction(appSource, "displayTitle"),
    extractFunction(appSource, "savedMarkdown"),
    "this.savedMarkdown = savedMarkdown;",
  ].join("\n"),
  context,
);
const { savedMarkdown } = context;

test("saved issues become a Markdown checklist in list order", () => {
  const issues = [
    { title: "Add a dark mode", url: "https://github.com/a/b/issues/1", repo: "a/b" },
    { title: "Fix typo", url: "https://github.com/c/d/issues/9", repo: "c/d" },
  ];
  assert.equal(
    savedMarkdown(issues),
    "- [ ] [Add a dark mode](https://github.com/a/b/issues/1) (a/b)\n" +
      "- [ ] [Fix typo](https://github.com/c/d/issues/9) (c/d)",
  );
});

test("brackets in titles are escaped and shortcodes dropped", () => {
  const issues = [{ title: ":memo: [docs]  fix   the\nREADME", url: "https://github.com/a/b/issues/2", repo: "a/b" }];
  assert.equal(savedMarkdown(issues), "- [ ] [\\[docs\\] fix the README](https://github.com/a/b/issues/2) (a/b)");
});

test("no saved issues gives an empty string", () => {
  assert.equal(savedMarkdown([]), "");
});

test("the copy button is only shown for the saved view", () => {
  assert.match(indexHtml, /<p class="share-view" id="saved-copy" hidden>/);
  assert.match(indexHtml, /id="saved-copy-button"\s+data-i18n="saved.copy"/);
  assert.match(appSource, /savedListed = values\.signal === "saved" \? filtered : \[\];/);
  assert.match(appSource, /savedCopy\.hidden = savedListed\.length === 0;/);
});
