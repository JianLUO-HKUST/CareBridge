let prompts = [];
let selected = null;

function initFromUrl() {
  const p = readParams();
  if (p.id) selected = p.id;
}

function syncUrl() {
  history.replaceState(null, "", hrefPrompts(selected));
}

function renderList() {
  const el = document.getElementById("prompt-list");
  el.innerHTML = prompts
    .map((p) => {
      const active = selected === p.id ? "active" : "";
      return `
        <button type="button" class="list-item ${active}" data-id="${esc(p.id)}">
          <div class="title">${esc(p.title)}</div>
          <div class="sub">${esc(p.stage)} · ${esc(p.source)}</div>
        </button>`;
    })
    .join("");
  el.querySelectorAll(".list-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      selected = btn.dataset.id;
      syncUrl();
      renderList();
      renderDetail(prompts.find((p) => p.id === selected));
    });
  });
}

function stageJumps(stage) {
  const map = {
    mention: [{ href: hrefTable("intake_mentions"), label: "指认表" }],
    event: [
      { href: hrefTable("events"), label: "事件表" },
      { href: hrefPrompts("event_extract"), label: "本 Prompt" },
    ],
    fact: [
      { href: hrefClusters({ kind: "fact" }), label: "事实簇" },
      { href: hrefTable("facts"), label: "事实表" },
    ],
    trend: [
      { href: hrefClusters({ kind: "trend" }), label: "趋势簇" },
      { href: hrefSignals(), label: "日信号" },
    ],
    follow_up: [{ href: hrefTable("follow_ups"), label: "跟进表" }],
    review: [{ href: hrefTable("facts"), label: "事实表" }],
    retrieval: [{ href: hrefOverview(), label: "回概览" }],
    assistant: [{ href: hrefOverview(), label: "回概览" }],
  };
  return jumpLinks(map[stage] || [{ href: hrefOverview(), label: "回概览" }]);
}

function renderDetail(p) {
  const el = document.getElementById("prompt-detail");
  if (!p) {
    el.innerHTML = `<p class="muted">选择左侧一条 Prompt。</p>`;
    return;
  }
  const parts = (p.parts || [])
    .map(
      (part) => `
      <div class="prompt-part-label">${esc(part.label)}
        <button type="button" class="btn" data-copy="${esc(part.label)}" style="margin-left:0.5rem;padding:0.15rem 0.45rem;font-size:0.75rem">复制</button>
      </div>
      <pre class="prompt-pre" data-text-for="${esc(part.label)}">${esc(part.text)}</pre>`
    )
    .join("");
  el.innerHTML = `
    <h3 style="margin-top:0;font-family:var(--font-display)">${esc(p.title)}</h3>
    <p class="lede" style="margin:0">${esc(p.summary)}</p>
    <p class="excerpt">来源 · ${esc(p.source)}</p>
    ${stageJumps(p.stage)}
    ${parts}
  `;
  el.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const label = btn.dataset.copy;
      const pre = el.querySelector(`[data-text-for="${CSS.escape(label)}"]`);
      const text = pre ? pre.textContent : "";
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "已复制";
        setTimeout(() => {
          btn.textContent = "复制";
        }, 1200);
      } catch {
        btn.textContent = "失败";
      }
    });
  });
}

initFromUrl();
fetchJson("/api/prompts")
  .then((data) => {
    prompts = data.prompts || [];
    renderList();
    const first = prompts.find((p) => p.id === selected) || prompts[0];
    if (first) {
      selected = first.id;
      syncUrl();
      renderList();
      renderDetail(first);
    }
  })
  .catch((err) => {
    document.getElementById("prompt-list").innerHTML = `<p class="muted">加载失败：${esc(err.message)}</p>`;
  });
