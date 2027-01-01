// Small controls get a tap target of at least 24 by 24 CSS pixels (WCAG 2.5.8 Target Size) from padding,
// and a negative margin takes the padding back, so nothing on the page moves. CI has no browser, so these
// tests check the arithmetic in the CSS: the control's own size plus its padding, and that the margin
// returns what the padding adds.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../site/assets/${path}`, import.meta.url), "utf8");
const style = read("style.css");
const learn = read("css/learn.css");

// The declarations of the one rule with exactly this selector, as { property: value }.
function rule(css, selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const found = [...css.matchAll(new RegExp(`(?:^|\\n)${escaped} \\{([^}]*)\\}`, "g"))];
  assert.equal(found.length, 1, `one rule for "${selector}"`);
  const declarations = found[0][1].split(";").map((part) => part.trim()).filter(Boolean);
  return Object.fromEntries(declarations.map((part) => [part.slice(0, part.indexOf(":")).trim(), part.slice(part.indexOf(":") + 1).trim()]));
}
const px = (value) => {
  assert.match(value, /^-?[\d.]+rem$/, `${value} is a rem length`);
  return Number.parseFloat(value) * 16;
};

test("a guide checklist row is one tap target: the label reaches over the box and the row's padding", () => {
  const row = rule(learn, ".prose .checklist li");
  const label = rule(learn, ".prose .checklist label");
  // The row is a grid: a column for the box, a gap, then the label. Whatever those are, the label's padding
  // covers them and the row's own padding, and its margin pulls the text back to where it was.
  const [column] = row["grid-template-columns"].split(" ");
  const [padding] = row.padding.split(" ");
  assert.equal(label.padding, `${padding} 0 ${padding} calc(${column} + ${row.gap})`);
  assert.equal(label.margin, `calc(-1 * ${padding}) 0 calc(-1 * ${padding}) calc(-1 * (${column} + ${row.gap}))`);
});

test("a first PR step's tick box and link icon are 24px targets that leave the text where it was", () => {
  const tick = rule(style, ".first-pr-steps .step-tick");
  const box = rule(style, ".first-pr-steps .step-check");
  const [top, right, bottom, left] = tick.padding.split(" ").map(px);
  assert.ok(px(box.width) + left + right >= 24, "tick target width");
  assert.ok(px(box.height) + top + bottom >= 24, "tick target height");
  assert.equal(px(tick["margin-left"]), -left, "the box stays on the step's left edge");
  assert.equal(box.margin, "0", "the space before the title is the label's right padding");

  const link = rule(style, ".first-pr-steps .step-link");
  const icon = rule(style, ".first-pr-steps .step-link::before");
  const padding = px(link.padding);
  assert.ok(px(icon.width) + 2 * padding >= 24, "link target width");
  assert.ok(px(icon.height) + 2 * padding >= 24, "link target height");
  assert.deepEqual(link.margin.split(" ").slice(0, 3).map(px), [-padding, -padding, -padding], "the margins take the padding back");
  // A mask on the link itself would also hide its focus ring, so the icon is drawn on ::before.
  assert.ok(!("mask" in link) && "mask" in icon && "-webkit-mask" in icon);
});

test("the fold summary, the heading links and the announcement link grow without moving the page", () => {
  // "+4 more from this project": one line of small text, 23px tall.
  const summary = rule(style, ".irow-fold > summary");
  assert.ok(px(summary["padding-block"]) >= 1);
  assert.equal(px(summary["margin-block"]), -px(summary["padding-block"]));

  // The link icon after a section heading is 0.75em across, so its padding depends on the heading's size.
  const anchor = rule(style, "h2 > a.anchor");
  assert.equal(anchor["--anchor-pad"], "max(0.125rem, (1.5rem - 0.75em) / 2)");
  assert.equal(anchor.padding, "var(--anchor-pad)");
  assert.equal(anchor.margin, "calc(0.125rem - var(--anchor-pad))");
  assert.equal(rule(style, "h2 > a.anchor svg").width, "0.75em");

  // The announcement text clips long lines, so it is padded by more than it gives the link, and the link's
  // focus ring is drawn inside that. --space-1 is 4px and --space-2 is 8px.
  const text = rule(style, ".announce-text");
  const link = rule(style, ".announce-text a");
  assert.equal(text.overflow, "hidden");
  assert.equal(text.padding, "var(--space-2)");
  assert.equal(text.margin, "calc(-1 * var(--space-2))");
  const [block, inline] = link.padding.split(" ");
  assert.ok(px(block) >= 4 && px(block) <= 8 && Number.isInteger(px(block)), "whole pixels, inside the text box's padding");
  assert.equal(inline, "var(--space-1)");
  assert.equal(link["margin-inline"], "calc(-1 * var(--space-1))");
  assert.equal(rule(style, ".announce-text a:focus-visible")["outline-offset"], "-2px", "the ring is drawn inside the clip");
  assert.equal(rule(style, ".announce-more")["min-height"], "1.5rem", "All deadlines, beside it");
});
