import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource, localeSources, pageDictionarySources } from "./i18n_source.mjs";

const i18nText = i18nSource();
const indexSource = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const contributorSource = readFileSync(new URL("../site/contributor/index.html", import.meta.url), "utf8");

function loadI18n(
  requestedLocale,
  navigator = { language: "en" },
  storage = { getItem: () => requestedLocale, setItem() { } },
  page = {},
) {
  const select = {
    value: "",
    addEventListener(type, listener) { if (type === "change") page.change = () => listener(); },
  };
  page.select = select;
  page.reloads = 0;
  const documentElement = page.documentElement ?? { dataset: {} };
  page.documentElement = documentElement;
  const context = {
    window: {},
    navigator,
    localStorage: storage,
    location: { reload() { page.reloads += 1; } },
    document: {
      documentElement,
      getElementById: () => select,
      querySelectorAll: (selector) => (page.elements ?? []).filter((element) =>
        (selector.includes("[data-i18n]") && element.dataset.i18n) ||
        (selector.includes("[data-i18n-html]") && element.dataset.i18nHtml)),
    },
  };
  vm.runInNewContext(i18nText, context);
  return context.window.RadarI18n;
}

function staticKeys() {
  const pattern = /data-i18n(?:-html|-content|-aria-label|-title|-placeholder)?="([^"]+)"/g;
  // Every static string the issue list and the contributor page ask i18n for, attributes included.
  return [indexSource, contributorSource].map((source) => [...source.matchAll(pattern)].map((match) => match[1])).flat();
}

function localeSelectValues() {
  const select = indexSource.match(/<select id="locale-select"[\s\S]*?<\/select>/)?.[0];
  assert.ok(select, "locale selector is present");
  return [...select.matchAll(/<option\s+value="([^"]+)"\s+lang="([^"]+)"/g)]
    .map((match) => ({ value: match[1], lang: match[2] }));
}

const dynamicKeys = [
  "badge.aiDisclose", "badge.aiPolicy", "badge.aiRestricted", "badge.closedPr", "badge.dco",
  "badge.teamFirst", "badge.teamFirstTitle", "pick.attempts", "pick.wait",
  "contributor.mergedCount", "contributor.projectCount", "contributor.prNumber", "contributor.prs",
  "contributor.onRadar", "contributor.summary",
  "badge.guide", "empty.drop", "feed.language", "feed.quickstart", "feed.topic", "footer.updated", "hidden.announcement", "issue.beginner", "issue.comments",
  "issue.helpWanted", "issue.maintainerReplied", "issue.maintainerRepliedTitle", "issue.moreLabels",
  "issue.oneComment", "hidden.unhidden", "issue.onlyAria", "issue.unhideAria", "list.checked", "pick.busy", "pick.fresh", "pick.mergeDay", "pick.mergeDays",
  "pick.quiet", "pick.stalls", "issue.searchLabel", "load.error", "more", "query.copied",
  "repo.forks", "repo.guide", "repo.openMany", "repo.openOne", "repo.showAll", "repo.stars",
  "season.all", "season.beginner", "season.firstPr", "season.closes", "season.gsoc", "season.opens", "season.starts", "season.until",
  "summary.match", "summary.matchProject", "time.days", "time.months", "time.openedPrefix", "time.pushedPrefix", "time.today",
  "time.updatedPrefix", "time.year", "time.years", "time.yesterday", "title.issue", "title.issues",
];

test("every locale defines every site message", () => {
  const keys = [...new Set([...staticKeys(), ...dynamicKeys])];
  // Every locale in messages, so a new locale PR does not need to edit this test.
  for (const locale of Object.keys(loadI18n("en").messages)) {
    const i18n = loadI18n(locale);
    assert.equal(i18n.locale, locale);
    for (const key of keys) assert.notEqual(i18n.t(key), key, `${locale} is missing ${key}`);
  }
});

