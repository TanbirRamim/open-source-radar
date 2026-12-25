// /contributor/: fill the username field from ?u=. No API calls yet.
(() => {
  "use strict";

  function validUsername(name) {
    return typeof name === "string" && name.length <= 39 &&
      /^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$/.test(name);
  }

  const api = { validUsername };
  if (typeof window !== "undefined") window.RadarContributor = api;
  if (typeof document === "undefined") return;
  const input = document.getElementById("contributor-username");
  const fromUrl = new URLSearchParams(location.search).get("u");
  if (input && validUsername(fromUrl)) input.value = fromUrl;
})();
