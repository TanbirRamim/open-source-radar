import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^\n]*\\) \\{[\\s\\S]*?\\n  \\}`));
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
    advancedFilterCount({ language: "", topic: "", level: "", kind: "", rules: "", activity: "", signal: "", sort: "", q: "" }),
    0,
  );
  assert.equal(advancedFilterCount({ language: "Python", level: "beginner", q: "tests" }), 0);
});

test("advancedFilterCount counts only folded filters, regardless of sort", () => {
  for (const sort of ["updated", "stars", "newest", "best"]) {
    assert.equal(advancedFilterCount({ sort }), 0);
    assert.equal(advancedFilterCount({ topic: "web", rules: "no-cla", sort }), 2);
    assert.equal(advancedFilterCount({ topic: "web", kind: "accessibility", rules: "no-cla", activity: "7", signal: "no-comments", sort }), 5);
  }
});

test("shared issue URLs keep the folded-filter count independent of sort", () => {
  const button = { setAttribute() {} };
  const labelContext = {
    moreFiltersButton: button,
    form: { classList: { contains() { return false; } } },
    numberFormat: new Intl.NumberFormat("en"),
    advancedFilterCount,
    t(key, { count } = {}) {
      return key === "filters.moreCount" ? `More filters (${count} on)` : "More filters";
    },
  };
  vm.runInNewContext(extractFunction(appSource, "updateMoreFilters"), labelContext);

  for (const [path, label] of [
    ["/issues/?level=beginner&sort=best", "More filters"],
    ["/issues/?topic=cli&sort=best", "More filters (1 on)"],
  ]) {
    const url = new URL(path, "https://radar.tanbirramim.com");
    labelContext.updateMoreFilters(Object.fromEntries(url.searchParams));
    assert.equal(button.textContent, label);
  }
});

test("the toggle counts exactly the filters that fold on phones", () => {
  // If a counted filter weren't folded, or a folded one weren't counted, a shared link could hide
  // an active filter behind "More filters" with no count. Sort stays visible, so it isn't counted.
  const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const folded = [...page.matchAll(/<label class="field field-advanced">[\s\S]*?<select name="([a-z]+)"/g)].map((m) => m[1]);
  assert.deepEqual(folded.sort(), ["activity", "kind", "rules", "signal", "topic"]);
  for (const name of folded) assert.equal(advancedFilterCount({ [name]: "x" }), 1, name);
  assert.match(page, /<label class="field">\s*<span data-i18n="filters\.sort">/);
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
  // The sort still round-trips, but is not a folded filter.
  assert.equal(advancedFilterCount({ sort: "welcoming" }), 0);
});

test("the welcoming-only signal round-trips through the URL", () => {
  writeUrl({ signal: "welcoming-only", q: "" });
  assert.equal(lastUrl, "?signal=welcoming-only");
  assert.equal(new URLSearchParams(lastUrl.slice(1)).get("signal"), "welcoming-only");
  assert.equal(advancedFilterCount({ signal: "welcoming-only" }), 1);
});

test("the regulars signal round-trips through the URL", () => {
  writeUrl({ signal: "regulars", q: "" });
  assert.equal(lastUrl, "?signal=regulars");
  assert.equal(advancedFilterCount({ signal: "regulars" }), 1);
});

test("the kind filter round-trips through the URL and counts as a folded filter", () => {
  writeUrl({ kind: "accessibility", q: "" });
  assert.equal(lastUrl, "?kind=accessibility");
  assert.equal(new URLSearchParams(lastUrl.slice(1)).get("kind"), "accessibility");
  assert.equal(advancedFilterCount({ kind: "accessibility" }), 1);
});

// ?signal=docs stays its own filter: beginner pages count docs issues with the same label rule
// (radar.py _is_docs_issue = pick.js isDocsIssue) and link "these N" to it, while kind=docs gives
// an issue labelled docs + accessibility to accessibility. Mapping one onto the other would make
// those counts disagree with the list, and turn a Signals choice into Kind of work on reload.
test("restoreFromUrl keeps ?signal=docs as the docs signal next to the kind filter", () => {
  function runRestore(search) {
    const kind = { name: "kind", value: "" };
    const signal = { name: "signal", value: "" };
    const restoreContext = {
      URLSearchParams,
      location: { search },
      form: { elements: Object.assign([kind, signal], { kind, signal }) },
    };
    vm.runInNewContext(extractFunction(appSource, "restoreFromUrl"), restoreContext);
    restoreContext.restoreFromUrl();
    return { kind: kind.value, signal: signal.value };
  }

  assert.deepEqual(runRestore("?signal=docs"), { kind: "", signal: "docs" });
  assert.deepEqual(runRestore("?kind=accessibility&signal=docs"), { kind: "accessibility", signal: "docs" });
  assert.deepEqual(runRestore("?kind=accessibility"), { kind: "accessibility", signal: "" });
});

test("the kind select sits next to level with every kind option", () => {
  const page = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
  const pair = page.match(/<select name="level">[\s\S]*?<\/select>\s*<\/label>\s*<label class="field field-advanced">\s*<span data-i18n="filters\.kind">[\s\S]*?<select name="kind">([\s\S]*?)<\/select>/);
  assert.ok(pair, "expected select[name=kind] right after select[name=level]");
  const values = [...pair[1].matchAll(/<option value="([^"]*)"/g)].map((m) => m[1]);
  assert.deepEqual(values, ["", "docs", "translation", "design", "accessibility", "tests", "code"]);
});
