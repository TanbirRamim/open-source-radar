// /events/ (scripts/pages/events.py). The page is complete without this file: calls are listed in UTC,
// every month and event is in the HTML. This adds what needs the reader's clock and time zone:
// call times in their own zone, what is on this week, countdowns, the night side and the reader's
// zone on the map, and filters that keep their state in the URL. No network requests.
(() => {
  "use strict";

  const DAY = 86400000;
  const WEEK = 7 * DAY;
  const ENGLISH = {
    "events.tzLine": "Times are in your time zone, {zone}.",
    "events.yourTime": "your time",
    "events.onNow": "On now",
    "events.weekEmpty": "Nothing is on in the next seven days.",
    "events.weekNext": "The next one is {name}.",
    "events.showing": "Showing {n} of {total} events.",
    "events.monthCount": "{n} of {total}",
    "events.today": "today",
    "events.tomorrow": "tomorrow",
    "events.showMore": "Show {n} more",
  };

  function t(key, values = {}) {
    const i18n = typeof window !== "undefined" ? window.RadarI18n : null;
    let text = i18n ? i18n.t(key, values) : null;
    if (!text || text === key) text = (ENGLISH[key] || key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
    return text;
  }

  // ---- Dates on the reader's clock -----------------------------------------------------------

  const pad = (n) => String(n).padStart(2, "0");
  function todayIso(now) {
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }
  function addDays(iso, days) {
    const [y, m, d] = iso.split("-").map(Number);
    const value = new Date(Date.UTC(y, m - 1, d) + days * DAY);
    return value.toISOString().slice(0, 10);
  }
  function daysBetween(fromIso, toIso) {
    const parse = (iso) => { const [y, m, d] = iso.split("-").map(Number); return Date.UTC(y, m - 1, d); };
    return Math.round((parse(toIso) - parse(fromIso)) / DAY);
  }
  // "On now", "today", "tomorrow", "in 5 days", "in 3 weeks", "in 4 months".
  function countdownText(startIso, endIso, now) {
    const today = todayIso(now);
    if (startIso <= today && today <= endIso) return t("events.onNow");
    const days = daysBetween(today, startIso);
    if (days === 0) return t("events.today");
    if (days === 1) return t("events.tomorrow");
    if (days < 21) return `in ${days} days`;
    if (days < 60) return `in ${Math.round(days / 7)} weeks`;
    return `in ${Math.round(days / 30)} months`;
  }

  function readerZone() {
    try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { return ""; }
  }

  // "10:30" (or "10:30 AM" where the reader's locale uses a 12-hour clock), "Tue 19 Jan".
  function formatters(zone) {
    const opts = zone ? { timeZone: zone } : {};
    let lang = "en";
    try { lang = (navigator.languages && navigator.languages[0]) || navigator.language || "en"; } catch (e) { /* keep en */ }
    let time;
    try { time = new Intl.DateTimeFormat(lang, { hour: "numeric", minute: "2-digit", ...opts }); }
    catch (e) { time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" }); }
    const parts = new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", ...opts });
    const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short", ...opts });
    const day = (date) => {
      const bits = Object.fromEntries(parts.formatToParts(date).map((p) => [p.type, p.value]));
      return `${bits.weekday} ${bits.day} ${bits.month}`;
    };
    return { time: (d) => time.format(d), day, weekday: (d) => weekday.format(d) };
  }

  function fillLocalTimes(doc, fmt) {
    doc.querySelectorAll("time[data-local]").forEach((node) => {
      const at = new Date(node.getAttribute("datetime"));
      if (Number.isNaN(at.getTime())) return;
      const mode = node.getAttribute("data-local");
      if (!node.title) node.title = `${pad(at.getUTCHours())}:${pad(at.getUTCMinutes())} UTC`;
      if (mode === "time") node.textContent = fmt.time(at);
      else if (mode === "day") node.textContent = fmt.day(at);
      else if (mode === "weekday-time") {
        node.textContent = `${fmt.weekday(at)} ${fmt.time(at)} ${t("events.yourTime")}`;
        node.hidden = false;
      }
    });
    // The line above the list names the reader's zone, so each row only needs the time.
    doc.querySelectorAll("[data-local-zone]").forEach((node) => { node.hidden = true; });
  }

  // ---- This week ----------------------------------------------------------------------------

  function fillWeek(doc, now) {
    const list = doc.querySelector("[data-week]");
    if (!list) return;
    const today = todayIso(now);
    const weekEnd = addDays(today, 7);
    let shown = 0;
    let next = null;
    list.querySelectorAll(".wk-row").forEach((row) => {
      let visible;
      let live = false;
      let future;
      if (row.hasAttribute("data-at")) {
        const at = Date.parse(row.getAttribute("data-at"));
        const end = Date.parse(row.getAttribute("data-end"));
        visible = end > now.getTime() && at < now.getTime() + WEEK;
        live = at <= now.getTime() && now.getTime() < end;
        future = at >= now.getTime() + WEEK;
      } else {
        const first = row.getAttribute("data-day");
        const last = row.getAttribute("data-last") || first;
        visible = last >= today && first <= weekEnd;
        live = first <= today && today <= last;
        future = first > weekEnd;
      }
      row.hidden = !visible;
      const tag = row.querySelector("[data-now]");
      if (tag) tag.hidden = !(visible && live);
      if (visible) shown += 1;
      else if (future && !next) next = row.querySelector(".wk-name a")?.textContent || null;
    });
    const empty = doc.querySelector("[data-week-empty]");
    if (empty) {
      empty.hidden = shown > 0;
      if (!shown) empty.textContent = [t("events.weekEmpty"), next ? t("events.weekNext", { name: next }) : ""].join(" ").trim();
    }
  }

  function fillCountdowns(doc, now) {
    doc.querySelectorAll(".countdown[data-start]").forEach((node) => {
      const start = node.getAttribute("data-start");
      const end = node.getAttribute("data-end") || start;
      node.textContent = countdownText(start, end, now);
      const days = daysBetween(todayIso(now), start);
      node.parentElement?.classList.toggle("is-soon", days <= 14 && end >= todayIso(now));
    });
  }

  // ---- Filters ------------------------------------------------------------------------------

  const FIELDS = ["kind", "region", "format"];

  function readState(search) {
    const params = new URLSearchParams(search);
    const state = { when: "", kind: "", region: "", format: "", beginner: false };
    const when = params.get("when");
    if (when === "30" || when === "90") state.when = when;
    for (const name of FIELDS) state[name] = (params.get(name) || "").toLowerCase();
    state.beginner = params.get("beginner") === "1";
    return state;
  }

  function isActive(state) {
    return Boolean(state.when || state.kind || state.region || state.format || state.beginner);
  }

  function rowMatches(row, state, today) {
    const data = row.dataset;
    if (state.kind && data.kind !== state.kind) return false;
    if (state.region && data.region !== state.region) return false;
    if (state.format === "online" && data.format === "in-person") return false;
    if (state.format === "in-person" && data.format === "online") return false;
    if (state.beginner && data.bf !== "1") return false;
    if (state.when) {
      if (!data.start) return false;
      if (data.start > addDays(today, Number(state.when))) return false;
    }
    return true;
  }

  function phone() {
    return Boolean(window.matchMedia?.("(max-width: 40rem)").matches);
  }

  function applyFilters(doc, state, now, { initial = false } = {}) {
    const today = todayIso(now);
    const active = isActive(state);
    let shown = 0;
    let total = 0;
    const months = [...doc.querySelectorAll(".ev-month")];
    months.forEach((month, index) => {
      let inMonth = 0;
      let rows = 0;
      month.querySelectorAll(".ev-row").forEach((row) => {
        if (row.hidden) return; // past on the reader's clock (site.js data-until)
        rows += 1;
        const ok = rowMatches(row, state, today);
        row.classList.toggle("is-filtered", !ok);
        if (ok) inMonth += 1;
      });
      total += rows;
      shown += inMonth;
      month.hidden = rows === 0 || inMonth === 0;
      const count = month.querySelector(".ev-month-count");
      if (count) {
        const all = rows;
        count.textContent = active ? t("events.monthCount", { n: inMonth, total: all }) : `${all} ${all === 1 ? "event" : "events"}`;
      }
      if (active) month.open = inMonth > 0;
      else if (initial) month.open = index < (phone() ? 1 : 2);
      clipMonth(doc, month, !active && phone());
    });
    const line = doc.querySelector("[data-showing]");
    if (line) {
      if (!line.dataset.text) line.dataset.text = line.textContent;
      line.textContent = active ? t("events.showing", { n: shown, total }) : line.dataset.text;
    }
    const none = doc.querySelector("[data-none]");
    if (none) none.hidden = shown > 0;
  }

  // On a phone a month shows its first few events and a button for the rest, so the page stays short.
  const PHONE_ROWS = 4;
  function clipMonth(doc, month, clip) {
    const rows = [...month.querySelectorAll(".ev-row")].filter((row) => !row.hidden && !row.classList.contains("is-filtered"));
    let more = month.querySelector(".ev-more");
    const extra = clip && month.dataset.expanded !== "1" ? rows.slice(PHONE_ROWS) : [];
    rows.forEach((row) => row.classList.toggle("is-clipped", extra.includes(row)));
    if (!extra.length) { if (more) more.hidden = true; return; }
    if (!more) {
      more = doc.createElement("button");
      more.type = "button";
      more.className = "btn btn-quiet btn-sm ev-more";
      more.addEventListener("click", () => {
        month.dataset.expanded = "1";
        const first = month.querySelector(".ev-row.is-clipped");
        month.querySelectorAll(".ev-row.is-clipped").forEach((row) => row.classList.remove("is-clipped"));
        more.hidden = true;
        first?.querySelector(".ev-name a")?.focus();
      });
      month.querySelector(".ev-rows")?.after(more);
    }
    more.textContent = t("events.showMore", { n: extra.length });
    more.hidden = false;
  }

  function writeUrl(state) {
    const params = new URLSearchParams(window.location.search);
    params.delete("when");
    params.delete("beginner");
    for (const name of FIELDS) params.delete(name);
    if (state.when) params.set("when", state.when);
    for (const name of FIELDS) if (state[name]) params.set(name, state[name]);
    if (state.beginner) params.set("beginner", "1");
    const query = params.toString();
    const url = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
    try { window.history.replaceState(null, "", url); } catch (e) { /* file:// or sandbox */ }
  }

  function setupFilters(doc, now) {
    const form = doc.querySelector("[data-filters]");
    if (!form) return;
    form.hidden = false;
    let state = readState(window.location.search);
    const sync = () => {
      for (const name of FIELDS) {
        const select = form.elements[name];
        if (select && [...select.options].some((o) => o.value === state[name])) select.value = state[name];
        else if (select) { select.value = ""; state[name] = ""; }
      }
      form.elements.beginner.checked = state.beginner;
      form.querySelectorAll("[data-range]").forEach((button) => {
        button.setAttribute("aria-pressed", String(button.getAttribute("data-range") === state.when));
      });
    };
    // On a phone the filters sit behind one button, which also says how many are on.
    const toggle = doc.querySelector("[data-filter-toggle]");
    if (toggle) {
      toggle.hidden = false;
      toggle.addEventListener("click", () => {
        const open = toggle.getAttribute("aria-expanded") !== "true";
        toggle.setAttribute("aria-expanded", String(open));
        form.classList.toggle("is-open", open);
      });
    }
    const update = (initial = false) => {
      sync();
      applyFilters(doc, state, now, { initial });
      if (!initial) writeUrl(state);
      const on = [state.when, state.kind, state.region, state.format, state.beginner].filter(Boolean).length;
      const count = toggle?.querySelector("[data-active-count]");
      if (count) count.textContent = on ? String(on) : "";
      if (initial && on && toggle) { toggle.setAttribute("aria-expanded", "true"); form.classList.add("is-open"); }
    };
    form.addEventListener("change", () => {
      for (const name of FIELDS) state[name] = form.elements[name].value;
      state.beginner = form.elements.beginner.checked;
      update();
    });
    form.addEventListener("submit", (event) => event.preventDefault());
    form.querySelectorAll("[data-range]").forEach((button) => button.addEventListener("click", () => {
      state.when = button.getAttribute("data-range");
      update();
    }));
    doc.querySelectorAll("[data-reset]").forEach((button) => button.addEventListener("click", () => {
      state = { when: "", kind: "", region: "", format: "", beginner: false };
      update();
    }));
    // "Next in each region": filter in place instead of loading the page again.
    doc.querySelectorAll("[data-region-link]").forEach((link) => link.addEventListener("click", (event) => {
      event.preventDefault();
      state = { when: "", kind: "", region: link.getAttribute("data-region-link"), format: "", beginner: false };
      update();
      const target = doc.getElementById("timeline");
      const smooth = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      target?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
      form.elements.region?.focus({ preventScroll: true });
    }));
    update(true);
    return () => applyFilters(doc, state, now);
  }

  // A link to #ev-<id> (a map pin, a shared link) opens the month it sits in and clears filters hiding it.
  function revealTarget(doc) {
    const id = decodeURIComponent((window.location.hash || "").slice(1));
    if (!id.startsWith("ev-")) return;
    const row = doc.getElementById(id);
    if (!row) return;
    const month = row.closest("details");
    if (month && !month.open) month.open = true;
    if (row.classList.contains("is-filtered")) doc.querySelector("[data-none] [data-reset], [data-reset]")?.click();
    row.scrollIntoView({ block: "center" });
  }

  // ---- Map: the reader's zone, the night side and the hour in each zone ---------------------

  const MAP = { step: 2, top: 76, rows: 66 };
  function mapX(lon) { return (lon + 180) / MAP.step - 0.5; }
  function mapY(lat) { return (MAP.top - lat) / MAP.step - 0.5; }

  // Where the sun is overhead (longitude, declination), accurate to a fraction of a degree.
  function sunPosition(date) {
    const n = (date.getTime() - Date.UTC(2000, 0, 1, 12)) / DAY;
    const r = Math.PI / 180;
    const L = (280.46 + 0.9856474 * n) % 360;
    const g = ((357.528 + 0.9856003 * n) % 360) * r;
    const lambda = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * r;
    const epsilon = (23.439 - 0.0000004 * n) * r;
    const declination = Math.asin(Math.sin(epsilon) * Math.sin(lambda)) / r;
    const ra = Math.atan2(Math.cos(epsilon) * Math.sin(lambda), Math.cos(lambda)) / r;
    const gmst = (18.697374558 + 24.06570982441908 * n) % 24;
    const lon = ((((ra - gmst * 15 + 540) % 360) + 360) % 360) - 180;
    return [lon, declination];
  }

  function nightPath(date) {
    const [sunLon, decl] = sunPosition(date);
    const r = Math.PI / 180;
    const tanDecl = Math.tan((Math.abs(decl) < 0.1 ? 0.1 : decl) * r);
    let d = "";
    for (let lon = -180; lon <= 180; lon += 2) {
      const lat = Math.max(-56, Math.min(76, Math.atan(-Math.cos((lon - sunLon) * r) / tanDecl) / r));
      d += `${lon === -180 ? "M" : "L"}${mapX(lon).toFixed(2)} ${mapY(lat).toFixed(2)}`;
    }
    // In northern summer the dark side wraps the south pole, so close the shape along the bottom.
    const edge = decl > 0 ? MAP.rows + 0.5 : -1;
    return `${d}L${mapX(180).toFixed(2)} ${edge}L${mapX(-180).toFixed(2)} ${edge}Z`;
  }

  function setupMap(doc, now) {
    const svg = doc.querySelector(".ev-map-svg");
    if (!svg) return;
    const zone = Math.trunc(-now.getTimezoneOffset() / 60);
    svg.querySelectorAll(`.band[data-zone="${zone}"]`).forEach((band) => band.classList.add("is-you"));
    const draw = () => {
      const at = new Date();
      svg.querySelector("[data-night]")?.setAttribute("d", nightPath(at));
      const hour = at.getUTCHours();
      doc.querySelectorAll("[data-hour]").forEach((node) => {
        const k = Number(node.getAttribute("data-hour"));
        node.textContent = pad((((hour + k) % 24) + 24) % 24);
        node.classList.toggle("is-you", k === zone);
      });
    };
    draw();
    doc.querySelectorAll("[data-hours], [data-hours-key], [data-night-key], [data-zone-key]").forEach((node) => { node.hidden = false; });
    // The night side moves about a degree every four minutes; once a minute is plenty, and only while visible.
    let timer = null;
    const tick = () => { if (!doc.hidden) draw(); };
    timer = window.setInterval(tick, 60000);
    doc.addEventListener("visibilitychange", tick);
    setupTips(doc, svg);
    return timer;
  }

  function setupTips(doc, svg) {
    const tip = doc.getElementById("ev-tip");
    const frame = svg.closest(".ev-map-frame");
    if (!tip || !frame) return;
    const show = (pin) => {
      let data;
      try { data = JSON.parse(pin.getAttribute("data-tip")); } catch (e) { return; }
      const today = todayIso(new Date());
      tip.replaceChildren();
      const title = doc.createElement("p");
      title.className = "ev-tip-title";
      title.textContent = data.title;
      const list = doc.createElement("ul");
      list.setAttribute("role", "list");
      for (const [name, when, status, id] of data.rows) {
        const row = doc.getElementById(`ev-${id}`);
        if (row && row.getAttribute("data-until") && row.getAttribute("data-until") < today) continue;
        const item = doc.createElement("li");
        const label = doc.createElement("span");
        label.textContent = name;
        const meta = doc.createElement("span");
        meta.className = "meta";
        meta.textContent = status === "expected" && !/expected/.test(when) ? `${when}, expected` : when;
        item.append(label, meta);
        list.append(item);
      }
      tip.append(title, list);
      tip.hidden = false;
      const box = frame.getBoundingClientRect();
      const dot = pin.getBoundingClientRect();
      const width = tip.offsetWidth;
      let left = dot.left - box.left + dot.width / 2 - width / 2;
      left = Math.max(8, Math.min(left, box.width - width - 8));
      let top = dot.top - box.top - tip.offsetHeight - 10;
      if (top < 8) top = dot.bottom - box.top + 10;
      tip.style.left = `${left}px`;
      tip.style.top = `${top}px`;
    };
    const hide = () => { tip.hidden = true; };
    svg.querySelectorAll(".pin").forEach((pin) => {
      pin.addEventListener("mouseenter", () => show(pin));
      pin.addEventListener("focus", () => show(pin));
      pin.addEventListener("mouseleave", hide);
      pin.addEventListener("blur", hide);
    });
    doc.addEventListener("keydown", (event) => { if (event.key === "Escape") hide(); });
  }

  // ---- Run ----------------------------------------------------------------------------------

  function fillText(doc, now) {
    const zone = readerZone();
    const fmt = formatters(zone);
    fillLocalTimes(doc, fmt);
    doc.querySelectorAll("[data-tz-line]").forEach((node) => {
      node.textContent = zone ? t("events.tzLine", { zone: zone.replace(/_/g, " ") }) : node.textContent;
    });
    fillWeek(doc, now);
    fillCountdowns(doc, now);
  }

  function run(doc) {
    const now = new Date();
    for (const step of [fillText, setupMap]) {
      try { step(doc, now); } catch (e) { /* the rendered page stays as it is */ }
    }
    let refilter = null;
    try { refilter = setupFilters(doc, now); } catch (e) { /* the full list stays */ }
    try { revealTarget(doc); } catch (e) { /* plain anchor */ }
    window.addEventListener?.("hashchange", () => { try { revealTarget(doc); } catch (e) { /* plain anchor */ } });
    // i18n.js rewrites [data-i18n] text after this file runs; say the dynamic lines again then.
    doc.addEventListener("radar:i18n-ready", () => {
      try { fillText(doc, new Date()); } catch (e) { /* keep */ }
      try { refilter?.(); } catch (e) { /* keep */ }
    });
  }

  const api = { todayIso, addDays, daysBetween, countdownText, readState, isActive, rowMatches, sunPosition, nightPath, fillWeek, applyFilters, run };
  if (typeof window !== "undefined") window.RadarEvents = api;
  if (typeof document !== "undefined" && !(typeof window !== "undefined" && window.__radarEventsNoRun)) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => run(document));
    else run(document);
  }
})();
