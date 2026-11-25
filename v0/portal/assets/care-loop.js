'use strict';
const LoopUI=(()=>{
 const names={observe:'观察',recall:'回忆',sense:'感知',decide:'决定',predict:'预测'};
 const levels={2:'独立完成',1:'引导后完成',0:'较多协助 / 未完成'};
 const stages={generating:'正在生成',draft_ready:'待审核',failed:'生成未完成',approving:'审核待核对',approved:'已审核',launching:'正在准备',in_progress:'活动记录中',capturing:'回答待核对',awaiting_review:'待护工确认',confirming:'确认待核对',confirmed:'已确认'};
 const activityCache=new Map(),errors=new Map(),fetching=new Set(),draftEdits=new Map();
 let timer,lastRoute,requestKey=null;
 const query=()=>`?as_of=${S.day}`;
 const current=()=>page().startsWith('garden-run/')?page().slice(11):null;
 async function post(path,body){const response=await fetch('/api/v0/loop/'+path+query(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const result=await response.json();if(!response.ok)throw Error(result.error||'本次请求未完成，请重试核对');return result;}
 function panel(){
  const today=S.overview.latest_day;
  const plans=S.loop?.plans || [];
  return `<section class="loop-panel">${S.day!==today?`<button class="button secondary" data-loop="today">${icon('calendar')} 进入今天，开展本次照护</button>`:`<form id="loop-generate" class="nursing-form"><label>本次审核人称呼<input name="actor" placeholder="姓名或工号" maxlength="40" required></label><button class="button" type="submit" ${plans.some(p=>p.stage==='generating')?'disabled':''}>${icon('spark')} 根据已确认记忆生成计划</button><p id="loop-error" class="form-error" role="status"></p></form>`}${plans.length ? planCard(plans.at(-1)) : ''}${plans.length>1 ? `<details class="disclosure section" ${plans.slice(0,-1).some(p=>draftEdits.has(p.plan_id)) ? 'open' : ''}><summary>当日其他计划版本</summary>${plans.slice(0,-1).reverse().map(planCard).join('')}</details>` : ''}</section>`;
 }
 function evidence(task,plan){return `<button type="button" class="text-button" data-plan-evidence="${plan.plan_id}" data-evidence-task="${task.id}">查看 ${task.evidenceIds.length} 条确认依据 ${icon('arrow')}</button>`;}
 function planCard(p){
  const edit=draftEdits.has(p.plan_id),tasks=edit?draftEdits.get(p.plan_id):p.tasks;
  return `<article class="source-card loop-plan"><div class="section-head"><h3>${p.plan_date} · 本次计划</h3>${badge(stages[p.stage],p.stage==='approved'?'':'amber')}</div><p class="form-help">${p.evidence.length} 条正式观察${p.session_support.length?` · 已纳入 ${p.session_support.length} 次本次园艺结果`:''} · ${esc(p.actor)}审核${p.edited?' · 草稿已调整':''}</p>${p.error?`<p class="workflow-notice">${esc(p.error)}</p>`:''}${p.stage==='generating'?'<div class="loading processing"><span class="loader"></span>正在生成计划草稿…</div>':''}<form data-plan-edit="${p.plan_id}" class="nursing-form">${tasks.map((t,i)=>edit?`<fieldset class="draft-editor" data-plan-index="${i}"><h3>${esc(t.time)} · ${esc(t.type)}</h3><label>任务名称<input name="title" value="${esc(t.title)}" required maxlength="500"></label><label>照护安排<textarea name="detail" required maxlength="2000">${esc(t.detail)}</textarea></label><label>依据说明<textarea name="reason" required maxlength="2000">${esc(t.reason)}</textarea></label>${t.module==='plantcog'?`<label>园艺计划时长（分钟）<input name="durationMinutes" type="number" min="1" max="15" value="${t.durationMinutes}" required></label>`:''}</fieldset>`:`<div class="loop-task"><span class="eyebrow">${esc(t.time)} · ${esc(t.type)}${t.module==='plantcog'?' · 园艺共护':''}</span><h3>${esc(t.title)}</h3><p>${esc(t.detail)}</p><p class="task-reason">${esc(t.reason)}</p>${evidence(t,p)}</div>`).join('')}${p.stage==='draft_ready'?edit?`<button class="button" type="submit">保存审核修改</button>`:`<button type="button" class="button secondary" data-loop="edit-plan" data-plan="${p.plan_id}">调整计划草稿</button><button type="button" class="button" data-loop="approve" data-plan="${p.plan_id}">核对无误，审核计划</button>`:''}${p.stage==='approving'?`<button type="button" class="button" data-loop="approve" data-plan="${p.plan_id}">重试审核</button>`:''}${p.stage==='approved'?`<a class="page-back" href="/workbench/health-plan?as_of=${p.plan_date}&live=1">查看任务执行与反馈 ${icon('arrow')}</a>`:''}<p class="form-error" data-plan-error="${p.plan_id}" role="status"></p></form></article>`;
 }
 function activities(){
  const plan=(S.loop?.plans || []).findLast(p=>p.stage==='approved');
  const runs=S.loop?.activities || [];
  const queued=(plan?.tasks || []).filter(t=>t.module==='plantcog'&&!runs.some(a=>a.task_id===t.id));
  const launch=S.day===S.overview.latest_day ? queued.map(t=>`<article class="source-card activity-task">
   <h3>${esc(t.title)}</h3><p>${esc(t.time)} · ${esc(t.durationMinutes)} 分钟</p>
   <p>${esc(t.detail)}</p>${t.risk&&t.risk!==t.detail?`<p class="form-help">注意 · ${esc(t.risk)}</p>`:''}
   <button type="button" class="button" data-loop="launch" data-plan="${esc(plan.plan_id)}" data-loop-task="${esc(t.id)}">${icon('leaf')} 开始园艺</button>
  </article>`).join('') : '';
  const row=a=>{
   const task=S.loop.plans.find(p=>p.plan_id===a.plan_id)?.tasks.find(t=>t.id===a.task_id);
   const label=a.sync_state==='acknowledged'?'已写入档案和计划':a.sync_state==='memory_saved'?'计划反馈待同步':stages[a.stage];
   return entry('garden-run/'+a.activity_id,'leaf',esc(task?.title || '园艺共护'),label);
  };
  const done=runs.filter(a=>a.sync_state==='acknowledged');
  return `<section class="section">${section('活动安排')}
   ${launch}${runs.filter(a=>a.sync_state!=='acknowledged').map(row).join('')}
   ${!launch&&!runs.length?`<p class="form-help">当天暂无待办园艺活动。</p>`+(S.day===S.overview.latest_day&&!plan?'<a class="button secondary" href="#plans">前往照护计划安排园艺</a>':''):''}
   ${done.length?`<details class="disclosure"><summary>已完成园艺 · ${done.length} 次</summary>${done.map(row).join('')}</details>`:''}

   <a class="subtle-link" href="/workbench/garden?as_of=${S.day}">查看植物档案与养护记录</a>
  </section>`;
 }
 async function fetchActivity(id){
  if(fetching.has(id))return;fetching.add(id);
  try{const row=await request('/api/v0/loop/activities/'+id+query());activityCache.set(id,row);errors.delete(id);if(current()===id)render();}
  catch(e){errors.set(id,e.message);if(current()===id)render();}finally{fetching.delete(id);}
 }
 function garden(){
  const id=current(),a=activityCache.get(id);
  if(!a){if(!errors.has(id))fetchActivity(id);return heading('园艺共护','与老人一起观察、回忆、决定')+(errors.has(id)?empty(esc(errors.get(id))):'<div class="loading"><span class="loader"></span>正在读取园艺会话…</div>');}
  const saved=a.responses || {};
  const blocks=a.activity_plan?.blocks || [];
  const complete=['awaiting_review','confirming','confirmed'].includes(a.stage);
  return heading('一起照料这盆薄荷','从已审核计划开始，留下每一次参与')+`<a class="page-back" href="#garden">${icon('back')} 返回园艺共护</a><div class="source-card"><div class="section-head"><h3>${esc(a.task.title)}</h3>${badge(stages[a.stage],a.stage==='confirmed'?'':'amber')}</div><p>${esc(a.task.detail)}</p><p class="form-help">计划 ${a.task.durationMinutes} 分钟 · 坐姿活动，护工陪同。</p></div><div id="garden-error" class="form-error" role="status">${esc(a.error || '')}</div>${!complete?`<form id="garden-responses" class="nursing-form">${blocks.map(b=>{const r=saved.responses?.find(r=>r.block===b.type);return `<fieldset class="draft-editor" data-block="${b.type}"><h3>${names[b.type]}</h3><p class="form-help">${esc(b.prompt || '')}</p><label>老人回答或现场观察<textarea name="response" maxlength="500" required rows="2">${esc(r?.response || '')}</textarea></label><label>本次实际支持程度<select name="support_level" required><option value="">请选择实际情况</option>${[2,1,0].map(n=>`<option value="${n}" ${r?.support_level===n?'selected':''}>${levels[n]}</option>`).join('')}</select></label></fieldset>`;}).join('')}<div class="source-card"><label>实际活动时长（分钟）<input name="duration_minutes" type="number" min="0.1" max="120" step="0.1" required value="${saved.duration_minutes || ''}" placeholder="填写实际时长"></label><label>本次完成情况<select name="completion" required><option value="">请选择</option>${['顺利完成','部分完成','未完成'].map(v=>`<option ${saved.completion===v?'selected':''}>${v}</option>`).join('')}</select></label><label>本次状态<select name="condition" required><option value="">请选择</option>${['状态良好','略有疲劳','需要关注'].map(v=>`<option ${saved.condition===v?'selected':''}>${v}</option>`).join('')}</select></label><label>建议下次时长上限（分钟，需核对）<input name="activity_limit_minutes" type="number" min="1" max="15" required value="${saved.activity_limit_minutes || a.task.durationMinutes}"></label><label>护理反馈<textarea name="note" rows="2" required maxlength="1000">${esc(saved.note || '')}</textarea></label></div><button class="button" type="submit">完成记录，生成审核草稿</button><p class="form-help">仅提交回答不会写入正式记忆。请核对摘要后确认入档。</p></form>`:a.stage!=='confirmed'?`<section class="section">${section('核对活动结果')}<div class="source-card">${a.review.participation.blocks.map(b=>`<p>${names[b.block]}：${levels[b.support_level]}</p>`).join('')}</div><form id="garden-confirm" class="nursing-form"><label>核对活动摘要<textarea name="summary" rows="5" maxlength="2000" required>${esc(a.confirmation?.edited_summary || a.review.ai_draft_summary)}</textarea></label><label>确认人称呼<input name="actor" value="${esc(a.confirmation?.confirmed_by || a.actor)}" maxlength="40" required></label><button class="button" type="submit">确认园艺结果并同步</button><p class="form-help">确认后将结果保存到老人档案，并更新对应的计划任务。</p></form></section>`:`<div class="confirmation-card">${icon('check')}<div><strong>${a.sync_state==='acknowledged'?'记忆与计划反馈均已更新':'记忆已更新，反馈待核对'}</strong><p>${esc(a.result?.participation_summary || '')}</p><small>${esc(a.result?.confirmed_by || '')} · ${esc(a.result?.confirmed_at?.slice(0,16).replace('T',' ') || '')}</small></div></div><section class="section"><div class="source-card"><h3>本次结果与来源</h3><p>${esc(a.result?.confirmed_summary || '')}</p><p class="form-help">实际 ${a.result?.duration_minutes} 分钟 · 单次支持情况，不代表长期认知水平。</p></div></section>${a.sync_state!=='acknowledged'?`<button class="button secondary" data-loop="sync">重试计划反馈同步</button>`:''}<a class="button" href="#plans">查看照护计划</a><a class="button secondary" href="#memory">查看已写入记忆与原始证据</a>`}`;
 }
 function mount(route){
  clearTimeout(timer);const entering=lastRoute!==route;lastRoute=route;
  if(route.startsWith('garden-run/')&&entering)fetchActivity(route.slice(11));
  if(route==='plans' && S.loop?.plans.some(p=>p.stage==='generating'))timer=setTimeout(async()=>{try{S.loop=await request('/api/v0/loop'+query());if(page()==='plans')render();}catch(e){toast(e.message);}},1800);
 }
 document.addEventListener('submit',async e=>{
  const form=e.target;
  if(!['loop-generate','garden-responses','garden-confirm'].includes(form.id)&&!form.dataset.planEdit)return;
  e.preventDefault();if(!form.reportValidity())return;
  const values=Object.fromEntries(new FormData(form));
  const buttons=[...form.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
  try{
   if(form.id==='loop-generate'){
    requestKey ||= crypto.randomUUID();await post('plans',{actor:values.actor,request_key:requestKey});requestKey=null;await load();
   }else if(form.dataset.planEdit){
    const p=S.loop.plans.find(p=>p.plan_id===form.dataset.planEdit),base=draftEdits.get(p.plan_id);
    const tasks=[...form.querySelectorAll('[data-plan-index]')].map((el,i)=>({...base[i],...Object.fromEntries(['title','detail','reason'].map(k=>[k,el.querySelector(`[name="${k}"]`).value])),durationMinutes:el.querySelector('[name="durationMinutes"]')?Number(el.querySelector('[name="durationMinutes"]').value):base[i].durationMinutes}));
    await post('plans/'+p.plan_id+'/edit',{revision:p.revision,tasks});draftEdits.delete(p.plan_id);await load();
   }else{
    const id=current();let result;
    if(form.id==='garden-responses'){
     const responses=[...form.querySelectorAll('[data-block]')].map(el=>({block:el.dataset.block,response:el.querySelector('[name="response"]').value,support_level:Number(el.querySelector('[name="support_level"]').value)}));
     result=await post('activities/'+id+'/responses',{...values,responses,duration_minutes:Number(values.duration_minutes),activity_limit_minutes:Number(values.activity_limit_minutes)});
    }else result=await post('activities/'+id+'/confirm',values);
    activityCache.set(id,result);await load();window.scrollTo(0,0);
   }
  }catch(err){const box=form.querySelector('.form-error') || $('#garden-error');if(box)box.textContent=err.message;else toast(err.message);buttons.forEach(b=>b.disabled=false);}
 });
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b)return;
  const action=b.dataset.loop;
  if(action==='today'){changeDate(S.overview.latest_day);return;}
  if(action==='edit-plan'){draftEdits.set(b.dataset.plan,structuredClone(S.loop.plans.find(p=>p.plan_id===b.dataset.plan).tasks));render();return;}
  if(action==='approve'||action==='launch'||action==='sync'){
   if(b.disabled)return;b.disabled=true;
   try{
    if(action==='sync'){const a=await post('activities/'+current()+'/sync',{});activityCache.set(a.activity_id,a);await load();}
    else{const p=S.loop.plans.find(p=>p.plan_id===b.dataset.plan);const result=await post('plans/'+p.plan_id+'/'+action,action==='approve'?{revision:p.revision}:{task_id:b.dataset.loopTask});await load();if(action==='launch'){activityCache.set(result.activity_id,result);location.hash='garden-run/'+result.activity_id;}}
   }catch(err){toast(err.message);b.disabled=false;}
  }
  if(b.dataset.planEvidence){const p=S.loop.plans.find(p=>p.plan_id===b.dataset.planEvidence),t=p.tasks.find(t=>t.id===b.dataset.evidenceTask);detail('本项计划的确认依据',block('任务理由',esc(t.reason))+p.evidence.filter(e=>t.evidenceIds.includes(e.memory_id)).map(e=>block(e.occurred_at.slice(0,16).replace('T',' '),esc(e.statement)+'<br>原文证据：'+esc(e.source_excerpt))).join(''));}
 });
 function pendingGardenCount(){
  const runs=S.loop?.activities || [];
  const plan=(S.loop?.plans || []).findLast(p=>p.stage==='approved');
  const pending=runs.filter(a=>a.sync_state!=='acknowledged').length;
  return pending+(S.day===S.overview.latest_day ? (plan?.tasks || []).filter(t=>
   t.module==='plantcog'&&!runs.some(a=>a.task_id===t.id)).length : 0);
 }
 return {panel,activities,garden,mount,pendingGardenCount};
})();
