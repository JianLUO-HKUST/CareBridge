'use strict';
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths = {
 home:'M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z',
 person:'M20 21v-2a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v2M16 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
 calendar:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7 3v4m10-4v4M3 11h18m-14 4h3m4 0h3',
 leaf:'M20 3C8 2 2 8 5 15s15 4 15-12ZM4 21 16 9',
 arrow:'m9 5 7 7-7 7', back:'m15 5-7 7 7 7', plus:'M12 5v14M5 12h14',
 pulse:'M3 12h4l3-8 4 16 3-8h4', check:'m5 12 4 4L19 6', close:'m6 6 12 12M6 18 18 6',
 record:'M8 3h8l4 4v14H4V3Zm0 6h5M8 13h8m-8 4h5', clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2',
 memory:'M12 3v18M12 5C4-1 0 10 5 12c-5 5 2 13 7 6m0-13c8-6 12 5 7 7 5 5-2 13-7 6',
 spark:'m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z',
 link:'m10 14 4-4M8 16l-1 1a4 4 0 0 1-6-6l5-5a4 4 0 0 1 6 0m0 12a4 4 0 0 0 6 0l5-5a4 4 0 0 0-6-6l-1 1',
 music:'M9 18V5l11-2v13M9 8l11-2M9 18c0 4-7 4-7 0s7-4 7 0m11-2c0 4-7 4-7 0s7-4 7 0',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0V5Zm-3 7a6 6 0 0 0 12 0M12 18v4m-4 0h8',
 camera:'M4 7h3l2-3h6l2 3h3a1 1 0 0 1 1 1v12H3V8a1 1 0 0 1 1-1Zm12 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
 photo:'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Zm0 11 4.5-4.5 3.5 3.5 3-3 5 5M9 9.5a1.2 1.2 0 1 1 0 .01',
 send:'M22 2 11 13M22 2l-7 20-4-9-9-4 20-7Z',
 upload:'M12 16V4m0 0-4 4m4-4 4 4M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2',
 keyboard:'M3 6h18a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Zm4 4h.01M11 10h.01M15 10h.01M19 10h.01M7 14h10',
 swap:'M7 7h12m0 0-3-3m3 3-3 3M17 17H5m0 0 3-3m-3 3 3 3',
 chat:'M21 14a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z',
 search:'m21 21-4.3-4.3M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14Z',
 edit:'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z',
 trash:'M3 6h18M8 6V4h8v2m-9 0 1 14h8l1-14'
};
const icon = (name) => `<svg class="icon" viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name] || paths.record}"/></svg>`;
const badge = (s, type='') => `<span class="badge ${type}">${esc(s)}</span>`;
const fmtDate = s => `${Number(s.slice(5,7))}月${Number(s.slice(8,10))}日`;
const pct = v => Number.isFinite(v) ? `${Math.round(v * 100)}%` : '未记录';
const defaultDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
const S = {day:new URLSearchParams(location.search).get('as_of') || defaultDay, overview:null, residents:[], activeResidentId:'', activities:null, records:[], nursing:null, history:null, insights:null, memory:null, loop:null, rhythm:null, modules:null, agentSessions:null, residentItems:[], residentTab:'basic', residentLifeFilter:'all', residentLifeLimit:10};
function currentResident() {
 if(S.activeResidentId && S.residents.length) {
  const found=S.residents.find(x=>x.resident_id===S.activeResidentId);
  if(found) return found;
 }
 return S.residents[0] || S.overview?.resident || {};
}
function isPrimaryResident() {
 const r=currentResident();
 return !S.overview?.resident?.resident_id || r.resident_id===S.overview.resident.resident_id;
}
let controller;
function page() { return location.hash.slice(1) || 'records'; }
function heading(title, sub) { return `<div class="page-heading"><div><h1>${title}</h1>${sub ? `<p>${sub}</p>` : ''}</div><button class="date-button" data-action="scene">${icon('calendar')} ${fmtDate(S.day)}</button></div>`; }
function section(title, more='', target='') { return `<div class="section-head"><h2>${title}</h2>${more ? `<a class="text-link" href="#${target}">${more} ${icon('arrow')}</a>` : ''}</div>`; }
function empty(text) { return `<div class="empty">${icon('record')}<p>${text}</p></div>`; }
function taskRows(tasks) {
 return tasks.map(t => {
 const done = S.overview.plan?.feedback?.taskId === t.id && S.overview.plan.feedback.completion === '完成';
 return `<button class="task-row" data-task="${t.id}"><span class="task-time">${esc(t.time)}</span><span class="task-copy"><strong>${esc(t.title)}</strong><small>${esc(t.type)}</small></span><span class="task-state ${done?'done':''}">${done?icon('check'):icon('arrow')}</span></button>`;
 }).join('');
}
function entry(target, glyph, title, caption, state='') {
 return `<a class="workflow-entry" href="#${target}">
  <span class="tile-icon">${icon(glyph)}</span><span><strong>${title}</strong><small>${caption}</small></span>
  ${state ? badge(state,'amber') : icon('arrow')}
 </a>`;
}
function home() {
 const list=S.residents.length ? S.residents : (S.overview?.resident ? [S.overview.resident] : []);
 const cards=list.map(r=>`<button type="button" class="hero hero-btn" data-select-resident="${esc(r.resident_id)}"><div class="hero-top"><div class="avatar">${esc((r.full_name || '长').slice(0,1))}</div>
 <div class="hero-meta"><h2>${esc(r.full_name || r.display_name)}</h2><p>${esc(r.room)} ${esc(r.bed)}${r.care_level ? ` · ${esc(r.care_level)}` : ''}</p></div>
 <span class="hero-link">老人档案 ${icon('arrow')}</span></div></button>`).join('');
 return heading('照护工作台','')+`
 <div class="resident-roster">${cards}</div>
 <button type="button" class="button home-capture" data-action="add-resident">${icon('plus')} 添加新的照护对象</button>`;
}
function residentBasicTab(r, d) {
 const prefLang = r.locale_context?.preferred_spoken_language ? `${r.locale_context.preferred_spoken_language}优先` : '普通话优先';
 const prefItems = Array.isArray(r.preference_items) && r.preference_items.length ? r.preference_items : (r.preferences || []).map(text=>({text, source:'seed'}));
 const prefs = prefItems.map((x,i)=>`<div class="pref-item" data-pref-idx="${i}">
  <div class="pref-actions"><button type="button" class="pref-act edit" data-action="pref-edit" data-idx="${i}">${icon('edit')}<span>编辑</span></button><button type="button" class="pref-act del" data-action="pref-delete" data-idx="${i}">${icon('trash')}<span>删除</span></button></div>
  <div class="pref-content">${icon('leaf')}<span>${esc(x.text)}${x.source==='observed'?' <em class="pref-tag">日常观察</em>':''}</span></div>
 </div>`).join('');
 const prefBlock = prefItems.length
  ? `<div class="preference pref-list">${prefs}</div><p class="form-help pref-hint">${prefItems.length>5?`共 ${prefItems.length} 条，上下滑动查看更多 · `:''}长按拖动可调整顺序，向左滑可编辑或删除</p>`
  : '<div class="preference"><p class="form-help">暂未填写，可点击右上角“手动新增”补充</p></div>';
 const conditions = (r.health_background?.known_conditions || []).map(esc).join('；') || '暂无记录';
 const ageNum = r.age ?? r.age_on_2026_08_30;
 const ageText = (ageNum !== '' && ageNum !== null && ageNum !== undefined) ? `${ageNum}岁 · ` : '';
 return `<div class="profile-card">
  <div class="profile-head-row">
   <div class="profile-person"><div class="avatar">${esc((r.full_name || '长').slice(0,1))}</div><div><h2>${esc(r.full_name)}</h2><p>${ageText}${esc(r.sex)} · ${esc(r.room)} ${esc(r.bed)}</p></div></div>
   ${editChip('basic')}
  </div>
  <div class="tag-row">${badge(r.care_level)}${badge(prefLang,'gray')}</div>
  <dl class="info-grid info-grid-2">
   <div><dt>出生日期</dt><dd>${esc(r.birth_date || '未填写')}</dd></div>
   <div><dt>入院日期</dt><dd>${esc(r.admission_date || '未填写')}</dd></div>
   <div><dt>沟通习惯</dt><dd>${esc(r.locale_context?.secondary_language || '未填写')}</dd></div>
   <div><dt>家属联系</dt><dd>${esc([r.emergency_contact?.relationship, r.emergency_contact?.display_name].filter(Boolean).join(' · ') || '未填写')}</dd></div>
  </dl>
 </div>
 <section class="section"><div class="section-head"><h2>爱好</h2><button type="button" class="profile-edit-btn" data-action="pref-add">${icon('plus')}<span>手动新增</span></button></div>${prefBlock}</section>
 <section class="section"><div class="section-head"><h2>日常照护要点</h2>${editChip('care')}</div><div class="list-card"><div class="list-row"><span class="row-label">行动与转移</span><p>${esc(r.mobility?.usual || '')}</p></div><div class="list-row"><span class="row-label">既往档案</span><p>${conditions}</p></div><div class="list-row"><span class="row-label">饮食偏好</span><p>${esc(r.health_background?.dentition_diet || '')}</p></div><div class="list-row"><span class="row-label">当日血压</span><p>${d?`${d.morning_sbp}/${d.morning_dbp} mmHg（早） · ${d.evening_sbp}/${d.evening_dbp} mmHg（晚）`:'未记录'}</p></div></div></section>`;
}
function residentTimelineItems() {
 const evCategories={activity:'活动',health:'健康观察',sleep:'睡眠',social:'社交',mood_signal:'情绪与参与',care_delivery:'照护记录',context:'环境情境'};
 const list=[];
 if(isPrimaryResident()) {
  for (const e of (S.memory?.events || [])) {
   const mods=(e.sources || []).map(s=>s.module).filter(Boolean);
   let group='nursing', label=evCategories[e.category] || '护理观察', badgeType='gray';
   if(mods.includes('plantcog')) { group='module'; label='园艺共护'; badgeType=''; }
   else if(mods.includes('rhythm_hand_heal')) { group='module'; label='节奏手愈'; badgeType=''; }
   const timeStr=String(e.occurred_at || '');
   list.push({
    kind:'memory',
    id:e.memory_id,
    group,
    label,
    badgeType,
    sortKey:timeStr,
    timeText:timeStr.length>=16?`${fmtDate(timeStr)} ${timeStr.slice(11,16)}`:fmtDate(timeStr),
    title:e.predicate || label,
    body:e.value || e.source_excerpt || '',
   });
  }
 }
 for (const it of (S.residentItems || [])) {
  const dateStr=String(it.item_date || '');
  const timePart=String(it.created_at || '').slice(11,16) || '00:00';
  list.push({
   kind:'manual',
   id:it.item_id,
   group:'manual',
   label:`档案补充 · ${it.category_zh || '生活照料'}`,
   badgeType:'amber',
   sortKey:`${dateStr}T${timePart}`,
   timeText:`${fmtDate(dateStr)}${it.created_by ? ' · ' + it.created_by : ''}`,
   title:it.title || '',
   body:it.note || '',
  });
 }
 return list.sort((a,b)=>b.sortKey.localeCompare(a.sortKey));
}
function residentActivityTab() {
 const rows=S.overview.recent_daily || [], max=Math.max(35,...rows.map(x=>x.activity_minutes));
 const filter=S.residentLifeFilter || 'all';
 const allItems=residentTimelineItems();
 const items=filter==='all'?allItems:allItems.filter(x=>x.group===filter);
 const limit=S.residentLifeLimit || 10;
 const visible=items.slice(0, limit);
 const remaining=items.length - visible.length;
 const filters=[['all','全部'],['module','模块活动'],['nursing','护理观察'],['manual','档案补充']];
 const timelineHtml=visible.map(it=>{
  if(it.kind==='memory') {
   return `<div class="resident-tl-item tl-${it.group}">
    <button type="button" class="resident-tl-card" data-memory-event="${esc(it.id)}">
     <div class="resident-tl-meta"><small>${esc(it.timeText)}</small>${badge(it.label, it.badgeType)}</div>
     <h3>${esc(it.title)}</h3>
     ${it.body?`<p>${esc(it.body)}</p>`:''}
    </button>
   </div>`;
  }
  return `<div class="resident-tl-item tl-manual">
   <div class="resident-tl-card is-static">
    <div class="resident-tl-meta">
     <small>${esc(it.timeText)}</small>
     <div class="resident-tl-actions">${badge(it.label, it.badgeType)}<button type="button" class="personal-del-btn" data-item-delete="${esc(it.id)}" aria-label="删除记录">${icon('trash')}</button></div>
    </div>
    <h3>${esc(it.title)}</h3>
    ${it.body?`<p>${esc(it.body)}</p>`:''}
   </div>
  </div>`;
 }).join('');
 return `<section class="section" style="margin-top:0">${section('最近 7 天活动')}<div class="chart-card"><div class="bar-chart">${rows.map(x=>`<div class="bar-col"><b>${x.activity_minutes}</b><i style="height:${Math.max(3,x.activity_minutes/max*90)}px;${x.date===S.day?'background:var(--primary)':''}"></i><small>${Number(x.date.slice(8))}日</small></div>`).join('') || '<p class="form-help">最近7天暂无活动统计</p>'}</div><p class="source-note">每日活动总时长（分钟）</p></div></section>
 <section class="section">
  <div class="section-head"><h2>活动与记录时间线</h2><button type="button" class="text-link-btn" data-action="add-resident-item">${icon('plus')} 补充记录</button></div>
  <div class="life-filter-row">${filters.map(([id,label])=>`<button type="button" class="life-pill ${filter===id?'active':''}" data-life-filter="${id}">${label}</button>`).join('')}</div>
  ${items.length?`<div class="resident-timeline">${timelineHtml}</div>`:`<div class="empty">${icon('record')}<p>${filter==='all'?'还没有活动或生活记录，完成护理确认、开展活动或点击右上角补充记录后会显示在这里。':'当前分类下暂无记录。'}</p></div>`}
  ${remaining>0?`<button type="button" class="button secondary" style="margin-top:12px" data-action="more-resident-life">展开更多（还有 ${remaining} 条）</button>`:(items.length>10?`<button type="button" class="button secondary" style="margin-top:12px" data-action="collapse-resident-life">收起，仅看最近 10 条</button>`:'')}
 </section>
 ${entry('memory','memory','照护记忆','查看全部已确认事件与原始依据')}`;
}
function residentInsightsTab() {
 if(!isPrimaryResident()) {
  return `<div class="insight-summary-card">
   <div class="insight-summary-head"><span class="tile-icon">${icon('spark')}</span><div><h2>近况观察与建议</h2><small>基于近期照护与活动记录整理</small></div></div>
   <p class="insight-summary-text">这位长者刚刚建档，随着日常护理观察和活动记录不断补充，这里会自动整理近况变化与当班留意事项。</p>
  </div>`;
 }
 const ins=S.insights || {};
 const summary=ins.summary || '近期整体状态平稳，暂未发现明显异常波动。';
 const latest=ins.latest_highlight;
 const trendBrief=ins.trend_brief || '';
 const activeFollowUps=(ins.follow_ups || []).filter(fu=>!['done','closed','completed'].includes(String(fu.status || 'open').toLowerCase()));
 const pendingFacts=ins.pending_facts || [];
 const trends=ins.trends || [];
 const confirmedFacts=ins.confirmed_facts || [];
 const detailCount=trends.length + confirmedFacts.length;
 const renderFollowUpCard=fu=>{
  const brief=fu.action_brief || fu.suggested_action || fu.question_to_confirm || '';
  const hasMore=Boolean(fu.question_to_confirm || (fu.suggested_action && fu.suggested_action!==brief));
  return `<article class="insight-alert-card">
   <div class="insight-alert-head"><strong>${esc(fu.title)}</strong>${badge(fu.priority_zh || '建议留意', fu.priority==='high'?'amber':'gray')}</div>
   ${brief?`<p class="insight-alert-a">${esc(brief)}</p>`:''}
   ${hasMore?`<details class="insight-reason"><summary>查看原因与详情</summary><div class="insight-reason-body">${fu.question_to_confirm?`<p><strong>原因：</strong>${esc(fu.question_to_confirm)}</p>`:''}${fu.suggested_action?`<p><strong>完整做法：</strong>${esc(fu.suggested_action)}</p>`:''}</div></details>`:''}
  </article>`;
 };
 const careFollowUps=activeFollowUps.filter(fu=>!fu.is_audit);
 const auditFollowUps=activeFollowUps.filter(fu=>fu.is_audit);
 const topFollowUps=careFollowUps.slice(0,3);
 const moreFollowUps=[...careFollowUps.slice(3), ...auditFollowUps];
 const moreLabel=auditFollowUps.length?`更多提醒（含记录核对 · ${moreFollowUps.length} 条）`:`查看更多建议（${moreFollowUps.length} 条）`;
 const followUpHtml=(topFollowUps.length || moreFollowUps.length)?`<section class="section">${section('当班建议留意')}${topFollowUps.length?`<div class="insight-alert-list">${topFollowUps.map(renderFollowUpCard).join('')}</div>`:''}${moreFollowUps.length?`<details class="disclosure" style="${topFollowUps.length?'margin-top:10px':''}"><summary>${moreLabel}</summary><div class="insight-alert-list" style="margin-top:10px">${moreFollowUps.map(renderFollowUpCard).join('')}</div></details>`:''}</section>`:'';
 const pendingHtml=pendingFacts.length?`<section class="section fact-section">
  <div class="section-head"><h2>待确认的新发现</h2>${badge(pendingFacts.length+' 条','amber')}</div>
  ${pendingFacts.map(f=>NursingUI.pendingFactCard ? NursingUI.pendingFactCard(f) : '').join('')}
 </section>`:'';
 const trendRows=trends.map(t=>`<div class="list-row"><span class="row-label">${esc(t.dimension_zh || t.dimension)} · ${esc(t.window_start || '')}～${esc(t.window_end || '')} ${badge(t.severity_zh || '建议留意', t.severity==='high'?'amber':'gray')}</span><p>${esc(t.content || '')}</p></div>`).join('');
 const factRows=confirmedFacts.map(f=>`<div class="list-row"><span class="row-label">${esc(f.predicate)}</span><p>${esc(f.value)}</p></div>`).join('');
 const detailsHtml=detailCount?`<details class="disclosure section"><summary>查看变化趋势与长期记录（${detailCount} 条）</summary>
  ${trendRows?`<div class="insight-sub-label">近期变化趋势</div><div class="list-card">${trendRows}</div>`:''}
  ${factRows?`<div class="insight-sub-label">已确认的长期习惯与事实</div><div class="list-card">${factRows}</div>`:''}
 </details>`:'';
 const summaryBody=(latest || trendBrief)
  ? `<div class="insight-brief-list">
      ${latest?`<div class="insight-brief-row"><span class="insight-brief-tag">最新动态</span><p>${esc(latest.date_zh ? latest.date_zh + ' ' : '')}${esc(latest.text)}</p></div>`:''}
      ${trendBrief?`<div class="insight-brief-row"><span class="insight-brief-tag">近期趋势</span><p>${esc(trendBrief)}</p></div>`:''}
     </div>`
  : `<p class="insight-summary-text">${esc(summary)}</p>`;
 return `<div class="insight-summary-card">
  <div class="insight-summary-head"><span class="tile-icon">${icon('spark')}</span><div><h2>近况观察与建议</h2><small>基于近期照护与活动记录整理</small></div></div>
  ${summaryBody}
 </div>
 ${followUpHtml}
 ${pendingHtml}
 ${detailsHtml}
 ${entry('memory','memory','查看照护记忆','核对已确认事件与原始依据')}`;
}
function resident() {
 const r=currentResident(), d=isPrimaryResident() ? S.overview.daily : null;
 const tab=S.residentTab || 'basic';
 const pendingInsightCount=isPrimaryResident()
  ? ((S.insights?.pending_facts || []).length + (S.insights?.follow_ups || []).filter(fu=>!fu.is_audit && !['done','closed','completed'].includes(String(fu.status || 'open').toLowerCase())).length)
  : 0;
 const tabs=[
  ['basic', '基本档案', 0],
  ['activity', '活动与记录', 0],
  ['insights', 'AI 建议', pendingInsightCount],
 ];
 const tabBar=`<div class="resident-tabs" role="tablist">${tabs.map(([id,label,count])=>`<button type="button" role="tab" aria-selected="${tab===id?'true':'false'}" class="${tab===id?'active':''}" data-resident-tab="${id}"><span>${label}</span>${count?`<em class="tab-count">${count}</em>`:''}</button>`).join('')}</div>`;
 const body=tab==='activity'?residentActivityTab():tab==='insights'?residentInsightsTab():residentBasicTab(r, d);
 return `<a class="page-back" href="#home">${icon('back')} 返回工作台</a>` + heading('老人档案','') + tabBar + body;
}
function openAddResidentSheet() {
 detail('添加新的照护对象', `<form id="add-resident-form" class="nursing-form resident-sheet-form">
  <div class="form-row-2">
   <label>长者姓名<input name="full_name" placeholder="例如：李建国" maxlength="40" required></label>
   <label>性别<select name="sex"><option value="女">女</option><option value="男">男</option></select></label>
  </div>
  <div class="form-row-2">
   <label>出生日期（选填）<input name="birth_date" type="date" max="${esc(S.day)}"></label>
   <label>入院日期<input name="admission_date" type="date" value="${esc(S.day)}" required></label>
  </div>
  <div class="form-row-2">
   <label>房间<input name="room" placeholder="例如：2号楼 208室" maxlength="60" required></label>
   <label>床位<input name="bed" placeholder="例如：B床" maxlength="40" required></label>
  </div>
  <div class="form-row-2">
   <label>护理等级<select name="care_level">
    <option value="三级护理">三级护理</option>
    <option value="二级护理" selected>二级护理</option>
    <option value="一级护理">一级护理</option>
    <option value="特级护理">特级护理</option>
   </select></label>
   <label>常用语言<input name="preferred_spoken_language" value="普通话" maxlength="40"></label>
  </div>
  <div class="form-row-2">
   <label>家属关系（选填）<input name="emergency_relationship" placeholder="例如：儿子" maxlength="40"></label>
   <label>家属称呼（选填）<input name="emergency_display_name" placeholder="例如：李先生" maxlength="60"></label>
  </div>
  <label>平时的爱好（选填，每行一条）<textarea name="preferences" rows="3" maxlength="1000" placeholder="例如：听戏曲、散步、养花"></textarea></label>
  <label>行动与饮食备注（选填）<textarea name="mobility_usual" rows="2" maxlength="300" placeholder="例如：需助行器辅助行走，饮食偏软烂"></textarea></label>
  <p class="form-error" id="resident-form-error" role="alert"></p>
  <button class="button" type="submit">保存并添加</button>
 </form>`);
}
const PROFILE_EDIT_MODULES = {
 basic: {
  title:'编辑基本信息',
  fields:r=>`<div class="form-row-2">
   <label>房间<input name="room" value="${esc(r.room || '')}" maxlength="60" required></label>
   <label>床位<input name="bed" value="${esc(r.bed || '')}" maxlength="40" required></label>
  </div>
  <div class="form-row-2">
   <label>护理等级<input name="care_level" value="${esc(r.care_level || '')}" maxlength="40" required></label>
   <label>常用语言<input name="preferred_spoken_language" value="${esc(r.locale_context?.preferred_spoken_language || '普通话')}" maxlength="40" required></label>
  </div>
  <label>沟通习惯<input name="secondary_language" value="${esc(r.locale_context?.secondary_language || '')}" maxlength="80" required></label>
  <div class="form-row-2">
   <label>家属关系<input name="emergency_relationship" value="${esc(r.emergency_contact?.relationship || '')}" maxlength="40" required></label>
   <label>家属称呼<input name="emergency_display_name" value="${esc(r.emergency_contact?.display_name || '')}" maxlength="60" required></label>
  </div>`,
 },
 care: {
  title:'编辑日常照护要点',
  fields:r=>`<label>行动与转移<textarea name="mobility_usual" rows="3" maxlength="300" required>${esc(r.mobility?.usual || '')}</textarea></label>
  <label>既往档案（每行一条）<textarea name="known_conditions" rows="4" maxlength="1000">${esc((r.health_background?.known_conditions || []).join('\n'))}</textarea></label>
  <label>饮食偏好<textarea name="dentition_diet" rows="3" maxlength="200" required>${esc(r.health_background?.dentition_diet || '')}</textarea></label>`,
 },
};
function editChip(module, label='编辑') {
 return `<button type="button" class="profile-edit-btn" data-action="edit-profile" data-module="${module}">${icon('edit')}<span>${label}</span></button>`;
}
function openProfileEditSheet(module='living') {
 const cfg=PROFILE_EDIT_MODULES[module] || PROFILE_EDIT_MODULES.living;
 const r=currentResident();
 const title=typeof cfg.title==='function'?cfg.title(r):cfg.title;
 detail(title, `<form id="resident-profile-form" class="nursing-form resident-sheet-form">
  ${cfg.fields(r)}
  <p class="form-error" id="resident-form-error" role="alert"></p>
  <button class="button" type="submit">保存修改</button>
 </form>`);
}
function prefTexts(r) {
 return (Array.isArray(r.preference_items) && r.preference_items.length ? r.preference_items.map(x=>x.text) : (r.preferences || [])).map(x=>String(x).trim()).filter(Boolean);
}
async function savePrefs(list, okText) {
 const rid=currentResident().resident_id || '';
 const keepScroll=document.querySelector('.pref-list')?.scrollTop || 0;
 try {
  await sendJson(`/api/v0/resident/profile?as_of=${encodeURIComponent(S.day)}&resident_id=${encodeURIComponent(rid)}`, 'PATCH', {preferences:list});
  await load();
  const box=document.querySelector('.pref-list'); if(box) box.scrollTop=keepScroll;
  if(okText) toast(okText);
  return true;
 } catch(err) { toast(err.message); render(); return false; }
}
function openPrefSheet(idx) {
 const list=prefTexts(currentResident());
 const editing=idx>=0 && idx<list.length;
 detail(editing?'编辑爱好':'手动新增爱好', `<form id="pref-form" class="nursing-form resident-sheet-form" data-idx="${editing?idx:-1}">
  <label>${editing?'爱好内容':'写一条爱好'}<input name="text" value="${editing?esc(list[idx]):''}" maxlength="80" placeholder="例如：听粤曲、晒太阳、看园艺" required autocomplete="off"></label>
  <p class="form-error" id="resident-form-error" role="alert"></p>
  <button class="button" type="submit">${editing?'保存修改':'添加'}</button>
 </form>`);
}
// 爱好列表手势：向左滑出现「编辑 / 删除」，长按后上下拖动调整顺序。
const PrefGesture = (() => {
 const OPEN_W = 132, LONG_MS = 420, MOVE_PX = 8;
 let st = null, openEl = null;
 const items = () => [...document.querySelectorAll('.pref-list .pref-item')];
 const setX = (el, x, animate) => {
  const c = el.querySelector('.pref-content');
  c.style.transition = animate ? 'transform .18s ease' : 'none';
  c.style.transform = x ? `translateX(${x}px)` : '';
  clearTimeout(el._hideT);
  if (x) el.classList.add('revealed');
  else el._hideT = setTimeout(() => el.classList.remove('revealed'), animate ? 200 : 0);
 };
 const closeOpen = () => { if (openEl) { setX(openEl, 0, true); openEl = null; } };
 const finish = () => { if (st) { clearTimeout(st.timer); cancelAnimationFrame(st.raf); st = null; } };
 function startDrag() {
  st.mode = 'drag';
  closeOpen();
  st.box = st.el.parentElement;               // 可滚动的列表容器
  st.rects = items().map(el => ({ top: el.offsetTop, height: el.offsetHeight }));
  st.startScroll = st.box.scrollTop;
  st.lastY = st.startY;
  st.el.classList.add('dragging');
  if (navigator.vibrate) { try { navigator.vibrate(12); } catch (_) {} }
  const tick = () => {
   if (!st || st.mode !== 'drag') return;
   const r = st.box.getBoundingClientRect(), edge = 36;
   if (st.lastY < r.top + edge) st.box.scrollTop -= 7;
   else if (st.lastY > r.bottom - edge) st.box.scrollTop += 7;
   moveDrag(st.lastY);
   st.raf = requestAnimationFrame(tick);
  };
  st.raf = requestAnimationFrame(tick);
 }
 function moveDrag(y) {
  st.lastY = y;
  // 位移 = 手指移动距离 + 列表滚动距离（都在列表内部坐标里计算）
  const dy = y - st.startY + (st.box.scrollTop - st.startScroll), from = st.idx, rects = st.rects, h = rects[from].height;
  st.el.style.transform = `translateY(${dy}px)`;
  const center = rects[from].top + h / 2 + dy;
  let to = from;
  rects.forEach((r, i) => { if (i < from && center < r.top + r.height / 2) to = Math.min(to, i); if (i > from && center > r.top + r.height / 2) to = Math.max(to, i); });
  st.to = to;
  items().forEach((el, i) => {
   if (i === from) return;
   let shift = 0;
   if (from < to && i > from && i <= to) shift = -h;
   if (from > to && i < from && i >= to) shift = h;
   el.style.transition = 'transform .15s ease';
   el.style.transform = shift ? `translateY(${shift}px)` : '';
  });
 }
 function onDown(e) {
  const content = e.target.closest('.pref-content');
  if (!content) { if (!e.target.closest('.pref-act')) closeOpen(); return; }
  if (e.pointerType === 'mouse' && e.button !== 0) return;
  const el = content.closest('.pref-item');
  if (openEl && openEl !== el) closeOpen();
  const idx = Number(el.dataset.prefIdx);
  st = { el, content, idx, pid: e.pointerId, startX: e.clientX, startY: e.clientY, base: openEl === el ? -OPEN_W : 0, mode: 'wait', to: idx };
  st.timer = setTimeout(() => { if (st && st.mode === 'wait') startDrag(); }, LONG_MS);
 }
 function onMove(e) {
  if (!st || e.pointerId !== st.pid) return;
  if (st.mode === 'drag') { e.preventDefault(); moveDrag(e.clientY); return; }
  const dx = e.clientX - st.startX, dy = e.clientY - st.startY;
  if (st.mode === 'wait') {
   if (Math.abs(dx) < MOVE_PX && Math.abs(dy) < MOVE_PX) return;
   clearTimeout(st.timer);
   if (Math.abs(dx) > Math.abs(dy)) { st.mode = 'swipe'; try { st.content.setPointerCapture(e.pointerId); } catch (_) {} }
   else { st.mode = 'scroll'; return; }
  }
  if (st.mode === 'swipe') setX(st.el, Math.max(-OPEN_W, Math.min(0, st.base + dx)), false);
 }
 function onUp(e) {
  if (!st || e.pointerId !== st.pid) return;
  const s = st; finish();
  if (s.mode === 'drag') {
   s.el.classList.remove('dragging');
   const from = s.idx, to = s.to;
   items().forEach(el => { el.style.transition = ''; el.style.transform = ''; });
   if (to !== from) {
    const list = prefTexts(currentResident());
    const [moved] = list.splice(from, 1);
    list.splice(to, 0, moved);
    savePrefs(list, '顺序已调整');
   }
   return;
  }
  if (s.mode === 'swipe') {
   const dx = e.clientX - s.startX, x = Math.max(-OPEN_W, Math.min(0, s.base + dx));
   if (x < -OPEN_W / 2) { setX(s.el, -OPEN_W, true); openEl = s.el; } else { setX(s.el, 0, true); if (openEl === s.el) openEl = null; }
   return;
  }
  if (s.mode === 'wait' && openEl === s.el) closeOpen();
 }
 function onCancel(e) {
  if (!st || e.pointerId !== st.pid) return;
  const s = st; finish();
  if (s.mode === 'drag') { s.el.classList.remove('dragging'); items().forEach(el => { el.style.transition = ''; el.style.transform = ''; }); }
  else if (s.mode === 'swipe') closeOpen();
 }
 document.addEventListener('pointerdown', onDown);
 document.addEventListener('pointermove', onMove, { passive: false });
 document.addEventListener('pointerup', onUp);
 document.addEventListener('pointercancel', onCancel);
 // 长按进入拖动后，阻止页面跟着滚动；同时屏蔽长按弹出的系统菜单。
 document.addEventListener('touchmove', e => { if (st && st.mode === 'drag' && e.cancelable) e.preventDefault(); }, { passive: false });
 document.addEventListener('contextmenu', e => { if (e.target.closest('.pref-item')) e.preventDefault(); });
 return { closeOpen };
})();
function openAddItemSheet() {
 detail('补充一条记录', `<form id="resident-item-form" class="nursing-form resident-sheet-form">
  <label>记录内容<input name="title" placeholder="例如：女儿下午来探视，一起听了粤曲" maxlength="80" required></label>
  <div class="form-row-2">
   <label>记录分类<select name="category">
    <option value="life">生活照料</option>
    <option value="visit">家属探视</option>
    <option value="medication">用药记录</option>
    <option value="followup">复诊随访</option>
    <option value="other">其他记录</option>
   </select></label>
   <label>发生日期<input name="item_date" type="date" value="${esc(S.day)}" required></label>
  </div>
  <label>补充说明（选填）<textarea name="note" rows="3" maxlength="300" placeholder="可补充具体细节、时间点或现场反应…"></textarea></label>
  <p class="form-error" id="resident-form-error" role="alert"></p>
  <button class="button" type="submit">保存记录</button>
 </form>`);
}
function plans() {
 const p=S.overview.plan;
 return heading('照护计划','')+LoopUI.panel()+`<details class="disclosure section"><summary>历史计划</summary><div class="section-head"><h2>${fmtDate(S.day)}的安排</h2></div><div class="plan-card">${p?taskRows(p.tasks):empty('该日期暂无历史计划。')}</div>${p?`<section class="section">${section('已记录的执行反馈')}<div class="list-card"><div class="list-row"><span class="row-label">${esc(p.feedback.completion)} · ${esc(p.feedback.condition)}</span><p>${esc(p.feedback.note)}</p></div></div></section><a class="button" href="/workbench/health-plan?as_of=${S.day}">${icon('calendar')} 打开健康计划工作台 ${icon('arrow')}</a>`:''}</details>`;
}
function activityHistory(garden) {
 const list=[...(garden?S.activities.garden:S.activities.rhythm)].reverse();
 return `<details class="disclosure section"><summary>历史记录 · ${list.length} 次</summary>${list.map(s=>garden?`<button class="activity-item" data-garden="${esc(s.activity_id)}"><div class="activity-top"><span class="tile-icon">${icon('leaf')}</span><div><h3>${esc(s.input.garden_context.plant_name)} · 园艺共护</h3><span class="activity-date">${fmtDate(s.activity_time)} ${esc(s.activity_time.slice(11,16))}</span></div>${icon('arrow')}</div><p>${esc(s.output.activity_record.elder_confirmed_decision)}</p><div class="inline-stats"><span>${s.input.session_context.planned_duration_min} 分钟计划时长</span><span>${s.output.activity_record.completed_blocks.length} 个活动环节</span>${badge(s.output.activity_record.confirmation.status==='confirmed'?'已确认':'待确认')}</div></button>`:`<button class="activity-item" data-rhythm="${esc(s.session_id)}"><div class="activity-top"><span class="tile-icon">${icon('music')}</span><div><h3>双手节奏训练</h3><span class="activity-date">${fmtDate(s.started_at)} ${esc(s.started_at.slice(11,16))}</span></div>${icon('arrow')}</div><div class="inline-stats"><span>总准确率 <strong>${pct(s.output.overall_accuracy)}</strong></span><span>训练 ${Math.floor(s.output.training_duration_s/60)}分${s.output.training_duration_s%60}秒</span></div><p>${esc(s.care_context.note)}</p></button>`).join('') || empty('截至这个日期，尚无活动记录。')}</details>`;
}
function activities() {
 const count=LoopUI.pendingGardenCount();
 return heading('活动与训练','')+`<div class="activity-entries">
 ${entry('garden','leaf','园艺共护','查看安排、开展活动与记录反馈',count ? count+' 项待处理' : '')}
 ${entry('rhythm','music','节奏手愈','开始训练或核对结果')}
 </div>`;
}
function gardenPage() {
 return heading('园艺共护','')+`<a class="page-back" href="#activities">${icon('back')} 返回活动</a>`+
 LoopUI.activities()+activityHistory(true);
}
const modality={voice_transcript:'语音转写',paper_form_photo_description:'表单照片',text:'文字记录',free_text:'文字记录'};
function review(d) { return d?.review_status==='pending_review' ? badge('待确认','amber') : badge(d?.review_status==='edited_then_confirmed'?'修改后确认':'已确认'); }
function records() {
 return NursingUI.workspace();
}
function memory() { return NursingUI.memory(); }
function connections() {
 const m=S.modules;
 return heading('应用状态','')+`<div class="list-card">${m?m.modules.map(x=>
  `<div class="status-item"><span class="tile-icon">${icon('link')}</span><div class="status-copy"><strong>${esc(x.title)}</strong></div>
  ${badge(x.status==='ready'?'可用':'暂不可用',x.status==='ready'?'':'amber')}</div>`).join(''):empty('正在检查…')}</div>
  <button class="button secondary" data-action="refresh-modules">重新检查</button>`;
}
function render() {
 if(!S.overview) return;
 const route=page(), pages={home,resident,plans,activities,garden:gardenPage,records, 'records-history':()=>NursingUI.historyView(), memory,connections,rhythm:RhythmUI.panel,compose:CaptureUI.compose,handover:HandoverUI.panel,family:FamilyUI.panel};
 const subbar=$('#records-subbar');
 if(subbar) {
  if(route==='records' || route==='compose') {
   subbar.innerHTML=heading('记下一次照护','')+`<a class="records-subbar-link" href="#records-history"><span class="records-subbar-copy">${icon('clock')}<strong>历史护理记录</strong></span><span class="records-subbar-action">查看 ${icon('arrow')}</span></a>`;
  } else {
   subbar.innerHTML='';
  }
 }
 $('#app').innerHTML=route.startsWith('garden-run/')?LoopUI.garden():route.startsWith('review/')?NursingUI.review():(pages[route] || records)();
 const active=route.startsWith('review/')||['records','records-history','compose'].includes(route)?'records':
  route.startsWith('garden-run/')||['rhythm','garden'].includes(route)?'activities':
  ['resident','memory','family','handover','connections'].includes(route)?'home':route;
 $('.bottom-nav').innerHTML=[['records','record','记录'],['home','home','工作台'],['plans','calendar','计划'],['activities','leaf','活动']].map(([id,i,label])=>`<a href="#${id}" class="${active===id?'active':''}" ${active===id?'aria-current="page"':''}>${icon(i)}<span>${label}</span></a>`).join('');
 $('#connection-button').innerHTML=icon('link');
 NursingUI.mount(route);
 LoopUI.mount(route);
 CaptureUI.mount(route);
 HandoverUI.mount(route);
 FamilyUI.mount(route);
 if(route==='connections' && !S.modules) refreshModules();
}
async function request(path, signal) { const r=await fetch(path,{signal}); const d=await r.json(); if(!r.ok) throw Error(d.error || '数据暂时无法读取'); return d; }
async function sendJson(path, method, body) {
 const opts={method, headers:{}};
 if(body!==undefined) { opts.headers['Content-Type']='application/json'; opts.body=JSON.stringify(body); }
 const r=await fetch(path, opts);
 const d=await r.json();
 if(!r.ok) throw Error(d.error || '操作暂时无法完成');
 return d;
}
async function load() {
 controller?.abort(); controller=new AbortController();
 try {
 const q=`?as_of=${encodeURIComponent(S.day)}`;
 const ridQuery=S.activeResidentId ? `&resident_id=${encodeURIComponent(S.activeResidentId)}` : '';
 const [o,resList,a,r,n,m,l,rh,h,ins,it,ag]=await Promise.all([
  ...['/api/v0/overview','/api/v0/residents','/api/v0/activities','/api/v0/records','/api/v0/nursing',
   '/api/v0/memory','/api/v0/loop','/api/v0/rhythm','/api/v0/nursing/history','/api/v0/memory/insights',
   `/api/v0/resident/items${q}${ridQuery}`,
   '/api/v0/nursing/agent/sessions'
  ].map(p=>request(p.includes('?')?p:p+q,controller.signal))
 ]);
 S.overview=o; S.residents=resList.items || [o.resident];
 if(!S.activeResidentId || !S.residents.some(x=>x.resident_id===S.activeResidentId)) {
  S.activeResidentId=S.residents[0]?.resident_id || o.resident.resident_id;
 }
 S.activities=a; S.records=r.items; S.nursing=n; S.memory=m; S.loop=l; S.rhythm=rh; S.history=h; S.insights=ins; S.residentItems=it.items || []; S.agentSessions=ag;
 if(NursingUI.syncAgent) await NursingUI.syncAgent(ag);
 render();
 } catch(e) { if(e.name!=='AbortError') $('#app').innerHTML=`<div class="empty"><h2>暂时无法读取数据</h2><p>${esc(e.message)}</p><a class="button" href="/">返回首页</a></div>`; }
}
async function loadResidentItems(rid) {
 try {
  const it=await request(`/api/v0/resident/items?as_of=${encodeURIComponent(S.day)}&resident_id=${encodeURIComponent(rid)}`);
  S.residentItems=it.items || [];
  render();
 } catch(err) { toast(err.message); }
}
async function refreshModules() { try { S.modules=await request('/api/v0/modules'); if(page()==='connections')render(); } catch(e) { toast(e.message); } }
function toast(text) { $('#toast').textContent=text; $('#toast').classList.add('visible'); setTimeout(()=>$('#toast').classList.remove('visible'),3000); }
function detail(title,body) {
 $('#detail-content').innerHTML=`<div class="sheet-title"><h2>${esc(title)}</h2><button class="icon-button" data-close="detail-dialog" aria-label="关闭">${icon('close')}</button></div>${body}`;
 $('#detail-dialog').showModal();
}
function block(title,body) { return `<div class="detail-block"><h3>${esc(title)}</h3><div class="detail-body">${body}</div></div>`; }
function scene() {
 $('#scene-content').innerHTML=`<div class="sheet-title"><h2>选择日期</h2><button class="icon-button" data-close="scene-dialog" aria-label="关闭">${icon('close')}</button></div><p class="module-description">选择要查看的记录日期。</p>${S.overview.scenarios.map(x=>`<button class="scenario-option ${x.date===S.day?'selected':''}" data-date="${x.date}"><span><strong>${x.label}</strong><small>2026年${fmtDate(x.date)}</small></span>${x.date===S.day?icon('check'):icon('arrow')}</button>`).join('')}<label class="date-field">其他历史日期<input id="custom-date" type="date" min="2026-06-01" max="${S.overview.latest_day}" value="${S.day}"></label><button class="button" data-action="custom-date">查看这个日期</button>`;
 $('#scene-dialog').showModal();
}
function changeDate(day) {
 if(!/^\d{4}-\d{2}-\d{2}$/.test(day) || day<'2026-06-01' || day>S.overview.latest_day) return toast('请选择2026年6月1日至今天之间的日期');
 S.day=day; const url=new URL(location.href); url.searchParams.set('as_of',day); history.replaceState(null,'',url); $('#scene-dialog').close(); load();
}
const fieldLabels={record_types:'记录类型',sleep:'睡眠',hours:'小时',night_awakenings:'夜醒次数',activity:'活动',minutes:'分钟',room_exit_count:'出房次数',location_pattern:'活动区域',meal:'进食',breakfast_intake_pct:'早餐摄入 %',lunch_intake_pct:'午餐摄入 %',dinner_intake_pct:'晚餐摄入 %',social:'社交',mood_signal:'情绪与参与',score_1_5:'情绪评分（1–5）',engagement_level:'参与程度',risk_inference:'风险推断',context:'情境',weather:'天气',fluid_ml:'饮水量 ml',vitals:'生命体征',skin:'皮肤',reposition:'体位记录',pain:'不适',fatigue:'疲劳',blood_pressure:'血压',systolic:'收缩压',diastolic:'舒张压',pulse:'脉搏',temperature_c:'体温 ℃',spo2_pct:'血氧 %',note:'备注'};
Object.assign(fieldLabels,{awakenings:'夜醒次数',breakfast:'早餐',care_delivery_status:'照护记录状态',dbp_mmHg:'舒张压 mmHg',documentation_complete:'记录完整',documented_count:'已记录节点',expected_count:'计划节点',intake_pct:'摄入 %',night_reposition:'夜间体位照护',pulse_bpm:'脉搏 次/分钟',sbp_mmHg:'收缩压 mmHg',text:'观察描述'});
const valueLabels={activity:'活动',meal:'进食',mood:'情绪',night_reposition:'夜间体位照护',sleep:'睡眠',social:'社交',vitals:'生命体征',documented_complete:'记录完整',unknown_if_document_missing:'记录不足，执行情况待核实',rain:'下雨'};
const displayValue=v=>valueLabels[v] || v;
function eventSummary(e) {
 const p=e.payload;
 if(e.event_type==='vitals')return `血压 ${p.sbp_mmHg}/${p.dbp_mmHg} mmHg · 脉搏 ${p.pulse_bpm} 次/分钟 · 体温 ${p.temperature_c}℃`;
 if(e.event_type==='meal')return `${p.meal}摄入 ${p.intake_pct}% · ${p.note}`;
 if(e.event_type==='garden_guided_activity')return `${p.plant_name} · ${p.confirmed_decision}`;
 if(e.event_type==='rhythm_hand_heal')return `训练 ${p.output.training_duration_s} 秒 · 总体准确率 ${pct(p.output.overall_accuracy)}`;
 return p.resident_response || p.description || p.note || p.summary || p.skin_check || '已留档';
}
function friendlyObject(obj) {
 return Object.entries(obj || {}).filter(([,v])=>v!==null).map(([k,v])=>`<div class="detail-data"><span>${esc(fieldLabels[k] || k)}</span><div>${typeof v==='object' && !Array.isArray(v)?friendlyObject(v):esc(Array.isArray(v)?v.map(displayValue).join('、'):typeof v==='boolean'?(v?'是':'否'):displayValue(v))}</div></div>`).join('');
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button,a'); if(!b)return;
 if(b.dataset.close) return $(`#${b.dataset.close}`).close();
 if(b.dataset.date) return changeDate(b.dataset.date);
 if(b.dataset.selectResident) {
  S.activeResidentId=b.dataset.selectResident;
  S.residentTab='basic';
  S.residentLifeFilter='all';
  S.residentLifeLimit=10;
  location.hash='resident';
  loadResidentItems(S.activeResidentId);
  return;
 }
 if(b.dataset.residentTab) { S.residentTab=b.dataset.residentTab; S.residentLifeLimit=10; render(); return; }
 if(b.dataset.lifeFilter) { S.residentLifeFilter=b.dataset.lifeFilter; S.residentLifeLimit=10; render(); return; }
 if(b.dataset.itemDelete) {
  b.disabled=true;
  try {
   const rid=currentResident().resident_id || '';
   await sendJson(`/api/v0/resident/items/${encodeURIComponent(b.dataset.itemDelete)}?as_of=${encodeURIComponent(S.day)}&resident_id=${encodeURIComponent(rid)}`, 'DELETE');
   await loadResidentItems(rid);
   toast('已删除该条记录');
  } catch(err) { toast(err.message); b.disabled=false; }
  return;
 }
 const action=b.dataset.action;
 if(action==='scene')scene();
 if(action==='custom-date')changeDate($('#custom-date').value);
 if(action==='refresh-modules')refreshModules();
 if(action==='add-resident') return openAddResidentSheet();
 if(action==='edit-profile') return openProfileEditSheet(b.dataset.module);
 if(action==='add-resident-item') return openAddItemSheet();
 if(action==='pref-add') return openPrefSheet(-1);
 if(action==='pref-edit') return openPrefSheet(Number(b.dataset.idx));
 if(action==='pref-delete') {
  const list=prefTexts(currentResident()), idx=Number(b.dataset.idx);
  if(!(idx>=0 && idx<list.length)) return;
  const [gone]=list.splice(idx,1);
  b.disabled=true;
  await savePrefs(list, `已删除：${gone}`);
  return;
 }
 if(action==='more-resident-life') { S.residentLifeLimit=(S.residentLifeLimit || 10) + 15; render(); return; }
 if(action==='collapse-resident-life') { S.residentLifeLimit=10; render(); return; }
 if(action==='timeline') {
  try { const d=await request(`/api/v0/residents/${S.overview.resident.resident_id}/timeline?as_of=${S.day}`); const names={night_reposition:'夜间体位照护',vitals:'生命体征',meal:'进食记录',activity:'日常活动',social:'社交互动',garden_guided_activity:'园艺共护',medication_administration:'用药记录',rhythm_hand_heal:'节奏手愈',family_interaction:'家属互动',care_incident:'照护事件',reviewed_nursing:'本次护理观察 · 已确认'};
  detail('近期照护时间线',`<div class="timeline">${d.items.slice().reverse().map(x=>`<div class="timeline-item"><small>${esc(x.occurred_at.slice(0,16).replace('T',' '))}</small><h3>${esc(names[x.event_type] || '照护观察')}</h3><p>${esc(eventSummary(x))}</p></div>`).join('')}</div>`);
  }catch(err){toast(err.message);}
 }
 if(b.dataset.task) {const t=S.overview.plan.tasks.find(x=>String(x.id)===b.dataset.task);detail(t.title,block(`${t.time} · ${t.type}`,esc(t.detail))+block('任务理由',esc(t.reason))+block('记录状态',S.overview.plan.feedback.taskId===t.id?esc(S.overview.plan.feedback.note):'该计划尚无该任务的执行反馈。'));}
 if(b.dataset.garden) {const s=S.activities.garden.find(x=>x.activity_id===b.dataset.garden),o=s.output;detail(`${s.input.garden_context.plant_name} · 园艺记录`,block('老人确认的选择',esc(o.activity_record.elder_confirmed_decision))+block('本次活动观察',o.activity_record.confirmed_activity_facts.map(x=>`<p>${esc(x)}</p>`).join(''))+block('下次接续',esc(o.next_session_hook.opening_prompt))+block('确认状态',o.activity_record.confirmation.status==='confirmed'?'老人及护工已确认':'待确认'));}
 if(b.dataset.rhythm) {const s=S.activities.rhythm.find(x=>x.session_id===b.dataset.rhythm),o=s.output;detail('节奏训练 · 历史记录',block(fmtDate(s.started_at),`<dl class="info-grid"><dt>左手准确率</dt><dd>${pct(o.left_hand_accuracy)}</dd><dt>右手准确率</dt><dd>${pct(o.right_hand_accuracy)}</dd><dt>总体准确率</dt><dd>${pct(o.overall_accuracy)}</dd><dt>异步任务准确率</dt><dd>${pct(o.async_task_accuracy)}</dd><dt>平均节奏偏差</dt><dd>${o.average_rhythm_deviation_ms} ms</dd><dt>实际训练时长</dt><dd>${o.training_duration_s} 秒</dd></dl>`)+block('护理观察',esc(s.care_context.note))+``);}
 if(b.dataset.record) {const {raw:r,draft:d}=S.records.find(x=>x.raw.input_id===b.dataset.record);detail('护理记录详情',block('原始观察',esc(r.content))+block('整理状态',review(d))+block('结构化结果',friendlyObject(d?.structured_record))+``);}
});
document.addEventListener('submit', async e=>{
 if(e.target.id==='add-resident-form') {
  e.preventDefault();
  const errBox=$('#resident-form-error'); if(errBox) errBox.textContent='';
  const fd=Object.fromEntries(new FormData(e.target));
  try {
   const res=await sendJson(`/api/v0/residents?as_of=${encodeURIComponent(S.day)}`, 'POST', fd);
   $('#detail-dialog')?.close();
   if(res?.resident?.resident_id) S.activeResidentId=res.resident.resident_id;
   await load();
   toast(`已添加照护对象：${res?.resident?.full_name || fd.full_name}`);
  } catch(err) { if(errBox) errBox.textContent=err.message; else toast(err.message); }
 }
 if(e.target.id==='pref-form') {
  e.preventDefault();
  const errBox=$('#resident-form-error'); if(errBox) errBox.textContent='';
  const text=String(new FormData(e.target).get('text') || '').trim().replace(/\s+/g,' ');
  const idx=Number(e.target.dataset.idx);
  const list=prefTexts(currentResident());
  if(!text) { if(errBox) errBox.textContent='请先写一条爱好'; return; }
  if(list.some((x,i)=>i!==idx && x===text)) { if(errBox) errBox.textContent='已经有这一条了'; return; }
  if(idx>=0 && idx<list.length) list[idx]=text; else list.push(text);
  if(await savePrefs(list, idx>=0?'已修改':'已添加')) $('#detail-dialog')?.close();
  return;
 }
 if(e.target.id==='resident-profile-form') {
  e.preventDefault();
  const errBox=$('#resident-form-error'); if(errBox) errBox.textContent='';
  const fd=Object.fromEntries(new FormData(e.target));
  const rid=currentResident().resident_id || '';
  try {
   await sendJson(`/api/v0/resident/profile?as_of=${encodeURIComponent(S.day)}&resident_id=${encodeURIComponent(rid)}`, 'PATCH', fd);
   $('#detail-dialog')?.close();
   await load();
   toast('基本档案已更新');
  } catch(err) { if(errBox) errBox.textContent=err.message; else toast(err.message); }
 }
 if(e.target.id==='resident-item-form') {
  e.preventDefault();
  const errBox=$('#resident-form-error'); if(errBox) errBox.textContent='';
  const fd=Object.fromEntries(new FormData(e.target));
  const rid=currentResident().resident_id || '';
  try {
   await sendJson(`/api/v0/resident/items?as_of=${encodeURIComponent(S.day)}&resident_id=${encodeURIComponent(rid)}`, 'POST', fd);
   $('#detail-dialog')?.close();
   S.residentTab='activity';
   S.residentLifeFilter='all';
   await loadResidentItems(rid);
   toast('已补充到活动与记录时间线');
  } catch(err) { if(errBox) errBox.textContent=err.message; else toast(err.message); }
 }
});
$('#connection-button').addEventListener('click',()=>{location.hash='connections';});
window.addEventListener('hashchange',()=>{render();window.scrollTo(0,0);});
window.addEventListener('popstate',()=>{const d=new URLSearchParams(location.search).get('as_of') || defaultDay; if(d!==S.day){S.day=d;load();}});
for(const d of document.querySelectorAll('dialog'))d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}});
load();
