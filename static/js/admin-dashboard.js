function mountSalesChart(dashboard, metric = "gross") {
  const data = dashboard.querySelector("#admin-sales-series");
  const plot = dashboard.querySelector("[data-sales-plot]");
  const canvas = plot?.querySelector("canvas");
  const context = canvas?.getContext("2d");
  if (!data || !context) return;

  const rows = JSON.parse(data.textContent);
  if (!rows.length) return;

  const controls = dashboard.querySelector("[data-chart-toggle]");
  const buttons = [...controls.querySelectorAll("button")];
  const reading = plot.querySelector("[data-chart-reading]");
  const label = {gross: "Gross paid", units: "Units sold", orders: "Orders"};
  const compact = new Intl.NumberFormat("en", {notation: "compact", maximumFractionDigits: 1});
  const number = new Intl.NumberFormat("en", {maximumFractionDigits: 2});
  let selected = rows.length - 1;
  let graph = {left: 0, width: 1};

  function format(value, formatter) {
    return (metric === "gross" ? "৳" : "") + formatter.format(value);
  }

  function draw() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const resolution = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * resolution);
    canvas.height = Math.round(height * resolution);
    context.scale(resolution, resolution);

    const values = rows.map(row => Number(row[metric]) || 0);
    const max = Math.max(1, ...values);
    const scale = 10 ** Math.floor(Math.log10(max / 4));
    const step = Math.max(1, Math.ceil(max / 4 / scale) * scale);
    const ceiling = 4 * step;
    const left = width < 420 ? 44 : 54;
    const right = 13;
    const top = 12;
    const bottom = height - 36;
    graph = {left, width: Math.max(1, width - left - right)};

    const y = value => bottom - (value / ceiling) * (bottom - top);
    const x = index => left + graph.width * (index + .5) / values.length;
    context.font = "12px DM Sans, sans-serif";
    context.textBaseline = "middle";
    context.textAlign = "right";

    for (let tick = 0; tick <= 4; tick++) {
      const at = y(tick * step);
      context.beginPath();
      context.moveTo(left, at);
      context.lineTo(width - right, at);
      context.strokeStyle = "#e4ded2";
      context.lineWidth = 1;
      context.stroke();
      context.fillStyle = "#57605a";
      context.fillText(format(tick * step, compact), left - 7, at);
    }

    if (metric === "gross") {
      context.beginPath();
      context.moveTo(x(0), bottom);
      values.forEach((value, index) => context.lineTo(x(index), y(value)));
      context.lineTo(x(values.length - 1), bottom);
      context.closePath();
      context.fillStyle = "#e7efe6";
      context.fill();
      context.beginPath();
      context.moveTo(x(0), y(values[0]));
      values.slice(1).forEach((value, index) => context.lineTo(x(index + 1), y(value)));
      context.strokeStyle = "#246454";
      context.lineWidth = 2.3;
      context.stroke();
      context.beginPath();
      context.arc(x(selected), y(values[selected]), 4.7, 0, 2 * Math.PI);
      context.fillStyle = "#143c36";
      context.fill();
    } else {
      const barWidth = Math.min(36, graph.width / rows.length * .66);
      values.forEach((value, index) => {
        context.fillStyle = index === selected ? "#143c36" : "#5e8f81";
        const barHeight = bottom - y(value);
        context.fillRect(x(index) - barWidth / 2, y(value), barWidth, barHeight);
      });
    }

    const ticks = Math.min(rows.length, width < 500 ? 4 : 7);
    const labelled = new Set(Array.from({length: ticks}, (_, index) =>
      Math.round(index * (rows.length - 1) / Math.max(1, ticks - 1))));
    context.textAlign = "center";
    context.fillStyle = "#57605a";
    for (const index of labelled) {
      const labelX = Math.max(left, Math.min(width - 35, x(index)));
      context.fillText(rows[index].label, labelX, height - 18);
    }
    const periodLabel = rows[selected].label + (rows[selected].partial ? " to date" : "");
    reading.textContent = `${periodLabel} · ${label[metric]} ${format(values[selected], number)}`;
  }

  function selectMetric(nextMetric) {
    metric = nextMetric;
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.series === metric)));
    draw();
  }

  buttons.forEach(button => button.addEventListener("click", () => selectMetric(button.dataset.series)));
  canvas.addEventListener("pointermove", event => {
    const relative = (event.clientX - canvas.getBoundingClientRect().left - graph.left) / graph.width;
    const next = Math.max(0, Math.min(rows.length - 1, Math.floor(relative * rows.length)));
    if (next !== selected) {
      selected = next;
      draw();
    }
  });
  plot.hidden = false;
  controls.hidden = false;
  selectMetric(metric);
  if ("ResizeObserver" in window) {
    const observer = new ResizeObserver(draw);
    observer.observe(plot);
    return () => observer.disconnect();
  }
  window.addEventListener("resize", draw);
  return () => window.removeEventListener("resize", draw);
}

