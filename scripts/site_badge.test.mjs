import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const html = read("../site/badge/index.html");
const svg = read("../site/assets/listed.svg");
const script = read("../site/assets/badge.js");
const i18n = i18nSource();

function badgeApi() {
  const window = {};
  vm.runInNewContext(script, { window, URLSearchParams });
  return window.RadarBadge;
}
// Snippets use badge.js's own site constant, so a move of the site changes it in one place.
const SITE = badgeApi().SITE;

function messages() {
  const window = {};
  const document = { querySelectorAll: () => [], getElementById: () => null, documentElement: {} };
  const navigator = { languages: ["en"] };
  vm.runInNewContext(i18n, { window, document, navigator, localStorage: { getItem: () => null }, Intl });
  return window.RadarI18n.messages;
}

// The same fill-in as RadarI18n.t, over the English table.
const english = messages().en;
const t = (key, values = {}) => english[key].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);

const index = {
  generated_at: "2026-12-25T13:06:04+00:00",
  min_prs: 10,
  projects: {
    "rust-lang/rust": { name: "rust-lang/rust", score: 87, reason: null, prs: 24, capped: false },
    "owner/new-tool": { name: "Owner/New-Tool", score: null, reason: "few", prs: 4, capped: false },
    "big/busy": { name: "big/busy", score: null, reason: "capped", prs: 30, capped: true },
    "no/stats": { name: "no/stats", score: null, reason: "no_data", prs: null, capped: false },
    "zero/score": { name: "zero/score", score: 0, reason: null, prs: 12, capped: false },
    "no/merges": { name: "No/Merges", score: null, reason: "none_merged", prs: 38, capped: false },
    "old/rules": { name: "old/rules", score: null, reason: "pending", prs: null, capped: false },
    // golang/go: a bot closes each pull request once the change has landed through Gerrit.
    "lands/elsewhere": { name: "lands/elsewhere", score: null, reason: "lands_elsewhere", prs: 99, capped: true },
    // hackforla/website: only the team can open pull requests, so nobody outside it opened one.
    "team/only": { name: "team/only", score: null, reason: "team", prs: 0, capped: false },
    // jenkins-x/jx: 21 of 22 merged, all from one account.
    "one/regular": { name: "one/regular", score: null, reason: "few_authors", prs: 22, authors: 1, capped: false },
  },
};

test("parses owner/name and github.com URLs, rejects anything else", () => {
  const { parseRepo } = badgeApi();
  assert.equal(parseRepo(" rust-lang/rust "), "rust-lang/rust");
  assert.equal(parseRepo("https://github.com/microsoft/vscode.git"), "microsoft/vscode");
  assert.equal(parseRepo("github.com/owner/name/"), "owner/name");
  assert.equal(parseRepo("just-a-name"), "");
  assert.equal(parseRepo("a/b/c"), "");
  // GitHub doesn't allow "." or ".." as a repository name.
  assert.equal(parseRepo("owner/.."), "");
  assert.equal(parseRepo("owner/."), "");
  assert.equal(parseRepo("owner/.github"), "owner/.github");
  assert.equal(parseRepo('x/"><script>'), "");
});

test("snippets link to Radar filtered to the repository", () => {
  const { snippets, IMAGE } = badgeApi();
  const s = snippets("owner/name");
  assert.equal(s.link, `${SITE}?repo=owner%2Fname`);
  assert.equal(s.markdown, `[![Listed on Open Source Radar](${IMAGE})](${s.link})`);
  assert.equal(s.html, `<a href="${s.link}"><img src="${IMAGE}" alt="Listed on Open Source Radar"></a>`);
  assert.equal(snippets("").link, SITE);
});

