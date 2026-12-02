/** Shared helpers for dashboard deep-links and cross-page jumps. */

const DASHBOARD_BASE = String(window.CAREMEMORY_DASHBOARD_BASE || "").replace(/\/$/, "");

function dashboardUrl(path = "/") {
  const value = String(path || "/");
  if (/^https?:\/\//.test(value) || !DASHBOARD_BASE) return value;
  if (value === DASHBOARD_BASE || value.startsWith(`${DASHBOARD_BASE}/`)) return value;
  return `${DASHBOARD_BASE}/${value.replace(/^\//, "")}`;
}

async function fetchJson(url) {
  const res = await fetch(dashboardUrl(url));
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function qs(params) {
  const sp = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

function hrefClusters({ kind = "fact", residentId, clusterId } = {}) {
  return dashboardUrl(`/clusters${qs({ kind, resident_id: residentId, cluster_id: clusterId })}`);
}

function hrefGraph({ residentId } = {}) {
  return dashboardUrl(`/graph${qs({ resident_id: residentId })}`);
}

function hrefSignals({ residentId, date, from, to } = {}) {
  return dashboardUrl(`/signals${qs({ resident_id: residentId, date, from, to })}`);
}

function hrefTable(table, search) {
  return dashboardUrl(`/t/${encodeURIComponent(table)}${qs({ q: search })}`);
}

function hrefPrompts(promptId) {
  return dashboardUrl(`/prompts${qs({ id: promptId })}`);
}

function hrefOverview() {
  return dashboardUrl("/");
}

function readParams() {
  return Object.fromEntries(new URLSearchParams(location.search).entries());
}

/** Compact jump chips used in detail panels. */
function jumpLinks(items) {
  return `<div class="jump-row">${items
    .filter(Boolean)
    .map((it) => `<a class="jump" href="${esc(it.href)}">${esc(it.label)}</a>`)
    .join("")}</div>`;
}
