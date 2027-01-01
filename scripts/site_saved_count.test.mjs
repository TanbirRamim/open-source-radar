import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { i18nSource } from "./i18n_source.mjs";

const appSource = readFileSync(new URL("../site/assets/app.js", import.meta.url), "utf8");
const indexHtml = readFileSync(new URL("../site/issues/index.html", import.meta.url), "utf8");
const i18nText = i18nSource();

function extractFunction(source, name) {
  const match = source.match(new RegExp(`  function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`));
  assert.ok(match, `expected ${name}() in site/assets/app.js`);
  return match[0];
}

// Minimal page stub, like site_i18n.test.mjs, so the label is checked against the real messages.
function loadI18n(locale) {
  const select = { value: "", addEventListener() {} };
  const context = {
    window: {},
    navigator: { language: locale },
    localStorage: { getItem: () => locale, setItem() {} },
    location: { reload() {} },
    document: {
      documentElement: { dataset: {} },
      getElementById: () => select,
      querySelectorAll: () => [],
    },
  };
  vm.runInNewContext(i18nText, context);
  return context.window.RadarI18n;
}

function loadSavedOption(t, saved = [], locale = "en") {
  const context = {
    t,
    numberFormat: new Intl.NumberFormat(locale),
    savedIssues: new Set(saved),
    savedOption: { textContent: "" },
  };
  vm.runInNewContext(
    [
      extractFunction(appSource, "savedCountLabel"),
      extractFunction(appSource, "updateSavedOption"),
      "this.updateSavedOption = updateSavedOption;",
    ].join("\n"),
    context,
  );
  return context;
}

test("the saved option and a failed load are written again when the reader's language comes in late", () => {
  const listener = appSource.match(/document\.addEventListener\?\.\("radar:i18n-ready", (\(\) => \{[\s\S]*?\n  \})\);/)?.[1];
  assert.ok(listener, "app.js listens for the language");
  const saved = ["https://github.com/a/b/issues/1"];
  for (const locale of ["hi", "de", "ja"]) {
    const { t, messages } = loadI18n(locale);
    const ready = (loadFailed) => {
      const context = Object.assign(loadSavedOption(t, saved, locale), { loadFailed, summary: { textContent: "as it was" } });
      context.savedOption.textContent = "Saved issues (1)"; // what app.js wrote before the file was in
      vm.runInNewContext(`(${listener})()`, context);
      return context;
    };
    assert.equal(ready({ hidden: true }).savedOption.textContent, messages[locale]["filters.savedCount"].replace("{n}", "1"), locale);
    assert.equal(ready({ hidden: true }).summary.textContent, "as it was", "nothing failed, so the number of issues stays");
    assert.equal(ready({ hidden: false }).summary.textContent, messages[locale]["load.error"], locale);
  }
});

test("the saved option shows the count and stays plain when nothing is saved", () => {
  const context = loadSavedOption(loadI18n("en").t);
  context.updateSavedOption();
  assert.equal(context.savedOption.textContent, "Saved issues");

  context.savedIssues = new Set(["https://github.com/a/b/issues/1"]);
  context.updateSavedOption();
  assert.equal(context.savedOption.textContent, "Saved issues (1)");

  context.savedIssues = new Set(["u1", "u2", "u3"]);
  context.updateSavedOption();
  assert.equal(context.savedOption.textContent, "Saved issues (3)");

  context.savedIssues = new Set();
  context.updateSavedOption();
  assert.equal(context.savedOption.textContent, "Saved issues");
});

test("every locale uses its own Saved issues wording for the count", () => {
  const { messages } = loadI18n("en");
  const locales = Object.keys(messages);
  assert.ok(locales.length >= 17);
  for (const locale of locales) {
    const { t } = loadI18n(locale);
    const context = loadSavedOption(t, ["u1", "u2"], locale);
    context.updateSavedOption();
    const two = new Intl.NumberFormat(locale).format(2);
    assert.equal(context.savedOption.textContent, `${t("filters.saved")} (${two})`, locale);
    assert.notEqual(t("filters.savedCount", { n: 2 }), "filters.savedCount", locale);
  }
});

test("the count uses the locale's digits", () => {
  const { t } = loadI18n("bn");
  const context = loadSavedOption(t, ["u1", "u2", "u3"], "bn");
  context.updateSavedOption();
  assert.equal(context.savedOption.textContent, `${t("filters.saved")} (৩)`);
});

test("saving, unsaving and forgetting refresh the count", () => {
  assert.match(indexHtml, /<option value="saved" data-i18n="filters\.saved">Saved issues<\/option>/);
  assert.match(appSource, /const savedOption = form\.elements\.signal\.querySelector\('option\[value="saved"\]'\);/);
  // Called once on load, so saved issues from an earlier visit show their count straight away.
  // After numberFormat exists, since the label formats the count with it.
  assert.match(appSource, /const numberFormat = new Intl\.NumberFormat\(locale\);[\s\S]*?\n  updateSavedOption\(\);/);

  const saveHandler = appSource.match(/save\.addEventListener\("click", \(\) => \{[\s\S]*?\n    \}\);/)?.[0];
  assert.ok(saveHandler, "save button click handler is present");
  assert.match(saveHandler, /savedIssues = next;/);
  assert.match(saveHandler, /updateSavedOption\(\);/);

  const forgetHandler = appSource.match(/getElementById\("saved-unlisted-forget"\)\.addEventListener\("click", \(\) => \{[\s\S]*?\n  \}\);/)?.[0];
  assert.ok(forgetHandler, "forget button click handler is present");
  assert.match(forgetHandler, /savedIssues = new Set\(/);
  assert.match(forgetHandler, /updateSavedOption\(\);/);
});
