// /adopt/: the language filter (?language=). The page is rendered by scripts/radar.py and works without
// this script: every language section is in the HTML. Tested in scripts/site_adopt.test.mjs.
(() => {
  "use strict";

  // The section language for a ?language= value: matches a section's language name, ignoring case.
  function pickLanguage(languages, value) {
    const wanted = String(value ?? "").trim().toLowerCase();
    return languages.find((language) => language.toLowerCase() === wanted) ?? "";
  }

  // The value of ?language= in an address. A "+" at the end of it stays a plus, so a hand-typed
  // "?language=C++" means C++ and not C. Anywhere else "+" is a space, as in "Jupyter+Notebook".
  // A "#" typed as the last character is part of the name too ("?language=C#"), although the browser
  // takes it for an empty fragment.
  function languageParam(href) {
    const [address, ...fragment] = String(href ?? "").split("#");
    const query = address.slice(address.indexOf("?") + 1).split("&");
    const typed = query.find((part) => part.startsWith("language=")) ?? "";
    let end = typed.length;
    while (typed[end - 1] === "+") end -= 1;
    const value = new URLSearchParams(typed.slice(0, end)).get("language") ?? "";
    const sharp = typed !== "" && query.at(-1) === typed && fragment.length === 1 && fragment[0] === "";
    return value + typed.slice(end) + (sharp ? "#" : "");
  }

  // What to say when ?language= names a language with no section. The value comes from the URL, so it
  // loses its control and direction characters, is cut short, and is only ever set as text.
  function missingNote(value) {
    const asked = String(value ?? "").replace(/[\s\p{C}]+/gu, " ").trim().slice(0, 40);
    return asked ? `No stalled pull requests in ${asked} on this list. Showing every language.` : "";
  }

  const api = { pickLanguage, languageParam, missingNote };
  if (typeof window !== "undefined") window.RadarAdopt = api;
  if (typeof document === "undefined") return;

  // The filter is left out of the page while there is one language or none.
  const form = document.querySelector(".board-controls");
  const select = document.getElementById("adopt-language");
  if (!form || !select) return;
  const sections = [...document.querySelectorAll(".adopt-lang[data-language]")];
  const languages = sections.map((section) => section.dataset.language);
  const note = document.getElementById("adopt-none");

  function show(language) {
    for (const section of sections) section.hidden = Boolean(language) && section.dataset.language !== language;
    select.value = language;
  }

  function writeUrl(language) {
    const next = new URLSearchParams(location.search);
    if (language) next.set("language", language);
    else next.delete("language");
    const query = next.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}${location.hash}`);
  }

  form.addEventListener("submit", (event) => event.preventDefault());
  select.addEventListener("change", () => {
    if (note) note.hidden = true;
    show(select.value);
    writeUrl(select.value);
  });

  // The filter shows before this script is in, so a language picked by then goes before the one in the address.
  const asked = languageParam(location.href);
  const linked = pickLanguage(languages, asked);
  const language = pickLanguage(languages, select.value) || linked;
  show(language);
  if (language !== linked) writeUrl(language);
  if (note && !language) {
    note.textContent = missingNote(asked);
    note.hidden = !note.textContent;
  }
})();
