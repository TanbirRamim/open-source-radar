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
      // Nor can anyone in the room open a PR where only the project's own team may.
      if (pick.teamFirst?.(repo)) continue;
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

  const page = document.getElementById("main");
  const form = document.getElementById("session-form");
  const note = document.getElementById("session-note");
  const below = document.getElementById("session-below");
  const loading = document.getElementById("session-load");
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

  // The language picker: the chips in the page, one checkbox per language Radar covers.
  const languageBoxes = () => [...languages.querySelectorAll("input")];
  const checkedLanguages = () => languageBoxes().filter((box) => box.checked).map((box) => box.value);
  function languageChip(name) {
    const chip = document.createElement("label");
    const box = document.createElement("input");
    chip.className = "chip";
    box.type = "checkbox";
    box.name = "lang";
    box.value = name;
    chip.append(box, name);
    return chip;
  }
  // Once the data is in: switch off the chips of languages with no beginner issue right now, and add a
  // chip for a language the page doesn't have yet. Returns the names that were ticked and had to go.
  function matchChips(names) {
    for (const name of names) {
      if (!languageBoxes().some((box) => box.value === name)) languages.append(languageChip(name));
    }
    const off = languageBoxes().filter((box) => !names.has(box.value));
    const dropped = off.filter((box) => box.checked).map((box) => box.value);
    for (const box of off) {
      box.checked = false;
      box.disabled = true;
      box.parentElement.className = "chip is-off";
      box.parentElement.title = t("session.off");
    }
    return dropped;
  }

  function seedValue() {
    const random = new Uint32Array(1);
    if (globalThis.crypto?.getRandomValues) globalThis.crypto.getRandomValues(random);
    else random[0] = Math.floor(Math.random() * 4294967296);
    return random[0].toString(36);
  }

  // What the address asks for. A language Radar doesn't know, or has no issues in right now, goes in
  // `missing`, so the page can name it instead of dealing something else without a word.
  function readLink() {
    const params = new URLSearchParams(location.search);
    const names = (params.get("lang") || "").split(",")
      // In an address typed by hand, the plus signs of "c++" arrive as spaces.
      .map((name) => name.trimStart().replace(/ +$/, (spaces) => "+".repeat(spaces.length)))
      .filter(Boolean);
    const link = { any: !names.length, languages: [], missing: [], count: groupSize(params.get("n")), seed: params.get("seed") };
    link.cut = !link.seed && (params.has("lang") || params.has("n"));
    for (const name of names) {
      const box = languageBoxes().find((option) => option.value.toLowerCase() === name.toLowerCase());
      const known = box && !box.disabled;
      const group = known ? link.languages : link.missing;
      const shown = box ? box.value : name.slice(0, 30);
      if (!group.includes(shown)) group.push(shown);
    }
    return link;
  }

  function nameList(names) {
    const shown = names.length > 5 ? [...names.slice(0, 4), names.length - 4 + " more"] : names;
    return shown.length > 1 ? shown.slice(0, -1).join(", ") + " or " + shown.at(-1) : shown[0];
  }

  // Put the address into the form, and show what it deals once the issues are in.
  function restore() {
    const link = readLink();
    for (const box of languageBoxes()) box.checked = link.languages.includes(box.value);
    count.value = link.count;
    if (data) show(link);
  }

  function show(link, pressedDeal = false) {
    // Every language the link asked for is missing: dealing from all the others would be a different
    // list than it promised, so ask for a choice, above the chips where it is made.
    const nothingLeft = !link.any && !link.languages.length;
    const missing = link.missing.length ? t("session.none", { languages: nameList(link.missing) }) : "";
    current = link.seed && !nothingLeft ? dealIssues(data, link) : [];
    list.innerHTML = listHtml(current);
    results.hidden = !current.length;
    fallback.hidden = true;
    const dealt = current.length < link.count
      ? t("session.fewer", { count: current.length, requested: link.count })
      : t("session.ready", { count: current.length });
    const result = nothingLeft ? missing + " " + t("session.choose") : [link.seed ? dealt : "", missing].filter(Boolean).join(" ");
    // A link with nothing to show leaves the page at the top, so that is where it says why.
    const atTop = nothingLeft || (link.seed && !current.length && !pressedDeal);
    note.textContent = atTop ? result : "";
    status.textContent = atTop ? "" : result;
    page.classList.toggle("is-cut", link.cut);
    below.hidden = true;
    window.removeEventListener("scroll", pointDown);
  }

  function goToList() {
    const heading = document.getElementById("session-results-title");
    status.scrollIntoView({ block: "start" });
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }

  // The list is there and the page stayed where it was. While the list is under the bottom of the screen,
  // a link at the top says so. It goes once the list's heading is on the screen, and doesn't come back.
  // Without a list the section is hidden and measures 0, so there is no link either.
  function pointDown() {
    below.hidden = results.getBoundingClientRect().top < window.innerHeight - 40;
    if (below.hidden) window.removeEventListener("scroll", pointDown);
  }

  // A dealt link may take the visitor to its list only while they have done nothing here yet (the script
  // in the page notes the first thing they do). On a slow network the list can be many seconds late, and
  // by then they may be reading, scrolling or in the menu.
  function untouched() {
    const arrival = window.performance?.getEntriesByType?.("navigation")[0]?.type;
    // On Back and on a reload the browser puts the page where it was left.
    return page.dataset.acted === undefined && !window.scrollY && arrival !== "back_forward" && arrival !== "reload";
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!data || !form.reportValidity()) return;
    const selected = checkedLanguages().map((name) => name.toLowerCase());
    const seed = seedValue();
    const params = new URLSearchParams();
    if (selected.length) params.set("lang", selected.join(","));
    params.set("n", groupSize(count.value));
    params.set("seed", seed);
    history.pushState(null, "", "?" + params.toString());
    page.classList.remove("is-landed");
    show(readLink(), true);
    // With Deal near the bottom of the screen the list would start out of view.
    status.scrollIntoView({ block: "nearest" });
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
  below.addEventListener("click", (event) => {
    event.preventDefault();
    goToList();
    below.hidden = true;
  });
  window.addEventListener("popstate", restore);

  restore();
  // Only the beginner issues and the fields the deal reads (session_payload in scripts/radar.py).
  fetch("../data/session.json", { cache: "no-cache" })
    .then((response) => {
      if (!response.ok) throw new Error("Unable to load issues");
      return response.json();
    })
    .then((loaded) => {
      const names = new Set((loaded?.issues || [])
        .filter((issue) => issue.level === "beginner")
        .map((issue) => loaded.repositories?.[issue.repo]?.language)
        .filter(Boolean));
      if (!names.size) throw new Error("No issues in the file");
      data = loaded;
      // The form may have been used while the issues were loading: what is ticked and typed stays.
      const dropped = matchChips(names);
      const link = readLink();
      for (const name of dropped) if (!link.missing.includes(name)) link.missing.push(name);
      deal.disabled = false;
      loading.hidden = true;
      const land = untouched();
      show(link);
      page.classList.remove("is-dealt");
      if (current.length) page.classList.add("is-landed");
      // A dealt link opens on its list. The chips put the list a screen or more down on a phone, and
      // someone who only sees the form might press Deal and get a different list from the group's.
      // Focus goes with the page, so Tab carries on from the list and not from the chips above it.
      if (land && current.length) goToList();
      else {
        window.addEventListener("scroll", pointDown, { passive: true });
        pointDown();
      }
    })
    .catch(() => {
      // The message takes the form's place and its height, or as much of it as is on the screen, so
      // what follows stays where it is.
      const end = Math.min(status.getBoundingClientRect().bottom, window.innerHeight);
      status.style.minHeight = end - form.getBoundingClientRect().top + "px";
      form.hidden = true;
      page.classList.remove("is-dealt", "is-cut");
      status.textContent = t("session.loadFailed");
    });
})();
