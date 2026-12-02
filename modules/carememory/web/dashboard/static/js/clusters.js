let state = { kind: "fact", residentId: "", clusters: [], selected: null };

function initFromUrl() {
  const p = readParams();
  if (p.kind === "trend" || p.kind === "fact") state.kind = p.kind;
  if (p.resident_id) state.residentId = p.resident_id;
  if (p.cluster_id) state.selected = p.cluster_id;
}

function syncUrl() {
  const url = hrefClusters({
    kind: state.kind,
    residentId: state.residentId,
    clusterId: state.selected,
  });
  history.replaceState(null, "", url);
}

function toolbarHtml(residents) {
  const opts = [`<option value="">全部长者</option>`].concat(
    (residents || []).map(
      (r) =>
        `<option value="${esc(r.resident_id)}" ${r.resident_id === state.residentId ? "selected" : ""}>${esc(r.label)}</option>`
    )
  );
  return `
    <div class="seg">
      <button type="button" data-kind="fact" class="${state.kind === "fact" ? "on" : ""}">Fact 簇</button>
      <button type="button" data-kind="trend" class="${state.kind === "trend" ? "on" : ""}">Trend 簇</button>
    </div>
    <select id="cluster-resident">${opts.join("")}</select>
    ${
      state.residentId
        ? jumpLinks([
            { href: hrefGraph({ residentId: state.residentId }), label: "这位长者的关系图" },
            { href: hrefSignals({ residentId: state.residentId }), label: "日信号" },
          ])
        : ""
    }
  `;
}

function renderList() {
  const el = document.getElementById("cluster-list");
  if (!state.clusters.length) {
    el.innerHTML = `<p class="muted" style="padding:0.75rem">暂无证据簇</p>`;
    return;
  }
  el.innerHTML = state.clusters
    .map((c) => {
      const active = state.selected === c.cluster_id ? "active" : "";
      const span = c.first_date && c.last_date ? `${c.first_date} → ${c.last_date}` : "—";
      return `
        <button type="button" class="list-item ${active}" data-id="${esc(c.cluster_id)}">
          <div class="title">${esc(c.title || c.cluster_id)}</div>
          <div class="sub">${esc(c.label)} · support ${esc(c.support_count)} · ${esc(span)}
            · <span class="chip">${esc(c.status)}</span>
            ${c.role && c.role !== "none" ? `<span class="chip">${esc(c.role)}</span>` : ""}
          </div>
        </button>`;
    })
    .join("");

  el.querySelectorAll(".list-item").forEach((btn) => {
    btn.addEventListener("click", () => loadDetail(btn.dataset.id));
  });
}

