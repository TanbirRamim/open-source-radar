import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const source = readFileSync(new URL("../site/assets/issue-check.js", import.meta.url), "utf8");
const html = readFileSync(new URL("../site/badge/index.html", import.meta.url), "utf8");
const i18n = i18nSource();

function api() {
  const context = { window: {}, URL, URLSearchParams };
  vm.runInNewContext(source, context);
  return context.window.RadarIssueCheck;
}

function english() {
  const context = {
    window: {},
    document: { querySelectorAll: () => [], getElementById: () => null, documentElement: {} },
    navigator: { languages: ["en"] },
    localStorage: { getItem: () => null },
    Intl,
  };
  vm.runInNewContext(i18n, context);
  return context.window.RadarI18n.messages.en;
}

// Four bodies from real public issues, plus their labels and assignee state.
const ready = {
  labels: ["good first issue", "first-timers-only", "visualización", "dificultad: fácil"],
  assignee: null,
  body: `**Time:** about 30 minutes. Offline, no satellite data needed.

## Why
The site and the README are in English, but every \`map.png\` says "islas de calor superficial" and its colour bar says only "UHI (°C)". It is the first image a visitor sees.

## Files
- \`src/openuhi/viz/maps.py\`: \`static_map()\`
- \`tests/test_maps.py\`: next to \`test_static_map_writes_valid_png\`

## Steps
1. Change the title to \`{city.name} · surface heat island\`, and keep the dates on the second line.
2. Change the colour bar label to \`Surface heat island (°C)\`, the name the interactive map already uses.

## Done when
- [ ] No Spanish text in \`map.png\`
- [ ] A test covers both texts
- [ ] \`ruff check src tests\` and \`python -m pytest -q\` pass

## Claim it
Comment \`/take\` and a bot assigns it to you right away. Then open a PR with \`Closes #<this issue>\`.`,
};

const fairlyDetailed = {
  labels: ["good first issue"],
  assignee: null,
  body: `## Background
\`rb ask\` resolves \`--workspace\` without expanding the home shortcut \`~\`, unlike the engine and the context wrapper. A synthetic path replay showed a quoted \`~/project\` resolving to a directory literally named \`~\` beneath the current directory, rather than the home directory.

## Acceptance criteria
- Using temporary HOME and a mocked \`_run_hub\`, verify that quoted \`~/project\` expands before resolution, ordinary relative paths retain their behavior and absolute paths are unchanged.
- Keep the change confined to the CLI \`ask\` wrapper, preserve model behavior and do not invoke an actual model.

[Ask wrapper](https://github.com/study8677/repobrain/blob/2402598690850680c7acfd5739420fea5a352d50/cli/src/rb_cli/cli.py#L439-L471), [engine handling](https://github.com/study8677/repobrain/blob/2402598690850680c7acfd5739420fea5a352d50/engine/repobrain_engine/_cli_entry.py#L226-L249).`,
};

const detailedButUnlabelled = {
  labels: ["website", "intermediate"],
  assignee: null,
  body: `Lots of "good first issue" issues are one line long. A maintainer who wants newcomers would fix that if something told them what's missing. \`docs/writing-issues.md\` (#1058) now explains it in prose; this puts the same advice next to the badge builder as a check.

### What to do

- On \`site/badge/index.html\`, add a section below the badge builder, "Is this issue ready for a newcomer?": paste an issue URL, get a short checklist. Link \`docs/writing-issues.md\` on GitHub for the full advice.
- New \`site/assets/issue-check.js\`. Fetch the issue with \`GET /repos/{owner}/{repo}/issues/{number}\` (public API, no token) and run pure checks.

### Done when

- [ ] A well-written issue passes every check, a one-liner fails most of them with useful tips
- [ ] A bad URL or a rate limit shows a message, not a broken page
- [ ] Works at 375 px wide and with the keyboard only`,
};

// The "Before" example from docs/writing-issues.md.
const oneLiner = {
  labels: [],
  assignee: null,
  body: "Improve the search page when there are no results.",
};

const okKeys = (issue) => [...api().checkIssue(issue).filter((c) => c.ok).map((c) => c.key)];

test("a well-written issue passes every check", () => {
  assert.deepEqual(okKeys(ready), ["label", "unassigned", "location", "done", "claim", "detail"]);
});

test("a thorough issue without claim instructions flags only that one tip", () => {
  assert.deepEqual(okKeys(fairlyDetailed), ["label", "unassigned", "location", "done", "detail"]);
});

test("a detailed issue with no newcomer label and no claim instruction flags both", () => {
  assert.deepEqual(okKeys(detailedButUnlabelled), ["unassigned", "location", "done", "detail"]);
});

