// /welcoming/: the language filter (?language=) and the per-project panel (?repo=owner/name) on the
// welcoming projects page. The page is rendered by scripts/radar.py and works without this script:
// every language section is in the HTML. The pure helpers are tested in scripts/site_welcoming.test.mjs.
(() => {
  "use strict";

  // Same wording as merge_time_words() in scripts/radar.py, so the panel and the rows agree.
  function mergeWords(hours) {
    if (typeof hours !== "number") return "";
    if (hours < 1) return "in under an hour";
    if (hours < 23.5) {
      const count = Math.round(hours);
      return `in about ${count} hour${count === 1 ? "" : "s"}`;
    }
    const days = Math.round(hours / 24);
    return `in about ${days} day${days === 1 ? "" : "s"}`;
  }

  // Same wording as _issues_words() in scripts/radar.py.
  function issuesWords(beginner, helpWanted) {
    const plural = (n) => (n === 1 ? "" : "s");
    if (beginner && helpWanted) return `${beginner} beginner issue${plural(beginner)}, ${helpWanted} help wanted`;
    if (beginner) return `${beginner} beginner issue${plural(beginner)}`;
    if (helpWanted) return `${helpWanted} help wanted issue${plural(helpWanted)}`;
    return "no open issues";
  }

  // "owner/name" or a github.com URL to the lowercased key used in projects.json, or "".
  function repoKey(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/\.git$/i, "").replace(/\/+$/, "");
    return /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/.test(value) ? value.toLowerCase() : "";
  }

  // The section language for a ?language= value: matches a section's language name, ignoring case.
  function pickLanguage(languages, value) {
    const wanted = String(value || "").trim().toLowerCase();
    return languages.find((language) => language.toLowerCase() === wanted) ?? "";
  }

  function ordinal(n) {
    const tens = n % 100;
    if (tens >= 11 && tens <= 13) return `${n}th`;
    return `${n}${{ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th"}`;
  }

  // Plain-words summary of one project from projects.json, or of a project that isn't listed.
  function describe(project, minPrs = 10, minAuthors = 3) {
    if (!project) {
      return {
        state: "missing",
        note: "It isn't listed on Radar right now. Radar lists active projects with open, unclaimed issues labeled " +
          "for newcomers, so it shows up again when it has one.",
      };
    }
    const facts = [];
    const speed = mergeWords(project.hours);
    // Figures only from a full read of the 90 days, and only where merges happen on GitHub.
    if (typeof project.prs === "number" && !project.capped && !["lands_elsewhere", "team"].includes(project.reason)) {
      if (speed) facts.push(`Merges outside PRs ${speed}`);
      facts.push(`Merged ${project.merged ?? 0} of the ${project.prs} opened in 90 days`);
    }
    if (typeof project.score === "number") {
      const where = project.rank && project.language
        ? `${ordinal(project.rank)} of ${project.ranked} scored ${project.language} projects` : "";
      return { state: "scored", score: project.score, where, facts };
    }
    // project.reason is welcome_gap() in scripts/radar.py: why a listed project has no score.
    const prs = typeof project.prs === "number" ? project.prs : 0;
    switch (project.reason) {
      case "capped":
        return {
          state: "capped", facts,
          note: "It gets more pull requests in 90 days than Radar reads for one project, so the numbers would " +
            "be partial. No score here means not enough data, not a bad project.",
        };
      case "team":
        return {
          state: "team", facts,
          note: "Only its own team can open pull requests, so there are none from outside to measure. No score " +
            "here means no data, not a bad project.",
        };
      case "lands_elsewhere":
        return {
          state: "elsewhere", facts,
          note: "Its pull requests get closed, not merged with GitHub's button. Projects that review changes " +
            "somewhere else work this way, so Radar can't measure merges there. No score here means no data, " +
            "not a bad project.",
        };
      case "few_authors": {
        const authors = typeof project.authors === "number" ? project.authors : 0;
        return {
          state: "few-authors", facts,
          note: `Its merged pull requests from outside the team came from ${authors} ` +
            `${authors === 1 ? "person" : "people"} in the last 90 days. A score needs at least ${minAuthors}, ` +
            "so for now it has none.",
        };
      }
      case "few":
        return {
          state: "few", facts,
          note: `Outside contributors opened ${prs} pull request${prs === 1 ? "" : "s"} there in the last 90 days. ` +
            `A score needs at least ${minPrs}, so for now it has none.`,
        };
      case "none_merged":
        return {
          state: "none", facts,
          note: `None of the ${prs} pull requests outside contributors opened there in the last 90 days got ` +
            "merged, so it has no score.",
        };
      case "pending":
        return {
          state: "pending", facts,
          note: "Radar is counting its outside pull requests again, so its score shows up after the next refresh.",
        };
      default:
        return { state: "unknown", facts, note: "Radar couldn't read its pull requests on the last refresh, so there's no score right now." };
    }
  }

  const PART_LABELS = {
    merge_rate: "Merge rate",
    merge_speed: "Merge speed",
    replies: "Maintainer replies",
    recent_commit: "Commits in the last 30 days",
    contributing: "Contributing guide",
  };

  const api = { mergeWords, issuesWords, repoKey, pickLanguage, describe, ordinal, PART_LABELS };
  if (typeof window !== "undefined") window.RadarWelcoming = api;
  if (typeof document === "undefined" || !document.getElementById("board-project")) return;

  const params = new URLSearchParams(location.search);
  // The language filter is left out of the page while no project is ranked; the ?repo= panel still works.
  const form = document.querySelector(".board-controls");
  const select = document.getElementById("board-language");
  const sections = [...document.querySelectorAll(".board[data-language]")];
  const languages = sections.map((section) => section.dataset.language).filter(Boolean);
  const panel = document.getElementById("board-project");

  function show(language) {
    for (const section of sections) section.hidden = section.dataset.language !== language;
    if (select) select.value = language;
  }

  function writeUrl(language) {
    const next = new URLSearchParams(location.search);
    if (language) next.set("language", language);
    else next.delete("language");
    const query = next.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}${location.hash}`);
  }

  let picked = false; // by the visitor, not by the address or the project
  if (form && select) {
    form.addEventListener("submit", (event) => event.preventDefault());
    select.addEventListener("change", () => {
      picked = true;
      show(select.value);
      writeUrl(select.value);
    });
    // The filter shows before this script is in, so a language picked by then goes before the one in the address.
    const linked = pickLanguage(languages, params.get("language"));
    const language = pickLanguage(languages, select.value) || linked;
    picked = language !== linked;
    show(language);
    if (picked) writeUrl(language);
  }

  const key = repoKey(params.get("repo"));
  if (!key) return;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function link(href, text) {
    const anchor = el("a", "", text);
    anchor.href = href;
    return anchor;
  }

  function renderPanel(data) {
    // Without the index we can't tell "not listed" from "didn't load", so say nothing.
    if (!data?.projects) return;
    const project = data.projects[key];
    const name = project?.name ?? params.get("repo").trim();
    const summary = describe(project, data.min_prs, data.min_authors);
    panel.replaceChildren();
    panel.setAttribute("role", "region");
    panel.setAttribute("aria-label", name);

    const title = el("p", "board-project-name");
    title.append(project ? link(`https://github.com/${project.name}`, project.name) : name);
    panel.append(title);

    if (summary.state === "scored") {
      const score = el("p", "board-project-score");
      score.append(el("span", "board-number", String(summary.score)), " of 100");
      if (summary.where) score.append(el("span", "board-project-where", summary.where));
      panel.append(score);
    }
    if (summary.facts?.length || project) {
      const facts = el("p", "board-facts");
      for (const fact of summary.facts ?? []) facts.append(el("span", "", fact));
      if (project) facts.append(link(`../?repo=${encodeURIComponent(project.name)}`, issuesWords(project.beginner, project.help_wanted)));
      panel.append(facts);
    }
    if (summary.state === "scored" && project.parts) {
      const parts = el("ul", "board-parts");
      for (const [part, points] of Object.entries(project.parts)) {
        const item = el("li", "", `${PART_LABELS[part] ?? part} `);
        item.append(el("span", "", `${points}/${data.weights?.[part] ?? "?"}`));
        parts.append(item);
      }
      panel.append(parts);
    }
    if (summary.note) panel.append(el("p", "board-project-note", summary.note));
    const links = el("p", "board-project-links");
    links.append(link(`../badge/?repo=${encodeURIComponent(name)}`, project ? "Get its README badge" : "README badges"));
    if (summary.state !== "scored") links.append(link("#how", "How the score works"));
    panel.append(links);
    panel.hidden = false;

    for (const row of document.querySelectorAll(".board-row.is-current")) row.classList.remove("is-current");
    for (const row of document.querySelectorAll(`.board-row[data-repo="${CSS.escape(key)}"]`)) row.classList.add("is-current");
    // Show the project's language next to the panel, unless the link asked for a language or one was picked.
    if (project?.language && !params.get("language") && !picked && languages.includes(project.language)) show(project.language);
  }

  fetch("projects.json")
    .then((response) => (response.ok ? response.json() : null))
    .catch(() => null)
    .then(renderPanel);
})();
