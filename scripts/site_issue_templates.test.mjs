// Issue forms in .github/ISSUE_TEMPLATE. GitHub only shows a form in the "New issue" chooser when it
// parses, and a broken one silently falls back to a blank issue, so check the parts people rely on.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const ROOT = new URL("../", import.meta.url);
const read = (path) => readFileSync(new URL(path, ROOT), "utf8");

test("the list-your-project form asks for the repo, label, claim method and review promise", () => {
  const path = ".github/ISSUE_TEMPLATE/add-project.yml";
  assert.ok(existsSync(new URL(path, ROOT)));
  const yml = read(path);
  assert.match(yml, /^name: List your project$/m);
  assert.match(yml, /^title: "List project: "$/m);
  assert.match(yml, /^labels: \["data"\]$/m);
  for (const id of ["repository", "newcomer-label", "claim-method"]) {
    const block = yml.split(/\n  - type: /).find((part) => part.includes(`id: ${id}\n`));
    assert.ok(block, `missing field ${id}`);
    assert.match(block, /validations:\n\s+required: true/, `${id} should be required`);
  }
  assert.match(yml, /type: checkboxes[\s\S]*within a week or so\n\s+required: true/);
  assert.doesNotMatch(yml, /\t/, "YAML can't use tabs for indentation");
});

test("the README sends maintainers to the list-your-project form", () => {
  assert.match(read("README.md"), /issues\/new\?template=add-project\.yml/);
});
