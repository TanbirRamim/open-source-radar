import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const index = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");

test("home page FAQ matches its FAQPage structured data", () => {
  const block = [...index.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    .map((match) => JSON.parse(match[1]))
    .find((data) => data["@type"] === "FAQPage");
  assert.ok(block, "FAQPage JSON-LD is present");
  const section = index.match(/<section class="faq"[\s\S]*?<\/section>/)?.[0];
  assert.ok(section, "visible FAQ section is present");
  const visible = [...section.matchAll(/<dt data-i18n="[^"]+">([^<]+)<\/dt>\s*<dd data-i18n(?:-html)?="[^"]+">([\s\S]*?)<\/dd>/g)]
    .map((match) => [match[1], match[2].replace(/<[^>]+>/g, "").replaceAll("&#39;", "'")]);
  assert.ok(visible.length >= 3 && visible.length <= 5, "3 to 5 questions");
  assert.deepEqual(
    block.mainEntity.map((entry) => [entry.name, entry.acceptedAnswer.text]),
    visible,
    "every visible Q&A is in the JSON-LD, word for word",
  );
});

test("the data answer links the data file and its docs in every locale", () => {
  const i18n = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");
  const answers = [...i18n.matchAll(/"faq\.dataA": "(.*)",$/gm)].map((match) => match[1]);
  assert.equal(answers.length, 17);
  for (const answer of answers) {
    assert.match(answer, /<a href=\\?"data\/issues\.json\\?">data\/issues\.json<\/a>/);
    assert.match(answer, /<a href=\\?"https:\/\/github\.com\/TanbirRamim\/open-source-radar\/blob\/main\/docs\/data\.md\\?">docs\/data\.md<\/a>/);
  }
});
