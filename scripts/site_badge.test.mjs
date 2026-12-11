import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const html = read("../site/badge/index.html");
const svg = read("../site/assets/listed.svg");
const script = read("../site/assets/badge.js");
const i18n = read("../site/assets/i18n.js");

function badgeApi() {
  const window = {};
  vm.runInNewContext(script, { window, URLSearchParams });
  return window.RadarBadge;
}

function messages() {
  const window = {};
  const document = { querySelectorAll: () => [], getElementById: () => null, documentElement: {} };
  const navigator = { languages: ["en"] };
  vm.runInNewContext(i18n, { window, document, navigator, localStorage: { getItem: () => null }, Intl });
  return window.RadarI18n.messages;
}

test("parses owner/name and github.com URLs, rejects anything else", () => {
  const { parseRepo } = badgeApi();
  assert.equal(parseRepo(" rust-lang/rust "), "rust-lang/rust");
  assert.equal(parseRepo("https://github.com/microsoft/vscode.git"), "microsoft/vscode");
  assert.equal(parseRepo("github.com/owner/name/"), "owner/name");
  assert.equal(parseRepo("just-a-name"), "");
  assert.equal(parseRepo("a/b/c"), "");
  assert.equal(parseRepo('x/"><script>'), "");
});

test("snippets link to Radar filtered to the repository", () => {
  const { snippets, IMAGE } = badgeApi();
  const s = snippets("owner/name");
  assert.equal(s.link, "https://tanbirramim.github.io/open-source-radar/?repo=owner%2Fname");
  assert.equal(s.markdown, `[![Listed on Open Source Radar](${IMAGE})](${s.link})`);
  assert.equal(s.html, `<a href="${s.link}"><img src="${IMAGE}" alt="Listed on Open Source Radar"></a>`);
  assert.equal(snippets("").link, "https://tanbirramim.github.io/open-source-radar/");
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

test("every page key exists in all locales, so the page never falls back to English", () => {
  const all = messages();
  const keys = [...html.matchAll(/data-i18n(?:-html)?="([^"]+)"/g)].map((m) => m[1]);
  keys.push("listed.copied", "footer.badge");
  assert.equal(Object.keys(all).length, 17);
  for (const [locale, table] of Object.entries(all)) {
    for (const key of keys) assert.ok(Object.hasOwn(table, key), `${locale} misses ${key}`);
  }
});
