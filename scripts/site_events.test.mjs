// /events/ (scripts/pages/events.py) and its script, assets/events.js. The page is generated, so run
// `radar.py render` first (CI does).
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const SITE = new URL("../site/", import.meta.url);
const read = (path) => readFileSync(new URL(path, SITE), "utf8");
const page = read("events/index.html");
const head = page.split("</head>")[0];
const main = page.split('<main')[1].split("</main>")[0].split("<!-- chrome:next")[0];
const scan = JSON.parse(read("data/deadlines.json")).generated_at.slice(0, 10);

function english() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18nSource().replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m.en;
}

function loadScript() {
  const context = { window: { __radarEventsNoRun: true }, URLSearchParams, Intl, Date, Math, JSON, Number, String };
  vm.runInNewContext(read("assets/events.js"), context);
  return context.window.RadarEvents;
}

const squash = (text) => text.replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&#x27;|&#39;/g, "'").replace(/&quot;/g, '"').replace(/\s+/g, " ").trim();

// ---- The page ----

test("the events page loads only what it needs", () => {
  assert.doesNotMatch(page, /issues\.json/);
  assert.doesNotMatch(page, /assets\/app\.js/);
  assert.match(head, /<script src="\.\.\/assets\/events\.js" defer><\/script>/);
  assert.match(head, /assets\/css\/events\.css/);
  assert.match(head, /assets\/i18n\/pages\/events\.js/);
  assert.match(head, /type="text\/calendar"[^>]*href="\.\.\/feeds\/events\.ics"/);
  assert.doesNotMatch(page, /fonts\.googleapis|fonts\.gstatic/);
});