test("a one-liner fails most checks with tips", () => {
  assert.deepEqual(okKeys(oneLiner), ["unassigned"]);
  const failed = [...api().checkIssue(oneLiner).filter((c) => !c.ok).map((c) => c.key)];
  assert.deepEqual(failed, ["label", "location", "done", "claim", "detail"]);
  const en = english();
  for (const key of failed) assert.ok(en[`badge.checkTip${key[0].toUpperCase()}${key.slice(1)}`], key);
});

test("newcomer labels match whatever case the project uses", () => {
  assert.deepEqual(okKeys({ ...ready, labels: [{ name: "GOOD FIRST ISSUE" }] }), okKeys(ready));
});

test("an assigned issue fails the unassigned check", () => {
  assert.deepEqual(okKeys({ ...ready, assignee: { login: "someone" } }), ["label", "location", "done", "claim", "detail"]);
  assert.deepEqual(okKeys({ ...ready, assignees: [{ login: "someone" }] }), ["label", "location", "done", "claim", "detail"]);
});

test("the six checks carry no score", () => {
  const out = api().checkIssue(oneLiner);
  assert.equal(out.length, 6);
  assert.ok(out.every((check) => typeof check.ok === "boolean" && !("score" in check)));
});

test("parses GitHub issue URLs and rejects anything else", () => {
  const { parseIssueUrl } = api();
  assert.deepEqual({ ...parseIssueUrl("https://github.com/TanbirRamim/open-source-radar/issues/1059") }, {
    owner: "TanbirRamim", repo: "open-source-radar", number: "1059",
  });
  assert.deepEqual({ ...parseIssueUrl("  https://www.github.com/Owner/Repo.Issues/issues/42/?utm=1#top  ") }, {
    owner: "Owner", repo: "Repo.Issues", number: "42",
  });
  assert.equal(parseIssueUrl("https://github.com/owner/repo/pull/42"), null);
  assert.equal(parseIssueUrl("https://github.com/owner/repo"), null);
  assert.equal(parseIssueUrl("https://example.com/owner/repo/issues/42"), null);
  assert.equal(parseIssueUrl("owner/repo#42"), null);
  assert.equal(parseIssueUrl(""), null);
});

test("fetchIssue handles rate limits, missing issues, pull requests and bad URLs", async () => {
  const { fetchIssue } = api();
  const url = "https://github.com/owner/repo/issues/7";
  const response = (status, body = {}, headers = {}) => ({
    ok: status >= 200 && status < 300, status, json: async () => body,
    headers: { get: (name) => headers[name.toLowerCase()] ?? null },
  });
  assert.equal((await fetchIssue("nope", async () => response(200))).kind, "invalid");
  assert.equal((await fetchIssue(url, async () => response(429))).kind, "rate-limit");
  assert.equal((await fetchIssue(url, async () => response(403, {}, { "x-ratelimit-remaining": "0" }))).kind, "rate-limit");
  assert.equal((await fetchIssue(url, async () => response(403, { message: "API rate limit exceeded for 1.2.3.4." }))).kind, "rate-limit");
  assert.equal((await fetchIssue(url, async () => response(403, { message: "Repository access blocked" }))).kind, "error");
  assert.equal((await fetchIssue(url, async () => response(404))).kind, "missing");
  assert.equal((await fetchIssue(url, async () => response(200, { title: "PR", pull_request: {} }))).kind, "pull-request");
  assert.equal((await fetchIssue(url, async () => { throw new Error("offline"); })).kind, "error");
  const good = await fetchIssue(url, async (endpoint) => {
    assert.equal(endpoint, "https://api.github.com/repos/owner/repo/issues/7");
    return response(200, { title: "A real issue", labels: [], body: "Hello" });
  });
  assert.equal(good.kind, "ok");
  assert.equal(good.issue.title, "A real issue");
  assert.deepEqual({ ...good.parsed }, { owner: "owner", repo: "repo", number: "7" });
});

