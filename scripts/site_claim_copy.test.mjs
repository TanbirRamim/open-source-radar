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

// guide/07-communication.md ("Claiming an issue") says to show a plan and not to just ask for the
// issue, so the copied comment leaves room for a plan and never asks to be assigned.
test("the claim comment leaves room for a plan and points at the contributing guide", () => {
  const text = claimComment({ number: 5 }, { contributing: "CONTRIBUTING.md" });
  assert.equal(text, "Hi! I'd like to work on this. My plan: ... I'll read CONTRIBUTING.md first. Is anyone else on it?");
  assert.doesNotMatch(text, /assign/i);
});

test("without a contributing guide the comment points at the project's guide in general", () => {
  const text = claimComment({ number: 5 }, { contributing: null });
  assert.equal(text, "Hi! I'd like to work on this. My plan: ... I'll read the contributing guide first. Is anyone else on it?");
});

test("For you copies the same comment as the home page", () => {
  const forYou = readFileSync(new URL("../site/assets/for-you.js", import.meta.url), "utf8");
  assert.match(forYou, /"Hi! I'd like to work on this\. My plan: \.\.\. "/);
  assert.match(forYou, /" Is anyone else on it\?"/);
  assert.doesNotMatch(forYou, /Could you assign it to me/);
});

test("every issue card has the copy claim comment button", () => {
  assert.match(indexHtml, /class="link-button claim-copy" data-i18n="issue\.claimCopy"/);
  assert.match(appSource, /navigator\.clipboard\.writeText\(claimComment\(issue, repo\)\)/);
});
