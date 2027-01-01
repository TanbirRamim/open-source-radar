// What search engines and AI assistants read: every JSON-LD block on every page parses, every graph joins
// the same site and maker nodes by @id, events and datasets carry the fields their types need, the report
// has a byline, and every project page is linked from somewhere other than the /p/ index. The pages are
// generated, so run `python scripts/radar.py render` first (CI does).
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import test from "node:test";

const ROOT = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, ROOT), "utf8");
const SITE = "https://radar.tanbirramim.com/";
const WEBSITE = `${SITE}#website`;
const PERSON = "https://tanbirramim.com/#person";
const ISO_DAY = /^\d{4}-\d{2}-\d{2}/;

function pages(dir = new URL("site/", ROOT), out = []) {
  for (const name of readdirSync(dir)) {
    const url = new URL(name, dir);
    if (statSync(url).isDirectory()) {
      if (!["assets", "data", "feeds", "cards", "badges"].includes(name)) pages(new URL(`${name}/`, dir), out);
    } else if (name.endsWith(".html") && !name.startsWith("google")) out.push(url);
  }
  return out;
}

const ALL = pages().map((url) => ({ name: url.pathname.split("/site/")[1], html: readFileSync(url, "utf8") }));
// Pages that stay out of search: 404 and project pages with one free issue (noindex).
const INDEXED = ALL.filter(({ html }) => !/<meta name="robots" content="noindex">/.test(html));

function blocks(html) {
  return [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((m) => m[1]);
}

function graphOf(html) {
  return blocks(html).flatMap((raw) => {
    const data = JSON.parse(raw);
    return data["@graph"] ?? [data];
  });
}

function canonical(html) {
  return html.match(/<link rel="canonical" href="([^"]+)">/)?.[1];
}

test("every JSON-LD block on every page is valid JSON with a schema.org context", () => {
  let count = 0;
  for (const { name, html } of ALL) {
    for (const raw of blocks(html)) {
      let data;
      assert.doesNotThrow(() => { data = JSON.parse(raw); }, name);
      assert.equal(data["@context"], "https://schema.org", name);
      count += 1;
    }
    // No "<" in any JSON inside a script element: "</script" ends the element early, and after "<!--<script" a
    // browser takes the next script for a part of this one.
    for (const [, raw] of html.matchAll(/<script type="application\/(?:ld\+)?json"[^>]*>([\s\S]*?)<\/script>/g)) {
      assert.ok(!raw.includes("<"), name);
    }
  }
  // Every page in search has one (the next test), so a shorter list needs no lower number here.
  assert.ok(INDEXED.length > 100, `${INDEXED.length} pages in search`);
  assert.ok(count >= INDEXED.length, `found ${count} blocks on ${INDEXED.length} pages in search`);
});

test("every indexed page has a graph that points at the shared site and maker by @id", () => {
  for (const { name, html } of INDEXED) {
    const graph = graphOf(html);
    assert.ok(graph.length, `${name} has structured data`);
    const site = graph.filter((node) => node["@type"] === "WebSite");
    assert.equal(site.length, 1, `${name}: one WebSite`);
    assert.equal(site[0]["@id"], WEBSITE, name);
    assert.equal(site[0].potentialAction?.target?.urlTemplate, `${SITE}issues/?q={search_term_string}`, name);
    assert.equal(graph.find((node) => node["@type"] === "Person")?.["@id"], PERSON, name);
    const own = graph.find((node) => node.url === canonical(html));
    assert.ok(own, `${name}: a node for the page itself`);
    // A guide chapter is part of /learn/ and of the site.
    const partOf = [own.isPartOf].flat().map((p) => p?.["@id"]);
    assert.ok(partOf.includes(WEBSITE), name);
    assert.equal(own.publisher?.["@id"] ?? own.author?.["@id"], PERSON, name);
  }
});

test("breadcrumbs count up from 1 and end at the page itself", () => {
  let seen = 0;
  for (const { name, html } of INDEXED) {
    for (const node of graphOf(html)) {
      const crumbs = node.breadcrumb?.itemListElement;
      if (!crumbs) continue;
      seen += 1;
      assert.deepEqual(crumbs.map((c) => c.position), crumbs.map((_, i) => i + 1), name);
      assert.equal(crumbs[0].item, SITE, name);
      assert.equal(crumbs.at(-1).item, canonical(html), name);
    }
  }
  assert.ok(seen > 100, `${seen} pages with breadcrumbs`);
});

test("events: one Event per confirmed, dated event, with the fields Google asks for", () => {
  const html = read("site/events/index.html");
  const events = graphOf(html).filter((node) => node["@type"] === "Event");
  const data = JSON.parse(read("data/events.json"));
  const ids = new Set(data.map((e) => e.id));
  assert.ok(events.length > 0);
  for (const event of events) {
    const source = data.find((e) => `${SITE}events/#ev-${e.id}` === event["@id"]);
    assert.ok(source && ids.has(source.id), event.name);
    assert.equal(source.status, "confirmed", `${event.name} is confirmed, not expected`);
    // Month-long programs (GSoC's application window, mentorship terms) are not events.
    assert.notEqual(source.kind, "month-long", event.name);
    // The @id is a link to the event's row on the page.
    assert.match(html, new RegExp(` id="ev-${source.id}"`), event.name);
    assert.equal(event.startDate, source.start);
    assert.match(event.endDate, ISO_DAY);
    assert.equal(event.url, source.url);
    assert.equal(event.eventStatus, "https://schema.org/EventScheduled");
    const mode = source.hybrid ? "Mixed" : source.online ? "Online" : "Offline";
    assert.equal(event.eventAttendanceMode, `https://schema.org/${mode}EventAttendanceMode`, event.name);
    const places = [event.location].flat();
    if (!source.online) {
      const place = places.find((p) => p["@type"] === "Place");
      assert.ok(place?.address?.addressCountry || place?.address?.addressLocality, event.name);
      if (source.city) assert.ok(place.address.addressLocality, event.name);
    }
    if (source.online || source.hybrid) assert.ok(places.some((p) => p["@type"] === "VirtualLocation"), event.name);
  }
  // No expected event and no regular call is marked up: their dates are not announced.
  assert.ok(!events.some((e) => data.find((d) => `${SITE}events/#ev-${d.id}` === e["@id"])?.status === "expected"));
});

