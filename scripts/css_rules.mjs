// Reads the site's style sheets the way a browser would, for tests: which value does a property get for an
// element on a screen of a given size? CI has no browser, and some bugs only show on certain screens once the
// page is scrolled, so tests ask for the rule that causes them instead of looking for a line of CSS.
import { readFileSync } from "node:fs";

export const sheet = (path) => readFileSync(new URL(`../site/assets/${path}`, import.meta.url), "utf8");

// The rules in source order: [{ media: ["(max-width: 40rem)"], selectors: [".a", ".b c"], declarations: { top: "0" } }].
export function parse(css) {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [];
  const walk = (from, to, media) => {
    let at = from;
    while (at < to) {
      const open = text.indexOf("{", at);
      if (open < 0 || open >= to) return;
      let depth = 1;
      let end = open + 1;
      while (depth && end < to) {
        if (text[end] === "{") depth += 1;
        if (text[end] === "}") depth -= 1;
        end += 1;
      }
      const prelude = text.slice(at, open).trim().replace(/\s+/g, " ");
      if (prelude.startsWith("@media")) walk(open + 1, end - 1, [...media, prelude.slice(6).trim()]);
      else if (prelude.startsWith("@supports")) walk(open + 1, end - 1, media);
      else if (!prelude.startsWith("@")) {
        rules.push({ media, selectors: split(prelude), declarations: declarations(text.slice(open + 1, end - 1)) });
      }
      at = end;
    }
  };
  walk(0, text.length, []);
  return rules;
}

// "a, :is(b, c)" -> ["a", ":is(b, c)"]
function split(list, separator = ",") {
  const parts = [""];
  let depth = 0;
  for (const char of list) {
    if (char === "(") depth += 1;
    if (char === ")") depth -= 1;
    if (char === separator && !depth) parts.push("");
    else parts[parts.length - 1] += char;
  }
  return parts.map((part) => part.trim()).filter(Boolean);
}

function declarations(body) {
  const out = {};
  for (const part of split(body, ";")) {
    const colon = part.indexOf(":");
    if (colon > 0) out[part.slice(0, colon).trim()] = part.slice(colon + 1).trim().replace(/\s+/g, " ");
  }
  return out;
}

// A screen: { width, height } in px, plus what else may be asked for: { print, dark, reduced, coarse }.
export function applies(query, screen) {
  return split(query).some((one) => one.split(" and ").every((part) => {
    const size = part.match(/^\((min|max)-(width|height): ([\d.]+)rem\)$/);
    if (size) return size[1] === "min" ? screen[size[2]] >= size[3] * 16 : screen[size[2]] <= size[3] * 16;
    if (part === "print") return Boolean(screen.print);
    if (part === "(prefers-color-scheme: dark)") return Boolean(screen.dark);
    if (part === "(prefers-reduced-motion: reduce)") return Boolean(screen.reduced);
    if (part === "(prefers-reduced-motion: no-preference)") return !screen.reduced;
    if (part === "(pointer: coarse)") return Boolean(screen.coarse);
    return false;
  }));
}

function weight(selector) {
  const plain = selector.replace(/:(?:is|not|has)\(/g, " ").replace(/\)/g, " ");
  const ids = (plain.match(/#[\w-]+/g) || []).length;
  const classes = (plain.match(/\.[\w-]+|\[[^\]]*\]|(?<!:):(?!:)[\w-]+/g) || []).length;
  const tags = (plain.match(/(?:^|[\s>+~])[a-z][\w-]*|::[\w-]+/g) || []).length;
  return ids * 10000 + classes * 100 + tags;
}

// The value `property` gets on that screen for an element that exactly these selectors match.
export function value(rules, selectors, property, screen) {
  let best = null;
  rules.forEach((rule, order) => {
    if (!(property in rule.declarations) || !rule.media.every((query) => applies(query, screen))) return;
    for (const selector of rule.selectors.filter((one) => selectors.includes(one))) {
      const raw = rule.declarations[property];
      const rank = [raw.endsWith("!important") ? 1 : 0, weight(selector), order];
      const ahead = best && rank.map((n, i) => n - best.rank[i]).find((n) => n !== 0);
      if (!best || ahead > 0) best = { rank, text: raw.replace(/\s*!important$/, "") };
    }
  });
  return best?.text ?? null;
}

// "calc(var(--header-h) + 1.5rem)" -> px, with the custom properties taken from `vars` (vh: one percent of the
// screen's height, used for dvh too).
export function px(text, vars = {}) {
  const plain = text.replace(/var\((--[\w-]+)\)/g, (_, name) => {
    if (!(name in vars)) throw new Error(`no value for ${name}`);
    return `(${vars[name]})`;
  }).replace(/calc/g, "").replace(/([\d.]+)rem/g, (_, n) => String(n * 16)).replace(/([\d.]+)px/g, "$1")
    .replace(/([\d.]+)d?vh/g, (_, n) => `(${n} * ${vars.vh ?? NaN})`);
  if (!/^[\d\s.()+*/-]+$/.test(plain)) throw new Error(`can't work out ${text}`);
  return Function(`return (${plain});`)();
}
