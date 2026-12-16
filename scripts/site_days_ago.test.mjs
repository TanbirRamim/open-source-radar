import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

const FIXED_NOW = Date.parse("2026-12-16T12:00:00Z");

class FakeDate extends Date {
  static now() {
    return FIXED_NOW;
  }
}

const context = {
  Date: FakeDate,
  numberFormat: new Intl.NumberFormat("en"),
  t(key, params) {
    return params ? `${key}:${params.count}:${params.n}` : key;
  },
};

vm.runInNewContext(extractFunction(appSource, "daysAgo"), context);

const { daysAgo } = context;

test("daysAgo returns today for same-day and future dates", () => {
  assert.equal(daysAgo("2026-12-16"), "time.today");
  assert.equal(daysAgo("2026-12-17"), "time.today");
});

test("daysAgo returns yesterday for 1 day ago", () => {
  assert.equal(daysAgo("2026-12-15"), "time.yesterday");
});

test("daysAgo switches from days to months at 60 days", () => {
  assert.equal(daysAgo("2026-10-18"), "time.days:59:59");
  assert.equal(daysAgo("2026-10-17"), "time.months:2:2");
});

test("daysAgo caps months at 11 before flipping to years at 365 days", () => {
  // 364 days ago (~11.97 months -> Math.round(364/30) = 12, capped at 11)
  assert.equal(daysAgo("2025-12-17"), "time.months:11:11");
  // 365 days ago -> 1 year
  assert.equal(daysAgo("2025-12-16"), "time.year:1:1");
  // 730 days ago -> 2 years
  assert.equal(daysAgo("2024-12-16"), "time.years:2:2");
});
