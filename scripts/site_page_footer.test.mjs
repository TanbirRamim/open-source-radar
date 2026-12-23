import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const pages = [
  "../site/first-pr/index.html",
  "../site/badge/index.html",
];
const keys = ["footer.built", "footer.orchez", "footer.star"];

test("first PR and badge pages include the shared translated footer", () => {
  for (const path of pages) {
    const html = readFileSync(new URL(path, import.meta.url), "utf8");
    const start = html.indexOf('<footer class="site-footer wrap">');
    const end = html.indexOf("</footer>", start);
    assert.notEqual(start, -1, `${path} has a site footer`);
    assert.notEqual(end, -1, `${path} closes its site footer`);
    const footer = html.slice(start, end);
    for (const key of keys) {
      assert.match(
        footer,
        new RegExp(`<li\\s+data-i18n-html="${key.replace(".", "\\\\.")}"`),
        `${path} footer includes ${key}`,
      );
    }
  }
});
