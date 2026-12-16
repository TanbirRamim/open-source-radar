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

const translations = {
  "topic.cli": "Command-Line Tools",
};

const context = {
  data: {
    topic_titles: {
      web: "Web & APIs",
    },
  },
  t(key) {
    return translations[key] ?? key;
  },
};

vm.runInNewContext(extractFunction(appSource, "topicTitle"), context);

const { topicTitle } = context;

test("topicTitle prefers i18n translation when available", () => {
  assert.equal(topicTitle("cli"), "Command-Line Tools");
});

test("topicTitle falls back to data.topic_titles when i18n has no translation", () => {
  assert.equal(topicTitle("web"), "Web & APIs");
});

test("topicTitle falls back to the raw slug when neither translation nor topic_titles exists", () => {
  assert.equal(topicTitle("machine-learning"), "machine-learning");
  const original = context.data.topic_titles;
  context.data.topic_titles = undefined;
  try {
    assert.equal(topicTitle("web"), "web");
  } finally {
    context.data.topic_titles = original;
  }
});

test("topicTitle keeps the i18n title even when data.topic_titles has one", () => {
  context.data.topic_titles.cli = "CLI";
  try {
    assert.equal(topicTitle("cli"), "Command-Line Tools");
  } finally {
    delete context.data.topic_titles.cli;
  }
});

test("topicTitle skips an empty data.topic_titles entry", () => {
  context.data.topic_titles.empty = "";
  try {
    assert.equal(topicTitle("empty"), "empty");
  } finally {
    delete context.data.topic_titles.empty;
  }
});
