import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../site/assets/tracker.js", import.meta.url), "utf8");
const context = { window: {} };
vm.runInNewContext(source, context);
const { STATUSES, load, track, setStatus, untrack, save } = context.window.RadarTracker;

const ONE = "https://github.com/a/one/issues/1";
const TWO = "https://github.com/b/two/issues/2";
const issue = { url: ONE, repo: "a/one", title: "Fix typo" };
const other = { url: TWO, repo: "b/two", title: "Add example" };
// The script runs in its own vm realm, so compare plain data instead of object identity.
const plain = (value) => JSON.parse(JSON.stringify(value));

function storage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, value),
    removeItem: (key) => map.delete(key),
  };
}

test("the statuses run from claimed to merged in order", () => {
  assert.deepEqual([...STATUSES], ["claimed", "forked", "pr", "merged"]);
});

test("load returns an empty object when nothing is tracked", () => {
  assert.deepEqual(plain(load(storage())), {});
});

test("load survives broken JSON", () => {
  assert.deepEqual(plain(load(storage({ "radar-tracked-issues": "{not json" }))), {});
});

test("load ignores JSON that is not an object", () => {
  for (const raw of ["[]", '"text"', "42", "null"]) {
    assert.deepEqual(plain(load(storage({ "radar-tracked-issues": raw }))), {});
  }
});

test("load drops entries that are not objects or have an unknown status", () => {
  const raw = JSON.stringify({
    [ONE]: { status: "pr", repo: "a/one", title: "Fix typo", updated: "2026-12-17" },
    [TWO]: { status: "shipped" },
    "https://github.com/c/three/issues/3": "claimed",
    "https://github.com/d/four/issues/4": null,
  });
  assert.deepEqual(Object.keys(load(storage({ "radar-tracked-issues": raw }))), [ONE]);
});

test("track starts an issue as claimed without mutating the input", () => {
  const state = {};
  const next = track(state, issue, "2026-12-18");
  assert.deepEqual(plain(state), {});
  assert.deepEqual(plain(next[ONE]), {
    status: "claimed",
    repo: "a/one",
    title: "Fix typo",
    updated: "2026-12-18",
    since: "2026-12-18",
  });
});

test("track keeps the progress of an issue that is already tracked", () => {
  const state = { [ONE]: { status: "pr", repo: "a/one", title: "Fix typo", updated: "2026-12-17" } };
  const next = track(state, issue, "2026-12-18");
  assert.equal(next[ONE].status, "pr");
  assert.equal(next[ONE].updated, "2026-12-17");
});

test("setStatus moves an issue forward without mutating the input", () => {
  const state = track({}, issue, "2026-12-18");
  const next = setStatus(state, ONE, "merged", "2026-12-19");
  assert.equal(state[ONE].status, "claimed");
  assert.equal(next[ONE].status, "merged");
  assert.equal(next[ONE].updated, "2026-12-19");
  assert.equal(next[ONE].repo, "a/one");
});

test("setStatus ignores an unknown status", () => {
  const state = track({}, issue, "2026-12-18");
  const next = setStatus(state, ONE, "shipped", "2026-12-19");
  assert.deepEqual(plain(next), plain(state));
  assert.notEqual(next, state);
});

test("setStatus ignores an issue that is not tracked", () => {
  assert.deepEqual(plain(setStatus({}, ONE, "merged", "2026-12-19")), {});
});

test("untrack removes one issue and keeps the rest", () => {
  const state = track(track({}, issue, "2026-12-18"), other, "2026-12-18");
  const next = untrack(state, ONE);
  assert.equal(next[ONE], undefined);
  assert.equal(next[TWO].status, "claimed");
  assert.ok(state[ONE]);
});

test("save writes the tracked issues and drops the key when nothing is left", () => {
  const store = storage();
  save(store, track({}, issue, "2026-12-18"));
  assert.equal(JSON.parse(store.getItem("radar-tracked-issues"))[ONE].status, "claimed");
  save(store, {});
  assert.equal(store.getItem("radar-tracked-issues"), null);
});

test("the tracker is also exported as a Node module", () => {
  const module = { exports: {} };
  vm.runInNewContext(source, { module, exports: module.exports });
  assert.equal(typeof module.exports.load, "function");
  assert.deepEqual([...module.exports.STATUSES], ["claimed", "forked", "pr", "merged"]);
});
