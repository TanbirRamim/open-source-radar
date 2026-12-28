// No dead links and no orphan pages. Runs on whatever is in site/: the committed pages locally, the
// whole built site after `radar.py render` in CI (the generated pages are gitignored).
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { posix } from "node:path";
import test from "node:test";

const ROOT = new URL("../", import.meta.url);
const SITE = new URL("site/", ROOT);
const read = (rel) => readFileSync(new URL(rel, SITE), "utf8");
const exists = (rel) => existsSync(new URL(rel, SITE));
const radarPy = readFileSync(new URL("scripts/radar.py", ROOT), "utf8");
const SITE_URL = radarPy.match(/^SITE_URL = "([^"]+)"/m)[1];
const SITE_PATH = new URL(SITE_URL).pathname;
const REPO = "https://github.com/TanbirRamim/open-source-radar";

function walk(dir = "") {
  const out = [];
  for (const entry of readdirSync(new URL(dir || ".", SITE), { withFileTypes: true })) {
    const rel = `${dir}${entry.name}`;
    if (entry.isDirectory()) out.push(...walk(`${rel}/`));
    else if (entry.name.endsWith(".html") && !entry.name.startsWith("google")) out.push(rel);
  }
  return out.sort();
}

const PAGES = new Map(walk().map((rel) => [rel, read(rel)]));
const isRedirect = (html) => /<html[^>]*data-redirect/.test(html);
const isNoindex = (html) => /<meta name="robots" content="[^"]*noindex/.test(html);
const strip = (html) => html.replace(/<!--(?!\s*\/?chrome:)[\s\S]*?-->/g, "").replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, "").replace(/<template\b[\s\S]*?<\/template>/g, "");

