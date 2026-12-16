// Port Disruption Monitor page. Reads data/ports.json and data/<portid>.json.
(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const W = 1040, H = 260, M = { top: 12, right: 16, bottom: 34, left: 44 };
  const state = { range: "104", ports: [], series: {} };
  const tooltip = document.getElementById("tooltip");

  const fmtDate = (iso) => {
    const d = new Date(iso + "T00:00:00Z");
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  };
  const el = (tag, attrs = {}, text) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const svg = (tag, attrs = {}) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    return node;
  };

  const BADGES = {
    "normal": { cls: "normal", icon: "●", text: "Normal" },
    "unusual activity": { cls: "low", icon: "▼", text: "Unusual activity" },
    "likely closure": { cls: "closure", icon: "■", text: "Likely closure" },
    "not enough variation": { cls: "quiet", icon: "○", text: "Not enough variation" },
    "no baseline yet": { cls: "quiet", icon: "○", text: "Not enough history" },
  };

  function badgeFor(latest) {
    let b = BADGES[latest.label] || BADGES["normal"];
    if (latest.label === "unusual activity" && latest.status === "unusually high") {
      b = { cls: "high", icon: "▲", text: "Unusual activity (high)" };
    } else if (latest.label === "unusual activity") {
      b = { ...b, text: "Unusual activity (low)" };
    }
    const span = el("span", { class: "badge " + b.cls });
    span.append(el("span", { "aria-hidden": "true" }, b.icon), document.createTextNode(b.text));
    return span;
  }

  function triangle(x, y, up, size = 6) {
    const h = size * 1.15;
    return up
      ? `M${x},${y - h} L${x + size},${y + h * 0.6} L${x - size},${y + h * 0.6} Z`
      : `M${x},${y + h} L${x + size},${y - h * 0.6} L${x - size},${y - h * 0.6} Z`;
  }

  // A tick step of 1, 2 or 5 x 10^n that gives about 4 whole-number gridlines.
  function niceStep(max) {
    const raw = Math.max(1, max / 4);
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    const n = raw / p;
    return Math.max(1, (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p);
  }

  function drawChart(container, data) {
    container.replaceChildren();
    let weeks = data.weeks;
    if (state.range !== "all") weeks = weeks.slice(-Number(state.range));
    if (!weeks.length) return;
    const t0 = Date.parse(weeks[0].week_ending), t1 = Date.parse(weeks[weeks.length - 1].week_ending);
    const closures = data.closure_days.filter((c) => {
      const t = Date.parse(c.date);
      return t >= t0 - 6 * 864e5 && t <= t1;
    });
    const dataMax = Math.max(...weeks.map((w) => Math.max(w.calls, w.upper ?? 0))) * 1.05;
    const step = niceStep(dataMax);
    const yMax = Math.ceil(dataMax / step) * step;
    const x = (iso) => M.left + ((Date.parse(iso) - t0) / Math.max(1, t1 - t0)) * (W - M.left - M.right);
    const y = (v) => H - M.bottom - (v / yMax) * (H - M.top - M.bottom);

    const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "chart", role: "img",
      "aria-label": `${data.name}: weekly port calls with the usual range and flagged weeks. Numbers are in the table below.` });

    // Grid and y axis
    const grid = svg("g", { class: "grid" }), axis = svg("g", { class: "axis" });
    for (let v = 0; v <= yMax; v += step) {
      grid.append(svg("line", { x1: M.left, x2: W - M.right, y1: y(v), y2: y(v) }));
      const t = svg("text", { x: M.left - 8, y: y(v) + 4, "text-anchor": "end" });
      t.textContent = Math.round(v);
      axis.append(t);
    }
    // x axis: one label per year (or per quarter for short ranges)
    const startYear = new Date(t0).getUTCFullYear(), endYear = new Date(t1).getUTCFullYear();
    const quarterly = endYear - startYear < 3;
    for (let yr = startYear; yr <= endYear + 1; yr++) {
      for (const m of quarterly ? [0, 3, 6, 9] : [0]) {
        const iso = `${yr}-${String(m + 1).padStart(2, "0")}-01`;
        const ts = Date.parse(iso);
        if (ts < t0 || ts > t1) continue;
        const t = svg("text", { x: x(iso), y: H - M.bottom + 18, "text-anchor": "middle" });
        t.textContent = quarterly ? new Date(ts).toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" }) : String(yr);
        axis.append(t);
      }
    }
    root.append(grid);

    // Usual range band
    const banded = weeks.filter((w) => w.upper !== null && w.lower !== null);
    if (banded.length) {
      const top = banded.map((w) => `${x(w.week_ending)},${y(w.upper)}`);
      const bottom = banded.slice().reverse().map((w) => `${x(w.week_ending)},${y(Math.max(0, w.lower))}`);
      root.append(svg("path", { class: "band", d: `M${top.join(" L")} L${bottom.join(" L")} Z` }));
    }
    // Weekly calls line
    root.append(svg("path", { class: "line", d: "M" + weeks.map((w) => `${x(w.week_ending)},${y(w.calls)}`).join(" L") }));

    // Flagged weeks
    for (const w of weeks.filter((w) => w.flagged)) {
      const up = w.status === "unusually high";
      const cx = x(w.week_ending), cy = y(w.calls);
      if (w.weather_linked) root.append(svg("circle", { class: "weather-ring", cx, cy, r: 10 }));
      root.append(svg("path", { class: up ? "flag-high" : "flag-low", d: triangle(cx, cy, up) }));
    }
    // Likely-closure days as ticks above the baseline
    for (const c of closures) {
      const cx = x(c.date);
      root.append(svg("line", { class: "closure-tick", x1: cx, x2: cx, y1: H - M.bottom, y2: H - M.bottom - 12 }));
    }
    root.append(axis);

    // Crosshair + tooltip
    const cross = svg("line", { class: "crosshair", y1: M.top, y2: H - M.bottom, visibility: "hidden" });
    const dot = svg("circle", { class: "focus-dot", r: 5, visibility: "hidden" });
    const hit = svg("rect", { x: M.left, y: 0, width: W - M.left - M.right, height: H, fill: "transparent", tabindex: "0" });
    root.append(cross, dot, hit);

    const show = (i, clientX, clientY) => {
      const w = weeks[i];
      const cx = x(w.week_ending);
      cross.setAttribute("x1", cx); cross.setAttribute("x2", cx); cross.setAttribute("visibility", "visible");
      dot.setAttribute("cx", cx); dot.setAttribute("cy", y(w.calls)); dot.setAttribute("visibility", "visible");
      const start = new Date(Date.parse(w.week_ending) - 6 * 864e5).toISOString().slice(0, 10);
      const dayFlags = closures.filter((c) => c.date >= start && c.date <= w.week_ending);
      tooltip.replaceChildren();
      tooltip.append(el("strong", {}, `${w.calls} port calls`), el("br"),
        el("span", { class: "muted" }, `Week to ${fmtDate(w.week_ending)}`), el("br"));
      if (w.upper !== null) tooltip.append(el("span", {}, `Usual range ${Math.max(0, Math.round(w.lower))} to ${Math.round(w.upper)}`), el("br"));
      tooltip.append(el("span", {}, w.flagged ? `${w.status === "unusually high" ? "▲" : "▼"} ${w.status[0].toUpperCase() + w.status.slice(1)}` : w.status === "normal" ? "Normal" : w.status));
      if (dayFlags.length) tooltip.append(el("br"), el("span", {}, `■ Likely closure: ${dayFlags.map((c) => fmtDate(c.date)).join(", ")}`));
      const reason = w.reason || (dayFlags.find((c) => c.reason) || {}).reason;
      if (reason && (w.flagged || dayFlags.length)) tooltip.append(el("br"), el("span", { class: "muted" }, `◎ ${reason}`));
      tooltip.hidden = false;
      const r = tooltip.getBoundingClientRect();
      tooltip.style.left = Math.min(window.innerWidth - r.width - 8, clientX + 14) + "px";
      tooltip.style.top = Math.max(8, clientY - r.height - 12) + "px";
    };
    const hide = () => { tooltip.hidden = true; cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
    const indexAt = (clientX) => {
      const box = root.getBoundingClientRect();
      const px = ((clientX - box.left) / box.width) * W;
      let best = 0, bestD = Infinity;
      weeks.forEach((w, i) => { const d = Math.abs(x(w.week_ending) - px); if (d < bestD) { bestD = d; best = i; } });
      return best;
    };
    let kbIndex = weeks.length - 1;
    hit.addEventListener("pointermove", (e) => show(indexAt(e.clientX), e.clientX, e.clientY));
    hit.addEventListener("pointerleave", hide);
    hit.addEventListener("focus", () => { const b = root.getBoundingClientRect(); show(kbIndex, b.left + (x(weeks[kbIndex].week_ending) / W) * b.width, b.top + 40); });
    hit.addEventListener("blur", hide);
    hit.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      kbIndex = Math.max(0, Math.min(weeks.length - 1, kbIndex + (e.key === "ArrowRight" ? 1 : -1)));
      const b = root.getBoundingClientRect();
      show(kbIndex, b.left + (x(weeks[kbIndex].week_ending) / W) * b.width, b.top + 40);
    });
    container.append(root, legend(closures.length > 0));
    container.append(tableView(weeks, closures));
  }

  function legendSwatch(kind) {
    const s = svg("svg", { width: 22, height: 14, viewBox: "0 0 22 14", "aria-hidden": "true" });
    if (kind === "line") s.append(svg("line", { x1: 1, x2: 21, y1: 7, y2: 7, stroke: "var(--series-1)", "stroke-width": 2 }));
    if (kind === "band") s.append(svg("rect", { x: 1, y: 2, width: 20, height: 10, fill: "var(--band)" }));
    if (kind === "low") s.append(svg("path", { d: triangle(11, 7, false, 5), fill: "var(--low)" }));
    if (kind === "high") s.append(svg("path", { d: triangle(11, 7, true, 5), fill: "var(--high)" }));
    if (kind === "weather") s.append(svg("circle", { cx: 11, cy: 7, r: 5.5, fill: "none", stroke: "var(--text-primary)", "stroke-width": 1.5 }));
    if (kind === "closure") s.append(svg("line", { x1: 11, x2: 11, y1: 1, y2: 13, stroke: "var(--closure)", "stroke-width": 2 }));
    return s;
  }

  function legend(hasClosures) {
    const ul = el("ul", { class: "legend" });
    const items = [["line", "Weekly port calls"], ["band", "Usual range"], ["low", "Unusually low week"],
      ["high", "Unusually high week"], ["weather", "Weather-linked"]];
    if (hasClosures) items.push(["closure", "Likely-closure day"]);
    for (const [k, label] of items) {
      const li = el("li"); li.append(legendSwatch(k), document.createTextNode(label)); ul.append(li);
    }
    return ul;
  }

  function tableView(weeks, closures) {
    const det = el("details", { class: "table-view" });
    const flagged = weeks.filter((w) => w.flagged);
    det.append(el("summary", {}, `Show the numbers: ${flagged.length} flagged weeks and ${closures.length} likely-closure days in this range`));
    const table = el("table");
    const head = el("tr");
    for (const [h, cls] of [["Period", ""], ["Port calls", "num"], ["Usual range", "num"], ["Flag", ""], ["Reason", ""]]) head.append(el("th", { class: cls }, h));
    const thead = el("thead");
    thead.append(head);
    table.append(thead);
    const body = el("tbody");
    const rows = [
      ...flagged.map((w) => ({ sort: w.week_ending, period: `Week to ${fmtDate(w.week_ending)}`, calls: w.calls,
        range: w.upper === null ? "" : `${Math.max(0, Math.round(w.lower))}–${Math.round(w.upper)}`,
        flag: w.status[0].toUpperCase() + w.status.slice(1), reason: w.reason || "" })),
      ...closures.map((c) => ({ sort: c.date, period: fmtDate(c.date), calls: c.calls,
        range: `≤ ${Math.round(c.threshold * 10) / 10} counts as closure`, flag: "Likely closure", reason: c.reason || "" })),
    ].sort((a, b) => (a.sort < b.sort ? 1 : -1));
    for (const r of rows) {
      const tr = el("tr");
      tr.append(el("td", {}, r.period), el("td", { class: "num" }, String(r.calls)), el("td", { class: "num" }, r.range),
        el("td", {}, r.flag), el("td", {}, r.reason || "No weather reason found"));
      body.append(tr);
    }
    table.append(body);
    det.append(table);
    return det;
  }

  function renderPort(port) {
    const latest = port.latest;
    const card = el("article", { class: "port", id: port.portid, "aria-labelledby": port.portid + "-name" });
    const head = el("div", { class: "port-head" });
    head.append(el("h2", { id: port.portid + "-name" }, port.name), badgeFor(latest));
    if (latest.weather_linked) {
      const wb = el("span", { class: "badge weather" });
      wb.append(el("span", { "aria-hidden": "true" }, "◎"), document.createTextNode("Weather-linked"));
      head.append(wb);
    }
    card.append(head, el("p", { class: "summary" }, latest.summary));
    const counts = [`${latest.calls} port calls in the week to ${fmtDate(latest.week_ending)}`];
    if (latest.usual_range) counts.push(`usual range ${latest.usual_range[0]} to ${latest.usual_range[1]}`);
    if (latest.baseline_median !== null) counts.push(`12-week median ${Math.round(latest.baseline_median)}`);
    card.append(el("p", { class: "meta" }, `Counts: ${counts.join(" · ")}. Data to ${fmtDate(state.dataDate)}; estimates.`));
    const chart = el("div", { class: "chart-wrap" }, "Loading chart…");
    card.append(chart);
    return { card, chart };
  }

  async function load() {
    const res = await fetch("data/ports.json", { cache: "no-cache" });
    if (!res.ok) throw new Error("Could not load data/ports.json");
    const overview = await res.json();
    state.dataDate = overview.data_date;
    state.ports = overview.ports;

    const fresh = document.getElementById("freshness");
    fresh.replaceChildren(document.createTextNode("Newest data: "), el("strong", {}, fmtDate(overview.data_date)),
      document.createTextNode(` · checked ${fmtDate(overview.health.last_successful_refresh)} · ${overview.estimate_note}`));
    document.getElementById("credit").textContent = overview.credit;

    const main = document.getElementById("ports");
    main.replaceChildren();
    const charts = [];
    for (const port of overview.ports) {
      const { card, chart } = renderPort(port);
      main.append(card);
      charts.push([port.portid, chart]);
    }
    await Promise.all(charts.map(async ([pid, container]) => {
      const r = await fetch(`data/${pid}.json`, { cache: "no-cache" });
      state.series[pid] = { data: await r.json(), container };
      drawChart(container, state.series[pid].data);
    }));
  }

  document.querySelectorAll(".controls button").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.range = btn.dataset.range;
      document.querySelectorAll(".controls button").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      for (const { data, container } of Object.values(state.series)) drawChart(container, data);
    });
  });

  load().catch((err) => {
    document.getElementById("freshness").textContent = "The data could not be loaded. " + err.message;
  });
})();
