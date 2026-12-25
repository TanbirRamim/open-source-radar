import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const source = readFileSync(new URL("../site/assets/contributor.js", import.meta.url), "utf8");
const context = { window: {} };
vm.runInNewContext(source, context);
const { validUsername } = context.window.RadarContributor;

test("accepts real GitHub usernames", () => {
  for (const name of ["a", "umesh", "7", "octocat", "user1234", "umesh-pal", "a-b-c"]) {
    assert.equal(validUsername(name), true, name);
  }
});

test("accepts a username with the maximum length of 39 characters", () => {
  assert.equal(validUsername("a".repeat(39)), true);
});

test("rejects usernames with invalid hyphens", () => {
  for (const name of ["-a", "a-", "a--b", "--a", "a--"]) {
    assert.equal(validUsername(name), false, name);
  }
});

test("rejects spaces and special characters", () => {
  for (const name of [
    "a b", " a", "a ", "a_b", "a.b", "@umesh", "<script>",
  ]) {
    assert.equal(validUsername(name), false, name);
  }
});

test("rejects empty and over-long usernames", () => {
  assert.equal(validUsername(""), false);
  assert.equal(validUsername("a".repeat(40)), false);
});

test("rejects non-string values", () => {
  for (const name of [null, undefined, 123, true, {}, []]) {
    assert.equal(validUsername(name), false, String(name));
  }
});
