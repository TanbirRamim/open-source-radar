// The home page hub (scripts/pages/home.py), the old-link redirect to /issues/, the announcement bar
// and the date helpers in site.js. The home page is generated, so run `radar.py render` first (CI does).
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (path) => readFileSync(new URL(path, SITE), "utf8");
const home = read("index.html");
const head = home.split("</head>")[0];

function messages() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m;
}

// ---- The redirect: /?language=Go&level=beginner and friends land on /issues/ with the same query ----

function runRedirect(search, hash = "") {
  const script = head.match(/<script>\s*\/\/ The issue list moved to \/issues\/[\s\S]*?<\/script>/)?.[0];
  assert.ok(script, "the redirect script is in the home page head");
  const calls = [];
  const location = { search, hash, replace: (url) => calls.push(url) };
  vm.runInNewContext(script.replace(/<\/?script>/g, ""), { location, URLSearchParams });
  return calls;
}

test("old home links with filters go to /issues/ and keep their query and hash", () => {
  assert.deepEqual(runRedirect("?language=Go&level=beginner"), ["issues/?language=Go&level=beginner"]);
  assert.deepEqual(runRedirect("?q=parser&sort=newest", "#results"), ["issues/?q=parser&sort=newest#results"]);
  assert.deepEqual(runRedirect("", "#summary"), ["issues/#summary"]);
  for (const key of ["q", "language", "topic", "level", "rules", "sort", "activity", "signal", "repo", "comfort"]) {
    assert.equal(runRedirect(`?${key}=x`).length, 1, key);
  }
});

test("the plain home page and unrelated parameters stay on the home page", () => {
  assert.deepEqual(runRedirect(""), []);
  assert.deepEqual(runRedirect("?utm_source=newsletter"), []);
  assert.deepEqual(runRedirect("", "#whats-on"), []);
});

test("the redirect runs before the page's styles and scripts load", () => {
  const at = head.indexOf("The issue list moved to /issues/");
  assert.ok(at > -1 && at < head.indexOf("assets/style.css"), "redirect comes first");
});

// ---- The hub ----

test("the home page stays light: no issue data, no list script, only its own strings", () => {
  assert.doesNotMatch(home, /issues\.json/);
  assert.doesNotMatch(home, /assets\/app\.js/);
  assert.match(head, /<script src="assets\/i18n\/pages\/home\.js" defer><\/script>/);
  assert.doesNotMatch(head, /<script src="assets\/i18n\/[a-z]{2}\.js"/, "locale files are added by the head script, not hard-coded");
  assert.doesNotMatch(home, /fonts\.googleapis\.com/);
});

test("the sections come in the planned order", () => {
  const order = ['id="hero-title"', 'id="doors-title"', 'id="start"', 'id="whats-on"', 'id="path-title"', 'id="fresh-title"', 'id="stories-title"', 'id="community-title"', 'id="res-title"'];
  const at = order.map((needle) => home.indexOf(needle));
  for (const [i, value] of at.entries()) assert.ok(value > -1, `${order[i]} is on the page`);
  assert.deepEqual([...at].sort((a, b) => a - b), at);
});

test("the hero leads to a beginner issue, explains contributing and matches a GitHub account", () => {
  const hero = home.slice(home.indexOf('class="hero wrap"'), home.indexOf('class="wrap doors"'));
  assert.match(hero, /<h1 class="display" id="hero-title">/);
  assert.match(hero, /class="btn btn-primary" href="issues\/\?level=beginner&(?:amp;)?sort=best"/);
  assert.match(hero, /class="btn btn-quiet" href="first-pr\/"/);
  assert.match(hero, /<form class="match" action="for-you\/" method="get"/);
  assert.match(hero, /<input[^>]*name="u"[^>]*required/);
  assert.match(hero, /<label class="match-label"[^>]*for="match-user"/);
  // Real faces from the contributor list, and the empty seat links to how to contribute to Radar.
  const faces = [...hero.matchAll(/<img [^>]*src="([^"]+)"[^>]*alt="([^"]*)"/g)];
  assert.ok(faces.length >= 20, `${faces.length} faces`);
  assert.match(hero, /<a class="you" href="[^"]+\/contribute">/);
});

