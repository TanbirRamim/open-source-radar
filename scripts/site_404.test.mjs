import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const page = readFileSync(new URL("../site/404.html", import.meta.url), "utf8");

test("404 page uses absolute links so it works at any depth", () => {
  const refs = [...page.matchAll(/(?:href|src)="([^"]+)"/g)].map((m) => m[1]);
  assert.ok(refs.length >= 5);
  for (const ref of refs) {
    assert.match(ref, /^(\/open-source-radar\/|https:\/\/)/, `${ref} is absolute`);
  }
});

test("404 page links resolve to real site files", () => {
  for (const path of ["assets/style.css", "assets/icon.svg", "index.html", "first-pr/index.html"]) {
    assert.ok(page.includes(`/open-source-radar/${path.replace("index.html", "")}`), path);
    assert.ok(existsSync(new URL(`../site/${path}`, import.meta.url)), `${path} exists`);
  }
  assert.ok(page.includes('href="/open-source-radar/beginner/"'));
});

test("404 page offers the star link, styled like the other pages", () => {
  // same class and label as radar_star_link() in scripts/radar.py
  assert.ok(
    page.includes(
      '<a class="star-link" href="https://github.com/TanbirRamim/open-source-radar" aria-label="Star Open Source Radar on GitHub">Star on GitHub</a>',
    ),
  );
});

test("404 page is not indexed", () => {
  assert.match(page, /<meta name="robots" content="noindex">/);
});

test("404 report link is prefilled with the missing path", () => {
  const script = page.match(/<script>\s*(\/\/ Prefill[\s\S]*?)<\/script>/)[1];
  const link = { href: "https://github.com/TanbirRamim/open-source-radar/issues/new" };
  const location = {
    pathname: "/open-source-radar/beginner/cobol/",
    search: "",
    href: "https://tanbirramim.github.io/open-source-radar/beginner/cobol/",
  };
  const document = { getElementById: (id) => (id === "report-link" ? link : null), referrer: "" };
  new Function("document", "location", script)(document, location);
  const url = new URL(link.href);
  assert.equal(url.searchParams.get("title"), "Broken link: /open-source-radar/beginner/cobol/");
  assert.match(url.searchParams.get("body"), /beginner\/cobol\//);
});
