'use strict';
const NursingUI = (() => {
 const categories={activity:'活动',health:'健康观察',sleep:'睡眠',social:'社交',mood_signal:'情绪与参与',care_delivery:'照护记录',context:'环境情境'};
 const stages={saved:'原文已保存',extracting:'AI整理中',draft_ready:'待护工确认',extraction_failed:'整理待完成',confirmed:'已写入记忆'};
 const originLabel=o=>({llm:'AI草稿',llm_edited:'AI草稿经护工调整',manual:'人工整理',plantcog:'园艺确认结果',rhythm_hand_heal:'节奏训练结果'}[o] || '待整理');
 const cache=new Map(), fetching=new Set(), dirty=new Set(), editing=new Map(), errors=new Map();
 let timer, composeDraft=null, saving=false, lastRoute=null;
 const q=()=>`?as_of=${encodeURIComponent(S.day)}`;
 const endpoint=id=>`/api/v0/nursing/intakes/${encodeURIComponent(id)}`;
 const dateTime=s=>s?.slice(0,16).replace('T',' ') || '—';
 function currentId(){return page().startsWith('review/')?page().slice(7):null;}
 async function send(path, payload) {
  const response=await fetch(path+q(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const body=await response.json();
  if(!response.ok)throw Error(body.error || '请求未完成，请重试核对');
  return body;
 }
 function list(){
  const notes=S.nursing?.items || [];
  return `<a class="button" href="#compose">${icon('plus')} 新增护理记录</a><p class="source-note compact-note">文字 / 语音 / 图片 / 便捷护理卡 · 护工确认后入记忆</p><section class="section">${section('本次演示录入')}<div>${notes.map(r=>`<a class="record-card interactive-record" href="#review/${r.observation_id}"><div class="record-card-header"><span>${icon('record')} ${dateTime(r.observed_at)}</span>${badge(stages[r.stage],r.stage==='confirmed'?'':'amber')}</div><p>${esc(r.note)}</p><footer><span>${esc(r.caregiver_label)}${r.capture_summary?.media_count?' · '+r.capture_summary.media_count+'份原始材料':''} · ${r.draft_origin?originLabel(r.draft_origin):'原文留存'}</span>${icon('arrow')}</footer></a>`).join('') || empty('还没有本次录入，记下一条观察开始。')}</div></section>`;
 }
 function compose(){
  if(!composeDraft)composeDraft={resident_id:S.overview.resident.resident_id,caregiver_label:'演示护工',observed_at:S.day+'T'+new Date().toLocaleTimeString('sv-SE',{hour12:false,timeZone:'Asia/Shanghai'}).slice(0,5),note:'',idempotency_key:crypto.randomUUID()};
  const d=composeDraft;
  return heading('记录这一刻','把当班观察，留给连续照护')+`<a class="page-back" href="#records">${icon('back')} 返回护理记录</a><form id="nursing-compose" class="nursing-form"><fieldset ${saving?'disabled':''}><div class="selected-resident"><div class="avatar">王</div><div><strong>王奶奶 · 王桂芳</strong><small>2号楼 207室 A床</small></div>${badge('本次演示录入')}</div><label>记录人称呼<input name="caregiver_label" autocomplete="off" maxlength="40" required value="${esc(d.caregiver_label)}"></label><label>观察发生时间<input name="observed_at" type="datetime-local" min="2026-06-01T00:00" max="${S.overview.latest_day}T23:59" required value="${esc(d.observed_at)}"></label><label>护理观察<textarea name="note" rows="6" maxlength="5000" required placeholder="记录实际观察到的活动、进食、睡眠或情绪，也可以写老人说过的话。">${esc(d.note)}</textarea></label><p class="form-help">原文会先保存。AI整理结果需要你核对后才会进入正式照护记忆。</p><div id="compose-error" class="form-error" role="status"></div><button type="submit" class="button">${icon('spark')} ${saving?'正在保存…':'保存并AI整理'}</button><button type="button" class="button secondary" data-nursing-action="save-only">仅保存原文</button><p class="source-note compact-note">${S.nursing?.model.configured?'AI接口已配置':'AI接口未配置，可保存原文后人工整理'} · 合成老人演示环境</p></fieldset></form>`;
 }
 function eventRead(e,row){return `<div class="draft-point"><div class="section-head">${badge(categories[e.category] || '照护观察')}<span class="muted">${esc(e.predicate)}</span></div><p>${esc(e.value)}</p><blockquote>“${esc(e.source_excerpt)}”</blockquote>${CaptureUI.eventLinks(e,row)}</div>`;}
 function eventEdit(e,index){return `<fieldset class="draft-editor" data-event-index="${index}"><div class="section-head"><h3>要点 ${index+1}</h3><button type="button" class="text-button" data-nursing-remove="${index}">移除</button></div><label>类型<select name="category">${Object.entries(categories).map(([v,label])=>`<option value="${v}" ${e.category===v?'selected':''}>${label}</option>`).join('')}</select></label><label>主题<input name="predicate" maxlength="500" required value="${esc(e.predicate)}"></label><label>观察内容<textarea name="value" maxlength="500" rows="2" required>${esc(e.value)}</textarea></label><label>原文证据<textarea name="source_excerpt" maxlength="5000" rows="2" required placeholder="复制上方原文中支撑这一要点的连续片段">${esc(e.source_excerpt)}</textarea></label></fieldset>`;}
 function review(){
  const id=currentId(), row=cache.get(id) || S.nursing?.items.find(x=>x.observation_id===id);
  if(row&&!cache.has(id))cache.set(id,row);
  if(!row){fetchRow(id);return heading('护理记录','读取原文与整理进度')+(errors.has(id)?empty(esc(errors.get(id))):'<div class="loading"><span class="loader"></span>正在读取记录…</div>');}
  const done=row.stage==='confirmed', busy=row.stage==='extracting', edit=editing.has(id), points=edit?editing.get(id):row.events;
  return heading(done?'照护已记下':'核对照护记录',done?'从原文到记忆，每一条都有来源':'先核对，再让观察进入长期照护')+`<a class="page-back" href="#records">${icon('back')} 返回护理记录</a><div class="review-meta">${badge(stages[row.stage],done?'':'amber')}<span>${esc(row.caregiver_label)} · ${dateTime(row.observed_at)}</span></div><div class="source-card"><span class="eyebrow">${row.capture?'合并后的护理原文':'原始观察'}</span><p>${esc(row.note)}</p></div>${CaptureUI.evidence(row)}${row.error?`<p class="workflow-notice" role="status">${esc(row.error)}</p>`:''}${busy?`<div class="loading processing"><span class="loader"></span>正在从原文中整理照护要点…<p>原文已保存，可以离开后再回来查看。</p></div>`:''}
  ${done?`<div class="confirmation-card">${icon('check')}<div><strong>已写入 CareMemory</strong><p>${row.confirmation.event_ids.length} 个事件 · 日记忆已更新</p><small>${esc(row.confirmation.confirmed_by)}于 ${dateTime(row.confirmed_at)} 确认</small></div></div>`:''}
  ${!busy?`<section class="section">${section(done?'已确认的照护要点':edit?'编辑整理要点':'整理草稿')}<p class="form-help">${row.draft_origin?originLabel(row.draft_origin)+(done?'，已由护工核对确认。':'，仍是候选内容，确认前不会进入正式记忆。'):'尚未整理，请根据原文填写要点或使用AI整理。'}</p><form id="nursing-review" class="nursing-form">${points.map((e,i)=>edit?eventEdit(e,i):eventRead(e,row)).join('') || empty('尚无整理要点。可请求AI整理，或根据原文人工填写。')}<div id="review-error" class="form-error" role="status"></div>${!done?`<div class="review-actions">${edit?`<button type="button" class="button secondary" data-nursing-action="add-point">${icon('plus')} 添加要点</button><button type="submit" class="button">保存草稿</button>`:`<button type="button" class="button secondary" data-nursing-action="edit">${points.length?'调整草稿':'人工整理'}</button>${!['manual','llm_edited'].includes(row.draft_origin) && row.stage!=='draft_ready'?`<button type="button" class="button secondary" data-nursing-action="extract">${icon('spark')} ${row.stage==='saved'?'AI整理':'重试AI整理'}</button>`:''}`}<button type="button" class="button" data-nursing-action="confirm" ${edit||!points.length?'disabled':''}>${icon('check')} 确认并写入记忆</button><p class="source-note compact-note">${edit?'修改后请先保存草稿，再确认入记忆。':'请核对要点与原文证据，确认后保留此版本。'}</p></div>`:`<a class="button" href="#memory">${icon('memory')} 查看照护记忆与证据</a>`}</form></section>`:''}<p class="source-note">本次合成演示录入 · ${done?'原文与确认版本已保存':'尚未写入正式记忆'}</p>`;
 }
 async function fetchRow(id){
  if(!id||fetching.has(id))return;
  fetching.add(id);
  try{const row=await request(endpoint(id)+q());cache.set(id,row);errors.delete(id);if(currentId()===id)render();}
  catch(e){errors.set(id,e.message);if(currentId()===id)render();}
  finally{fetching.delete(id);}
 }
 function mount(route){
  clearTimeout(timer);
  const entering=route!==lastRoute;lastRoute=route;
  if(route.startsWith('review/')){
   const id=route.slice(7), row=cache.get(id);
   if(entering)fetchRow(id);
   if(row?.stage==='extracting')timer=setTimeout(()=>{if(currentId()===id)fetchRow(id);},1500);
  }
 }
 function collect(){return [...document.querySelectorAll('.draft-editor')].map(el=>Object.fromEntries(['category','predicate','value','source_excerpt'].map(k=>[k,el.querySelector(`[name="${k}"]`).value])));}
 async function navigate(row){cache.set(row.observation_id,row);S.day=row.observed_at.slice(0,10);const url=new URL(location.href);url.searchParams.set('as_of',S.day);url.hash='review/'+row.observation_id;history.pushState(null,'',url);await load();window.scrollTo(0,0);fetchRow(row.observation_id);}
 async function create(generate){
  const form=$('#nursing-compose');if(saving || !form.reportValidity())return;
  Object.assign(composeDraft,Object.fromEntries(new FormData(form)));
  const payload={...composeDraft, observed_at:composeDraft.observed_at+':00+08:00',generate_draft:generate};
  saving=true;form.querySelector('fieldset').disabled=true;
  try{const row=await send('/api/v0/nursing/intakes',payload);composeDraft=null;await navigate(row);}
  catch(e){$('#compose-error').textContent=`${e.message}。若未收到保存结果，可用相同内容重试核对，不会重复创建。`;form.querySelector('fieldset').disabled=false;}
  finally{saving=false;}
 }
 function memory(){
  const m=S.memory;
  return heading('照护记忆','把确认过的观察，连成可追溯的照护')+`<div class="memory-overview"><span class="tile-icon">${icon('memory')}</span><div><strong>${m?.event_count || 0} 个正式照护事件</strong><p>${m?.daily_state_count || 0} 份日记忆 · 截至${fmtDate(S.day)}</p></div></div><p class="module-description">新增护理记录经护工确认后进入这里。每个事件都能找到原始观察和确认人；长期偏好与趋势的进一步归纳尚未运行。</p><a class="button secondary" href="#compose">${icon('plus')} 记下一条护理观察</a><section class="section">${section('已确认的观察')}${[...(m?.events || [])].reverse().map(e=>`<button class="record-card" data-memory-event="${e.memory_id}"><div class="record-card-header"><span>${esc(categories[e.category] || '照护观察')} · ${fmtDate(e.occurred_at)} ${e.occurred_at.slice(11,16)}</span>${badge('护工已确认')}</div><h3>${esc(e.predicate)}</h3><p>${esc(e.value)}</p><footer><span>查看原文证据与确认来源</span>${icon('arrow')}</footer></button>`).join('') || empty('还没有正式事件。先录入一条观察，并核对确认。')}</section><section class="section">${section('已有共享档案')}<div class="list-card"><a class="list-row" href="#resident"><span class="row-label">王奶奶的基础画像与照护偏好 ${icon('arrow')}</span></a><a class="list-row" href="#records"><span class="row-label">共享护理历史与本次录入 ${icon('arrow')}</span></a></div></section>`;
 }
 document.addEventListener('input',e=>{
  if(e.target.closest('#nursing-compose')){const values=Object.fromEntries(new FormData($('#nursing-compose')));Object.assign(composeDraft,values);composeDraft.idempotency_key=crypto.randomUUID();}
  if(e.target.closest('#nursing-review')){dirty.add(currentId());editing.set(currentId(),collect());}
 });
 document.addEventListener('submit',async e=>{
  if(e.target.id==='nursing-compose'){e.preventDefault();return create(true);}
  if(e.target.id!=='nursing-review')return;
  e.preventDefault();const id=currentId(),row=cache.get(id),form=e.target;if(!form.reportValidity())return;
  const events=collect();form.querySelectorAll('button').forEach(b=>b.disabled=true);
  try{const saved=await send(endpoint(id)+'/draft',{revision:row.revision,events});cache.set(id,saved);editing.delete(id);dirty.delete(id);render();toast('草稿已保存，尚未写入记忆');}
  catch(err){$('#review-error').textContent=err.message;form.querySelectorAll('button').forEach(b=>b.disabled=false);form.querySelector('[data-nursing-action="confirm"]').disabled=true;}
 });
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button,a');if(!b)return;
  const action=b.dataset.nursingAction,id=currentId(),row=cache.get(id);
  if(action==='save-only')return create(false);
  if(b.dataset.nursingRemove!==undefined){const values=collect();values.splice(Number(b.dataset.nursingRemove),1);editing.set(id,values);dirty.add(id);render();return;}
  if(action==='edit'){editing.set(id,row.events.length?row.events.map(e=>({...e})):[{category:'activity',predicate:'',value:'',source_excerpt:''}]);dirty.delete(id);render();return;}
  if(action==='add-point'){const values=collect();if(values.length>=8)return toast('每条记录最多8个要点');values.push({category:'activity',predicate:'',value:'',source_excerpt:''});editing.set(id,values);dirty.add(id);render();return;}
  if(action==='extract' || action==='confirm'){
   if(b.disabled)return;b.disabled=true;
   try{const result=await send(endpoint(id)+'/'+action,{revision:row.revision});cache.set(id,result);S.modules=null;await load();if(action==='confirm')toast('护工确认已保存，照护记忆已更新');}
   catch(err){const box=$('#review-error');if(box)box.textContent=err.message;else toast(err.message);b.disabled=false;}
  }
  if(b.dataset.memoryEvent){const event=S.memory.events.find(x=>x.memory_id===b.dataset.memoryEvent);detail('照护记忆与原始证据',block('已确认观察',esc(event.predicate+'：'+event.value))+block('原文证据',esc(event.source_excerpt))+event.sources.map(source=>block(source.module==='plantcog'?'原模块确认摘要与参与记录':'完整原始记录',esc(source.note)+(source.capture_id?`<br><button class="text-button" data-capture-review="${source.observation_id}">回看原始录音 / 图片与修订稿</button>`:''))+block('确认来源',`${esc(source.caregiver_label)} · ${dateTime(source.confirmed_at)}<br>${originLabel(source.draft_origin)+'，护工已确认'}<br>观察发生于 ${dateTime(source.observed_at)}`)).join(''));}
 });
 return {list,compose,review,mount,memory,navigate,getCached:id=>cache.get(id)};
})();
