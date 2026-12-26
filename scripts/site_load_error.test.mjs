import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

const html = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const app = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");

test("a failed data load offers a retry and the lists on GitHub", () => {
  const block = html.match(/<p class="load-failed" id="load-failed" hidden>([\s\S]*?)<\/p>/);
  assert.ok(block, "index.html needs a hidden #load-failed block");
  assert.match(block[1], /<button type="button" class="link-button" id="load-retry"/);
  const href = block[1].match(/href="https:\/\/github\.com\/TanbirRamim\/open-source-radar\/blob\/main\/([^"]+)"/);
  assert.ok(href, "the fallback link should point at a file in this repo");
  assert.ok(existsSync(new URL(`../${href[1]}`, import.meta.url)), `${href[1]} does not exist`);

  const catchBlock = app.match(/catch \(error\) \{\s*\/\/ A flaky[\s\S]*?return;/);
  assert.ok(catchBlock, "boot() should handle a failed fetch");
  assert.match(catchBlock[0], /loadFailed\.hidden = false/);
  assert.match(app, /loadRetry\.addEventListener\("click"[\s\S]*?boot\(\);/);
});