test("result summary uses singular words for one issue or one project", () => {
  const { t } = loadI18n("en");
  assert.equal(t("summary.matchProject", { n: 1, issues: "1", projects: "1" }), "<strong>1</strong> issue in <strong>1</strong> project matches.");
  assert.equal(t("summary.matchProject", { n: 4, issues: "4", projects: "1" }), "<strong>4</strong> issues in <strong>1</strong> project match.");
});

test("other locales use singular project words in the one-project summary", () => {
  const one = (locale, n) => loadI18n(locale).t("summary.matchProject", { n, issues: String(n), projects: "1" });
  assert.equal(one("de", 1), "<strong>1</strong> Issue in <strong>1</strong> Projekt entspricht den Filtern.");
  assert.equal(one("de", 3), "<strong>3</strong> Issues in <strong>1</strong> Projekt entsprechen den Filtern.");
  assert.equal(one("fr", 1), "<strong>1</strong> issue dans <strong>1</strong> projet correspond.");
  assert.equal(one("pl", 1), "Pasuje <strong>1</strong> zgłoszenie w <strong>1</strong> projekcie.");
  assert.equal(one("pl", 3), "Pasują <strong>3</strong> zgłoszenia w <strong>1</strong> projekcie.");
  assert.equal(one("pl", 5), "Pasuje <strong>5</strong> zgłoszeń w <strong>1</strong> projekcie.");
  for (const locale of ["it", "uk", "es", "hi", "pt"]) {
    assert.notEqual(one(locale, 1), loadI18n(locale).t("summary.match", { issues: "1", projects: "1" }), locale);
  }
});

test("unsupported locales fall back to English", () => {
  const i18n = loadI18n("sw");
  assert.equal(i18n.locale, "en");
  assert.equal(i18n.t("query.copy"), "Copy");
});

test("quickstart labels are translated", () => {
  assert.equal(
    loadI18n("en").t("feed.quickstart", { name: "Python" }),
    "Python quickstart",
  );
  assert.equal(
    loadI18n("pl").t("feed.quickstart", { name: "CSS" }),
    "Szybki start: CSS",
  );
});

test("messages interpolate values", () => {
  assert.equal(loadI18n("es").t("repo.stars", { count: "25" }), "25 estrellas");
  assert.equal(loadI18n("hi").t("repo.stars", { count: "25" }), "25 स्टार्स");
  assert.equal(loadI18n("pt").t("repo.stars", { count: "25" }), "25 estrelas");
  assert.equal(loadI18n("fr").t("repo.stars", { count: "25" }), "25 étoiles");
});

test("no locale has keys that English lacks", () => {
  // Loops over every locale in messages, so a new locale is checked without touching this test.
  // The site is English first: a locale may lack keys (that string, or the whole page, falls back to
  // English), but a key English doesn't have could never show.
  const { messages } = loadI18n("en");
  // The first-pr/ and for-you/ pages are translated locale by locale (see their tests below), so leave
  // their keys out here.
  const pageOnly = (key) => key.startsWith("firstPr.") || key.startsWith("forYou.") || key.startsWith("session.");
  const en = Object.keys(messages.en).filter((key) => !pageOnly(key)).sort();
  for (const [locale, table] of Object.entries(messages)) {
    const keys = Object.keys(table).filter((key) => !pageOnly(key));
    assert.deepEqual(
      keys.filter((key) => !en.includes(key)),
      [],
      `keys only in ${locale}`,
    );
  }
});

test("every translation keeps the English placeholders", () => {
  // A dropped or translated {count} renders as a literal "{count}" on the page, so compare the sets.
  const { messages } = loadI18n("en");
  // Plural messages are objects of forms; every form has to keep the placeholders.
  const placeholders = (text) =>
    [...new Set(Object.values(typeof text === "object" ? text : { text }).join(" ").match(/\{\w+\}/g) ?? [])].sort();
  for (const [locale, table] of Object.entries(messages)) {
    for (const [key, text] of Object.entries(messages.en)) {
      if (!(key in table)) continue;
      assert.deepEqual(placeholders(table[key]), placeholders(text), `${locale} ${key}`);
    }
  }
});

