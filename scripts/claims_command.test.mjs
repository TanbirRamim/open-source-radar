import assert from "node:assert/strict";
import test from "node:test";

import { claimActivity, claimedReply, commandFor, findCommand, isStale } from "./claims_command.mjs";

test("findCommand recognizes claim commands on unquoted lines", () => {
  assert.equal(findCommand("/claim"), "/claim");
  assert.equal(findCommand("hi\n/claim"), "/claim");
  assert.equal(findCommand("/unclaim thanks"), "/unclaim");
});

test("findCommand allows leading @mentions before the command", () => {
  assert.equal(findCommand("@TanbirRamim /claim"), "/claim");
  assert.equal(findCommand("@a, @b-c: /unclaim"), "/unclaim");
  assert.equal(findCommand("@someone please /claim"), "/claim");
});

test("findCommand ignores quoted lines and comments without a command", () => {
  assert.equal(findCommand("> /claim"), undefined);
  assert.equal(findCommand("I would like to help"), undefined);
});

test("findCommand only matches the whole command word", () => {
  assert.equal(findCommand("/claimed by someone already?"), undefined);
  assert.equal(findCommand("/claims are free here"), undefined);
  assert.equal(findCommand("/unclaimed-issues"), undefined);
  assert.equal(findCommand("/claim."), "/claim");
  assert.equal(findCommand("hi /claims and /claimed"), undefined);
  assert.equal(findCommand("see docs/claim or /claim-bot"), undefined);
});

test("isStale treats an issue with no activity as stale", () => {
  assert.equal(isStale([], 8 * 86400e3, 7), true);
});

test("isStale keeps activity just inside the window", () => {
  const now = 8 * 86400e3;
  const cutoff = now - 7 * 86400e3;

  assert.equal(isStale([cutoff + 1], now, 7), false);
});

test("isStale treats activity exactly at the cutoff as stale", () => {
  const now = 8 * 86400e3;
  const cutoff = now - 7 * 86400e3;

  assert.equal(isStale([cutoff], now, 7), true);
});

test("isStale treats old activity as stale", () => {
  assert.equal(isStale([86400e3], 8 * 86400e3, 7), true);
});

test("findCommand ignores commands inside fenced code blocks", () => {
  const comment = [
    "To claim an issue, use:",
    "```",
    "/claim",
    "```"
  ].join("\n");

  assert.equal(findCommand(comment), undefined);
});

test("findCommand accepts commands after closing code fences", () => {
  const comment = [
    "Example:",
    "```",
    "/claim",
    "```",
    "/unclaim"
  ].join("\n");

  assert.equal(findCommand(comment), "/unclaim");
});

test("findCommand ignores commands inside ~~~ fences too", () => {
  assert.equal(findCommand(["~~~", "/claim", "~~~"].join("\n")), undefined);
});

test("claimActivity ignores other people's assignments and comments", () => {
  const comments = [
    { user: { login: "alice" }, created_at: "2026-01-02T00:00:00Z" },
    { user: { login: "owner" }, created_at: "2026-01-20T00:00:00Z" },
  ];
  const events = [
    { event: "assigned", assignee: { login: "alice" }, created_at: "2026-01-01T00:00:00Z" },
    { event: "assigned", assignee: { login: "owner" }, created_at: "2026-01-21T00:00:00Z" },
    { event: "labeled", created_at: "2026-01-22T00:00:00Z" },
  ];
  assert.deepEqual(claimActivity(comments, events, ["alice"]), [
    Date.parse("2026-01-02T00:00:00Z"),
    Date.parse("2026-01-01T00:00:00Z"),
  ]);
});

test("findCommand finds the command anywhere in a line", () => {
  assert.equal(findCommand("hi, can i work on this? /claim"), "/claim");
  assert.equal(findCommand("can't finish it, sorry /unclaim"), "/unclaim");
  assert.equal(findCommand("I'd like this (/claim)"), "/claim");
  assert.equal(findCommand("just type `/claim` to take it"), undefined);
});

test("claimedReply assigns plainly and keeps the star line optional", () => {
  const text = claimedReply("octocat", 7);
  assert.match(text, /^It's yours, @octocat!/);
  assert.match(text, /in 7 days/);
  assert.ok(text.includes("a star helps the next beginner find it too. Totally optional."));
});

test("commandFor ignores maintainers mentioning the command mid-sentence", () => {
  const nudge = "the claim ran out so I've freed this up. @someone if you still want it just /claim again";
  assert.equal(commandFor(nudge, "OWNER"), undefined);
  assert.equal(commandFor(nudge, "COLLABORATOR"), undefined);
  assert.equal(commandFor("/claim", "OWNER"), "/claim");
  assert.equal(commandFor("  /unclaim done here", "MEMBER"), "/unclaim");
});

test("commandFor keeps the anywhere-in-the-comment rule for everyone else", () => {
  assert.equal(commandFor("hi, can I take this? /claim", "NONE"), "/claim");
  assert.equal(commandFor("hi, can I take this? /claim", "CONTRIBUTOR"), "/claim");
  assert.equal(commandFor("> /claim", "NONE"), undefined);
});
