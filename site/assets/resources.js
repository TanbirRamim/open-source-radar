// /resources/ (scripts/pages/resources.py): filter the library by topic, level, kind, language, free
// and a search, keep the choice in the URL, and fold long topics. Every resource is already in the HTML,
// so without JavaScript the page still lists them all, grouped by topic.
(function () {
  "use strict";

  const layout = document.querySelector(".res-layout");
  const form = document.querySelector(".res-filters");
  if (!layout || !form) return;

  const t = (key, fallback, values = {}) => {
    const value = window.RadarI18n?.t(key, values);
    const text = value && value !== key ? value : fallback;
    return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  };
  const number = (n) => n.toLocaleString("en-US");
  const FOLD = Number(layout.dataset.fold) || 6;
  const groups = [...layout.querySelectorAll(".res-group")];
  const items = [...layout.querySelectorAll(".res-item")];
  const topics = [...layout.querySelectorAll(".res-topic")];
  const levelButtons = [...form.querySelectorAll("[data-level]")];
  const count = layout.querySelector(".res-count");
  const empty = layout.querySelector(".res-empty");
  const fields = { q: form.elements.q, category: form.elements.category, kind: form.elements.kind, lang: form.elements.lang, free: form.elements.free };
  const opened = new Set(); // topics the reader unfolded
  const state = { q: "", category: "", level: "", kind: "", lang: "", free: false };

  function optionExists(select, value) {
    return [...select.options].some((option) => option.value === value);
  }

  function readURL() {
    const params = new URLSearchParams(location.search);
    state.q = (params.get("q") || "").slice(0, 80);
    state.category = optionExists(fields.category, params.get("category") || "") ? params.get("category") || "" : "";
    state.kind = optionExists(fields.kind, params.get("kind") || "") ? params.get("kind") || "" : "";
    state.lang = optionExists(fields.lang, params.get("lang") || "") ? params.get("lang") || "" : "";
    const level = params.get("level") || "";
    state.level = levelButtons.some((button) => button.dataset.level === level) ? level : "";
    state.free = params.get("free") === "1";
  }

  function writeURL() {
    const params = new URLSearchParams();
    if (state.category) params.set("category", state.category);
    if (state.level) params.set("level", state.level);
    if (state.kind) params.set("kind", state.kind);
    if (state.lang) params.set("lang", state.lang);
    if (state.free) params.set("free", "1");
    if (state.q.trim()) params.set("q", state.q.trim());
    const query = params.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}${location.hash.startsWith("#topic-") ? "" : location.hash}`);
  }

  function syncControls() {
    fields.q.value = state.q;
    fields.category.value = state.category;
    fields.kind.value = state.kind;
    fields.lang.value = state.lang;
    fields.free.checked = state.free;
    levelButtons.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.level === state.level)));
    topics.forEach((link) => {
      if (link.dataset.category === state.category) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
  }

  function matches(item) {
    const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    return (!state.category || item.dataset.category === state.category)
      && (!state.level || item.dataset.level === state.level)
      && (!state.kind || item.dataset.kind === state.kind)
      && (!state.lang || item.dataset.langs.split(" ").includes(state.lang))
      && (!state.free || item.dataset.free === "1")
      && words.every((word) => item.dataset.search.includes(word));
  }

  function filtering() {
    return Boolean(state.q.trim() || state.category || state.level || state.kind || state.lang || state.free);
  }

  function apply() {
    const narrowed = filtering();
    let shown = 0;
    let topicsShown = 0;
    groups.forEach((group) => {
      const members = [...group.querySelectorAll(".res-item")];
      const hits = members.filter(matches);
      group.hidden = hits.length === 0;
      if (hits.length) topicsShown += 1;
      shown += hits.length;
      // Fold a long topic when nothing is filtered, unless the reader opened it.
      const fold = !narrowed && !opened.has(group.dataset.category) && hits.length > FOLD + 1;
      members.forEach((item) => { item.hidden = !hits.includes(item) || (fold && hits.indexOf(item) >= FOLD); });
      let more = group.querySelector(".res-more");
      if (fold) {
        if (!more) {
          more = document.createElement("button");
          more.type = "button";
          more.className = "btn btn-quiet btn-sm res-more";
          more.addEventListener("click", () => {
            opened.add(group.dataset.category);
            const next = group.querySelectorAll(".res-item")[FOLD];
            apply();
            next?.querySelector("a")?.focus();
          });
          group.append(more);
        }
        more.textContent = t("resources.showMore", `Show all ${hits.length}`, { n: number(hits.length) });
        more.hidden = false;
      } else if (more) {
        more.hidden = true;
      }
    });
    const total = items.length;
    if (!narrowed) {
      count.textContent = t("resources.countAll", `${number(total)} resources in ${count.dataset.topics} topics.`, { n: number(total), topics: count.dataset.topics });
    } else if (shown === 1) {
      count.textContent = t("resources.countOne", `1 of ${number(total)} resources matches.`, { total: number(total) });
    } else {
      count.textContent = t("resources.countSome", `${number(shown)} of ${number(total)} resources match.`, { n: number(shown), total: number(total) });
    }
    empty.hidden = shown !== 0;
    count.hidden = shown === 0;
  }

  function update() {
    syncControls();
    apply();
    writeURL();
  }

  form.addEventListener("submit", (event) => event.preventDefault());
  fields.q.addEventListener("input", () => { state.q = fields.q.value; apply(); writeURL(); });
  fields.category.addEventListener("change", () => { state.category = fields.category.value; update(); });
  fields.kind.addEventListener("change", () => { state.kind = fields.kind.value; update(); });
  fields.lang.addEventListener("change", () => { state.lang = fields.lang.value; update(); });
  fields.free.addEventListener("change", () => { state.free = fields.free.checked; update(); });
  levelButtons.forEach((button) => button.addEventListener("click", () => { state.level = button.dataset.level; update(); }));
  topics.forEach((link) => link.addEventListener("click", (event) => {
    event.preventDefault();
    state.category = link.dataset.category;
    update();
    const target = state.category ? document.getElementById(`topic-${state.category}`) : layout;
    // The page's own stop below the pinned header (scroll-padding-top in style.css).
    const clear = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 16;
    const top = (target || layout).getBoundingClientRect().top + window.scrollY - clear;
    if (top < window.scrollY) window.scrollTo({ top, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
  layout.querySelector(".res-clear")?.addEventListener("click", () => {
    Object.assign(state, { q: "", category: "", level: "", kind: "", lang: "", free: false });
    update();
    fields.q.focus();
  });
  // "/" jumps to the search, as on the issue list, unless you are typing somewhere.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
    const active = document.activeElement;
    if (active && (active.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName))) return;
    event.preventDefault();
    fields.q.focus();
  });

  // A link to one topic (#topic-git-github) filters to it, like the topic list does.
  const hash = location.hash.match(/^#topic-([\w-]+)$/);
  readURL();
  if (hash && optionExists(fields.category, hash[1]) && !state.category) state.category = hash[1];
  // The filters show before this script is in. What was typed or picked by then goes before the address.
  const early = { q: fields.q.value, category: fields.category.value, kind: fields.kind.value, lang: fields.lang.value, free: fields.free.checked };
  const changed = Object.keys(early).filter((name) => early[name] && early[name] !== state[name]);
  for (const name of changed) state[name] = early[name];
  layout.classList.add("res-ready");
  syncControls();
  apply();
  if (changed.length) writeURL();
})();
