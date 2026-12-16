// Shared matcher for the self-serve /claim and /unclaim commands.
//
// The command can sit anywhere in the comment ("hi, can I work on this? /claim"),
// as long as it's a whole word, but not inside a quote, inline `code`, or a
// fenced code block (``` or ~~~, the two fence styles GitHub renders). Kept
// in one place so the claims workflow and its test always exercise the same code.
export const findCommand = (text) => {
  let inCodeFence = false;

  for (const rawLine of text.split("\n")) {
    const line = rawLine.trim();

    // Detect opening and closing code fences
    if (line.startsWith("```") || line.startsWith("~~~")) {
      inCodeFence = !inCodeFence;
      continue;
    }

    // Ignore commands inside code blocks
    if (inCodeFence) continue;

    // Quoted replies repeat someone else's words, so they never count.
    if (line.startsWith(">")) continue;

    // Whole word only, so "/claimed", "/claims" or a path like "docs/claim"
    // in passing doesn't assign anyone. Inline `code` is dropped first.
    const match = line.replace(/`[^`]*`/g, "").match(/(?:^|[^\w/-])(\/(?:un)?claim)(?![\w/-])/);
    if (match) return match[1];
  }

  return undefined;
};

// Maintainers often point people at the command ("just /claim it again") without
// meaning to take the issue themselves. For them only a comment that starts with
// the command counts; everyone else can put it anywhere.
const MAINTAINERS = new Set(["OWNER", "MEMBER", "COLLABORATOR"]);

export const commandFor = (text, association) => {
  const command = findCommand(text);
  if (!command || !MAINTAINERS.has(association)) return command;
  return text.trim().startsWith(command) ? command : undefined;
};

export const isStale = (times, now, days) => Math.max(0, ...times) <= now - days * 86400e3;

// Timestamps that count as a claimer still working on the issue: their own
// comments, and the moments they (not someone else, like the owner) were assigned.
export const claimActivity = (comments, events, claimers) => [
  ...comments.filter((c) => claimers.includes(c.user?.login)).map((c) => Date.parse(c.created_at)),
  ...events
    .filter((e) => e.event === "assigned" && claimers.includes(e.assignee?.login))
    .map((e) => Date.parse(e.created_at)),
];

// The reply when a claim goes through. The star line is a soft aside, never a condition.
export const claimedReply = (user, staleDays) =>
  `It's yours, @${user}! No need to wait for anything else, go ahead and open a PR when you're ready ` +
  `(draft PRs are welcome). If you get stuck, ask here. ` +
  `If there's no PR or update in ${staleDays} days the issue frees up for someone else, ` +
  `and \`/unclaim\` hands it back any time. ` +
  `(And if Radar helped you find this, a star helps the next beginner find it too. Totally optional.)`;
