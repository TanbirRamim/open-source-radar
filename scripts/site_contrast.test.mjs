import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { parse, sheet } from "./css_rules.mjs";

const css = readFileSync(new URL("../site/assets/style.css", import.meta.url), "utf8");

function vars(block) {
  return Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6});/g)].map((m) => [m[1], m[2]]));
}

const light = vars(css.match(/\n:root \{([^}]*)\}/)[1]);
const themes = {
  light,
  "dark (system)": { ...light, ...vars(css.match(/:root:not\(\[data-theme="light"\]\) \{([^}]*)\}/)[1]) },
  "dark (toggle)": { ...light, ...vars(css.match(/\n:root\[data-theme="dark"\] \{([^}]*)\}/)[1]) },
};

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Text colour / background pairs used by the issue badges and signals.
const pairs = [
  ["amber-ink", "amber-wash"],
  ["warn", "warn-wash"],
  ["warn", "paper"],
  ["ink-soft", "surface"],
  ["ink-soft", "paper"],
  ["teal", "surface"],
  ["ink", "surface"],
];

for (const [name, palette] of Object.entries(themes)) {
  test(`badge text meets WCAG AA (4.5:1) in ${name}`, () => {
    for (const [fg, bg] of pairs) {
      const r = ratio(palette[fg], palette[bg]);
      assert.ok(r >= 4.5, `--${fg} on --${bg} is ${r.toFixed(2)}:1`);
    }
  });
}

// A field is told from the page by its outline alone, so the outline needs 3:1 (WCAG 1.4.11).
const fieldRules = ["style.css", ...readdirSync(new URL("../site/assets/css/", import.meta.url)).map((name) => `css/${name}`)]
  .flatMap((path) => parse(sheet(path)))
  .filter((rule) => rule.declarations.border && rule.selectors.some((one) => /(?:^|[\s.])(?:input|select|textarea)$/.test(one)));

test("every form field's outline meets 3:1 on the field and on what is behind it, in every theme", () => {
  assert.ok(fieldRules.length >= 7, `${fieldRules.length} rules give a field its border`);
  for (const rule of fieldRules) {
    const token = rule.declarations.border.match(/var\(--([\w-]+)\)$/)?.[1];
    for (const [name, palette] of Object.entries(themes)) {
      for (const behind of ["surface", "bg", "sunken"]) {
        const r = ratio(palette[token], palette[behind]);
        assert.ok(r >= 3, `${rule.selectors[0]}: --${token} on --${behind} is ${r.toFixed(2)}:1 in ${name}`);
      }
    }
  }
});

test("the stale data note uses the text-safe warning colour", () => {
  assert.match(css, /\.stale-note \{[^}]*color: var\(--warn\);/);
});

// The footer note (app.js) and the feed index note (radar.py) are built separately, so check
// both still use the class this stylesheet colours.
test("both stale notes use the styled class name", () => {
  for (const file of ["../site/assets/app.js", "./radar.py"]) {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    assert.match(source, /className = "stale-note"/, `${file} no longer builds a .stale-note`);
  }
});

// Amber means time is running out, so the level label is a quiet grey tag like the home rows.
test("the level label is a quiet grey tag, not amber", () => {
  assert.match(css, /\.level \{[^}]*background: var\(--raised\);[^}]*color: var\(--ink-2\);/);
  assert.doesNotMatch(css, /\.level\.beginner \{[^}]*amber/);
});

test("issue links you already opened fade to the soft ink, and hover still wins", () => {
  const visited = css.indexOf(".issue-title:visited");
  assert.ok(visited > -1, "no :visited rule for issue titles");
  assert.match(css, /\.issue-title:visited,\s*\.start-list a:visited \{ color: var\(--ink-soft\); \}/);
  assert.ok(css.indexOf(".issue-title:hover") > visited, "the hover rule must come after :visited to win");
});

test("beginner pages fade visited issue titles, and hover still wins", () => {
  const visited = css.search(/\.irow-title a:visited \{ color: var\(--ink-soft\); \}/);
  assert.ok(visited > -1, "no :visited rule for beginner issue links");
  const hover = css.lastIndexOf(".irow-title a:hover {");
  assert.ok(hover > visited, "the hover rule must come after :visited to win");
});
