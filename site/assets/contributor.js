// /contributor/: username form, grouping of merged PRs by project, and the results list.
(() => {
  "use strict";

  // Interface strings come from assets/i18n.js (loaded before this script). Without it, keep the key
  // so a missing i18n file never stops the list from rendering.
  const t = (key, values = {}) => {
    const i18n = window.RadarI18n;
    return i18n ? i18n.t(key, values) : key.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  };

  const MONTH_FORMATS = new Map();
  function monthFormat(locale) {
    if (!MONTH_FORMATS.has(locale)) {
      MONTH_FORMATS.set(locale, new Intl.DateTimeFormat(locale, { month: "long", year: "numeric", timeZone: "UTC" }));
    }
    return MONTH_FORMATS.get(locale);
  }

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
    if (!Number.isFinite(time)) return "";
    const locale = (typeof window !== "undefined" && window.RadarI18n?.locale) || "en";
    return monthFormat(locale).format(new Date(time));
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

  // Radar's listed projects, keyed by lowercase "owner/name": GitHub repository names are case-insensitive,
  // and a contributor's repository_url may not match the case Radar stores. The page loads data/listed.json,
  // which is only the names ("repos"); data/issues.json keeps the same projects under "repositories" (issues
  // are the open ones, so some listed projects have none today), and its issues list is the last fallback.
  function radarRepos(data) {
    const repositories = data && typeof data === "object" && data.repositories;
    const names = Array.isArray(data?.repos)
      ? data.repos.filter((name) => typeof name === "string" && name.includes("/"))
      : repositories && typeof repositories === "object" && !Array.isArray(repositories)
      ? Object.keys(repositories)
      : [...new Set((Array.isArray(data?.issues) ? data.issues : [])
        .map((issue) => issue?.repo)
        .filter((name) => typeof name === "string" && name.includes("/")))];
    return new Map(names.map((name) => [name.toLowerCase(), name]));
  }

  // The name to link to in /?repo= when Radar lists this repository, else "".
  function onRadar(repo, listing) {
    if (typeof repo !== "string" || !repo.includes("/") || !listing || typeof listing.get !== "function") return "";
    return listing.get(repo.toLowerCase()) || "";
  }

  function summaryText(items) {
    const { total, projects, since } = groupSummary(groupByRepo(items));
    if (!total) return "";
    const start = month(since);
    if (!start) return "";
    return t("contributor.summary", {
      prs: t("contributor.mergedCount", { count: total, n: total }),
      projects: t("contributor.projectCount", { count: projects, n: projects }),
      month: start,
    });
  }

  // Once data/listed.json is in, its listed projects are here; render() reads this unless a caller passes
  // its own listing (the tests do), and a list that was drawn before the data arrived is drawn again.
  let radarListing = new Map();
  let renderedItems = null;

  function render(items, listing = radarListing) {
    if (typeof document === "undefined") return [];
    const results = document.getElementById("contributor-results");
    const summary = document.getElementById("contributor-summary");
    const list = document.getElementById("contributor-projects");
    if (!results || !summary || !list) return [];
    renderedItems = items;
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
      count.textContent = t("contributor.mergedCount", { count: group.count, n: group.count });
      const range = document.createElement("span");
      range.className = "contributor-range";
      range.textContent = formatRange(group.first, group.last);
      const headParts = [repo];
      const listed = onRadar(group.repo, listing);
      if (listed) {
        const chip = document.createElement("a");
        chip.className = "tag tag-online contributor-chip";
        // From /contributor/ this is /?repo=<owner/name>; relative so the site also works one folder down.
        chip.href = `../?repo=${encodeURIComponent(listed)}`;
        chip.textContent = t("contributor.onRadar");
        headParts.push(chip);
      }
      headParts.push(count, range);
      head.append(...headParts);
      row.append(head);

      const details = document.createElement("details");
      details.className = "contributor-prs";
      const toggle = document.createElement("summary");
      toggle.textContent = t("contributor.prs");
      details.append(toggle);
      const prs = document.createElement("ul");
      prs.className = "contributor-pr-list";
      for (const pr of group.prs) {
        const li = document.createElement("li");
        const label = pr.title || t("contributor.prNumber", { number: pr.number });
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

  const api = { validUsername, groupByRepo, radarRepos, onRadar, summaryText, formatRange, render };
  if (typeof window !== "undefined") window.RadarContributor = api;
  if (typeof document === "undefined") return;
  const input = document.getElementById("contributor-username");
  const fromUrl = new URLSearchParams(location.search).get("u");
  if (input && validUsername(fromUrl)) input.value = fromUrl;

  // Which projects Radar lists, for the On Radar chips. A missing or slow data file only leaves the
  // chips off; the list itself renders without them. Wait for the locale file so chip labels are in
  // the reader's language when the list is drawn later.
  const redraw = () => { if (renderedItems) render(renderedItems); };
  window.RadarI18n?.ready?.then?.(redraw);
  if (typeof fetch === "function") {
    fetch("../data/listed.json", { cache: "no-cache" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => { radarListing = radarRepos(data); redraw(); })
      .catch(() => { /* no chips without the data file */ });
  }
})();
