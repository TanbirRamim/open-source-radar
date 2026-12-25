import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");

function rule(block, selector) {
  const m = block.match(new RegExp(`(?:^|\\n)\\s*${selector.replace(".", "\\.")} \\{([^}]*)\\}`));
  return m?.[1] ?? "";
}
const rem = (value) => Number.parseFloat(value);

test("issue cards get a smaller title and tighter meta on phones", () => {
  const blocks = [...css.matchAll(/@media \(max-width: 40rem\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]);
  const phone = blocks.find((b) => /\.issue \{/.test(b));
  assert.ok(phone, "a 40rem media block styles .issue");

  const desktopTitle = rule(css, ".issue-title").match(/font-size: var\(--step-1\)/);
  assert.ok(desktopTitle, "desktop title uses --step-1 (1.25rem)");
  const phoneTitle = rule(phone, ".issue-title").match(/font-size: ([\d.]+)rem/);
  assert.ok(phoneTitle, "phone block sets the title size");
  assert.ok(rem(phoneTitle[1]) < 1.25 && rem(phoneTitle[1]) >= 1, "phone title smaller but not below body text");

  const phoneGap = rule(phone, ".issue-meta").match(/gap: ([\d.]+)rem ([\d.]+)rem/);
  assert.ok(phoneGap, "phone block sets the meta gap");
  assert.ok(rem(phoneGap[2]) < 1, "column gap tighter than the 1rem desktop gap");
});

test("on phones the inline comment count and maintainer reply get a separator", () => {
  const blocks = [...css.matchAll(/@media \(max-width: 40rem\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]);
  const phone = blocks.find((b) => /\.issue-side \{/.test(b));
  assert.ok(phone, "a 40rem media block lays .issue-side out in a row");
  assert.match(rule(phone, ".issue-side"), /flex-direction: row/);
  const sep = phone.match(/\.issue-side \.comments \+ \.comments::before \{([^}]*)\}/);
  assert.ok(sep, "the second .comments span gets a ::before separator");
  assert.match(sep[1], /content: "·" \/ ""/, "a middle dot, hidden from screen readers");
  assert.doesNotMatch(css.replace(/@media[^{]*\{[\s\S]*?\n\}/g, ""), /\.comments \+ \.comments::before/,
    "desktop stacks them, so no dot there");
});
