// Open Source Radar: the claim tracker for issues you are working on.
// Pure functions over a storage object so scripts/site_tracker.test.mjs can run them in Node.
(() => {
  "use strict";

  const KEY = "radar-tracked-issues";
  const STATUSES = ["claimed", "forked", "pr", "merged"];

  function isPlainObject(value) {
    return Boolean(value) && typeof value === "object" && !Array.isArray(value);
  }

  // Missing, broken or non-object JSON means nothing is tracked yet.
  function load(storage) {
    try {
      const state = JSON.parse(storage.getItem(KEY) || "{}");
      if (!isPlainObject(state)) return {};
      // Drop entries a hand edit or an older version left behind, so the UI only sees known statuses.
      const clean = {};
      for (const [url, entry] of Object.entries(state)) {
        if (isPlainObject(entry) && STATUSES.includes(entry.status)) clean[url] = entry;
      }
      return clean;
    } catch (e) {
      return {};
    }
  }

  // Tracking an issue that is already tracked keeps its progress instead of resetting it.
  function track(state, issue, today) {
    const next = { ...state };
    if (!issue || !issue.url || next[issue.url]) return next;
    next[issue.url] = {
      status: STATUSES[0],
      repo: issue.repo || "",
      title: issue.title || "",
      updated: today,
    };
    return next;
  }

  // An unknown status or an untracked issue leaves the copy alone, so stale UI can't corrupt the list.
  function setStatus(state, url, status, today) {
    const next = { ...state };
    if (!next[url] || !STATUSES.includes(status)) return next;
    next[url] = { ...next[url], status, updated: today };
    return next;
  }

  function untrack(state, url) {
    const next = { ...state };
    delete next[url];
    return next;
  }

  // Next step in the PR flow, or null once the issue is merged (or unknown).
  function nextStatus(status) {
    const index = STATUSES.indexOf(status);
    return index >= 0 && index < STATUSES.length - 1 ? STATUSES[index + 1] : null;
  }

  // The local calendar day as YYYY-MM-DD. toISOString() would give UTC, which is yesterday
  // for anyone east of UTC who tracks something just after midnight.
  function today(date = new Date()) {
    const pad = (n) => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
  }

  // An empty tracker removes the key, the way saved issues drop theirs.
  function save(storage, state) {
    try {
      if (Object.keys(state).length) storage.setItem(KEY, JSON.stringify(state));
      else storage.removeItem(KEY);
    } catch (e) { /* storage unavailable */ }
  }

  const api = { STATUSES, load, track, setStatus, untrack, nextStatus, today, save };
  if (typeof window !== "undefined") window.RadarTracker = api;
  if (typeof globalThis !== "undefined") globalThis.RadarTracker = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
