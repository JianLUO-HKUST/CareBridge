const COUNT_HREF = {
  residents: hrefTable("residents"),
  intakes: hrefTable("intakes"),
  events: hrefTable("events"),
  daily_states: hrefSignals(),
  fact_clusters: hrefClusters({ kind: "fact" }),
  facts: hrefTable("facts"),
  trend_clusters: hrefClusters({ kind: "trend" }),
  trends: hrefTable("trends"),
  follow_ups: hrefTable("follow_ups"),
  evidence_link: hrefTable("evidence_link"),
  errors: hrefTable("errors"),
};

const COUNT_LABELS = {
  residents: "长者",
  intakes: "原文",
  events: "事件",
  daily_states: "日记忆",
  fact_clusters: "事实簇",
  facts: "事实",
  trend_clusters: "趋势簇",
  trends: "趋势",
  follow_ups: "跟进",
  evidence_link: "证据边",
  errors: "错误",
};

function renderOverview(data) {
  const root = document.getElementById("overview-root");
  const counts = data.counts || {};
  const residents = data.residents || [];

  const stats = Object.keys(COUNT_LABELS)
    .map((key) => {
      const n = counts[key] ?? 0;
      const href = COUNT_HREF[key] || "#";
      return `<a class="stat stat-link" href="${esc(href)}"><div class="n">${n}</div><div class="k">${COUNT_LABELS[key]}</div></a>`;
    })
    .join("");

  const meta = data.meta || {};
  const metaHtml = `
    <div class="meta-strip">
      <div class="item"><strong>流水线</strong>${esc(meta.pipeline || "—")}</div>
      <div class="item"><strong>状态</strong>${esc(meta.status || "—")}</div>
      <div class="item"><strong>数据源</strong>${esc(meta.source_data || "—")}</div>
      <div class="item"><strong>开始</strong>${esc(meta.started_at || "—")}</div>
      <div class="item"><strong>结束</strong>${esc(meta.finished_at || "—")}</div>
    </div>`;

  const trail = `
    <div class="panel trail-panel">
      <h3>从长者串起记忆</h3>
      <p class="lede" style="margin:0 0 0.85rem">点一位长者，可进关系图、证据簇或日信号；再在详情里继续跳转。</p>
      <div class="resident-trail">
        ${
          residents
            .map(
              (r) => `
          <div class="resident-card">
            <div class="title">${esc(r.label)}</div>
            <div class="sub">${esc(r.full_name)}${r.room ? ` · ${esc(r.room)}-${esc(r.bed || "")}` : ""}</div>
            ${jumpLinks([
              { href: hrefGraph({ residentId: r.resident_id }), label: "关系图" },
              { href: hrefClusters({ kind: "fact", residentId: r.resident_id }), label: "事实簇" },
              { href: hrefClusters({ kind: "trend", residentId: r.resident_id }), label: "趋势簇" },
              { href: hrefSignals({ residentId: r.resident_id }), label: "日信号" },
            ])}
          </div>`
            )
            .join("") || `<p class="muted">暂无名册</p>`
        }
      </div>
    </div>`;

  const pending = (data.pending_facts || [])
    .map((f) => {
      const toCluster = f.cluster_id
        ? hrefClusters({ kind: "fact", residentId: f.resident_id, clusterId: f.cluster_id })
        : hrefClusters({ kind: "fact", residentId: f.resident_id });
      return `<li class="clickable-row">
        <a href="${esc(toCluster)}">
          <strong>${esc(f.label)}</strong> · ${esc(f.predicate)} = ${esc(f.value)}
          <div class="excerpt">${esc(f.status)} · conf ${esc(f.confidence)} · 打开证据簇 →</div>
        </a>
        ${jumpLinks([
          { href: hrefGraph({ residentId: f.resident_id }), label: "关系图" },
          { href: hrefTable("facts", f.memory_id), label: "表行" },
        ])}
      </li>`;
    })
    .join("") || "<li class='muted'>无待审候选</li>";

  const followUps = (data.open_follow_ups || [])
    .map(
      (f) => `<li class="clickable-row">
        <a href="${esc(hrefGraph({ residentId: f.resident_id }))}">
          <strong>${esc(f.label)}</strong> · ${esc(f.title)}
          <div class="excerpt">${esc(f.priority)} · ${esc(f.status)} · 到期 ${esc(f.due_date || "—")} · 看关系图 →</div>
        </a>
        ${jumpLinks([
          { href: hrefSignals({ residentId: f.resident_id }), label: "日信号" },
          { href: hrefTable("follow_ups", f.follow_up_id), label: "表行" },
        ])}
      </li>`
    )
    .join("") || "<li class='muted'>无开放跟进</li>";

  root.innerHTML = `
    <div class="stat-grid">${stats}</div>
    ${metaHtml}
    ${trail}
    <div class="chart-wrap">
      <div class="chart-head">
        <h3 style="margin:0;font-family:var(--font-display)">按日事件量</h3>
        <a class="jump" href="${hrefTable("events")}">打开事件表</a>
      </div>
      <canvas id="events-chart" height="90"></canvas>
    </div>
    <div class="two-col">
      <div class="panel"><h3>待审 Fact</h3><ul class="compact-list">${pending}</ul></div>
      <div class="panel"><h3>开放 Follow-up</h3><ul class="compact-list">${followUps}</ul></div>
    </div>
    <div class="panel">
      <h3>也可从 Prompt / 表出发</h3>
      ${jumpLinks([
        { href: hrefPrompts(), label: "Prompt 一览" },
        { href: hrefPrompts("event_extract"), label: "Event Prompt" },
        { href: hrefPrompts("fact_generate"), label: "Fact Prompt" },
        { href: hrefTable("evidence_link"), label: "证据链表" },
      ])}
    </div>
  `;

  const series = data.events_by_day || [];
  const ctx = document.getElementById("events-chart");
  if (ctx && window.Chart) {
    new Chart(ctx, {
      type: "line",
      data: {
        labels: series.map((r) => r.day),
        datasets: [
          {
            label: "事件数",
            data: series.map((r) => r.count),
            borderColor: "#0b6e8a",
            backgroundColor: "rgba(11,110,138,0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 2,
          },
        ],
      },
      options: {
        responsive: true,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { maxTicksLimit: 10, color: "#5c717a" }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { precision: 0, color: "#5c717a" }, grid: { color: "rgba(26,43,51,0.06)" } },
        },
        onClick: (_evt, elements) => {
          if (!elements.length) return;
          const day = series[elements[0].index]?.day;
          if (day) location.href = hrefSignals({ from: day, to: day });
        },
      },
    });
  }
}

fetchJson("/api/overview")
  .then(renderOverview)
  .catch((err) => {
    document.getElementById("overview-root").innerHTML = `<p class="muted">加载失败：${esc(err.message)}</p>`;
  });
