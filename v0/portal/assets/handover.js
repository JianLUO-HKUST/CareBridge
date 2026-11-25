'use strict';
const HandoverUI=(()=>{
 let data=null,day=null,busy=false,actor='';
 const endpoint=()=>'/api/v0/handover?as_of='+encodeURIComponent(S.day);
 const labels={capture:'采集未提交',review:'记录待核对',task:'计划待执行',observation:'已确认观察'};
 function panel(){
  return heading('交班待办','')+`<div id="handover-body">${empty('正在读取交班事项…')}</div>`;
 }
 function source(item){
  if(item.kind==='capture') return `<button class="text-button" data-handover-capture="${esc(item.key.slice(8))}">继续核对材料 ${icon('arrow')}</button>`;
  if(item.kind==='observation') return `<button class="text-button" data-memory-event="${esc(item.key.slice(6))}">查看原文与确认依据 ${icon('arrow')}</button>`;
  return `<a class="text-button" href="${esc(item.href)}">查看来源 ${icon('arrow')}</a>`;
 }
 function card(item){
  return `<article class="source-card handover-item">
   <div class="record-card-header"><span>${esc(labels[item.kind])}</span>
    ${badge(item.receipt?'已接班':'待接班',item.receipt?'':'amber')}</div>
   <h3>${esc(item.title)}</h3><p>${esc(item.text)}</p>
   <p class="source-note">${esc(item.time?.slice(0,16).replace('T',' '))}${item.source_day&&item.source_day<S.day?' · 跨日跟进':''}</p>
   <div class="handover-actions">${source(item)}
    ${item.receipt?`<small>${esc(item.receipt.actor)}已知悉</small>`:`<button class="button secondary" data-handover-receive="${esc(item.key)}">确认已接班</button>`}
   </div>
  </article>`;
 }
 function paint(){
  const el=$('#handover-body');
  if(!el||!data)return;
  const items=[...data.items].sort((a,b)=>String(b.time).localeCompare(String(a.time)));
  const pending=items.filter(i=>!i.receipt&&i.kind!=='observation');
  const observations=items.filter(i=>!i.receipt&&i.kind==='observation');
  const received=items.filter(i=>i.receipt);
  el.innerHTML=`${data.error?`<p class="form-error" role="alert">${esc(data.error)} <button class="text-button" data-handover-refresh>重试</button></p>`:''}
   <div class="source-card"><h2>交班摘要</h2><p>${pending.length} 项待跟进 · ${observations.length} 条已确认观察待知悉</p>
    ${data.pending?`<label class="date-field">接班人<input id="handover-actor" maxlength="40" value="${esc(actor)}" placeholder="填写姓名或工号"></label>
     <p class="form-help">接班确认记录知悉情况。完成任务后，请在对应任务中记录结果。</p>`:''}
   </div>
   ${pending.length?`<section class="section">${section('待跟进')}${pending.map(card).join('')}</section>`:''}
   ${observations.length?`<section class="section">${section('本日已确认观察')}${observations.map(card).join('')}</section>`:''}
   ${received.length?`<details class="disclosure section"><summary>已接班 · ${received.length} 项</summary>${received.map(card).join('')}</details>`:''}
   ${items.length?'':empty('当前没有交班事项。')}`;
 }
 async function fetchBoard(){const requestedDay=S.day;try{const result=await request(endpoint());if(page()!=='handover'||S.day!==requestedDay)return;data=result;day=requestedDay;paint();}catch(e){if(page()==='handover'&&S.day===requestedDay)$('#handover-body').innerHTML=empty(esc(e.message))+'<button class="button secondary" data-handover-refresh>重新读取</button>';}}
 function mount(route){if(route==='handover'){data=null;day=null;fetchBoard();}}
 document.addEventListener('input',e=>{if(e.target.id==='handover-actor')actor=e.target.value;});
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.handoverCapture){try{await CaptureUI.resume(b.dataset.handoverCapture);}catch(e){toast(e.message);}return;}
  if(b.hasAttribute('data-handover-refresh'))return fetchBoard();
  if(!b.dataset.handoverReceive||busy||day!==S.day)return;
  if(!actor.trim())return toast('请先填写接班人');
  busy=true;b.disabled=true;
  try{const requestedDay=S.day;const r=await fetch(endpoint(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:b.dataset.handoverReceive,actor})});const result=await r.json();if(!r.ok)throw Error(result.error);if(page()==='handover'&&result.day===S.day&&requestedDay===S.day){data=result;paint();}toast('已记录接班，任务执行状态保持原样');}catch(e){toast(e.message);}finally{busy=false;b.disabled=false;}
 });
 return {panel,mount};
})();