function ids(rel) {
  const html = PAGES.get(rel) ?? (exists(rel) ? read(rel) : "");
  return new Set([...strip(html).matchAll(/\sid=(?:"([^"]+)"|'([^']+)')/g)].map((m) => m[1] ?? m[2]));
}

// Every link a reader can follow: <a href>. Hrefs written by a script or a template are left out.
function links(rel) {
  const html = strip(PAGES.get(rel));
  return [...html.matchAll(/<a\b[^>]*?\shref="([^"]*)"/g)].map((m) => m[1].replaceAll("&amp;", "&"));
}

// A page-relative, root-relative or SITE_URL href -> { file, fragment } inside site/, or null for other sites.
function resolve(fromRel, href) {
  if (/^(mailto:|javascript:|data:)/.test(href)) return null;
  let path = href;
  if (href.startsWith(SITE_URL)) path = SITE_PATH + href.slice(SITE_URL.length);
  else if (/^[a-z]+:\/\//.test(href)) return null;
  const [beforeHash, fragment = null] = path.split("#");
  const bare = beforeHash.split("?")[0];
  // 404.html sets <base href> to the site root.
  const base = fromRel === "404.html" ? "" : posix.dirname(fromRel);
  let file;
  if (bare === "") file = fromRel === "404.html" ? "index.html" : fromRel;
  else if (bare.startsWith("/")) file = posix.normalize(bare.startsWith(SITE_PATH) ? bare.slice(SITE_PATH.length) : bare.slice(1));
  else file = posix.normalize(posix.join(base === "." ? "" : base, bare));
  if (file === "." || file === "" || bare.endsWith("/")) file = posix.join(file === "." ? "" : file, "index.html");
  return { file: file.replace(/^\.\//, ""), fragment, raw: href };
}

test("every internal link points at a file that exists, and every #fragment at an id on it", () => {
  const problems = [];
  for (const rel of PAGES.keys()) {
    for (const href of links(rel)) {
      const target = resolve(rel, href);
      if (!target) continue;
      if (target.file.startsWith("..")) problems.push(`${rel}: ${href} leaves the site`);
      else if (!exists(target.file)) problems.push(`${rel}: ${href} -> ${target.file} is missing`);
      else if (target.fragment && target.file.endsWith(".html") && !ids(target.file).has(target.fragment)) {
        problems.push(`${rel}: ${href} -> no id "${target.fragment}" in ${target.file}`);
      }
    }
  }
  assert.deepEqual(problems, []);
});

test("internal links name the folder, never index.html", () => {
  for (const rel of PAGES.keys()) {
    for (const href of links(rel)) {
      if (resolve(rel, href)) assert.doesNotMatch(href.split(/[?#]/)[0], /(^|\/)index\.html$/, `${rel}: ${href}`);
    }
  }
});

// Pages that ask not to be indexed (an unfinished page, an empty state) may sit off the menus.
const REACHABLE = [...PAGES].filter(([rel, html]) => rel !== "404.html" && !isRedirect(html) && !isNoindex(html)).map(([rel]) => rel);

test("every page is reachable from the home page within 3 clicks, and has a link in", () => {
  const depth = new Map([["index.html", 0]]);
  const inbound = new Map();
  const queue = ["index.html"];
  while (queue.length) {
    const rel = queue.shift();
    for (const href of links(rel)) {
      const target = resolve(rel, href);
      if (!target || !PAGES.has(target.file) || target.file === rel) continue;
      inbound.set(target.file, (inbound.get(target.file) ?? 0) + 1);
      if (!depth.has(target.file)) {
        depth.set(target.file, depth.get(rel) + 1);
        queue.push(target.file);
      }
    }
  }
  for (const rel of REACHABLE) {
    assert.ok(depth.has(rel), `${rel} can't be reached from the home page`);
    assert.ok(depth.get(rel) <= 3, `${rel} is ${depth.get(rel)} clicks from home`);
    if (rel !== "index.html") assert.ok(inbound.get(rel) > 0, `${rel} has no link in`);
  }
});

test("every section page that exists is linked from the footer of every page", () => {
  const sections = ["first-pr/", "for-you/", "contributor/", "badge/", "beginner/", "stats/", "feeds/", "programs/", "welcoming/"]
    .filter((dir) => exists(`${dir}index.html`));
  for (const [rel, html] of PAGES) {
    const footer = html.match(/<!-- chrome:footer[^>]*-->([\s\S]*?)<!-- \/chrome:footer -->/)?.[1] ?? "";
    const files = new Set([...footer.matchAll(/<a\b[^>]*?\shref="([^"]*)"/g)].map((m) => resolve(rel, m[1])?.file));
    for (const dir of sections) assert.ok(files.has(`${dir}index.html`), `${rel} footer links ${dir}`);
  }
});

test("the sitemap lists every indexable page, and every page it lists exists", { skip: !exists("sitemap.xml") && "no sitemap before render" }, () => {
  const locs = [...read("sitemap.xml").matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]);
  const files = new Set(locs.map((loc) => resolve("index.html", loc)?.file));
  for (const loc of locs) assert.ok(resolve("index.html", loc) && exists(resolve("index.html", loc).file), `${loc} exists`);
  for (const [rel, html] of PAGES) {
    if (rel === "404.html" || isRedirect(html) || isNoindex(html)) continue;
    assert.ok(files.has(rel), `${rel} is in sitemap.xml`);
  }
});

// GitHub's heading anchors: lower case, punctuation dropped, spaces to hyphens.
function slug(heading) {
  return heading.trim().toLowerCase().replace(/<[^>]+>/g, "").replace(/[`*_~[\]()]/g, (c) => (c === "_" ? "_" : ""))
    .replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s/g, "-");
}
function anchors(file) {
  const text = readFileSync(new URL(file, ROOT), "utf8").replace(/```[\s\S]*?```/g, "");
  const seen = new Map();
  const out = new Set([...text.matchAll(/<a (?:id|name)="([^"]+)"/g)].map((m) => m[1]));
  for (const [, heading] of text.matchAll(/^#{1,6} +(.+?) *#*$/gm)) {
    const base = slug(heading);
    const n = seen.get(base) ?? 0;
    seen.set(base, n + 1);
    out.add(n ? `${base}-${n}` : base);
  }
  return out;
}

test("links to the repo's markdown files land on a heading that exists", () => {
  const problems = [];
  const checked = new Set();
  for (const rel of PAGES.keys()) {
    for (const href of links(rel)) {
      let file = null;
      let fragment = null;
      const blob = href.match(new RegExp(`^${REPO}/blob/main/([^#?]+\\.md)(?:#(.+))?$`));
      const readme = href.match(new RegExp(`^${REPO}(?:#(.+))?$`));
      if (blob) [file, fragment] = [blob[1], blob[2]];
      else if (readme && readme[1]) [file, fragment] = ["README.md", readme[1]];
      if (!file || checked.has(href)) continue;
      checked.add(href);
      if (!existsSync(new URL(file, ROOT))) problems.push(`${rel}: ${href} -> ${file} is missing`);
      else if (fragment && !anchors(file).has(decodeURIComponent(fragment))) problems.push(`${rel}: ${href} -> no heading #${fragment}`);
    }
  }
  assert.deepEqual(problems, []);
});