test("the badge page wires the English-only checker and every badge.* key it uses exists", () => {
  const en = english();
  assert.ok(html.indexOf("i18n.js") < html.indexOf("badge.js"));
  assert.ok(html.indexOf("badge.js") < html.indexOf("issue-check.js"));
  assert.match(html, /<script src="\.\.\/assets\/issue-check\.js" defer><\/script>/);
  assert.match(html, /<section class="badge-check" lang="en" aria-labelledby="issue-check-title">/);
  for (const id of ["issue-check-url", "issue-check-run", "issue-check-status", "issue-check-list"]) {
    assert.ok(html.includes(`id="${id}"`), id);
  }
  for (const [, key] of source.matchAll(/t\("(badge\.[\w.]+)"\)/g)) assert.ok(Object.hasOwn(en, key), key);
  for (const key of [
    "badge.checkLabel", "badge.checkUnassigned", "badge.checkLocation", "badge.checkDone",
    "badge.checkClaim", "badge.checkDetail", "badge.checkTipLabel", "badge.checkTipUnassigned",
    "badge.checkTipLocation", "badge.checkTipDone", "badge.checkTipClaim", "badge.checkTipDetail",
    "badge.checkInvalid", "badge.checkRateLimit", "badge.checkMissing", "badge.checkError",
  ]) assert.ok(Object.hasOwn(en, key), key);
  // The new section is English-only like .badge-cards, so it adds no keys other locales must translate.
  assert.doesNotMatch(html, /data-i18n="badge\./);
});

function fakeDom() {
  const make = (tag = "div") => ({
    tag, children: [], hidden: false, disabled: false, textContent: "", innerHTML: "", className: "",
    style: {}, listeners: {}, attrs: {},
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    addEventListener(type, fn) { this.listeners[type] = fn; },
    setAttribute(name, value) { this.attrs[name] = value; },
    removeAttribute(name) { delete this.attrs[name]; },
  });
  const elements = {
    "issue-check-url": make("input"), "issue-check-run": make("button"),
    "issue-check-status": make("p"), "issue-check-list": make("ul"),
  };
  const document = {
    getElementById: (id) => elements[id] ?? null,
    createElement: make,
    querySelectorAll: () => [],
    documentElement: { dataset: {} },
  };
  return { elements, document };
}

test("the DOM renders ticks and tips with no score, and handles rate limits and bad URLs", async () => {
  const { elements, document } = fakeDom();
  const context = {
    window: {}, document, URL, URLSearchParams,
    navigator: { languages: ["en"] }, localStorage: { getItem: () => null }, Intl,
    fetch: async () => ({
      ok: true, status: 200, json: async () => ({ title: "A one-liner", ...oneLiner }),
      headers: { get: () => null },
    }),
  };
  vm.runInNewContext(`${i18n}\n;\n${source}`, context);
  elements["issue-check-url"].value = "https://github.com/owner/repo/issues/7";
  await elements["issue-check-run"].listeners.click();
  assert.equal(elements["issue-check-list"].hidden, false);
  assert.equal(elements["issue-check-list"].children.length, 6);
  const passing = elements["issue-check-list"].children.filter((row) => row.className.includes("is-ok"));
  const tips = elements["issue-check-list"].children.filter((row) => row.className.includes("is-tip"));
  assert.equal(passing.length, 1);
  assert.equal(tips.length, 5);
  assert.ok(tips.every((row) => row.children[2].children[1].textContent.length > 10));
  assert.equal(elements["issue-check-status"].textContent, "What a newcomer will find in owner/repo#7:");

  // Keyboard-only Enter runs the same check.
  elements["issue-check-list"].replaceChildren();
  await elements["issue-check-url"].listeners.keydown({ key: "Enter", preventDefault() {} });
  assert.equal(elements["issue-check-list"].children.length, 6);

  // A rate limit shows a plain message, not a broken page.
  context.fetch = async () => ({ ok: false, status: 429, headers: { get: () => "0" } });
  await elements["issue-check-run"].listeners.click();
  assert.equal(elements["issue-check-list"].hidden, true);
  assert.match(elements["issue-check-status"].textContent, /rate limited/);
  assert.equal(elements["issue-check-run"].disabled, false);

  // A bad URL is rejected before any request.
  elements["issue-check-url"].value = "not a url";
  await elements["issue-check-run"].listeners.click();
  assert.match(elements["issue-check-status"].textContent, /doesn't look like a GitHub issue URL/);
});

test("the English HTML matches the badge.check messages for no-JS readers", () => {
  const en = english();
  const squash = (text) => text.replace(/\s+/g, " ").trim();
  for (const match of html.matchAll(/<(\w+)[^>]*data-i18n="(badge\.[\w.]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
    assert.equal(squash(match[3]), squash(en[match[2]]), match[2]);
  }
  assert.equal(
    squash(html.match(/<h2 id="issue-check-title">([\s\S]*?)<\/h2>/)[1]),
    squash(en["badge.checkTitle"]),
  );
  assert.equal(
    squash(html.match(/<section class="badge-check"[\s\S]*?<p>([\s\S]*?)<\/p>/)[1]),
    squash(en["badge.checkIntro"]),
  );
  assert.equal(html.match(/placeholder="([^"]+)"/g).at(-1), `placeholder="${en["badge.checkPlaceholder"]}"`);
});
