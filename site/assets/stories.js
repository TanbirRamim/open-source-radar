// /stories/ (scripts/pages/stories.py): region and path filters, and the fold after the first stories.
// Every story is in the HTML, so without this script the page shows all of them and no filter buttons.
// The filters live in the URL (?region=africa&path=gsoc) so a filtered view can be shared.
(function () {
  "use strict";
  const list = document.querySelector(".st-list");
  const panel = document.querySelector(".st-filters");
  if (!list || !panel) return;
  const stories = [...list.querySelectorAll(".st-story")];
  const count = document.getElementById("st-count");
  const empty = document.getElementById("st-empty");
  const moreRow = document.querySelector(".st-more");
  const moreButton = document.getElementById("st-more");
  const total = stories.length;
  // How many stories show before "Show all": fewer on a phone, where each one is a screen tall.
  const foldAfter = matchMedia("(max-width: 40rem)").matches ? 6 : 12;
  const t = (key, values, fallback) => {
    const i18n = globalThis.RadarI18n;
    const text = i18n ? i18n.t(key, values) : key;
    return text === key ? fallback : text;
  };

  const params = new URLSearchParams(location.search);
  const state = {
    region: params.get("region") || "",
    path: params.get("path") || "",
    open: false,
  };
  const known = (group, value) => !value || panel.querySelector(`[data-${group}="${CSS.escape(value)}"]`);
  if (!known("region", state.region)) state.region = "";
  if (!known("path", state.path)) state.path = "";
  // A link to one story (/stories/#ruth-ikegah) opens the whole list, so the story is never folded away.
  const target = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if (target && target.classList.contains("st-story")) state.open = true;

  function matches(story) {
    const regions = (story.dataset.regions || "").split(" ");
    const paths = (story.dataset.paths || "").split(" ");
    return (!state.region || regions.includes(state.region)) && (!state.path || paths.includes(state.path));
  }

  function writeUrl() {
    const next = new URLSearchParams(location.search);
    for (const key of ["region", "path"]) {
      if (state[key]) next.set(key, state[key]);
      else next.delete(key);
    }
    const query = next.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}${location.hash}`);
  }

  function update() {
    const filtered = Boolean(state.region || state.path);
    let shown = 0;
    let folded = 0;
    for (const [index, story] of stories.entries()) {
      const match = matches(story);
      // Filtering shows every match; the fold only applies to the unfiltered list.
      const hide = !match || (!filtered && !state.open && index >= foldAfter);
      story.hidden = hide;
      if (match) shown += 1;
      if (match && hide) folded += 1;
    }
    for (const button of panel.querySelectorAll("button[data-region]")) {
      button.setAttribute("aria-pressed", String(button.dataset.region === state.region));
    }
    for (const button of panel.querySelectorAll("button[data-path]")) {
      button.setAttribute("aria-pressed", String(button.dataset.path === state.path));
    }
    count.textContent = filtered
      ? t("stories.showing", { shown, total }, `${shown} of ${total} stories`)
      : t("stories.count", { total }, `${total} stories`);
    empty.hidden = shown > 0;
    moreRow.hidden = folded === 0;
  }

  panel.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-region], button[data-path]");
    if (!button) return;
    if ("region" in button.dataset) state.region = button.dataset.region;
    else state.path = button.dataset.path;
    writeUrl();
    update();
  });

  moreButton.addEventListener("click", () => {
    const firstHidden = stories.find((story) => story.hidden && matches(story));
    state.open = true;
    update();
    // Move focus to the first story that just appeared, so keyboard readers carry on from there.
    const link = firstHidden && firstHidden.querySelector("a");
    if (link) link.focus();
  });

  panel.hidden = false;
  update();
  if (target && !target.hidden) target.scrollIntoView();
})();
