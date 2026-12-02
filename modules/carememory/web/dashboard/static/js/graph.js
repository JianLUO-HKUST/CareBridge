const COLORS = {
  resident: "#0b6e8a",
  event: "#5b7c99",
  fact: "#2a7a5a",
};

const KIND_ZH = {
  resident: "长者",
  event: "事件",
  fact: "事实",
};

let network = null;
let state = { residentId: "" };

function initFromUrl() {
  const p = readParams();
  if (p.resident_id) state.residentId = p.resident_id;
}

function syncUrl() {
  history.replaceState(null, "", hrefGraph({ residentId: state.residentId }));
}

function renderToolbar(residents) {
  const opts = (residents || [])
    .map(
      (r) =>
        `<option value="${esc(r.resident_id)}" ${r.resident_id === state.residentId ? "selected" : ""}>${esc(r.label)}</option>`
    )
    .join("");
  document.getElementById("graph-toolbar").innerHTML = `
    <label>长者
      <select id="graph-resident">${opts || `<option value="">无长者</option>`}</select>
    </label>
    <span class="legend">
      <span class="leg-dot" style="background:#0b6e8a"></span>长者
      <span class="leg-dot" style="background:#5b7c99"></span>事件
      <span class="leg-dot" style="background:#2a7a5a"></span>事实
      <span class="muted" style="margin-left:0.35rem">事实→事件 = 证据</span>
    </span>
    ${
      state.residentId
        ? jumpLinks([
            { href: hrefClusters({ kind: "fact", residentId: state.residentId }), label: "事实簇" },
            { href: hrefSignals({ residentId: state.residentId }), label: "日信号" },
            { href: "/", label: "回概览" },
          ])
        : ""
    }
  `;
  const sel = document.getElementById("graph-resident");
  sel.addEventListener("change", () => {
    state.residentId = sel.value;
    syncUrl();
    loadGraph();
  });
}

function showDetail(node) {
  const el = document.getElementById("graph-detail");
  if (!node) {
    el.innerHTML = `<p class="muted">点击节点查看摘要。双击事实可打开证据簇。</p>`;
    return;
  }
  const data = node.data || {};
  const rid = state.residentId || data.resident_id;
  const prefer = {
    resident: ["full_name", "form_of_address", "room", "bed"],
    event: ["occurred_at", "category", "predicate", "value", "source_excerpt", "polarity", "importance", "confidence"],
    fact: ["predicate", "value", "fact_type", "status", "confidence", "valid_from", "valid_to", "support_count"],
  };
  const keys = prefer[node.kind] || Object.keys(data).slice(0, 12);
  const rows = keys
    .filter((k) => data[k] !== undefined && data[k] !== null && data[k] !== "")
    .map((k) => `<div class="excerpt"><strong>${esc(k)}</strong> · ${esc(data[k])}</div>`)
    .join("");

  let jumps = [];
  if (node.kind === "resident") {
    jumps = [
      { href: hrefClusters({ kind: "fact", residentId: rid }), label: "事实簇" },
      { href: hrefSignals({ residentId: rid }), label: "日信号" },
      { href: hrefTable("residents", rid), label: "名册表" },
    ];
  } else if (node.kind === "event") {
    const day = (data.occurred_at || "").slice(0, 10);
    jumps = [
      { href: hrefTable("events", data.memory_id), label: "事件表" },
      { href: hrefSignals({ residentId: rid, date: day, from: day, to: day }), label: "当日信号" },
    ];
  } else if (node.kind === "fact") {
    jumps = [
      { href: hrefTable("facts", data.memory_id), label: "事实表" },
      {
        href: data.cluster_id
          ? hrefClusters({ kind: "fact", residentId: rid, clusterId: data.cluster_id })
          : hrefClusters({ kind: "fact", residentId: rid }),
        label: "证据簇",
      },
    ];
  }

  el.innerHTML = `
    <h3 style="margin-top:0;font-family:var(--font-display)">${esc(node.label)}</h3>
    <p class="lede" style="margin:0"><span class="chip">${esc(KIND_ZH[node.kind] || node.kind)}</span></p>
    ${jumpLinks(jumps)}
    ${rows}
  `;
}

function drawGraph(payload) {
  const container = document.getElementById("graph-canvas");
  const nodes = new vis.DataSet(
    (payload.nodes || []).map((n) => ({
      id: n.id,
      label: n.label,
      title: n.title,
      color: {
        background: COLORS[n.kind] || "#888",
        border: COLORS[n.kind] || "#888",
        highlight: { background: "#c45c26", border: "#c45c26" },
      },
      font: { color: "#fff", size: n.kind === "resident" ? 16 : 12 },
      shape: n.kind === "resident" ? "dot" : n.kind === "fact" ? "diamond" : "ellipse",
      size: n.kind === "resident" ? 30 : n.kind === "fact" ? 18 : 14,
      kind: n.kind,
      data: n.data,
    }))
  );
  const edges = new vis.DataSet(
    (payload.edges || []).map((e, i) => ({
      id: e.id || `e${i}`,
      from: e.from,
      to: e.to,
      label: e.rel === "evidence" ? "证据" : "",
      arrows: "to",
      color: {
        color: e.rel === "evidence" ? "rgba(42,122,90,0.55)" : "rgba(26,43,51,0.18)",
        highlight: "#0b6e8a",
      },
      width: e.rel === "evidence" ? 2 : 1,
      font: { size: 10, color: "#2a7a5a", strokeWidth: 0 },
      smooth: { type: "continuous" },
    }))
  );

  if (network) network.destroy();
  network = new vis.Network(
    container,
    { nodes, edges },
    {
      physics: {
        barnesHut: { gravitationalConstant: -9000, springLength: 110, springConstant: 0.03 },
        stabilization: { iterations: 100 },
      },
      interaction: { hover: true, tooltipDelay: 120 },
    }
  );

  network.on("click", (params) => {
    if (!params.nodes.length) {
      showDetail(null);
      return;
    }
    showDetail(nodes.get(params.nodes[0]));
  });

  network.on("doubleClick", (params) => {
    if (!params.nodes.length) return;
    const node = nodes.get(params.nodes[0]);
    const data = node.data || {};
    const rid = state.residentId || data.resident_id;
    if (node.kind === "fact") {
      location.href = data.cluster_id
        ? hrefClusters({ kind: "fact", residentId: rid, clusterId: data.cluster_id })
        : hrefClusters({ kind: "fact", residentId: rid });
    } else if (node.kind === "event") {
      const day = (data.occurred_at || "").slice(0, 10);
      location.href = hrefSignals({ residentId: rid, date: day, from: day, to: day });
    }
  });
}

async function loadGraph() {
  const query = state.residentId ? `?resident_id=${encodeURIComponent(state.residentId)}` : "";
  const data = await fetchJson(`/api/graph${query}`);
  if (!state.residentId && data.resident) {
    state.residentId = data.resident.resident_id;
  }
  syncUrl();
  renderToolbar(data.residents);
  if (!data.nodes || !data.nodes.length) {
    document.getElementById("graph-canvas").innerHTML = `<p class="muted" style="padding:1.5rem">暂无图数据</p>`;
    return;
  }
  drawGraph(data);
}

initFromUrl();
loadGraph().catch((err) => {
  document.getElementById("graph-canvas").innerHTML = `<p class="muted" style="padding:1.5rem">加载失败：${esc(err.message)}</p>`;
});
