// /first-pr/ checklist: a tick box per step, saved in localStorage so the page
// remembers how far you got when you come back between steps.
(() => {
  const KEY = "radar-first-pr-done";
  const t = window.RadarI18n?.t ?? ((key, values = {}) => key.replace(/\{(\w+)\}/g, (_, n) => values[n]));
  const steps = [...document.querySelectorAll(".first-pr-steps > li[id]")];
  const progress = document.getElementById("first-pr-progress");
  const count = document.getElementById("first-pr-count");
  const reset = document.getElementById("first-pr-reset");
  const finished = document.querySelector(".first-pr-done");
  if (!steps.length || !progress) return;

  function load() {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) || "[]");
      return new Set(Array.isArray(saved) ? saved : []);
    } catch (error) {
      return new Set();
    }
  }
  function save(done) {
    try { localStorage.setItem(KEY, JSON.stringify([...done])); } catch (error) { /* storage unavailable */ }
  }

  const done = load();
  const links = [];
  const boxes = steps.map((step) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "step-check";
    box.checked = done.has(step.id);
    // The label adds no text (the box keeps its aria-label): it only gives the box a tap target of 24px or more.
    const tick = document.createElement("label");
    tick.className = "step-tick";
    tick.append(box);
    (step.querySelector("strong") ?? step).prepend(tick);
    const link = document.createElement("a");
    link.className = "step-link";
    link.href = `#${step.id}`;
    // A link icon drawn by CSS (.step-link), not a "#" character, so copied step text stays clean.
    step.append(link);
    links.push(link);
    box.addEventListener("change", () => {
      if (box.checked) done.add(step.id); else done.delete(step.id);
      save(done);
      render();
    });
    return box;
  });

  function render() {
    const n = steps.filter((step) => done.has(step.id)).length;
    steps.forEach((step, i) => {
      const title = step.querySelector("strong")?.textContent ?? step.id;
      boxes[i].setAttribute("aria-label", `${t("firstPr.stepDone")}: ${title}`);
      links[i].setAttribute("aria-label", `${t("firstPr.stepLink")}: ${title}`);
      step.classList.toggle("done", done.has(step.id));
      boxes[i].checked = done.has(step.id);
    });
    reset.textContent = t("firstPr.reset");
    count.textContent = t("firstPr.progress", { done: n, total: steps.length, n });
    reset.hidden = n === 0;
    finished?.classList.toggle("all-done", n === steps.length);
  }

  reset.addEventListener("click", () => {
    done.clear();
    save(done);
    render();
    boxes[0].focus(); // the button just hid itself, and the first step is where you start over
  });
  render();

  // When the reader's language comes in after this script, i18n.js writes the steps again, and the boxes
  // and links go out with the old text. Put the same ones back, so a tick and its listener stay.
  document.addEventListener?.("radar:i18n-ready", () => {
    steps.forEach((step, i) => {
      if (step.contains(links[i])) return;
      (step.querySelector("strong") ?? step).prepend(boxes[i].closest("label") ?? boxes[i]);
      step.append(links[i]);
    });
    render();
  });
})();

