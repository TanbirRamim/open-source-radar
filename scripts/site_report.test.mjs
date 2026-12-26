import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const script = readFileSync(new URL("../site/assets/report.js", import.meta.url), "utf8");
const window = {};
vm.runInNewContext(script, { window });
const report = window.RadarReport;

test("wrap keeps every line inside the width", () => {
  const measure = (text) => text.length * 10;
  const lines = report.wrap("Half of the free beginner issues are older than a year", 200, measure);
  assert.ok(lines.length > 1);
  assert.ok(lines.every((line) => measure(line) <= 200 || !line.includes(" ")));
  assert.equal(lines.join(" "), "Half of the free beginner issues are older than a year");
});

test("layout scales bars to the largest value and stacks rows", () => {
  const box = report.layout({ rows: [["a", 50, "50"], ["b", 100, "100"], ["c", 0, "0"]] }, 2);
  assert.equal(box.bars.length, 3);
  assert.ok(box.bars[1].width > box.bars[0].width);
  assert.equal(box.bars[2].width, 2);
  assert.ok(box.bars[1].y > box.bars[0].y);
  assert.ok(box.height > box.bars[2].y);
  const pct = report.layout({ rows: [["a", 50, "50%"]], max: 100 }, 1);
  assert.equal(pct.top, 100);
});

test("fileName keeps only safe characters", () => {
  assert.equal(report.fileName("age"), "radar-report-age.png");
  assert.equal(report.fileName("../x y"), "radar-report-xy.png");
});
