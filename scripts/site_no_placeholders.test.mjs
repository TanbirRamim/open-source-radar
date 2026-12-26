// No page may show a placeholder: every rendered page carries real English text in its HTML before any
// script runs. This fails on a raw string key (home.title1, nav.events), unfilled {placeholders},
// TODO / lorem / "content goes here" text, and sections with no text at all. Generated pages exist only
// after `radar.py render` (CI renders first).
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const SITE = new URL("../site/", import.meta.url);

function pages(dir = SITE, out = []) {
  for (const name of readdirSync(dir)) {
    const url = new URL(name, dir);
    if (statSync(url).isDirectory()) {
      if (!["assets", "data", "feeds"].includes(name)) pages(new URL(`${name}/`, dir), out);
    } else if (name.endsWith(".html") && !name.startsWith("google")) out.push(url);
  }
  return out;
}

function keys() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return new Set(Object.keys(context.__m.en));
}

// What a reader sees: the body without scripts, styles, SVG drawings and tags.
function visibleText(html) {
  const body = html.split(/<body[^>]*>/)[1] ?? html;
  return body
    .replace(/<(script|style|svg|template|noscript)\b[\s\S]*?<\/\1>/g, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/\s+/g, " ");
}

// Text that looks like a string key and nothing else: lowercase words joined by dots ("footer.made").
const RAW_KEY = /^\s*[a-z]+(\.[a-zA-Z0-9]+)+\s*$/;

const files = pages();
const known = keys();

test("the site has rendered pages to check", () => {
  assert.ok(files.length > 20, `${files.length} pages`);
});

test("no page shows a raw string key, an unfilled placeholder or filler text", () => {
  const problems = [];
  const keyed = [...known].filter((key) => /^[a-z][A-Za-z0-9]*\.[A-Za-z0-9.]+$/.test(key));
  for (const url of files) {
    const html = readFileSync(url, "utf8");
    const name = url.pathname.split("/site/")[1];
    const text = visibleText(html);
    // An element whose text is its own key, or any key-shaped text (nav.events, home.title1), means the
    // English never made it into the HTML and a reader without JS (or a missed key) sees the raw key.
    for (const match of html.matchAll(/data-i18n(?:-html)?="([^"]+)"[^>]*>\s*([^<]*?)\s*</g)) {
      if (match[2] === match[1]) problems.push(`${name}: ${match[1]} shows its key`);
      else if (RAW_KEY.test(match[2])) problems.push(`${name}: ${match[1]} shows "${match[2]}"`);
    }
    // A scaffold block ("This page is on its way") means a section was never built.
    if (/class="[^"]*\bscaffold\b/.test(html)) problems.push(`${name}: a scaffold block`);
    for (const key of keyed) {
      if (new RegExp(`(^|[\\s>(])${key.replace(/\./g, "\\.")}([\\s<).,]|$)`).test(text)) problems.push(`${name}: shows ${key}`);
    }
    // Issue titles are quoted from GitHub ("Replace TODO comments"), so leave links to issues out of this one.
    // The guide chapters under learn/ are the guide's own prose, which may talk about placeholder text
    // ("remove the template's placeholder text"), so leave the chapter article out too.
    const ours = visibleText(
      html
        .replace(/<a href="https:\/\/github\.com\/[^"]+\/(?:issues|pull)\/\d+"[^>]*>[\s\S]*?<\/a>/g, " ")
        .replace(/<article class="prose ch-article"[\s\S]*?<\/article>/g, " ")
        // A project's description on its page (scripts/pages/projects.py) is quoted from GitHub as well.
        .replace(/<p class="[^"]*\bquoted\b[^"]*">[\s\S]*?<\/p>/g, " "),
    );
    const filler = ours.match(/\b(TODO|FIXME|TBD|lorem ipsum|content goes here|placeholder text|on its way)\b/i);
    if (filler) problems.push(`${name}: "${filler[0]}"`);
    // Issue titles can quote code with braces ("Support {geometry} in ..."), so they are left out here too.
    const unfilled = ours.match(/\{[a-zA-Z]+\}/);
    if (unfilled) problems.push(`${name}: unfilled ${unfilled[0]}`);
  }
  assert.deepEqual(problems, []);
});

test("no section on a page is empty", () => {
  const problems = [];
  for (const url of files) {
    const html = readFileSync(url, "utf8");
    const name = url.pathname.split("/site/")[1];
    for (const match of html.matchAll(/<section\b([^>]*)>([\s\S]*?)<\/section>/g)) {
      if (/\bhidden\b/.test(match[1])) continue;
      if (!visibleText(match[2]).trim()) problems.push(`${name}: <section${match[1]}> has no text`);
    }
  }
  assert.deepEqual(problems, []);
});
