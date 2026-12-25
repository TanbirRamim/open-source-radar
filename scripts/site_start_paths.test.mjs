import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const index = read("../site/index.html");
const css = read("../site/assets/style.css");
const i18n = read("../site/assets/i18n.js");

// Pages that land in sibling PRs. Their doors carry a data-feature, so they can be switched off
// with data-off until the page exists; once it does, the existence check below covers them.
const LANDING_SEPARATELY = new Set(["programs/", "welcoming/"]);

const strip = index.match(/<nav class="paths"[\s\S]*?<\/nav>/)?.[0];
const doors = [...(strip ?? "").matchAll(/<li( data-feature="([^"]+)")?><a (?:class="([^"]+)" )?href="([^"]+)">([\s\S]*?)<\/a><\/li>/g)]
  .map(([, , feature, className, href, body]) => ({ feature, className, href, keys: [...body.matchAll(/data-i18n="([^"]+)"/g)].map((m) => m[1]) }));

function messages() {
  const context = {
    window: {}, navigator: { language: "en" }, localStorage: { getItem: () => null, setItem() {} },
    location: { reload() {} },
    document: { documentElement: {}, getElementById: () => null, querySelectorAll: () => [] },
  };
  vm.runInNewContext(i18n.replace("const messages = {", "const messages = globalThis.__m = {"), context);
  return context.__m;
}

test("the Start here strip sits under the hero, above the picks and the issue list", () => {
  assert.ok(strip, "the strip is on the home page");
  const at = index.indexOf('<nav class="paths"');
  assert.ok(index.indexOf('data-i18n="hero.forYou"') < at, "after the hero's Match my GitHub link");
  assert.ok(at < index.indexOf('<section class="start"'), "before the five picks");
  assert.ok(at < index.indexOf('id="issue-list"'), "before the issue list");
  assert.match(strip, /aria-labelledby="paths-title"/);
  assert.match(strip, /<h2 class="visually-hidden" id="paths-title" data-i18n="paths.title">/);
});

test("there is a door for every kind of visitor, each with a who and a what line", () => {
  const who = doors.map((door) => door.keys[0]);
  assert.deepEqual(who, [
    "paths.newWho", "paths.trackWho", "paths.welcomingWho", "paths.nextWho",
    "paths.programsWho", "paths.docsWho", "paths.maintainersWho", "paths.teachWho",
  ]);
  for (const door of doors) {
    assert.equal(door.keys.length, 2, `${door.href} has a who and a what line`);
    assert.equal(door.keys[1], door.keys[0].replace(/Who$/, "What"));
  }
});

test("every locale has its own text for every door", () => {
  const all = messages();
  const keys = ["paths.title", ...doors.flatMap((door) => door.keys)];
  for (const [locale, table] of Object.entries(all)) {
    for (const key of keys) assert.ok(table[key]?.trim(), `${locale} is missing ${key}`);
  }
  // Locales that write in another script must not fall back to the English who lines.
  for (const locale of ["ja", "ko", "zh", "hi", "bn", "th", "uk"]) {
    for (const door of doors) assert.notEqual(all[locale][door.keys[0]], all.en[door.keys[0]], `${locale} ${door.keys[0]}`);
  }
});

test("every door goes somewhere that exists", () => {
  const signals = [...(index.match(/<select name="signal">[\s\S]*?<\/select>/)?.[0] ?? "").matchAll(/value="([^"]*)"/g)].map((m) => m[1]);
  for (const door of doors) {
    if (door.href.startsWith("?")) {
      const params = new URLSearchParams(door.href.slice(1).split("#")[0]);
      assert.ok(signals.includes(params.get("signal")), `${door.href} uses a signal the filters offer`);
      if (door.href.includes("#")) assert.match(index, new RegExp(`id="${door.href.split("#")[1]}"`));
    } else if (door.href.startsWith("https://github.com/TanbirRamim/open-source-radar/blob/main/")) {
      const path = door.href.replace("https://github.com/TanbirRamim/open-source-radar/blob/main/", "");
      assert.ok(existsSync(new URL(`../${path}`, import.meta.url)), `${path} exists in the repo`);
    } else if (LANDING_SEPARATELY.has(door.href)) {
      assert.ok(door.feature, `${door.href} can be switched off until its page ships`);
    } else {
      const [path, hash] = door.href.split("#");
      const page = new URL(`../site/${path}index.html`, import.meta.url);
      assert.ok(existsSync(page), `site/${path}index.html exists`);
      // An anchor that isn't on the page yet (the tracker panel lands in its own PR) has to be switchable.
      if (hash && !readFileSync(page, "utf8").includes(`id="${hash}"`)) {
        assert.ok(door.feature, `${door.href}: #${hash} isn't on the page yet, so the door needs a data-feature`);
      }
    }
  }
});

test("the guide door follows the visitor's language", () => {
  const guide = doors.find((door) => door.keys[0] === "paths.teachWho");
  assert.equal(guide.className, "guide-link", "i18n.js points .guide-link at the translated guide");
});

test("every site language with a complete guide translation gets it", () => {
  const map = Object.fromEntries(
    [...i18n.match(/const guideFolders = \{([^}]*)\}/)[1].matchAll(/(\w+): "([^"]+)"/g)].map((m) => [m[1], m[2]]),
  );
  for (const locale of Object.keys(messages())) {
    const folder = locale === "pt" ? "pt-BR" : locale;
    const complete = ["10-reading-a-codebase.md", "faq.md"].every((file) =>
      existsSync(new URL(`../guide/${folder}/${file}`, import.meta.url)));
    if (complete) assert.equal(map[locale], folder, `guide/${folder} is complete, so ${locale} visitors should get it`);
  }
});

test("data-off can switch off every door that has a feature name", () => {
  assert.match(strip, /<nav class="paths"[^>]* data-off="[^"]*"/);
  const features = doors.filter((door) => door.feature).map((door) => door.feature);
  assert.deepEqual(features.sort(), ["next-step", "programs", "tracker", "welcoming"]);
  for (const feature of features) {
    assert.ok(
      css.includes(`.paths[data-off~="${feature}"] [data-feature="${feature}"]`),
      `style.css hides the ${feature} door when data-off lists it`,
    );
  }
});

test("on phones the strip is one row that scrolls sideways", () => {
  const phone = css.slice(css.indexOf("@media (max-width: 48rem)", css.indexOf(".paths-list")));
  const block = phone.slice(0, phone.indexOf("\n}\n"));
  assert.match(block, /\.paths-list \{[^}]*display: flex;[^}]*overflow-x: auto;/);
  assert.match(block, /scroll-snap-type: x mandatory/);
});

test("only keyboard focus scrolls a door into view, so a click or tap still opens it", () => {
  const app = read("../site/assets/app.js");
  const at = app.indexOf('document.querySelector(".paths-list")');
  assert.ok(at > 0, "app.js finds the strip");
  const handler = app.slice(at, app.indexOf("\n  }\n", at));
  assert.match(handler, /matches\(":focus-visible"\)/);
  assert.match(handler, /addEventListener\("focusin"/);
  const guard = handler.indexOf("keyboardFocus(event.target)");
  const scroll = handler.indexOf('scrollIntoView({ inline: "start", block: "nearest" })');
  assert.ok(guard > 0 && scroll > guard, "the keyboard check runs before anything scrolls");
});
