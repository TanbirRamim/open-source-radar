// The maker's mark: /about/ (scripts/pages/about.py), the "Who makes Radar" block on home and /community/
// (common.maker_block()), the footer line and the head tags that tie Radar to tanbirramim.com. The pages are
// generated, so run `python scripts/radar.py render` first (CI does).
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const ROOT = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, ROOT), "utf8");
const ABOUT = read("site/about/index.html");
const HOME = read("site/index.html");
const COMMUNITY = read("site/community/index.html");
const STATS = JSON.parse(read("data/community.json")).stats;
const PERSON = "https://tanbirramim.com/#person";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function aboutEnglish() {
  const context = { globalThis: {} };
  context.globalThis = context;
  vm.runInNewContext(read("site/assets/i18n/pages/about.js"), context);
  return context.RadarI18nPages[0];
}
const ABOUT_STRINGS = aboutEnglish();
const EN = ABOUT_STRINGS.en;

const decode = (text) => text
  .replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const num = (value) => value.toLocaleString("en-US");
const day = (iso) => `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

function maker(html) {
  return html.match(/<section class="wrap section maker"[\s\S]*?<\/section>/)?.[0] ?? "";
}

function jsonLd(html) {
  const raw = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)?.[1];
  assert.ok(raw, "a JSON-LD script");
  return JSON.parse(raw)["@graph"];
}

function pages(dir = new URL("site/", ROOT), out = []) {
  for (const name of readdirSync(dir)) {
    const url = new URL(name, dir);
    if (statSync(url).isDirectory()) {
      if (!["assets", "data", "feeds"].includes(name)) pages(new URL(`${name}/`, dir), out);
    } else if (name.endsWith(".html") && !name.startsWith("google")) out.push(url);
  }
  return out;
}

test("the maker block states the counts from data/community.json, never typed in", () => {
  for (const [name, html] of [["home", HOME], ["community", COMMUNITY], ["about", ABOUT]]) {
    const block = maker(html);
    assert.ok(block, `${name} has the block`);
    assert.match(block, /<h2 class="h3" id="maker-title[\w-]*">Who makes Radar<\/h2>/, name);
    assert.ok(block.includes(`${num(STATS.outside_merged_prs)} pull requests from ${num(STATS.outside_contributors)} contributors`), name);
    assert.ok(block.includes(`<time datetime="${STATS.as_of}">${day(STATS.as_of)}</time>`), name);
    assert.match(block, /I started Radar in September 2026/, name);
    // His full name, once: the footer and the byline use the short "Tanbir Ramim".
    assert.match(block, /<a href="https:\/\/tanbirramim\.com" rel="me">Tanbir Hossain Ramim<\/a>/, name);
    assert.equal(block.match(/Tanbir (Hossain )?Ramim/g).length, 1, name);
    // English in every locale without pulling the translated page around it back to English.
    assert.match(block, /^<section [^>]*lang="en"/, name);
    assert.doesNotMatch(block.split('<p class="ab-everyone"')[0], /data-i18n/, name);
  }
  const photo = (html) => maker(html).match(/<img class="maker-photo" src="([^"]+)"/)[1];
  assert.equal(photo(HOME), "assets/people/TanbirRamim.jpg");
  assert.equal(photo(COMMUNITY), "../assets/people/TanbirRamim.jpg");
  assert.equal(photo(ABOUT), "../assets/people/TanbirRamim.jpg");
});

test("the block is the last section on home and the first on /community/", () => {
  const homeSections = [...HOME.split("<!-- chrome:footer")[0].matchAll(/<section class="([^"]+)"/g)].map((m) => m[1]);
  assert.match(homeSections.at(-1), /\bmaker\b/);
  const content = COMMUNITY.split("<!-- content:community -->")[1];
  assert.match(content.match(/<section class="([^"]+)"/)[1], /\bmaker\b/);
});

test("/about/ keyed text matches about.js, which is English only for now", () => {
  assert.deepEqual(Object.keys(ABOUT_STRINGS), ["en"]);
  const main = ABOUT.match(/<main[\s\S]*?<\/main>/)[0].replace(/<!-- chrome:next[\s\S]*?<!-- \/chrome:next -->/, "");
  const used = new Set();
  for (const match of main.matchAll(/<(\w+)\b([^>]*?)\sdata-i18n(-html)?="(about\.[^"]+)"([^>]*)>([\s\S]*?)<\/\1>/g)) {
    const [, , before, html, key, after, inner] = match;
    used.add(key);
    assert.ok(Object.hasOwn(EN, key), key);
    const raw = (before + after).match(/data-i18n-values='([^']*)'/)?.[1];
    const values = raw ? JSON.parse(decode(raw)) : {};
    const expected = EN[key].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
    assert.equal(html ? inner : decode(inner), expected, key);
  }
  for (const key of Object.keys(EN)) if (key !== "about.title") assert.ok(used.has(key), `${key} is used on the page`);
  assert.match(ABOUT, /<title data-i18n="about.title">About Open Source Radar<\/title>/);
});

test("/about/ states the method figures from scripts/config.toml", () => {
  const config = read("scripts/config.toml");
  const value = (name) => config.match(new RegExp(`^${name} = ([\\d.]+)`, "m"))[1];
  const languages = config.split(/^\[languages\]$/m)[1].split(/^\[/m)[0].match(/^"[^"]+" = /gm).length;
  assert.match(ABOUT, new RegExp(`in ${languages} languages`));
  assert.match(ABOUT, new RegExp(`last ${value("claim_within_days")} days`));
  assert.match(ABOUT, new RegExp(`not updated in ${value("updated_within_days")} days`));
  assert.match(ABOUT, new RegExp(`fewer than ${Math.round(Number(value("min_ratio")) * 100)}%`));
  assert.match(ABOUT, new RegExp(`Every ${value("refresh_days")} days`));
});

test("home and /about/ name the same Person node as tanbirramim.com", () => {
  for (const [name, html] of [["home", HOME], ["about", ABOUT]]) {
    const head = html.split("</head>")[0];
    assert.match(head, /<meta name="author" content="Tanbir Hossain Ramim">/, name);
    assert.match(head, /<link rel="author" href="https:\/\/tanbirramim\.com">/, name);
    const graph = jsonLd(head);
    const person = graph.find((node) => node["@type"] === "Person");
    assert.equal(person["@id"], PERSON, name);
    assert.equal(person.name, "Tanbir Hossain Ramim");
    assert.equal(person.alternateName, "Tanbir Ramim");
    assert.equal(person.url, "https://tanbirramim.com");
    assert.equal(person.sameAs.length, 7);
    assert.ok(person.sameAs.includes("https://github.com/TanbirRamim"));
    const site = graph.find((node) => node["@type"] === "WebSite");
    assert.equal(site.url, "https://radar.tanbirramim.com/");
    assert.equal(site.author["@id"], PERSON);
    assert.equal(site.publisher["@id"], PERSON);
  }
  const page = jsonLd(ABOUT).find((node) => node["@type"] === "AboutPage");
  assert.equal(page.url, "https://radar.tanbirramim.com/about/");
  assert.equal(page.author["@id"], PERSON);
});

test("every page has the maker line with rel=me links, and the footer links /about/", () => {
  for (const url of pages()) {
    const html = readFileSync(url, "utf8");
    const name = url.pathname.split("/site/")[1];
    const footer = html.split('<footer class="site-footer"')[1] ?? "";
    assert.match(footer, /data-i18n-html="footer\.made">Made by <a href="https:\/\/tanbirramim\.com" rel="me">Tanbir Ramim<\/a>/, name);
    assert.match(footer, /<a href="https:\/\/github\.com\/TanbirRamim" rel="me">GitHub<\/a>/, name);
    assert.match(footer, /<a href="https:\/\/www\.linkedin\.com\/in\/tanbirramim\/" rel="me">LinkedIn<\/a>/, name);
    assert.match(footer, /href="(?:\.\.\/)*about\/"><span data-i18n="footer\.aboutRadar">/, name);
    // The old link went through a redirect.
    assert.doesNotMatch(html, /www\.tanbirramim\.com/, name);
  }
});

test("/about/ is in the sitemap and out of the header", () => {
  assert.match(read("site/sitemap.xml"), /<loc>https:\/\/radar\.tanbirramim\.com\/about\/<\/loc>/);
  const header = ABOUT.split("<!-- chrome:header")[1].split("<!-- /chrome:header -->")[0];
  assert.doesNotMatch(header, /href="[^"]*about\/"/);
});

test("the maker's mark names only Tanbir Ramim and his own links", () => {
  const readme = read("README.md").split("## Maintainer")[1].split("## License")[0];
  const surfaces = [maker(HOME), maker(COMMUNITY), ABOUT.match(/<main[\s\S]*?<\/main>/)[0], readme];
  for (const text of surfaces) {
    assert.doesNotMatch(text, /negotiation ?buddy|kivhboth|\bvhb\b|\bDach\b|orchez/i);
    assert.doesNotMatch(text, /\bOTH\b/);
    assert.doesNotMatch(text, /—/, "no em dashes");
  }
});
