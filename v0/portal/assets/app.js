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
 camera:'M4 7h3l2-3h6l2 3h3a1 1 0 0 1 1 1v12H3V8a1 1 0 0 1 1-1Zm12 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0'
};
const icon = (name) => `<svg class="icon" viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name] || paths.record}"/></svg>`;
const badge = (s, type='') => `<span class="badge ${type}">${esc(s)}</span>`;
const fmtDate = s => `${Number(s.slice(5,7))}月${Number(s.slice(8,10))}日`;
const pct = v => Number.isFinite(v) ? `${Math.round(v * 100)}%` : '未记录';
const S = {day:new URLSearchParams(location.search).get('as_of') || '2026-08-28', overview:null, activities:null, records:[], nursing:null, memory:null, loop:null, rhythm:null, tab:'garden', modules:null};
let controller;
function page() { return location.hash.slice(1) || 'home'; }
function heading(title, sub) { return `<div class="page-heading"><div><h1>${title}</h1><p>${sub}</p></div><button class="date-button" data-action="scene">${icon('calendar')} ${fmtDate(S.day)}</button></div><div class="replay-label">${S.day <= '2026-08-30'?'共享历史回放 · 本次录入单独标记':'本次演示录入 · 共享历史保留原日期'}</div>`; }
function section(title, more='', target='') { return `<div class="section-head"><h2>${title}</h2>${more ? `<a class="text-link" href="#${target}">${more} ${icon('arrow')}</a>` : ''}</div>`; }
function empty(text) { return `<div class="empty">${icon('record')}<p>${text}</p></div>`; }
function taskRows(tasks) {
 return tasks.map(t => {
 const done = S.overview.plan?.feedback?.taskId === t.id && S.overview.plan.feedback.completion === '完成';
 return `<button class="task-row" data-task="${t.id}"><span class="task-time">${esc(t.time)}</span><span class="task-copy"><strong>${esc(t.title)}</strong><small>${esc(t.type)}</small></span><span class="task-state ${done?'done':''}">${done?icon('check'):icon('arrow')}</span></button>`;
 }).join('');
}
function home() {
 const o=S.overview, r=o.resident, d=o.daily || {}, livePlan=[...(S.loop?.plans || [])].reverse().find(p=>p.stage==='approved');
 return heading('照护，从了解开始','每一个小变化，都值得被看见') + `
 <a class="hero" href="#resident"><div class="hero-top"><div class="avatar">王<span></span></div><div class="hero-meta"><span>正在照护</span><h2>${esc(r.display_name)} <small>${esc(r.full_name)}</small></h2><p>${esc(r.age_on_2026_08_30)}岁 · ${esc(r.room)} ${esc(r.bed)}</p></div>${icon('arrow')}</div><div class="hero-bottom"><span>${esc(r.care_level)}</span><span>${esc(r.locale_context.preferred_spoken_language)}优先</span><span>查看完整档案 ${icon('arrow')}</span></div></a>
 <div class="metrics"><div class="metric"><span class="metric-label">活动时长</span><div class="metric-value">${esc(d.activity_minutes ?? '—')}<small>分钟</small></div><span class="metric-note">当日累计，含园艺</span></div><div class="metric"><span class="metric-label">平均进食</span><div class="metric-value">${esc(d.meal_intake_avg_pct ?? '—')}<small>%</small></div><span class="metric-note">三餐平均摄入</span></div><div class="metric"><span class="metric-label">夜间睡眠</span><div class="metric-value">${esc(d.sleep_hours ?? '—')}<small>小时</small></div><span class="metric-note">夜醒 ${esc(d.night_awakenings ?? '—')} 次</span></div></div>
 <a class="capture-card" href="#records"><span class="tile-icon">${icon('record')}</span><span><strong>护理记录</strong><small>新增观察，或回看原文与整理结果</small></span>${o.interactive_pending_count ? badge(`${o.interactive_pending_count}条待确认`,'amber') : o.pending_count ? badge(`历史${o.pending_count}条待确认`,'gray') : icon('arrow')}</a>
 <section class="section">${section('照护计划','全部计划','plans')}<div class="plan-card">${livePlan?`<a class="list-row" href="#plans"><strong>本次照护计划已审核</strong><p>${esc(livePlan.plan_date)} · ${livePlan.tasks.length}项任务，查看执行与反馈 ${icon('arrow')}</p></a>`:o.plan?taskRows(o.plan.tasks.slice(0,3)):empty('当天暂无共享计划样例，进入全部计划可查看或生成本次计划。')}</div></section>
 <section class="section">${section('一起参与，一点进步')}<div class="module-grid"><a class="module-card" href="#activities" data-tab="garden">${badge('园艺共护')}<div class="plant-art">${icon('leaf')}</div><h3>让照护自然发生</h3><p>观察 · 回忆 · 共同决定</p><span>查看 ${o.garden_count} 次共享活动 ${icon('arrow')}</span></a><a class="module-card purple" href="#activities" data-tab="rhythm">${badge('节奏手愈','purple')}<div class="rhythm-art"><i></i><i></i><i></i><i></i><i></i></div><h3>跟着节奏动起来</h3><p>双手协同 · 节奏训练</p><span>查看 ${o.rhythm_count} 次共享记录 ${icon('arrow')}</span></a></div></section>
 <a class="capture-card" href="#handover">${icon('record')}<span><strong>交班待办卡</strong><small>核对事项，留下接班记录</small></span>${icon('arrow')}</a>
 <a class="capture-card" href="#family">${icon('person')}<span><strong>家属今日摘要</strong><small>核对已确认内容，整理今日照护小记</small></span>${icon('arrow')}</a>
 <a class="memory-link" href="#memory">${icon('memory')}<span>照护记忆<small>连接长期档案与日常观察</small></span>${icon('arrow')}</a><p class="source-note">共享合成数据 v2.1 · 页面随演示日期更新</p>`;
}
function resident() {
 const r=S.overview.resident, d=S.overview.daily;
 const rows=S.overview.recent_daily || [], max=Math.max(35,...rows.map(x=>x.activity_minutes));
 return heading('老人档案','熟悉她的日常，让照护更贴近')+`<div class="profile-card"><div class="profile-person"><div class="avatar">王</div><div><h2>${esc(r.full_name)} <small>${esc(r.display_name)}</small></h2><p>${r.age_on_2026_08_30}岁 · ${esc(r.sex)} · ${esc(r.room)} ${esc(r.bed)}</p></div></div><div class="tag-row">${badge(r.care_level)}${badge('粤语优先','gray')}</div><dl class="info-grid"><dt>出生日期</dt><dd>${esc(r.birth_date)}</dd><dt>入院日期</dt><dd>${esc(r.admission_date)}</dd><dt>沟通习惯</dt><dd>${esc(r.locale_context.secondary_language)}</dd><dt>家属联系</dt><dd>${esc(r.emergency_contact.relationship)} · ${esc(r.emergency_contact.display_name)}</dd></dl></div>
 <section class="section">${section('她喜欢的事')}<div class="preference">${r.preferences.map(x=>`<p>${icon('leaf')}<span>${esc(x)}</span></p>`).join('')}</div></section>
 <section class="section">${section('最近 7 天活动')}<div class="chart-card"><div class="bar-chart">${rows.map(x=>`<div class="bar-col"><b>${x.activity_minutes}</b><i style="height:${Math.max(3,x.activity_minutes/max*90)}px;${x.date===S.day?'background:var(--primary)':''}"></i><small>${Number(x.date.slice(8))}日</small></div>`).join('') || '<p class="form-help">最近7天暂无共享活动统计</p>'}</div><p class="source-note">共享每日总活动时长 / 分钟 · 不重复加计园艺活动</p></div></section>
 <section class="section">${section('日常照护要点')}<div class="list-card"><div class="list-row"><span class="row-label">行动与转移</span><p>${esc(r.mobility.usual)}</p></div><div class="list-row"><span class="row-label">既往档案</span><p>${r.health_background.known_conditions.map(esc).join('；')}</p></div><div class="list-row"><span class="row-label">饮食偏好</span><p>${esc(r.health_background.dentition_diet)}</p></div><div class="list-row"><span class="row-label">当日血压</span><p>${d?`${d.morning_sbp}/${d.morning_dbp} mmHg（早） · ${d.evening_sbp}/${d.evening_dbp} mmHg（晚）`:'未记录'}</p></div></div></section><button class="button secondary" data-action="timeline">${icon('clock')} 查看近期照护时间线</button>`;
}
function plans() {
 const p=S.overview.plan;
 return heading('照护计划','将了解，变成每天的具体行动')+LoopUI.panel()+`<section class="section"><h2>共享历史计划</h2></section><div class="section-head"><h2>${fmtDate(S.day)}的安排</h2>${badge('共享样例')}</div><div class="plan-card">${p?taskRows(p.tasks):empty('当前日期没有健康计划快照。请选择 8 月18日、23日或28日。')}</div>${p?`<section class="section">${section('已记录的执行反馈')}<div class="list-card"><div class="list-row"><span class="row-label">${esc(p.feedback.completion)} · ${esc(p.feedback.condition)}</span><p>${esc(p.feedback.note)}</p></div></div></section><a class="button" href="/workbench/health-plan?as_of=${S.day}">${icon('calendar')} 打开健康计划工作台 ${icon('arrow')}</a>`:''}<p class="module-description">这里展示组内共享的计划与反馈样例。工作台保留队友已实现的计划功能；本次计划与园艺结果通过上方审核流程同步，历史样例保持原始记录。</p>`;
}
function activities() {
 const a=S.activities, garden=S.tab==='garden', list=[...(garden?a.garden:a.rhythm)].reverse();
 return heading('活动与训练','从参与中，发现细小而持续的变化')+`<a class="button secondary" href="#rhythm">${icon('music')} 进入节奏手愈与结果核对 ${icon('arrow')}</a>`+LoopUI.activities()+`<section class="section"><h2>共享历史活动</h2></section><div class="activity-tabs"><button data-tab="garden" class="${garden?'active':''}">${icon('leaf')} 园艺共护</button><button data-tab="rhythm" class="${!garden?'active':''}">${icon('music')} 节奏手愈</button></div>
 <div class="section-head"><h2>${garden?'共同照料，自然参与':'双手协同，跟随节奏'}</h2>${badge(garden?'共享活动档案':'历史 Mock',garden?'':'purple')}</div><p class="module-description">${garden?'观察植物、唤起回忆，把老人的选择留在每一次活动里。':'实时训练入口已接入，以下保留共享Mock历史，不与新训练混合。'}</p>
 ${garden?`<a class="button secondary" href="/workbench/garden?as_of=${S.day}">${icon('leaf')} 打开园艺活动工作台 ${icon('arrow')}</a><p class="source-note">独立活动演示 · 新活动结果暂未回写主平台</p>`:''}
 <div class="section-head"><h2>活动记录</h2><span class="activity-count">截至 ${fmtDate(S.day)} · ${list.length} 次</span></div>${list.map(s=>garden?`<button class="activity-item" data-garden="${esc(s.activity_id)}"><div class="activity-top"><span class="tile-icon">${icon('leaf')}</span><div><h3>${esc(s.input.garden_context.plant_name)} · 园艺共护</h3><span class="activity-date">${fmtDate(s.activity_time)} ${esc(s.activity_time.slice(11,16))}</span></div>${icon('arrow')}</div><p>${esc(s.output.activity_record.elder_confirmed_decision)}</p><div class="inline-stats"><span>${s.input.session_context.planned_duration_min} 分钟计划时长</span><span>${s.output.activity_record.completed_blocks.length} 个活动环节</span>${badge(s.output.activity_record.confirmation.status==='confirmed'?'已确认':'待确认')}</div></button>`:`<button class="activity-item" data-rhythm="${esc(s.session_id)}"><div class="activity-top"><span class="tile-icon">${icon('music')}</span><div><h3>双手节奏训练</h3><span class="activity-date">${fmtDate(s.started_at)} ${esc(s.started_at.slice(11,16))}</span></div>${icon('arrow')}</div><div class="inline-stats"><span>总准确率 <strong>${pct(s.output.overall_accuracy)}</strong></span><span>训练 ${Math.floor(s.output.training_duration_s/60)}分${s.output.training_duration_s%60}秒</span></div><p>${esc(s.care_context.note)}</p></button>`).join('') || empty('截至这个日期，尚无活动记录。')}`;
}
const modality={voice_transcript:'语音转写',paper_form_photo_description:'表单照片',text:'文字记录',free_text:'文字记录'};
function review(d) { return d?.review_status==='pending_review' ? badge('待确认','amber') : badge(d?.review_status==='edited_then_confirmed'?'修改后确认':'已确认'); }
function records() {
 return heading('护理记录','保留原始观察，也看见整理后的信息')+NursingUI.list()+`<div class="section-head"><h2>当日共享历史样例</h2><span class="activity-count">${S.records.length} 条</span></div>${S.records.map(({raw:r,draft:d})=>`<button class="record-card" data-record="${esc(r.input_id)}"><div class="record-card-header"><span>${icon('record')} ${esc(modality[r.modality] || '护理记录')} · ${esc(r.captured_at.slice(11,16))}</span>${review(d)}</div><p>${esc(r.content)}</p><footer><span>查看原始记录与整理结果</span>${icon('arrow')}</footer></button>`).join('') || empty('当天没有护理录入。')}<div class="list-card"><div class="list-row"><span class="row-label">共享历史保留原貌</span><p>上方为你本次录入的护理记录；下方共享样例保留组内原有审核状态，不会自动写入本次照护记忆。</p></div></div>`;
}
function memory() { return NursingUI.memory(); }
function connections() {
 const m=S.modules;
 return heading('应用连接','逐步连接，保留每个模块已有的能力')+`<div class="list-card">${m?m.modules.map(x=>`<div class="status-item"><span class="tile-icon">${icon(x.module==='plantcog'?'leaf':x.module==='carememory'?'memory':x.module==='health_plan'?'calendar':'music')}</span><div class="status-copy"><strong>${esc(x.title)}</strong><p>${esc({independent_workspace:'独立工作台已接入入口',reviewed_loop_connected:'计划审核、园艺确认与结果回写已连通',reviewed_nursing_connected:'护理确认、事件与日记忆已连通',rhythm_review_connected:'三种训练入口、结果回传与护工确认已接入',not_connected:x.module==='carememory'?'长期存储已准备，分析接口待接入':'预留训练接口，共享历史可查看'}[x.integration_status])}</p></div>${badge({ready:'可打开',storage_ready:'已准备',mock_history:'待接入',unavailable:'未启动'}[x.status],x.status==='unavailable'?'amber':'gray')}</div>`).join(''):empty('正在检查本地模块…')}</div><p class="module-description">护理录入、护工确认和照护记忆已连通。动态健康计划与园艺结果回写已接通；节奏手愈已接入训练与结果确认，共享历史独立保留。</p><button class="button secondary" data-action="refresh-modules">${icon('link')} 重新检查连接</button>`;
}
function render() {
 if(!S.overview) return;
 const route=page(), pages={home,resident,plans,activities,records,memory,connections,rhythm:RhythmUI.panel,compose:CaptureUI.compose,handover:HandoverUI.panel,family:FamilyUI.panel};
 $('#app').innerHTML=route.startsWith('garden-run/')?LoopUI.garden():route.startsWith('review/')?NursingUI.review():(pages[route] || home)();
 const active=['records','memory','compose'].includes(route)||route.startsWith('review/')?'home':route.startsWith('garden-run/')||route==='rhythm'?'activities':route;
 $('.bottom-nav').innerHTML=[['home','home','首页'],['resident','person','档案'],['plans','calendar','计划'],['activities','leaf','活动']].map(([id,i,label])=>`<a href="#${id}" class="${active===id?'active':''}" ${active===id?'aria-current="page"':''}>${icon(i)}<span>${label}</span></a>`).join('');
 $('#connection-button').innerHTML=icon('link');
 NursingUI.mount(route);
 LoopUI.mount(route);
 CaptureUI.mount(route);
 HandoverUI.mount(route);
 FamilyUI.mount(route);
 if(route==='connections' && !S.modules) refreshModules();
}
async function request(path, signal) { const r=await fetch(path,{signal}); const d=await r.json(); if(!r.ok) throw Error(d.error || '数据暂时无法读取'); return d; }
async function load() {
 controller?.abort(); controller=new AbortController();
 try {
 const q=`?as_of=${encodeURIComponent(S.day)}`;
 const [o,a,r,n,m,l,rh]=await Promise.all(['/api/v0/overview','/api/v0/activities','/api/v0/records','/api/v0/nursing','/api/v0/memory','/api/v0/loop','/api/v0/rhythm'].map(p=>request(p+q,controller.signal)));
 S.overview=o; S.activities=a; S.records=r.items; S.nursing=n; S.memory=m; S.loop=l; S.rhythm=rh; render();
 } catch(e) { if(e.name!=='AbortError') $('#app').innerHTML=`<div class="empty"><h2>暂时无法读取数据</h2><p>${esc(e.message)}</p><a class="button" href="/?as_of=2026-08-28">回到默认演示</a></div>`; }
}
async function refreshModules() { try { S.modules=await request('/api/v0/modules'); if(page()==='connections')render(); } catch(e) { toast(e.message); } }
function toast(text) { $('#toast').textContent=text; $('#toast').classList.add('visible'); setTimeout(()=>$('#toast').classList.remove('visible'),3000); }
function detail(title,body) {
 $('#detail-content').innerHTML=`<div class="sheet-title"><h2>${esc(title)}</h2><button class="icon-button" data-close="detail-dialog" aria-label="关闭">${icon('close')}</button></div>${body}`;
 $('#detail-dialog').showModal();
}
function block(title,body) { return `<div class="detail-block"><h3>${esc(title)}</h3><div class="detail-body">${body}</div></div>`; }
function scene() {
 $('#scene-content').innerHTML=`<div class="sheet-title"><h2>切换演示日期</h2><button class="icon-button" data-close="scene-dialog" aria-label="关闭">${icon('close')}</button></div><p class="module-description">选择照护情境，或查看其他日期。共享历史与本次演示录入分别保留。</p>${S.overview.scenarios.map(x=>`<button class="scenario-option ${x.date===S.day?'selected':''}" data-date="${x.date}"><span><strong>${x.label}</strong><small>2026年${fmtDate(x.date)}</small></span>${x.date===S.day?icon('check'):icon('arrow')}</button>`).join('')}<label class="date-field">其他历史日期<input id="custom-date" type="date" min="2026-06-01" max="${S.overview.latest_day}" value="${S.day}"></label><button class="button" data-action="custom-date">查看这个日期</button>`;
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
 return p.resident_response || p.description || p.note || p.summary || p.skin_check || '已记录，来自共享历史档案';
}
function friendlyObject(obj) {
 return Object.entries(obj || {}).filter(([,v])=>v!==null).map(([k,v])=>`<div class="detail-data"><span>${esc(fieldLabels[k] || k)}</span><div>${typeof v==='object' && !Array.isArray(v)?friendlyObject(v):esc(Array.isArray(v)?v.map(displayValue).join('、'):typeof v==='boolean'?(v?'是':'否'):displayValue(v))}</div></div>`).join('');
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button,a'); if(!b)return;
 if(b.dataset.close) return $(`#${b.dataset.close}`).close();
 if(b.dataset.tab) { S.tab=b.dataset.tab; if(page()==='activities')render(); }
 if(b.dataset.date) return changeDate(b.dataset.date);
 const action=b.dataset.action;
 if(action==='scene')scene();
 if(action==='custom-date')changeDate($('#custom-date').value);
 if(action==='refresh-modules')refreshModules();
 if(action==='timeline') {
  try { const d=await request(`/api/v0/residents/${S.overview.resident.resident_id}/timeline?as_of=${S.day}`); const names={night_reposition:'夜间体位照护',vitals:'生命体征',meal:'进食记录',activity:'日常活动',social:'社交互动',garden_guided_activity:'园艺共护',medication_administration:'用药记录',rhythm_hand_heal:'节奏手愈',family_interaction:'家属互动',care_incident:'照护事件',reviewed_nursing:'本次护理观察 · 已确认'};
  detail('近期照护时间线',`<div class="timeline">${d.items.slice().reverse().map(x=>`<div class="timeline-item"><small>${esc(x.occurred_at.slice(0,16).replace('T',' '))}</small><h3>${esc(names[x.event_type] || '照护观察')}</h3><p>${esc(eventSummary(x))}</p></div>`).join('')}</div>`);
  }catch(err){toast(err.message);}
 }
 if(b.dataset.task) {const t=S.overview.plan.tasks.find(x=>String(x.id)===b.dataset.task);detail(t.title,block(`${t.time} · ${t.type}`,esc(t.detail))+block('任务理由',esc(t.reason))+block('记录状态',S.overview.plan.feedback.taskId===t.id?esc(S.overview.plan.feedback.note):'样例计划中尚无该任务的执行反馈。'));}
 if(b.dataset.garden) {const s=S.activities.garden.find(x=>x.activity_id===b.dataset.garden),o=s.output;detail(`${s.input.garden_context.plant_name} · 园艺记录`,block('老人确认的选择',esc(o.activity_record.elder_confirmed_decision))+block('本次活动观察',o.activity_record.confirmed_activity_facts.map(x=>`<p>${esc(x)}</p>`).join(''))+block('下次接续',esc(o.next_session_hook.opening_prompt))+block('确认状态',o.activity_record.confirmation.status==='confirmed'?'老人及护工已确认':'待确认'));}
 if(b.dataset.rhythm) {const s=S.activities.rhythm.find(x=>x.session_id===b.dataset.rhythm),o=s.output;detail('节奏训练 · 历史样例',block(fmtDate(s.started_at),`<dl class="info-grid"><dt>左手准确率</dt><dd>${pct(o.left_hand_accuracy)}</dd><dt>右手准确率</dt><dd>${pct(o.right_hand_accuracy)}</dd><dt>总体准确率</dt><dd>${pct(o.overall_accuracy)}</dd><dt>异步任务准确率</dt><dd>${pct(o.async_task_accuracy)}</dd><dt>平均节奏偏差</dt><dd>${o.average_rhythm_deviation_ms} ms</dd><dt>实际训练时长</dt><dd>${o.training_duration_s} 秒</dd></dl>`)+block('护理观察',esc(s.care_context.note))+`<p class="source-note">共享合成训练历史 · 本次摄像头训练请从节奏手愈入口开展</p>`);}
 if(b.dataset.record) {const {raw:r,draft:d}=S.records.find(x=>x.raw.input_id===b.dataset.record);detail('护理记录详情',block('原始观察',esc(r.content))+block('整理状态',review(d))+block('结构化结果',friendlyObject(d?.structured_record))+`<p class="source-note">此处为共享样例回看，原有审核状态保留。本次新增护理记录请从上方入口填写并审核。</p>`);}
});
$('#connection-button').addEventListener('click',()=>{location.hash='connections';});
window.addEventListener('hashchange',()=>{render();window.scrollTo(0,0);});
window.addEventListener('popstate',()=>{const d=new URLSearchParams(location.search).get('as_of') || '2026-08-28'; if(d!==S.day){S.day=d;load();}});
for(const d of document.querySelectorAll('dialog'))d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}});
load();
