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

let lastUrl = null;
const context = {
  URLSearchParams,
  location: { pathname: "/open-source-radar/" },
  history: {
    replaceState(_state, _title, url) {
      lastUrl = url;
    },
  },
};

vm.runInNewContext(
  `${extractFunction(appSource, "writeUrl")}\n${extractFunction(appSource, "advancedFilterCount")}`,
  context,
);

const { writeUrl, advancedFilterCount } = context;

test("advancedFilterCount returns 0 when no filters are active", () => {
  assert.equal(advancedFilterCount({}), 0);
  assert.equal(
    advancedFilterCount({ language: "", topic: "", level: "", rules: "", activity: "", signal: "", sort: "", q: "" }),
    0,
  );
  assert.equal(advancedFilterCount({ language: "Python", level: "beginner", q: "tests" }), 0);
});

test("advancedFilterCount ignores sort=updated and counts other sorts", () => {
  assert.equal(advancedFilterCount({ sort: "updated" }), 0);
  assert.equal(advancedFilterCount({ sort: "stars" }), 1);
  assert.equal(advancedFilterCount({ sort: "newest" }), 1);
  assert.equal(advancedFilterCount({ topic: "web", rules: "no-cla", sort: "updated" }), 2);
  assert.equal(advancedFilterCount({ topic: "web", rules: "no-cla", sort: "stars" }), 3);
  assert.equal(advancedFilterCount({ topic: "web", rules: "no-cla", activity: "7", signal: "no-comments", sort: "stars" }), 5);
});

test("writeUrl omits empty values and sort=updated", () => {
  lastUrl = null;
  writeUrl({ language: "", topic: "", sort: "updated", q: "" });
  assert.equal(lastUrl, "/open-source-radar/");

  writeUrl({ language: "Python", topic: "", level: "beginner", sort: "updated", q: "" });
  assert.equal(lastUrl, "?language=Python&level=beginner");

  writeUrl({ language: "Python", topic: "web", sort: "stars", q: "" });
  assert.equal(lastUrl, "?language=Python&topic=web&sort=stars");
});

test("writeUrl encodes search text and falls back to the path when every filter is cleared", () => {
  lastUrl = null;
  writeUrl({ q: "good first & docs", sort: "stars" });
  assert.equal(lastUrl, "?q=good+first+%26+docs&sort=stars");
  assert.equal(new URLSearchParams(lastUrl.slice(1)).get("q"), "good first & docs");

  writeUrl({ language: "", topic: "", level: "", rules: "", activity: "", signal: "", sort: "", q: "" });
  assert.equal(lastUrl, "/open-source-radar/");
});
