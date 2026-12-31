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

test("404 page offers a search of the issue list, and links the real filter for a gone language or topic", async () => {
  assert.match(page, /<form class="[^"]*not-found-search" action="issues\/" method="get" role="search">/);
  assert.match(page, /<label for="not-found-q">[^<]+<\/label>/);
  assert.match(page, /<input id="not-found-q" name="q" type="search"/);
  const script = page.match(/<script>\s*(\/\/ Prefill[\s\S]*?)<\/script>/)[1];
  // The slugs and names as render writes them to data/listed.json, from scripts/config.toml.
  const listed = {
    repos: ["strowk/mcp-k8s-go"],
    languages: { cpp: "C++", csharp: "C#", go: "Go", python: "Python" },
    topics: { "games-graphics": "Games and graphics", web: "Web development" },
  };
  const run = async (pathname, data = listed) => {
    const el = () => ({ value: "", hidden: true, textContent: "", href: "issues/", lastChild: {}, append() {} });
    const elements = {};
    for (const id of ["report-link", "not-found-q", "project-gone", "project-gone-name", "page-gone", "page-gone-name", "page-gone-link"]) elements[id] = el();
    const document = { getElementById: (id) => elements[id] ?? null, createElement: () => ({}), referrer: "" };
    const fetched = [];
    const fetch = async (url) => { fetched.push(url); return data ? { ok: true, json: async () => data } : { ok: false }; };
    new Function("document", "location", "fetch", script)(document, { pathname, search: "", href: `https://radar.tanbirramim.com${pathname}` }, fetch);
    await new Promise((resolve) => setTimeout(resolve, 0));
    const gone = elements["page-gone"];
    return { q: elements["not-found-q"].value, shown: !gone.hidden, href: elements["page-gone-link"].href, text: elements["page-gone-link"].textContent, fetched };
  };

  // A gone project page searches for the repository, which ?q= matches.
  const project = await run("/p/strowk/mcp-k8s-go/");
  assert.equal(project.q, "strowk/mcp-k8s-go");
  assert.deepEqual(project.fetched, []);
  assert.equal((await run(`/p/owner/${"a".repeat(300)}/`)).q.length, 100, "clamped like maxlength");

  // Languages and topics go to the filter, never into ?q= (q doesn't search them, and "go" matches "good").
  const cpp = await run("/beginner/cpp/");
  assert.equal(cpp.q, "");
  assert.ok(cpp.shown);
  assert.equal(cpp.href, "issues/?language=C%2B%2B");
  assert.equal(cpp.text, "See all C++ issues on Radar");
  assert.deepEqual(cpp.fetched, ["data/listed.json"]);
  assert.equal((await run("/beginner/go/")).href, "issues/?language=Go");
  assert.equal((await run("/beginner/csharp/")).href, "issues/?language=C%23");
  const topic = await run("/beginner/topic/games-graphics/");
  assert.equal(topic.q, "");
  assert.equal(topic.href, "issues/?topic=games-graphics");
  assert.equal(topic.text, "See all Games and graphics issues on Radar");

  // A slug Radar doesn't know, a topic slug under /beginner/ (or the reverse), or no data: nothing extra shows.
  for (const [path, data] of [["/beginner/cobol/", listed], ["/beginner/web/", listed], ["/beginner/topic/python/", listed], ["/beginner/cpp/", null], ["/beginner/constructor/", listed]]) {
    const result = await run(path, data);
    assert.equal(result.shown, false, path);
    assert.equal(result.q, "", path);
  }
  assert.equal((await run("/stats/2099-01/")).fetched.length, 0);
});
