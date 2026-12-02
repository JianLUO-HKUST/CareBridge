/* CareMemory Web Demo — mobile SPA matching CareAssistant mockups */
(() => {
  const state = {
    status: null,
    route: { name: "agent", params: {} },
    residents: [],
    residentFilter: "all",
    residentQuery: "",
    residentDetail: null,
    residentTab: "basic",
    workRecords: [],
    workFilter: "all",
    workDetail: null,
    draft: null,
    composeNote: "",
    lastSentNote: "",
    composeBusy: false,
    turnPendingFacts: [],
    chat: [],
    askBusy: false,
    pendingFacts: [],
    todayFollowUps: [],
    preview: null,
    toast: "",
  };

  const el = {
    boot: document.getElementById("boot"),
    bootSub: document.getElementById("boot-sub"),
    app: document.getElementById("app"),
  };

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || data.message || `请求失败 ${res.status}`);
    return data;
  }

  function icon(name, { fill = false, cls = "" } = {}) {
    return `<span class="material-symbols-outlined ${fill ? "fill" : ""} ${cls}">${name}</span>`;
  }

  function getMainScroll() {
    const main = el.app.querySelector("main");
    return main ? main.scrollTop : 0;
  }

  function restoreMainScroll(top) {
    const main = el.app.querySelector("main");
    if (main) main.scrollTop = top;
  }

  function toast(msg) {
    state.toast = msg;
    render({ preserveScroll: true });
    setTimeout(() => {
      if (state.toast === msg) {
        state.toast = "";
        render({ preserveScroll: true });
      }
    }, 2200);
  }

  function navItem(id, iconName, label, active) {
    const activeCls = active
      ? "bg-secondary-container text-on-secondary-container scale-95"
      : "text-on-surface-variant hover:bg-surface-container-high";
    return `<button data-nav="${id}" class="flex flex-col items-center justify-center ${activeCls} rounded-xl px-4 py-1 transition-transform duration-200">
      ${icon(iconName, { fill: active, cls: "mb-xs" })}
      <span class="text-label-caps font-label-caps ${active ? "font-bold" : ""}">${label}</span>
    </button>`;
  }

  function bottomNav(active) {
    return `<nav class="shrink-0 z-50 flex justify-around items-center px-4 pb-safe h-20 bg-surface shadow-[0_-4px_12px_rgba(0,93,167,0.05)] rounded-t-xl border-t border-surface-variant/30">
      ${navItem("agent", "smart_toy", "智能助手", active === "agent")}
      ${navItem("residents", "groups", "老人画像", active === "residents")}
      ${navItem("tasks", "assignment_turned_in", "任务记录", active === "tasks")}
      ${navItem("profile", "person", "个人中心", active === "profile")}
    </nav>`;
  }

  function topBar({ title, back = false, right = "" }) {
    return `<header class="shrink-0 flex justify-between items-center w-full px-container-margin py-sm h-16 bg-surface z-10">
      ${back
        ? `<button data-action="back" class="p-2 -ml-2 rounded-full text-on-surface-variant hover:bg-surface-container-high">${icon("arrow_back")}</button>`
        : `<div class="w-10"></div>`}
      <h1 class="text-headline-md font-headline-md font-semibold text-primary text-center flex-1">${title}</h1>
      <div class="min-w-10 flex justify-end">${right}</div>
    </header>`;
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function previewLine() {
    const preview = state.preview;
    if (!preview) return "";
    const names = (preview.mentions || []).map((m) => m.display_name).filter(Boolean);
    if (names.length) return `将写入：${names.join("、")}`;
    if (preview.unresolved && preview.unresolved.length) return "未能指认名册中的长者";
    return "";
  }

  function loadingBlock(text = "加载中…") {
    return `<div class="flex-1 flex items-center justify-center text-on-surface-variant gap-2">
      <span class="material-symbols-outlined animate-spin">progress_activity</span>${escapeHtml(text)}
    </div>`;
  }

  function pendingFactCard(f) {
    return `<article class="bg-surface-container-lowest rounded-xl p-md border border-surface-container-low space-y-2">
      <div class="flex justify-between gap-2">
        <h4 class="font-semibold text-on-surface">${escapeHtml(f.display_name)} · ${escapeHtml(f.predicate)}</h4>
        <span class="text-xs bg-tertiary-fixed text-on-tertiary-fixed-variant px-2 py-0.5 rounded h-fit">${escapeHtml(f.status_zh || "候选")}</span>
      </div>
      <p class="text-sm text-on-surface-variant">${escapeHtml(f.value)}</p>
      ${f.cluster_span ? `<p class="text-xs text-outline">证据跨度：${escapeHtml(f.cluster_span)}</p>` : ""}
      <div class="flex gap-2 pt-1">
        <button data-fact-action="confirm" data-fact-id="${escapeHtml(f.memory_id)}" class="flex-1 h-10 rounded-full bg-primary text-on-primary text-sm font-semibold">确认</button>
        <button data-fact-action="reject" data-fact-id="${escapeHtml(f.memory_id)}" class="flex-1 h-10 rounded-full bg-surface-container text-primary text-sm font-semibold">驳回</button>
        ${f.supersedes ? `<button data-fact-action="supersede" data-fact-id="${escapeHtml(f.memory_id)}" class="flex-1 h-10 rounded-full border border-primary text-primary text-sm font-semibold">取代</button>` : ""}
      </div>
    </article>`;
  }

  // ---------------- views ----------------
  function viewAgent() {
    const chips = [
      "王奶奶最近有什么变化？",
      "下一班需要跟进什么？",
      "李爷爷的长期偏好是什么？",
    ];
    const messages = state.chat.map((turn) => {
      const s = turn.structured || {};
      return `
        <div class="flex justify-end w-full fade-up">
          <div class="max-w-[85%] bg-primary text-on-primary rounded-2xl rounded-tr-sm px-4 py-3 shadow-sm">
            <p class="text-body-md leading-relaxed">${escapeHtml(turn.question)}</p>
          </div>
        </div>
        <div class="flex justify-start w-full fade-up-delay">
          <div class="flex flex-col gap-2 max-w-[95%] w-full">
            <div class="flex items-center gap-2 pl-1">
              <div class="w-8 h-8 rounded-full bg-primary-fixed text-primary flex items-center justify-center">${icon("smart_toy", { cls: "text-[18px]" })}</div>
              <span class="text-label-caps text-on-surface-variant font-semibold">AI问答助手</span>
            </div>
            <div class="bg-surface-container-lowest border border-surface-container-low rounded-2xl rounded-tl-sm card-shadow overflow-hidden p-4 space-y-4">
              <div>
                <div class="flex items-center gap-2 mb-1">${icon("auto_awesome", { cls: "text-primary text-[20px]" })}<h3 class="text-label-caps font-bold text-primary">结论</h3></div>
                <p class="text-sm text-on-surface-variant pl-7 leading-relaxed">${escapeHtml(s.conclusion || turn.answer_text || (turn.streaming ? "正在生成…" : ""))}${turn.streaming ? `<span class="inline-block w-1.5 h-4 ml-0.5 align-text-bottom bg-primary/70 animate-pulse"></span>` : ""}</p>
              </div>
              ${(s.claims || []).length ? `<div class="space-y-2">
                <div class="flex items-center gap-2">${icon("receipt_long", { cls: "text-primary text-[20px]" })}<h3 class="text-label-caps font-bold text-primary">声明与来源</h3></div>
                ${s.claims.map((claim) => `<details class="bg-primary-fixed/30 p-3 rounded-xl border border-primary-fixed/40">
                  <summary class="text-sm text-on-surface cursor-pointer"><strong>${escapeHtml(claim.claim_id)}</strong> ${escapeHtml(claim.text)}</summary>
                  <div class="mt-2 space-y-2">${(claim.evidence_refs || []).map((ref) => `<div class="text-xs text-on-surface-variant">
                    <div>${escapeHtml(ref.occurred_at || "时间未标注")} · ${escapeHtml(ref.evidence_id)}</div>
                    <div class="mt-1">${escapeHtml(ref.source_excerpt || "")}</div>
                    ${(ref.source_ids || []).length ? `<div class="text-outline mt-1">来源：${ref.source_ids.map(escapeHtml).join("、")}</div>` : ""}
                  </div>`).join("")}</div>
                </details>`).join("")}
              </div>` : ""}
              ${(s.suggestions || []).length ? `<div>
                <div class="flex items-center gap-2 mb-2">${icon("tips_and_updates", { cls: "text-primary text-[20px]" })}<h3 class="text-label-caps font-bold text-primary">护理建议</h3></div>
                <ul class="space-y-2">${s.suggestions.map((a, i) => `<li class="flex items-start gap-2">
                  <div class="w-5 h-5 rounded-full bg-primary text-white flex items-center justify-center shrink-0 mt-0.5 text-[11px] font-bold">${i + 1}</div>
                  <span class="text-sm text-on-surface-variant">${escapeHtml(a)}</span>
                </li>`).join("")}</ul>
              </div>` : ""}
            </div>
          </div>
        </div>`;
    }).join("");

    return `
      ${topBar({ title: "AI问答助手" })}
      <main class="flex-1 overflow-y-auto no-scrollbar px-4 pb-4 pt-2 flex flex-col gap-5">
        ${messages || `<div class="mt-8 text-center text-on-surface-variant space-y-3 fade-up">
          ${icon("smart_toy", { cls: "text-4xl text-primary" })}
          <p class="text-body-md">基于当前演示快照做证据可追溯问答</p>
          <p class="text-sm text-outline">as of ${escapeHtml(state.status?.as_of || "")} · ${escapeHtml(state.status?.run_id || "")}</p>
        </div>`}
      </main>
      <div class="shrink-0 bg-surface/95 backdrop-blur border-t border-surface-container-low px-4 pt-2 pb-3 space-y-2">
        <div class="flex gap-2 overflow-x-auto no-scrollbar">
          ${chips.map((c) => `<button data-ask="${escapeHtml(c)}" class="px-3 py-2 bg-surface-container-lowest border border-outline-variant text-primary rounded-xl text-label-caps font-semibold whitespace-nowrap shadow-sm active:scale-95">${escapeHtml(c)}</button>`).join("")}
        </div>
        <form id="ask-form" class="flex items-end gap-2">
          <div class="flex-1 bg-surface-container-lowest border border-outline-variant rounded-xl overflow-hidden focus-within:border-primary">
            <input id="ask-input" class="w-full bg-transparent border-none px-4 py-3 text-body-md focus:ring-0" placeholder="输入你想询问的内容..." ${state.askBusy ? "disabled" : ""}/>
          </div>
          <button type="submit" class="w-12 h-12 rounded-xl bg-primary text-on-primary flex items-center justify-center active:scale-95" ${state.askBusy ? "disabled" : ""}>
            ${icon(state.askBusy ? "hourglass_top" : "send", { fill: true })}
          </button>
        </form>
      </div>
      ${bottomNav("agent")}`;
  }

  function viewResidents() {
    const filters = [
      ["all", "全部"],
      ["focus", "重点关注"],
      ["recent", "最近更新"],
    ];
    const badgeStyle = {
      activity: { wrap: "bg-[#eef5ff] text-[#1a73c7]", icon: "eco" },
      health: { wrap: "bg-[#fdecee] text-[#c62828]", icon: "favorite" },
      info: { wrap: "bg-primary-fixed text-on-primary-fixed-variant", icon: "eco" },
    };
    const cards = state.residents.map((r) => {
      const kind = r.needs_focus ? "health" : (r.badge_kind || "info");
      const badge = badgeStyle[kind] || badgeStyle.info;
      const meta = [r.gender, r.age != null ? `${r.age}岁` : ""].filter(Boolean).join(" ");
      return `
      <button data-resident="${escapeHtml(r.resident_id)}" class="w-full bg-surface-container-lowest rounded-xl p-3.5 card-shadow text-left active:scale-[0.98] transition-transform fade-up">
        <div class="flex items-start gap-3">
          <div class="w-14 h-14 rounded-xl bg-primary-fixed text-primary flex items-center justify-center text-[22px] font-semibold shrink-0">${escapeHtml(r.avatar_char)}</div>
          <div class="flex-1 min-w-0">
            <div class="flex items-baseline gap-2 mb-0.5">
              <h2 class="text-[17px] font-semibold text-on-surface leading-tight truncate">${escapeHtml(r.display_name)}</h2>
              <span class="text-[13px] text-on-surface-variant shrink-0">${escapeHtml(meta)}</span>
            </div>
            <div class="flex items-center gap-1 text-[13px] text-on-surface-variant mb-2">
              ${icon("meeting_room", { cls: "text-[15px] text-primary" })}
              <span class="truncate">${escapeHtml(r.room_label)}</span>
            </div>
            <div class="inline-flex items-center gap-1 max-w-full ${badge.wrap} px-2.5 py-1 rounded-full">
              ${icon(badge.icon, { cls: "text-[14px] shrink-0" })}
              <span class="text-[12px] leading-4 truncate">${escapeHtml(r.highlight)}</span>
            </div>
          </div>
        </div>
      </button>`;
    }).join("");

    return `
      <header class="shrink-0 px-container-margin pt-4 pb-2 bg-background">
        <h1 class="text-[22px] font-bold text-on-surface px-1">入住老人</h1>
      </header>
      <div class="px-container-margin pb-3 shrink-0">
        <div class="relative">
          ${icon("search", { cls: "absolute left-3 top-1/2 -translate-y-1/2 text-outline" })}
          <input id="resident-search" value="${escapeHtml(state.residentQuery)}" class="w-full h-10 pl-10 pr-4 rounded-full border border-surface-variant bg-surface-container-lowest text-[15px] focus:outline-none focus:border-primary focus:ring-1 focus:ring-primary shadow-sm" placeholder="搜索姓名 / 房间号"/>
        </div>
      </div>
      <div class="px-container-margin shrink-0 flex gap-2 overflow-x-auto no-scrollbar pb-3">
        ${filters.map(([k, label]) => `<button data-res-filter="${k}" class="px-4 py-1.5 rounded-full text-[13px] font-medium whitespace-nowrap ${state.residentFilter === k ? "bg-primary text-on-primary" : "bg-surface-container-lowest border border-surface-variant text-on-surface-variant"}">${label}</button>`).join("")}
      </div>
      <main class="flex-1 overflow-y-auto no-scrollbar px-container-margin pb-[100px] flex flex-col gap-3.5">
        ${cards || `<p class="text-center text-on-surface-variant py-12">暂无匹配长者</p>`}
      </main>
      ${bottomNav("residents")}`;
  }

  function viewResidentDetail() {
    const d = state.residentDetail;
    if (!d) return loadingBlock("加载画像…");
    const p = d.profile;
    const tabs = [
      ["basic", "基本信息"],
      ["life", "生活记录"],
      ["insights", "AI行为洞察"],
    ];
    let body = "";
    if (state.residentTab === "basic") {
      body = `
        <section class="fade-up bg-surface-container-lowest rounded-xl p-5 card-shadow border border-surface-container-low space-y-4">
          <div class="flex items-start gap-md">
            <div class="w-16 h-16 rounded-full bg-primary-fixed text-on-primary-fixed-variant flex items-center justify-center text-2xl font-semibold">${escapeHtml(p.avatar_char)}</div>
            <div class="flex-1">
              <div class="flex justify-between items-center mb-1">
                <h2 class="text-[20px] font-semibold">${escapeHtml(p.display_name)} <span class="text-[14px] text-on-surface-variant font-normal">${escapeHtml(p.age)}岁</span></h2>
                <span class="bg-secondary-container text-on-secondary-container px-2.5 py-0.5 rounded-full text-[11px] font-bold">${escapeHtml(p.room_label.split("·")[0].trim())}</span>
              </div>
              <p class="text-[13px] text-on-surface-variant">${escapeHtml(p.mobility || "")}</p>
            </div>
          </div>
          <div class="pt-3 border-t border-surface-container-low space-y-3">
            <div class="flex items-start gap-2">${icon("favorite", { cls: "text-[18px] text-primary mt-0.5" })}<div><span class="text-[14px] font-semibold">爱好：</span><span class="text-[14px] text-on-surface-variant">${escapeHtml(((d.portrait?.preferences || []).map((x) => x.text).filter(Boolean).join("、")) || (p.preferences || []).join("、") || "—")}</span></div></div>
            <div class="flex items-start gap-2">${icon("restaurant", { cls: "text-[18px] text-primary mt-0.5" })}<div><span class="text-[14px] font-semibold">常态：</span><span class="text-[14px] text-on-surface-variant">${escapeHtml(((d.portrait?.usual && Object.values(d.portrait.usual).map((x) => x.text).filter(Boolean).join("；")) || p.usual?.eating || p.usual?.activity || "—"))}</span></div></div>
            ${(d.portrait?.care_preferences || []).length ? `<div class="flex items-start gap-2">${icon("volunteer_activism", { cls: "text-[18px] text-primary mt-0.5" })}<div><span class="text-[14px] font-semibold">照护偏好：</span><span class="text-[14px] text-on-surface-variant">${escapeHtml((d.portrait.care_preferences || []).map((x) => x.text).join("、"))}</span></div></div>` : ""}
            <div class="flex items-start gap-2">${icon("medical_services", { cls: "text-[18px] text-primary mt-0.5" })}<div><span class="text-[14px] font-semibold">护理计划：</span><span class="text-[14px] text-on-surface-variant">${escapeHtml((p.care_plan || []).map((x) => x.name).join("、") || "—")}</span></div></div>
          </div>
          <div class="pt-3 border-t border-surface-container-low">
            <h3 class="text-[14px] font-semibold mb-2">已确认长期事实</h3>
            <ul class="space-y-2">${(d.facts || []).filter((f) => f.status === "confirmed").map((f) => `
              <li class="text-sm text-on-surface-variant bg-surface-container-low rounded-lg p-2">${escapeHtml(f.content)}</li>`).join("") || `<li class="text-sm text-outline">暂无</li>`}</ul>
          </div>
        </section>`;
    } else if (state.residentTab === "life") {
      const days = d.life_days || [];
      body = `
        <div class="relative border-l-2 border-surface-variant ml-3 space-y-5 fade-up">
          ${days.map((day, i) => `
            <div class="relative pl-5">
              <div class="absolute -left-[11px] top-1 w-5 h-5 rounded-full ${i === 0 ? "bg-primary" : "bg-secondary-fixed-dim"} flex items-center justify-center border-4 border-background"></div>
              <div class="bg-surface-container-lowest rounded-xl shadow-sm border border-surface-container-low p-3 space-y-3">
                <div class="flex justify-between items-center">
                  <h4 class="text-[14px] font-semibold text-primary">${escapeHtml(day.date_label || day.date)}</h4>
                  <span class="text-[11px] text-outline">${(day.signals || []).length ? `${day.signals.length} 项信号` : `${(day.items || []).length} 条`}</span>
                </div>
                <p class="text-[13px] text-on-surface leading-relaxed">${escapeHtml(day.summary_text || "暂无当日活动总结")}</p>
                ${(day.signals || []).length ? `
                <div class="flex flex-wrap gap-1.5">
                  ${day.signals.map((sig) => `
                    <span class="text-[11px] px-2 py-0.5 rounded bg-surface-container-low text-on-surface-variant">${escapeHtml(sig.dimension_zh || "")} · ${escapeHtml(sig.polarity_zh || "")}</span>
                  `).join("")}
                </div>` : ""}
              </div>
            </div>`).join("") || `<p class="pl-5 text-sm text-outline">暂无生活记录</p>`}
        </div>`;
    } else {
      const brief = d.weekly_brief || {};
      const dims = brief.dimensions || [];
      const evidence = brief.evidence_trends || d.insights || [];
      body = `
        <div class="bg-primary-fixed/20 rounded-2xl p-4 mb-card-gap border border-primary-fixed-dim/30 fade-up">
          <div class="flex items-center gap-2 mb-2">${icon("auto_awesome", { fill: true, cls: "text-primary" })}<h2 class="text-body-md font-semibold text-primary">近一周疗养观察</h2></div>
          <p class="text-[12px] text-outline mb-2">${escapeHtml((brief.window_start || "") + (brief.window_start ? "～" : "") + (brief.window_end || d.status?.as_of || ""))}</p>
          <p class="text-sm text-on-surface-variant leading-relaxed">${escapeHtml(brief.overview || d.weekly_summary || "暂无周观察总述")}</p>
        </div>
        ${dims.map((dim) => `
          <section class="bg-surface-container-lowest rounded-2xl p-4 mb-card-gap card-shadow fade-up-delay">
            <div class="flex items-center gap-3 mb-3">
              <div class="w-10 h-10 rounded-full bg-primary-container/20 flex items-center justify-center text-primary">${icon("monitoring")}</div>
              <div>
                <h3 class="text-body-lg font-semibold">${escapeHtml(dim.dimension_zh || dim.dimension || "")}</h3>
                ${dim.signal_span ? `<p class="text-label-caps text-on-surface-variant">信号跨度 ${escapeHtml(dim.signal_span)}</p>` : ""}
              </div>
            </div>
            <p class="text-sm text-on-surface-variant leading-relaxed">${escapeHtml(dim.narrative || "")}</p>
          </section>`).join("") || `<p class="text-sm text-outline mb-card-gap">近一周暂无分维度观察</p>`}
        ${evidence.length ? `
        <details class="bg-surface-container-low rounded-2xl p-4 mb-card-gap fade-up">
          <summary class="cursor-pointer text-body-md font-semibold text-on-surface">依据与证据窗口（${evidence.length}）</summary>
          <div class="mt-3 space-y-3">
            ${evidence.map((ins) => `
              <article class="bg-surface-container-lowest rounded-xl p-3 border border-surface-container-low space-y-1">
                <div class="flex justify-between gap-2 items-start">
                  <h4 class="text-sm font-semibold">${escapeHtml(ins.dimension_zh || "")}</h4>
                  <span class="text-[11px] text-outline shrink-0">${escapeHtml((ins.window_start || "") + "～" + (ins.window_end || ""))}</span>
                </div>
                <p class="text-[13px] text-on-surface-variant leading-relaxed">${escapeHtml(ins.content || "")}</p>
                ${ins.severity_zh ? `<p class="text-[11px] text-outline">${escapeHtml(ins.severity_zh)}</p>` : ""}
              </article>`).join("")}
          </div>
        </details>` : ""}`;
    }

    return `
      ${topBar({ title: "画像详情", back: true })}
      <div class="px-container-margin py-md shrink-0">
        <div class="flex bg-surface-container-low rounded-xl p-1">
          ${tabs.map(([k, label]) => `<button data-res-tab="${k}" class="flex-1 py-2 text-center text-label-caps rounded-full transition-all ${state.residentTab === k ? "bg-surface-container-lowest text-primary shadow-sm font-bold" : "text-on-surface-variant"}">${label}</button>`).join("")}
        </div>
      </div>
      <main class="flex-1 overflow-y-auto no-scrollbar px-container-margin pb-8 space-y-card-gap">${body}</main>
      ${bottomNav("residents")}`;
  }

  function viewTasks() {
    const tabs = [["all", "全部"], ["today", "今日"], ["mine", "我发布的"]];
    let items = state.workRecords;
    if (state.workFilter === "today") {
      const mmdd = (state.status?.as_of || "").slice(5); // MM-DD
      items = items.filter((r) => (r.time_label || "").startsWith(mmdd));
    }
    if (state.workFilter === "mine") items = items.filter((r) => r.author === "张护工");

    return `
      ${topBar({
        title: "历史工作记录",
        back: true,
      })}
      <main class="flex-1 overflow-y-auto no-scrollbar px-container-margin pt-sm pb-4 relative">
        <div class="flex bg-surface-container-lowest rounded-full p-1 mb-md border border-surface-container-low">
          ${tabs.map(([k, label]) => `<button data-work-filter="${k}" class="flex-1 py-2 text-sm rounded-full text-center ${state.workFilter === k ? "bg-primary-fixed text-primary font-semibold shadow-sm" : "text-on-surface-variant font-medium"}">${label}</button>`).join("")}
        </div>
        <div class="flex items-center gap-2 bg-primary-fixed/30 rounded-lg p-sm mb-lg border border-primary-fixed">
          ${icon("verified_user", { fill: true, cls: "text-primary text-sm" })}
          <span class="text-sm text-on-surface-variant">以下记录可追溯至 observation / event 证据链</span>
        </div>
        <div class="relative">
          <div class="timeline-line"></div>
          <div class="flex flex-col gap-lg">
            ${items.map((r, i) => `
              <article class="relative pl-8 fade-up">
                <div class="absolute left-[5px] top-6 w-3 h-3 rounded-full ${i === 0 ? "bg-primary-fixed" : "bg-primary"} ring-4 ring-surface z-10 -translate-x-1/2"></div>
                <div class="bg-surface-container-lowest rounded-xl p-md shadow-sm border border-surface-container-low ${i === 0 ? "bg-primary-fixed/20" : ""}">
                  <header class="flex justify-between items-center mb-sm">
                    <div class="flex items-center gap-sm text-on-surface-variant">${icon("calendar_today", { cls: "text-[18px]" })}<time class="text-sm font-medium">${escapeHtml(r.time_label)}</time></div>
                    <span class="bg-[#e6f4ea] text-[#137333] px-2 py-0.5 rounded text-xs font-medium">${escapeHtml(r.status)}</span>
                  </header>
                  <div class="mb-md">
                    <div class="flex items-center gap-2 mb-2">${icon("assignment", { cls: "text-primary text-[20px]" })}<h3 class="text-base font-semibold text-on-surface">${escapeHtml(r.title)}</h3></div>
                    <ul class="list-disc list-inside text-sm text-on-surface-variant space-y-1 pl-1">
                      ${(r.bullets || []).map((b) => `<li>${escapeHtml(b)}</li>`).join("")}
                    </ul>
                  </div>
                  <div class="flex items-center pt-sm border-t border-surface-container-low justify-between">
                    <span class="text-xs text-on-surface-variant font-medium">${escapeHtml(r.author)} 发布</span>
                    <button data-work="${escapeHtml(r.observation_id)}" class="flex items-center text-sm text-primary font-medium">查看详情${icon("chevron_right", { cls: "text-[18px]" })}</button>
                  </div>
                </div>
              </article>`).join("") || `<p class="pl-8 text-on-surface-variant">暂无历史记录</p>`}
          </div>
        </div>
      </main>
      ${bottomNav("tasks")}`;
  }

  function viewCompose() {
    const draft = state.draft;
    return `
      ${topBar({
        title: "工作记录编写",
        right: `<button data-route="tasks" class="text-[14px] font-semibold text-primary bg-primary-fixed px-3 py-1.5 rounded-full">历史工作</button>`,
      })}
      <main class="flex-1 overflow-y-auto no-scrollbar px-container-margin py-md space-y-lg pb-4">
        ${state.lastSentNote ? `
          <div class="flex justify-end fade-up">
            <div class="bg-primary-fixed text-on-primary-fixed-variant p-md rounded-xl rounded-tr-none max-w-[85%] shadow-sm">
              <p class="text-body-md whitespace-pre-wrap">${escapeHtml(state.lastSentNote)}</p>
            </div>
          </div>` : ""}
        ${draft ? `
          <section class="space-y-md fade-up-delay">
            <div class="flex items-center space-x-sm">${icon("auto_awesome", { cls: "text-primary" })}<h2 class="text-label-caps text-primary">工作记录摘要</h2><span class="ml-auto bg-surface-container-high text-on-surface-variant px-2 py-0.5 rounded text-[10px]">已发布</span></div>
            <div class="bg-surface-container-lowest rounded-xl p-md shadow-md border border-surface-container-high space-y-md">
              <div class="space-y-sm">
                <div class="flex items-center space-x-sm text-primary">${icon("public", { cls: "text-[20px]" })}<h3 class="text-body-md font-semibold">整体状况</h3></div>
                <p class="text-body-md text-on-surface pl-7">${escapeHtml(draft.status_text)}</p>
              </div>
              <div class="border-t border-surface-container-high pt-md space-y-sm">
                <div class="flex items-center space-x-sm text-tertiary">${icon("bolt", { cls: "text-[20px]" })}<h3 class="text-body-md font-semibold">关键变化</h3></div>
                <ul class="text-body-md text-on-surface space-y-1 list-disc pl-12">${(draft.key_changes || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("") || "<li>本轮无显著趋势变化</li>"}</ul>
              </div>
              <div class="border-t border-surface-container-high pt-md space-y-sm">
                <div class="flex items-center space-x-sm text-secondary">${icon("check_circle", { cls: "text-[20px]" })}<h3 class="text-body-md font-semibold">已完成事项</h3></div>
                <ul class="text-body-md text-on-surface space-y-1 list-disc pl-12">${(draft.completed || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
              </div>
              <div class="border-t border-surface-container-high pt-md space-y-sm">
                <div class="flex items-center space-x-sm text-primary">${icon("schedule", { cls: "text-[20px]" })}<h3 class="text-body-md font-semibold">待跟进</h3></div>
                <ul class="text-body-md text-on-surface space-y-1 list-disc pl-12">${(draft.pending || []).map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
              </div>
              ${(draft.residents || []).length ? `<div class="border-t border-surface-container-high pt-md flex flex-wrap items-center gap-2">
                ${icon("person", { cls: "text-primary text-[20px]" })}
                <span class="text-label-caps text-on-surface-variant">涉及老人</span>
                ${draft.residents.map((r) => `<span class="bg-primary-fixed text-on-primary-fixed-variant px-3 py-1 rounded-full text-label-caps">${escapeHtml(r.display_name)}</span>`).join("")}
              </div>` : ""}
            </div>
            ${state.turnPendingFacts.length ? `
            <div class="space-y-sm">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center space-x-sm">${icon("fact_check", { cls: "text-tertiary" })}<h2 class="text-label-caps text-tertiary">本轮待确认</h2></div>
                <span class="text-[11px] text-outline">${state.turnPendingFacts.length} 条</span>
              </div>
              ${state.turnPendingFacts.map(pendingFactCard).join("")}
            </div>` : ""}
            <p class="text-center text-[12px] text-outline flex items-center justify-center gap-1">${icon("auto_awesome", { cls: "text-[14px]" })}${state.turnPendingFacts.length ? "记忆已写入，请确认上方候选事实" : "已写入演示快照，可继续补充笔记"}</p>
          </section>` : state.composeBusy ? `
          <section class="text-center text-on-surface-variant py-10 space-y-3 fade-up">
            ${icon("progress_activity", { cls: "text-4xl text-primary animate-spin" })}
            <p>正在指认长者并抽取记忆，通常需要十几秒…</p>
          </section>` : `
          <section class="text-center text-on-surface-variant py-10 space-y-2 fade-up">
            ${icon("edit_note", { cls: "text-4xl text-primary" })}
            <p>粘贴护工自然语言笔记，系统将指认长者并更新记忆</p>
            <button data-action="sample-note" class="text-primary text-sm underline">填入示例笔记</button>
          </section>`}
      </main>
      <div class="shrink-0 bg-surface-container-lowest border-t border-surface-container-high p-sm flex items-end gap-sm">
        <button data-action="sample-note" class="p-2 text-on-surface-variant hover:text-primary">${icon("add_circle")}</button>
        <form id="compose-form" class="flex-1 flex flex-col gap-sm">
          <div id="compose-preview" class="min-h-[1.25rem] px-1 text-[12px] text-on-surface-variant">${previewLine()}</div>
          <div class="flex items-end gap-sm">
          <div class="flex-1 bg-surface-container-low rounded-xl px-sm border border-transparent focus-within:border-primary">
            <textarea id="compose-input" rows="2" class="w-full bg-transparent border-none focus:ring-0 text-body-md resize-none py-3" placeholder="输入备注或交班笔记..." ${state.composeBusy ? "disabled" : ""}>${escapeHtml(state.composeNote)}</textarea>
          </div>
          <button type="submit" class="p-3 bg-primary text-on-primary rounded-xl active:scale-95 shadow-sm" ${state.composeBusy ? "disabled" : ""}>
            ${icon(state.composeBusy ? "hourglass_top" : "send", { fill: true })}
          </button>
          </div>
        </form>
      </div>
      ${bottomNav("tasks")}`;
  }

  function viewWorkDetail() {
    const d = state.workDetail;
    if (!d) return loadingBlock("加载详情…");
    return `
      ${topBar({ title: "记录详情", back: true })}
      <main class="flex-1 overflow-y-auto no-scrollbar px-4 py-4 space-y-4 pb-8">
        <section class="rounded-xl p-4 border border-outline-variant/30 bg-primary-fixed fade-up">
          <div class="flex justify-between items-start mb-3">
            <h2 class="font-headline-md text-headline-md text-on-surface leading-tight">${escapeHtml(d.title)}</h2>
            <span class="bg-secondary-container text-on-secondary-container font-label-caps text-label-caps px-2 py-1 rounded-sm whitespace-nowrap">${escapeHtml(d.status)}</span>
          </div>
          <div class="flex flex-wrap gap-x-4 gap-y-2 text-on-surface-variant text-sm">
            <span>${escapeHtml(d.author)}</span>
            <span class="flex items-center gap-1">${icon("calendar_today", { cls: "text-[16px]" })}${escapeHtml(d.time_label)}</span>
          </div>
        </section>
        <section class="bg-surface-container-lowest rounded-xl border border-outline-variant/30 p-4 space-y-6 fade-up-delay">
          ${(d.sections || []).map((sec) => `
            <div class="space-y-2">
              <div class="flex items-center gap-2 text-primary pb-1">${icon("groups")}<h3 class="text-[18px] font-semibold">${escapeHtml(sec.title)}</h3></div>
              <ul class="list-disc list-outside ml-6 text-on-surface text-[15px] space-y-1.5">${(sec.items || []).map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
            </div>`).join("")}
          ${(d.follow_ups || []).length ? `
            <div class="space-y-2 border-t border-outline-variant/30 pt-4">
              <div class="flex items-center gap-2 text-primary">${icon("assignment")}<h3 class="text-[18px] font-semibold">后续任务</h3></div>
              <ul class="space-y-2">${d.follow_ups.map((t) => `<li class="flex items-start gap-2">${icon("pending", { cls: "text-outline text-[18px] mt-[3px]" })}<span class="text-[15px]">${escapeHtml(t.title || t.suggested_action)}</span></li>`).join("")}</ul>
            </div>` : ""}
          <div class="space-y-2 border-t border-outline-variant/30 pt-4">
            <div class="flex items-center gap-2 text-primary">${icon("notes")}<h3 class="text-[18px] font-semibold">原始笔记</h3></div>
            <p class="text-[15px] text-on-surface-variant whitespace-pre-wrap leading-relaxed">${escapeHtml(d.note)}</p>
          </div>
        </section>
      </main>
      ${bottomNav("tasks")}`;
  }

  function viewProfile() {
    const priorityDot = {
      high: "bg-error",
      medium: "bg-tertiary",
      low: "bg-outline-variant",
    };
    const todos = state.todayFollowUps;
    return `
      ${topBar({ title: "个人中心" })}
      <main class="flex-1 overflow-y-auto no-scrollbar px-container-margin py-md space-y-card-gap pb-8">
        <section class="bg-surface-container-lowest rounded-xl p-md card-shadow fade-up">
          <div class="flex items-center gap-3">
            <div class="w-12 h-12 rounded-full bg-secondary-container text-on-secondary-container flex items-center justify-center text-lg font-semibold">张</div>
            <div>
              <h2 class="text-body-lg font-semibold">张护工</h2>
              <p class="text-sm text-on-surface-variant">演示会话 · CareMemory</p>
            </div>
          </div>
        </section>
        <section class="fade-up">
          <div class="flex items-center justify-between mb-2 px-0.5">
            <h3 class="text-body-md font-semibold">今日待办</h3>
            <span class="text-sm text-outline">${todos.length} 条</span>
          </div>
          ${todos.length ? `
          <ul class="bg-surface-container-lowest rounded-xl border border-surface-container-low divide-y divide-surface-container-low overflow-hidden">
            ${todos.map((t) => {
              const title = [t.display_name, t.title].filter(Boolean).join(" · ");
              const sub = t.suggested_action || t.question_to_confirm || "";
              const meta = t.due_date || t.priority_zh || "";
              return `
              <li class="flex items-start gap-3 px-3.5 py-3">
                <span class="mt-0.5 w-5 h-5 rounded-full border-2 border-outline-variant shrink-0" aria-hidden="true"></span>
                <div class="flex-1 min-w-0">
                  <div class="flex items-start justify-between gap-2">
                    <p class="text-[15px] text-on-surface leading-snug">${escapeHtml(title)}</p>
                    ${meta ? `<span class="text-xs text-outline shrink-0 mt-0.5 flex items-center gap-1"><span class="w-1.5 h-1.5 rounded-full ${priorityDot[t.priority] || priorityDot.medium}"></span>${escapeHtml(meta)}</span>` : ""}
                  </div>
                  ${sub ? `<p class="text-[13px] text-on-surface-variant mt-0.5 line-clamp-1">${escapeHtml(sub)}</p>` : ""}
                </div>
              </li>`;
            }).join("")}
          </ul>` : `<p class="text-sm text-outline bg-surface-container-low rounded-xl px-4 py-3">今天暂无待办跟进。</p>`}
        </section>
        <section class="space-y-sm fade-up-delay">
          <div class="flex items-center justify-between">
            <h3 class="text-body-md font-semibold">待审洞察</h3>
            <span class="text-sm text-outline">展示最近 ${state.pendingFacts.length} / 共 ${state.status?.pending_fact_count ?? state.pendingFacts.length} 条</span>
          </div>
          ${state.pendingFacts.map(pendingFactCard).join("") || `<p class="text-sm text-outline bg-surface-container-low rounded-xl p-4">当前没有待审洞察。录入多日证据后可能出现候选。</p>`}
        </section>
        <button data-action="reset-session" class="w-full h-12 rounded-xl border border-outline-variant text-on-surface-variant font-semibold active:scale-[0.98]">重新 fork 演示快照</button>
      </main>
      ${bottomNav("profile")}`;
  }

  function render({ preserveScroll = false } = {}) {
    const scrollTop = preserveScroll ? getMainScroll() : 0;
    const name = state.route.name;
    let html = "";
    if (name === "agent") html = viewAgent();
    else if (name === "residents") html = viewResidents();
    else if (name === "resident") html = viewResidentDetail();
    else if (name === "tasks") html = viewTasks();
    else if (name === "compose") html = viewCompose();
    else if (name === "work") html = viewWorkDetail();
    else if (name === "profile") html = viewProfile();
    else html = viewAgent();

    if (state.toast) {
      html += `<div class="absolute top-20 left-1/2 -translate-x-1/2 z-[60] bg-on-surface text-surface px-4 py-2 rounded-full text-sm shadow-lg">${escapeHtml(state.toast)}</div>`;
    }
    el.app.innerHTML = html;
    bind();
    if (preserveScroll) {
      restoreMainScroll(scrollTop);
      requestAnimationFrame(() => restoreMainScroll(scrollTop));
    }
  }

  function go(name, params = {}) {
    state.route = { name, params };
    render();
  }

  function bind() {
    el.app.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-nav");
        if (id === "residents") loadResidents().then(() => go("residents"));
        else if (id === "tasks") loadWorkRecords().then(() => go("compose"));
        else if (id === "profile") loadProfile().then(() => go("profile"));
        else go("agent");
      });
    });
    el.app.querySelectorAll("[data-action='back']").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (state.route.name === "resident") go("residents");
        else if (state.route.name === "work") loadWorkRecords().then(() => go("tasks"));
        else if (state.route.name === "tasks") go("compose");
        else history.back();
      });
    });
    el.app.querySelectorAll("[data-route]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const route = btn.getAttribute("data-route");
        if (route === "tasks") loadWorkRecords().then(() => go("tasks"));
        else go(route);
      });
    });
    el.app.querySelectorAll("[data-resident]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.getAttribute("data-resident");
        state.residentDetail = null;
        state.residentTab = "basic";
        go("resident", { id });
        state.residentDetail = await api(`/api/residents/${id}`);
        render();
      });
    });
    el.app.querySelectorAll("[data-res-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.residentFilter = btn.getAttribute("data-res-filter");
        loadResidents().then(render);
      });
    });
    el.app.querySelectorAll("[data-res-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.residentTab = btn.getAttribute("data-res-tab");
        render();
      });
    });
    const search = el.app.querySelector("#resident-search");
    if (search) {
      search.addEventListener("change", () => {
        state.residentQuery = search.value.trim();
        loadResidents().then(render);
      });
    }
    el.app.querySelectorAll("[data-work-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.workFilter = btn.getAttribute("data-work-filter");
        render();
      });
    });
    el.app.querySelectorAll("[data-work]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.getAttribute("data-work");
        state.workDetail = null;
        go("work", { id });
        state.workDetail = await api(`/api/work-records/${encodeURIComponent(id)}`);
        render();
      });
    });
    el.app.querySelectorAll("[data-ask]").forEach((btn) => {
      btn.addEventListener("click", () => ask(btn.getAttribute("data-ask")));
    });
    const askForm = el.app.querySelector("#ask-form");
    if (askForm) {
      askForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const input = el.app.querySelector("#ask-input");
        ask(input?.value || "");
      });
    }
    el.app.querySelectorAll("[data-action='sample-note']").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const data = await api("/api/notes/sample");
        state.composeNote = data.note;
        state.draft = null;
        state.turnPendingFacts = [];
        state.lastSentNote = "";
        state.preview = null;
        const input = el.app.querySelector("#compose-input");
        if (input) input.value = data.note;
        refreshComposePreview(data.note);
        render();
      });
    });
    const composeInput = el.app.querySelector("#compose-input");
    if (composeInput) {
      composeInput.addEventListener("input", () => {
        state.composeNote = composeInput.value;
        clearTimeout(state._previewTimer);
        state._previewTimer = setTimeout(() => refreshComposePreview(composeInput.value), 400);
      });
    }
    const composeForm = el.app.querySelector("#compose-form");
    if (composeForm) {
      composeForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const input = el.app.querySelector("#compose-input");
        const note = (input?.value || state.composeNote || "").trim();
        if (!note) return;
        state.composeBusy = true;
        state.lastSentNote = note;
        state.composeNote = "";
        state.preview = null;
        state.draft = null;
        render();
        try {
          const result = await api("/api/notes", { method: "POST", body: JSON.stringify({ note }) });
          if (!result.ok) {
            state.turnPendingFacts = [];
            toast(result.message || "未能指认长者");
          } else if (result.pipeline_ran === false) {
            state.draft = result.draft;
            state.turnPendingFacts = result.pending_facts || [];
            toast(result.message || "原文已保存，记忆抽取需配置密钥");
          } else {
            state.draft = result.draft;
            state.turnPendingFacts = result.pending_facts || [];
            const nPending = state.turnPendingFacts.length;
            toast(
              nPending
                ? `已更新记忆，新增 ${result.new_event_count} 条事件，${nPending} 条待确认`
                : `已更新记忆，新增 ${result.new_event_count} 条事件`
            );
          }
          await Promise.all([loadWorkRecords(), loadProfile(), loadResidents()]);
          if (state.route.params && state.route.params.id) {
            try {
              state.residentDetail = await api(`/api/residents/${state.route.params.id}`);
            } catch (_) { /* keep existing detail */ }
          }
          state.status = await api("/api/status");
        } catch (err) {
          toast(err.message || "提交失败");
        } finally {
          state.composeBusy = false;
          render();
        }
      });
    }
    el.app.querySelectorAll("[data-fact-action]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const action = btn.getAttribute("data-fact-action");
        const id = btn.getAttribute("data-fact-id");
        const scrollTop = getMainScroll();
        try {
          const result = await api(`/api/facts/${encodeURIComponent(id)}/review`, {
            method: "POST",
            body: JSON.stringify({ action }),
          });
          state.toast = result.message || "已处理";
          state.turnPendingFacts = state.turnPendingFacts.filter((f) => f.memory_id !== id);
          await Promise.all([loadProfile(), loadResidents()]);
          if (state.residentDetail && state.residentDetail.profile) {
            const rid = state.residentDetail.profile.resident_id;
            try {
              state.residentDetail = await api(`/api/residents/${rid}`);
            } catch (_) { /* keep existing detail */ }
          }
          state.status = await api("/api/status");
          render({ preserveScroll: true });
          restoreMainScroll(scrollTop);
          requestAnimationFrame(() => restoreMainScroll(scrollTop));
          const msg = state.toast;
          setTimeout(() => {
            if (state.toast === msg) {
              state.toast = "";
              render({ preserveScroll: true });
            }
          }, 2200);
        } catch (err) {
          toast(err.message);
        }
      });
    });
    el.app.querySelectorAll("[data-action='reset-session']").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm("确定重新 fork 基座快照？当前演示写入会保留在旧 run 目录。")) return;
        el.boot.classList.remove("hidden");
        el.app.classList.add("hidden");
        el.bootSub.textContent = "正在重置…";
        state.status = await api("/api/session/reset", { method: "POST", body: "{}" });
        state.chat = [];
        state.draft = null;
        state.composeNote = "";
        state.lastSentNote = "";
        state.turnPendingFacts = [];
        await Promise.all([loadResidents(), loadWorkRecords(), loadProfile()]);
        el.boot.classList.add("hidden");
        el.app.classList.remove("hidden");
        go("profile");
        toast("已创建新的演示快照");
      });
    });
  }

  async function ask(question) {
    const q = (question || "").trim();
    if (!q || state.askBusy) return;
    state.askBusy = true;
    const draft = {
      question: q,
      answer_text: "",
      structured: { conclusion: "", claims: [], suggestions: [] },
      streaming: true,
      time_label: "",
    };
    state.chat.push(draft);
    render();
    scrollAgentToBottom();
    try {
      const res = await fetch("/api/agent/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
        body: JSON.stringify({ input: q, operation: "answer" }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.error || data.message || `请求失败 ${res.status}`);
      }
      if (!res.body) throw new Error("浏览器不支持流式响应");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";
        for (const part of parts) {
          const line = part.split("\n").find((row) => row.startsWith("data:"));
          if (!line) continue;
          let event;
          try {
            event = JSON.parse(line.slice(5).trim());
          } catch {
            continue;
          }
          applyAssistantStreamEvent(draft, event);
          render();
          scrollAgentToBottom();
        }
      }
      if (draft.streaming) {
        draft.streaming = false;
        if (!draft.answer_text && !(draft.structured && draft.structured.conclusion)) {
          throw new Error("流式回答未完成");
        }
      }
    } catch (err) {
      if (state.chat[state.chat.length - 1] === draft && draft.streaming) {
        state.chat.pop();
      }
      toast(err.message || "提问失败");
    } finally {
      state.askBusy = false;
      render();
      scrollAgentToBottom();
    }
  }

  function applyAssistantStreamEvent(draft, event) {
    const kind = event && event.event;
    if (kind === "run_started") {
      draft.run_id = event.run_id;
      draft.thread_id = event.thread_id;
      draft.time_label = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      return;
    }
    if (kind === "answer_delta") {
      const chunk = event.text || "";
      draft.answer_text = (draft.answer_text || "") + chunk;
      draft.structured = {
        ...(draft.structured || {}),
        conclusion: draft.answer_text,
        claims: (draft.structured && draft.structured.claims) || [],
        suggestions: (draft.structured && draft.structured.suggestions) || [],
      };
      return;
    }
    if (kind === "completed" && event.run) {
      const answer = (event.run.result && event.run.result.answer) || {};
      draft.answer_text = answer.answer_text || draft.answer_text;
      draft.structured = answer;
      draft.streaming = false;
      return;
    }
    if (kind === "error") {
      throw new Error(event.message || "流式回答失败");
    }
  }

  function scrollAgentToBottom() {
    const main = el.app.querySelector("main");
    if (main) main.scrollTop = main.scrollHeight;
  }

  async function loadResidents() {
    const q = new URLSearchParams({
      q: state.residentQuery || "",
      filter: state.residentFilter || "all",
    });
    const data = await api(`/api/residents?${q}`);
    state.residents = data.items || [];
  }

  async function loadWorkRecords() {
    const data = await api("/api/work-records");
    state.workRecords = data.items || [];
  }

  async function loadPending() {
    const data = await api("/api/facts/pending");
    state.pendingFacts = data.items || [];
  }

  async function loadTodayFollowUps() {
    const data = await api("/api/follow-ups/today");
    state.todayFollowUps = data.items || [];
  }

  async function loadProfile() {
    await Promise.all([loadPending(), loadTodayFollowUps()]);
  }

  async function refreshComposePreview(note) {
    const box = el.app.querySelector("#compose-preview");
    const text = (note || "").trim();
    if (!text) {
      state.preview = null;
      if (box) box.textContent = "";
      return;
    }
    try {
      state.preview = await api("/api/notes/preview", { method: "POST", body: JSON.stringify({ note: text }) });
      if (box) box.textContent = previewLine();
    } catch (_) {
      /* preview is optional */
    }
  }

  async function boot() {
    try {
      el.bootSub.textContent = "连接服务并 fork 基座快照…";
      state.status = await api("/api/health");
      if (!state.status.ok && state.status.error) throw new Error(state.status.error);
      const ev = state.status.event_count != null ? ` · ${state.status.event_count} 条事件` : "";
      el.bootSub.textContent = `已加载 ${state.status.run_id}${ev}`;
      await Promise.all([loadResidents(), loadWorkRecords(), loadProfile()]);
      el.boot.classList.add("hidden");
      el.app.classList.remove("hidden");
      el.app.classList.add("flex");
      go("agent");
    } catch (err) {
      el.bootSub.innerHTML = `<span class="text-error">${escapeHtml(err.message)}</span><br/><span class="text-xs">请确认已有活库（data/carememory.sqlite）或 llm_events 快照</span>`;
    }
  }

  boot();
})();