test("project snippets use the project's own badge and link to its score", () => {
  const { snippets } = badgeApi();
  const s = snippets("Owner/New-Tool", { project: true });
  assert.equal(s.image, `${SITE}badges/owner/new-tool.svg`);
  assert.equal(s.link, `${SITE}welcoming/?repo=Owner%2FNew-Tool`);
  assert.equal(s.markdown, `[![Open Source Radar welcomeness score](${s.image})](${s.link})`);
  assert.equal(s.html, `<a href="${s.link}"><img src="${s.image}" alt="Open Source Radar welcomeness score"></a>`);
  // Without a repository there is no project badge to point at, so it stays the plain one.
  assert.deepEqual({ ...snippets("", { project: true }) }, { ...snippets("") });
});

test("badge URLs are lowercase, so any spelling of a name finds the same file", () => {
  const { badgeUrl } = badgeApi();
  assert.equal(badgeUrl("Rust-Lang/Rust"), `${SITE}badges/rust-lang/rust.svg`);
  assert.equal(badgeUrl("Owner/My.Repo_2", "../"), "../badges/owner/my.repo_2.svg");
  // Pages leaves out dot files, so a name starting with a dot gets "~" (badge_file() in radar.py).
  assert.equal(badgeUrl("Owner/.github"), `${SITE}badges/owner/~.github.svg`);
});

test("lookup finds listed projects case-insensitively and keeps GitHub's spelling", () => {
  const { lookup } = badgeApi();
  assert.deepEqual(
    { ...lookup(index, "RUST-LANG/Rust") },
    { state: "scored", canonical: "rust-lang/rust", project: true, scored: true, score: 87, reason: null, capped: false, prs: 24, authors: null },
  );
  assert.deepEqual(
    { ...lookup(index, "owner/new-tool") },
    { state: "listed", canonical: "Owner/New-Tool", project: true, scored: false, score: null, reason: "few", capped: false, prs: 4, authors: null },
  );
  assert.equal(lookup(index, "big/busy").capped, true);
  assert.equal(lookup(index, "no/stats").prs, null);
  assert.equal(lookup(index, "one/regular").authors, 1);
  // Only a whole number counts: a broken file must not put its own words in the sentence.
  assert.equal(lookup({ projects: { "a/b": { name: "a/b", reason: "few_authors", authors: "<b>" } } }, "a/b").authors, null);
  // A score of 0 is still a score.
  assert.equal(lookup(index, "zero/score").state, "scored");
  assert.equal(lookup(index, "zero/score").score, 0);
});

test("lookup falls back to the plain badge when a project isn't listed or the list is missing", () => {
  const { lookup } = badgeApi();
  assert.deepEqual(
    { ...lookup(index, "someone/else") },
    { state: "unlisted", canonical: "someone/else", project: false, scored: false, score: null, reason: null, capped: false, prs: null, authors: null },
  );
  assert.equal(lookup(null, "rust-lang/rust").state, "unknown");
  assert.equal(lookup(null, "rust-lang/rust").project, false);
  assert.equal(lookup({ projects: "nope" }, "rust-lang/rust").state, "unknown");
  assert.equal(lookup(index, "").state, "empty");
  // Names that collide with Object.prototype members are just unlisted.
  assert.equal(lookup(index, "constructor/prototype").state, "unlisted");
  // A broken name in the file doesn't leak into the snippet; the typed name is used instead.
  assert.equal(lookup({ projects: { "a/b": { name: "<b>", score: 5 } } }, "A/B").canonical, "A/B");
});

