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

const forYouSource = readFileSync(new URL("../site/assets/for-you.js", import.meta.url), "utf8");
const forYouContext = {};
vm.runInNewContext(
  [
    'const CONTRIBUTING_PATHS = new Set(["CONTRIBUTING.md", ".github/CONTRIBUTING.md"]);',
    extractFunction(forYouSource, "claimComment"),
    "this.claimComment = claimComment;",
  ].join("\n"),
  forYouContext,
);
const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");
const en = (key) => JSON.parse(i18n.match(new RegExp(`^      "${key.replace(".", "\\.")}": (".*"),$`, "m"))[1]);

// guide/07-communication.md ("Claiming an issue") says to show a plan and not to just ask for the
// issue, so the copied comment leaves room for a plan and never asks to be assigned.
test("the claim comment leaves a plainly unfinished plan and points at the contributing guide", () => {
  const text = claimComment({ number: 5 }, { contributing: "CONTRIBUTING.md" });
  assert.equal(
    text,
    "Hi! I'd like to work on this. My plan: [one line on what you'll change]. I'll read CONTRIBUTING.md first. Is anyone else on it?",
  );
  assert.doesNotMatch(text, /assign|\.\.\./i);
});

test("without a contributing file the comment promises nothing about one", () => {
  const text = claimComment({ number: 5 }, { contributing: null });
  assert.equal(text, "Hi! I'd like to work on this. My plan: [one line on what you'll change]. Is anyone else on it?");
});

test("For you copies the same comment as the home page", () => {
  for (const contributing of ["CONTRIBUTING.md", ".github/CONTRIBUTING.md", null]) {
    assert.equal(forYouContext.claimComment({ contributing }), claimComment({ number: 5 }, { contributing }), contributing);
  }
});

test("the tooltip and the copied note match the comment: fill in a plan, no assignment", () => {
  assert.doesNotMatch(en("issue.claimTitle"), /assign/i);
  assert.match(en("issue.claimTitle"), /plan/);
  assert.match(en("issue.claimCopied"), /fill in your plan/);
});

test("every issue card has the copy claim comment button", () => {
  assert.match(indexHtml, /class="link-button claim-copy" data-i18n="issue\.claimCopy"/);
  assert.match(appSource, /navigator\.clipboard\.writeText\(claimComment\(issue, repo\)\)/);
});
