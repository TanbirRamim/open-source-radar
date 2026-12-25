// Open Source Radar: the shared header, "What next" and footer on every page (see scripts/chrome.py).
// No network calls. Every step is wrapped so a broken one never stops the others or the page.
(() => {
  "use strict";

  // Same key and list as tracker.js (pinned by scripts/site_chrome.test.mjs).
  const TRACKER_KEY = "radar-tracked-issues";
  const STATUSES = ["claimed", "forked", "pr", "merged"];
  const LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
  // English for the strings this file writes, until i18n.js is ready (or if it fails to load).
  const ENGLISH = {
    "nav.myPrsCount": "Tracked issues: {count}",
    "go.nextStepFormat": "Next: {step}",
    "go.stepClaim": "comment on the issue to claim it",
    "go.stepPr": "open your pull request",
    "go.stepReview": "answer review comments",
    "go.myPrsWhy": "Where each one stands and what to do next",
  };
  const STEP_KEYS = { claimed: "go.stepClaim", forked: "go.stepPr", pr: "go.stepReview" };

  function t(key, values = {}) {
    const i18n = typeof window !== "undefined" ? window.RadarI18n : null;
    let text = i18n ? i18n.t(key, values) : null;
    if (!text || text === key) text = (ENGLISH[key] || key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
    return text;
  }

  function storage() {
    try { return window.localStorage; } catch (e) { return null; }
  }

  // Tracked issues with a known status, as [url, entry] pairs. Broken JSON or blocked storage means none.
  function tracked(store) {
    try {
      const state = JSON.parse(store?.getItem(TRACKER_KEY) || "{}");
      if (!state || typeof state !== "object" || Array.isArray(state)) return [];
      return Object.entries(state).filter(([, entry]) => entry && STATUSES.includes(entry.status));
    } catch (e) {
      return [];
    }
  }

  // The newest tracked issue that isn't merged yet decides the "Next:" line.
  function nextStepKey(entries) {
    const open = entries.map(([, entry]) => entry).filter((entry) => entry.status !== "merged");
    if (!open.length) return null;
    open.sort((a, b) => String(b.updated || "").localeCompare(String(a.updated || "")));
    return STEP_KEYS[open[0].status] || null;
  }

  // The login to add as u= to For you links. When For you remembered a lookup ("Remember on this device"),
  // it restores that itself, skip list included, so the links stay plain: a u= would start a fresh
  // lookup and save an empty skip list over the remembered one. Otherwise use the tracker's login.
  function storedLogin(store) {
    try {
      const remembered = JSON.parse(store?.getItem("radar-for-you-user") || "null");
      if (remembered && typeof remembered.login === "string" && LOGIN.test(remembered.login)) return null;
    } catch (e) { /* unreadable: fall through */ }
    let login = null;
    try { login = store?.getItem("radar-github-user") || null; } catch (e) { login = null; }
    return typeof login === "string" && LOGIN.test(login) ? login : null;
  }

  // Adds u=<login> (and mode=next once a tracked PR merged) to a relative link, keeping its #hash.
  function withLogin(href, login, next, dropMode = false) {
    const [base, hash] = href.split("#");
    const [path, query = ""] = base.split("?");
    const params = new URLSearchParams(query);
    if (login) params.set("u", login);
    if (next) params.set("mode", "next");
    if (dropMode) params.delete("mode");
    const text = params.toString();
    return `${path}${text ? `?${text}` : ""}${hash !== undefined ? `#${hash}` : ""}`;
  }

  function fillTracking(doc, store) {
    const entries = tracked(store);
    const count = entries.length;
    const locale = window.RadarI18n?.locale || "en";
    let formatted = String(count);
    try { formatted = new Intl.NumberFormat(locale).format(count); } catch (e) { /* old browser */ }
    doc.querySelectorAll("[data-tracked-count]").forEach((node) => { node.textContent = count ? formatted : ""; });
    doc.querySelectorAll("[data-tracked-label]").forEach((node) => {
      node.textContent = count ? t("nav.myPrsCount", { count: formatted }) : "";
    });
    doc.querySelectorAll("[data-tracking-href]").forEach((link) => {
      if (!link.hasAttribute("data-plain-href")) link.setAttribute("data-plain-href", link.getAttribute("href"));
      link.setAttribute("href", link.getAttribute(count ? "data-tracking-href" : "data-plain-href"));
    });
    const key = nextStepKey(entries);
    const line = key ? t("go.nextStepFormat", { step: t(key) }) : t("go.myPrsWhy");
    doc.querySelectorAll("[data-next-step]").forEach((node) => { node.textContent = line; });
  }

  // The <html> flags the head script sets before first paint, set again after a change on this page
  // or in another tab, so the header and the "What next" rows follow without a reload.
  function setFlags(doc, store) {
    const entries = tracked(store);
    const merged = entries.filter(([, entry]) => entry.status === "merged").length;
    const root = doc.documentElement;
    if (entries.length) root.setAttribute("data-tracking", String(entries.length));
    else root.removeAttribute("data-tracking");
    if (merged) root.setAttribute("data-merged", String(merged));
    else root.removeAttribute("data-merged");
  }

  function fillLogin(doc, store) {
    const login = storedLogin(store);
    const merged = doc.documentElement.hasAttribute("data-merged");
    doc.querySelectorAll("a[data-user]").forEach((link) => {
      const modeNext = link.hasAttribute("data-mode-next");
      let href = link.getAttribute("href");
      // A link that gets mode=next only after a merge drops it again if that merge is untracked.
      if (modeNext && !merged) href = withLogin(href, null, false, true);
      const next = merged && modeNext;
      link.setAttribute("href", login || next ? withLogin(href, login, next) : href);
    });
  }

  function setupTheme(doc) {
    doc.querySelectorAll(".theme-toggle").forEach((button) => button.addEventListener("click", () => {
      const root = doc.documentElement;
      const systemDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
      const current = root.dataset.theme || (systemDark ? "dark" : "light");
      const next = current === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      try { window.localStorage.setItem("radar-theme", next); } catch (e) { /* storage unavailable */ }
    }));
  }

  // The phone Menu: a link to the footer site map, upgraded to a disclosure button.
  function setupMenu(doc) {
    const header = doc.querySelector(".site-header");
    const toggle = header?.querySelector(".menu-toggle");
    if (!toggle) return null;
    toggle.setAttribute("role", "button");
    toggle.setAttribute("aria-controls", "site-nav nav-tools");
    toggle.setAttribute("aria-expanded", "false");
    const setOpen = (open) => {
      header.classList.toggle("menu-open", open);
      toggle.setAttribute("aria-expanded", String(open));
    };
    toggle.addEventListener("click", (event) => {
      event.preventDefault();
      setOpen(!header.classList.contains("menu-open"));
    });
    // A role=button must answer Space too; Enter already follows the link.
    toggle.addEventListener("keydown", (event) => {
      if (event.key === " ") {
        event.preventDefault();
        setOpen(!header.classList.contains("menu-open"));
      }
    });
    doc.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && header.classList.contains("menu-open")) {
        setOpen(false);
        toggle.focus();
      }
    });
    header.querySelectorAll(".site-nav a").forEach((link) => link.addEventListener("click", () => setOpen(false)));
    const wide = window.matchMedia?.("(min-width: 48.0625rem)");
    wide?.addEventListener?.("change", (event) => { if (event.matches) setOpen(false); });
    return { setOpen };
  }

  // Back to top on long pages. On phones it waits until the reader scrolls back up a bit, and it
  // hides while the "What next" block or the footer is on screen so it never covers their links.
  function setupBackToTop(doc) {
    const link = doc.getElementById("back-to-top");
    if (!link) return;
    let peak = 0;
    let endInView = false;
    const update = () => {
      const y = window.scrollY;
      peak = Math.max(peak, y);
      const tall = doc.documentElement.scrollHeight > 3 * window.innerHeight;
      const phone = window.matchMedia?.("(max-width: 48rem)").matches;
      // Scrolling down again on a phone hides it until the reader heads back up.
      link.hidden = !tall || y < 1200 || endInView || (phone && peak - y < 300);
    };
    if ("IntersectionObserver" in window) {
      const seen = new Set();
      const observer = new IntersectionObserver((records) => {
        for (const record of records) {
          if (record.isIntersecting) seen.add(record.target);
          else seen.delete(record.target);
        }
        endInView = seen.size > 0;
        update();
      });
      doc.querySelectorAll("nav.next, footer.site-footer").forEach((node) => observer.observe(node));
    }
    window.addEventListener("scroll", update, { passive: true });
    link.addEventListener("click", (event) => {
      event.preventDefault();
      const smooth = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      window.scrollTo({ top: 0, behavior: smooth ? "smooth" : "auto" });
      // On the home page the filters are what you came back up for.
      // Elsewhere, focus the top of the page, so Tab carries on from the header, not from the footer.
      let target = doc.querySelector(".filters select");
      if (!target) {
        target = doc.getElementById("top");
        target?.setAttribute("tabindex", "-1");
      }
      target?.focus({ preventScroll: true });
    });
    update();
  }

  // 404.html sets <base href> to the site root, so "#main" would point at the home page. Point the
  // in-page links (skip link, Menu, Back to top) back at this page.
  function fixFragmentLinks(doc) {
    if (!doc.querySelector("base[href]")) return;
    const here = `${window.location.pathname}${window.location.search}`;
    doc.querySelectorAll('a[href^="#"]').forEach((link) => link.setAttribute("href", here + link.getAttribute("href")));
  }

  function fillText(doc, store) {
    try { fillTracking(doc, store); } catch (e) { /* never break the page */ }
  }

  function run(doc) {
    const store = storage();
    for (const step of [fixFragmentLinks, setupTheme, setupMenu, setupBackToTop]) {
      try { step(doc); } catch (e) { /* one broken part leaves the rest working */ }
    }
    fillText(doc, store);
    try { fillLogin(doc, store); } catch (e) { /* plain links still work */ }
    // i18n.js rewrites [data-i18n] text after this file runs, so fill the dynamic lines again then.
    doc.addEventListener("radar:i18n-ready", () => fillText(doc, store));
    // Tracking on this page (tracker.js) or in another tab changes the count, the rows and the links.
    const refresh = () => {
      try { setFlags(doc, store); } catch (e) { /* keep the old flags */ }
      fillText(doc, store);
      try { fillLogin(doc, store); } catch (e) { /* plain links still work */ }
    };
    doc.addEventListener("radar:tracker", refresh);
    window.addEventListener?.("storage", (event) => { if (!event.key || event.key === TRACKER_KEY) refresh(); });
    // For you says how many merged PRs it found; rows for people with history show from then on.
    doc.addEventListener("radar:history", (event) => {
      if (event.detail?.merged > 0) doc.documentElement.setAttribute("data-history", String(event.detail.merged));
    });
  }

  const api = { TRACKER_KEY, STATUSES, tracked, nextStepKey, storedLogin, withLogin, setFlags, fillTracking, fillLogin, setupMenu, fixFragmentLinks, run };
  if (typeof window !== "undefined") window.RadarChrome = api;
  if (typeof document !== "undefined" && !(typeof window !== "undefined" && window.__radarChromeNoRun)) run(document);
})();
