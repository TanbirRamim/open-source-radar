// /badge/: copy-paste "Listed on Open Source Radar" badge for maintainers. The badge links to
// Radar filtered to their repository (?repo=owner/name), so README visitors land on its issues.
(() => {
  const SITE = "https://tanbirramim.github.io/open-source-radar/";
  const IMAGE = `${SITE}assets/listed.svg`;
  const REPO = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;

  // Accepts "owner/name" or a github.com URL and returns "owner/name", or "" if it isn't one.
  function parseRepo(input) {
    const value = String(input || "").trim()
      .replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, "")
      .replace(/\.git$/i, "").replace(/\/+$/, "");
    return REPO.test(value) ? value : "";
  }

  function snippets(repo) {
    const link = repo ? `${SITE}?repo=${encodeURIComponent(repo)}` : SITE;
    return {
      link,
      markdown: `[![Listed on Open Source Radar](${IMAGE})](${link})`,
      html: `<a href="${link}"><img src="${IMAGE}" alt="Listed on Open Source Radar"></a>`,
    };
  }

  const api = { parseRepo, snippets, IMAGE, SITE };
  if (typeof window !== "undefined") window.RadarBadge = api;
  if (typeof document === "undefined" || !document.getElementById("badge-repo")) return;

  const t = window.RadarI18n?.t ?? ((key) => key);
  const input = document.getElementById("badge-repo");
  const hint = document.getElementById("badge-hint");
  const outputs = { markdown: document.getElementById("badge-markdown"), html: document.getElementById("badge-html") };
  const preview = document.getElementById("badge-preview");

  function render() {
    const repo = parseRepo(input.value);
    hint.hidden = !input.value.trim() || Boolean(repo);
    const s = snippets(repo);
    outputs.markdown.value = s.markdown;
    outputs.html.value = s.html;
    preview.href = s.link;
  }

  const fromUrl = new URLSearchParams(location.search).get("repo");
  if (fromUrl) input.value = fromUrl;
  input.addEventListener("input", render);
  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const field = outputs[button.dataset.copy];
      try {
        await navigator.clipboard.writeText(field.value);
      } catch (error) {
        field.select();
        document.execCommand?.("copy");
      }
      button.textContent = t("listed.copied");
      setTimeout(() => { button.textContent = t("listed.copy"); }, 2000);
    });
  });
  render();
})();