test("the status line explains each lookup result", () => {
  const { lookup, statusText, minPrs, minAuthors } = badgeApi();
  const scored = statusText(lookup(index, "rust-lang/rust"), t, minPrs(index));
  assert.equal(scored, "rust-lang/rust scores 87 out of 100 right now. The badge links to its score and open issues on Radar.");
  // Too few outside PRs: say how many it had against the minimum.
  const few = statusText(lookup(index, "owner/new-tool"), t, minPrs(index));
  assert.match(few, /^Radar lists Owner\/New-Tool but can't score it yet/);
  assert.match(few, /at least 10 pull requests from outside contributors in the last 90 days, and it had 4\.$/);
  // Too busy to read in full: a score won't come with more PRs, so don't promise one.
  const busy = statusText(lookup(index, "big/busy"), t, minPrs(index));
  assert.match(busy, /^Radar lists big\/busy but doesn't score it/);
  assert.match(busy, /It gets more pull requests in 90 days than Radar reads for one project\.$/);
  // No count of pull requests is given for a partial read: it would read as a rate.
  assert.doesNotMatch(busy, /\d+ (?:or more )?pull requests|\d+ of /);
  // Changes land outside GitHub's merge button: say so, and that it is no verdict.
  const elsewhere = statusText(lookup(index, "lands/elsewhere"), t, minPrs(index), minAuthors(index));
  assert.match(elsewhere, /^Radar lists lands\/elsewhere but can't score it/);
  assert.match(elsewhere, /can land there without GitHub's merge button/);
  assert.doesNotMatch(elsewhere, /none|\d/i);
  // Pull requests from the team only: not "it had 0, it needs 10", which no newcomer can change.
  const team = statusText(lookup(index, "team/only"), t, minPrs(index), minAuthors(index));
  assert.equal(team, "Radar lists team/only but doesn't score it, so its badge says “listed”. Only its own team can open pull requests there, so there are none from outside to count.");
  // Every merge came from one or two people: say how many, against the minimum.
  const regular = statusText(lookup(index, "one/regular"), t, minPrs(index), minAuthors(index));
  assert.match(regular, /^Radar lists one\/regular but can't score it yet/);
  assert.match(regular, /merged pull requests from at least 3 outside contributors in the last 90 days, and it had them from 1\.$/);
  // An index from before the author count falls back to the general sentence.
  const older = { projects: { "one/regular": { ...index.projects["one/regular"], authors: undefined } } };
  assert.equal(statusText(lookup(older, "one/regular"), t), t("listed.statusListed", { repo: "one/regular" }));
  // Outside PRs, but none merged: no score, and the badge says why without promising one.
  const none = statusText(lookup(index, "no/merges"), t, minPrs(index));
  assert.match(none, /^Radar lists No\/Merges but doesn't score it/);
  assert.match(none, /None of the 38 pull requests outside contributors opened there in the last 90 days got merged\.$/);
  // No PR numbers at all, or numbers waiting to be counted again: the general explanation.
  const general = statusText(lookup(index, "no/stats"), t, minPrs(index));
  assert.match(general, /^Radar lists no\/stats but has no score for it right now/);
  assert.equal(statusText(lookup(index, "old/rules"), t, minPrs(index)), general.replace("no/stats", "old/rules"));
  assert.match(statusText(lookup(index, "someone/else"), t), /^someone\/else isn't listed on Radar right now/);
  assert.match(statusText(lookup(null, "rust-lang/rust"), t), /^Couldn't check Radar's list/);
  assert.equal(statusText(lookup(index, ""), t), english["listed.statusEmpty"]);
  for (const text of [scored, few, busy, elsewhere, regular, none, general]) assert.doesNotMatch(text, /\{\w+\}/);
});

test("minPrs reads the minimum from projects.json and defaults to 10", () => {
  const { minPrs } = badgeApi();
  assert.equal(minPrs({ min_prs: 12 }), 12);
  assert.equal(minPrs({ min_prs: "12" }), 10);
  assert.equal(minPrs({ min_prs: 0 }), 10);
  assert.equal(minPrs(null), 10);
  assert.equal(minPrs(undefined), 10);
});

test("minAuthors reads the minimum from projects.json and defaults to 3", () => {
  const { minAuthors } = badgeApi();
  assert.equal(minAuthors({ min_authors: 4 }), 4);
  assert.equal(minAuthors({ min_authors: "4" }), 3);
  assert.equal(minAuthors({ min_authors: 0 }), 3);
  assert.equal(minAuthors(null), 3);
  // The same number as WELCOME_MIN_AUTHORS in scripts/radar.py.
  assert.equal(Number(read("radar.py").match(/^WELCOME_MIN_AUTHORS = (\d+)$/m)[1]), 3);
  // The page passes what the index says on to the status line.
  assert.ok(read("../site/assets/badge.js").includes("setStatus(statusText(result, t, minPrs(index), minAuthors(index)));"));
});

test("badge image is a flat static SVG", () => {
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  assert.doesNotMatch(svg, /Gradient|<script/i);
  assert.match(svg, /<title>Open Source Radar: listed<\/title>/);
});

test("page loads i18n before badge.js and has both copy buttons", () => {
  assert.ok(html.indexOf("i18n.js") < html.indexOf("badge.js"));
  assert.deepEqual([...html.matchAll(/data-copy="(\w+)"/g)].map((m) => m[1]), ["markdown", "html"]);
});

test("the preview reserves the badge height and announces the status politely", () => {
  assert.match(html, /<img id="badge-image" src="\.\.\/assets\/listed\.svg" width="178" height="20"/);
  assert.match(html, /<p id="badge-status" class="badge-status" aria-live="polite"/);
  assert.match(html, /<a href="\.\.\/welcoming\/">How the score works and what raises it<\/a>/);
});

test("the page's English text matches the English messages", () => {
  const squash = (text) => text.replace(/\s+/g, " ").trim();
  for (const match of html.matchAll(/<(\w+)[^>]*data-i18n(-html)?="([^"]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
    assert.equal(squash(match[4]), squash(english[match[3]]), match[3]);
  }
});

test("every page key exists in all locales, so the page never falls back to English", () => {
  const all = messages();
  // The shared chrome (header, What next, footer) is left out: i18n.js translates it key by key, with
  // English for a key a locale lacks, so it never decides whether the page itself falls back.
  const page = html.replace(/<!-- chrome:(head|header|next|footer)\b[\s\S]*?<!-- \/chrome:\1 -->/g, "");
  const keys = [...page.matchAll(/data-i18n(?:-html)?="([^"]+)"/g)].map((m) => m[1]);
  keys.push(
    "listed.copied", "listed.checking", "listed.statusEmpty", "listed.statusScored",
    "listed.statusListed", "listed.statusFew", "listed.statusNoMerges", "listed.statusBusy", "listed.statusNotListed",
    "listed.statusUnknown", "listed.statusElsewhere", "listed.statusFewAuthors", "listed.statusTeam",
  );
  // Every status key badge.js can show has to be on that list too.
  for (const [, key] of script.matchAll(/t\("(listed\.[\w.]+)"/g)) assert.ok(keys.includes(key), key);
  assert.equal(Object.keys(all).length, 17);
  for (const [locale, table] of Object.entries(all)) {
    for (const key of keys) assert.ok(Object.hasOwn(table, key), `${locale} misses ${key}`);
  }
});

test("every locale translates the badge page's sentences, so no page shows two languages", () => {
  const all = messages();
  const sentences = Object.keys(all.en).filter((key) => /^listed\.(scoreIntro|checking|status)/.test(key));
  assert.equal(sentences.length, 13);
  for (const [locale, table] of Object.entries(all)) {
    if (locale === "en") continue;
    for (const key of sentences) {
      assert.notEqual(table[key], all.en[key], `${locale} has ${key} in English`);
      const placeholders = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
      assert.deepEqual(placeholders(table[key]), placeholders(all.en[key]), `${locale} ${key}`);
    }
    assert.match(table["listed.scoreIntro"], /<a href="\.\.\/welcoming\/">[^<]+<\/a>/, locale);
  }
});

test("snippets use the public address from SITE_URL in scripts/radar.py", () => {
  const { SITE, IMAGE } = badgeApi();
  const siteUrl = read("radar.py").match(/^SITE_URL = "([^"]+)"$/m)[1];
  assert.equal(SITE, siteUrl);
  assert.equal(IMAGE, `${siteUrl}assets/listed.svg`);
});

test("the preview links on the page stay on the address they were opened from", async () => {
  const elements = {};
  for (const id of ["badge-repo", "badge-hint", "badge-status", "badge-markdown", "badge-html", "badge-preview", "badge-image"]) {
    elements[id] = {
      id, value: "", hidden: false, href: "", src: "", alt: "", textContent: "", style: {},
      addEventListener() {}, getAttribute(name) { return this[name] || null; }, removeAttribute() {},
    };
  }
  const document = { getElementById: (id) => elements[id] ?? null, querySelectorAll: () => [] };
  const window = { addEventListener() {} };
  const fetch = async () => ({ ok: true, json: async () => index });
  const context = { window, document, location: { search: "?repo=rust-lang/rust" }, URLSearchParams, fetch, setTimeout, clearTimeout };
  vm.runInNewContext(script, context);
  // Before projects.json is in, the page shows the plain badge, which links to Radar filtered to the repository.
  const plain = elements["badge-preview"].href;
  assert.equal(plain, "../?repo=rust-lang%2Frust");
  assert.ok(elements["badge-markdown"].value.endsWith(`(${SITE}?repo=rust-lang%2Frust)`));
  // Once it's in, a listed project gets its own badge, which links to its score on /welcoming/.
  for (let i = 0; i < 5 && elements["badge-preview"].href === plain; i++) await new Promise((r) => setTimeout(r, 0));
  const project = elements["badge-preview"].href;
  assert.equal(project, "../welcoming/?repo=rust-lang%2Frust");
  assert.ok(elements["badge-markdown"].value.endsWith(`(${SITE}welcoming/?repo=rust-lang%2Frust)`));
  // From /badge/ the relative links resolve on whichever address serves the site.
  for (const root of [SITE, "https://octocat.github.io/open-source-radar/"]) {
    assert.equal(new URL(plain, `${root}badge/`).href, `${root}?repo=rust-lang%2Frust`);
    assert.equal(new URL(project, `${root}badge/`).href, `${root}welcoming/?repo=rust-lang%2Frust`);
  }
});

test("the sentence about ?repo= is written again when the reader's language comes in late", async () => {
  const elements = {};
  const element = (id) => (elements[id] ??= { id, value: "", hidden: false, textContent: "", style: {}, addEventListener() {}, getAttribute(name) { return this[name] || null; }, removeAttribute() {} });
  const listeners = {};
  const document = { getElementById: element, querySelectorAll: () => [], addEventListener: (type, listener) => { listeners[type] = listener; } };
  let locale = "English";
  const window = { addEventListener() {}, RadarI18n: { t: (key) => `${locale}: ${key}` } };
  const fetch = async () => ({ ok: true, json: async () => index });
  vm.runInNewContext(script, { window, document, location: { search: "?repo=rust-lang/rust" }, URLSearchParams, fetch, setTimeout, clearTimeout });
  for (let i = 0; i < 5; i++) await new Promise((resolve) => setTimeout(resolve, 0));
  const key = elements["badge-status"].textContent.match(/^English: (listed\.status\w+)$/)?.[1];
  assert.ok(key && key !== "listed.statusEmpty", "the project list was there first");
  locale = "Hindi";
  listeners["radar:i18n-ready"]();
  assert.equal(elements["badge-status"].textContent, `Hindi: ${key}`);
});

test("the What next rows follow the typed repository", () => {
  const { withRepo } = badgeApi();
  assert.equal(withRepo("../", "Owner/Repo"), "../?repo=Owner%2FRepo");
  assert.equal(withRepo("../welcoming/", "a/b"), "../welcoming/?repo=a%2Fb");
  assert.equal(withRepo("../welcoming/?repo=a%2Fb", ""), "../welcoming/");
  const next = html.match(/<!-- chrome:next kind=badge -->([\s\S]*?)<!-- \/chrome:next -->/)[1];
  assert.match(next, /<li[^>]*data-dest="preview"[^>]*><a href="\.\.\/issues\/"/);
  assert.match(script, /querySelectorAll\('\[data-dest="preview"\] a, \[data-dest="score"\] a'\)/);
});
