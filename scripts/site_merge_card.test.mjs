import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const script = read("../site/assets/merge-card.js");

function api() {
  const window = {};
  vm.runInNewContext(script, { window });
  return window.RadarMergeCard;
}
const card = api();
// Values made inside the vm context have their own Array and Object, so compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));

test("parsePr reads pull request links in the shapes people paste", () => {
  for (const input of [
    "https://github.com/acme/widget/pull/42",
    "github.com/acme/widget/pull/42/files",
    "https://github.com/acme/widget/pull/42?tab=commits#discussion",
    "acme/widget#42",
    "acme/widget/42",
  ]) {
    const pr = card.parsePr(input);
    assert.ok(pr, input);
    assert.equal(pr.repo, "acme/widget");
    assert.equal(pr.number, 42);
    assert.equal(pr.url, "https://github.com/acme/widget/pull/42");
  }
  for (const input of ["", "acme", "https://github.com/acme/widget", "acme/../42", "acme/widget/pull/0", "https://evil.test/acme/widget/pull/1"]) {
    assert.equal(card.parsePr(input), null, input);
  }
});

test("ordinal and formatDay", () => {
  assert.deepEqual([1, 2, 3, 4, 11, 12, 13, 21, 22, 101, 111].map((n) => card.ordinal(n)),
    ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "101st", "111th"]);
  assert.equal(card.formatDay("2026-12-03T23:30:00Z"), "3 Dec 2026");
});

test("the card says first only when GitHub shows no earlier merged pull request", () => {
  const ids = (w) => plain(w.map((x) => x.id));
  assert.deepEqual(ids(card.wordings({ earlier: 0, own: false })), ["first", "merged"]);
  // The search leaves out the author's own repositories, so the wording says "to open source".
  assert.equal(card.wordings({ earlier: 0, own: false })[0].text, "My first merged pull request to open source");
  assert.equal(card.wordings({ earlier: 4, own: false })[0].text, "My 5th merged pull request to open source");
  assert.deepEqual(ids(card.wordings({ earlier: 0, own: true })), ["merged"]);
  assert.deepEqual(ids(card.wordings({ earlier: null, own: false })), ["merged"]);
  assert.deepEqual(ids(card.wordings({ earlier: undefined, own: false })), ["merged"]);
  assert.deepEqual(ids(card.wordings({ earlier: -1, own: false })), ["merged"]);
  for (const earlier of [0, 3, null]) {
    assert.ok(card.wordings({ earlier, own: false }).some((w) => w.text === "A merged pull request"));
  }
});

test("the search asks for earlier merged pull requests outside the author's own repositories", () => {
  const url = new URL(card.earlierSearchUrl("octocat", "2026-12-03T10:00:00Z"));
  assert.equal(url.origin + url.pathname, "https://api.github.com/search/issues");
  assert.equal(url.searchParams.get("q"), "is:pr is:merged author:octocat -user:octocat merged:<2026-12-03T10:00:00+00:00");
});

test("share link and file name", () => {
  const pr = card.parsePr("acme/widget#42");
  assert.equal(card.shareUrl(pr), "https://radar.tanbirramim.com/first-pr/?pr=acme/widget/42#card");
  assert.equal(card.parsePr(new URL(card.shareUrl(pr)).searchParams.get("pr")).key, "acme/widget/42");
  assert.equal(card.fileName(pr), "merged-acme-widget-42.png");
  assert.equal(card.blipAngle(42), card.blipAngle(42));
});

test("failure tells the rate limit apart from a missing pull request", () => {
  assert.deepEqual(plain(card.failure(403, { "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1800000000" })),
    { kind: "rate", reset: 1800000000000 });
  assert.equal(card.failure(429).kind, "rate");
  assert.equal(card.failure(403, {}, "API rate limit exceeded").kind, "rate");
  assert.equal(card.failure(404).kind, "missing");
  assert.deepEqual(plain(card.failure(500)), { kind: "failed", status: 500 });
});

test("trackedPrs lists tracker entries with a pull request, merged first", () => {
  const out = card.trackedPrs({
    a: { pr: "https://github.com/z/z/pull/1", title: "Open one", status: "pr-open" },
    b: { pr: "https://github.com/a/a/pull/2", title: "Merged one", status: "merged" },
    c: { title: "No PR yet" },
    d: { pr: "https://github.com/a/a/pull/2", status: "merged" },
    e: null,
  });
  assert.deepEqual(plain(out.map((p) => [p.key, p.merged])), [["a/a/2", true], ["z/z/1", false]]);
  assert.equal(card.trackedPrs(null).length, 0);
});

test("only lookups that can't change any more are kept for the tab", () => {
  assert.equal(card.cacheable({ state: "open" }), false);
  assert.equal(card.cacheable({ state: "closed" }), true);
  assert.equal(card.cacheable({ state: "merged", earlier: 2, own: false }), true);
  assert.equal(card.cacheable({ state: "merged", earlier: null, own: false }), false);
  assert.equal(card.cacheable({ state: "merged", earlier: null, own: true }), true);
  assert.equal(card.cacheable(null), false);
});

test("a long repository name is shortened, never the pull request number", () => {
  const fits = (text) => text.length <= 30;
  assert.equal(card.repoLine("acme/widget", 88, fits), "acme/widget #88");
  const long = card.repoLine("org/a-very-long-repository-name-for-testing", 88, fits);
  assert.ok(long.endsWith("… #88"), long);
  assert.ok(fits(long), long);
});

test("both pages carry the card form, the color choice and load the script", () => {
  for (const page of ["../site/first-pr/index.html", "../site/contributor/index.html"]) {
    const html = read(page);
    assert.match(html, /id="mc-theme"[\s\S]*value="light"[\s\S]*value="dark"/);
    assert.match(html, /<section[^>]*class="[^"]*merge-card[^"]*"[^>]*id="card"|id="card"[^>]*class="[^"]*merge-card/);
    assert.match(html, /assets\/merge-card\.js/);
  }
  // One primary button per view: on /contributor/ the "Show" form comes first.
  assert.match(read("../site/contributor/index.html"), /class="btn btn-quiet" type="submit">Make my card</);
});

test("the card is drawn from the light or dark palette, with the address clear of the rings", () => {
  assert.match(script, /PALETTES = \{\s*light:[^}]*"#FBFAF8"[^}]*\},\s*dark:[^}]*"#131311"/);
  assert.match(script, /fillText\("radar\.tanbirramim\.com", W - 64, 73\)/);
  assert.match(script, /status\.classList\.toggle\("is-error"/);
});
