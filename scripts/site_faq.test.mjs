import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { i18nSource } from "./i18n_source.mjs";

const index = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");

test("home page FAQ matches its FAQPage structured data", () => {
  const block = [...index.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    .map((match) => JSON.parse(match[1]))
    .find((data) => data["@type"] === "FAQPage");
  assert.ok(block, "FAQPage JSON-LD is present");
  const section = index.match(/<section class="faq"[\s\S]*?<\/section>/)?.[0];
  assert.ok(section, "visible FAQ section is present");
  const visible = [...section.matchAll(/<dt data-i18n="[^"]+">([^<]+)<\/dt>\s*<dd data-i18n(?:-html)?="[^"]+"(?: data-i18n-values='[^']*')?>([\s\S]*?)<\/dd>/g)]
    .map((match) => [match[1], match[2].replace(/<[^>]+>/g, "").replaceAll("&#39;", "'")]);
  assert.ok(visible.length >= 3 && visible.length <= 5, "3 to 5 questions");
  assert.deepEqual(
    block.mainEntity.map((entry) => [entry.name, entry.acceptedAnswer.text]),
    visible,
    "every visible Q&A is in the JSON-LD, word for word",
  );
});

test("the availability FAQ explains the stricter start picks in both HTML and the English locale", () => {
  const english = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");
  const answer = index.match(/<dd data-i18n="faq\.unclaimedA">([^<]+)<\/dd>/)?.[1];
  assert.ok(answer);
  assert.match(answer, /last ten comments/);
  // A later comment no longer clears a claim: only giving it back or an open invitation does.
  assert.match(answer, /unless they gave it back or a maintainer said anyone may send a pull request/);
  assert.match(answer, /a maintainer says the work is done/);
  assert.match(answer, /start picks are stricter: any claim in those 21 days counts, even one that was given back/);
  assert.match(answer, /period is not fully checked/);
  assert.match(answer, /at most one issue per owner/);
  const translated = english.match(/"faq\.unclaimedA": ("[^"]+"),/)?.[1];
  assert.equal(JSON.parse(translated), answer);
});

test("the data answer links the data file and its docs in every locale", () => {
  const i18n = i18nSource();
  const answers = [...i18n.matchAll(/"faq\.dataA": "(.*)",$/gm)].map((match) => match[1]);
  assert.equal(answers.length, 17);
  for (const answer of answers) {
    // The href comes from data-i18n-values ({data}), so it resolves from /issues/ and from any page.
    assert.match(answer, /<a href=\\?"\{data\}\\?">data\/issues\.json<\/a>/);
    assert.match(answer, /<a href=\\?"https:\/\/github\.com\/TanbirRamim\/open-source-radar\/blob\/main\/docs\/data\.md\\?">docs\/data\.md<\/a>/);
  }
});

test("the data answer fills its link from the page, so it works from /issues/", () => {
  assert.match(index, /<dd data-i18n-html="faq\.dataA" data-i18n-values='\{"data":"\.\.\/data\/issues\.json"\}'>/);
});
