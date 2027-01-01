// A phone's Share button and search engines both read the canonical link, and they need different things
// from it on /for-you/, where the address can name an account.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(`../site/${path}`, import.meta.url), "utf8");
const canonicalLink = () => ({ removed: false, remove() { this.removed = true; } });

// Runs the head's own script the way a browser does, before anything is drawn.
function open(path, search) {
  const code = [...read(path).split("</head>")[0].matchAll(/<script>([\s\S]*?)<\/script>/g)].map((match) => match[1]).find((text) => text.includes('"robots"'));
  assert.ok(code, `${path} has the script`);
  const robots = [];
  const canonical = canonicalLink();
  const document = {
    head: { appendChild: (node) => robots.push([node.tag, node.name, node.content]) },
    createElement: (tag) => ({ tag }),
    querySelector: (selector) => (selector === 'link[rel="canonical"]' ? canonical : null),
  };
  vm.runInNewContext(code, { document, location: { search }, URLSearchParams });
  return { robots, canonical: !canonical.removed };
}

const OUT = { robots: [["meta", "robots", "noindex"]], canonical: false };
const IN = { robots: [], canonical: true };

test("an address that names an account is never for search, and the page itself is", () => {
  const path = "for-you/index.html";
  for (const search of ["?u=octocat", "?u=octocat&skip=go&mode=first", "?utm_source=x&u=@octocat", "?u="]) assert.deepEqual(open(path, search), OUT, search);
  for (const search of ["", "?", "?utm_source=x", "?ref=readme"]) assert.deepEqual(open(path, search), IN, search || "the page itself");
  assert.doesNotMatch(read(path).split("</head>")[0], /<meta name="robots"/);
  assert.match(read(path), /<link rel="canonical" href="https:\/\/radar\.tanbirramim\.com\/for-you\/">/);
  // Blocking the addresses in robots.txt would keep crawlers from ever reading the noindex.
  assert.doesNotMatch(read("robots.txt"), /Disallow:\s*\/(for-you|\*\?)/);
});

test("looking up an account on the page drops the canonical link", () => {
  const canonical = canonicalLink();
  const body = read("assets/for-you.js").match(/  function writeUrl\(\) \{[\s\S]*?\n  \}/)[0];
  const document = { querySelector: (selector) => (selector === 'link[rel="canonical"]' && !canonical.removed ? canonical : null) };
  vm.runInNewContext(`${body}\nwriteUrl(); writeUrl();`, { document, window: { history: { replaceState() {} } }, currentLink: () => "?u=octocat" });
  assert.equal(canonical.removed, true, "and a second lookup is no error");
});

test("/issues/ keeps its canonical link and og:url with any filter: it is the page people find in search", () => {
  const head = read("issues/index.html").split("</head>")[0];
  assert.match(head, /<link rel="canonical" href="https:\/\/radar\.tanbirramim\.com\/issues\/">/);
  assert.match(head, /<meta property="og:url" content="https:\/\/radar\.tanbirramim\.com\/issues\/">/);
  assert.doesNotMatch(head, /noindex/);
  assert.doesNotMatch(read("assets/app.js"), /rel="canonical"|noindex/);
});

test("pages that name a person or a dealt list in their address have no og:url", () => {
  for (const path of ["for-you/", "first-pr/", "session/"]) assert.doesNotMatch(read(`${path}index.html`), /<meta property="og:url"/, path);
});
