'use strict';
const HandoverUI=(()=>{
 let data=null,day=null,busy=false,actor='';
 const endpoint=()=>'/api/v0/handover?as_of='+encodeURIComponent(S.day);
 function panel(){return heading('交班待办卡','让下一班知道发生了什么，还有什么待跟进')+`<p class="module-description">展示所选日期的观察，以及截至该日尚未完成的记录、采集稿和已批准计划。共享历史样例不自动当作当前待办。已接班表示知悉，任务执行结果仍在原计划中记录。</p><button class="button secondary" data-handover-refresh>刷新交班信息</button><div id="handover-body">${empty('正在读取交班事项…')}</div>`;}
 function paint(){
  const el=$('#handover-body');if(!el||!data)return;
  const labels={capture:'未提交采集材料',review:'待核对记录',task:'未完成计划',observation:'已确认观察'};
  el.innerHTML=(data.error?`<p class="form-error" role="alert">${esc(data.error)}</p>`:'')+`<p class="source-note">${data.items.length}项 · ${data.pending}项尚未接班</p><label class="date-field">接班人<input id="handover-actor" maxlength="40" value="${esc(actor)}" placeholder="填写姓名或工号"></label>`+Object.entries(labels).map(([kind,label])=>`<section class="section">${section(label)}${data.items.filter(i=>i.kind===kind).map(i=>`<article class="record-card"><div class="record-card-header"><strong>${esc(i.title)}</strong>${badge(i.receipt?'已接班':'待接班',i.receipt?'':'amber')}</div><p style="overflow-wrap:anywhere">${esc(i.text)}</p><p class="source-note">${esc(i.time)}${i.source_day&&i.source_day<S.day?' · 跨日待跟进':''}</p>${i.kind==='capture'?`<button class="text-button" data-handover-capture="${esc(i.key.slice(8))}">继续核对材料 ${icon('arrow')}</button>`:i.kind==='observation'?`<button class="text-button" data-memory-event="${esc(i.key.slice(6))}">查看原文与确认来源 ${icon('arrow')}</button>`:`<a class="text-button" href="${esc(i.href)}">查看来源 ${icon('arrow')}</a>`}${i.receipt?`<p class="source-note">${esc(i.receipt.actor)} · ${esc(i.receipt.received_at)} 已知悉</p>`:`<button class="button secondary" data-handover-receive="${esc(i.key)}">确认已接班</button>`}</article>`).join('')||empty('当前没有这类事项。')}</section>`).join('');
 }
 async function fetchBoard(){const requestedDay=S.day;try{const result=await request(endpoint());if(page()!=='handover'||S.day!==requestedDay)return;data=result;day=requestedDay;paint();}catch(e){if(page()==='handover')$('#handover-body').innerHTML=empty(e.message);}}
 function mount(route){if(route==='handover'){data=null;day=null;fetchBoard();}}
 document.addEventListener('input',e=>{if(e.target.id==='handover-actor')actor=e.target.value;});
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.dataset.handoverCapture){try{await CaptureUI.resume(b.dataset.handoverCapture);}catch(e){toast(e.message);}return;}
  if(b.hasAttribute('data-handover-refresh'))return fetchBoard();
  if(!b.dataset.handoverReceive||busy||day!==S.day)return;
  if(!actor.trim())return toast('请先填写接班人');
  busy=true;b.disabled=true;
  try{const r=await fetch(endpoint(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:b.dataset.handoverReceive,actor})});const result=await r.json();if(!r.ok)throw Error(result.error);if(page()==='handover'&&result.day===S.day){data=result;paint();}toast('已记录接班，任务执行状态保持原样');}catch(e){toast(e.message);}finally{busy=false;b.disabled=false;}
 });
 return {panel,mount};
})();
