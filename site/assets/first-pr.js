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
