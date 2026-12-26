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
// The site is served at the domain root (radar.tanbirramim.com) and, on a github.io project site,
// one folder down. writeUrl must work in both, so the tests switch location.pathname between them.
const BASES = ["/", "/open-source-radar/"];
const context = {
  URLSearchParams,
  location: { pathname: "/" },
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
  for (const base of BASES) {
    context.location.pathname = base;
    lastUrl = null;
    writeUrl({ language: "", topic: "", sort: "updated", q: "" });
    assert.equal(lastUrl, base);

    writeUrl({ language: "Python", topic: "", level: "beginner", sort: "updated", q: "" });
    assert.equal(lastUrl, "?language=Python&level=beginner");

    writeUrl({ language: "Python", topic: "web", sort: "stars", q: "" });
    assert.equal(lastUrl, "?language=Python&topic=web&sort=stars");
  }
});

test("writeUrl encodes search text and falls back to the path when every filter is cleared", () => {
  for (const base of BASES) {
    context.location.pathname = base;
    lastUrl = null;
    writeUrl({ q: "good first & docs", sort: "stars" });
    assert.equal(lastUrl, "?q=good+first+%26+docs&sort=stars");
    assert.equal(new URLSearchParams(lastUrl.slice(1)).get("q"), "good first & docs");

    writeUrl({ language: "", topic: "", level: "", rules: "", activity: "", signal: "", sort: "", q: "" });
    assert.equal(lastUrl, base);
  }
});

test("writeUrl keeps the address on the folder the site is served from", () => {
  for (const origin of ["https://radar.tanbirramim.com", "https://octocat.github.io"]) {
    for (const base of BASES) {
      context.location.pathname = base;
      for (const values of [{ language: "Go", level: "beginner" }, { q: "docs" }, {}]) {
        writeUrl(values);
        assert.equal(new URL(lastUrl, `${origin}${base}`).pathname, base, `${origin}${base} ${JSON.stringify(values)}`);
      }
    }
  }
});

const queryContext = {
  URL,
  BEGINNER_LABEL: 'label:"good first issue"',
  previousQueryTerms: new Set(),
  queryLink: {},
  queryText: {
    replaceChildren() {},
    append() {},
  },
  document: {
    createElement() {
      return {
        append() {},
        classList: { add() {} },
      };
    },
  },
};

vm.runInNewContext(
  `${appSource.match(/  const GITHUB_SORTS = \{[\s\S]*?\n  \};/)[0]}
   ${extractFunction(appSource, "githubSort")}
   ${extractFunction(appSource, "githubQueryTerms")}
   ${extractFunction(appSource, "renderQuery")}`,
  queryContext,
);

test("renderQuery follows the newest sort", () => {
  queryContext.renderQuery({ sort: "new" });

  const url = new URL(queryContext.queryLink.href);

  assert.equal(url.searchParams.get("s"), "created");
  assert.equal(url.searchParams.get("o"), "desc");
});

test("renderQuery follows the fewest-comments sort", () => {
  queryContext.renderQuery({ sort: "quiet" });

  const url = new URL(queryContext.queryLink.href);

  assert.equal(url.searchParams.get("s"), "comments");
  assert.equal(url.searchParams.get("o"), "asc");
});

test("renderQuery preserves the default and fallback sort", () => {
  for (const sort of [
    undefined, "", "updated",
    "stars", "open", "merges", "unknown", "toString", "__proto__",
  ]) {
    queryContext.renderQuery({ sort });

    const url = new URL(queryContext.queryLink.href);

    assert.equal(url.searchParams.get("s"), "updated");
    assert.equal(url.searchParams.has("o"), false);
  }
});

test("renderQuery preserves search filters", () => {
  queryContext.renderQuery({
    sort: "quiet",
    level: "beginner",
    language: "Python",
    q: "docs & tests",
  });

  const url = new URL(queryContext.queryLink.href);

  assert.equal(url.searchParams.get("type"), "issues");
  assert.equal(
    url.searchParams.get("q"),
    'is:issue is:open no:assignee -linked:pr label:"good first issue" language:Python docs & tests',
  );
});

test("the welcoming sort round-trips through the URL", () => {
  writeUrl({ sort: "welcoming", q: "" });
  assert.equal(lastUrl, "?sort=welcoming");
  // Any sort other than the default counts as an advanced filter, so the badge and the reset button agree.
  assert.equal(advancedFilterCount({ sort: "welcoming" }), 1);
});

test("the welcoming-only signal round-trips through the URL", () => {
  writeUrl({ signal: "welcoming-only", q: "" });
  assert.equal(lastUrl, "?signal=welcoming-only");
  assert.equal(new URLSearchParams(lastUrl.slice(1)).get("signal"), "welcoming-only");
  assert.equal(advancedFilterCount({ signal: "welcoming-only" }), 1);
});
