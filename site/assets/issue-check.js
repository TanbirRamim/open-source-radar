// /badge/: check whether a GitHub issue is ready for a newcomer. The checks are plain advice, not a
// score: each one shows a tick or a one-line tip. The label list mirrors [issues] labels in
// scripts/config.toml (scripts/test_radar.py keeps the two in sync).
(() => {
  const REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;
  const ISSUE_PATH = /^([A-Za-z0-9-]{1,39})\/([A-Za-z0-9._-]{1,100})\/issues\/(\d+)\/?$/i;
  const API = "https://api.github.com";

  const NEWCOMER_LABELS = [
    "good first issue", "good-first-issue", "Good First Issue", "Good first issue",
    "good first bug", "first-timers-only", "first timers only",
    "help wanted", "help-wanted", "Help Wanted", "Help wanted", "status: help wanted", "E-help-wanted",
    "beginner", "beginner friendly", "beginner-friendly", "Beginner",
    "easy", "Easy", "E-easy", "difficulty: easy", "difficulty/easy", "level: easy",
    "up-for-grabs", "up for grabs", "contributions welcome", "contributions-welcome", "PR welcome", "PRs welcome", "hacktoberfest",
  ];

  // Accepts a github.com issue URL and returns { owner, repo, number }, or null for anything else.
  function parseIssueUrl(input) {
    let url;
    try {
      url = new URL(String(input || "").trim());
    } catch {
      return null;
    }
    if (!["https:", "http:"].includes(url.protocol)) return null;
    if (!/(?:^|\.)github\.com$/i.test(url.hostname)) return null;
    const match = url.pathname.replace(/^\/+/, "").match(ISSUE_PATH);
    if (!match || /\/\.\.?$/.test(`${match[1]}/${match[2]}`)) return null;
    return { owner: match[1], repo: match[2], number: match[3] };
  }

  function labelNames(issue) {
    const labels = Array.isArray(issue?.labels) ? issue.labels : [];
    return labels.map((label) => (typeof label === "string" ? label : label?.name)).filter((name) => typeof name === "string");
  }

  function checkIssue(issue, labels = NEWCOMER_LABELS) {
    const body = typeof issue?.body === "string" ? issue.body : "";
    // GitHub blob links point at a file too, so keep the path they name while dropping the URL itself.
    const withoutLinks = body.replace(/https?:\/\/\S+/g, (url) => {
      const blob = url.match(/github\.com\/[^/]+\/[^/]+\/blob\/[^/]+\/(.+)$/i);
      return blob ? ` ${blob[1].split("#")[0]} ` : " ";
    });
    const names = labelNames(issue);
    const assignees = Array.isArray(issue?.assignees) ? issue.assignees : [];

    // GitHub treats label names case-insensitively, so "Good First Issue" counts as well.
    const wanted = new Set(labels.map((label) => label.toLowerCase()));
    const hasLabel = names.some((name) => wanted.has(name.toLowerCase()));
    const notAssigned = !issue?.assignee && assignees.length === 0;
    const hasCodeBlock = /```/.test(body);
    const hasPath = /(?:^|[\s`"'([<])(?:(?:[A-Za-z0-9._-]+\/)+[A-Za-z0-9._-]+|[A-Za-z0-9._-]+\.(?:py|js|mjs|cjs|ts|tsx|rs|go|md|rst|html|htm|css|scss|json|toml|yml|yaml|txt|c|cc|cpp|h|java|rb|php|cs|sh|sql|kt|swift|ex|exs|lua|dart)\b)/i.test(withoutLinks);
    const hasDone = /(?:\n\s*[-*]\s*\[[ xX]\]|\bdone when\b|\bacceptance\b|\bhow to (?:check|verify|test)\b|\bexpected\b|\bshould\b|\bverify\b|\btests?\b)/i.test(body);
    const hasClaim = /\b(?:claim|take|assign(?:ed)?|comment|working on|before starting|pick another|\/take)\b/i.test(body);
    const prose = withoutLinks.replace(/```[\s\S]*?```/g, " ");
    const words = prose.trim().split(/\s+/).filter((word) => /[A-Za-z0-9]/.test(word)).length;
    const sentences = (prose.match(/[.!?](?:\s|$)/g) || []).length;
    const hasDetail = words >= 40 && sentences >= 2;

    return [
      { key: "label", ok: hasLabel },
      { key: "unassigned", ok: notAssigned },
      { key: "location", ok: hasCodeBlock || hasPath },
      { key: "done", ok: hasDone },
      { key: "claim", ok: hasClaim },
      { key: "detail", ok: hasDetail },
    ];
  }

  // Fetches one public GitHub issue. `kind` is "ok", "invalid", "rate-limit", "missing",
  // "pull-request" or "error"; the page turns each into a plain message.
  async function fetchIssue(url, fetchImpl = fetch) {
    const parsed = parseIssueUrl(url);
    if (!parsed) return { ok: false, kind: "invalid" };
    const endpoint = `${API}/repos/${encodeURIComponent(parsed.owner)}/${encodeURIComponent(parsed.repo)}/issues/${parsed.number}`;
    let response;
    try {
      response = await fetchImpl(endpoint, { headers: { Accept: "application/vnd.github+json" } });
    } catch {
      return { ok: false, kind: "error" };
    }
    if (response.status === 429 || (response.status === 403 && response.headers?.get?.("x-ratelimit-remaining") === "0")) {
      return { ok: false, kind: "rate-limit" };
    }
    // If the browser can't read the rate limit header, GitHub's 403 body still says so.
    if (response.status === 403) {
      const message = await response.json().then((body) => String(body?.message || ""), () => "");
      return { ok: false, kind: /rate limit/i.test(message) ? "rate-limit" : "error" };
    }
    if (response.status === 404) return { ok: false, kind: "missing" };
    if (!response.ok) return { ok: false, kind: "error" };
    let data;
    try {
      data = await response.json();
    } catch {
      return { ok: false, kind: "error" };
    }
    if (!data || typeof data !== "object" || typeof data.title !== "string") return { ok: false, kind: "missing" };
    if (data.pull_request) return { ok: false, kind: "pull-request" };
    return { ok: true, kind: "ok", issue: data, parsed };
  }

  const api = { NEWCOMER_LABELS, parseIssueUrl, labelNames, checkIssue, fetchIssue };
  if (typeof window !== "undefined") window.RadarIssueCheck = api;
  if (typeof document === "undefined") return;

  const input = document.getElementById("issue-check-url");
  const button = document.getElementById("issue-check-run");
  const status = document.getElementById("issue-check-status");
  const list = document.getElementById("issue-check-list");
  if (!input || !button || !status || !list) return;

  const t = window.RadarI18n?.t ?? ((key) => key);
  const TICK = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M3 8.5 6.5 12 13 4.5"/></svg>';
  const MISS = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M8 3.5v6M8 12.5v.5"/></svg>';
  const MESSAGES = {
    invalid: "badge.checkInvalid", "rate-limit": "badge.checkRateLimit",
    missing: "badge.checkMissing", "pull-request": "badge.checkPullRequest", error: "badge.checkError",
  };
  const NAMES = {
    label: "badge.checkLabel", unassigned: "badge.checkUnassigned", location: "badge.checkLocation",
    done: "badge.checkDone", claim: "badge.checkClaim", detail: "badge.checkDetail",
  };
  const TIPS = {
    label: "badge.checkTipLabel", unassigned: "badge.checkTipUnassigned", location: "badge.checkTipLocation",
    done: "badge.checkTipDone", claim: "badge.checkTipClaim", detail: "badge.checkTipDetail",
  };

  function showMessage(key) {
    list.replaceChildren();
    list.hidden = true;
    status.textContent = t(key);
    status.hidden = false;
  }

  function renderChecks(issue, parsed) {
    status.textContent = t("badge.checkResults", { issue: `${parsed.owner}/${parsed.repo}#${parsed.number}` });
    status.hidden = false;
    list.replaceChildren();
    for (const check of checkIssue(issue)) {
      const row = document.createElement("li");
      row.className = check.ok ? "issue-check-row is-ok" : "issue-check-row is-tip";
      const icon = document.createElement("span");
      icon.className = "issue-check-icon";
      icon.innerHTML = check.ok ? TICK : MISS;
      const hidden = document.createElement("span");
      hidden.className = "visually-hidden";
      hidden.textContent = t(check.ok ? "badge.checkPass" : "badge.checkFail");
      const body = document.createElement("span");
      body.className = "issue-check-body";
      const name = document.createElement("span");
      name.className = "issue-check-name";
      name.textContent = t(NAMES[check.key]);
      body.append(name);
      if (!check.ok) {
        const tip = document.createElement("span");
        tip.className = "issue-check-tip";
        tip.textContent = t(TIPS[check.key]);
        body.append(tip);
      }
      row.append(icon, hidden, body);
      list.append(row);
    }
    list.hidden = false;
  }

  let running = false;
  async function run() {
    if (running) return;
    running = true;
    button.disabled = true;
    status.setAttribute("aria-busy", "true");
    showMessage("badge.checkLoading");
    const result = await fetchIssue(input.value);
    if (result.ok) renderChecks(result.issue, result.parsed);
    else showMessage(MESSAGES[result.kind] || MESSAGES.error);
    button.disabled = false;
    status.removeAttribute("aria-busy");
    running = false;
  }

  button.addEventListener("click", run);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      return run();
    }
  });
})();
