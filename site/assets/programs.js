// Open Source Radar: programs and deadlines. The date rules here mirror scripts/radar.py
// (date_state, date_countdown, date_sentence, program_section, ...), so /programs/ can redo its
// sections and countdowns for the visitor's own date, and the home page banner can pick a program.
// Pure functions are tested in scripts/site_programs.test.mjs. Days are whole day numbers.
(() => {
  "use strict";

  const DAY_MS = 86400000;
  const SOON_DAYS = 60;
  const CLOSING_DAYS = 14;
  const STALE_DAYS = 120;
  // The home banner shows a window that is open, or one that opens within this many days.
  const BANNER_DAYS = 21;
  const SECTIONS = ["open", "soon", "later", "funding", "closed"];
  const TOGGLES = ["paid", "students", "everyone", "underrepresented"];
  // Translated link text on the home banner for each program's "Prepare on Radar" page.
  const PREPARE_KEYS = { "beginner/gsoc/": "season.gsoc", "?level=beginner": "season.beginner", "first-pr/": "season.firstPr" };

  // "2027-03-15" -> a day number. Comparing day numbers can't be shifted by time zones.
  function dayNumber(iso) {
    const [year, month, day] = String(iso).split("-").map(Number);
    return Date.UTC(year, month - 1, day) / DAY_MS;
  }

  // Today on the visitor's own calendar, which is what "closes today" should mean to them.
  function todayNumber(now = new Date()) {
    return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / DAY_MS;
  }

  function bounds(entry) {
    const start = dayNumber(entry.start);
    return [start, entry.end ? dayNumber(entry.end) : start];
  }

  // before, open or after. A one-day apply date is a deadline: open until that day. An "opens" date
  // (applications open, no closing day published) stays open until the day radar.py puts in `until`.
  function dateState(entry, today) {
    const [start, end] = bounds(entry);
    if (entry.type === "apply" && !entry.end) return today <= start ? "open" : "after";
    if (today < start) return "before";
    if (entry.type === "opens") return entry.until && today > dayNumber(entry.until) ? "after" : "open";
    return today <= end ? "open" : "after";
  }

  // Whole weeks from 60 days and whole months from 120, rounded down like _in_days in radar.py.
  function inDays(days) {
    if (days <= 0) return "today";
    if (days === 1) return "tomorrow";
    if (days < 60) return `in ${days} days`;
    if (days < 120) return `in ${Math.floor(days / 7)} weeks`;
    return `in ${Math.floor(days / 30)} months`;
  }

  const capitalize = (text) => text.charAt(0).toUpperCase() + text.slice(1);

  function countdown(entry, today) {
    const [start, end] = bounds(entry);
    const state = dateState(entry, today);
    const closing = (days, verb) => ({ text: `${verb} ${inDays(days)}`, tone: days <= CLOSING_DAYS ? "warn" : "good" });
    if (entry.type === "opens") {
      if (state === "open") return { text: "Open now", tone: "good" };
      if (state === "after") return { text: "Passed", tone: "" };
      return { text: capitalize(inDays(start - today)), tone: "" };
    }
    if (entry.type === "apply") {
      if (state === "after") return { text: "Closed", tone: "" };
      if (!entry.end) return closing(start - today, "Due");
      if (state === "before") return { text: `Opens ${inDays(start - today)}`, tone: "" };
      return closing(end - today, "Closes");
    }
    if (!entry.end) {
      const days = start - today;
      return { text: days < 0 ? "Passed" : capitalize(inDays(days)), tone: "" };
    }
    if (state === "before") return { text: `Starts ${inDays(start - today)}`, tone: "" };
    if (state === "open") {
      const result = closing(end - today, "Ends");
      return entry.type === "event" ? result : { text: result.text, tone: "" };
    }
    return { text: "Ended", tone: "" };
  }

  // The countdown as a sentence led by the label: "Contributor applications close in 9 days".
  function sentence(entry, today) {
    const [start, end] = bounds(entry);
    const state = dateState(entry, today);
    const label = entry.label;
    if (entry.type === "opens" && state !== "before") return state === "open" ? `${label} now` : `${label}: passed`;
    if (entry.type === "apply" && entry.end) {
      if (state === "before") return `${label} open ${inDays(start - today)}`;
      if (state === "open") return `${label} close ${inDays(end - today)}`;
      return `${label} closed`;
    }
    if (!entry.end) return start - today >= 0 ? `${label} ${inDays(start - today)}` : `${label}: passed`;
    if (state === "before") return `${label} starts ${inDays(start - today)}`;
    if (state === "open") return `${label} ends ${inDays(end - today)}`;
    return `${label} ended`;
  }

  // A date that is behind us: a closed window, or a milestone day that has gone by.
  function isPast(entry, today) {
    const day = !entry.end && (entry.type === "event" || entry.type === "info");
    return dateState(entry, today) === "after" || (day && bounds(entry)[0] < today);
  }

  const ACTIONABLE = ["apply", "event", "opens"];
  const actionable = (program) => program.dates.filter((entry) => ACTIONABLE.includes(entry.type));
  // When an open date closes, for ordering. An "opens" date has no closing day, so it goes last.
  const openUntil = (entry) => (entry.type === "opens" ? Infinity : bounds(entry)[1]);

  function earliest(entries, pick) {
    let best = null;
    for (const entry of entries) {
      const key = pick(entry);
      if (!best || key < best.key || (key === best.key && entry.label < best.entry.label)) best = { key, entry };
    }
    return best ? best.entry : null;
  }

  // The date to act on next: the open window closing soonest, else the next one to open, else the next milestone.
  function nextDate(program, today) {
    const dates = actionable(program);
    const open = dates.filter((entry) => dateState(entry, today) === "open");
    if (open.length) return earliest(open, openUntil);
    const upcoming = dates.filter((entry) => dateState(entry, today) === "before");
    if (upcoming.length) return earliest(upcoming, (entry) => bounds(entry)[0]);
    const ahead = program.dates.filter((entry) => entry.type === "info" && bounds(entry)[1] >= today);
    return earliest(ahead, (entry) => bounds(entry)[0]);
  }

  function headline(program, today) {
    if (program.rolling) return { text: "You can apply any time", tone: "good" };
    const entry = nextDate(program, today);
    if (entry) return { text: sentence(entry, today), tone: countdown(entry, today).tone };
    return { text: "No dates ahead yet", tone: "" };
  }

  function section(program, today) {
    if (program.kind === "funding") return "funding";
    const dates = actionable(program);
    if (program.rolling || dates.some((entry) => dateState(entry, today) === "open")) return "open";
    // Programs that only publish milestones (like the day applications open) go by their next one.
    const pool = dates.length ? dates : program.dates;
    const starts = pool.filter((entry) => dateState(entry, today) === "before").map((entry) => bounds(entry)[0]);
    if (!starts.length) return "closed";
    return Math.min(...starts) - today <= SOON_DAYS ? "soon" : "later";
  }

  // Soonest deadline (or opening) first; programs with nothing ahead, like rolling ones, last.
  function sortKey(program, today) {
    const entry = nextDate(program, today);
    const name = program.name.toLowerCase();
    if (!entry) return [1, Infinity, name];
    return [0, dateState(entry, today) === "open" ? openUntil(entry) : bounds(entry)[0], name];
  }

  function compareKeys(left, right) {
    for (let i = 0; i < left.length; i += 1) {
      if (left[i] < right[i]) return -1;
      if (left[i] > right[i]) return 1;
    }
    return 0;
  }

  function bucket(programs, today) {
    const sections = Object.fromEntries(SECTIONS.map((key) => [key, []]));
    for (const program of programs) sections[section(program, today)].push(program);
    for (const key of SECTIONS) sections[key].sort((a, b) => compareKeys(sortKey(a, today), sortKey(b, today)));
    return sections;
  }

  function laterHeading(programs, today) {
    const years = new Set();
    for (const program of programs) {
      const entry = nextDate(program, today);
      if (entry) years.add(new Date(bounds(entry)[0] * DAY_MS).getUTCFullYear());
    }
    return years.size === 1 ? `Later in ${[...years][0]}` : "Later";
  }

  const isStale = (program, today) => today - dayNumber(program.checked) > STALE_DAYS;

  // ---- The answer at the top of /programs/, and what to do now --------------------------------

  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December"];
  // The programs people ask about most, in the order the answer names them (ANSWER_PROGRAMS in radar.py).
  const ANSWER_PROGRAMS = ["gsoc", "outreachy", "lfx-mentorship"];

  const title = (program) => [program.name, program.edition].filter(Boolean).join(" ");

  function humanDay(number, year = true) {
    const date = new Date(number * DAY_MS);
    return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]}${year ? ` ${date.getUTCFullYear()}` : ""}`;
  }

  // "18 Feb 2027", "15 to 30 Mar 2027", "19 Jan to 3 Feb 2027" or across a new year.
  function dateRange(entry) {
    const [start, end] = bounds(entry);
    if (start === end) return humanDay(start);
    const [first, last] = [new Date(start * DAY_MS), new Date(end * DAY_MS)];
    if (first.getUTCFullYear() !== last.getUTCFullYear()) return `${humanDay(start)} to ${humanDay(end)}`;
    if (first.getUTCMonth() === last.getUTCMonth()) return `${first.getUTCDate()} to ${humanDay(end)}`;
    return `${humanDay(start, false)} to ${humanDay(end)}`;
  }

  // "Contributor applications" mid-sentence. Acronyms, names and months keep their capital.
  function lowerFirst(label) {
    const word = label.split(" ", 1)[0];
    const rest = word.slice(1);
    const plain = /^\p{Lu}/u.test(word) && rest === rest.toLowerCase() && rest !== rest.toUpperCase();
    return plain && !MONTH_NAMES.includes(word) ? label.charAt(0).toLowerCase() + label.slice(1) : label;
  }

  // programs_answer() in radar.py, for the visitor's date: a page built before midnight must not call
  // yesterday's deadline the next one. Empty when nothing is ahead.
  function answer(programs, today) {
    const parts = [];
    for (const id of ANSWER_PROGRAMS) {
      const program = programs.find((item) => item.id === id);
      const ahead = (program?.dates || []).filter((entry) => entry.type === "apply" && bounds(entry)[1] >= today);
      if (!ahead.length) continue;
      const entry = ahead.reduce((best, item) => (item.start < best.start ? item : best));
      const expected = entry.status === "expected" ? " (expected from last year, not announced yet)" : "";
      parts.push(`${title(program)} ${lowerFirst(entry.label)}: ${dateRange(entry)}${expected}.`);
    }
    const closing = [];
    for (const program of programs) {
      if (ANSWER_PROGRAMS.includes(program.id)) continue;
      for (const entry of program.dates) {
        const day = bounds(entry)[1];
        if (entry.type === "apply" && entry.status === "confirmed" && day >= today) closing.push({ day, name: title(program), entry });
      }
    }
    closing.sort((a, b) => a.day - b.day || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    if (closing.length) {
      const { day, name, entry } = closing[0];
      parts.push(`Next deadline of the other programs: ${name}, ${lowerFirst(entry.label)}, ${humanDay(day)}.`);
    }
    if (!parts.length) return "";
    const paid = programs.filter((program) => program.paid).length;
    return `${parts.join(" ")} ${programs.length} programs in all, ${paid} of them paid.`;
  }

  // The preparation step for today among {start, end} pairs (program_step in radar.py), or null.
  const currentStep = (steps, today) =>
    steps.find((step) => dayNumber(step.start) <= today && today <= dayNumber(step.end)) || null;

  // ---- Filters, kept in the URL so a filtered view can be shared ----------------------------

  function readFilters(search) {
    const params = new URLSearchParams(search);
    const filters = { region: (params.get("region") || "").toLowerCase() };
    for (const key of TOGGLES) filters[key] = params.get(key) === "1";
    return filters;
  }

  function filtersQuery(filters) {
    const params = new URLSearchParams();
    for (const key of TOGGLES) if (filters[key]) params.set(key, "1");
    if (filters.region) params.set("region", filters.region);
    const query = params.toString();
    return query ? `?${query}` : "";
  }

  const isFiltered = (filters) => Boolean(filters.region) || TOGGLES.some((key) => filters[key]);

  // Someone in Germany can also apply to programs for all of Europe.
  const REGION_PARENTS = { germany: ["europe"] };

  // A region shows worldwide programs plus the ones for that place; "elsewhere" shows only worldwide ones.
  function matches(program, filters) {
    if (filters.paid && !program.paid) return false;
    // A program open to everyone is open to students too.
    if (filters.students && !program.open_to.includes("students") && !program.open_to.includes("everyone")) return false;
    for (const key of ["everyone", "underrepresented"]) {
      if (filters[key] && !program.open_to.includes(key)) return false;
    }
    if (filters.region) {
      const excluded = (program.not_open_in || []).map((place) => place.toLowerCase());
      if (excluded.includes(filters.region)) return false;
      const region = program.region.toLowerCase();
      const places = [filters.region, ...(REGION_PARENTS[filters.region] || [])];
      if (region !== "global" && !places.includes(region)) return false;
    }
    return true;
  }

  // What the screen reader hears after a filter change, in the always-present live region.
  function filterStatus(shown, total, filtered) {
    if (!filtered) return `Showing all ${total} programs.`;
    return shown ? `Showing ${shown} of ${total} programs.` : "No program matches these filters.";
  }

  // ---- Home page banner ------------------------------------------------------------------------

  // The banner program: an open window closing soonest, else one opening within BANNER_DAYS.
  // Only programs marked banner: true, never funding, and only confirmed dates: the banner has no
  // room to say "expected". null when nothing fits (no banner then).
  function pickSeason(programs, today) {
    let best = null;
    for (const program of programs) {
      if (!program || !program.banner || program.kind === "funding" || !Array.isArray(program.dates)) continue;
      for (const entry of actionable(program)) {
        if (entry.status !== "confirmed") continue;
        const state = dateState(entry, today);
        // An open "opens" date has no closing day to count down to.
        if (entry.type === "opens" && state === "open") continue;
        const [start, end] = bounds(entry);
        let rank;
        let key;
        if (state === "open" && (entry.end || end - today <= BANNER_DAYS)) [rank, key] = [0, end];
        else if (state === "before" && start - today <= BANNER_DAYS) [rank, key] = [1, start];
        else continue;
        if (!best || rank < best.rank || (rank === best.rank && key < best.key)) {
          best = { rank, key, program, entry, state, days: state === "open" ? end - today : start - today };
        }
      }
    }
    return best && { program: best.program, entry: best.entry, state: best.state, days: best.days };
  }

  // Message key and values for a pickSeason() result, translated by the caller with RadarI18n.t.
  // {name} is left for the caller to fill with a link to the program's card. It is the full name:
  // "Season of KDE 2027" tells a newcomer more than "SoK 2027".
  function seasonMessage(pick, locale) {
    const program = pick.program;
    const relative = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
    let key;
    let values;
    if (pick.entry.type === "event" && pick.state === "open") {
      const end = new Date(bounds(pick.entry)[1] * DAY_MS);
      key = "season.until";
      values = { date: new Intl.DateTimeFormat(locale, { month: "long", day: "numeric", timeZone: "UTC" }).format(end) };
    } else {
      key = pick.entry.type === "event" ? "season.starts" : pick.state === "open" ? "season.closes" : "season.opens";
      // Mid-sentence, so "Ngày mai" (vi) reads "ngày mai"; scripts without case are unchanged.
      const when = relative.format(pick.days, "day");
      values = { when: when.charAt(0).toLocaleLowerCase(locale) + when.slice(1) };
    }
    const prepare = PREPARE_KEYS[program.radar_link] ? { href: program.radar_link, key: PREPARE_KEYS[program.radar_link] } : null;
    return { key, values, name: title(program), href: `programs/#${program.id}`, prepare };
  }

  // ---- /programs/: redo sections, countdowns and filters for today --------------------------

  function setTone(element, base, tone) {
    element.className = tone ? `${base} ${tone}` : base;
  }

  function updateCard(card, program, today) {
    const top = card.querySelector(".program-next li");
    if (top) {
      const { text, tone } = headline(program, today);
      top.textContent = text;
      top.className = tone || "neutral";
    }
    const steps = [...card.querySelectorAll(".program-now[data-step-start]")]
      .map((element) => ({ element, start: element.dataset.stepStart, end: element.dataset.stepEnd }));
    const step = currentStep(steps, today);
    for (const item of steps) item.element.hidden = item !== step;
    const next = nextDate(program, today);
    for (const row of card.querySelectorAll(".program-date[data-label]")) {
      const entry = program.dates.find((date) => date.label === row.dataset.label);
      if (!entry) continue;
      const { text, tone } = countdown(entry, today);
      const cell = row.querySelector(".date-countdown");
      if (cell) {
        cell.textContent = text;
        // Only the date to act on next gets a dot or a diamond, as in radar.py.
        setTone(cell, "date-countdown", entry === next ? tone : "");
      }
      row.classList.toggle("is-past", isPast(entry, today));
    }
    const stale = card.querySelector(".program-stale");
    if (stale) stale.hidden = !isStale(program, today);
  }

  function initPage() {
    const dataElement = document.getElementById("programs-data");
    if (!dataElement) return;
    let programs;
    try {
      programs = JSON.parse(dataElement.textContent);
    } catch (error) {
      return; // the page as built still reads fine
    }
    const today = todayNumber();
    const lead = document.getElementById("answer");
    if (lead) {
      lead.textContent = answer(programs, today);
      lead.hidden = !lead.textContent;
    }
    const cards = new Map([...document.querySelectorAll("li.program[id]")].map((card) => [card.id, card]));
    const sectionElements = new Map([...document.querySelectorAll("[data-section]")].map((el) => [el.dataset.section, el]));
    const sections = bucket(programs, today);
    for (const key of SECTIONS) {
      const element = sectionElements.get(key);
      if (!element) continue;
      const list = element.querySelector(".program-list");
      for (const program of sections[key]) {
        const card = cards.get(program.id);
        if (!card) continue;
        updateCard(card, program, today);
        list.append(card);
      }
    }
    const laterTitle = sectionElements.get("later")?.querySelector("h2")?.firstChild;
    if (laterTitle && laterTitle.nodeType === 3) laterTitle.data = `${laterHeading(sections.later, today)} `;

    const form = document.getElementById("programs-filters");
    const count = document.getElementById("programs-count");
    const countText = document.getElementById("programs-count-text");
    const empty = document.getElementById("programs-empty");
    const status = document.getElementById("programs-status");
    if (!form) return;
    const byId = new Map(programs.map((program) => [program.id, program]));

    function apply(filters, announce = true) {
      let shown = 0;
      for (const [id, card] of cards) {
        const program = byId.get(id);
        const visible = !program || matches(program, filters);
        card.hidden = !visible;
        if (visible) shown += 1;
      }
      for (const element of sectionElements.values()) {
        element.hidden = ![...element.querySelectorAll("li.program")].some((card) => !card.hidden);
      }
      const filtered = isFiltered(filters);
      // With no matches the empty message has its own Clear filters button, so the count line steps aside.
      count.hidden = !filtered || shown === 0;
      countText.textContent = `Showing ${shown} of ${cards.size} programs.`;
      empty.hidden = shown > 0;
      if (announce && status) status.textContent = filterStatus(shown, cards.size, filtered);
    }

    function fromForm() {
      const filters = { region: form.elements.region.value };
      for (const key of TOGGLES) filters[key] = form.elements[key].checked;
      return filters;
    }

    function toForm(filters) {
      for (const key of TOGGLES) form.elements[key].checked = filters[key];
      const region = form.elements.region;
      region.value = [...region.options].some((option) => option.value === filters.region) ? filters.region : "";
    }

    function update() {
      const filters = fromForm();
      history.replaceState(null, "", `${location.pathname}${filtersQuery(filters)}${location.hash}`);
      apply(filters);
    }

    function clear() {
      toForm(readFilters(""));
      update();
      form.querySelector("input")?.focus();
    }

    toForm(readFilters(location.search));
    apply(fromForm(), false);
    form.hidden = false;
    form.addEventListener("change", update);
    document.getElementById("programs-clear")?.addEventListener("click", clear);
    document.getElementById("programs-empty-clear")?.addEventListener("click", clear);
  }

  const api = {
    dayNumber, todayNumber, dateState, inDays, countdown, sentence, isPast, nextDate, headline, section, sortKey,
    bucket, laterHeading, isStale, dateRange, lowerFirst, answer, currentStep, readFilters, filtersQuery, isFiltered, matches, filterStatus, pickSeason,
    seasonMessage, title,
  };
  if (typeof window !== "undefined") window.RadarPrograms = api;
  if (typeof document !== "undefined" && document.getElementById) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initPage);
    else initPage();
  }
})();
