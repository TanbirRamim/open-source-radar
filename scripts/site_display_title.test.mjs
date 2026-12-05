import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const source = app.match(/  const LEADING_SHORTCODES = [^\n]+\n  function displayTitle\(title\) \{[\s\S]*?\n  \}\n/)[0];
const radar = readFileSync(new URL("./radar.py", import.meta.url), "utf8");
const displayTitle = new Function(`${source}; return displayTitle;`)();

test("leading emoji shortcodes are dropped", () => {
  assert.equal(displayTitle(":memo: Publish the binary"), "Publish the binary");
  assert.equal(displayTitle(":bug: :fire:  Crash   on start"), "Crash on start");
});

test("shortcode names with + or - are dropped too", () => {
  assert.equal(displayTitle(":+1: Thanks for the docs"), "Thanks for the docs");
  assert.equal(displayTitle(":-1: Not a fan"), "Not a fan");
  assert.equal(displayTitle(":white-check-mark: Close stale issues"), "Close stale issues");
});

test("shortcodes elsewhere and a title that is only a shortcode are kept", () => {
  assert.equal(displayTitle("Fix :memo: rendering"), "Fix :memo: rendering");
  assert.equal(displayTitle("Ratio 1:2: wrong"), "Ratio 1:2: wrong");
  assert.equal(displayTitle(":memo:"), ":memo:");
});

test("every place that shows a title uses the helper", () => {
  assert.doesNotMatch(app, /textContent = issue\.title;/);
  assert.match(app, /title\.textContent = displayTitle\(issue\.title\);/);
  assert.match(app, /link\.textContent = displayTitle\(issue\.title\);/);
  assert.match(app, /title\.title = `\$\{displayTitle\(issue\.title\)\} #\$\{issue\.number\}`;/);
});

test("the pattern matches _LEADING_SHORTCODES in radar.py", () => {
  // Both sides must drop the same prefixes, or the live site and the static pages disagree.
  const py = radar.match(/^_LEADING_SHORTCODES = re\.compile\(r"(.+)"\)$/m)[1];
  const js = app.match(/const LEADING_SHORTCODES = \/(.+)\/;/)[1];
  assert.equal(js, py);
});

test("tabs and newlines after a shortcode count as spaces", () => {
  assert.equal(displayTitle(":memo:\tPublish\n the binary"), "Publish the binary");
  assert.equal(displayTitle("  :memo: Publish  "), "Publish");
});
