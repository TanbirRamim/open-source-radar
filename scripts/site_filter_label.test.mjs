import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

const context = {
  form: {
    elements: {
      language: {
        tagName: "SELECT",
        options: [
          { value: "rust", textContent: "Rust (257)" },
          { value: "python", textContent: "Python (1,234)" },
          { value: "ts", textContent: "TypeScript (1\u202f234)" },
          { value: "go", textContent: "Go" },
          { value: "objc", textContent: "Objective-C (legacy) (12)" },
          { value: "de", textContent: "Rust (1.234)" },
        ],
      },
      kind: {
        tagName: "SELECT",
        options: [
          { value: "", textContent: "Any" },
          { value: "docs", textContent: "Documentation" },
          { value: "translation", textContent: "Translation" },
          { value: "design", textContent: "Design" },
          { value: "accessibility", textContent: "Accessibility" },
          { value: "tests", textContent: "Tests" },
          { value: "code", textContent: "Code" },
        ],
      },
      q: {
        tagName: "INPUT",
      },
    },
  },
};

vm.runInNewContext(extractFunction(appSource, "filterLabel"), context);

const { filterLabel } = context;

test("filterLabel strips trailing counts with plain digits, commas, and narrow no-break spaces", () => {
  assert.equal(filterLabel("language", "rust"), "“Rust”");
  assert.equal(filterLabel("language", "python"), "“Python”");
  assert.equal(filterLabel("language", "ts"), "“TypeScript”");
});

test("filterLabel preserves select option labels without a trailing count", () => {
  assert.equal(filterLabel("language", "go"), "“Go”");
});

test("filterLabel quotes the raw value for non-select fields", () => {
  assert.equal(filterLabel("q", "docs"), "“docs”");
});

test("filterLabel only strips the trailing count, not other parentheses", () => {
  assert.equal(filterLabel("language", "objc"), "“Objective-C (legacy)”");
});

test("filterLabel handles dot-grouped counts from locales like de", () => {
  assert.equal(filterLabel("language", "de"), "“Rust”");
});

test("filterLabel falls back to the raw value when the option is missing", () => {
  assert.equal(filterLabel("language", "zig"), "“zig”");
});

test("filterLabel returns the Kind of work option labels", () => {
  assert.equal(filterLabel("kind", "accessibility"), "“Accessibility”");
  assert.equal(filterLabel("kind", "docs"), "“Documentation”");
  assert.equal(filterLabel("kind", "translation"), "“Translation”");
  assert.equal(filterLabel("kind", "design"), "“Design”");
  assert.equal(filterLabel("kind", "tests"), "“Tests”");
  assert.equal(filterLabel("kind", "code"), "“Code”");
});
