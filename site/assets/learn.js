// /learn/ chapters (scripts/pages/learn.py): keep checklist ticks in this browser and add a Copy button
// to command blocks. Without JavaScript the boxes still tick and the code can still be selected.
(function () {
  "use strict";

  const STORE = "radar-learn-checks";
  const t = (key, fallback) => {
    const value = window.RadarI18n?.t(key);
    return value && value !== key ? value : fallback;
  };

  function readStore() {
    try { return JSON.parse(localStorage.getItem(STORE) || "{}") || {}; } catch (error) { return {}; }
  }
  function writeStore(value) {
    try { localStorage.setItem(STORE, JSON.stringify(value)); } catch (error) { /* storage unavailable */ }
  }

  function checklists() {
    const article = document.querySelector(".ch-article[data-chapter]");
    if (!article) return;
    const chapter = article.dataset.chapter;
    const boxes = [...article.querySelectorAll(".checklist input[type=checkbox]")];
    if (!boxes.length) return;
    const saved = new Set(readStore()[chapter] || []);
    boxes.forEach((box) => { if (saved.has(box.id)) box.checked = true; });
    article.addEventListener("change", (event) => {
      const box = event.target;
      if (!(box instanceof HTMLInputElement) || !box.closest(".checklist")) return;
      const store = readStore();
      const ticked = boxes.filter((item) => item.checked).map((item) => item.id);
      if (ticked.length) store[chapter] = ticked;
      else delete store[chapter];
      writeStore(store);
    });
  }

  function copyButtons() {
    if (!navigator.clipboard) return;
    document.querySelectorAll(".prose pre.code[data-lang='bash'], .prose pre.code[data-lang='text']").forEach((pre) => {
      const code = pre.querySelector("code");
      if (!code) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "code-copy";
      button.textContent = t("learn.copy", "Copy");
      button.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(code.textContent);
          button.textContent = t("learn.copied", "Copied");
        } catch (error) {
          button.textContent = t("learn.copyFailed", "Select and copy");
        }
        window.RadarChrome?.say?.(document, button.textContent);
        setTimeout(() => { button.textContent = t("learn.copy", "Copy"); }, 1600);
      });
      pre.classList.add("has-copy");
      pre.append(button);
    });
  }

  // The chapter list is open in the HTML (so it works without JavaScript); on narrow screens it folds
  // above the chapter, and on wide ones it stays open as the sidebar.
  function chapterNav() {
    const fold = document.querySelector(".ch-nav-fold");
    if (!fold || !window.matchMedia) return;
    const narrow = window.matchMedia("(max-width: 64rem)");
    const summary = fold.querySelector("summary");
    // On wide screens the list can't be folded, so its title is a title: not a stop for the Tab key.
    const sync = () => {
      fold.open = !narrow.matches;
      if (summary) summary.tabIndex = narrow.matches ? 0 : -1;
    };
    sync();
    narrow.addEventListener?.("change", sync);
    fold.addEventListener("toggle", () => { if (!narrow.matches && !fold.open) fold.open = true; });
  }

  function start() {
    chapterNav();
    checklists();
    copyButtons();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