// My first PRs: the issues you track with Track this, how far each one got and what to do next.
// The GitHub checks and the status rules live in tracker.js. Everything stays in localStorage;
// the only requests go to api.github.com.
(() => {
  const panel = document.getElementById("my-prs");
  const tracker = window.RadarTracker;
  const storage = (() => {
    try {
      const local = window.localStorage;
      local.getItem("radar-tracked-issues");
      return local;
    } catch (error) {
      return null;
    }
  })();
  // Blocked storage means nothing to remember: the panel stays hidden and the checklist still works.
  if (!panel || !tracker || !storage) {
    if (panel) panel.hidden = true;
    return;
  }

  // Like pageT in i18n.js: a locale without this page's strings shows the page in English, so the
  // tracker strings (translated for the cards on the home page) can't mix in another language here.
  const i18n = window.RadarI18n;
  const locale = i18n?.locale ?? "en";
  const spokenHere = () => (i18n && Object.hasOwn(i18n.messages[locale] ?? {}, "firstPr.title") ? locale : "en");
  let pageLocale = spokenHere();
  function t(key, values = {}) {
    if (i18n && pageLocale === locale) return i18n.t(key, values);
    return String(i18n?.messages.en[key] ?? key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  }
  const text = {
    title: () => t("firstPr.mineTitle"),
    empty: () => t("tracker.empty"),
    find: () => t("firstPr.mineFind"),
    checkNow: () => t("firstPr.checkNow"),
    checking: () => t("firstPr.checking"),
    checked: (ago) => t("firstPr.checked", { ago }),
    checkedJustNow: () => t("firstPr.checkedJustNow"),
    notChecked: () => t("firstPr.notChecked"),
    limited: (time) => t("firstPr.rateLimited", { time }),
    failed: () => t("firstPr.checkFailed"),
    missing: () => t("firstPr.missing"),
    stepsLabel: () => t("firstPr.stepsLabel"),
    // The same words as the status on the home page cards, plus Tracked and Closed without merge.
    steps: {
      tracked: () => t("firstPr.stepTracked"),
      claimed: () => t("tracker.status.claimed"),
      forked: () => t("tracker.status.forked"),
      pr: () => t("tracker.status.pr"),
      merged: () => t("tracker.status.merged"),
      closed: () => t("firstPr.stepClosed"),
      done: () => t("tracker.status.done"),
    },
    next: {
      comment: () => t("firstPr.nextComment"),
      fork: () => t("firstPr.nextFork"),
      compare: () => t("firstPr.nextCompare"),
      review: () => t("firstPr.nextReview"),
      reviewLinked: () => t("firstPr.nextReviewLinked"),
      closed: () => t("firstPr.nextClosed"),
    },
    another: () => t("firstPr.findAnother"),
    trackedOn: (date) => t("firstPr.trackedOn", { date }),
    prLink: (number) => t("firstPr.prLink", { number }),
    prOpened: (date) => t("firstPr.prOpened", { date }),
    prMerged: (date) => t("firstPr.prMerged", { date }),
    prClosed: (date) => t("firstPr.prClosed", { date }),
    prBy: (author) => t("firstPr.prBy", { author }),
    other: () => t("firstPr.otherMerged"),
    mergedMine: (repo) => t("firstPr.mergedMine", { repo }),
    mergedOther: () => t("firstPr.mergedOther"),
    mergedNext: () => t("firstPr.mergedNext"),
    share: () => t("firstPr.share"),
    copied: () => t("firstPr.copied"),
    markDone: () => t("firstPr.markDone"),
    doneByYou: () => t("firstPr.doneByYou"),
    remove: () => t("firstPr.remove"),
    removed: () => t("firstPr.removed"),
    restored: () => t("firstPr.restored"),
    undo: () => t("firstPr.undo"),
    addPr: () => t("firstPr.addPr"),
    prNotFound: () => t("firstPr.prNotFound"),
    prChange: () => t("firstPr.prChange"),
    prClear: () => t("firstPr.prClear"),
    issueFailed: () => t("firstPr.issueFailed"),
    prUrlLabel: () => t("firstPr.prUrlLabel"),
    prUrlInvalid: () => t("firstPr.prUrlInvalid"),
    save: () => t("firstPr.save"),
    cancel: () => t("firstPr.cancel"),
    userLabel: () => t("firstPr.userLabel"),
    userHelp: () => t("firstPr.userHelp"),
    userInvalid: () => t("firstPr.userInvalid"),
    userSet: () => t("firstPr.userSet"),
    userChange: () => t("firstPr.userChange"),
    importHelp: () => t("firstPr.importHelp"),
    importButton: () => t("firstPr.importButton"),
    importNone: (login) => t("firstPr.importNone", { login }),
    importDone: () => t("firstPr.importDone"),
    importFailed: () => t("firstPr.importFailed"),
    starMerged: () => t("starNudge.merged"),
    starNever: () => t("starNudge.never"),
    starDismiss: () => t("starNudge.dismiss"),
  };

  const USER_KEY = "radar-github-user";
  const LIMIT_KEY = "radar-github-limit";
  const HEIGHT_KEY = "radar-my-prs-height";
  const REFRESH_MS = 5 * 60 * 1000;
  let dayFormat, dayYearFormat, timeFormat, relative;
  function setFormats() {
    dayFormat = new Intl.DateTimeFormat(pageLocale, { day: "numeric", month: "short" });
    dayYearFormat = new Intl.DateTimeFormat(pageLocale, { day: "numeric", month: "short", year: "numeric" });
    timeFormat = new Intl.DateTimeFormat(pageLocale, { hour: "numeric", minute: "2-digit" });
    relative = new Intl.RelativeTimeFormat(pageLocale, { numeric: "auto" });
  }
  setFormats();

  const read = (key) => {
    try { return storage.getItem(key) || ""; } catch (error) { return ""; }
  };
  const write = (key, value) => {
    try {
      if (value) storage.setItem(key, String(value));
      else storage.removeItem(key);
    } catch (error) { /* storage full or blocked */ }
  };

  let state = tracker.load(storage);
  let checks = tracker.loadChecks(storage);
  let login = tracker.parseLogin(read(USER_KEY));
  let limit = Number(read(LIMIT_KEY)) > Date.now() ? Number(read(LIMIT_KEY)) : 0;
  let problem = null;
  let checking = false;
  let editingUser = false;
  let userDraft = null;
  let pasting = null;
  let pasteDraft = "";
  let pasteError = false;
  // Finding your pull requests by username (refill): in flight, the last outcome, a bad draft.
  let importing = false;
  let importNote = null;
  let refillDraft = null;
  // What Remove took out last, kept until the page closes, so a slip can be undone.
  let removed = null;
  // The one-time star line, shown above the list once a tracked issue turns merged (see noticeMerge).
  let starLine = false;

  const body = document.createElement("div");
  const live = el("p", "visually-hidden");
  live.setAttribute("aria-live", "polite");
  panel.replaceChildren(body, live);

  function el(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined) node.textContent = content;
    return node;
  }
  function link(href, label, className) {
    const anchor = el("a", className, label);
    anchor.href = href;
    return anchor;
  }
  function external(href, label, className) {
    const anchor = link(href, label, className);
    anchor.target = "_blank";
    anchor.rel = "noopener";
    return anchor;
  }
  function button(label, className = "link-button") {
    const node = el("button", className, label);
    node.type = "button";
    return node;
  }
  // A translated line with a node (link, name) where the translation put {name}.
  function fill(template, name, node) {
    const [before, after = ""] = template.split(`{${name}}`);
    const fragment = document.createDocumentFragment();
    fragment.append(before, node, after);
    return fragment;
  }
  function announce(message) {
    live.textContent = "";
    setTimeout(() => { live.textContent = message; }, 50);
  }
  function day(value) {
    const local = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    const date = local ? new Date(Number(local[1]), Number(local[2]) - 1, Number(local[3])) : new Date(value || NaN);
    if (Number.isNaN(date.getTime())) return "";
    return (date.getFullYear() === new Date().getFullYear() ? dayFormat : dayYearFormat).format(date);
  }
  function ago(at) {
    const minutes = Math.round((Date.now() - at) / 60000);
    if (minutes < 60) return relative.format(-minutes, "minute");
    if (minutes < 60 * 24) return relative.format(-Math.round(minutes / 60), "hour");
    return relative.format(-Math.round(minutes / (60 * 24)), "day");
  }

  // Rows show the issue whose status changed last first, so a fresh merge sits at the top.
  function visibleUrls() {
    const urls = Object.keys(state).filter((url) => tracker.parseIssueUrl(url));
    return urls
      .map((url, index) => ({ url, index }))
      .sort((a, b) => String(state[b.url].updated || "").localeCompare(String(state[a.url].updated || "")) || b.index - a.index)
      .map((item) => item.url);
  }
  // Another tab (the home page, /for-you/, a second /first-pr/) may have written since this one
  // last read, so every write starts from what is stored now and changes only its own issue.
  function change(edit) {
    const before = state;
    state = tracker.update(storage, edit, state);
    noticeMerge(before, state);
    changeChecks((fresh) => fresh);
  }
  // The first time any tracked issue moves to merged in this browser, one quiet star line. The merge
  // moment has its own key (site.js), shared with the merge card: the line never shows again, here or
  // there, and the note on /issues/ can't use it up.
  function noticeMerge(before, after) {
    if (!starLine && tracker.newlyMerged?.(before, after) && window.RadarChrome?.claimStarNudge?.(storage, "merged")) starLine = true;
  }
  function starNote() {
    const box = el("p", "star-nudge my-prs-star");
    const lead = el("span");
    lead.innerHTML = text.starMerged(); // our own message, with the link to the repository
    const dismiss = keyed(button(text.starDismiss()), "star-dismiss");
    dismiss.addEventListener("click", () => {
      starLine = false;
      render("heading");
    });
    box.append(lead, " ", el("span", "", text.starNever()), " ", dismiss);
    return box;
  }
  function changeChecks(edit) {
    checks = tracker.updateChecks(storage, (fresh) => {
      const next = edit(fresh);
      for (const url of Object.keys(next)) if (!state[url]) delete next[url];
      return next;
    }, checks);
  }
  // Your own open or merged pull requests move the stored status forward, so the cards agree.
  function resync() {
    const today = tracker.today();
    change((fresh) => {
      let next = fresh;
      for (const url of Object.keys(next)) next = tracker.sync(next, url, tracker.derive(next[url], checks[url], login), today);
      return next;
    });
  }

  function syncLine(active) {
    const line = el("p", "my-prs-sync");
    const times = active.map((url) => checks[url]?.at).filter(Number.isFinite);
    const oldest = times.length ? Math.min(...times) : null;
    let status = oldest === null ? text.notChecked() : Date.now() - oldest < 60 * 1000 ? text.checkedJustNow() : text.checked(ago(oldest));
    if (checking) status = text.checking();
    line.append(el("span", "", status));
    const check = button(text.checkNow());
    check.dataset.focus = "check";
    // While GitHub's limit is used up, the note under the heading says when checks resume.
    const waiting = () => checking || limit > Date.now();
    if (waiting()) check.setAttribute("aria-disabled", "true");
    check.addEventListener("click", () => {
      if (!waiting()) run(true, null, "check");
    });
    line.append(check);
    return line;
  }

  function note(message, warn) {
    return el("p", warn ? "my-prs-note warn" : "my-prs-note", message);
  }
  function problemNote() {
    if (checking) return null;
    if (limit > Date.now()) return note(text.limited(timeFormat.format(limit)), true);
    if (problem) return note(text.failed(), true);
    return null;
  }

  function keyed(node, key) {
    node.dataset.focus = key;
    return node;
  }

  function stepList(now, entry) {
    const list = el("ol", "my-pr-steps");
    list.setAttribute("aria-label", text.stepsLabel());
    const last = tracker.STEPS.length - 1;
    const reached = now.step === "done" ? now.base : now.step;
    const at = reached === "closed" ? last : tracker.STEPS.indexOf(reached);
    tracker.STEPS.forEach((name, index) => {
      let label = name === "engaged" ? text.steps[entry.status === "forked" ? "forked" : "claimed"]() : text.steps[name]();
      let mark = index < at ? "done" : index > at ? "todo" : "now";
      if (index === last && reached === "closed") label = text.steps.closed();
      // Done by your own say-so takes the last place; steps you skipped stay open.
      if (now.step === "done") {
        mark = index === last ? "now" : index <= at ? "done" : "todo";
        if (index === last) label = text.steps.done();
      }
      const item = el("li", mark, label);
      if (mark === "now") item.setAttribute("aria-current", "step");
      list.append(item);
    });
    return list;
  }

  function prLine(url, pr, mine) {
    const line = el("p", "my-pr-pr");
    line.append(keyed(external(pr.url, text.prLink(pr.number)), `pr:${url}`));
    const date = day(pr.state === "open" ? pr.created : pr.at);
    const when = pr.state === "merged" ? text.prMerged(date) : pr.state === "open" ? text.prOpened(date) : text.prClosed(date);
    if (date) line.append(el("span", "", when));
    if (!mine && pr.author) line.append(el("span", "", text.prBy(pr.author)));
    return line;
  }

  function mergedBlock(url, repo, now) {
    const box = el("div", "my-pr-merged");
    box.append(el("p", "my-pr-congrats", now.mine ? text.mergedMine(repo) : text.mergedOther()));
    const next = el("p");
    next.append(keyed(link(tracker.forYouUrl(login), text.mergedNext(), "strong-link"), `next:${url}`));
    box.append(next);
    if (now.mine && now.pr) {
      const share = el("p", "my-pr-share");
      const copy = keyed(button(text.share()), `share:${url}`);
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(now.pr.url);
        } catch (error) {
          share.replaceChildren(keyed(external(now.pr.url, now.pr.url), `share:${url}`));
          return;
        }
        copy.textContent = text.copied();
        announce(text.copied());
        setTimeout(() => { copy.textContent = text.share(); }, 2000);
      });
      share.append(copy);
      box.append(share);
    }
    return box;
  }

  // Finished by hand (here or on a card) with no merge found: said plainly, without congratulations.
  function doneLine(url) {
    const line = el("p", "my-pr-done");
    line.append(text.doneByYou(), " ", keyed(link(tracker.forYouUrl(login), text.another()), `another:${url}`));
    return line;
  }

  function anotherLine(url) {
    const line = el("p", "my-pr-another");
    line.append(keyed(link(tracker.forYouUrl(login), text.another()), `another:${url}`));
    return line;
  }

  function nextLine(url, next, now) {
    const line = el("p", "my-pr-next");
    // Without your username Radar can't tell whose pull request it found, so it isn't called yours.
    const label = next.kind === "review" && !now.mine ? text.next.reviewLinked() : text.next[next.kind]();
    line.append(keyed(external(next.href, label), `next:${url}`));
    if (next.kind === "closed") line.append(keyed(link(tracker.forYouUrl(login), text.another()), `another:${url}`));
    return line;
  }

  // A pasted link GitHub can't find: the link is the problem, not the issue. Change it or drop it.
  function badLinkLine(url, badPr) {
    const line = el("p", "my-pr-bad-link");
    const changeLink = keyed(button(text.prChange()), `change-link:${url}`);
    changeLink.addEventListener("click", () => {
      pasting = url;
      pasteDraft = badPr;
      pasteError = false;
      render(`paste:${url}`);
    });
    const clearLink = keyed(button(text.prClear()), `clear-link:${url}`);
    clearLink.addEventListener("click", () => {
      change((fresh) => {
        if (!fresh[url]) return fresh;
        const { pr, ...rest } = fresh[url];
        return { ...fresh, [url]: rest };
      });
      changeChecks((fresh) => {
        const next = { ...fresh };
        delete next[url];
        return next;
      });
      render(`title:${url}`);
    });
    line.append(text.prNotFound(), " ", changeLink, " ", clearLink);
    return line;
  }

  function prForm(url) {
    const form = el("form", "my-prs-form");
    form.noValidate = true;
    const id = `my-pr-url-${visibleUrls().indexOf(url)}`;
    const label = el("label", "", text.prUrlLabel());
    label.htmlFor = id;
    const row = el("div", "my-prs-row");
    const input = el("input");
    Object.assign(input, { id, type: "url", value: pasteDraft, autocomplete: "off", spellcheck: false });
    input.placeholder = "https://github.com/owner/repo/pull/123";
    keyed(input, `paste:${url}`);
    const save = keyed(el("button", "", text.save()), `paste-save:${url}`);
    save.type = "submit";
    const cancel = keyed(button(text.cancel()), `paste-cancel:${url}`);
    row.append(input, save, cancel);
    form.append(label, row);
    if (pasteError) {
      const error = el("p", "my-prs-error", text.prUrlInvalid());
      error.id = `${id}-error`;
      input.setAttribute("aria-invalid", "true");
      input.setAttribute("aria-describedby", error.id);
      form.append(error);
    }
    input.addEventListener("input", () => { pasteDraft = input.value; });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Escape") cancel.click();
    });
    cancel.addEventListener("click", () => {
      pasting = null;
      render(`title:${url}`);
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const pr = tracker.parsePrUrl(input.value);
      if (!pr) {
        pasteError = true;
        pasteDraft = input.value;
        render(`paste:${url}`);
        return;
      }
      const today = tracker.today();
      change((fresh) => {
        if (!fresh[url]) return fresh;
        const next = tracker.STATUSES.indexOf(fresh[url].status) < tracker.STATUSES.indexOf("pr")
          ? tracker.setStatus(fresh, url, "pr", today)
          : { ...fresh };
        return { ...next, [url]: { ...next[url], pr: pr.url } };
      });
      if (!state[url]) return;
      changeChecks((fresh) => {
        const next = { ...fresh };
        delete next[url];
        return next;
      });
      pasting = null;
      run(true, url, `next:${url}`);
    });
    return form;
  }

  function actions(url, title, now, missing) {
    const bar = el("p", "my-pr-actions");
    // Each button's name starts with its visible label (WCAG 2.5.3) and says which issue it is for.
    const named = (label, key) => {
      const node = keyed(button(label), key);
      node.setAttribute("aria-label", `${label}: ${title}`);
      return node;
    };
    const open = !missing && now.step !== "merged" && now.step !== "done";
    if (open && (!now.pr || now.step === "closed") && !now.badPr && pasting !== url) {
      const add = named(text.addPr(), `add:${url}`);
      add.addEventListener("click", () => {
        pasting = url;
        pasteDraft = "";
        pasteError = false;
        render(`paste:${url}`);
      });
      bar.append(add);
    }
    if (open) {
      const done = named(text.markDone(), `done:${url}`);
      done.addEventListener("click", () => {
        change((fresh) => tracker.markDone(fresh, url, tracker.today()));
        render(`another:${url}`);
      });
      bar.append(done);
    }
    const remove = named(text.remove(), `remove:${url}`);
    remove.addEventListener("click", () => {
      const stored = Object.keys(state);
      removed = { url, title, entry: state[url], check: checks[url], at: visibleUrls().indexOf(url), later: stored.slice(stored.indexOf(url) + 1) };
      change((fresh) => tracker.untrack(fresh, url));
      if (pasting === url) pasting = null;
      render("undo");
      announce(text.removed().replace("{title}", () => title));
    });
    bar.append(remove);
    return bar;
  }

  // One line where the removed row was.
  function removedLine(tag) {
    const line = el(tag, "my-pr-removed");
    const undo = keyed(button(text.undo()), "undo");
    undo.setAttribute("aria-label", `${text.undo()}: ${removed.title}`);
    undo.addEventListener("click", () => {
      const { url, title, entry, check, later } = removed;
      removed = null;
      change((fresh) => {
        if (fresh[url]) return fresh;
        // Rows of the same day are listed in their stored order, so it goes back in front of the ones after it.
        const entries = Object.entries(fresh);
        const next = entries.findIndex(([other]) => later.includes(other));
        entries.splice(next < 0 ? entries.length : next, 0, [url, entry]);
        return Object.fromEntries(entries);
      });
      if (check) changeChecks((fresh) => (fresh[url] ? fresh : { ...fresh, [url]: check }));
      render(`title:${url}`);
      announce(text.restored().replace("{title}", () => title));
    });
    line.append(fill(text.removed(), "title", el("span", "", removed.title)), " ", undo);
    return line;
  }

  function row(url) {
    const entry = state[url];
    const check = checks[url];
    const now = tracker.derive(entry, check, login);
    const issue = tracker.parseIssueUrl(url);
    const title = entry.title || `${issue.repo}#${issue.number}`;
    const missing = Boolean(check?.missing);
    const item = el("li", "my-pr");
    item.dataset.step = now.step;
    item.dataset.url = url;

    const meta = el("p", "my-pr-meta");
    meta.append(el("span", "my-pr-repo", issue.repo));
    const since = day(entry.since || entry.updated);
    if (since) meta.append(el("span", "", text.trackedOn(since)));
    const heading = el("h3", "my-pr-heading");
    // A deleted or hidden issue keeps its title, but not a link that leads to a 404.
    heading.append(missing ? keyed(el("span", "my-pr-title", title), `title:${url}`) : keyed(external(url, title, "my-pr-title"), `title:${url}`));
    item.append(meta, heading, stepList(now, entry));

    if (now.pr) item.append(prLine(url, now.pr, now.mine));
    if (now.badPr) item.append(badLinkLine(url, now.badPr));
    if (now.other) {
      const other = el("p", "my-pr-other");
      other.append(fill(text.other(), "pr", keyed(external(now.other.url, text.prLink(now.other.number)), `other:${url}`)));
      item.append(other);
    }
    const failing = Number.isFinite(check?.failedAt) && !(check.at > check.failedAt);
    if (missing) item.append(note(text.missing(), true), anotherLine(url));
    else {
      if (failing) item.append(note(text.issueFailed(), true));
      if (now.step === "merged") item.append(mergedBlock(url, issue.repo, now));
      else if (now.step === "done") item.append(doneLine(url));
      // With a link GitHub can't find, fixing the link is the next step; there's no PR to watch yet.
      else if (!now.badPr) item.append(nextLine(url, tracker.nextStep(url, entry, now), now));
    }
    if (pasting === url && !missing) item.append(prForm(url));
    item.append(actions(url, title, now, missing));
    return item;
  }

  function userBlock() {
    if (login && !editingUser) {
      const block = el("div", "my-prs-user");
      const line = el("p", "my-prs-user-line");
      line.append(fill(text.userSet(), "login", el("strong", "", login)), " ");
      const change = button(text.userChange());
      change.dataset.focus = "user-change";
      change.addEventListener("click", () => {
        editingUser = true;
        userDraft = login;
        render("user-input");
      });
      const find = button(text.importButton());
      find.dataset.focus = "user-find";
      if (importing) find.setAttribute("aria-disabled", "true");
      find.addEventListener("click", () => refill(login, "user-find"));
      line.append(change, find);
      block.append(line);
      if (importNote) block.append(note(importNote.message, importNote.warn));
      return block;
    }
    const form = el("form", "my-prs-form my-prs-user");
    form.noValidate = true;
    const label = el("label", "", text.userLabel());
    label.htmlFor = "my-prs-login";
    const row = el("div", "my-prs-row");
    const input = el("input");
    Object.assign(input, { id: "my-prs-login", type: "text", value: userDraft ?? login, autocomplete: "username", spellcheck: false });
    input.setAttribute("autocapitalize", "none");
    input.placeholder = "octocat";
    input.maxLength = 80;
    input.dataset.focus = "user-input";
    const save = keyed(el("button", "", text.save()), "user-save");
    save.type = "submit";
    row.append(input, save);
    const help = el("p", "my-prs-help", text.userHelp());
    help.id = "my-prs-login-help";
    input.setAttribute("aria-describedby", help.id);
    form.append(label, row, help);
    if (userDraft !== null && userDraft.trim() && !tracker.parseLogin(userDraft)) {
      const error = el("p", "my-prs-error", text.userInvalid());
      error.id = "my-prs-login-error";
      input.setAttribute("aria-invalid", "true");
      input.setAttribute("aria-describedby", `${error.id} ${help.id}`);
      form.append(error);
    }
    input.addEventListener("input", () => { userDraft = null; });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const raw = input.value.trim();
      const name = tracker.parseLogin(raw);
      if (raw && !name) {
        userDraft = raw;
        render("user-input");
        return;
      }
      login = name;
      write(USER_KEY, name);
      editingUser = false;
      userDraft = null;
      resync();
      render(name ? "user-change" : "user-input");
    });
    return form;
  }

  // Empty tracker: your GitHub username finds your recent pull requests and tracks the issues
  // they fix. Browser storage stays with one web address, so this is also how a list comes back.
  function refillForm() {
    const form = el("form", "my-prs-form my-prs-refill");
    form.noValidate = true;
    const label = el("label", "", text.userLabel());
    label.htmlFor = "my-prs-refill-login";
    const row = el("div", "my-prs-row");
    const input = el("input");
    Object.assign(input, { id: "my-prs-refill-login", type: "text", value: refillDraft ?? login, autocomplete: "username", spellcheck: false });
    input.setAttribute("autocapitalize", "none");
    input.placeholder = "octocat";
    input.maxLength = 80;
    input.dataset.focus = "refill-input";
    const find = keyed(el("button", "", text.importButton()), "refill-find");
    find.type = "submit";
    if (importing) find.setAttribute("aria-disabled", "true");
    row.append(input, find);
    const help = el("p", "my-prs-help", text.importHelp());
    help.id = "my-prs-refill-help";
    const describedBy = [help.id];
    form.append(label, row);
    // A typo or the outcome of the last search sits right under the field, above the help.
    if (refillDraft !== null && !tracker.parseLogin(refillDraft)) {
      const error = el("p", "my-prs-error", text.userInvalid());
      error.id = "my-prs-refill-error";
      input.setAttribute("aria-invalid", "true");
      describedBy.unshift(error.id);
      form.append(error);
    } else if (importNote) {
      form.append(note(importNote.message, importNote.warn));
    }
    form.append(help);
    input.setAttribute("aria-describedby", describedBy.join(" "));
    input.addEventListener("input", () => { refillDraft = null; });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const raw = input.value.trim();
      const name = tracker.parseLogin(raw);
      if (!name) {
        refillDraft = raw;
        render("refill-input");
        announce(text.userInvalid());
        return;
      }
      refillDraft = null;
      refill(name, "refill-input");
    });
    return form;
  }

  // One search request. What it finds is tracked and counts as the first check, so the new rows
  // ask GitHub nothing more for 30 minutes. Issues you already track keep what they have.
  async function refill(name, focus) {
    if (importing || !name) return;
    importing = true;
    importNote = { message: text.checking(), warn: false };
    login = name;
    write(USER_KEY, name);
    render(focus);
    announce(text.checking());
    const result = await tracker.importPrs(name, { fetch: (url, init) => window.fetch(url, init) });
    importing = false;
    if (result.error) {
      importNote = { message: text.importFailed(), warn: true };
      render(focus);
      announce(importNote.message);
      return;
    }
    let added = [];
    change((fresh) => {
      added = Object.keys(result.entries).filter((url) => !fresh[url]);
      return tracker.addFound(fresh, result.entries);
    });
    // Issues you already track get the pull requests the search found; new ones get it as their
    // first check, so they ask GitHub nothing more for 30 minutes.
    changeChecks((fresh) => {
      const next = { ...fresh };
      for (const [url, found] of Object.entries(result.checks)) {
        const old = next[url];
        next[url] = old ? { ...old, prs: [...found.prs, ...old.prs.filter((pr) => !found.prs.some((item) => item.url === pr.url))] } : found;
      }
      return next;
    });
    const found = Object.keys(result.entries).length > 0;
    importNote = found ? null : { message: text.importNone(name), warn: false };
    resync();
    // The form is gone once the list shows, so focus moves to the heading above the new rows.
    render(found && focus === "refill-input" ? "heading" : focus);
    announce(found ? text.importDone() : importNote.message);
    if (!added.length) return;
    // Search only knows the pull requests, so each new issue's own title costs one more request.
    const got = await tracker.issueTitles(added, { fetch: (url, init) => window.fetch(url, init), limit });
    if (got.limit > Date.now()) {
      limit = got.limit;
      write(LIMIT_KEY, limit);
    }
    if (!Object.keys(got.titles).length) return;
    change((fresh) => {
      const next = { ...fresh };
      for (const [url, title] of Object.entries(got.titles)) if (next[url] && !next[url].title) next[url] = { ...next[url], title };
      return next;
    });
    if (!typing()) render();
  }

  // Background redraws (another tab wrote, the tab came back into view) keep keyboard focus on the
  // same control; if that control is gone, on the heading rather than the page body.
  function render(focus) {
    const active = document.activeElement;
    const kept = focus ?? (active && panel.contains(active) ? active.dataset?.focus || "heading" : null);
    const urls = visibleUrls();
    const head = el("div", "my-prs-head");
    const heading = el("h2", "", text.title());
    heading.id = "my-prs-title";
    heading.tabIndex = -1;
    heading.dataset.focus = "heading";
    head.append(heading);
    const nodes = [head];
    if (removed && state[removed.url]) removed = null; // tracked again in another tab
    if (!urls.length) {
      if (removed) nodes.push(removedLine("p"));
      const empty = el("div", "my-prs-empty");
      const find = el("p");
      find.innerHTML = text.find(); // our own message, with links to the home page, For you and beginner issues
      find.querySelectorAll?.("a").forEach((anchor, index) => keyed(anchor, `find:${index}`));
      empty.append(el("p", "", text.empty()), find, refillForm());
      nodes.push(empty);
    } else {
      const active = urls.filter((url) => state[url].status !== "merged");
      if (active.length) head.append(syncLine(active));
      const warning = problemNote();
      if (warning) nodes.push(warning);
      if (starLine) nodes.push(starNote());
      const list = el("ol", "my-prs-list");
      const rows = urls.map(row);
      if (removed) rows.splice(removed.at, 0, removedLine("li"));
      list.append(...rows);
      nodes.push(list, userBlock());
    }
    body.replaceChildren(...nodes);
    panel.dataset.ready = ""; // style.css: from here on the panel shows for people who track something, too
    panel.style.minHeight = "";
    if (!kept) return;
    const target = panel.querySelector(`[data-focus="${CSS.escape(kept)}"]`) || panel.querySelector('[data-focus="heading"]');
    target?.focus(focus ? undefined : { preventScroll: true });
  }

  async function run(force, only = null, focus = null) {
    if (checking) return;
    const subset = only && state[only] ? { [only]: state[only] } : state;
    if (!force && !tracker.plan(subset, checks, Date.now(), { limit }).length) return;
    checking = true;
    problem = null;
    render(focus);
    announce(text.checking());
    const result = await tracker.checkAll(subset, checks, {
      fetch: (url, init) => window.fetch(url, init),
      force,
      limit,
    });
    checking = false;
    changeChecks((fresh) => tracker.newerChecks(fresh, result.cache));
    problem = result.error;
    limit = result.limit > Date.now() ? result.limit : 0;
    write(LIMIT_KEY, limit);
    resync();
    render(focus);
    const warning = problemNote();
    announce(warning ? warning.textContent : body.querySelector(".my-prs-sync span")?.textContent || "");
  }

  // Leave the panel alone while someone is typing in it; a re-render would drop their input.
  const typing = () => panel.contains(document.activeElement) && document.activeElement.tagName === "INPUT";
  function refresh() {
    if (document.hidden || typing() || checking) return;
    render();
    run(false);
  }
  // Tracking or untracking in another tab (the home page) shows up here without a reload.
  window.addEventListener("storage", (event) => {
    if (event.key !== null && !String(event.key).startsWith("radar-")) return;
    const before = state;
    state = tracker.load(storage);
    noticeMerge(before, state);
    checks = tracker.loadChecks(storage);
    login = tracker.parseLogin(read(USER_KEY));
    limit = Number(read(LIMIT_KEY)) > Date.now() ? Number(read(LIMIT_KEY)) : 0;
    refresh();
  });
  document.addEventListener("visibilitychange", refresh);
  // The page holds this height on the next visit, until the list is drawn (the small script below the panel).
  window.addEventListener("pagehide", () => {
    write(HEIGHT_KEY, visibleUrls().length ? `${window.innerWidth}x${panel.offsetHeight}` : "");
  });
  setInterval(refresh, REFRESH_MS);
  // The list was drawn in English if the reader's language came in after this script.
  document.addEventListener("radar:i18n-ready", () => {
    if (spokenHere() === pageLocale) return;
    pageLocale = spokenHere();
    setFormats();
    if (!typing()) render();
  });

  render();
  run(false);
})();
