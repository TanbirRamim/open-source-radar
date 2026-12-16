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
