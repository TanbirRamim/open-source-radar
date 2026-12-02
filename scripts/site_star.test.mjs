import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const i18n = read("../site/assets/i18n.js");
const app = read("../site/assets/app.js");
const index = read("../site/index.html");
const firstPr = read("../site/first-pr/index.html");

function messagesOf(source) {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(source.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m;
}

test("the header star link is labelled and has no third-party script", () => {
  assert.match(index, /class="repo-link star-cta"[^>]*data-i18n-title="nav.starLabel"/);
  assert.doesNotMatch(app, /api\.github\.com/);
  assert.match(app, /showRepoStars\(data\.radar_stars\)/);
});

test("first-pr ends with the soft star line, linked to the repo", () => {
  const stuck = firstPr.match(/<section class="first-pr-stuck">[\s\S]*?<\/section>/)[0];
  assert.match(stuck, /data-i18n-html="starNudge.firstPr">Got your first PR merged\? A <a\s+href="https:\/\/github.com\/TanbirRamim\/open-source-radar">star<\/a> helps the next beginner find Radar\.<\/p>\s*<\/section>$/);
});

test("every locale has the star strings, each with the repo link", () => {
  const messages = messagesOf(i18n);
  assert.equal(Object.keys(messages).length, 17);
  for (const [locale, strings] of Object.entries(messages)) {
    assert.ok(strings["nav.starLabel"]?.includes("Open Source Radar"), `${locale} nav.starLabel`);
    assert.match(strings["starNudge.firstPr"] ?? "", /<a href="https:\/\/github.com\/TanbirRamim\/open-source-radar">[^<]+<\/a>/, `${locale} firstPr.star`);
  }
});
