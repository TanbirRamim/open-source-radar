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
  const boxes = steps.map((step) => {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "step-check";
    const title = step.querySelector("strong")?.textContent ?? step.id;
    box.setAttribute("aria-label", `${t("firstPr.stepDone")}: ${title}`);
    box.checked = done.has(step.id);
    (step.querySelector("strong") ?? step).prepend(box);
    const link = document.createElement("a");
    link.className = "step-link";
    link.href = `#${step.id}`;
    link.textContent = "#";
    link.setAttribute("aria-label", `${t("firstPr.stepLink")}: ${title}`);
    step.append(link);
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
      step.classList.toggle("done", done.has(step.id));
      boxes[i].checked = done.has(step.id);
    });
    count.textContent = t("firstPr.progress", { done: n, total: steps.length, n });
    reset.hidden = n === 0;
    finished?.classList.toggle("all-done", n === steps.length);
  }

  reset.textContent = t("firstPr.reset");
  reset.addEventListener("click", () => {
    done.clear();
    save(done);
    render();
  });
  progress.hidden = false;
  render();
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
  if (!panel || !tracker || !storage) return;

  // Like pageT in i18n.js: a locale without this page's strings shows the page in English, so the
  // tracker strings (translated for the cards on the home page) can't mix in another language here.
  const i18n = window.RadarI18n;
  const locale = i18n?.locale ?? "en";
  const pageLocale = i18n && Object.hasOwn(i18n.messages[locale] ?? {}, "firstPr.title") ? locale : "en";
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
    steps: {
      tracked: () => t("firstPr.stepTracked"),
      engaged: () => t("firstPr.stepEngaged"),
      pr: () => t("firstPr.stepPr"),
      merged: () => t("firstPr.stepMerged"),
      closed: () => t("firstPr.stepClosed"),
    },
    next: {
      comment: () => t("firstPr.nextComment"),
      fork: () => t("firstPr.nextFork"),
      compare: () => t("firstPr.nextCompare"),
      review: () => t("firstPr.nextReview"),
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
    markDoneLabel: (title) => t("firstPr.markDoneLabel", { title }),
    remove: () => t("firstPr.remove"),
    removeLabel: (title) => t("firstPr.removeLabel", { title }),
    addPr: () => t("firstPr.addPr"),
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
  };

  const USER_KEY = "radar-github-user";
  const LIMIT_KEY = "radar-github-limit";
  const REFRESH_MS = 5 * 60 * 1000;
  const dayFormat = new Intl.DateTimeFormat(pageLocale, { day: "numeric", month: "short" });
  const dayYearFormat = new Intl.DateTimeFormat(pageLocale, { day: "numeric", month: "short", year: "numeric" });
  const timeFormat = new Intl.DateTimeFormat(pageLocale, { hour: "numeric", minute: "2-digit" });
  const relative = new Intl.RelativeTimeFormat(pageLocale, { numeric: "auto" });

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
  function saveAll() {
    for (const url of Object.keys(checks)) if (!state[url]) delete checks[url];
    tracker.save(storage, state);
    tracker.saveChecks(storage, checks);
  }
  // Your own open or merged pull requests move the stored status forward, so the cards agree.
  function resync() {
    state = tracker.load(storage);
    for (const url of Object.keys(state)) {
      state = tracker.sync(state, url, tracker.derive(state[url], checks[url], login), tracker.today());
    }
    saveAll();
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

  function stepList(step) {
    const list = el("ol", "my-pr-steps");
    list.setAttribute("aria-label", text.stepsLabel());
    const at = step === "closed" ? tracker.STEPS.length - 1 : tracker.STEPS.indexOf(step);
    tracker.STEPS.forEach((name, index) => {
      const label = step === "closed" && index === at ? text.steps.closed() : text.steps[name]();
      const item = el("li", index < at ? "done" : index > at ? "todo" : "now", label);
      if (index === at) item.setAttribute("aria-current", "step");
      list.append(item);
    });
    return list;
  }

  function prLine(pr, mine) {
    const line = el("p", "my-pr-pr");
    line.append(external(pr.url, text.prLink(pr.number)));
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
    const go = link(tracker.forYouUrl(login), text.mergedNext(), "strong-link");
    go.dataset.focus = `next:${url}`;
    next.append(go);
    box.append(next);
    if (now.mine && now.pr) {
      const share = el("p", "my-pr-share");
      const copy = button(text.share());
      copy.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(now.pr.url);
        } catch (error) {
          share.replaceChildren(external(now.pr.url, now.pr.url));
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

  function nextLine(url, next) {
    const line = el("p", "my-pr-next");
    const go = external(next.href, text.next[next.kind]());
    go.dataset.focus = `next:${url}`;
    line.append(go);
    if (next.kind === "closed") line.append(link(tracker.forYouUrl(login), text.another()));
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
    input.dataset.focus = `paste:${url}`;
    const save = el("button", "", text.save());
    save.type = "submit";
    const cancel = button(text.cancel());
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
      render(`add:${url}`);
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
      state = tracker.load(storage);
      const entry = state[url];
      if (!entry) return;
      if (tracker.STATUSES.indexOf(entry.status) < tracker.STATUSES.indexOf("pr")) {
        state = tracker.setStatus(state, url, "pr", tracker.today());
      }
      state = { ...state, [url]: { ...state[url], pr: pr.url } };
      delete checks[url];
      pasting = null;
      saveAll();
      run(true, url, `next:${url}`);
    });
    return form;
  }

  function actions(url, title, now) {
    const bar = el("p", "my-pr-actions");
    if (now.step !== "merged") {
      if ((!now.pr || now.step === "closed") && pasting !== url) {
        const add = button(text.addPr());
        add.dataset.focus = `add:${url}`;
        add.addEventListener("click", () => {
          pasting = url;
          pasteDraft = "";
          pasteError = false;
          render(`paste:${url}`);
        });
        bar.append(add);
      }
      const done = button(text.markDone());
      done.setAttribute("aria-label", text.markDoneLabel(title));
      done.addEventListener("click", () => {
        state = tracker.setStatus(tracker.load(storage), url, "merged", tracker.today());
        saveAll();
        render(`next:${url}`);
      });
      bar.append(done);
    }
    const remove = button(text.remove());
    remove.setAttribute("aria-label", text.removeLabel(title));
    remove.addEventListener("click", () => {
      const order = visibleUrls();
      const after = order[order.indexOf(url) + 1] ?? order[order.indexOf(url) - 1];
      state = tracker.untrack(tracker.load(storage), url);
      delete checks[url];
      if (pasting === url) pasting = null;
      saveAll();
      render(after ? `title:${after}` : "heading");
    });
    bar.append(remove);
    return bar;
  }

  function row(url) {
    const entry = state[url];
    const check = checks[url];
    const now = tracker.derive(entry, check, login);
    const issue = tracker.parseIssueUrl(url);
    const title = entry.title || `${issue.repo}#${issue.number}`;
    const item = el("li", "my-pr");
    item.dataset.step = now.step;

    const meta = el("p", "my-pr-meta");
    meta.append(el("span", "my-pr-repo", issue.repo));
    const since = day(entry.since || entry.updated);
    if (since) meta.append(el("span", "", text.trackedOn(since)));
    const heading = el("h3", "my-pr-heading");
    const titleLink = external(url, title, "my-pr-title");
    titleLink.dataset.focus = `title:${url}`;
    heading.append(titleLink);
    item.append(meta, heading, stepList(now.step));

    if (now.pr) item.append(prLine(now.pr, now.mine));
    if (now.other) {
      const other = el("p", "my-pr-other");
      other.append(fill(text.other(), "pr", external(now.other.url, text.prLink(now.other.number))));
      item.append(other);
    }
    if (check?.missing) item.append(note(text.missing(), true));
    if (now.step === "merged") item.append(mergedBlock(url, issue.repo, now));
    else item.append(nextLine(url, tracker.nextStep(url, entry, now)));
    if (pasting === url) item.append(prForm(url));
    item.append(actions(url, title, now));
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
    const save = el("button", "", text.save());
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
    const find = el("button", "", text.importButton());
    find.type = "submit";
    if (importing) find.setAttribute("aria-disabled", "true");
    row.append(input, find);
    const help = el("p", "my-prs-help", text.importHelp());
    help.id = "my-prs-refill-help";
    const describedBy = [help.id];
    form.append(label, row);
    // A typo or the outcome of the last search sits right under the field, above the help.
    if (refillDraft !== null && refillDraft.trim() && !tracker.parseLogin(refillDraft)) {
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
    const added = Object.keys(result.entries).filter((url) => !state[url]);
    state = tracker.addFound(state, result.entries);
    for (const url of added) checks[url] = result.checks[url];
    importNote = added.length ? null : { message: text.importNone(name), warn: false };
    saveAll();
    resync();
    // The form is gone once the list shows, so focus moves to the heading above the new rows.
    render(added.length && focus === "refill-input" ? "heading" : focus);
    announce(added.length ? text.importDone() : importNote.message);
  }

  function render(focus) {
    const urls = visibleUrls();
    const head = el("div", "my-prs-head");
    const heading = el("h2", "", text.title());
    heading.id = "my-prs-title";
    heading.tabIndex = -1;
    heading.dataset.focus = "heading";
    head.append(heading);
    const nodes = [head];
    if (!urls.length) {
      const empty = el("div", "my-prs-empty");
      const find = el("p");
      find.innerHTML = text.find(); // our own message, with links to the home page, For you and beginner issues
      empty.append(el("p", "", text.empty()), find, refillForm());
      nodes.push(empty);
    } else {
      const active = urls.filter((url) => state[url].status !== "merged");
      if (active.length) head.append(syncLine(active));
      const warning = problemNote();
      if (warning) nodes.push(warning);
      const list = el("ol", "my-prs-list");
      for (const url of urls) list.append(row(url));
      nodes.push(list, userBlock());
    }
    body.replaceChildren(...nodes);
    panel.hidden = false;
    if (focus) panel.querySelector(`[data-focus="${CSS.escape(focus)}"]`)?.focus();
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
    checks = result.cache;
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
    state = tracker.load(storage);
    checks = tracker.loadChecks(storage);
    login = tracker.parseLogin(read(USER_KEY));
    refresh();
  });
  document.addEventListener("visibilitychange", refresh);
  setInterval(refresh, REFRESH_MS);

  render();
  run(false);
})();
