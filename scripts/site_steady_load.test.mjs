// A page holds still while it loads: what a script fills in or reveals after the first paint has its place
// kept from the start, and a place that stays empty is given back. CI has no browser to measure layout shift
// with, so these tests check the rules and the markup that decide it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { parse, px, sheet, value } from "./css_rules.mjs";

const style = parse(sheet("style.css"));
const space = Object.fromEntries(Object.entries(style.find((rule) => rule.selectors.includes(":root")).declarations).filter(([name]) => name.startsWith("--space-")));
const WIDTHS = [320, 375, 480, 481, 640, 641, 768, 1024, 1280, 1440].map((width) => ({ width, height: 800 }));

// ---- The deadline bar ----

test("the deadline bar holds its place from the first paint, and only when a script can fill it", () => {
  const plain = [".announce", ".announce[hidden]"];
  const js = [...plain, ".js:not(.no-site) .announce[hidden]"];
  for (const screen of WIDTHS) {
    assert.equal(value(style, plain, "display", screen), "none", `no script, no gap at ${screen.width}`);
    assert.equal(value(style, js, "display", screen), "block", `the place is held at ${screen.width}`);
    // Out of sight for screen readers too until it says something.
    assert.equal(value(style, js, "visibility", screen), "hidden");
    assert.equal(value(style, [...js, ".js .announce.is-empty[hidden]"], "display", screen), "none", "nothing to show, no gap");
  }
});

test("the deadline bar is as tall empty as it is with any message", () => {
  for (const screen of WIDTHS) {
    const held = px(value(style, [".announce-inner"], "min-height", screen));
    assert.equal(value(style, [".announce-inner"], "flex-wrap", screen), null, "the countdown never drops to a line of its own");
    const padding = 2 * px(value(style, [".announce-inner"], "padding-block", screen), space);
    let text;
    if (screen.width <= 480) {
      // One or two lines beside the countdown. The clamp ends a longer message at two.
      const link = (property) => value(style, [".announce-text a"], property, screen);
      assert.equal(link("-webkit-line-clamp"), "2");
      assert.equal(link("overflow"), "hidden");
      assert.equal(px(link("margin-block")), -px(link("padding-block")), "the link's padding takes no height");
      assert.ok(px(link("padding-block")) <= 3, "a third line can't show inside the padding");
      const size = px(value(style, [".announce-text"], "font-size", screen));
      const line = Number(value(style, [".announce-text"], "line-height", screen));
      assert.ok(size * line + 2 * px(link("padding-block")) >= 24, "one line is still a 24px target");
      text = 2 * size * line;
    } else {
      assert.equal(value(style, [".announce-text"], "white-space", screen), "nowrap");
      text = 0.875 * 16 * 1.6;
    }
    assert.ok(text + padding <= held, `${text + padding}px of content in ${held}px at ${screen.width}`);
  }
});

function bar(response, now = new Date(2027, 0, 10, 12), AbortSignal = undefined) {
  const classes = new Set();
  const when = { setAttribute() {} };
  const text = { replaceChildren(link) { this.link = link; }, after() {} };
  const node = {
    hidden: true, classes, classList: { add: (name) => classes.add(name) },
    getAttribute: (name) => (name === "data-src" ? "data/deadlines.json" : null),
    querySelector: (selector) => (selector === ".announce-more" ? { getAttribute: () => "programs/" } : when),
  };
  const doc = {
    getElementById: (id) => ({ announce: node, "announce-text": text })[id] ?? null,
    createElement: () => ({}), addEventListener() {},
  };
  const window = { __radarChromeNoRun: true, AbortSignal };
  vm.runInNewContext(sheet("site.js"), { window, document: undefined, Intl, URLSearchParams, Date, encodeURIComponent, fetch: async (url, init) => response(init) });
  return { node, text, done: window.RadarChrome.setupAnnounce(doc, now) };
}
const json = (data) => () => ({ ok: true, json: async () => data });

