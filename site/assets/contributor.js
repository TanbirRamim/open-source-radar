// /contributor/: username form, grouping of merged PRs by project, and the results list.
(() => {
  "use strict";

  const MONTH_YEAR = new Intl.DateTimeFormat("en", { month: "long", year: "numeric", timeZone: "UTC" });

  function validUsername(name) {
    return typeof name === "string" && name.length <= 39 &&
      /^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$/.test(name);
  }

  // "https://api.github.com/repos/owner/name" -> "owner/name", or "" for anything else.
  function repoName(repositoryUrl) {
    const match = /\/repos\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/?$/.exec(String(repositoryUrl || ""));
    return match ? `${match[1]}/${match[2]}` : "";
  }

  function pullUrl(item, repo) {
    const raw = String(item?.html_url || "");
    if (/^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+\/pull\/\d+(?:[/?#].*)?$/.test(raw)) return raw;
    const number = Number(item?.number);
    return Number.isInteger(number) && number > 0 ? `https://github.com/${repo}/pull/${number}` : "";
  }

  // One entry per repository: how many merged PRs, the first and latest closed_at, and the PR
  // links/titles newest first. Most PRs first, then the latest close, then the name for a stable order.
  function groupByRepo(items) {
    const groups = new Map();
    for (const item of Array.isArray(items) ? items : []) {
      if (!item || typeof item !== "object") continue;
      const repo = repoName(item.repository_url);
      const closed = typeof item.closed_at === "string" ? item.closed_at : "";
      const time = Date.parse(closed);
      if (!repo || !Number.isFinite(time)) continue;
      const key = repo.toLowerCase();
      let group = groups.get(key);
      if (!group) {
        group = { repo, count: 0, first: closed, last: closed, firstTime: time, lastTime: time, prs: [] };
        groups.set(key, group);
      }
      group.count += 1;
      if (time < group.firstTime) { group.first = closed; group.firstTime = time; }
      if (time > group.lastTime) { group.last = closed; group.lastTime = time; }
      group.prs.push({
        number: Number(item.number) || 0,
        title: String(item.title || ""),
        url: pullUrl(item, repo),
        time,
      });
    }
    return [...groups.values()]
      .map(({ firstTime, lastTime, ...group }) => ({
        ...group,
        prs: group.prs
          .sort((a, b) => b.time - a.time || b.number - a.number)
          .map(({ time, ...pr }) => pr),
      }))
      .sort((a, b) => b.count - a.count || Date.parse(b.last) - Date.parse(a.last) || a.repo.localeCompare(b.repo));
  }

  function month(iso) {
    const time = Date.parse(iso);
    return Number.isFinite(time) ? MONTH_YEAR.format(new Date(time)) : "";
  }

  function formatRange(first, last) {
    const start = month(first);
    const end = month(last);
    if (!start) return end;
    if (!end || start === end) return start;
    return `${start} – ${end}`;
  }

  function groupSummary(groups) {
    const total = groups.reduce((sum, group) => sum + group.count, 0);
    const since = groups.reduce((min, group) => (!min || Date.parse(group.first) < Date.parse(min) ? group.first : min), "");
    return { total, projects: groups.length, since };
  }

  function summaryText(items) {
    const { total, projects, since } = groupSummary(groupByRepo(items));
    if (!total) return "";
    const pr = total === 1 ? "merged PR" : "merged PRs";
    const project = projects === 1 ? "project" : "projects";
    const start = month(since);
    return `${total} ${pr} in ${projects} ${project}${start ? ` since ${start}` : ""}`;
  }

  function render(items) {
    if (typeof document === "undefined") return [];
    const results = document.getElementById("contributor-results");
    const summary = document.getElementById("contributor-summary");
    const list = document.getElementById("contributor-projects");
    if (!results || !summary || !list) return [];
    const groups = groupByRepo(items);
    list.replaceChildren();
    if (!groups.length) {
      summary.textContent = "";
      results.hidden = true;
      return [];
    }
    summary.textContent = summaryText(items);
    for (const group of groups) {
      const row = document.createElement("li");
      row.className = "contributor-project";

      const head = document.createElement("div");
      head.className = "contributor-project-head";
      const repo = document.createElement("a");
      repo.className = "contributor-repo";
      repo.href = `https://github.com/${group.repo}`;
      repo.target = "_blank";
      repo.rel = "noopener noreferrer";
      repo.textContent = group.repo;
      const count = document.createElement("span");
      count.className = "contributor-count";
      count.textContent = `${group.count} merged ${group.count === 1 ? "PR" : "PRs"}`;
      const range = document.createElement("span");
      range.className = "contributor-range";
      range.textContent = formatRange(group.first, group.last);
      head.append(repo, count, range);
      row.append(head);

      const details = document.createElement("details");
      details.className = "contributor-prs";
      const toggle = document.createElement("summary");
      toggle.textContent = "Pull requests";
      details.append(toggle);
      const prs = document.createElement("ul");
      prs.className = "contributor-pr-list";
      for (const pr of group.prs) {
        const li = document.createElement("li");
        const label = pr.title || `Pull request #${pr.number}`;
        if (pr.url) {
          const link = document.createElement("a");
          link.href = pr.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = label;
          li.append(link);
        } else {
          const title = document.createElement("span");
          title.textContent = label;
          li.append(title);
        }
        if (pr.number) {
          const number = document.createElement("span");
          number.className = "contributor-pr-num";
          number.textContent = `#${pr.number}`;
          li.append(number);
        }
        prs.append(li);
      }
      details.append(prs);
      row.append(details);
      list.append(row);
    }
    results.hidden = false;
    return groups;
  }

  const api = { validUsername, groupByRepo, summaryText, formatRange, render };
  if (typeof window !== "undefined") window.RadarContributor = api;
  if (typeof document === "undefined") return;
  const input = document.getElementById("contributor-username");
  const fromUrl = new URLSearchParams(location.search).get("u");
  if (input && validUsername(fromUrl)) input.value = fromUrl;
})();