function mountRestockFilters(dashboard) {
  const filters = dashboard.querySelector("[data-restock-filters]");
  if (!filters) return;

  const query = filters.querySelector("input");
  const segment = filters.querySelector("select");
  const count = filters.querySelector("[data-restock-count]");
  const empty = dashboard.querySelector("[data-restock-empty]");
  const rows = [...dashboard.querySelectorAll("[data-restock-segment]")];

  function filterRows() {
    const search = query.value.trim().toLocaleLowerCase();
    let matches = 0;
    for (const row of rows) {
      const product = row.querySelector("th a").textContent;
      const searchable = `${product} ${row.dataset.restockSku}`.toLocaleLowerCase();
      const inSegment = !segment.value || segment.value === row.dataset.restockSegment;
      row.hidden = !inSegment || !searchable.includes(search);
      if (!row.hidden) matches++;
    }
    empty.hidden = matches > 0;
    count.textContent = `${matches} ${matches === 1 ? "variant" : "variants"}`;
  }

  query.addEventListener("input", filterRows);
  segment.addEventListener("change", filterRows);
  filters.hidden = false;
  filterRows();
}

function restoreDashboardState(previous, next, params) {
  for (const disclosure of previous.querySelectorAll("details[open][id]")) {
    next.querySelector(`#${disclosure.id}`)?.setAttribute("open", "");
  }
  for (const field of next.querySelectorAll("[data-restock-filters] input, [data-restock-filters] select")) {
    const oldField = previous.querySelector(`#${field.id}`);
    if (oldField) {
      field.value = oldField.value;
      if (field.tagName === "SELECT" && field.selectedIndex < 0) field.selectedIndex = 0;
    }
  }
  for (const field of next.querySelectorAll(".dashboard-plan-filters input[type='number']")) {
    const oldField = previous.querySelector(`#${field.id}`);
    if (oldField && oldField.value !== oldField.defaultValue && oldField.value !== params.get(field.name)) {
      field.value = oldField.value;
    }
  }
}

let dashboard = document.querySelector("[data-admin-dashboard]");
const status = document.querySelector("[data-dashboard-status]");
let stopChart = mountSalesChart(dashboard);
let activeUpdate;
let statusTimer;
mountRestockFilters(dashboard);

async function refreshDashboard(form) {
  const url = new URL(form.action);
  url.search = activeUpdate?.url.search || window.location.search;
  for (const field of form.elements) {
    if (field.name && (field.type !== "hidden" || !url.searchParams.has(field.name))) {
      url.searchParams.set(field.name, field.value);
    }
  }

  activeUpdate?.controller.abort();
  const update = {url, controller: new AbortController()};
  activeUpdate = update;
  clearTimeout(statusTimer);
  dashboard.setAttribute("aria-busy", "true");
  status.textContent = "Updating dashboard…";

  try {
    const response = await fetch(url, {mode: "same-origin", cache: "no-store", signal: update.controller.signal});
    if (activeUpdate !== update) return;
    if (response.redirected) {
      window.location.assign(response.url);
      return;
    }
    if (!response.ok) throw new Error("Dashboard request failed");
    const page = await response.text();
    if (activeUpdate !== update) return;
    const next = new DOMParser().parseFromString(page, "text/html").querySelector("[data-admin-dashboard]");
    if (!next) throw new Error("Dashboard content is missing");

    const focused = document.activeElement;
    const focusId = dashboard.contains(focused) ? focused.id : "";
    const metric = dashboard.querySelector('[data-series][aria-pressed="true"]')?.dataset.series;
    restoreDashboardState(dashboard, next, url.searchParams);
    stopChart?.();
    dashboard.replaceWith(next);
    dashboard = next;
    stopChart = mountSalesChart(dashboard, metric);
    mountRestockFilters(dashboard);
    if (focusId) document.getElementById(focusId)?.focus({preventScroll: true});
    window.history.replaceState(window.history.state, "", url);
    status.textContent = "Dashboard updated.";
    statusTimer = setTimeout(() => { status.textContent = ""; }, 2200);
  } catch {
    if (activeUpdate === update) {
      status.textContent = "The dashboard couldn’t update. Try again.";
    }
  } finally {
    if (activeUpdate === update) {
      activeUpdate = null;
      dashboard.removeAttribute("aria-busy");
    }
  }
}

document.addEventListener("change", event => {
  if (event.target.matches("[data-dashboard-auto]")) event.target.form.requestSubmit();
});

document.addEventListener("submit", event => {
  if (!event.target.matches("[data-dashboard-form]")) return;
  event.preventDefault();
  refreshDashboard(event.target);
});
