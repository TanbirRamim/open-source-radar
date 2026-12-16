import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const indexHtml = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

const context = {};
vm.runInNewContext(
  [
    'const CONTRIBUTING_PATHS = new Set(["CONTRIBUTING.md", ".github/CONTRIBUTING.md"]);',
    extractFunction(appSource, "contributingPath"),
    extractFunction(appSource, "claimComment"),
    "this.claimComment = claimComment;",
  ].join("\n"),
  context,
);
const { claimComment } = context;

test("the claim comment asks to be assigned and points at the contributing guide", () => {
  const text = claimComment({ number: 5 }, { contributing: "CONTRIBUTING.md" });
  assert.match(text, /^Hi! I'd like to work on this one\. Could you assign it to me\?/);
  assert.match(text, /I'll read CONTRIBUTING\.md first/);
});

test("without a contributing guide the comment skips that sentence", () => {
  const text = claimComment({ number: 5 }, { contributing: null });
  assert.equal(text, "Hi! I'd like to work on this one. Could you assign it to me? I'll open a PR once it's ready.");
});

test("every issue card has the copy claim comment button", () => {
  assert.match(indexHtml, /class="link-button claim-copy" data-i18n="issue\.claimCopy"/);
  assert.match(appSource, /navigator\.clipboard\.writeText\(claimComment\(issue, repo\)\)/);
});
