// Open Source Radar: "is this a good pick?" signals and the start-here best bets.
// Pure functions over one issue and its repository, so scripts/site_pick.test.mjs can run them in Node.
(() => {
  "use strict";

  const DAY = 86400000;

  function ageDays(isoDate, now) {
    return Math.max(0, Math.floor((now - new Date(isoDate + "T00:00:00Z").getTime()) / DAY));
  }

  // How the project treats pull requests from people outside the team. null when we can't tell:
  // too few PRs to judge, more pull requests in the window than Radar read (the numbers are partial),
  // a project that closes pull requests without GitHub's merge button, so merges can't be seen, or
  // one where only the team can open pull requests.
  function mergeHealth(repo) {
    const stats = repo.external_prs;
    if (!stats || stats.capped || stats.lands_elsewhere || teamFirst(repo)) return null;
    const merged = stats.merged_in_window || 0;
    const created = stats.created_in_window || 0;
    if (merged >= 2 && typeof stats.median_time_to_merge_hours === "number") {
      return { kind: "merges", hours: stats.median_time_to_merge_hours };
    }
    if (merged === 0 && created >= 3) return { kind: "stalls" };
    return null;
  }

  // The same bar as the "usually merged within 3 days" chip, so the filter and the chip agree.
  function mergesFast(repo) {
    const health = mergeHealth(repo);
    return health?.kind === "merges" && health.hours <= 72;
  }

  // Smaller projects tend to notice a newcomer's PR sooner, so the signal filter can narrow to them.
  const SMALL_PROJECT_STARS = 1000;
  function smallProject(repo) {
    return typeof repo?.stars === "number" && repo.stars < SMALL_PROJECT_STARS;
  }

  // Projects where outside contributors come back for another PR: at least 3 returning authors, and
  // at least a fifth of all outside authors. Both counts come from external_merge_stats() in
  // scripts/radar.py (#1038); repositories whose stats predate them are never marked.
  function keepsContributors(repo) {
    const stats = repo?.external_prs;
    const returning = stats?.returning_authors;
    if (typeof returning !== "number" || returning < 3) return false;
    const outside = stats.outside_authors;
    return typeof outside !== "number" || outside <= 0 || returning / outside >= 0.2;
  }

  // Median hours to merge an outside PR, for the "Fastest to merge outside PRs" sort.
  // Infinity when mergeHealth can't tell, so those projects sort last instead of first.
  function mergeSpeed(repo) {
    const health = repo ? mergeHealth(repo) : null;
    return health?.kind === "merges" ? health.hours : Infinity;
  }

  // What the pipeline recorded about an issue that a reader should know before starting: three or
  // more pull requests that would have closed it were closed without merging (closed_prs), or a
  // maintainer asked people to wait (wait). Each is { key, values }. The cards say it; nothing is ranked by it here.
  const MANY_ATTEMPTS = 3;
  function manyAttempts(issue) {
    return Number.isInteger(issue?.closed_prs) && issue.closed_prs >= MANY_ATTEMPTS;
  }

  function risks(issue) {
    const out = [];
    if (manyAttempts(issue)) out.push({ key: "pick.attempts", values: { count: String(issue.closed_prs) } });
    if (issue?.wait === true) out.push({ key: "pick.wait", values: {} });
    return out;
  }

  // A project that takes pull requests only from its own team, kept on the list because its guide
  // says how a newcomer joins first ([policy] team_first in scripts/config.toml).
  function teamFirst(repo) {
    return repo?.pr_access === "team";
  }

  // Signals, best first. Each is { key, tone: "good" | "warn" | "neutral", values }.
  // Docs work (README fixes, missing examples, typos) is a gentle first PR, especially for people
  // still learning the language. Matches "documentation", "docs", "kind/documentation" and similar.
  function isDocsIssue(issue) {
    return (issue.labels || []).some((label) => /(^|[\/:\s-])docs?(umentation)?($|[\/:\s-])/i.test(label));
  }

  function signals(issue, repo, now = Date.now()) {
    const out = [];
    const age = ageDays(issue.created, now);
    const health = mergeHealth(repo);
    if (mergesFast(repo)) {
      out.push({ key: health.hours <= 24 ? "pick.mergeDay" : "pick.mergeDays", tone: "good", values: {} });
    }
    if (keepsContributors(repo)) out.push({ key: "pick.returning", tone: "good", values: {} });
    // A closed linked PR means someone already tried, so "nobody's on it" would contradict the badge.
    if (issue.comments === 0 && !issue.closed_pr) out.push({ key: "pick.quiet", tone: "good", values: {} });
    if (age <= 14) out.push({ key: "pick.fresh", tone: "good", values: {} });
    if (issue.comments >= 8) out.push({ key: "pick.busy", tone: "warn", values: {} });
    for (const risk of risks(issue)) out.push({ key: risk.key, tone: "warn", values: risk.values });
    if (health?.kind === "stalls") out.push({ key: "pick.stalls", tone: "warn", values: {} });
    // Neutral goes last: the start list clips overflow, and a warning matters more than a label.
    if (isDocsIssue(issue)) out.push({ key: "pick.docs", tone: "neutral", values: {} });
    if (smallProject(repo)) out.push({ key: "pick.small", tone: "neutral", values: {} });
    return out;
  }

  // Higher is a better first issue. comfort "new" only takes beginner-labelled issues.
  function score(issue, repo, now = Date.now()) {
    let total = issue.level === "beginner" ? 3 : 0;
    // Docs issues are often a gentler first contribution. One point breaks ties in their favour
    // without letting the label outrank freshness, quiet threads or a project that merges.
    if (isDocsIssue(issue)) total += 1;
    const age = ageDays(issue.created, now);
    if (age <= 14) total += 2;
    else if (age > 120) total -= 1;
    if (issue.comments === 0) total += 2;
    else if (issue.comments <= 3) total += 1;
    else if (issue.comments >= 8) total -= 3;
    if (issue.maintainer_replied === true) total += 2;
    if (issue.closed_pr) total -= 2;
    const health = mergeHealth(repo);
    if (health?.kind === "merges") total += health.hours <= 72 ? 3 : 1;
    if (health?.kind === "stalls") total -= 4;
    if (repo.contributing) total += 1;
    if (repo.policy?.ai === "restricted") total -= 1;
    return total;
  }

  // A thread can be available in the main list after a later reply clears a claim. Start picks
  // are more cautious: don't recommend any recent claim or a thread with unchecked recent history.
  // Older data has no claim metadata; only its comment-free issues are safe picks until a refresh.
  function startClaimClear(issue, now) {
    if (issue.claim_history_complete === false) return false;
    if (issue.claim_history_complete !== true && issue.comments !== 0) return false;
    if (issue.latest_claim_at == null) return true;
    const claimed = Date.parse(issue.latest_claim_at);
    return Number.isFinite(claimed) && claimed < now - 21 * DAY;
  }

  function bestBets(issues, repositories, { language = "", comfort = "new", limit = 5, now = Date.now() } = {}) {
    const scored = [];
    for (const issue of issues) {
      const repo = repositories[issue.repo];
      if (!repo) continue;
      if (language && repo.language !== language) continue;
      if (comfort === "new" && issue.level !== "beginner") continue;
      if (!startClaimClear(issue, now)) continue;
      scored.push({ issue, value: score(issue, repo, now) });
    }
    scored.sort((a, b) => b.value - a.value || b.issue.created.localeCompare(a.issue.created));
    // One per owner, so five picks come from different people or organizations.
    const seen = new Set();
    const picks = [];
    for (const { issue, value } of scored) {
      const owner = issue.repo.split("/")[0].toLowerCase();
      if (value <= 0 || seen.has(owner)) continue;
      seen.add(owner);
      picks.push(issue);
      if (picks.length === limit) break;
    }
    return picks;
  }

  // Keep the current order but move issues from projects where outside PRs sit unmerged to the end,
  // so a newcomer scrolling the main list meets projects that actually review first-timers.
  // Comparator for the "Best match" sort: the start-pick score over the whole list, newer issue first on ties.
  // Scores are cached per issue so a long list isn't rescored on every comparison.
  function byScore(repositories, now = Date.now()) {
    const cache = new Map();
    const value = (issue) => {
      if (!cache.has(issue)) cache.set(issue, repositories[issue.repo] ? score(issue, repositories[issue.repo], now) : -Infinity);
      return cache.get(issue);
    };
    return (a, b) => value(b) - value(a) || b.created.localeCompare(a.created);
  }

  // Welcomeness score, highest first, for the "Most welcoming project" sort.
  // A project with no score yet goes after every scored one, and two unscored
  // projects keep the order they arrived in, so the sort stays stable.
  // True once the pipeline has scored at least one project (#986). Until then the
  // "Most welcoming project" sort would only repeat "Recently updated".
  // True once some project clears keepsContributors, so the "regulars" filter can't empty the list.
  function anyKeepsContributors(repositories) {
    return Object.values(repositories || {}).some(keepsContributors);
  }

  function hasWelcomeScores(repositories) {
    return Object.values(repositories).some((repo) => typeof repo?.welcome?.score === "number");
  }

  function byWelcoming(repositories) {
    const scoreOf = (issue) => {
      const value = repositories[issue.repo]?.welcome?.score;
      return typeof value === "number" ? value : null;
    };
    return (a, b) => {
      const left = scoreOf(a);
      const right = scoreOf(b);
      if (left === null && right === null) return 0;
      if (left === null) return 1;
      if (right === null) return -1;
      return right - left;
    };
  }

  // The welcomeness chip on issue cards (#987). The pipeline (#986) stores
  // repo.welcome = { score, parts }; the site only formats it. These are the points each part
  // can earn, used when data/issues.json has no welcome_weights (data from before the score).
  const WELCOME_WEIGHTS = { merge_rate: 40, merge_speed: 20, replies: 15, recent_commit: 15, contributing: 10 };
  // Pipeline field and i18n key suffix (welcome.part.*), in the order the README lists them.
  const WELCOME_PARTS = [
    ["merge_rate", "mergeRate"],
    ["merge_speed", "mergeSpeed"],
    ["replies", "replies"],
    ["recent_commit", "recentCommit"],
    ["contributing", "contributing"],
  ];
  // Same bar as the "welcoming projects only" filter (#1009): from 60 the chip gets the good dot.
  const WELCOMING_SCORE = 60;

  function welcomeScore(repo) {
    const value = repo?.welcome?.score;
    return typeof value === "number" && Number.isFinite(value) ? value : null;
  }

  // Projects without a score (not scored yet, or the data predates #987) never count as welcoming.
  function isWelcoming(repo, threshold = WELCOMING_SCORE) {
    const score = welcomeScore(repo);
    return score !== null && score >= threshold;
  }

  function welcomeTone(score) {
    return typeof score === "number" && score >= WELCOMING_SCORE ? "good" : "neutral";
  }

  // [{ key, field, points, max }] in README order. A part the data lacks counts as 0 points.
  function welcomeParts(welcome, weights) {
    return WELCOME_PARTS.map(([field, key]) => {
      const points = welcome?.parts?.[field];
      const max = weights?.[field];
      return {
        key,
        field,
        points: typeof points === "number" ? points : 0,
        max: typeof max === "number" ? max : WELCOME_WEIGHTS[field],
      };
    });
  }

  function demoteStalled(issues, repositories) {
    const keep = [];
    const stalled = [];
    for (const issue of issues) {
      const repo = repositories[issue.repo];
      (repo && mergeHealth(repo)?.kind === "stalls" ? stalled : keep).push(issue);
    }
    return keep.concat(stalled);
  }

  const api = {
    mergesFast, isWelcoming, smallProject, keepsContributors, anyKeepsContributors, mergeSpeed, isDocsIssue, signals, score, bestBets, byScore, byWelcoming,
    hasWelcomeScores, welcomeScore, welcomeTone, welcomeParts, WELCOME_WEIGHTS, mergeHealth, demoteStalled, risks, manyAttempts, teamFirst,
  };
  if (typeof window !== "undefined") window.RadarPick = api;
  if (typeof globalThis !== "undefined") globalThis.RadarPick = api;
})();
