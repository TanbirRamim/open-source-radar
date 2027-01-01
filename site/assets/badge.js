// /badge/: copy-paste README badges for maintainers. A project Radar lists gets its own badge
// (badges/<owner>/<repo>.svg, rebuilt with every data refresh) that shows its welcomeness score
// and links to it on /welcoming/. Anything else gets the plain "Listed on Open Source Radar"
// badge (assets/listed.svg), which links to Radar filtered to the repository.
(() => {
  // Every snippet URL is built from this one constant. It must equal SITE_URL in scripts/radar.py
  // (scripts/test_welcoming.py checks), so moving the site means changing the two together.
  const SITE = "https://radar.tanbirramim.com/";
  const IMAGE = `${SITE}assets/listed.svg`;
  const PROJECTS_URL = "../welcoming/projects.json";
  const PLAIN_PREVIEW = "../assets/listed.svg";
  const REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;
  // Same minimum as STATS_MIN_EXTERNAL_PRS in scripts/radar.py, for when projects.json doesn't say.
  const DEFAULT_MIN_PRS = 10;
  // WELCOME_MIN_AUTHORS in scripts/radar.py, for an index written before it carried min_authors.
  const DEFAULT_MIN_AUTHORS = 3;

  // Accepts "owner/name" or a github.com URL and returns "owner/name", or "" if it isn't one.
  function parseRepo(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/\.git$/i, "").replace(/\/+$/, "");
    return REPO.test(value) && !/\/\.\.?$/.test(value) ? value : "";
  }

  // A project's own badge. The files are lowercase, so "Owner/Repo" and "owner/repo" get the same one.
  // A name starting with a dot gets a "~" in front, since Pages leaves out dot files (badge_file() in
  // scripts/radar.py).
  function badgeUrl(repo, base = SITE) {
    const [owner, name] = repo.toLowerCase().split("/");
    return `${base}badges/${owner}/${name.startsWith(".") ? "~" : ""}${name}.svg`;
  }

  // project: true gives the project's own badge, linked to its score on /welcoming/. Otherwise the
  // plain listed badge, linked to Radar filtered to the repository (or the home page without one).
  function snippets(repo, { project = false } = {}) {
    let link = repo ? `${SITE}?repo=${encodeURIComponent(repo)}` : SITE;
    let image = IMAGE;
    let alt = "Listed on Open Source Radar";
    if (project && repo) {
      link = `${SITE}welcoming/?repo=${encodeURIComponent(repo)}`;
      image = badgeUrl(repo);
      alt = "Open Source Radar welcomeness score";
    }
    return {
      link,
      image,
      alt,
      markdown: `[![${alt}](${image})](${link})`,
      html: `<a href="${link}"><img src="${image}" alt="${alt}"></a>`,
    };
  }

  // What welcoming/projects.json says about `repo`. `index` is the parsed file, or null when it
  // couldn't be loaded. state is "empty" (no repository), "unknown" (no list to check against),
  // "unlisted", "listed" (listed but not scored) or "scored". reason says why a listed project has
  // no score (welcome_gap() in scripts/radar.py), prs how many outside PRs it had, and authors how
  // many outside people had one merged (only given when that is the reason).
  function lookup(index, repo) {
    const result = { state: "empty", canonical: repo || "", project: false, scored: false, score: null, reason: null, capped: false, prs: null, authors: null };
    if (!repo) return result;
    const projects = index && typeof index.projects === "object" ? index.projects : null;
    if (!projects) return { ...result, state: "unknown" };
    const key = repo.toLowerCase();
    const entry = Object.hasOwn(projects, key) ? projects[key] : null;
    if (!entry || typeof entry !== "object") return { ...result, state: "unlisted" };
    const scored = typeof entry.score === "number" && Number.isFinite(entry.score);
    return {
      state: scored ? "scored" : "listed",
      // The name as GitHub spells it, so the link reads "Owner/Repo" however it was typed.
      canonical: parseRepo(entry.name) || repo,
      project: true,
      scored,
      score: scored ? Math.round(entry.score) : null,
      reason: scored || typeof entry.reason !== "string" ? null : entry.reason,
      capped: entry.capped === true || entry.reason === "capped",
      prs: Number.isInteger(entry.prs) && entry.prs >= 0 ? entry.prs : null,
      authors: Number.isInteger(entry.authors) && entry.authors >= 0 ? entry.authors : null,
    };
  }

  function minPrs(index) {
    const value = index?.min_prs;
    return Number.isInteger(value) && value > 0 ? value : DEFAULT_MIN_PRS;
  }

  function minAuthors(index) {
    const value = index?.min_authors;
    return Number.isInteger(value) && value > 0 ? value : DEFAULT_MIN_AUTHORS;
  }

  // The sentence under the preview for a lookup result. `t` is RadarI18n.t.
  function statusText(result, t, min = DEFAULT_MIN_PRS, authors = DEFAULT_MIN_AUTHORS) {
    const repo = result.canonical;
    switch (result.state) {
      case "scored": return t("listed.statusScored", { repo, score: String(result.score) });
      case "listed":
        // Pull requests from the team only, or closed without GitHub's merge button: nothing to
        // measure, whatever else is known.
        if (result.reason === "team") return t("listed.statusTeam", { repo });
        if (result.reason === "lands_elsewhere") return t("listed.statusElsewhere", { repo });
        if (result.capped) return t("listed.statusBusy", { repo });
        if (result.reason === "few_authors" && result.authors !== null) {
          return t("listed.statusFewAuthors", { repo, min: String(authors), authors: String(result.authors) });
        }
        if (result.reason === "none_merged" && result.prs !== null) return t("listed.statusNoMerges", { repo, prs: String(result.prs) });
        if (result.prs !== null && result.prs < min) return t("listed.statusFew", { repo, min: String(min), prs: String(result.prs) });
        return t("listed.statusListed", { repo });
      case "unlisted": return t("listed.statusNotListed", { repo });
      case "unknown": return t("listed.statusUnknown");
      default: return t("listed.statusEmpty");
    }
  }

  // The "What next" rows for this repository: the issue list filtered to it, and its welcoming score.
  function withRepo(href, repo) {
    const [base, hash] = href.split("#");
    const [path, query = ""] = base.split("?");
    const params = new URLSearchParams(query);
    if (repo) params.set("repo", repo);
    else params.delete("repo");
    const text = params.toString();
    return `${path}${text ? `?${text}` : ""}${hash !== undefined ? `#${hash}` : ""}`;
  }

  const api = { parseRepo, badgeUrl, snippets, lookup, minPrs, minAuthors, statusText, withRepo, IMAGE, SITE, PROJECTS_URL };
  if (typeof window !== "undefined") window.RadarBadge = api;
  if (typeof document === "undefined" || !document.getElementById("badge-repo")) return;

  const t = window.RadarI18n?.t ?? ((key) => key);
  const input = document.getElementById("badge-repo");
  const hint = document.getElementById("badge-hint");
  const status = document.getElementById("badge-status");
  const outputs = { markdown: document.getElementById("badge-markdown"), html: document.getElementById("badge-html") };
  const preview = document.getElementById("badge-preview");
  const image = document.getElementById("badge-image");
  // "Preview what newcomers see" and "Your welcoming score" (scripts/chrome.py) follow the typed repo.
  const nextLinks = [...document.querySelectorAll('[data-dest="preview"] a, [data-dest="score"] a')]
    .map((link) => [link, link.getAttribute("href")]);

  // projects.json is fetched once, for the first valid repository: undefined until then, null if it failed.
  let index;
  let request = null;
  function loadIndex() {
    request ??= fetch(PROJECTS_URL)
      .then((response) => (response.ok ? response.json() : null))
      .catch(() => null)
      .then((data) => { index = data && typeof data === "object" ? data : null; });
    return request;
  }

  // Badges vary in width, so the preview keeps only its 20px height while a new one loads and takes
  // the real width once it's in. A project badge that fails to load falls back to the plain one.
  const broken = new Set();
  image.addEventListener("load", () => {
    if (image.naturalWidth) image.width = image.naturalWidth;
  });
  image.addEventListener("error", () => {
    const src = image.getAttribute("src");
    if (src === PLAIN_PREVIEW || broken.has(src)) return;
    broken.add(src);
    render();
  });

  // Grow each snippet box to fit its text, so the whole snippet is visible before copying, on a phone too.
  function fit() {
    for (const field of Object.values(outputs)) {
      field.style.height = "auto";
      field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
    }
  }
  let resizing = 0;
  window.addEventListener("resize", () => {
    cancelAnimationFrame(resizing);
    resizing = requestAnimationFrame(fit);
  });
  document.fonts?.ready.then(fit);

  function show(result) {
    const s = snippets(result.canonical, { project: result.project });
    outputs.markdown.value = s.markdown;
    outputs.html.value = s.html;
    fit();
    // The copied snippets need the public address; the preview just goes up from /badge/ on this one.
    preview.href = s.link.replace(SITE, "../");
    const src = result.project ? badgeUrl(result.canonical, "../") : PLAIN_PREVIEW;
    if (image.getAttribute("src") !== src) {
      image.removeAttribute("width");
      image.src = src;
    }
    image.alt = s.alt;
    for (const [link, href] of nextLinks) link.setAttribute("href", withRepo(href, result.canonical));
  }

  function setStatus(text) {
    // Only touch the live region when the sentence changes, so screen readers hear it once.
    if (status.textContent !== text) status.textContent = text;
  }

  function render() {
    const repo = parseRepo(input.value);
    hint.hidden = !input.value.trim() || Boolean(repo);
    if (repo && index === undefined) {
      show({ canonical: repo, project: false });
      setStatus(t("listed.checking"));
      loadIndex().then(render);
      return;
    }
    let result = lookup(index, repo);
    if (result.project && broken.has(badgeUrl(result.canonical, "../"))) {
      result = { ...result, state: "unknown", project: false };
    }
    show(result);
    setStatus(statusText(result, t, minPrs(index), minAuthors(index)));
  }

  // Wait for a pause in typing, so "r", "ru", "rus" don't each get read out as "isn't listed".
  let typing = null;
  input.addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(render, 250);
  });

  const fromUrl = new URLSearchParams(location.search).get("repo");
  if (fromUrl) input.value = fromUrl;
  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      // A paste followed by a quick click shouldn't copy the snippet from before the paste.
      clearTimeout(typing);
      render();
      const field = outputs[button.dataset.copy];
      try {
        await navigator.clipboard.writeText(field.value);
      } catch (error) {
        field.select();
        document.execCommand?.("copy");
      }
      button.textContent = t("listed.copied");
      window.RadarChrome?.say?.(document, button.textContent);
      setTimeout(() => { button.textContent = t("listed.copy"); }, 2000);
    });
  });
  render();
  // The sentence about a ?repo= was written in English if the reader's language came in after this script.
  document.addEventListener?.("radar:i18n-ready", render);
})();