test("every figure in the hero proof line links to where it is counted", () => {
  const proof = home.match(/<p class="proof">([\s\S]*?)<\/p>/)?.[1];
  assert.ok(proof);
  const links = [...proof.matchAll(/<a href="([^"]+)"><b>([\d,]+)<\/b>/g)];
  assert.equal(links.length, 4);
  for (const [, href] of links) assert.ok(!href.startsWith("http"), href);
  assert.match(proof, /<span class="fresh" data-ago="\d{4}-\d{2}-\d{2}T/);
});

test("the four doors each say who and what, and go to pages that exist", () => {
  const doors = home.match(/<ul class="doors-list"[\s\S]*?<\/ul>/)?.[0];
  const items = [...doors.matchAll(/<a href="([^"]+)"><span class="path-who" data-i18n="([^"]+)">[\s\S]*?<span class="path-what" data-i18n="([^"]+)">/g)];
  assert.equal(items.length, 4);
  for (const [, href, who, what] of items) {
    assert.equal(what, who.replace(/Who$/, "What"));
    const file = href.split(/[?#]/)[0];
    assert.ok(existsSync(new URL(`${file}index.html`, SITE)), href);
  }
});

// English only for now: other locales may miss a key and then show the home page in English.
test("every home string is keyed and has English text", () => {
  const all = messages();
  assert.equal(Object.keys(all).length, 17);
  const keys = new Set([...home.matchAll(/data-i18n(?:-html|-placeholder|-aria-label)?="(home\.[^"]+)"/g)].map((m) => m[1]));
  assert.ok(keys.size > 50, `${keys.size} keys`);
  for (const key of keys) assert.ok(all.en[key]?.trim(), `en is missing ${key}`);
  for (const [locale, table] of Object.entries(all)) {
    for (const key of Object.keys(table)) if (key.startsWith("home.")) assert.ok(Object.hasOwn(all.en, key), `${locale} has ${key}, English doesn't`);
  }
  for (const locale of ["ja", "ko", "zh", "hi", "bn", "th", "uk"]) {
    for (const key of ["home.title1", "home.ctaIssue", "home.doorsTitle"]) assert.notEqual(all[locale][key], all.en[key], `${locale} ${key}`);
  }
  for (const key of keys) assert.doesNotMatch(all.en[key], /—/, `${key} has an em dash`);
});

test("numbers inside translated sentences come from the data, not the dictionary", () => {
  for (const match of home.matchAll(/data-i18n-html="(home\.[^"]+)" data-i18n-values='([^']+)'/g)) {
    const values = JSON.parse(match[2].replace(/&quot;/g, '"'));
    for (const value of Object.values(values)) assert.match(String(value), /^[\w ,.]+$/, `${match[1]} ${value}`);
  }
});

test("dated rows carry the day they end, so the browser can drop them once they are past", () => {
  const rows = [...home.matchAll(/<li class="(?:drow|gantt-row)" data-until="(\d{4}-\d{2}-\d{2})"/g)];
  assert.ok(rows.length >= 4);
  const generated = JSON.parse(read("data/deadlines.json")).generated_at.slice(0, 10);
  for (const [, until] of rows) assert.ok(until >= generated, `${until} is already past at render`);
});

test("the published events keep their source and check date, and none has ended", () => {
  const events = JSON.parse(read("data/events.json"));
  const generated = JSON.parse(read("data/deadlines.json")).generated_at.slice(0, 10);
  assert.ok(Array.isArray(events) && events.length > 0);
  for (const event of events) {
    assert.match(event.url, /^https:\/\//, event.name);
    assert.match(event.checked, /^\d{4}-\d{2}-\d{2}$/, event.name);
    const end = event.end || event.start;
    if (end) assert.ok(end >= generated, `${event.name} ended ${end}`);
  }
});

test("deadlines.json lists program dates from the render day on, soonest first", () => {
  const data = JSON.parse(read("data/deadlines.json"));
  const day = data.generated_at.slice(0, 10);
  assert.ok(data.milestones.length > 0);
  const dates = data.milestones.map((m) => m.at);
  assert.deepEqual([...dates].sort(), dates);
  for (const m of data.milestones) {
    assert.ok(m.at >= day, `${m.program} ${m.at}`);
    assert.ok(["confirmed", "expected"].includes(m.status), m.status);
    assert.ok(["opens", "closes", "starts"].includes(m.what), m.what);
  }
});

// ---- site.js: dates and the announcement bar ----

function loadChrome(i18n) {
  const window = { RadarI18n: i18n, __radarChromeNoRun: true, matchMedia: () => ({ matches: false, addEventListener() {} }) };
  const context = { window, document: undefined, Intl, URLSearchParams, Date };
  vm.runInNewContext(read("assets/site.js"), context);
  return window.RadarChrome;
}

test("the announcement bar picks the next confirmed deadline and skips expected and past dates", () => {
  const { pickDeadline } = loadChrome();
  const now = new Date(2027, 0, 10, 12);
  const list = [
    { at: "2027-01-05", what: "closes", status: "confirmed", program: "Past" },
    { at: "2027-01-12", what: "closes", status: "expected", program: "Guess" },
    { at: "2027-01-13", what: "opens", status: "confirmed", program: "Opens" },
    { at: "2027-01-20", what: "closes", status: "confirmed", program: "Real" },
  ];
  assert.equal(pickDeadline(list, now).program, "Real");
  assert.equal(pickDeadline(list.slice(0, 3), now).program, "Opens");
  assert.equal(pickDeadline([list[0], list[1]], now), null);
  assert.equal(pickDeadline(undefined, now), null);
});

test("countdowns and past rows follow the reader's clock", () => {
  const { daysUntil, relativeDays, fillDates } = loadChrome();
  const now = new Date(2027, 0, 10, 23, 30);
  assert.equal(daysUntil("2027-01-10", now), 0);
  assert.equal(daysUntil("2027-01-15", now), 5);
  assert.equal(relativeDays(5, "en"), "in 5 days");
  assert.equal(relativeDays(0, "en"), "today");
  assert.equal(relativeDays(35, "en"), "in 5 weeks");
  const row = { attrs: { "data-until": "2027-01-09" }, hidden: false, getAttribute(n) { return this.attrs[n]; } };
  const keep = { attrs: { "data-until": "2027-01-10" }, hidden: false, getAttribute(n) { return this.attrs[n]; } };
  const parent = { classes: new Set(), classList: { toggle(name, on) { if (on) parent.classes.add(name); else parent.classes.delete(name); } } };
  const time = { attrs: { datetime: "2027-01-14" }, parentElement: parent, textContent: "", getAttribute(n) { return this.attrs[n]; } };
  const doc = {
    querySelectorAll: (sel) => (sel === "[data-until]" ? [row, keep] : sel === "time[data-countdown]" ? [time] : []),
  };
  fillDates(doc, now);
  assert.equal(row.hidden, true);
  assert.equal(keep.hidden, false);
  assert.equal(time.textContent, "in 4 days");
  assert.ok(parent.classes.has("is-soon"));
  // Amber is for something running out: a window that opens soon is not, and an empty data-until
  // (an undated event) never hides its row.
  const undated = { attrs: { "data-until": "" }, hidden: false, getAttribute(n) { return this.attrs[n]; } };
  const opensParent = { classes: new Set(), classList: { toggle(name, on) { if (on) opensParent.classes.add(name); else opensParent.classes.delete(name); } } };
  const opens = { attrs: { datetime: "2027-01-14", "data-countdown": "opens" }, parentElement: opensParent, textContent: "", getAttribute(n) { return this.attrs[n]; } };
  fillDates({ querySelectorAll: (sel) => (sel === "[data-until]" ? [undated] : sel === "time[data-countdown]" ? [opens] : []) }, now);
  assert.equal(undated.hidden, false);
  assert.equal(opens.textContent, "in 4 days");
  assert.ok(!opensParent.classes.has("is-soon"));
});

test("the home page counts the age of the list like /issues/ does, and gives the date when it can't", () => {
  const { fillDates } = loadChrome();
  const said = (now) => {
    const node = { textContent: "checked 2027-01-10 09:00 UTC", getAttribute: () => "2027-01-10T09:00:30+00:00" };
    fillDates({ querySelectorAll: (sel) => (sel === "[data-ago]" ? [node] : []) }, new Date(now));
    return node.textContent;
  };
  assert.equal(said("2027-01-10T09:41:00Z"), "checked 40 minutes ago");
  // 95 minutes are "1 hour ago" on both pages, not 2 hours here and 1 hour there.
  assert.equal(said("2027-01-10T10:35:30Z"), "checked 1 hour ago");
  assert.equal(said("2027-01-10T08:55:00Z"), "checked this minute");
  // The clock of this computer is more than ten minutes behind.
  assert.equal(said("2027-01-10T08:45:00Z"), "checked 2027-01-10 09:00 UTC");
  assert.equal(said("2020-01-01T00:00:00Z"), "checked 2027-01-10 09:00 UTC");
});

test("a time that ends in UTC keeps a space before the next word", () => {
  const late = (word) => {
    const { fillDates } = loadChrome({ t: (key, { ago }) => word.replace("{ago}", ago) });
    const node = { textContent: "", getAttribute: () => "2027-01-10T09:00:30+00:00" };
    fillDates({ querySelectorAll: (sel) => (sel === "[data-ago]" ? [node] : []) }, new Date("2020-01-01T00:00:00Z"));
    return node.textContent;
  };
  assert.equal(late("{ago}に確認"), "2027-01-10 09:00 UTC に確認");
  assert.equal(late("{ago}核对"), "2027-01-10 09:00 UTC 核对");
  assert.equal(late("{ago} 확인"), "2027-01-10 09:00 UTC 확인");
  assert.equal(late("geprüft {ago}"), "geprüft 2027-01-10 09:00 UTC");
});

// ---- No zoom on focus in iOS Safari (#1065) ----

test("the home username box is 16px on phones, so iOS Safari doesn't zoom in on tap", () => {
  // .match .input sets 15px and outranks the site-wide phone rule in style.css, so it needs its own.
  const css = read("assets/css/home.css");
  const phone = [...css.matchAll(/@media \(max-width: 40rem\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join("\n");
  assert.match(phone, /\.match \.input \{[^}]*font-size: 16px/);
  assert.match(read("assets/style.css"), /@media \(max-width: 40rem\) \{\s*:root :is\(input, select, textarea\)/);
});

test("the empty seat and the +N contributors link are named by the text they show, first", () => {
  // Voice control users say what they see (WCAG 2.5.3), so neither link may hide its text behind an
  // aria-label; the extra words come after it in a visually hidden span.
  const seat = home.match(/<a class="you"[^>]*>([\s\S]*?)<\/a>/);
  assert.ok(seat, "the seat is on the page");
  assert.doesNotMatch(seat[0], /aria-label/);
  assert.match(seat[1], /^<span data-i18n="home\.you">you<\/span><span class="visually-hidden"> \(<span data-i18n="home\.youSeatLabel">Your seat: [^<]+<\/span>\)<\/span>$/);
  const more = home.match(/<li class="wall-more"><a [^>]*>([\s\S]*?)<\/a>/);
  assert.ok(more, "the wall has more contributors than it shows, so it ends with a +N link");
  assert.doesNotMatch(more[0], /aria-label/);
  assert.match(more[1], /^\+[\d,]+<span class="visually-hidden"> more, see all [\d,]+ contributors<\/span>$/);
});