test("one link passes all the pins of the map", () => {
  const frame = page.match(/<div class="ev-map-frame">([\s\S]*?)<\/svg>/)[1];
  const first = frame.match(/<a\b[^>]*>[^<]*/)[0];
  assert.equal(first, '<a class="ev-skip" href="#regions-title" data-i18n="events.skipMap">Skip the map');
  assert.ok((frame.match(/<a class="pin/g) || []).length > 1, "the pins are links");
  // It lands after the map, on the heading of the list the pins' events are in.
  assert.ok(page.indexOf('id="regions-title"') > page.indexOf("</figure>"));
  const css = read("assets/css/events.css");
  assert.match(css, /\.ev-skip:not\(:focus\) \{[^}]*clip-path: inset\(50%\)/, "out of sight until it has focus");
});

test("every keyed string on the page is the English text in the dictionary", () => {
  const en = english();
  const keys = [];
  for (const match of main.matchAll(/<(\w+)[^>]*data-i18n="(events\.[^"]+)"([^>]*)>([\s\S]*?)<\/\1>/g)) {
    const [, , key, rest, inner] = match;
    keys.push(key);
    assert.ok(en[key], `${key} is in the English table`);
    let text = en[key];
    const values = match[0].match(/data-i18n-values='([^']+)'/);
    if (values || rest.includes("data-i18n-values")) {
      for (const [name, value] of Object.entries(JSON.parse((values?.[1] || "{}").replace(/&quot;/g, '"')))) text = text.replaceAll(`{${name}}`, value);
    }
    assert.equal(squash(inner), squash(text), key);
  }
  assert.ok(keys.length > 40, `${keys.length} keyed strings`);
  for (const [key, text] of Object.entries(en)) {
    if (key.startsWith("events.")) assert.doesNotMatch(text, /—/, `${key} has an em dash`);
  }
});

test("nothing on the page has already ended at render time", () => {
  const untils = [...main.matchAll(/data-until="(\d{4}-\d{2}-\d{2})"/g)].map((m) => m[1]);
  assert.ok(untils.length > 40);
  for (const until of untils) assert.ok(until >= scan, `${until} is before the scan day ${scan}`);
  for (const [, at] of main.matchAll(/data-end="(\d{4}-\d{2}-\d{2}T[^"]+)"/g)) assert.ok(at.slice(0, 10) >= scan, at);
});

test("every event row links its official page, says when it was checked and whether its dates are confirmed", () => {
  const rows = [...main.matchAll(/<li class="ev-row"[\s\S]*?<\/li>/g)].map((m) => m[0]);
  assert.ok(rows.length > 40);
  for (const row of rows) {
    assert.match(row, /<h4 class="ev-name"><a href="https:\/\//);
    assert.match(row, /checked \d{1,2} [A-Z][a-z]{2} \d{4}/);
    assert.match(row, /tag-confirmed|tag-expected/);
    if (/tag-expected/.test(row) && /data-start/.test(row)) assert.match(row, /Why expected:|no dates yet|not announced/);
  }
});

test("months after the first two are folded, so phones don't get an endless page", () => {
  const months = [...main.matchAll(/<details class="fold ev-month" id="m-[^"]+"( open)?>/g)];
  assert.ok(months.length > 6);
  assert.deepEqual(months.slice(0, 3).map((m) => Boolean(m[1])), [true, true, false]);
  assert.ok(months.slice(2).every((m) => !m[1]));
});

test("the calendar links point at files that were written", () => {
  assert.ok(existsSync(new URL("feeds/events.ics", SITE)));
  const links = [...main.matchAll(/href="\.\.\/feeds\/events\/([a-z0-9-]+)\.ics"/g)].map((m) => m[1]);
  assert.ok(links.length > 30);
  for (const id of links) assert.ok(existsSync(new URL(`feeds/events/${id}.ics`, SITE)), id);
  const full = readFileSync(new URL("feeds/events.ics", SITE)).toString("utf8");
  assert.match(full, /^BEGIN:VCALENDAR\r\n/);
  assert.match(full, /STATUS:CONFIRMED/);
});

test("the published data keeps sources and dates, and gives calls their rule and next times", () => {
  const events = JSON.parse(read("data/events.json"));
  assert.ok(Array.isArray(events) && events.length > 50);
  const nco = events.find((e) => e.id === "k8s-nco");
  assert.equal(nco.schedule_text, "Third Tuesday of each month");
  assert.ok(nco.next.length >= 1 && nco.next.every((at) => /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z$/.test(at)));
  for (const event of events) {
    assert.match(event.url, /^https:\/\//);
    assert.match(event.checked, /^\d{4}-\d{2}-\d{2}$/);
  }
});

// ---- assets/events.js ----

test("countdowns say on now, today, tomorrow and in N days on the reader's clock", () => {
  const { countdownText } = loadScript();
  const now = new Date(2027, 0, 10, 12, 0);
  assert.equal(countdownText("2027-01-08", "2027-01-15", now), "On now");
  assert.equal(countdownText("2027-01-10", "2027-01-10", now), "On now");
  assert.equal(countdownText("2027-01-11", "2027-01-11", now), "tomorrow");
  assert.equal(countdownText("2027-01-15", "2027-01-16", now), "in 5 days");
  assert.equal(countdownText("2027-02-07", "2027-02-07", now), "in 4 weeks");
  assert.equal(countdownText("2027-05-10", "2027-05-12", now), "in 4 months");
});

test("filters read from the URL and match rows by kind, region, format, beginner and time range", () => {
  const { readState, isActive, rowMatches } = loadScript();
  const state = readState("?kind=conference&region=europe&format=in-person&beginner=1&when=30");
  assert.equal(state.kind, "conference");
  assert.equal(state.when, "30");
  assert.equal(isActive(state), true);
  assert.equal(isActive(readState("?when=7&utm_source=x")), false, "unknown values are ignored");
  const row = (data) => ({ dataset: { kind: "conference", region: "europe", format: "in-person", bf: "1", start: "2027-01-20", ...data } });
  assert.equal(rowMatches(row(), state, "2027-01-01"), true);
  assert.equal(rowMatches(row({ start: "2027-03-01" }), state, "2027-01-01"), false, "outside 30 days");
  assert.equal(rowMatches(row({ format: "hybrid" }), state, "2027-01-01"), true, "hybrid counts as in person");
  assert.equal(rowMatches(row({ format: "online" }), state, "2027-01-01"), false);
  assert.equal(rowMatches(row({ bf: "0" }), state, "2027-01-01"), false);
  assert.equal(rowMatches(row({ region: "africa" }), state, "2027-01-01"), false);
  assert.equal(rowMatches({ dataset: { kind: "conference" } }, readState("?when=90"), "2027-01-01"), false, "undated rows drop out of a time range");
});

test("the night side is a closed path inside the map and wraps the right pole", () => {
  const { nightPath, sunPosition } = loadScript();
  const winter = new Date(Date.UTC(2026, 11, 21, 12));
  const summer = new Date(Date.UTC(2027, 5, 21, 12));
  assert.ok(sunPosition(winter)[1] < -23 && sunPosition(summer)[1] > 23);
  // At noon UTC the sun is over the prime meridian, give or take the equation of time.
  assert.ok(Math.abs(sunPosition(winter)[0]) < 5);
  for (const [date, edge] of [[winter, "-1"], [summer, "66.5"]]) {
    const d = nightPath(date);
    assert.match(d, /^M-0\.50 /);
    assert.match(d, new RegExp(`L179\\.50 ${edge.replace(".", "\\.")}L-0\\.50 ${edge.replace(".", "\\.")}Z$`));
  }
});

test("a map pin's name starts with the count it shows (label in name)", () => {
  const pins = [...main.matchAll(/<a class="pin[^"]*" [^>]*aria-label="([^"]*)" data-tip="([^"]*)"[^>]*>([\s\S]*?)<\/a>/g)];
  assert.ok(pins.length > 5, "the map has pins");
  let counted = 0;
  const unescape = (text) => text.replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&");
  for (const [, raw, tip, inside] of pins) {
    const label = unescape(raw);
    const count = inside.match(/<text class="pin-count"[^>]*>(\d+)<\/text>/);
    if (!count) {
      assert.doesNotMatch(label, /^\d+ events in /, label);
      continue;
    }
    counted += 1;
    assert.match(label, new RegExp(`^${count[1]} events in `), label);
    // The count is the number of events in the pin's tooltip, and each of them is named.
    const rows = JSON.parse(unescape(tip)).rows;
    assert.equal(rows.length, Number(count[1]), label);
    for (const [name] of rows) assert.ok(label.includes(name), `${name} missing from ${label}`);
  }
  assert.ok(counted > 0, "some pins group several events");
});

test("a text link's name starts with its visible text, so voice control can say it", () => {
  const links = [...main.matchAll(/<a [^>]*aria-label="([^"]*)"[^>]*>([^<]+)<\/a>/g)];
  assert.ok(links.some(([, , text]) => text === "Add to calendar"), "the page has Add to calendar links");
  for (const [, label, text] of links) assert.ok(label.startsWith(text.trim()), `${text} -> ${label}`);
});