test("the locale menu matches the available message locales", () => {
  const { messages } = loadI18n("en");
  // Compare as sorted lists: the menu order is a display choice (e.g. English first),
  // the test only cares that no locale is missing from either side.
  const options = localeSelectValues();
  assert.deepEqual(options.map((option) => option.value).sort(), Object.keys(messages).sort());
  // A lang can be more specific than the locale code, like zh-Hans for the Simplified Chinese option.
  for (const option of options) {
    assert.ok(
      option.lang === option.value || option.lang.startsWith(`${option.value}-`),
      `${option.value} option has matching lang (got ${option.lang})`,
    );
  }
});

test("the first supported browser language wins", () => {
  assert.equal(loadI18n(null, { language: "pa-IN", languages: ["pa-IN", "hi-IN", "es"] }).locale, "hi");
  assert.equal(loadI18n(null, { language: "pt-BR", languages: ["pt-BR"] }).locale, "pt");
});

test("browser languages fall back to navigator.language, then English", () => {
  assert.equal(loadI18n(null, { language: "fr-CA" }).locale, "fr");
  assert.equal(loadI18n(null, { language: "pa", languages: ["pa", "ta"] }).locale, "en");
});

test("unavailable storage falls back to browser languages", () => {
  const unavailableStorage = {
    getItem() {
      throw new Error("storage unavailable");
    },
    setItem() {},
  };

  assert.equal(
    loadI18n(null, { language: "pt-BR" }, unavailableStorage).locale,
    "pt"
  );
});

test("picking a language still reloads when storage rejects the write", () => {
  const saved = [];
  const fullStorage = {
    getItem: () => null,
    setItem(key, value) {
      saved.push([key, value]);
      throw new Error("QuotaExceededError");
    },
  };
  const page = {};
  assert.equal(loadI18n(null, { language: "de-AT" }, fullStorage, page).locale, "de");
  assert.equal(page.select.value, "de");

  page.select.value = "ja";
  assert.doesNotThrow(() => page.change());
  assert.deepEqual(saved, [["radar-locale", "ja"]]);
  assert.equal(page.reloads, 1);
});

test("a saved choice beats the browser languages", () => {
  assert.equal(loadI18n("de", { language: "es", languages: ["es"] }).locale, "de");
});

test("plural messages pick the right form", () => {
  const pl = loadI18n("pl");
  assert.equal(pl.t("time.months", { count: "3", n: 3 }), "zaktualizowano 3 miesiące temu");
  assert.equal(pl.t("time.months", { count: "7", n: 7 }), "zaktualizowano 7 miesięcy temu");
  assert.equal(pl.t("issue.comments", { count: "22", n: 22 }), "22 komentarze");
  assert.equal(pl.t("issue.comments", { count: "0", n: 0 }), "0 komentarzy");
  assert.equal(pl.t("time.years", { count: "5", n: 5 }), "zaktualizowano 5 lat temu");
  const uk = loadI18n("uk");
  assert.equal(uk.t("time.days", { count: "21", n: 21 }), "оновлено 21 день тому");
  assert.equal(uk.t("time.days", { count: "3", n: 3 }), "оновлено 3 дні тому");
  // "many" isn't listed, so 12 falls back to other.
  assert.equal(uk.t("time.days", { count: "12", n: 12 }), "оновлено 12 днів тому");
  assert.equal(uk.t("issue.comments", { count: "2", n: 2 }), "2 коментарі");
  // Plain string messages ignore n.
  assert.equal(loadI18n("en").t("time.months", { count: "3", n: 3 }), "updated 3 months ago");
});

test("every plural message has an other form", () => {
  for (const [locale, table] of Object.entries(loadI18n("en").messages)) {
    for (const [key, text] of Object.entries(table)) {
      if (typeof text === "object") assert.equal(typeof text.other, "string", `${locale} ${key}`);
    }
  }
});

