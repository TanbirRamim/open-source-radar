// Open Source Radar: the shared header, "What next" and footer on every page (see scripts/chrome.py).
// One network call, same origin: data/deadlines.json for the announcement bar. Dates written into the
// page at render time are re-checked against this browser's clock (data-until, data-countdown).
// Every step is wrapped so a broken one never stops the others or the page.
(() => {
  "use strict";

  // Same key and list as tracker.js (pinned by scripts/site_chrome.test.mjs).
  const TRACKER_KEY = "radar-tracked-issues";
  const STATUSES = ["tracked", "claimed", "forked", "pr", "merged"];
  const LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
  // English for the strings this file writes, until i18n.js is ready (or if it fails to load).
  const ENGLISH = {
    "nav.myPrsCount": "Tracked issues: {count}",
    "go.nextStepFormat": "Next: {step}",
    "go.stepClaim": "comment to claim it",
    "go.stepPr": "open your pull request",
    "go.stepReview": "answer review comments",
    "go.myPrsWhy": "Where each one stands and what to do next",
    "announce.closes": "{program}: applications close {date}",
    "announce.opens": "{program}: applications open {date}",
    "announce.starts": "{program} starts {date}",
    "home.scanned": "checked {ago}",
  };
  const STEP_KEYS = { tracked: "go.stepClaim", claimed: "go.stepPr", forked: "go.stepPr", pr: "go.stepReview" };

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
      const label = count ? t("nav.myPrsCount", { count: formatted }) : "";
      node.textContent = label;
      // Where the header shows only the icon and the count, a pointer can still read what they mean.
      const link = node.closest?.(".tracked-link");
      if (link) {
        if (label) link.setAttribute("title", label);
        else link.removeAttribute("title");
      }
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

  // The soft star lines. There are two moments, and a browser sees each at most once, ever: "engaged" is
  // the /issues/ note after a save, "merged" is a first merge (the merge card's "Your card is ready" or
  // the tracker, whichever comes first). Each moment has its own key, so the note on /issues/ can't use up
  // the line kept for a merge. A key is set the moment its line appears, not on dismiss, so that line
  // never comes back. No storage means no line.
  const STAR_NUDGE_KEY = "radar-star-nudge";
  const STAR_MERGED_KEY = "radar-star-merged";
  const STAR_KEYS = new Map([["engaged", STAR_NUDGE_KEY], ["merged", STAR_MERGED_KEY]]);
  function claimStarNudge(store, moment = "engaged") {
    try {
      const key = STAR_KEYS.get(moment);
      if (!store || !key || store.getItem(key)) return false;
      store.setItem(key, "shown");
      return true;
    } catch (e) {
      return false;
    }
  }
  // /for-you/ calls this when the account a visitor looked up for themselves has Radar among the stars it
  // read: from then on both lines count as shown in this browser. The two keys stay after the tab closes.
  // They hold "shown" and not the account, and the note under the form on /for-you/ says they are kept.
  function markStarred(store) {
    try {
      if (!store) return false;
      for (const key of STAR_KEYS.values()) if (!store.getItem(key)) store.setItem(key, "shown");
      return true;
    } catch (e) {
      return false;
    }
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

  // --header-h: how tall the pinned header really is, for everything that sticks or stops right below it.
  // style.css has the one-row heights. Long labels wrap the nav to a second row in some languages, and the
  // row comes and goes with the window's width and the tracked count, so watch the header itself.
  function setupHeaderHeight(doc, win = window) {
    const header = doc.querySelector(".site-header");
    if (!header || typeof win.ResizeObserver !== "function") return;
    let last = 0;
    new win.ResizeObserver(() => {
      const height = header.getBoundingClientRect().height;
      if (!height || height === last) return;
      last = height;
      doc.documentElement.style.setProperty("--header-h", `${height}px`);
    }).observe(header);
  }

  // The phone Menu: a link to the footer site map, upgraded to a disclosure button.
  function setupMenu(doc) {
    const header = doc.querySelector(".site-header");
    const toggle = header?.querySelector(".menu-toggle");
    if (!toggle) return null;
    toggle.setAttribute("role", "button");
    toggle.setAttribute("aria-controls", "site-nav");
    toggle.setAttribute("aria-expanded", "false");
    const setOpen = (open) => {
      header.classList.toggle("menu-open", open);
      toggle.setAttribute("aria-expanded", String(open));
    };
    // The menu comes before the toggle in the page, so opening it moves focus to its first link;
    // Escape brings focus back to the toggle.
    const toggleMenu = () => {
      const open = !header.classList.contains("menu-open");
      setOpen(open);
      if (open) header.querySelector?.(".site-nav a")?.focus?.();
    };
    toggle.addEventListener("click", (event) => {
      event.preventDefault();
      toggleMenu();
    });
    // A role=button must answer Space too; Enter already follows the link.
    toggle.addEventListener("keydown", (event) => {
      if (event.key === " ") {
        event.preventDefault();
        toggleMenu();
      }
    });
    doc.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && header.classList.contains("menu-open")) {
        setOpen(false);
        toggle.focus();
      }
    });
    header.querySelectorAll(".site-nav a").forEach((link) => link.addEventListener("click", () => setOpen(false)));
    // Tab out of the header and the sheet closes, or it would cover what has focus. This listens to where
    // focus lands, not where it leaves: Safari gives a clicked button no focus, so a rule on leaving would
    // close the sheet before a click on its theme button counts.
    doc.addEventListener("focusin", (event) => {
      if (header.classList.contains("menu-open") && !header.contains(event.target)) setOpen(false);
    });
    const wide = window.matchMedia?.("(min-width: 75.0625rem)");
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


  // ---- Dates: the page is rendered a few times a day, the reader's clock decides what is past ----

  const DAY = 86400000;
  function localeOf() {
    return (typeof window !== "undefined" && window.RadarI18n?.locale) || "en";
  }
  // Today as YYYY-MM-DD in the reader's own time zone.
  function todayIso(now = new Date()) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }
  function daysUntil(iso, now = new Date()) {
    const [y, m, d] = iso.split("-").map(Number);
    const [ty, tm, td] = todayIso(now).split("-").map(Number);
    return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(ty, tm - 1, td)) / DAY);
  }
  // "today", "in 5 days", "in 3 weeks", "in 4 months", in the reader's language.
  function relativeDays(days, locale = localeOf()) {
    let value = days;
    let unit = "day";
    if (Math.abs(days) >= 60) { value = Math.round(days / 30); unit = "month"; }
    else if (Math.abs(days) >= 21) { value = Math.round(days / 7); unit = "week"; }
    try { return new Intl.RelativeTimeFormat(locale, { numeric: "auto" }).format(value, unit); }
    catch (e) { return days === 0 ? "today" : `in ${days} days`; }
  }
  function shortDate(iso, locale = localeOf()) {
    try {
      const [y, m, d] = iso.split("-").map(Number);
      // English reads "31 Dec", the way the pages write dates.
      const loc = /^en\b/i.test(locale) ? "en-GB" : locale;
      return new Intl.DateTimeFormat(loc, { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(Date.UTC(y, m - 1, d)));
    } catch (e) { return iso; }
  }

  // data-until="YYYY-MM-DD": the row is about something that ends that day, so hide it after.
  // data-countdown on a <time datetime>: "in 5 days", and .is-soon on its row within two weeks.
  // data-ago="<ISO timestamp>": "checked 40 minutes ago", counted like dataAge in app.js. With a clock
  // here more than ten minutes behind no age would be true, so it gives the date.
  function fillDates(doc, now = new Date()) {
    const today = todayIso(now);
    doc.querySelectorAll("[data-until]").forEach((node) => {
      const until = node.getAttribute("data-until");
      if (until && until < today) node.hidden = true;
    });
    doc.querySelectorAll("time[data-countdown]").forEach((node) => {
      const iso = (node.getAttribute("datetime") || "").slice(0, 10);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return;
      const days = daysUntil(iso, now);
      node.textContent = relativeDays(days);
      // Amber only for something running out: a window that closes (data-countdown="closes"), not one
      // that opens or starts. A bare data-countdown counts as closing.
      const kind = node.getAttribute("data-countdown") || "closes";
      node.parentElement?.classList.toggle("is-soon", kind === "closes" && days >= 0 && days <= 14);
    });
    doc.querySelectorAll("[data-ago]").forEach((node) => {
      const at = Date.parse(node.getAttribute("data-ago"));
      if (Number.isNaN(at)) return;
      const late = Math.floor((now.getTime() - at) / 60000);
      const minutes = Math.max(0, late);
      let ago;
      try {
        const rtf = new Intl.RelativeTimeFormat(localeOf(), { numeric: "auto" });
        ago = minutes < 60 ? rtf.format(-minutes, "minute") : minutes < 2880 ? rtf.format(-Math.floor(minutes / 60), "hour") : rtf.format(-Math.floor(minutes / 1440), "day");
      } catch (e) { return; }
      if (late < -10) ago = `${new Date(at).toISOString().slice(0, 16).replace("T", " ")} UTC`;
      // Japanese and Chinese put the next word right after the time. After "UTC" it needs a space.
      node.textContent = t("home.scanned", { ago }).replace(/UTC(?=\p{L})/u, "UTC ");
    });
  }

  // The next confirmed application deadline, else the next confirmed date of any kind.
  function pickDeadline(milestones, now = new Date()) {
    const today = todayIso(now);
    const ahead = (milestones || []).filter((m) => m && typeof m.at === "string" && m.at >= today && m.status !== "expected");
    return ahead.find((m) => m.what === "closes") || ahead[0] || null;
  }

  // The announcement bar: one line about the next real deadline, from data/deadlines.json. Its place is held
  // from the first paint (style.css), so the page doesn't move when the line arrives. With nothing to
  // show, or no answer after 8 seconds, .is-empty gives the place back.
  function setupAnnounce(doc, now = new Date()) {
    const bar = doc.getElementById("announce");
    const text = doc.getElementById("announce-text");
    const src = bar?.getAttribute("data-src");
    if (!bar) return null;
    const close = () => { bar.classList.add("is-empty"); return null; };
    if (!text || !src || typeof fetch !== "function") return close();
    return fetch(src, { credentials: "same-origin", signal: window.AbortSignal?.timeout?.(8000) })
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        const next = pickDeadline(data?.milestones, now);
        if (!next) return close();
        const render = () => {
          const key = { closes: "announce.closes", opens: "announce.opens", starts: "announce.starts" }[next.what] || "announce.closes";
          const more = bar.querySelector(".announce-more");
          const link = doc.createElement("a");
          link.href = `${more?.getAttribute("href") || "programs/"}#${encodeURIComponent(next.id)}`;
          link.textContent = t(key, { program: next.program, date: shortDate(next.at) });
          text.replaceChildren(link);
          let when = bar.querySelector(".announce-when");
          if (!when) {
            when = doc.createElement("time");
            when.className = "announce-when";
            text.after(when);
          }
          when.setAttribute("datetime", next.at);
          when.textContent = relativeDays(daysUntil(next.at, now));
          bar.hidden = false;
        };
        render();
        doc.addEventListener("radar:i18n-ready", render);
        return next;
      })
      .catch(close);
  }

  // Row "More" menus (details.row-more on /issues/ and /for-you/): one open at a time, closed by a
  // click elsewhere, by focus moving on, or by Escape, which hands focus back to the summary.
  function setupRowMenus(doc) {
    doc.addEventListener("toggle", (event) => {
      const opened = event.target;
      if (!opened.matches?.("details.row-more") || !opened.open) return;
      for (const other of doc.querySelectorAll("details.row-more[open]")) if (other !== opened) other.open = false;
    }, true);
    const closeOthers = (event) => {
      for (const menu of doc.querySelectorAll("details.row-more[open]")) {
        if (!menu.contains(event.target)) menu.open = false;
      }
    };
    doc.addEventListener("click", closeOthers);
    // Safari gives a pressed button no focus. It focuses the nearest element around it that takes focus, here
    // the whole list, while the button is still down. Closing then would take the menu away before the click.
    doc.addEventListener("focusin", (event) => {
      if (!event.target.querySelector?.("details.row-more[open]")) closeOthers(event);
    });
    doc.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      const menu = event.target.closest?.("details.row-more[open]");
      if (!menu) return;
      menu.open = false;
      menu.querySelector("summary")?.focus();
    });
  }

  // One line for screen readers, on pages with no status line of their own: a button that turns to
  // "Copied" says so without words otherwise. The region is added first and filled a moment later, because
  // a region that arrives with its text in it is often not read.
  let sayTimer = null;
  function say(doc, message) {
    let line = doc.getElementById("radar-say");
    if (!line) {
      line = doc.createElement("p");
      line.id = "radar-say";
      line.className = "visually-hidden";
      line.setAttribute("aria-live", "polite");
      (doc.querySelector("main") ?? doc.body).append(line);
    }
    line.textContent = "";
    clearTimeout(sayTimer);
    sayTimer = setTimeout(() => { line.textContent = message; }, 100);
  }

  // Copy buttons next to a snippet (project pages) or a comment (/adopt/): <button data-copy-from="id">.
  // The badge page has its own (badge.js, data-copy), so this only looks at data-copy-from. A screen reader
  // doesn't hear a button's new text, so a [data-copy-status] next to the button gets it too, and where there
  // is none, the page's own line (say) does.
  function setupCopy(doc) {
    doc.addEventListener("click", async (event) => {
      const button = event.target.closest?.("button[data-copy-from]");
      const field = button && doc.getElementById(button.dataset.copyFrom);
      if (!field) return;
      const label = button.dataset.label || button.textContent;
      button.dataset.label = label;
      const status = button.parentElement?.querySelector("[data-copy-status]");
      const report = (text) => {
        button.textContent = text;
        if (status) status.textContent = text;
        else say(doc, text);
      };
      try {
        await navigator.clipboard.writeText(field.value ?? field.textContent);
        report("Copied");
      } catch (e) {
        // A form field selects itself. A paragraph can't, so its text is selected for it: Ctrl+C then
        // has something to copy.
        if (typeof field.select === "function") field.select();
        else try { window.getSelection().selectAllChildren(field); } catch (err) { /* nothing to select with */ }
        report(`Press ${/Mac|iPhone|iPad/.test(navigator.platform ?? "") ? "Cmd" : "Ctrl"}+C to copy`);
      }
      setTimeout(() => {
        button.textContent = label;
        if (status) status.textContent = "";
      }, 2000);
    });
  }

  // Wide tables sit in a .table-scroll box that scrolls sideways on phones. Keyboard users can only
  // scroll it once it can take focus, so a box that overflows gets tabindex, a region role and the
  // nearest heading as its name; one that fits stays out of the tab order.
  function setupScrollRegions(doc, win = window) {
    const boxes = [...doc.querySelectorAll(".table-scroll")];
    if (!boxes.length) return;
    const nameOf = (box) => {
      const caption = box.querySelector("caption")?.textContent?.trim();
      if (caption) return caption;
      for (let node = box; node; node = node.parentElement) {
        for (let prev = node.previousElementSibling; prev; prev = prev.previousElementSibling) {
          if (/^H[2-4]$/.test(prev.tagName)) return prev.textContent.trim();
        }
        if (node.tagName === "SECTION" || node.tagName === "MAIN") break;
      }
      return "";
    };
    const update = () => {
      for (const box of boxes) {
        if (box.scrollWidth > box.clientWidth + 1) {
          box.setAttribute("tabindex", "0");
          box.setAttribute("role", "group"); // not a region: a landmark per table, often named like its section
          const name = nameOf(box);
          if (name && !box.hasAttribute("aria-labelledby")) box.setAttribute("aria-label", name);
        } else if (box.getAttribute("tabindex") === "0") {
          box.removeAttribute("tabindex");
          box.removeAttribute("role");
          box.removeAttribute("aria-label");
        }
      }
    };
    update();
    // A table inside a closed <details> has no width until it opens.
    doc.addEventListener("toggle", update, true);
    let frame = 0;
    const later = () => {
      win.cancelAnimationFrame?.(frame);
      frame = win.requestAnimationFrame ? win.requestAnimationFrame(update) : (update(), 0);
    };
    // A box or its table can change width without a resize, for example when the web font swaps in
    // after the first check. Watch both where ResizeObserver exists, the window otherwise.
    if (typeof win.ResizeObserver === "function") {
      const observer = new win.ResizeObserver(later);
      for (const box of boxes) {
        observer.observe(box);
        const table = box.querySelector("table");
        if (table) observer.observe(table);
      }
    } else {
      win.addEventListener?.("resize", later);
    }
  }

  function fillText(doc, store) {
    try { fillTracking(doc, store); } catch (e) { /* never break the page */ }
    try { fillDates(doc); } catch (e) { /* the rendered dates stay */ }
  }

  function run(doc) {
    const store = storage();
    for (const step of [fixFragmentLinks, setupTheme, setupHeaderHeight, setupMenu, setupBackToTop, setupAnnounce, setupRowMenus, setupCopy, setupScrollRegions]) {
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

  const api = { TRACKER_KEY, STATUSES, STAR_NUDGE_KEY, STAR_MERGED_KEY, claimStarNudge, markStarred, say, tracked, nextStepKey, storedLogin, withLogin, setFlags, fillTracking, fillLogin, setupMenu, fixFragmentLinks, todayIso, daysUntil, relativeDays, fillDates, pickDeadline, setupAnnounce, run };
  if (typeof window !== "undefined") window.RadarChrome = api;
  if (typeof document !== "undefined" && !(typeof window !== "undefined" && window.__radarChromeNoRun)) run(document);
})();
