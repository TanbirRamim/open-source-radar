// Test helper (not a test): the site's strings the way a browser that loaded every locale sees them.
// site/assets/i18n.js holds the runtime and English; each other locale is site/assets/i18n/<code>.js
// and each page dictionary is site/assets/i18n/pages/<page>.js. Running this source in a vm context
// defines every locale, so a test can switch locale without loading files one by one.
import { readdirSync, readFileSync } from "node:fs";

const assets = new URL("../site/assets/", import.meta.url);

function filesIn(folder) {
  try {
    return readdirSync(new URL(folder, assets)).filter((name) => name.endsWith(".js")).sort()
      .map((name) => readFileSync(new URL(`${folder}${name}`, assets), "utf8"));
  } catch {
    return [];
  }
}

export function localeSources() {
  return filesIn("i18n/");
}

export function pageDictionarySources() {
  return filesIn("i18n/pages/");
}

// Locale files and page dictionaries first, then the runtime that merges them.
export function i18nSource() {
  return [...localeSources(), ...pageDictionarySources(), readFileSync(new URL("i18n.js", assets), "utf8")].join("\n;\n");
}
