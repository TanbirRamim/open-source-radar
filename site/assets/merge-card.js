// First merge card, on /first-pr/ and /contributor/ (section#card). The visitor pastes a pull request
// link or picks one from the tracker; the browser asks GitHub's public API (no token, no Radar server)
// whether it is merged, and draws a card on a canvas to download as PNG. The card only says what GitHub
// shows: "My first merged pull request" only when GitHub finds no earlier merged pull request by the
// same person in a repository they don't own. A link with ?pr=owner/repo/123 draws the same card again.
(() => {
  "use strict";

  const API = "https://api.github.com";
  const SITE = "https://radar.tanbirramim.com/";
  const CACHE = "radar-merge-card:";
  const TRACKER_KEY = "radar-tracked-issues";
  const PART = /^[A-Za-z0-9._-]{1,100}$/;
  const LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  // "https://github.com/o/r/pull/12", "github.com/o/r/pull/12/files", "o/r/pull/12", "o/r#12" or "o/r/12".
  function parsePr(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/[?#](?!\d+$).*$/, "");
    const match = /^([^/\s]+)\/([^/\s#]+?)(?:\/pulls?\/|\/|#)(\d{1,9})(?:\/.*)?$/.exec(value);
    if (!match || !LOGIN.test(match[1]) || !PART.test(match[2]) || /^\.+$/.test(match[2])) return null;
    const number = Number(match[3]);
    if (!number) return null;
    const repo = `${match[1]}/${match[2]}`;
    return { repo, number, key: `${repo}/${number}`, url: `https://github.com/${repo}/pull/${number}` };
  }

  function ordinal(n) {
    const tens = n % 100;
    if (tens >= 11 && tens <= 13) return `${n}th`;
    return `${n}${{ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"}`;
  }

  // "2026-12-03T10:00:00Z" -> "3 Dec 2026", in UTC so everyone sees the same day as GitHub.
  function formatDay(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
  }

  // GitHub search for merged pull requests by `login` before this one, outside the repositories `login` owns.
  function earlierSearchUrl(login, mergedAt) {
    const when = String(mergedAt).replace(/Z$/, "+00:00");
    const q = `is:pr is:merged author:${login} -user:${login} merged:<${when}`;
    return `${API}/search/issues?q=${encodeURIComponent(q)}&per_page=1`;
  }

  // The lines the visitor can choose for the top of the card, from what GitHub showed. `earlier` is the
  // number of earlier merged pull requests (null when GitHub couldn't be asked), `own` whether the pull
  // request is in the author's own repository.
  function wordings({ earlier, own }) {
    const plain = { id: "merged", text: "A merged pull request" };
    if (own || earlier === null || earlier === undefined || !Number.isInteger(earlier) || earlier < 0) return [plain];
    if (earlier === 0) return [{ id: "first", text: "My first merged pull request" }, plain];
    return [{ id: "count", text: `My ${ordinal(earlier + 1)} merged pull request` }, plain];
  }

  function shareUrl(pr) {
    return `${SITE}first-pr/?pr=${pr.repo}/${pr.number}#card`;
  }

  function fileName(pr) {
    return `merged-${pr.repo.replace("/", "-")}-${pr.number}.png`.replace(/[^A-Za-z0-9._-]/g, "-");
  }

  // Where the blip sits on the card's rings: its own place for every pull request, the same every time.
  function blipAngle(number) {
    return ((number * 137.508) % 360) * (Math.PI / 180);
  }

  // What went wrong, from the status and headers of a failed API answer.
  function failure(status, headers = {}, message = "") {
    if (status === 403 || status === 429) {
      const reset = Number(headers["x-ratelimit-reset"]);
      if (headers["x-ratelimit-remaining"] === "0" && reset > 0) return { kind: "rate", reset: reset * 1000 };
      const wait = Number(headers["retry-after"]);
      if (wait > 0) return { kind: "rate", reset: Date.now() + wait * 1000 };
      if (status === 429 || /rate limit/i.test(message)) return { kind: "rate", reset: Date.now() + 60000 };
    }
    if (status === 404 || status === 410) return { kind: "missing" };
    return { kind: "failed", status };
  }

  // Pull requests from the tracker that have a link, merged first.
  function trackedPrs(state) {
    const out = [];
    if (!state || typeof state !== "object") return out;
    for (const entry of Object.values(state)) {
      const pr = entry && typeof entry === "object" ? parsePr(entry.pr) : null;
      if (!pr || out.some((seen) => seen.key === pr.key)) continue;
      out.push({ ...pr, title: String(entry.title || ""), merged: entry.status === "merged" });
    }
    return out.sort((a, b) => Number(b.merged) - Number(a.merged) || a.key.localeCompare(b.key));
  }

  const api = { parsePr, ordinal, formatDay, earlierSearchUrl, wordings, shareUrl, fileName, blipAngle, failure, trackedPrs };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.RadarMergeCard = api;
  if (typeof document === "undefined") return;

  const section = document.getElementById("card");
  const form = document.getElementById("mc-form");
  if (!section || !form) return;
  const input = document.getElementById("mc-pr");
  const status = document.getElementById("mc-status");
  const result = document.getElementById("mc-result");
  const canvas = document.getElementById("mc-canvas");
  const wordingBox = document.getElementById("mc-wording");
  const download = document.getElementById("mc-download");
  const copy = document.getElementById("mc-copy");
  const linkText = document.getElementById("mc-link");
  const picker = document.getElementById("mc-pick");
  const pickerBox = document.getElementById("mc-tracked");
  let current = null;
  let objectUrl = null;

  const say = (text) => { status.textContent = text; };
  const session = (() => { try { return window.sessionStorage; } catch (e) { return null; } })();

  async function getJson(url) {
    let response;
    try {
      response = await fetch(url, { headers: { Accept: "application/vnd.github+json" } });
    } catch (e) {
      throw { kind: "network" };
    }
    if (!response.ok) {
      const headers = {};
      for (const name of ["x-ratelimit-remaining", "x-ratelimit-reset", "retry-after"]) {
        const value = response.headers.get(name);
        if (value !== null) headers[name] = value;
      }
      let message = "";
      try { message = (await response.json()).message || ""; } catch (e) { message = ""; }
      throw failure(response.status, headers, message);
    }
    return response.json();
  }

  function explain(error) {
    if (error && error.kind === "rate") {
      const at = new Date(error.reset || Date.now() + 60000);
      const time = at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      return `GitHub only answers a few questions an hour from browsers without an account, and that limit is used up. Try again after ${time}.`;
    }
    if (error && error.kind === "missing") return "GitHub can't find that pull request. Check the link. Pull requests in private repositories don't work.";
    if (error && error.kind === "network") return "Couldn't reach GitHub. Check your connection and try again.";
    return "GitHub didn't answer as expected. Try again in a minute.";
  }

  async function look(pr) {
    const cached = session && session.getItem(CACHE + pr.key);
    if (cached) {
      try { return JSON.parse(cached); } catch (e) { /* ask again */ }
    }
    const pull = await getJson(`${API}/repos/${pr.repo}/pulls/${pr.number}`);
    const info = {
      repo: pull.base?.repo?.full_name || pr.repo,
      number: pull.number || pr.number,
      title: String(pull.title || ""),
      state: pull.merged_at ? "merged" : pull.state === "open" ? "open" : "closed",
      mergedAt: pull.merged_at || null,
      login: String(pull.user?.login || ""),
      avatar: pull.user?.avatar_url || "",
      own: Boolean(pull.base?.repo?.owner?.login && pull.user?.login && pull.base.repo.owner.login.toLowerCase() === pull.user.login.toLowerCase()),
      earlier: null,
    };
    if (info.state === "merged" && LOGIN.test(info.login) && !info.own) {
      try {
        const search = await getJson(earlierSearchUrl(info.login, info.mergedAt));
        if (Number.isInteger(search.total_count) && !search.incomplete_results) info.earlier = search.total_count;
      } catch (e) {
        info.earlier = null;
      }
    }
    if (session && (info.state !== "merged" || info.earlier !== null || info.own)) {
      try { session.setItem(CACHE + pr.key, JSON.stringify(info)); } catch (e) { /* storage full */ }
    }
    return info;
  }

  function loadAvatar(url) {
    return new Promise((resolve) => {
      if (!url || !/^https:\/\/avatars\.githubusercontent\.com\//.test(url)) return resolve(null);
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = `${url}${url.includes("?") ? "&" : "?"}s=160`;
    });
  }

  const PAPER = "#FBFAF8";
  const INK = "#1D1C19";
  const INK_2 = "#53504A";
  const INK_3 = "#6B675F";
  const RING = "#E2DED6";
  const ACCENT = "#0C6A5B";
  const TIME = "#96520A";
  const SANS = '"Schibsted Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif';
  const MONO = '"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace';

  function lines(ctx, text, width, max) {
    const words = String(text).split(/\s+/).filter(Boolean);
    const out = [];
    let line = "";
    for (const word of words) {
      const next = line ? `${line} ${word}` : word;
      if (line && ctx.measureText(next).width > width) {
        out.push(line);
        line = word;
        if (out.length === max) break;
      } else {
        line = next;
      }
    }
    if (out.length < max && line) out.push(line);
    const used = out.join(" ").split(/\s+/).length;
    if (used < words.length || ctx.measureText(out[out.length - 1] || "").width > width) {
      let last = out[out.length - 1] || "";
      while (last && ctx.measureText(`${last}…`).width > width) last = last.slice(0, -1);
      out[out.length - 1] = `${last.replace(/[\s,.;:-]+$/, "")}…`;
    }
    return out;
  }

  async function draw(info, wording) {
    if (document.fonts && document.fonts.load) {
      try {
        await Promise.all([document.fonts.load(`600 50px ${SANS}`), document.fonts.load(`500 24px ${MONO}`)]);
      } catch (e) { /* system fonts */ }
    }
    const avatar = await loadAvatar(info.avatar);
    const ctx = canvas.getContext("2d");
    const W = canvas.width;
    const H = canvas.height;
    ctx.fillStyle = PAPER;
    ctx.fillRect(0, 0, W, H);

    // The rings of the Radar mark, large on the right, and this pull request's blip on them.
    const cx = 1040;
    const cy = 330;
    ctx.strokeStyle = RING;
    ctx.lineWidth = 2;
    for (const r of [230, 155, 80]) {
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
    }
    const angle = blipAngle(info.number);
    const bx = cx + Math.cos(angle) * 155;
    const by = cy + Math.sin(angle) * 155;
    ctx.fillStyle = PAPER;
    ctx.beginPath();
    ctx.arc(bx, by, 17, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = TIME;
    ctx.beginPath();
    ctx.arc(bx, by, 12, 0, Math.PI * 2);
    ctx.fill();

    // Brand, top left.
    ctx.strokeStyle = ACCENT;
    ctx.lineWidth = 2.5;
    for (const r of [12, 6]) {
      ctx.beginPath();
      ctx.arc(76, 72, r, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.fillStyle = TIME;
    ctx.beginPath();
    ctx.arc(76, 72, 2.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = INK;
    ctx.font = `600 22px ${SANS}`;
    ctx.textBaseline = "middle";
    ctx.fillText("Open Source Radar", 100, 73);

    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = INK_2;
    ctx.font = `500 28px ${SANS}`;
    ctx.fillText(wording, 64, 168);
    ctx.fillStyle = INK;
    ctx.font = `600 50px ${SANS}`;
    const title = lines(ctx, info.title || `Pull request #${info.number}`, 690, 3);
    title.forEach((line, i) => ctx.fillText(line, 64, 236 + i * 60));
    ctx.fillStyle = ACCENT;
    ctx.font = `500 26px ${MONO}`;
    const repoLine = `${info.repo} #${info.number}`;
    let shownRepo = repoLine;
    while (ctx.measureText(shownRepo).width > 690 && shownRepo.length > 8) shownRepo = shownRepo.slice(0, -2);
    ctx.fillText(shownRepo === repoLine ? repoLine : `${shownRepo}…`, 64, 236 + title.length * 60 + 16);

    // Who and when, bottom left; where it's from, bottom right.
    const ay = 528;
    ctx.save();
    ctx.beginPath();
    ctx.arc(100, ay, 36, 0, Math.PI * 2);
    ctx.closePath();
    ctx.clip();
    if (avatar) {
      ctx.drawImage(avatar, 64, ay - 36, 72, 72);
    } else {
      ctx.fillStyle = "#F3F1ED";
      ctx.fillRect(64, ay - 36, 72, 72);
      ctx.fillStyle = INK_2;
      ctx.font = `600 30px ${SANS}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText((info.login[0] || "?").toUpperCase(), 100, ay + 1);
    }
    ctx.restore();
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = INK;
    ctx.font = `600 24px ${SANS}`;
    ctx.fillText(`@${info.login}`, 152, ay - 6);
    ctx.fillStyle = INK_2;
    ctx.font = `400 22px ${MONO}`;
    ctx.fillText(`merged ${formatDay(info.mergedAt)}`, 152, ay + 26);
    ctx.fillStyle = INK_3;
    ctx.font = `400 20px ${SANS}`;
    ctx.textAlign = "right";
    ctx.fillText("radar.tanbirramim.com", W - 64, ay + 26);
    ctx.textAlign = "left";

    canvas.setAttribute("aria-label", `${wording}: ${info.title}, ${info.repo} #${info.number}, by @${info.login}, merged ${formatDay(info.mergedAt)}. Open Source Radar.`);
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null;
    download.removeAttribute("href");
    canvas.toBlob((blob) => {
      if (!blob) return;
      objectUrl = URL.createObjectURL(blob);
      download.href = objectUrl;
    }, "image/png");
  }

  function showWordings(info) {
    const options = wordings(info);
    wordingBox.querySelectorAll(".mc-option, .mc-why").forEach((node) => node.remove());
    options.forEach((option, index) => {
      const label = document.createElement("label");
      label.className = "mc-option";
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "mc-wording";
      radio.value = option.text;
      radio.checked = index === 0;
      radio.addEventListener("change", () => draw(info, option.text));
      label.append(radio, ` ${option.text}`);
      wordingBox.append(label);
    });
    const why = document.createElement("p");
    why.className = "note mc-why";
    if (info.own) why.textContent = "This pull request is in your own repository, so the card doesn't count it as a contribution to someone else's project.";
    else if (info.earlier === null) why.textContent = "GitHub's search didn't answer, so Radar can't tell whether this was your first. The card says what it knows.";
    else if (info.earlier === 0) why.textContent = "GitHub shows no earlier merged pull request by you in a repository you don't own.";
    else why.textContent = `GitHub shows ${info.earlier} earlier merged pull request${info.earlier === 1 ? "" : "s"} by you in repositories you don't own.`;
    wordingBox.append(why);
    return options[0].text;
  }

  async function make(pr, { quiet = false } = {}) {
    current = pr;
    result.hidden = true;
    say("Asking GitHub about this pull request…");
    let info;
    try {
      info = await look(pr);
    } catch (error) {
      say(explain(error));
      return;
    }
    if (info.state === "open") {
      say("This pull request is still open. Come back when it's merged, and good luck with the review.");
      return;
    }
    if (info.state !== "merged") {
      say("This pull request was closed without being merged, so there's no card for it. That happens to everyone.");
      return;
    }
    const merged = { ...pr, repo: info.repo, number: info.number };
    const wording = showWordings(info);
    result.hidden = false;
    await draw(info, wording);
    const link = shareUrl(merged);
    linkText.textContent = link;
    download.download = fileName(merged);
    say(`Merged on ${formatDay(info.mergedAt)}. Your card is ready.`);
    if (!quiet) section.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const pr = parsePr(input.value);
    if (!pr) {
      say("That doesn't look like a pull request link. It should look like https://github.com/owner/repo/pull/123.");
      input.focus();
      return;
    }
    const url = new URL(location.href);
    url.searchParams.set("pr", `${pr.repo}/${pr.number}`);
    url.hash = "card";
    history.replaceState(null, "", url);
    make(pr);
  });

  copy.addEventListener("click", async () => {
    if (!current) return;
    try {
      await navigator.clipboard.writeText(linkText.textContent);
      say("Link copied. Anyone who opens it sees the same card.");
    } catch (e) {
      say("Copy the link below by hand.");
    }
  });

  // The tracker's pull requests, if there are any.
  try {
    const tracked = trackedPrs(JSON.parse(localStorage.getItem(TRACKER_KEY) || "{}"));
    if (tracked.length && picker) {
      const first = document.createElement("option");
      first.value = "";
      first.textContent = "Choose a tracked pull request";
      picker.append(first);
      for (const pr of tracked) {
        const option = document.createElement("option");
        option.value = pr.key;
        option.textContent = `${pr.repo} #${pr.number}${pr.merged ? ", merged" : ""}${pr.title ? `: ${pr.title.slice(0, 60)}` : ""}`;
        picker.append(option);
      }
      pickerBox.hidden = false;
      picker.addEventListener("change", () => {
        const pr = parsePr(picker.value);
        if (!pr) return;
        input.value = pr.url;
        form.requestSubmit();
      });
    }
  } catch (e) { /* no storage */ }

  const fromUrl = parsePr(new URLSearchParams(location.search).get("pr"));
  if (fromUrl) {
    input.value = fromUrl.url;
    make(fromUrl, { quiet: location.hash === "#card" });
  }
})();