test("a deadline request that never answers gives the place back after a while", async () => {
  let waited = 0;
  const limit = { timeout(ms) { waited = ms; const stop = new AbortController(); setImmediate(() => stop.abort()); return stop.signal; } };
  const { node, done } = bar(({ signal }) => new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason))), undefined, limit);
  await done;
  assert.ok(waited >= 5000 && waited <= 15000, "long enough for a slow connection");
  assert.ok(node.classes.has("is-empty"));
});

test("when site.js or resources.js fails to load, what waited for it shows", () => {
  const head = readFileSync(new URL("../site/resources/index.html", import.meta.url), "utf8").match(/<script>\s*(\/\/ Theme, tracker state[\s\S]*?)<\/script>/)[1];
  const failed = (src) => {
    const classes = new Set();
    let onError = null;
    vm.runInNewContext(head, {
      document: { documentElement: { classList: { add: (name) => classes.add(name) }, dataset: {} } },
      localStorage: { getItem: () => null }, navigator: { languages: ["en"] },
      addEventListener: (type, fn, capture) => { if (type === "error" && capture) onError = fn; }, // these don't bubble
    });
    onError({ target: { src } });
    return [...classes].join(" ");
  };
  assert.equal(failed("https://radar.example/assets/site.js?v=1"), "js no-site");
  assert.equal(failed("https://radar.example/assets/resources.js"), "js no-resources");
  assert.equal(failed("https://radar.example/assets/i18n/pages/resources.js"), "js", "its translations are another file");
  assert.equal(failed(undefined), "js");
  assert.equal(value(parse(sheet("css/resources.css")), [".no-resources .res-filters"], "display", { width: 375, height: 812 }), "none", "no filters that do nothing");
});

test("with a deadline ahead the bar shows; with none, or no answer, its place is given back", async () => {
  const ahead = { at: "2027-01-20", what: "closes", status: "confirmed", program: "Season of KDE", id: "kde" };
  const shown = bar(json({ milestones: [ahead] }));
  await shown.done;
  assert.equal(shown.node.hidden, false);
  assert.match(shown.text.link.textContent, /Season of KDE/);
  assert.ok(!shown.node.classes.has("is-empty"));

  for (const [why, response] of [
    ["every date is past", json({ milestones: [{ ...ahead, at: "2027-01-09" }] })],
    ["only expected dates", json({ milestones: [{ ...ahead, status: "expected" }] })],
    ["an empty file", json({})],
    ["a 404", () => ({ ok: false })],
    ["no connection", () => { throw new TypeError("Failed to fetch"); }],
  ]) {
    const empty = bar(response);
    await empty.done;
    assert.equal(empty.node.hidden, true, why);
    assert.ok(empty.node.classes.has("is-empty"), why);
  }
});

// ---- The web font ----

