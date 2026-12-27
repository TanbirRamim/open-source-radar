// Deal a reproducible set of beginner issues, with at most one issue per project.
(() => {
  "use strict";

  function groupSize(value) {
    const n = Number(value);
    return Number.isFinite(n) && n > 0 ? Math.min(60, Math.max(5, Math.trunc(n))) : 25;
  }

  // Mix the seed and issue identity so the result does not depend on input order.
  function randomFor(seed, issue) {
    const key = String(seed) + "\0" + issue.repo + "\0" + issue.number;
    let hash = 2166136261;
    for (let i = 0; i < key.length; i++) hash = Math.imul(hash ^ key.charCodeAt(i), 16777619);
    hash = Math.imul(hash ^ (hash >>> 16), 0x7feb352d);
    hash = Math.imul(hash ^ (hash >>> 15), 0x846ca68b);
    return ((hash ^ (hash >>> 16)) >>> 0) / 4294967296;
  }

  function validIssue(issue) {
    return typeof issue?.repo === "string" && /^[a-z0-9-]+\/[a-z0-9_.-]+$/i.test(issue.repo) &&
      Number.isSafeInteger(issue.number) && issue.number > 0 && typeof issue.title === "string";
  }

  function dealIssues(data, { languages = [], count = 25, seed = "0", now = Date.parse(data?.generated_at || "") || 0 } = {}, pick = globalThis.RadarPick) {
    const wanted = new Set(languages.map((language) => String(language).toLowerCase()));
    const ranked = [];
    for (const issue of data?.issues || []) {
      if (!validIssue(issue) || issue.level !== "beginner" || (issue.comments || 0) >= 10) continue;
      const repo = data.repositories?.[issue.repo];
      if (!repo || (wanted.size && !wanted.has(String(repo.language || "").toLowerCase()))) continue;
      // A room full of PRs to a project that leaves outside PRs unmerged is the worst first session.
      if (pick.mergeHealth?.(repo)?.kind === "stalls") continue;
      const weight = Math.max(1, Math.min(20, pick.score(issue, repo, now)));
      // Weighted sampling keeps highly rated issues more likely without fixing their order.
      const priority = -Math.log(Math.max(Number.EPSILON, randomFor(seed, issue))) / weight;
      ranked.push({ issue, priority });
    }
    ranked.sort((a, b) => a.priority - b.priority ||
      a.issue.repo.localeCompare(b.issue.repo) || a.issue.number - b.issue.number);
    const seen = new Set();
    const result = [];
    for (const { issue } of ranked) {
      const project = issue.repo.toLowerCase();
      if (seen.has(project)) continue;
      seen.add(project);
      result.push(issue);
      if (result.length === groupSize(count)) break;
    }
    return result;
  }

  function escapeHtml(value) {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
    return String(value).replace(/[&<>"']/g, (character) => entities[character]);
  }

  function listHtml(issues) {
    return issues.map((issue, index) => {
      if (!validIssue(issue)) return "";
      const label = escapeHtml(issue.repo + "#" + issue.number);
      const url = "https://github.com/" + issue.repo + "/issues/" + issue.number;
      return "<li>Person " + (index + 1) + ': <a href="' + escapeHtml(url) + '">' + label +
        "</a>, " + escapeHtml(issue.title) + "</li>";
    }).join("");
  }

  function markdown(issues) {
    const escape = (value) => String(value).replace(/[\r\n]+/g, " ").replace(/([\\[\]*_<>])/g, "\\$1");
    return issues.filter(validIssue).map((issue, index) =>
      (index + 1) + ". Person " + (index + 1) + ": [" + escape(issue.repo + "#" + issue.number) +
      "](https://github.com/" + issue.repo + "/issues/" + issue.number + "), " + escape(issue.title)
    ).join("\n");
  }

  globalThis.RadarSession = { groupSize, dealIssues, escapeHtml, listHtml, markdown };
  if (typeof document === "undefined") return;

  const form = document.getElementById("session-form");
  const languages = document.getElementById("session-languages");
  const count = document.getElementById("session-count");
  const deal = document.getElementById("session-deal");
  const status = document.getElementById("session-status");
  const results = document.getElementById("session-results");
  const list = document.getElementById("session-list");
  const fallback = document.getElementById("session-fallback");
  const t = (key, values = {}) => globalThis.RadarI18n?.t(key, values, "en") || key;
  let data;
  let current = [];

  function seedValue() {
    const random = new Uint32Array(1);
    if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(random);
    else random[0] = Math.floor(Math.random() * 4294967296);
    return random[0].toString(36);
  }

  function restore() {
    const params = new URLSearchParams(location.search);
    const selected = new Set((params.get("lang") || "").split(",").map((name) => name.toLowerCase()));
    for (const option of languages.options) option.selected = selected.has(option.value.toLowerCase());
    count.value = groupSize(params.get("n"));
    const seed = params.get("seed");
    if (seed) show(seed);
    else {
      current = [];
      results.hidden = true;
      status.textContent = "";
    }
  }

  function show(seed) {
    const selected = [...languages.selectedOptions].map((option) => option.value);
    const size = groupSize(count.value);
    current = dealIssues(data, { languages: selected, count: size, seed });
    list.innerHTML = listHtml(current);
    results.hidden = false;
    fallback.hidden = true;
    status.textContent = current.length < size
      ? t("session.fewer", { count: current.length, requested: size })
      : t("session.ready", { count: current.length });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!data || !form.reportValidity()) return;
    const selected = [...languages.selectedOptions].map((option) => option.value.toLowerCase());
    const seed = seedValue();
    const params = new URLSearchParams();
    if (selected.length) params.set("lang", selected.join(","));
    params.set("n", groupSize(count.value));
    params.set("seed", seed);
    history.pushState(null, "", "?" + params.toString());
    show(seed);
  });
  document.getElementById("session-copy").addEventListener("click", async () => {
    const text = markdown(current);
    try {
      await navigator.clipboard.writeText(text);
      status.textContent = t("session.copied");
    } catch (error) {
      fallback.value = text;
      fallback.hidden = false;
      fallback.focus();
      fallback.select();
    }
  });
  document.getElementById("session-print").addEventListener("click", () => window.print());
  window.addEventListener("popstate", () => { if (data) restore(); });

  status.textContent = t("session.loading");
  fetch("../data/issues.json", { cache: "no-cache" })
    .then((response) => {
      if (!response.ok) throw new Error("Unable to load issues");
      return response.json();
    })
    .then((loaded) => {
      data = loaded;
      // Only offer languages that can deal at least one issue.
      const names = [...new Set((data.issues || [])
        .filter((issue) => issue.level === "beginner")
        .map((issue) => data.repositories?.[issue.repo]?.language)
        .filter(Boolean))].sort((a, b) => a.localeCompare(b));
      for (const name of names) {
        const option = document.createElement("option");
        option.value = name;
        option.textContent = name;
        languages.append(option);
      }
      deal.disabled = false;
      restore();
    })
    .catch(() => { status.textContent = t("session.loadFailed"); });
})();
