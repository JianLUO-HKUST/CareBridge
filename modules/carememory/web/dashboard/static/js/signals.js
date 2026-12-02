let chart = null;
let state = { residentId: "", from: "", to: "", date: "", days: [], selected: null };

function initFromUrl() {
  const p = readParams();
  if (p.resident_id) state.residentId = p.resident_id;
  if (p.from) state.from = p.from;
  if (p.to) state.to = p.to;
  if (p.date) {
    state.date = p.date;
    if (!state.from) state.from = p.date;
    if (!state.to) state.to = p.date;
  }
}

function syncUrl() {
  history.replaceState(
    null,
    "",
    hrefSignals({
      residentId: state.residentId,
      date: state.date,
      from: state.from,
      to: state.to,
    })
  );
}

function toolbarHtml(residents) {
  const opts = [`<option value="">全部长者</option>`].concat(
    (residents || []).map(
      (r) =>
        `<option value="${esc(r.resident_id)}" ${r.resident_id === state.residentId ? "selected" : ""}>${esc(r.label)}</option>`
    )
  );
  return `
    <select id="signal-resident">${opts.join("")}</select>
    <label>从 <input type="date" id="signal-from" value="${esc(state.from)}"></label>
    <label>到 <input type="date" id="signal-to" value="${esc(state.to)}"></label>
    <button type="button" id="signal-apply">应用</button>
    ${
      state.residentId
        ? jumpLinks([
            { href: hrefGraph({ residentId: state.residentId }), label: "关系图" },
            { href: hrefClusters({ kind: "fact", residentId: state.residentId }), label: "事实簇" },
            { href: hrefClusters({ kind: "trend", residentId: state.residentId }), label: "趋势簇" },
          ])
        : jumpLinks([{ href: "/", label: "回概览选长者" }])
    }
  `;
}

function bindToolbar() {
  document.getElementById("signal-apply").addEventListener("click", () => {
    state.residentId = document.getElementById("signal-resident").value;
    state.from = document.getElementById("signal-from").value;
    state.to = document.getElementById("signal-to").value;
    state.selected = null;
    state.date = "";
    syncUrl();
    loadSignals();
  });
}

function renderChart(series) {
  const ctx = document.getElementById("signal-chart");
  if (!ctx || !window.Chart) return;
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type: "line",
    data: {
      labels: series.map((r) => r.date),
      datasets: [
        {
          label: "concerning",
          data: series.map((r) => r.concerning || 0),
          borderColor: "#b5473a",
          backgroundColor: "rgba(181,71,58,0.08)",
          tension: 0.3,
          fill: false,
          pointRadius: 2,
        },
        {
          label: "positive",
          data: series.map((r) => r.positive || 0),
          borderColor: "#2a7a5a",
          tension: 0.3,
          fill: false,
          pointRadius: 2,
        },
        {
          label: "care_gap",
          data: series.map((r) => r.care_gap || 0),
          borderColor: "#9a6b2f",
          tension: 0.3,
          fill: false,
          pointRadius: 2,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } } },
      scales: {
        x: { ticks: { maxTicksLimit: 12, color: "#5c717a" }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { precision: 0, color: "#5c717a" }, grid: { color: "rgba(26,43,51,0.06)" } },
      },
      onClick: (_evt, elements) => {
        if (!elements.length) return;
        const day = series[elements[0].index]?.date;
        if (!day) return;
        const match = state.days.find((d) => d.date === day && (!state.residentId || d.resident_id === state.residentId));
        if (match) {
          state.selected = match.state_id;
          state.date = day;
          syncUrl();
          renderDays();
          renderDetail(match);
        }
      },
    },
  });
}

function renderDays() {
  const el = document.getElementById("signal-days");
  if (!state.days.length) {
    el.innerHTML = `<p class="muted" style="padding:0.75rem">暂无日记忆</p>`;
    return;
  }
  el.innerHTML = state.days
    .map((d) => {
      const active = state.selected === d.state_id ? "active" : "";
      const n = (d.signals || []).length;
      return `
        <button type="button" class="list-item ${active}" data-id="${esc(d.state_id)}">
          <div class="title">${esc(d.date)} · ${esc(d.label)}</div>
          <div class="sub">${n} 项信号</div>
        </button>`;
    })
    .join("");
  el.querySelectorAll(".list-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selected = btn.dataset.id;
      const day = state.days.find((d) => d.state_id === btn.dataset.id);
      state.date = day?.date || "";
      syncUrl();
      renderDays();
      renderDetail(day);
    });
  });
}

function renderDetail(day) {
  const el = document.getElementById("signal-detail");
  if (!day) {
    el.innerHTML = `<p class="muted">选择某一天查看汇总。</p>`;
    return;
  }
  const sigs = (day.signals || [])
    .map((s) => `<span class="chip ${esc(s.polarity)}">${esc(s.dimension)} / ${esc(s.polarity)}</span>`)
    .join(" ") || `<span class="muted">无非中性信号</span>`;
  el.innerHTML = `
    <h3 style="margin-top:0;font-family:var(--font-display)">${esc(day.date)}</h3>
    <p class="lede" style="margin:0">${esc(day.label)}</p>
    ${jumpLinks([
      { href: hrefGraph({ residentId: day.resident_id }), label: "关系图" },
      { href: hrefClusters({ kind: "trend", residentId: day.resident_id }), label: "趋势簇" },
      { href: hrefClusters({ kind: "fact", residentId: day.resident_id }), label: "事实簇" },
      { href: hrefTable("daily_states", day.state_id), label: "日记忆表" },
    ])}
    <div style="margin-top:0.85rem">${sigs}</div>
    <h3 style="margin-top:1.1rem;font-family:var(--font-display)">当日总结</h3>
    <p>${esc(day.summary_text || "（无 summary_text）")}</p>
  `;
}

async function loadSignals() {
  const qsParams = new URLSearchParams();
  if (state.residentId) qsParams.set("resident_id", state.residentId);
  if (state.from) qsParams.set("from", state.from);
  if (state.to) qsParams.set("to", state.to);
  const data = await fetchJson(`/api/signals?${qsParams}`);
  state.days = data.days || [];
  document.getElementById("signal-toolbar").innerHTML = toolbarHtml(data.residents);
  bindToolbar();
  renderChart(data.series || []);
  if (!state.selected && state.date) {
    const match = state.days.find((d) => d.date === state.date);
    if (match) state.selected = match.state_id;
  }
  renderDays();
  if (state.selected) {
    const day = state.days.find((d) => d.state_id === state.selected);
    renderDetail(day);
  }
  syncUrl();
}

initFromUrl();
loadSignals().catch((err) => {
  document.getElementById("signal-days").innerHTML = `<p class="muted">加载失败：${esc(err.message)}</p>`;
});
