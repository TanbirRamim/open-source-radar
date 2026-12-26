// /report/<year>/: Download PNG and Copy link for each chart. The CSV links work without this script.
// The PNG is drawn again on a canvas from the chart's numbers (the JSON in #rp-data), in the light
// theme, with the headline and the source, so it reads on its own when someone posts it.
(() => {
  "use strict";

  const PAPER = "#FBFAF8";
  const INK = "#1D1C19";
  const INK_2 = "#53504A";
  const INK_3 = "#6B675F";
  const LINE = "#DDDAD4";
  const ACCENT = "#0C6A5B";
  const TIME = "#96520A";
  const SANS = '"Schibsted Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif';
  const MONO = '"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace';
  const WIDTH = 1200;
  const PAD = 64;
  const ROW = 64;

  // Break `text` into lines no wider than `width`, measured with `measure(text) -> px`.
  function wrap(text, width, measure) {
    const lines = [];
    let line = "";
    for (const word of String(text).split(/\s+/).filter(Boolean)) {
      const next = line ? `${line} ${word}` : word;
      if (line && measure(next) > width) {
        lines.push(line);
        line = word;
      } else {
        line = next;
      }
    }
    if (line) lines.push(line);
    return lines;
  }

  // Where every part of the picture goes, for a chart {title, rows: [[label, value, shown]], max}.
  function layout(chart, titleLines) {
    const rows = Array.isArray(chart.rows) ? chart.rows : [];
    const top = Number(chart.max) || Math.max(1, ...rows.map((row) => Number(row[1]) || 0));
    const plot = WIDTH - PAD * 2;
    const titleTop = PAD + 40;
    const chartTop = titleTop + titleLines * 52 + 40;
    const bars = rows.map((row, index) => ({
      label: String(row[0]),
      shown: String(row[2]),
      y: chartTop + index * ROW,
      width: Math.max(2, Math.round((plot * 0.8 * (Number(row[1]) || 0)) / top)),
    }));
    const height = chartTop + rows.length * ROW + 96;
    return { top, plot, titleTop, chartTop, bars, height };
  }

  function fileName(id) {
    return `radar-report-${String(id).replace(/[^a-z0-9-]/gi, "")}.png`;
  }

  async function drawPng(chart, id, site) {
    if (document.fonts && document.fonts.load) {
      try {
        await Promise.all([document.fonts.load(`600 44px ${SANS}`), document.fonts.load(`400 22px ${SANS}`), document.fonts.load(`500 20px ${MONO}`)]);
      } catch (e) { /* fall back to system fonts */ }
    }
    const scratch = document.createElement("canvas").getContext("2d");
    scratch.font = `600 44px ${SANS}`;
    const titleLines = wrap(chart.title, WIDTH - PAD * 2, (t) => scratch.measureText(t).width);
    const box = layout(chart, titleLines.length);
    const canvas = document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = box.height;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = PAPER;
    ctx.fillRect(0, 0, WIDTH, box.height);

    ctx.fillStyle = INK;
    ctx.font = `600 44px ${SANS}`;
    ctx.textBaseline = "alphabetic";
    titleLines.forEach((line, i) => ctx.fillText(line, PAD, box.titleTop + i * 52));

    ctx.strokeStyle = LINE;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(PAD + 1, box.chartTop - 8);
    ctx.lineTo(PAD + 1, box.chartTop + box.bars.length * ROW - 12);
    ctx.stroke();
    for (const bar of box.bars) {
      ctx.fillStyle = INK_2;
      ctx.font = `400 22px ${SANS}`;
      ctx.fillText(bar.label, PAD, bar.y + 16);
      ctx.fillStyle = / other languages$/.test(bar.label) ? INK_3 : ACCENT;
      const r = 4;
      const x = PAD + 2;
      const y = bar.y + 26;
      const h = 20;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + bar.width - r, y);
      ctx.arcTo(x + bar.width, y, x + bar.width, y + r, r);
      ctx.lineTo(x + bar.width, y + h - r);
      ctx.arcTo(x + bar.width, y + h, x + bar.width - r, y + h, r);
      ctx.lineTo(x, y + h);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = INK;
      ctx.font = `500 20px ${MONO}`;
      ctx.fillText(bar.shown, x + bar.width + 14, y + 17);
    }

    // The Radar mark and where the numbers come from.
    const base = box.height - 48;
    ctx.strokeStyle = ACCENT;
    ctx.lineWidth = 2.5;
    for (const radius of [12, 6]) {
      ctx.beginPath();
      ctx.arc(PAD + 12, base - 6, radius, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.fillStyle = TIME;
    ctx.beginPath();
    ctx.arc(PAD + 12, base - 6, 2.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = INK;
    ctx.font = `600 20px ${SANS}`;
    ctx.fillText("Open Source Radar", PAD + 36, base);
    ctx.fillStyle = INK_3;
    ctx.font = `400 18px ${SANS}`;
    const where = `${String(site).replace(/^https?:\/\//, "")}#${id}`;
    ctx.textAlign = "right";
    ctx.fillText(`${chart.source || ""} ${where}`.trim(), WIDTH - PAD, base);
    ctx.textAlign = "left";

    return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  }

  const api = { wrap, layout, fileName };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window !== "undefined") window.RadarReport = api;
  if (typeof document === "undefined") return;

  const source = document.getElementById("rp-data");
  if (!source) return;
  let data = {};
  try { data = JSON.parse(source.textContent || "{}"); } catch (e) { return; }
  const charts = data.charts || {};
  const site = data.site || location.href.split("#")[0];
  const say = (id, text) => {
    const status = document.getElementById(`${id}-status`);
    if (status) status.textContent = text;
  };

  document.querySelectorAll("[data-png]").forEach((button) => {
    const id = button.dataset.png;
    if (!charts[id] || !HTMLCanvasElement.prototype.toBlob) return;
    button.hidden = false;
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const blob = await drawPng(charts[id], id, site);
        if (!blob) throw new Error("no image");
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = fileName(id);
        document.body.append(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
        say(id, "Image saved");
      } catch (e) {
        say(id, "Your browser could not make the image. The CSV has the same numbers.");
      } finally {
        button.disabled = false;
      }
    });
  });

  document.querySelectorAll("[data-link]").forEach((button) => {
    const id = button.dataset.link;
    button.hidden = false;
    button.addEventListener("click", async () => {
      const url = `${site}#${id}`;
      try {
        await navigator.clipboard.writeText(url);
        say(id, "Link copied");
      } catch (e) {
        history.replaceState(null, "", `#${id}`);
        say(id, "Copy the address from the address bar");
      }
    });
  });
})();
