import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const GENERATED = readFileSync(new URL("../.gitignore", import.meta.url), "utf8")
  .split("\n").filter((line) => line.startsWith("site/")).map((line) => line.slice("site/".length));

const page = readFileSync(new URL("../site/404.html", import.meta.url), "utf8");

// The inline script that moves <base> on a github.io project site, run against a fake page.
function baseFor(href) {
  const url = new URL(href);
  const script = page.match(/<script id="site-base">([\s\S]*?)<\/script>/)[1];
  const base = { href: "/", setAttribute(name, value) { this[name] = value; } };
  const document = { querySelector: (selector) => (selector === "base" ? base : null) };
  new Function("document", "location", script)(document, { hostname: url.hostname, pathname: url.pathname });
  return base.href;
}

test("404 page links are relative to a <base> set before any of them", () => {
  const head = page.slice(0, page.indexOf("</head>"));
  const base = head.match(/<base href="([^"]+)">/);
  assert.ok(base, "has a <base>");
  // Without JavaScript the base is the domain root, which is right on the custom domain.
  assert.equal(base[1], "/");
  const firstRelative = head.search(/(?:href|src)="(?!\/"|https:)/);
  assert.ok(head.indexOf("<base") < firstRelative, "<base> comes before the first relative link");
  assert.ok(head.indexOf('id="site-base"') < firstRelative, "and so does the script that adjusts it");
  const refs = [...page.matchAll(/(?:href|src)="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(refs.length >= 5);
  for (const ref of refs) {
    if (ref === "/" || ref.startsWith("https://")) continue;
    assert.doesNotMatch(ref, /^\//, `${ref} is relative, so it follows the base`);
    assert.doesNotMatch(ref, /^\.\.\//, `${ref} does not climb above the base`);
  }
  assert.doesNotMatch(page, /["'(=]\/open-source-radar\b/, "no hardcoded old folder");
});

test("404 page base is the domain root on the custom domain, at any depth", () => {
  assert.equal(baseFor("https://radar.tanbirramim.com/beginner/cobol/"), "/");
  assert.equal(baseFor("https://radar.tanbirramim.com/a/b/c/d"), "/");
  assert.equal(baseFor("http://localhost:8000/missing/"), "/");
});

test("404 page base is the repository folder on a github.io project site", () => {
  // How this repo was served before the custom domain, and how a fork is served now.
  assert.equal(baseFor("https://octocat.github.io/open-source-radar/beginner/cobol/"), "/open-source-radar/");
  assert.equal(baseFor("https://octocat.github.io/open-source-radar/a/b/c/d.html"), "/open-source-radar/");
  // A fork deployed under another name too.
  assert.equal(baseFor("https://someone.github.io/radar-fork/stats/2099-01/"), "/radar-fork/");
  assert.equal(baseFor("https://Someone.GitHub.io/radar-fork/x"), "/radar-fork/");
});

test("404 page links resolve to real site files at the root and under a folder", () => {
  const refs = [...page.matchAll(/(?:href|src)="((?!https:|\/")[^"]+)"/g)].map((m) => m[1]);
  assert.ok(refs.length >= 5);
  for (const [missing, root] of [
    ["https://radar.tanbirramim.com/x/y/z/", "https://radar.tanbirramim.com/"],
    ["https://octocat.github.io/open-source-radar/x/y/z/", "https://octocat.github.io/open-source-radar/"],
  ]) {
    const base = new URL(baseFor(missing), missing);
    for (const ref of refs) {
      const url = new URL(ref, base);
      assert.ok(url.href.startsWith(root), `${ref} stays inside ${root}`);
      const path = url.pathname.slice(new URL(root).pathname.length);
      // Pages scripts/radar.py renders at deploy time (gitignored) aren't in a fresh checkout;
      // scripts/site_links.test.mjs checks them on the built site.
      if (GENERATED.some((prefix) => path === prefix || path.startsWith(prefix))) continue;
      const file = path === "" || path.endsWith("/") ? `${path}index.html` : path;
      assert.ok(existsSync(new URL(`../site/${file}`, import.meta.url)), `${file} exists`);
    }
  }
  assert.ok(page.includes('href="beginner/"'), "links the beginner hub");
});

test("404 page offers the star link in the shared header and footer", () => {
  assert.match(page, /<a href="https:\/\/github\.com\/TanbirRamim\/open-source-radar" class="icon-button repo-link star-cta"/);
  assert.match(page, /<span data-i18n-html="footer\.star"><a href="https:\/\/github\.com\/TanbirRamim\/open-source-radar">Star it on GitHub<\/a>/);
});

test("404 page is not indexed", () => {
  assert.match(page, /<meta name="robots" content="noindex">/);
});

test("404 report link is prefilled with the missing path", () => {
  const script = page.match(/<script>\s*(\/\/ Prefill[\s\S]*?)<\/script>/)[1];
  const link = { href: "https://github.com/TanbirRamim/open-source-radar/issues/new" };
  const location = {
    pathname: "/beginner/cobol/",
    search: "",
    href: "https://radar.tanbirramim.com/beginner/cobol/",
  };
  const document = { getElementById: (id) => (id === "report-link" ? link : null), referrer: "" };
  new Function("document", "location", script)(document, location);
  const url = new URL(link.href);
  assert.equal(url.searchParams.get("title"), "Broken link: /beginner/cobol/");
  assert.match(url.searchParams.get("body"), /beginner\/cobol\//);
});

test("404 page offers a search of the issue list, started from the missing page", () => {
  assert.match(page, /<form class="[^"]*not-found-search" action="issues\/" method="get" role="search">/);
  assert.match(page, /<label for="not-found-q">[^<]+<\/label>/);
  assert.match(page, /<input id="not-found-q" name="q" type="search"/);
  const script = page.match(/<script>\s*(\/\/ Prefill[\s\S]*?)<\/script>/)[1];
  const run = (pathname) => {
    const search = { value: "" };
    const gone = { hidden: true, lastChild: {}, append() {} };
    const elements = { "report-link": { href: "x" }, "not-found-q": search, "project-gone": gone, "project-gone-name": {} };
    const document = { getElementById: (id) => elements[id] ?? null, createElement: () => ({}), referrer: "" };
    new Function("document", "location", script)(document, { pathname, search: "", href: `https://radar.tanbirramim.com${pathname}` });
    return search.value;
  };
  assert.equal(run("/beginner/cobol/"), "cobol");
  assert.equal(run("/beginner/topic/game-dev/"), "game dev");
  assert.equal(run("/p/some-owner/some.repo/"), "some-owner/some.repo");
  assert.equal(run("/stats/2099-01/"), "");
});
