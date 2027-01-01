// /stories/ and /community/ (scripts/pages/stories.py and community.py). Both are generated, so run
// `python scripts/radar.py render` first (CI does). These tests read the static HTML a reader gets before
// any script runs: it must already be complete, in English, with no raw keys and no empty sections.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const ROOT = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, ROOT), "utf8");
const PAGES = { stories: read("site/stories/index.html"), community: read("site/community/index.html") };

function englishMessages() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m.en;
}
const EN = englishMessages();

const decode = (text) => text
  .replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
  .replace(/&amp;/g, "&");

// The page's own content: <main> without the stamped "What next" block.
function content(html) {
  const main = html.match(/<main[\s\S]*?<\/main>/)?.[0] ?? "";
  return main.replace(/<!-- chrome:next[\s\S]*?<!-- \/chrome:next -->/, "");
}

function visibleText(html) {
  return decode(html.replace(/<script[\s\S]*?<\/script>/g, " ").replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ");
}

for (const [slug, html] of Object.entries(PAGES)) {
  const main = content(html);
  const head = html.split("</head>")[0];

  test(`${slug}: loads only its own styles, strings and data`, () => {
    assert.match(head, new RegExp(`assets/css/${slug}\\.css`));
    assert.match(head, new RegExp(`assets/i18n/pages/${slug}\\.js`));
    assert.doesNotMatch(html, /issues\.json|assets\/app\.js/);
    assert.doesNotMatch(html, /fonts\.googleapis|fonts\.gstatic/);
  });

  test(`${slug}: every keyed text matches its English string, so nothing changes or breaks when i18n.js runs`, () => {
    const keyed = [...main.matchAll(/<(\w+)\b([^>]*?)\sdata-i18n="([^"]+)"([^>]*)>([^<]*)<\/\1>/g)];
    assert.equal(keyed.length, [...main.matchAll(/\sdata-i18n="/g)].length, "every data-i18n element holds plain text");
    assert.ok(keyed.length > 10, "the page is wired to i18n");
    for (const [, , before, key, after, text] of keyed) {
      assert.ok(Object.hasOwn(EN, key), `English string for ${key}`);
      const raw = (before + after).match(/data-i18n-values='([^']*)'/)?.[1];
      const values = raw ? JSON.parse(decode(raw)) : {};
      const expected = EN[key].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
      assert.equal(decode(text), expected, key);
      assert.doesNotMatch(expected, /\{\w+\}/, `${key} has a value for every placeholder`);
    }
  });

  test(`${slug}: no raw keys, placeholders or empty sections in the static HTML`, () => {
    const text = visibleText(main);
    assert.doesNotMatch(text, /\b(?:stories|community|scaffold|nav|home|go)\.[a-zA-Z]+\b/, "no raw i18n key");
    assert.doesNotMatch(text, /\b(?:TODO|TBD|lorem ipsum|content goes here|undefined|NaN|null)\b/i);
    assert.doesNotMatch(text, /\{\w+\}/, "no unfilled {placeholder}");
    assert.doesNotMatch(text, /This page is on its way/, "the scaffold is gone");
    assert.doesNotMatch(text, /—/, "no em dash");
    const sections = [...main.matchAll(/<section\b[\s\S]*?<\/section>/g)];
    assert.ok(sections.length >= 2);
    for (const [section] of sections) assert.ok(visibleText(section).trim().length > 40, "section has content");
  });
}

test("the English strings of both pages have no em dash", () => {
  for (const [key, value] of Object.entries(EN)) {
    if (/^(stories|community)\./.test(key)) assert.doesNotMatch(value, /—/, key);
  }
});

// ---- Stories ----

test("stories: every story is listed, with the original linked and quotes under 15 words", () => {
  const data = JSON.parse(read("data/stories.json"));
  const html = PAGES.stories;
  assert.equal([...html.matchAll(/<li class="st-story"/g)].length, data.stories.length);
  for (const story of data.stories) {
    const item = html.split('<li class="st-story"').find((part) => part.startsWith(` id="${story.id}"`));
    assert.ok(item, story.id);
    assert.ok(item.includes(story.story_url.replace(/&/g, "&amp;")), `${story.id} links its source`);
    const quote = item.match(/<blockquote class="st-quote"><p>“([^”]*)”/)?.[1];
    if (quote) assert.ok(decode(quote).split(/\s+/).length < 15, `${story.id} quote is short`);
  }
});

test("stories: filters and the fold need the script, so the list works without it", () => {
  const html = PAGES.stories;
  assert.match(html, /<div class="st-filters">/);
  assert.match(readFileSync(new URL("site/assets/css/stories.css", ROOT), "utf8"), /html:not\(\.js\) \.st-filters \{ display: none; \}/);
  assert.match(html, /<p class="st-more" hidden>/);
  assert.doesNotMatch(html, /<li class="st-story"[^>]*hidden/);
  assert.match(html, /assets\/stories\.js/);
});

test("stories: the invitation opens the share-your-story issue form, which asks for permission", () => {
  assert.match(PAGES.stories, /issues\/new\?template=share-your-story\.yml/);
  const template = new URL(".github/ISSUE_TEMPLATE/share-your-story.yml", ROOT);
  assert.ok(existsSync(template));
  const yml = readFileSync(template, "utf8");
  assert.match(yml, /type: checkboxes[\s\S]*required: true/);
  assert.match(yml, /under 15 words/);
});

// ---- Community ----

test("community: the wall shows every contributor, each linking to their GitHub profile", () => {
  const data = JSON.parse(read("data/community.json"));
  const wall = PAGES.community.match(/<ul class="cm-wall"[\s\S]*?<\/ul>/)?.[0] ?? "";
  const links = [...wall.matchAll(/<a href="https:\/\/github\.com\/([A-Za-z0-9-]+)"/g)].map((m) => m[1]);
  assert.deepEqual(new Set(links), new Set(data.contributors.map((c) => c.login)));
  assert.equal(links.length, data.contributors.length);
  assert.doesNotMatch(wall, /<img(?![^>]*alt="[^"]+")/, "every avatar has the login as alt text");
});

test("community: figures come from the data, and the maintainer links go to existing pages", () => {
  const { stats } = JSON.parse(read("data/community.json"));
  const text = visibleText(PAGES.community);
  assert.ok(text.includes(`${stats.outside_merged_prs.toLocaleString("en")} pull requests from ${stats.outside_contributors.toLocaleString("en")} people`));
  assert.ok(text.includes(`within ${stats.median_merge_minutes} minutes`));
  for (const href of ["../welcoming/", "../badge/", "../contributor/"]) assert.ok(PAGES.community.includes(`href="${href}"`), href);
  assert.match(PAGES.community, /label%3A%22good\+first\+issue%22/);
});

test("community: each chart has a table for screen readers with the same numbers", () => {
  const { stats } = JSON.parse(read("data/community.json"));
  const charts = [...PAGES.community.matchAll(/<figure class="cm-chart"[\s\S]*?<\/figure>/g)].map((m) => m[0]);
  assert.equal(charts.length, 2);
  const cells = [...charts[0].matchAll(/<td>([\d,]+)<\/td>/g)].map((m) => Number(m[1].replace(/,/g, "")));
  assert.deepEqual(cells, Object.values(stats.outside_merged_prs_per_month));
});