test("i18n.js keeps one locale table per line and no trailing spaces", () => {
  i18nText.split("\n").forEach((line, index) => {
    assert.doesNotMatch(line, /\s+$/, `trailing whitespace on line ${index + 1}`);
    assert.doesNotMatch(line, /\},\s*[a-z]{2}(-[A-Za-z]+)?: \{/, `locale table shares line ${index + 1}`);
  });
});

test("no locale table defines the same key twice", () => {
  const seenLocales = [];
  const duplicates = [];
  const keysByLocale = {};
  // English sits in i18n.js (indented 6); every other locale is its own file in assets/i18n/ (indented 2).
  const tables = [];
  const runtime = readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8");
  const en = runtime.match(/\n    en: \{\n([\s\S]*?)\n    \},?\n/);
  assert.ok(en, "i18n.js has the English table");
  tables.push(["en", en[1], "      "]);
  for (const source of localeSources()) {
    const match = source.match(/\.RadarLocales \|\| \{\}\)\.([a-z]{2}(?:-[A-Za-z]+)?) = \{\n([\s\S]*?)\n\};/);
    assert.ok(match, "each locale file assigns one table");
    tables.push([match[1], match[2], "  "]);
  }
  // Page dictionaries (assets/i18n/pages/<page>.js) hold one table per locale, indented 4; their keys
  // count towards the same locale, so a page key can't shadow a core one either.
  const pageTables = [];
  for (const source of pageDictionarySources()) {
    for (const match of source.matchAll(/\n  ([a-z]{2}(?:-[A-Za-z]+)?): \{\n([\s\S]*?)\n  \},/g)) pageTables.push([match[1], match[2], "    "]);
  }
  for (const [locale, body, indent] of [...tables, ...pageTables]) {
    const page = pageTables.some((entry) => entry[1] === body);
    if (!page) seenLocales.push(locale);
    const seenKeys = keysByLocale[locale] ?? new Map();
    keysByLocale[locale] = seenKeys;
    body.split("\n").forEach((line, index) => {
      if (!line.startsWith(indent) || line.startsWith(`${indent} `)) return;
      const keyMatch = line.slice(indent.length).match(/^(?:"([^"]+)"|'([^']+)'|([A-Za-z0-9_$-]+)):/);
      if (!keyMatch) return;
      const key = keyMatch[1] ?? keyMatch[2] ?? keyMatch[3];
      if (seenKeys.has(key)) duplicates.push(`${locale} defines "${key}" twice (lines ${seenKeys.get(key)} and ${index + 1})`);
      else seenKeys.set(key, index + 1);
    });
  }

  const { messages } = loadI18n("en");
  assert.deepEqual(seenLocales.sort(), Object.keys(messages).sort(), "checked every locale table");
  assert.deepEqual(duplicates, []);
  // If the line scan misses keys (new indent, multi-line value), it would pass without checking them.
  for (const [locale, keys] of Object.entries(keysByLocale)) {
    assert.equal(keys.size, Object.keys(messages[locale]).length, `${locale}: line scan saw every key`);
  }
});

test("every localized guide folder has a README.md", () => {
  for (const [locale, folder] of Object.entries(loadI18n("en").guideFolders)) {
    assert.ok(Object.hasOwn(loadI18n("en").messages, locale), `${locale} is not a site locale`);
    const readme = new URL(`../guide/${folder}/README.md`, import.meta.url);
    assert.ok(existsSync(readme), `guide/${folder}/README.md is missing`);
  }
});