function renderDetail(detail) {
  const el = document.getElementById("cluster-detail");
  const c = detail.cluster || {};
  const rid = c.resident_id;
  const conclusion = detail.conclusion;
  let conclusionHtml = `<p class="muted">尚未生成结论</p>`;
  if (conclusion) {
    if (state.kind === "fact") {
      conclusionHtml = `
        <div class="conclusion">
          <strong>${esc(conclusion.predicate)} = ${esc(conclusion.value)}</strong>
          <div class="excerpt">status ${esc(conclusion.status)} · conf ${esc(conclusion.confidence)}
            · ${esc(conclusion.valid_from)} → ${esc(conclusion.valid_to || "…")}</div>
          ${jumpLinks([
            { href: hrefTable("facts", conclusion.memory_id), label: "在事实表中查看" },
            { href: hrefGraph({ residentId: rid }), label: "关系图中的事实" },
          ])}
        </div>`;
    } else {
      conclusionHtml = `
        <div class="conclusion">
          <strong>${esc(conclusion.dimension)} · ${esc(conclusion.direction)}</strong>
          <div class="excerpt">${esc(conclusion.content || "")}</div>
          <div class="excerpt">status ${esc(conclusion.status)} · severity ${esc(conclusion.severity)}</div>
          ${jumpLinks([
            { href: hrefTable("trends", conclusion.memory_id), label: "在趋势表中查看" },
            { href: hrefSignals({ residentId: rid }), label: "相关日信号" },
          ])}
        </div>`;
    }
  }

  let absorbed = "";
  if (detail.absorbed_into) {
    const a = detail.absorbed_into;
    absorbed = `<p class="excerpt">已吸收进
      <a href="${esc(hrefClusters({ kind: state.kind, residentId: rid, clusterId: a.cluster_id }))}">
        簇 ${esc(a.cluster_id.slice(0, 8))}…（${esc(a.predicate)} = ${esc(a.value)}）
      </a>
    </p>`;
  }

  const chain = (detail.chain || [])
    .map((day) => {
      const events = (day.events || [])
        .map(
          (ev) =>
            `<div class="excerpt">· ${esc(ev.source_excerpt || ev.predicate || "")}
             ${ev.polarity ? `<span class="chip ${esc(ev.polarity)}">${esc(ev.polarity)}</span>` : ""}
             <a class="inline-jump" href="${esc(hrefTable("events", ev.memory_id))}">表</a>
            </div>`
        )
        .join("");
      const states = (day.states || [])
        .map((st) => {
          const sigs = (st.signals || [])
            .map((s) => `<span class="chip ${esc(s.polarity)}">${esc(s.dimension)}/${esc(s.polarity)}</span>`)
            .join(" ");
          return `<div class="excerpt">${esc(st.summary_text || "日记忆")}<div>${sigs}</div></div>`;
        })
        .join("");
      return `
        <div class="chain-day">
          <div class="date">
            <a href="${esc(hrefSignals({ residentId: rid, date: day.date, from: day.date, to: day.date }))}">${esc(day.date)}</a>
          </div>
          ${events || states || `<div class="excerpt muted">无成员详情</div>`}
        </div>`;
    })
    .join("");

  el.innerHTML = `
    <h3 style="margin-top:0;font-family:var(--font-display)">${esc(c.title || c.predicate || c.dimension || "簇")}</h3>
    <p class="lede" style="margin:0">${esc(c.label)} · support ${esc(c.support_count)} · ${esc(c.status)} / ${esc(c.role)}</p>
    ${jumpLinks([
      { href: hrefGraph({ residentId: rid }), label: "关系图" },
      { href: hrefSignals({ residentId: rid }), label: "日信号" },
      {
        href: hrefTable(state.kind === "fact" ? "fact_clusters" : "trend_clusters", c.cluster_id),
        label: "簇表行",
      },
      { href: hrefPrompts(state.kind === "fact" ? "fact_generate" : "trend_generate"), label: "相关 Prompt" },
    ])}
    ${absorbed}
    <h3 style="margin-top:1.25rem;font-family:var(--font-display)">时间链条</h3>
    <p class="excerpt muted">点击日期可跳到该日信号汇总</p>
    <div class="chain">${chain || `<p class="muted">无日期成员</p>`}</div>
    <h3 style="margin-top:1.25rem;font-family:var(--font-display)">关联结论</h3>
    ${conclusionHtml}
  `;
  el.classList.add("fade-in");
}

async function loadDetail(clusterId) {
  state.selected = clusterId;
  syncUrl();
  renderList();
  const detail = await fetchJson(`/api/cluster/${state.kind}/${encodeURIComponent(clusterId)}`);
  renderDetail(detail);
}

async function loadClusters() {
  const qsParams = new URLSearchParams({ kind: state.kind });
  if (state.residentId) qsParams.set("resident_id", state.residentId);
  const data = await fetchJson(`/api/clusters?${qsParams}`);
  state.clusters = data.clusters || [];
  document.getElementById("cluster-toolbar").innerHTML = toolbarHtml(data.residents);
  document.querySelectorAll("[data-kind]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.kind = btn.dataset.kind;
      state.selected = null;
      syncUrl();
      document.getElementById("cluster-detail").innerHTML = `<p class="muted">选择左侧一个证据簇。</p>`;
      loadClusters();
    });
  });
  document.getElementById("cluster-resident").addEventListener("change", (e) => {
    state.residentId = e.target.value;
    state.selected = null;
    syncUrl();
    loadClusters();
  });
  renderList();
  syncUrl();
  if (state.selected && state.clusters.some((c) => c.cluster_id === state.selected)) {
    await loadDetail(state.selected);
  } else if (state.selected) {
    document.getElementById("cluster-detail").innerHTML = `<p class="muted">未找到指定证据簇，请从左侧选择。</p>`;
    state.selected = null;
    syncUrl();
  }
}

initFromUrl();
loadClusters().catch((err) => {
  document.getElementById("cluster-list").innerHTML = `<p class="muted">加载失败：${esc(err.message)}</p>`;
});