test("the stand-in font has a real bold of its own, so headings break their lines where the web font does", () => {
  const faces = [...sheet("style.css").matchAll(/@font-face \{([^}]*)\}/g)].map(([, body]) => Object.fromEntries(body.trim().split(";").filter((line) => line.trim()).map((line) => {
    const [name, ...rest] = line.split(":");
    return [name.trim(), rest.join(":").trim()];
  })));
  const standIns = faces.filter((face) => face["font-family"] === '"Radar Sans Fallback"');
  assert.deepEqual(standIns.map((face) => face["font-weight"]), ["100 500", "600 900"]);
  const [regular, bold] = standIns;
  for (const name of regular.src.match(/"[^"]+"/g)) assert.doesNotMatch(name, /Bold/);
  for (const name of bold.src.match(/"[^"]+"/g)) assert.match(name, /Bold/, "regular Arial thickened by the browser is too narrow");
  // Measured on the text of 16 pages the web font is 104.3% of Arial at 400 and 99.8% of Arial Bold at 600. A
  // little under that kept the most lines in place.
  assert.ok(Math.abs(parseFloat(regular["size-adjust"]) - 104.25) < 2);
  assert.ok(Math.abs(parseFloat(bold["size-adjust"]) - 99.75) < 2);
  for (const metric of ["ascent-override", "descent-override", "line-gap-override"]) assert.equal(regular[metric], bold[metric]);
  // Every weight the site sets is one of the web font's.
  const web = faces.find((face) => face["font-family"] === '"Schibsted Grotesk"');
  assert.equal(web["font-weight"], "400 900");
});

// ---- Parts a script used to add or take away after the first paint ----

const page = (path) => readFileSync(new URL(`../site/${path}index.html`, import.meta.url), "utf8");

test("filter forms are on the page from the start, and hidden only without JavaScript", () => {
  for (const [path, selector, css] of [
    ["resources/", ".res-filters", "css/resources.css"],
    ["stories/", ".st-filters", "css/stories.css"],
    ["welcoming/", ".board-controls", "style.css"],
    ["adopt/", ".board-controls", "style.css"],
  ]) {
    const tag = page(path).match(new RegExp(`<(?:form|div) class="${selector.slice(1)}"[^>]*>`))?.[0];
    assert.ok(tag, `/${path} has ${selector}; run radar.py render first`);
    assert.doesNotMatch(tag, /hidden/, path);
    for (const screen of WIDTHS) assert.equal(value(parse(sheet(css)), [`html:not(.js) ${selector}`], "display", screen), "none", `${selector} without JavaScript`);
  }
});

test("a guide chapter folds its chapter list before the first paint on narrow screens", () => {
  const html = page("learn/setup/");
  const inline = html.match(/<\/details>\s*<script>([^<]*)<\/script>\s*<\/nav>/)?.[1];
  assert.ok(inline, "right after the list, so the browser runs it before it paints the chapter");
  assert.match(html, /<details class="ch-nav-fold" open>/, "open without JavaScript");
  for (const narrow of [true, false]) {
    const fold = { open: true };
    const asked = [];
    vm.runInNewContext(inline, { matchMedia: (query) => { asked.push(query); return { matches: narrow }; }, document: { currentScript: { previousElementSibling: fold } } });
    assert.equal(fold.open, !narrow);
    // The same width as the script that keeps the fold in step afterwards.
    assert.ok(sheet("learn.js").includes(`matchMedia("${asked[0]}")`));
  }
});

test("long topics on /resources/ are folded from the first paint, the same rows the script folds", () => {
  const html = page("resources/");
  const fold = Number(html.match(/data-fold="(\d+)"/)[1]);
  const groups = [...html.matchAll(/<section class="res-group"[\s\S]*?<\/section>/g)].map(([group]) => [...group.matchAll(/<li class="res-item"[^>]*>/g)].map(([tag]) => tag.includes(" data-folded")));
  assert.ok(groups.some((rows) => rows.length > fold + 1), "some topic is long enough to fold");
  for (const rows of groups) assert.deepEqual(rows, rows.map((_, n) => rows.length > fold + 1 && n >= fold));
  assert.match(sheet("resources.js"), /hits\.length > FOLD \+ 1/);
  const css = parse(sheet("css/resources.css"));
  const wait = ".js:not(.no-resources) .res-layout:not(.res-ready) .res-item[data-folded]";
  for (const screen of WIDTHS) assert.equal(value(css, [wait], "display", screen), "none");
  // On narrow screens the topic list gives way to the Topic select, from the start too.
  assert.equal(value(css, [".js:not(.no-resources) .res-side"], "display", { width: 1024, height: 800 }), "none");
  assert.equal(value(css, [".js:not(.no-resources) .res-side"], "display", { width: 1025, height: 800 }), null);
});

test("someone who tracks nothing sees the tracker at once; someone who does never reads that they don't", () => {
  const ready = "html[data-tracking] .my-prs:not([data-ready])";
  for (const screen of WIDTHS) {
    assert.equal(value(style, ["html:not(.js) .my-prs"], "display", screen), "none");
    assert.equal(value(style, ["html:not(.js) .first-pr-progress"], "display", screen), "none");
    assert.equal(value(style, [ready], "visibility", screen), "hidden");
    assert.equal(value(style, [`${ready} > *`], "display", screen), "none");
  }
});
