import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/issues/index.html");
const app = read("../site/assets/app.js");
const css = read("../site/assets/style.css");
const trackerSource = read("../site/assets/tracker.js");

function loadTracker() {
  const context = { window: {} };
  vm.runInNewContext(trackerSource, context);
  return context.window.RadarTracker;
}

function memoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, value),
    removeItem: (key) => map.delete(key),
  };
}

test("nextStatus advances claimed -> forked -> pr -> merged and stops after merged", () => {
  const { nextStatus } = loadTracker();
  assert.equal(nextStatus("claimed"), "forked");
  assert.equal(nextStatus("forked"), "pr");
  assert.equal(nextStatus("pr"), "merged");
  assert.equal(nextStatus("merged"), null);
  assert.equal(nextStatus("unknown"), null);
  assert.equal(nextStatus(undefined), null);
});

test("tracked status survives a reload through storage", () => {
  const { load, track, setStatus, nextStatus, save } = loadTracker();
  const store = memoryStorage();
  const issue = { url: "https://github.com/acme/widget/issues/7", repo: "acme/widget", title: "Fix button" };

  let state = load(store);
  state = track(state, issue, "2026-12-21");
  state = setStatus(state, issue.url, nextStatus(state[issue.url].status), "2026-12-21");
  assert.equal(state[issue.url].status, "claimed");
  state = setStatus(state, issue.url, nextStatus(state[issue.url].status), "2026-12-21");
  save(store, state);

  const reloaded = load(store);
  assert.equal(reloaded[issue.url].status, "forked");
  assert.equal(reloaded[issue.url].repo, "acme/widget");
  assert.equal(reloaded[issue.url].title, "Fix button");
});

test("today() uses the local calendar day, not the UTC one", () => {
  const { today } = loadTracker();
  assert.equal(today(new Date(2026, 11, 21, 0, 30)), "2026-12-21");
  assert.equal(today(new Date(2026, 0, 5, 23, 59)), "2026-01-05");
});

test("issue card template includes Track this controls and index loads tracker.js before app.js", () => {
  assert.match(index, /<a class="fork-repo"[^>]*>Fork<\/a>\n\s*<button type="button" class="link-button track-issue" aria-pressed="false">Track this<\/button>/);
  assert.match(index, /<span class="track-controls" hidden>/);
  assert.match(index, /<span class="track-status"><\/span>/);
  assert.match(index, /<button type="button" class="link-button track-next"><\/button>/);
  assert.match(index, /<button type="button" class="link-button track-stop">Stop tracking<\/button>/);
  assert.match(index, /<script src="\.\.\/assets\/tracker\.js" defer><\/script>\n\s*<script src="\.\.\/assets\/app\.js" defer><\/script>/);
});

test("app.js wires accessible controls, persistence, forkUrl on forked, and focus management", () => {
  assert.match(app, /trackedIssues = tracker \? tracker\.load\(siteStorage\(\)\) : \{\}/);
  assert.match(app, /trackButton\.setAttribute\("aria-pressed", "false"\)/);
  assert.match(app, /trackButton\.setAttribute\("aria-label"/);
  assert.match(app, /trackNext\.setAttribute\("aria-label"/);
  assert.match(app, /trackStop\.setAttribute\("aria-label"/);
  assert.match(app, /if \(next === "forked"\) window\.open\(forkUrl\(repo\), "_blank", "noopener"\)/);
  assert.match(app, /querySelector\("summary"\) \?\? trackButton\)\.focus\(\)/);
});

test("both card pages link to the shared claim step", () => {
  for (const [html, script] of [[index, app], [read("../site/for-you/index.html"), read("../site/assets/for-you.js")]]) {
    assert.match(html, /<a class="link-button track-claim" target="_blank" rel="noopener" hidden><\/a>/);
    assert.match(script, /tracker\.nextStep\(issue\.url, entry\)/);
    assert.match(script, /trackClaim\.href = step\.href/);
    assert.match(script, /trackerText\("go\.stepClaim", "comment to claim it"\)/);
  }
});

test("a tracked issue can be marked claimed from the card, so it never gets stuck at Tracking", () => {
  for (const script of [app, read("../site/assets/for-you.js")]) {
    assert.match(script, /next === "claimed"\s*\? trackerText\("tracker\.claimedIt", "I've claimed it"\)/);
    assert.doesNotMatch(script, /status (?:!==|===) "tracked" (?:\?|&&) (?:null|tracker\.nextStatus)/, "the button isn't switched off for tracked issues");
  }
  for (const code of ["bn", "de", "es", "fr", "hi", "id", "it", "ja", "ko", "pl", "pt", "th", "tr", "uk", "vi", "zh"]) {
    const locale = read(`../site/assets/i18n/${code}.js`);
    for (const key of ["tracker.status.tracked", "tracker.claimedIt", "go.stepClaim", "go.nextStepFormat"]) {
      assert.ok(locale.includes(`"${key}": "`), `${code} has ${key}`);
    }
  }
});

test("tracker controls are styled for light/dark themes and omitted from print", () => {
  assert.match(css, /\.track-issue \{ font-size: var\(--step--1\)/);
  assert.match(css, /\.track-status \{[\s\S]*var\(--teal-strong\)/);
  assert.match(css, /\.track-status\[data-status="merged"\]/);
  assert.match(css, /\.hidden-repos, \.track-issue, \.track-controls,/);
});

// Two tabs: /first-pr/ changes an issue while a home tab is open. The card logic can't run without
// the whole page, so this checks the wiring; tracker.update itself is tested with two simulated
// tabs in site_tracker_sync.test.mjs.
test("home page cards write through tracker.update and redraw when another tab changes the list", () => {
  assert.doesNotMatch(app, /tracker\.save\(/, "no whole-list write from the copy this tab loaded");
  assert.equal((app.match(/tracker\.update\(siteStorage\(\)/g) || []).length, 3, "track, next and stop each start from storage");
  assert.match(app, /window\.addEventListener\("storage"/);
  assert.match(app, /event\.key !== tracker\.KEY/);
});

test("a card shows Done for an issue marked done on /first-pr/, without a Next button", () => {
  assert.match(app, /done: "Done"/);
  assert.match(app, /const shown = entry\.done \? "done" : entry\.status;/);
  assert.match(app, /const next = entry\.done \? null : tracker\.nextStatus\(entry\.status\);/);
});