test("datasets name Tanbir as creator and list real files", () => {
  const found = [];
  for (const { name, html } of INDEXED) {
    for (const node of graphOf(html).filter((n) => n["@type"] === "Dataset")) {
      found.push(name);
      assert.equal(node.creator?.["@id"], PERSON, name);
      // The report is Radar's own numbers (MIT). The issue data is other projects' text, so it claims no license.
      if (name.startsWith("report/")) assert.match(node.license, /LICENSE$/, name);
      else assert.equal(node.license, undefined, name);
      assert.match(node.dateModified, ISO_DAY, name);
      assert.ok(node.distribution.length, name);
      for (const file of node.distribution) {
        assert.ok(file.contentUrl.startsWith(SITE), file.contentUrl);
        const rel = file.contentUrl.slice(SITE.length);
        assert.ok(existsSync(new URL(`site/${rel}`, ROOT)), `${rel} exists`);
      }
    }
  }
  assert.deepEqual(found.sort(), ["report/2026/index.html", "stats/index.html"]);
});

test("the yearly report has a byline, author tags and a Report node by Tanbir", () => {
  const html = read("site/report/2026/index.html");
  const head = html.split("</head>")[0];
  assert.match(head, /<meta name="author" content="Tanbir Hossain Ramim">/);
  assert.match(head, /<link rel="author" href="https:\/\/tanbirramim\.com">/);
  assert.match(html, /<p class="note rp-byline">By <a href="https:\/\/tanbirramim\.com" rel="author">Tanbir Ramim<\/a>, who makes Radar\. Published <time datetime="2026-12-26">26 Dec 2026<\/time>\.<\/p>/);
  const report = graphOf(html).find((node) => node["@type"] === "Report");
  assert.equal(report.author["@id"], PERSON);
  assert.equal(report.datePublished, "2026-12-26");
  assert.equal(report.isBasedOn["@id"], `${SITE}report/2026/#data`);
});

test("guide chapters name Tanbir as publisher only, since contributors wrote some of them", () => {
  const chapters = ALL.filter(({ name }) => /^learn\/[^/]+\/index\.html$/.test(name));
  assert.ok(chapters.length > 5);
  for (const { name, html } of chapters) {
    const head = html.split("</head>")[0];
    assert.doesNotMatch(head, /<meta name="author"/, name);
    const article = graphOf(html).find((node) => node["@type"] === "TechArticle");
    assert.ok(article, name);
    assert.equal(article.author, undefined, name);
    assert.equal(article.publisher["@id"], PERSON, name);
  }
});

test("a project page with one free issue stays out of search and the sitemap, the rest are in both", () => {
  const sitemap = new Set([...read("site/sitemap.xml").matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1]));
  let thin = 0;
  for (const { name, html } of ALL.filter(({ name }) => /^p\/[^/]+\/[^/]+\/index\.html$/.test(name))) {
    const one = /<p class="soft pj-answer" id="answer">[^<]* had 1 free beginner issue\b/.test(html);
    const noindex = /<meta name="robots" content="noindex">/.test(html);
    assert.equal(noindex, one, name);
    assert.equal(sitemap.has(`${SITE}${name.slice(0, -"index.html".length)}`), !one, name);
    thin += one ? 1 : 0;
  }
  assert.ok(thin > 0);
});

test("every project page is linked from a page other than the /p/ index", () => {
  const projects = ALL.filter(({ name }) => /^p\/[^/]+\/[^/]+\/index\.html$/.test(name)).map(({ name }) => name.slice(2, -11));
  assert.ok(projects.length > 0);
  const linked = new Set();
  for (const { name, html } of ALL) {
    if (name === "p/index.html") continue;
    for (const match of html.matchAll(/href="(?:\.\.\/)*p\/([^"/?#]+\/[^"/?#]+)\/"/g)) linked.add(match[1]);
  }
  const orphans = projects.filter((slug) => !linked.has(slug));
  assert.deepEqual(orphans, []);
});

test("the pages people ask about open with a short answer from the data", () => {
  for (const path of ["beginner/index.html", "programs/index.html", "events/index.html", "learn/index.html", "welcoming/index.html"]) {
    const html = read(`site/${path}`);
    const answer = html.match(/id="answer"[^>]*>([^<]+)</)?.[1] ?? "";
    assert.ok(answer.length > 60, `${path} has an answer`);
    assert.doesNotMatch(answer, /—/, `${path}: no em dash`);
    // In the page head, before the first section heading.
    const main = html.indexOf("<main");
    assert.ok(main < html.indexOf('id="answer"') && html.indexOf('id="answer"') < html.indexOf("<h2", main), path);
  }
  const llms = read("site/llms.txt");
  assert.match(llms, /^> Open Source Radar \(https:\/\/radar\.tanbirramim\.com\/\) is a free, open source website by Tanbir Ramim/m);
  assert.ok(existsSync(new URL("site/llms-full.txt", ROOT)));
});