test("the season banner sentences keep the program name and the date in every locale", () => {
  // site/assets/app.js turns {name} into a link to the program's card, so every sentence needs it.
  for (const locale of Object.keys(loadI18n("en").messages)) {
    const { t } = loadI18n(locale);
    for (const key of ["season.opens", "season.closes", "season.starts"]) {
      assert.match(t(key), /\{name\}/, `${locale} ${key} has {name}`);
      assert.match(t(key), /\{when\}/, `${locale} ${key} has {when}`);
    }
    assert.match(t("season.until"), /\{name\}.*\{date\}|\{date\}.*\{name\}/, `${locale} season.until`);
    for (const key of ["season.gsoc", "season.beginner", "season.firstPr", "season.all"]) assert.doesNotMatch(t(key), /[<{]/, `${locale} ${key}`);
  }
});

test("the issue list has no hard-coded season left", () => {
  // The next deadline now sits in the announcement bar every page shares (scripts/chrome.py, site.js).
  assert.doesNotMatch(indexSource, /season-banner/);
  assert.doesNotMatch(indexSource, /24pullrequests\.com/);
  assert.ok(!Object.hasOwn(loadI18n("en").messages.en, "season.24pr"));
});

const firstPrSource = readFileSync(new URL("../site/first-pr/index.html", import.meta.url), "utf8");
const firstPrScript = readFileSync(new URL("../site/assets/first-pr.js", import.meta.url), "utf8");
// The checklist script adds its own strings (start over, the tracked rows), so count those too. The empty
// tracker and the progress line are in both.
const firstPrKeys = [...new Set([
  ...[...firstPrSource.matchAll(/data-i18n(?:-html|-content)?="([^"]+)"/g)].map((match) => match[1]),
  ...[...firstPrScript.matchAll(/t\("(firstPr\.[^"]+)"/g)].map((match) => match[1]),
])].filter((key) => key.startsWith("firstPr."));
// Shared lines on the page (starNudge.*) live in every locale, so they sit outside the all-or-nothing rule.

test("first-pr locales are all or nothing", () => {
  const { messages } = loadI18n("en");
  assert.ok(firstPrKeys.length > 10, "first-pr page is wired to i18n");
  assert.deepEqual(Object.keys(messages.en).filter((key) => key.startsWith("firstPr.")).sort(), [...firstPrKeys].sort());
  for (const [locale, table] of Object.entries(messages)) {
    const missing = firstPrKeys.filter((key) => !Object.hasOwn(table, key));
    assert.ok(missing.length === 0 || missing.length === firstPrKeys.length, `${locale} has a partial first-pr page: ${missing}`);
  }
  for (const locale of ["es", "pt", "hi", "bn"]) {
    for (const key of firstPrKeys) assert.ok(Object.hasOwn(messages[locale], key), `${locale} is missing ${key}`);
  }
});

test("the first-pr HTML matches the English messages", () => {
  // Crawlers and no-JS readers get the HTML, so it should be the same English the script would render.
  const squash = (text) => text.replace(/\s+/g, " ").trim();
  const { messages } = loadI18n("en");
  for (const match of firstPrSource.matchAll(/<(\w+)[^>]*data-i18n(-html)?="([^"]+)"([^>]*)>([\s\S]*?)<\/\1>/g)) {
    const values = JSON.parse(match[4].match(/data-i18n-values='([^']+)'/)?.[1] ?? "{}");
    const text = messages.en[match[3]].replace(/\{(\w+)\}/g, (raw, name) => values[name] ?? raw);
    assert.equal(squash(match[5]), squash(text), match[3]);
  }
});

test("translated first-pr pages link their own guide chapters", () => {
  const { messages, guideFolders } = loadI18n("en");
  for (const [locale, table] of Object.entries(messages)) {
    if (!Object.hasOwn(table, "firstPr.claim") || locale === "en") continue;
    for (const key of firstPrKeys) {
      for (const [, path] of String(table[key]).matchAll(/open-source-radar\/blob\/main\/guide\/([^"#]+)/g)) {
        assert.ok(path.startsWith(`${guideFolders[locale]}/`), `${locale} ${key} links ${path}`);
        assert.ok(existsSync(new URL(`../guide/${path}`, import.meta.url)), `guide/${path} exists`);
      }
    }
  }
});

test("a partly translated page stays fully English", () => {
  const title = { dataset: { i18n: "firstPr.title" } };
  const nudge = { dataset: { i18nHtml: "starNudge.merged" } };
  const page = { elements: [title, nudge] };
  const { locale, messages } = loadI18n("de", undefined, undefined, page);

  // The test only means something while de translates the nudge but not the first-pr page.
  assert.ok(!Object.hasOwn(messages.de, "firstPr.title"), "de has no first-pr translation");
  assert.notEqual(messages.de["starNudge.merged"], messages.en["starNudge.merged"]);
  assert.equal(locale, "de");
  assert.equal(page.documentElement.lang, "en");
  assert.equal(title.textContent, messages.en["firstPr.title"]);
  assert.equal(nudge.innerHTML, messages.en["starNudge.merged"]);
});

test("a fully translated page keeps its locale", () => {
  const nudge = { dataset: { i18nHtml: "starNudge.merged" } };
  const page = { elements: [nudge] };
  const { messages } = loadI18n("de", undefined, undefined, page);

  assert.equal(page.documentElement.lang, "de");
  assert.equal(nudge.innerHTML, messages.de["starNudge.merged"]);
});

test("a fragment uses the stored locale and leaves the page language intact", () => {
  const link = { dataset: { i18n: "footer.releases" } };
  const page = { elements: [link], documentElement: { lang: "en", dataset: { i18nFragments: "" } } };
  const { messages } = loadI18n("vi", { language: "en" }, undefined, page);

  assert.notEqual(messages.vi["footer.releases"], messages.en["footer.releases"]);
  assert.equal(link.textContent, messages.vi["footer.releases"]);
  assert.equal(link.lang, "vi");
  assert.equal(page.documentElement.lang, "en");
});

test("an English fragment page gets no lang attributes on its links", () => {
  const link = { dataset: { i18n: "footer.releases" } };
  const page = { elements: [link], documentElement: { lang: "en", dataset: { i18nFragments: "" } } };
  const { messages } = loadI18n("en", { language: "en" }, undefined, page);

  assert.equal(link.textContent, messages.en["footer.releases"]);
  assert.equal(link.lang, undefined);
  assert.equal(page.documentElement.lang, "en");
});

test("footer translate link lands on Radar's open translation issues", () => {
  // The shared footer (scripts/chrome.py) sends translators to the open translation issues; the guide's
  // progress table is one click from there.
  const footer = indexSource.match(/<footer class="site-footer[\s\S]*?<\/footer>/)[0];
  assert.match(
    footer,
    /<a href="https:\/\/github\.com\/TanbirRamim\/open-source-radar\/issues\?q=is%3Aissue\+is%3Aopen\+label%3Atranslation"><span (?:class="ext-label" )?data-i18n="footer\.translateRadar">/,
  );
  const { messages } = loadI18n("en");
  for (const [locale, table] of Object.entries(messages)) {
    assert.ok(table["footer.translateRadar"], `${locale} footer.translateRadar`);
    if (locale !== "en") assert.notEqual(table["footer.translateRadar"], messages.en["footer.translateRadar"], locale);
  }
});

const forYouSource = readFileSync(new URL("../site/for-you/index.html", import.meta.url), "utf8");
const forYouScript = readFileSync(new URL("../site/assets/for-you.js", import.meta.url), "utf8");
const forYouKeys = [...new Set([
  ...[...forYouSource.matchAll(/data-i18n(?:-html|-content)?="([^"]+)"/g)].map((match) => match[1]),
  ...[...forYouScript.matchAll(/["`](forYou\.[A-Za-z]+)["`]/g)].map((match) => match[1]),
])].filter((key) => key.startsWith("forYou."));

test("for-you locales are all or nothing, and English has every key the page uses", () => {
  const { messages } = loadI18n("en");
  assert.ok(forYouKeys.length > 30, "for-you page is wired to i18n");
  assert.deepEqual(Object.keys(messages.en).filter((key) => key.startsWith("forYou.")).sort(), [...forYouKeys].sort());
  for (const [locale, table] of Object.entries(messages)) {
    const missing = forYouKeys.filter((key) => !Object.hasOwn(table, key));
    assert.ok(missing.length === 0 || missing.length === forYouKeys.length, `${locale} has a partial for-you page: ${missing}`);
  }
});

test("the for-you HTML matches the English messages", () => {
  const { messages } = loadI18n("en");
  for (const match of forYouSource.matchAll(/<(\w+)[^>]*data-i18n="([^"]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
    assert.equal(match[3].replace(/\s+/g, " ").trim(), messages.en[match[2]], match[2]);
  }
});

test("the contributor HTML matches the English messages", () => {
  const squash = (text) => text.replace(/\s+/g, " ").trim();
  const { messages } = loadI18n("en");
  for (const match of contributorSource.matchAll(/<(\w+)[^>]*data-i18n(-html)?="([^"]+)"[^>]*>([\s\S]*?)<\/\1>/g)) {
    assert.equal(squash(match[4]), squash(messages.en[match[3]]), match[3]);
  }
  for (const [, key] of contributorSource.matchAll(/data-i18n-(?:content|aria-label|title|placeholder)="([^"]+)"/g)) {
    assert.ok(messages.en[key], `en misses ${key}`);
  }
});

test("the contributor page is fully translated in every locale", () => {
  const { messages } = loadI18n("en");
  const keys = Object.keys(messages.en).filter((key) => key.startsWith("contributor."));
  assert.ok(keys.length > 10, "found the contributor page keys");
  for (const locale of Object.keys(messages)) {
    for (const key of keys) assert.ok(Object.hasOwn(messages[locale], key), `${locale} is missing ${key}`);
  }
});

test("the contributor page's What next rows are translated in every locale", () => {
  // The site's chrome falls back to English key by key, so a missing row would not fail anything else.
  const next = contributorSource.match(/<nav class="next"[\s\S]*?<\/nav>/)[0];
  const keys = [...next.matchAll(/data-i18n="([^"]+)"/g)].map((match) => match[1]);
  for (const key of ["go.nextStep", "go.nextStepWhy", "go.card", "go.cardWhy", "footer.adopt", "go.adoptWhy"]) assert.ok(keys.includes(key), key);
  for (const locale of Object.keys(loadI18n("en").messages)) {
    const i18n = loadI18n(locale);
    for (const key of keys) assert.ok(Object.hasOwn(i18n.messages[locale], key), `${locale} is missing ${key}`);
  }
});

test("the issue list links to for-you in the site map and the hero, in every locale", () => {
  assert.match(indexSource, /<li><a href="\.\.\/for-you\/" data-user><span data-i18n="nav.forYou">/);
  assert.match(indexSource, /<a class="strong-link" href="\.\.\/for-you\/" data-i18n="hero.forYou">/);
  for (const locale of Object.keys(loadI18n("en").messages)) {
    const i18n = loadI18n(locale);
    for (const key of ["nav.forYou", "hero.forYou"]) assert.ok(Object.hasOwn(i18n.messages[locale], key), `${locale} is missing ${key}`);
  }
});

test("no language file still has a sentence in English", () => {
  const strings = (source) => [...source.matchAll(/^\s*"([\w.]+)": "((?:[^"\\]|\\.)*)"/gm)].map((match) => [match[1], match[2]]);
  const english = new Map(strings(readFileSync(new URL("../site/assets/i18n.js", import.meta.url), "utf8")));
  assert.ok(english.size > 300);
  const sources = localeSources();
  assert.equal(sources.length, 16);
  for (const source of sources) {
    // Short labels can be the same word in two languages ("Hacktoberfest"), a whole sentence can't.
    const left = strings(source).filter(([key, text]) => text.length > 24 && text.includes(" ") && english.get(key) === text);
    assert.deepEqual(left, [], source.slice(0, 80));
  }
});
