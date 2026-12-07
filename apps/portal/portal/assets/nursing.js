'use strict';
const NursingUI = (() => {
 const categories={activity:'活动',health:'健康观察',sleep:'睡眠',social:'社交',mood_signal:'情绪与参与',care_delivery:'照护记录',context:'环境情境'};
 const stages={saved:'待发布',extracting:'AI整理中',draft_ready:'待发布',extraction_failed:'待发布',confirmed:'已发布'};
 const originLabel=o=>({llm:'AI整理',llm_edited:'AI草稿经护工调整',manual:'人工整理',plantcog:'园艺确认结果',rhythm_hand_heal:'节奏训练结果'}[o] || '原文留存');
 const cache=new Map(), fetching=new Set(), dirty=new Set(), editing=new Map(), errors=new Map();
 let timer, composeDraft=null, saving=false, lastRoute=null;

 const caregiverKey='carebridgeCaregiverLabel';
 const sessionStorageKey='carebridgeActiveAgentSession';
 const ws={
  text:'',
  caregiver:localStorage.getItem(caregiverKey) || '当班护工',
  observedAt:'',
  sessionId:sessionStorage.getItem(sessionStorageKey) || null,
  session:null,
  sessionList:[],
  bundle:null,
  mediaNotes:{},
  sentMediaIds:new Set(),
  uploading:false,
  submitting:false,
  pendingTurnText:'',
  publishingObsId:null,
  editingObsId:null,
  activeId:null,
  previewText:'',
  error:'',
  recorder:null,
  stream:null,
  recordTimer:null,
  recordStarted:0,
  micStarting:false,
  recordCancel:false,
  cameraMenuOpen:false,
  voiceMode:false,
  pressTimer:null,
  pressStartY:0,
  pressActive:false,
  mediaPoll:null,
  extractPolls:new Map(),
  previewTimer:null,
  historyFilter:'all',
  historyDate:'',
  historyQuery:'',
  historyCalMonth:''
 };

 const q=()=>`?as_of=${encodeURIComponent(S.day)}`;
 const endpoint=id=>`/api/v0/nursing/intakes/${encodeURIComponent(id)}`;
 const agentBase='/api/v0/nursing/agent/sessions';
 const dateTime=s=>s?.slice(0,16).replace('T',' ') || '—';
 const shortTime=s=>s?.slice(11,16) || s?.slice(0,16).replace('T',' ') || '';
 function currentId(){return page().startsWith('review/')?page().slice(7):null;}

 async function send(path, payload) {
  const response=await fetch(path+q(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const body=await response.json();
  if(!response.ok)throw Error(body.error || '请求未完成，请重试核对');
  return body;
 }

 async function sendAgent(path, payload) {
  const response=await fetch(path+q(),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const body=await response.json();
  if(!response.ok)throw Error(body.error || '对话请求未完成，请重试');
  return body;
 }

 async function captureApi(path, data) {
  const r=await fetch('/api/v0/captures'+path,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});
  const out=await r.json();
  if(!r.ok)throw Error(out.error || '采集请求未完成');
  return out;
 }

 function ingestSession(sess, list=null) {
  if(!sess) return;
  ws.session=sess;
  ws.sessionId=sess.session_id;
  sessionStorage.setItem(sessionStorageKey,sess.session_id);
  if(list) ws.sessionList=list;
  const obsMap=sess.observations || {};
  for(const [id,row] of Object.entries(obsMap)) {
   cache.set(id,row);
   if(row.stage==='extracting') pollWorkspaceExtract(id);
  }
  const usedIds=new Set();
  for(const m of (sess.messages || [])) {
   for(const att of (m.meta?.media || [])) {
    if(att.media_id) usedIds.add(att.media_id);
   }
  }
  ws.sentMediaIds=usedIds;
  const briefIdx=ws.sessionList.findIndex(x=>x.session_id===sess.session_id);
  const brief={
   session_id:sess.session_id,
   title:sess.title,
   caregiver_label:sess.caregiver_label,
   as_of_day:sess.as_of_day,
   active_resident_id:sess.active_resident_id,
   has_pending_draft:Boolean(sess.working_draft && sess.working_draft.status==='collecting'),
   message_count:(sess.messages || []).length,
   created_at:sess.created_at,
   updated_at:sess.updated_at
  };
  if(briefIdx>=0) ws.sessionList[briefIdx]=brief;
  else ws.sessionList.unshift(brief);
 }

 async function syncAgent(agPayload) {
  if(!agPayload) return;
  const list=agPayload.sessions || [];
  ws.sessionList=list;
  if(ws.sessionId && list.some(x=>x.session_id===ws.sessionId)) {
   if(agPayload.active_session?.session_id===ws.sessionId) {
    ingestSession(agPayload.active_session,list);
   } else {
    try {
     const full=await request(`${agentBase}/${encodeURIComponent(ws.sessionId)}${q()}`);
     ingestSession(full,list);
    } catch {
     ingestSession(agPayload.active_session,list);
    }
   }
  } else if(agPayload.active_session) {
   ingestSession(agPayload.active_session,list);
  }
 }

 async function ensureSession() {
  if(ws.session && ws.session.session_id) return ws.session;
  const created=await sendAgent(agentBase,{caregiver_label:ws.caregiver || '当班护工',title:'新对话'});
  ingestSession(created);
  return created;
 }

 async function createNewSession() {
  if(ws.submitting) return;
  ws.error='';
  try {
   const created=await sendAgent(agentBase,{caregiver_label:ws.caregiver || '当班护工',title:'新对话'});
   ws.bundle=null;
   ws.mediaNotes={};
   ws.sentMediaIds=new Set();
   ws.editingObsId=null;
   ws.previewText='';
   ingestSession(created);
   const dlg=$('#detail-dialog');
   if(dlg?.open) dlg.close();
   render();
   window.scrollTo({top:0,behavior:'smooth'});
   const input=$('#ws-input');
   if(input) input.focus();
  } catch(err) {
   toast(err.message);
  }
 }

 async function switchSession(sessionId) {
  if(!sessionId || ws.submitting) return;
  try {
   const full=await request(`${agentBase}/${encodeURIComponent(sessionId)}${q()}`);
   ws.bundle=null;
   ws.mediaNotes={};
   ws.editingObsId=null;
   ws.error='';
   ingestSession(full);
   const dlg=$('#detail-dialog');
   if(dlg?.open) dlg.close();
   render();
   scrollStreamBottom();
  } catch(err) {
   toast(err.message);
  }
 }

 function friendlySessionTime(iso) {
  const s=String(iso || '');
  const m=s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}:\d{2}))?/);
  if(!m) return dateTime(iso);
  const [,y,mo,d,hm]=m;
  const now=new Date();
  const today=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
  const yestDate=new Date(now.getFullYear(),now.getMonth(),now.getDate()-1);
  const yesterday=`${yestDate.getFullYear()}-${String(yestDate.getMonth()+1).padStart(2,'0')}-${String(yestDate.getDate()).padStart(2,'0')}`;
  const dayStr=`${y}-${mo}-${d}`;
  const timePart=hm?` ${hm}`:'';
  if(dayStr===today) return `今天${timePart}`;
  if(dayStr===yesterday) return `昨天${timePart}`;
  if(Number(y)===now.getFullYear()) return `${parseInt(mo,10)}月${parseInt(d,10)}日${timePart}`;
  return dayStr;
 }

 function openSessionSheet() {
  const list=ws.sessionList || [];
  const body=`<div class="session-sheet">
   <button type="button" class="button session-sheet-new" data-ws-action="new-session">${icon('plus')} 开启新对话</button>
   <div class="session-sheet-list">${list.length ? list.map(item=>{
    const isCurrent=item.session_id===ws.sessionId;
    return `<button type="button" class="session-option ${isCurrent?'selected':''}" data-agent-session="${esc(item.session_id)}">
     <span class="session-option-icon">${icon('chat')}</span>
     <div class="session-option-main">
      <strong>${esc(item.title || '新对话')}</strong>
      <div class="session-option-meta">
       <span>${esc(friendlySessionTime(item.updated_at))}</span>
       <span>·</span>
       <span>${item.message_count || 0} 条对话</span>
       ${item.has_pending_draft?`<span class="session-draft-tag">未完成记录</span>`:''}
      </div>
     </div>
     <span class="session-option-end">${isCurrent?badge('当前'):icon('arrow')}</span>
    </button>`;
   }).join('') : '<p class="session-empty">还没有历史对话</p>'}</div>
  </div>`;
  detail('历史对话',body);
 }

 function pendingComposerMedia() {
  if(!ws.bundle?.media) return [];
  return ws.bundle.media.filter(m=>!ws.sentMediaIds.has(m.media_id));
 }

 async function ensureBundle() {
  if(ws.bundle && ws.bundle.stage==='open') return ws.bundle;
  const draftCapId=ws.session?.working_draft?.capture_id;
  if(draftCapId) {
   try {
    const existing=await captureApi('/'+draftCapId);
    if(existing.stage==='open') {
     ws.bundle=existing;
     syncMediaNotes(existing);
     return existing;
    }
   } catch {}
  }
  const row=await captureApi('',{request_key:crypto.randomUUID()});
  ws.bundle=row;
  return row;
 }

 function syncMediaNotes(bundle) {
  if(!bundle?.media) return;
  for(const m of bundle.media) {
   if(m.stage==='ready' && m.result?.text && !(m.media_id in ws.mediaNotes)) {
    ws.mediaNotes[m.media_id]={text:m.result.text.slice(0,5000),exclude:false};
   } else if(!(m.media_id in ws.mediaNotes)) {
    ws.mediaNotes[m.media_id]={text:'',exclude:false};
   }
  }
 }

 async function pollWorkspaceMedia() {
  clearTimeout(ws.mediaPoll);
  if(page()!=='records' || !ws.bundle || ws.bundle.stage!=='open') return;
  if(!pendingComposerMedia().some(m=>m.stage==='recognizing')) return;
  try {
   const row=await captureApi('/'+ws.bundle.capture_id);
   ws.bundle=row;
   syncMediaNotes(row);
   if(page()==='records') repaintWorkspace();
  } catch {}
  if(pendingComposerMedia().some(m=>m.stage==='recognizing')) {
   ws.mediaPoll=setTimeout(pollWorkspaceMedia,1200);
  }
 }

 async function pollWorkspaceExtract(id) {
  if(!id) return;
  clearTimeout(ws.extractPolls.get(id));
  try {
   const row=await request(endpoint(id)+q());
   cache.set(id,row);
   if(ws.session?.observations) ws.session.observations[id]=row;
   if(page()==='records') repaintWorkspace();
   if(row.stage==='extracting') {
    ws.extractPolls.set(id,setTimeout(()=>pollWorkspaceExtract(id),1400));
   } else {
    ws.extractPolls.delete(id);
   }
  } catch {
   ws.extractPolls.delete(id);
  }
 }

 function repaintWorkspace() {
  if(page()!=='records') return;
  const active=document.activeElement;
  if(active && active.id==='ws-input') {
   const start=active.selectionStart, end=active.selectionEnd;
   render();
   const next=$('#ws-input');
   if(next) { next.focus({preventScroll:true}); try{next.setSelectionRange(start,end);}catch{} }
   return;
  }
  render();
 }

 function scrollStreamBottom() {
  requestAnimationFrame(()=>{
   window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'});
  });
 }

 async function uploadWorkspaceFile(file) {
  if(!file || ws.uploading) return;
  ws.uploading=true; ws.error=''; render();
  try {
   const b=await ensureBundle();
   const mime=file.type || ({jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',m4a:'audio/mp4',wav:'audio/wav',mp3:'audio/mpeg',ogg:'audio/ogg',webm:'audio/webm',flac:'audio/flac'}[file.name.split('.').pop().toLowerCase()] || '');
   const res=await fetch('/api/v0/captures/'+b.capture_id+'/files',{
    method:'POST',
    headers:{'Content-Type':mime,'X-Upload-Key':crypto.randomUUID(),'X-File-Name':encodeURIComponent(file.name)},
    body:file
   });
   const m=await res.json();
   if(!res.ok) throw Error(m.error || '材料上传失败');
   ws.bundle=await captureApi('/'+b.capture_id);
   syncMediaNotes(ws.bundle);
   if(m.stage==='uploaded' || m.stage==='failed') {
    ws.bundle=await captureApi('/'+b.capture_id+'/media/'+m.media_id+'/recognize',{revision:m.revision});
    syncMediaNotes(ws.bundle);
    pollWorkspaceMedia();
   }
  } catch(err) {
   ws.error=err.message;
  } finally {
   ws.uploading=false;
   if(page()==='records') render();
  }
 }

 function stopWorkspaceRecord(discard=false) {
  clearTimeout(ws.pressTimer);
  ws.pressTimer=null;
  ws.pressActive=false;
  ws.recordCancel=!!discard;
  if(ws.recorder && ws.recorder.state==='recording') {
   ws.recorder.stop();
  } else {
   clearInterval(ws.recordTimer);
   ws.stream?.getTracks().forEach(t=>t.stop());
   ws.stream=null;
   ws.recordCancel=false;
  }
 }

 async function startWorkspaceRecord() {
  if(ws.recorder?.state==='recording' || ws.uploading || ws.micStarting) return;
  ws.micStarting=true; ws.error=''; ws.recordCancel=false; ws.cameraMenuOpen=false; render();
  try {
   if(!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    throw Error('当前访问地址不支持直接录音（手机端需 HTTPS），请点击左侧拍照图标中的「上传音频」或输入文字。');
   }
   ws.stream=await navigator.mediaDevices.getUserMedia({audio:true});
   if(!ws.pressActive && !ws.voiceMode) {
    ws.stream.getTracks().forEach(t=>t.stop());
    ws.stream=null;
    return;
   }
   const type=['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));
   ws.recorder=new MediaRecorder(ws.stream,type?{mimeType:type}:undefined);
   const chunks=[];
   ws.recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
   ws.recorder.onstop=()=>{
    clearInterval(ws.recordTimer);
    ws.stream?.getTracks().forEach(t=>t.stop());
    ws.stream=null;
    const cancelled=ws.recordCancel;
    const mime=ws.recorder?.mimeType || 'audio/webm';
    ws.recorder=null;
    ws.recordCancel=false;
    ws.pressActive=false;
    if(cancelled) { render(); return; }
    const blob=new Blob(chunks,{type:mime});
    const suffix=mime.includes('mp4')?'m4a':mime.includes('ogg')?'ogg':'webm';
    if(blob.size) uploadWorkspaceFile(new File([blob],'护理录音-'+Date.now()+'.'+suffix,{type:blob.type}));
    else { ws.error='未录到声音，请按住重试或上传音频'; render(); }
   };
   ws.recordStarted=Date.now();
   ws.recorder.start(500);
   render();
   ws.recordTimer=setInterval(()=>{
    const sec=Math.floor((Date.now()-ws.recordStarted)/1000);
    const el=$('#ws-record-label');
    if(el) el.textContent=ws.recordCancel?'松开手指，取消本次录音':`正在录音 ${sec}s · 松开结束，上滑取消`;
    if(sec>=178) stopWorkspaceRecord(false);
   },300);
  } catch(err) {
   ws.stream?.getTracks().forEach(t=>t.stop());
   ws.stream=null;
   ws.pressActive=false;
   ws.error=err.name==='NotAllowedError'?'未获得麦克风权限，可改用上传音频或文字输入。':err.message;
  } finally {
   ws.micStarting=false;
   if(page()==='records') render();
  }
 }

 function toggleWorkspaceRecord() {
  if(ws.recorder?.state==='recording') { stopWorkspaceRecord(false); return; }
  ws.pressActive=true;
  startWorkspaceRecord();
 }

 async function submitWorkspace(overrideText=null) {
  if(ws.submitting || ws.uploading || ws.recorder?.state==='recording') return;
  const note=(overrideText!==null ? String(overrideText) : ws.text).trim();
  const unsentMedia=pendingComposerMedia().filter(m=>!ws.mediaNotes[m.media_id]?.exclude);
  if(!note && !unsentMedia.length) {
   ws.error='请输入要查询或记录的内容，或先录音、拍照/选择图片后再发送。';
   render(); return;
  }
  if(unsentMedia.some(m=>m.stage==='recognizing')) {
   ws.error='语音或图片正在识别中，请稍候几秒再发送。';
   render(); return;
  }
  const caregiver=(ws.caregiver || '当班护工').trim().slice(0,40) || '当班护工';
  localStorage.setItem(caregiverKey,caregiver);

  ws.submitting=true;
  ws.error='';
  ws.pendingTurnText=note || (unsentMedia.length?'已发送多媒体照护材料…':'');
  if(overrideText===null) ws.text='';
  ws.previewText='';
  render();
  scrollStreamBottom();

  try {
   const sess=await ensureSession();
   const payload={
    text:note,
    caregiver_label:caregiver
   };
   if(ws.bundle && ws.bundle.stage==='open' && unsentMedia.length) {
    payload.capture_id=ws.bundle.capture_id;
    const notesPayload={};
    for(const m of ws.bundle.media) {
     const entry=ws.mediaNotes[m.media_id] || {text:'',exclude:false};
     const fallbackText=m.result?.text || (m.kind==='image'?`已附现场图片（${m.filename}）`:`已附现场录音（${m.filename}）`);
     notesPayload[m.media_id]={
      text:(entry.text || fallbackText).trim().slice(0,5000),
      exclude:Boolean(entry.exclude || ws.sentMediaIds.has(m.media_id))
     };
    }
    payload.media_notes=notesPayload;
   }
   const updated=await sendAgent(`${agentBase}/${encodeURIComponent(sess.session_id)}/messages`,payload);
   ingestSession(updated);
   // Clear composer attachment bar once attached to the turn / finalized
   if(!updated.working_draft || !updated.working_draft.capture_id) {
    ws.bundle=null;
    ws.mediaNotes={};
   }
   const lastMsg=(updated.messages || [])[updated.messages.length-1];
   if(lastMsg?.meta?.card_type==='handoff_draft') {
    const obsId=lastMsg.meta.observation_id;
    const obs=updated.observations?.[obsId];
    if(obs?.observed_at) {
     const obsDay=obs.observed_at.slice(0,10);
     if(obsDay>S.day) {
      S.day=obsDay;
      const url=new URL(location.href);
      url.searchParams.set('as_of',S.day);
      history.replaceState(null,'',url);
     }
    }
    await load();
   }
  } catch(err) {
   ws.error=err.message;
   if(overrideText===null && !ws.text && ws.pendingTurnText) ws.text=ws.pendingTurnText;
  } finally {
   ws.submitting=false;
   ws.pendingTurnText='';
   if(page()==='records') {
    render();
    scrollStreamBottom();
   }
  }
 }

 async function finalizeDraftNow() {
  if(ws.submitting || !ws.session?.session_id) return;
  ws.submitting=true; ws.error=''; render();
  try {
   const updated=await sendAgent(`${agentBase}/${encodeURIComponent(ws.session.session_id)}/finalize`,{
    caregiver_label:ws.caregiver || '当班护工'
   });
   ingestSession(updated);
   ws.bundle=null;
   ws.mediaNotes={};
   await load();
  } catch(err) {
   ws.error=err.message;
  } finally {
   ws.submitting=false;
   if(page()==='records') {
    render();
    scrollStreamBottom();
   }
  }
 }

 async function publishObservation(obsId) {
  const row=cache.get(obsId) || ws.session?.observations?.[obsId];
  if(!row || ws.publishingObsId) return;
  ws.publishingObsId=obsId; ws.error=''; render();
  try {
   const updated=await send(endpoint(row.observation_id)+'/publish',{revision:row.revision,summary:row.summary_draft});
   cache.set(updated.observation_id,updated);
   if(ws.session?.observations) ws.session.observations[updated.observation_id]=updated;
   ws.editingObsId=null;
   S.modules=null;
   await load();
   toast('已发布到历史护理记录，护工交班可直接查看');
  } catch(err) {
   ws.error=err.message;
   render();
  } finally {
   ws.publishingObsId=null;
   if(page()==='records') render();
  }
 }

 async function saveObservationSummary(obsId, form) {
  const row=cache.get(obsId) || ws.session?.observations?.[obsId];
  if(!row) return;
  const splitLines=v=>String(v||'').split('\n').map(x=>x.trim()).filter(Boolean);
  const summary={
   status_text:form.elements.namedItem('status_text').value.trim(),
   key_changes:splitLines(form.elements.namedItem('key_changes').value),
   completed:splitLines(form.elements.namedItem('completed').value),
   pending:splitLines(form.elements.namedItem('pending').value),
   tips:splitLines(form.elements.namedItem('tips').value)
  };
  try {
   const updated=await send(endpoint(row.observation_id)+'/summary',{revision:row.revision,summary});
   cache.set(updated.observation_id,updated);
   if(ws.session?.observations) ws.session.observations[updated.observation_id]=updated;
   ws.editingObsId=null;
   toast('摘要草稿已更新，确认无误后点击发布');
   render();
  } catch(err) {
   ws.error=err.message;
   render();
  }
 }

 function pendingFactCard(f) {
  return `<article class="fact-card">
   <div class="fact-card-head">
    <strong>${esc(f.display_name || '王奶奶')} · ${esc(f.predicate)}</strong>
    ${badge(f.status_zh || '待确认','amber')}
   </div>
   <p>${esc(f.value)}</p>
   ${f.cluster_span?`<small class="muted">证据跨度：${esc(f.cluster_span)}</small>`:''}
   <div class="fact-card-actions">
    <button type="button" class="button" data-fact-review="confirm" data-fact-id="${esc(f.memory_id)}">确认</button>
    <button type="button" class="button secondary" data-fact-review="reject" data-fact-id="${esc(f.memory_id)}">驳回</button>
    ${f.supersedes?`<button type="button" class="button secondary" data-fact-review="supersede" data-fact-id="${esc(f.memory_id)}">取代旧事实</button>`:''}
   </div>
  </article>`;
 }

 function renderHandoffCard(row, introText='') {
  if(!row) return `<div class="agent-bubble-row"><div class="agent-card"><p class="muted">正在加载记录摘要…</p></div></div>`;
  const s=row.summary_draft || {};
  const info=s.basic_info || {};
  const busy=row.stage==='extracting';
  const published=row.stage==='confirmed';
  const isEditing=ws.editingObsId===row.observation_id;
  const isPublishing=ws.publishingObsId===row.observation_id;

  return `<div class="agent-bubble-row">
   <section class="handoff-card" style="width:100%">
    <div class="handoff-card-head">
     <span class="handoff-title">${icon('spark')} <strong>AI 工作记录摘要</strong></span>
     ${badge(published?'已发布':busy?'整理中…':'待发布', published?'':'amber')}
    </div>
    ${introText?`<p class="form-help" style="margin:-4px 0 2px">${esc(introText)}</p>`:''}
    ${busy?`<div class="loading processing"><span class="loader"></span>正在分析多轮记录并生成交班摘要…<p>原文已安全保存，请稍候几秒。</p></div>`:
    isEditing?`<form class="nursing-form handoff-edit-form ws-summary-form" data-obs-id="${esc(row.observation_id)}">
     <label>整体状况<textarea name="status_text" rows="2" required>${esc(s.status_text || '')}</textarea></label>
     <label>关键变化（每行一条）<textarea name="key_changes" rows="2">${esc((s.key_changes || []).join('\n'))}</textarea></label>
     <label>已完成事项（每行一条）<textarea name="completed" rows="3">${esc((s.completed || []).join('\n'))}</textarea></label>
     <label>待跟进（每行一条）<textarea name="pending" rows="2">${esc((s.pending || []).join('\n'))}</textarea></label>
     <label>照护提示（每行一条）<textarea name="tips" rows="2">${esc((s.tips || []).join('\n'))}</textarea></label>
     <div class="handoff-actions">
      <button type="submit" class="button">保存摘要修改</button>
      <button type="button" class="button secondary" data-obs-cancel-edit="1">取消</button>
     </div>
    </form>`:`
    <div class="handoff-meta-grid">
     <div><span>涉及长者</span><strong>${esc(info.resident_name || S.overview.resident.display_name)}</strong></div>
     <div><span>房号床位</span><strong>${esc(info.room_bed || (S.overview.resident.room+' '+S.overview.resident.bed))}</strong></div>
     <div><span>记录时间</span><strong>${esc(info.observed_at || dateTime(row.observed_at))}</strong></div>
     <div><span>记录人与来源</span><strong>${esc(info.caregiver_label || row.caregiver_label)} · ${esc((info.sources || ['文字']).join('/'))}</strong></div>
    </div>
    <div class="handoff-section">
     <h3>整体状况</h3>
     <p>${esc(s.status_text || '已整理本次照护观察，请确认后发布。')}</p>
    </div>
    <div class="handoff-section">
     <h3>关键变化</h3>
     <ul>${(s.key_changes || []).length ? s.key_changes.map(x=>`<li>${esc(x)}</li>`).join('') : '<li class="muted">本轮未见显著异常变化</li>'}</ul>
    </div>
    <div class="handoff-section">
     <h3>已完成事项</h3>
     <ul>${(s.completed || []).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
    </div>
    <div class="handoff-section">
     <h3>下一班待跟进</h3>
     <ul>${(s.pending || []).map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
    </div>
    ${(s.tips || []).length?`<div class="handoff-section">
     <h3>照护提示</h3>
     <ul>${s.tips.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
    </div>`:''}
    ${row.error?`<p class="workflow-notice">${esc(row.error)}</p>`:''}
    <details class="capture-fragments">
     <summary>查看抽取要点与原文证据（${(row.events || []).length} 条）</summary>
     ${(row.events || []).map(e=>`<div class="draft-point"><div class="section-head">${badge(categories[e.category] || '照护观察')}<span class="muted">${esc(e.predicate)}</span></div><p>${esc(e.value)}</p><blockquote>“${esc(e.source_excerpt)}”</blockquote>${CaptureUI.eventLinks(e,row)}</div>`).join('') || '<p class="form-help">当前无独立抽取要点，发布时将按本次摘要与原文归档。</p>'}
     ${!published?`<a class="text-button" href="#review/${row.observation_id}">进入详细要点编辑 ${icon('arrow')}</a>`:''}
    </details>
    ${published?`<div class="confirmation-card">${icon('check')}<div><strong>已发布到历史护理记录</strong><p>团队护工可在顶部「历史护理记录」随时查阅交班，你也可以继续在下方提问或记下一条</p><small>${esc(row.confirmation?.confirmed_by || row.caregiver_label)} 于 ${dateTime(row.confirmed_at)} 发布</small></div></div>
    <div class="handoff-actions">
     <a class="button secondary" href="#records-history">${icon('clock')} 查看历史护理记录</a>
    </div>`:`<div class="handoff-actions">
     <button type="button" class="button" data-obs-publish="${esc(row.observation_id)}" ${isPublishing?'disabled':''}>${icon('check')} ${isPublishing?'正在发布…':'发布到历史护理记录'}</button>
     <button type="button" class="button secondary" data-obs-edit="${esc(row.observation_id)}">编辑摘要</button>
    </div>`}`}
   </section>
  </div>`;
 }

 const QUERY_BOILERPLATE_TIPS=new Set([
  '请结合后续可观察记录继续核实。','请结合后续可观察记录继续核实',
  '请继续观察。','请继续观察','暂无建议。','暂无建议',
 ]);

 function cleanQueryProse(text) {
  return String(text || '')
   .replace(/\s*\[C\d+\]/g, '')
   .replace(/^(?:\[\d{4}-\d{2}-\d{2}[^\]]*\]\s*)+/, '')
   .trim();
 }

 function shortCnDate(value) {
  const m=String(value || '').trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m?`${parseInt(m[2],10)}月${parseInt(m[3],10)}日`:'';
 }

 function inferRefSourceLabel(claim, ref) {
  const raw=`${claim?.text || ''} ${ref?.source_excerpt || ''}`;
  if(/日小结/.test(raw) || ref?.kind==='daily_state') return '日小结';
  if(/交班记录|交班摘要/.test(raw) || ref?.kind==='intake' || ref?.kind==='event') return '交班';
  if(ref?.kind==='fact' || String(ref?.evidence_id || '').startsWith('profile:')) return '档案';
  if(ref?.kind==='followup' || ref?.kind==='follow_up' || claim?.claim_type==='follow_up') return '待跟进';
  return '记录';
 }

 function buildQueryRefs(claims) {
  const items=[];
  const seen=new Set();
  for(const c of (claims || [])) {
   const refs=c.evidence_refs || [];
   const primaryRef=refs[0] || {};
   const occ=String(primaryRef.occurred_at || '');
   const day=/^\d{4}-\d{2}-\d{2}/.test(occ)?occ.slice(0,10):'';
   const rawBody=cleanQueryProse(primaryRef.source_excerpt || c.text || '');
   if(!rawBody) continue;
   const dedupKey=`${day}|${rawBody.replace(/\s+/g,'')}`;
   if(seen.has(dedupKey)) continue;
   seen.add(dedupKey);
   items.push({
    day,
    dateLabel:shortCnDate(occ) || (day?shortCnDate(day):''),
    sourceLabel:inferRefSourceLabel(c, primaryRef),
    text:rawBody,
    isLimited:c.confidence==='limited',
   });
  }
  items.sort((a,b)=>{
   if(a.day && b.day) return b.day.localeCompare(a.day);
   if(a.day) return -1;
   if(b.day) return 1;
   return 0;
  });
  const validDays=[...new Set(items.map(i=>i.day).filter(Boolean))].sort();
  let spanLabel='';
  if(validDays.length>=2) spanLabel=`${shortCnDate(validDays[0])}–${shortCnDate(validDays[validDays.length-1])}`;
  else if(validDays.length===1) spanLabel=shortCnDate(validDays[0]);
  return {items, spanLabel};
 }

 function renderQueryCard(msg, isLatest) {
  const qa=msg.meta?.query_answer || {};
  const claims=qa.claims || [];
  const suggestions=(qa.suggestions || []).map(s=>String(s || '').trim()).filter(s=>s && !QUERY_BOILERPLATE_TIPS.has(s));
  const {items:refItems, spanLabel}=buildQueryRefs(claims);
  const rawMain=msg.content || qa.conclusion || qa.answer_text || '';
  const mainText=cleanQueryProse(rawMain) || rawMain;
  const quicks=(isLatest && !ws.submitting)?(msg.meta?.quick_replies || []):[];

  return `<div class="agent-bubble-row">
   <section class="agent-card query-card">
    <div class="agent-card-head">
     <span class="agent-role">${icon('memory')} <span>照护助手</span></span>
     ${refItems.length?`<button type="button" class="query-ref-pill" data-toggle-query-refs>参考 ${refItems.length} 条记录</button>`:''}
    </div>
    <p class="agent-reply-text query-answer-main">${esc(mainText)}</p>
    ${suggestions.length?`<div class="query-tip-box">
     <div class="query-tip-title">本班留意</div>
     ${suggestions.length===1
      ? `<p class="query-tip-single">${esc(suggestions[0])}</p>`
      : `<ul class="query-tip-list">${suggestions.map(s=>`<li>${esc(s)}</li>`).join('')}</ul>`}
    </div>`:''}
    ${refItems.length?`<details class="query-refs-drawer">
     <summary class="query-refs-summary">
      <span class="query-refs-label">查看参考记录</span>
      <span class="query-refs-meta">${refItems.length} 条${spanLabel?` · ${esc(spanLabel)}`:''}</span>
     </summary>
     <div class="query-ref-timeline">
      ${refItems.map(item=>`<div class="query-ref-item">
       <div class="query-ref-head">
        ${item.dateLabel?`<span class="query-ref-date">${esc(item.dateLabel)}</span>`:''}
        ${item.sourceLabel?`<span class="query-ref-tag">${esc(item.sourceLabel)}</span>`:''}
        ${item.isLimited?`<span class="query-ref-tag warn">待确认</span>`:''}
       </div>
       <p class="query-ref-body">${esc(item.text)}</p>
      </div>`).join('')}
     </div>
    </details>`:''}
    ${quicks.length?`<div class="agent-quick-replies">
     ${quicks.map(qText=>`<button type="button" class="agent-quick-chip" data-ws-quick-send="${esc(qText)}">${esc(qText)}</button>`).join('')}
    </div>`:''}
    <div class="query-safety-foot">仅作照护参考，不作为医疗诊断</div>
   </section>
  </div>`;
 }

 function renderAssistantBubble(msg, isLatest) {
  const meta=msg.meta || {};
  if(meta.card_type==='query_answer') return renderQueryCard(msg, isLatest);
  if(meta.card_type==='handoff_draft') {
   const obsId=meta.observation_id;
   const row=cache.get(obsId) || ws.session?.observations?.[obsId];
   return renderHandoffCard(row, msg.content);
  }
  const isRecord=msg.intent==='record';
  const roleTitle=meta.card_type==='query_clarification'?'照护助手':isRecord?'照护记录助手':'智能照护助手';
  const slots=meta.slots || {};
  const showSlots=meta.card_type==='record_clarification';
  const draftStillOpen=Boolean(ws.session?.working_draft && ws.session.working_draft.status==='collecting');
  const quicks=(isLatest && !ws.submitting)?(meta.quick_replies || []):[];

  return `<div class="agent-bubble-row">
   <div class="agent-card">
    <div class="agent-card-head">
     <span class="agent-role">${icon('spark')} <span>${esc(roleTitle)}</span></span>
     ${showSlots?badge(meta.can_finalize_now?'可生成或补充细节':'待补充关键信息','amber'):''}
    </div>
    <p class="agent-reply-text">${esc(msg.content)}</p>
    ${showSlots?`<div class="slot-progress-row">
     <span class="slot-tag ${slots.resident_id?'filled':'missing'}">对象：${esc(slots.resident_name || '待确认')}</span>
     <span class="slot-tag ${slots.observed_at?'filled':'missing'}">时间：${esc(slots.time_label || slots.time_expression || '待确认')}</span>
     <span class="slot-tag ${slots.core_observation?'filled':'missing'}">观察：${slots.core_observation?'已记录':'待补充'}</span>
    </div>`:''}
    ${quicks.length?`<div class="agent-quick-replies">
     ${quicks.map(qText=>`<button type="button" class="agent-quick-chip" data-ws-quick-send="${esc(qText)}">${esc(qText)}</button>`).join('')}
    </div>`:''}
    ${isLatest && draftStillOpen && meta.can_finalize_now?`<div class="agent-finalize-bar">
     <button type="button" class="button secondary" data-ws-action="finalize-draft" ${ws.submitting?'disabled':''}>${icon('check')} 信息够了，直接生成摘要</button>
    </div>`:''}
   </div>
  </div>`;
 }

 function renderUserBubble(msg) {
  const meta=msg.meta || {};
  const mediaList=meta.media || [];
  const intentLabel={query:'查询',record:'记录',smalltalk:'对话'}[msg.intent] || '';
  const bubbleMedia=mediaList.map(m=>m.kind==='image'
   ? `<a href="${m.url}" target="_blank" rel="noopener" class="chat-thumb"><img src="${m.url}" alt="${esc(m.filename)}"></a>`
   : `<audio class="chat-audio" controls preload="metadata" src="${m.url}"></audio>`).join('');
  return `<div class="chat-bubble-row">
   <div class="chat-bubble">
    <div class="chat-bubble-meta">
     ${intentLabel?`<span class="intent-pill">${esc(intentLabel)}</span>`:''}
     <span>${esc(meta.caregiver_label || ws.caregiver)} · ${shortTime(msg.created_at)}</span>
    </div>
    <p>${esc(msg.content)}</p>
    ${bubbleMedia?`<div class="chat-bubble-media">${bubbleMedia}</div>`:''}
   </div>
  </div>`;
 }

 function workspace() {
  const sess=ws.session;
  const messages=sess?.messages || [];
  const pendingFacts=S.insights?.pending_facts || [];
  const media=pendingComposerMedia();
  const isRec=ws.recorder?.state==='recording';
  const sampleItems=[
   {kind:'search', text:'王奶奶最近有什么变化？'},
   {kind:'search', text:'王奶奶平时喜欢什么？'},
   {kind:'record', text:'王奶奶今天午饭吃得偏少'},
   {kind:'record', text:'王奶奶午饭后去看薄荷，喝水约200毫升'},
  ];
  const lastAsstIdx=(()=>{for(let i=messages.length-1;i>=0;i--)if(messages[i].role==='assistant')return i;return -1;})();
  const sessionTitle=sess?.title || '新对话';
  const sessionCount=ws.sessionList?.length || 1;

  return `<div class="chat-workspace">
   <div class="record-mode-bar">
    <div class="session-toolbar">
     <button type="button" class="session-switch-btn" data-ws-action="open-sessions" title="切换历史对话">
      ${icon('chat')}
      <span class="session-switch-title">${esc(sessionTitle)}</span>
      <small class="muted">(${sessionCount})</small>
     </button>
     <button type="button" class="session-new-btn" data-ws-action="new-session">${icon('plus')}<span>新对话</span></button>
    </div>
    <a class="record-mode-btn" href="#compose">${icon('swap')}<span>切换为填表模式</span></a>
   </div>
   <div class="chat-stream">
    ${messages.length || ws.submitting ? `
     ${messages.map((m,idx)=>m.role==='user'?renderUserBubble(m):renderAssistantBubble(m,idx===lastAsstIdx)).join('')}
     ${ws.submitting?`
      ${ws.pendingTurnText?`<div class="chat-bubble-row"><div class="chat-bubble"><div class="chat-bubble-meta"><span>${esc(ws.caregiver)} · 发送中</span></div><p>${esc(ws.pendingTurnText)}</p></div></div>`:''}
      <div class="agent-bubble-row"><div class="agent-card"><div class="loading processing" style="padding:6px 0"><span class="loader"></span>正在整理回复…</div></div></div>
     `:''}
    ` : `<div class="chat-welcome">
     <div class="tile-icon">${icon('spark')}</div>
     <h2>照护助手</h2>
     <p>查长者近况或记当班情况，发文字、语音、照片都可以。</p>
     <div class="chat-chip-group-label">试一试</div>
     <div class="chat-chips">${sampleItems.map(item=>`<button type="button" class="chat-chip" data-ws-sample="${esc(item.text)}">${icon(item.kind)}<span>${esc(item.text)}</span></button>`).join('')}</div>
    </div>`}
    ${pendingFacts.length?`<section class="section fact-section">
     <div class="section-head"><h2>本轮待确认洞察</h2>${badge(pendingFacts.length+' 条','amber')}</div>
     ${pendingFacts.map(pendingFactCard).join('')}
    </section>`:''}
   </div>
   <div class="composer-dock">
    ${isRec?`<div class="composer-voice-banner ${ws.recordCancel?'cancel':''}">${icon('mic')}<span id="ws-record-label">${ws.recordCancel?'松开手指，取消本次录音':'正在录音 · 松开结束，上滑取消'}</span></div>`:''}
    ${media.length?`<div class="composer-attachments">${media.map(m=>{
     const st={uploaded:'已保存',recognizing:'识别中…',ready:'已识别',failed:'需补充文字'}[m.stage] || '已附';
     const noteVal=ws.mediaNotes[m.media_id]?.text || '';
     return `<div class="composer-chip ${m.stage==='failed'?'warn':''}">
      <div class="composer-chip-top">
       ${m.kind==='image'?`<img src="${m.url}" alt="${esc(m.filename)}">`:`<span class="chip-icon">${icon('mic')}</span>`}
       <div class="composer-chip-info"><strong>${m.kind==='image'?'图片':'语音'} · ${esc(m.filename)}</strong><small>${esc(st)}${m.result?.text?'：'+esc(m.result.text.slice(0,36)):''}</small></div>
       <button type="button" class="text-button" data-ws-toggle-exclude="${m.media_id}">${ws.mediaNotes[m.media_id]?.exclude?'恢复':'移除'}</button>
      </div>
      ${m.kind==='audio'?`<audio class="chat-audio" controls preload="metadata" src="${m.url}"></audio>`:''}
      ${!ws.mediaNotes[m.media_id]?.exclude?`<input class="chip-text-input" data-ws-media-text="${m.media_id}" placeholder="识别文字将自动填入，也可在此微调或补充…" value="${esc(noteVal)}">`:''}
     </div>`;
    }).join('')}</div>`:''}
    ${ws.previewText?`<div class="composer-preview">${esc(ws.previewText)}</div>`:''}
    ${ws.error?`<div class="form-error composer-error" role="alert">${esc(ws.error)}</div>`:''}
    ${ws.cameraMenuOpen?`<div class="composer-camera-menu" role="menu">
     <label class="composer-menu-item" role="menuitem">${icon('camera')}<span>拍照</span><input class="capture-file" type="file" accept="image/jpeg,image/png,image/webp" capture="environment" data-ws-file ${ws.uploading?'disabled':''}></label>
     <label class="composer-menu-item" role="menuitem">${icon('photo')}<span>从相册选择图片</span><input class="capture-file" type="file" accept="image/jpeg,image/png,image/webp" data-ws-file ${ws.uploading?'disabled':''}></label>
     <label class="composer-menu-item" role="menuitem">${icon('upload')}<span>上传音频文件</span><input class="capture-file" type="file" accept="audio/webm,audio/ogg,audio/wav,audio/mpeg,audio/mp4,audio/flac,.m4a,.mp3,.wav,.ogg,.webm,.flac" data-ws-file ${ws.uploading?'disabled':''}></label>
    </div>`:''}
    <form id="ws-form" class="composer-bar">
     <button type="button" class="composer-icon-btn ${ws.cameraMenuOpen?'active':''}" data-ws-action="toggle-camera-menu" aria-label="拍照或选择图片" aria-expanded="${ws.cameraMenuOpen?'true':'false'}" ${ws.uploading||isRec?'disabled':''}>${icon('camera')}</button>
     <div class="composer-field ${isRec?'recording':''} ${ws.recordCancel?'cancel':''}">
      ${ws.voiceMode
       ? `<button type="button" id="ws-hold-btn" class="composer-hold-btn ${isRec?'recording':''} ${ws.recordCancel?'cancel':''}" ${ws.uploading||ws.micStarting?'disabled':''}>${isRec?(ws.recordCancel?'松开 取消录音':'松开 结束录音'):'按住 说话'}</button>
          <button type="button" class="composer-inline-btn" data-ws-action="toggle-voice-mode" aria-label="切换文字输入">${icon('keyboard')}</button>`
       : `<textarea id="ws-input" rows="1" maxlength="5000" placeholder="提问查近况，或发消息/长按记照护…" ${ws.submitting?'disabled':''}>${esc(ws.text)}</textarea>
          <button type="button" class="composer-inline-btn" data-ws-action="toggle-voice-mode" aria-label="切换按住说话">${icon('mic')}</button>`}
     </div>
     <button type="submit" class="composer-send" aria-label="发送消息" ${ws.submitting||ws.uploading||isRec?'disabled':''}>${icon('send')}</button>
    </form>
   </div>
  </div>`;
 }

 function shortDateChip(iso) {
  const m=String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m?`${parseInt(m[2],10)}/${parseInt(m[3],10)}`:iso;
 }

 function filterHistoryItems() {
  const allItems=S.history?.items || [];
  const author=(ws.caregiver || '').trim();
  const kw=(ws.historyQuery || '').trim().toLowerCase();
  return allItems.filter(item=>{
   const day=String(item.observed_at || '').slice(0,10);
   if(ws.historyDate && day!==ws.historyDate) return false;
   if(!ws.historyDate && ws.historyFilter==='today' && day!==S.day) return false;
   if(ws.historyFilter==='mine' && !(author ? item.author===author : item.source_type==='interactive')) return false;
   if(kw) {
    const hay=[item.title, item.status_text, ...(item.bullets || []), item.note, item.author, item.resident_name]
     .filter(Boolean).join(' ').toLowerCase();
    if(!hay.includes(kw)) return false;
   }
   return true;
  });
 }

 function renderHistoryTimelineHtml(filtered) {
  return filtered.map((item,i)=>`<article class="history-item">
   <div class="history-dot ${i===0?'latest':''}"></div>
   <div class="record-card history-card">
    <div class="record-card-header">
     <span>${icon('clock')} ${esc(item.time_label)}</span>
    </div>
    <h3>${esc(item.title)}</h3>
    ${item.status_text?`<p class="history-summary-text">${esc(item.status_text)}</p>`:''}
    ${(item.bullets || []).length?`<ul class="history-bullets">${item.bullets.map(b=>`<li>${esc(b)}</li>`).join('')}</ul>`:''}
    <footer>
     <span>${esc(item.author)} 发布${item.capture_summary?.media_count?` · ${item.capture_summary.media_count}份附件`:''}</span>
     <button type="button" class="text-button" data-history-detail="${esc(item.id)}">查看详情 ${icon('arrow')}</button>
    </footer>
   </div>
  </article>`).join('') || empty(
   ws.historyQuery
    ? `未找到包含“${ws.historyQuery}”的护理记录。`
    : ws.historyDate ? `${ws.historyDate} 暂无护理记录。` : '当前筛选条件下暂无历史护理记录。'
  );
 }

 function syncHistoryResultsDom() {
  const filtered=filterHistoryItems();
  const timeline=$('#history-timeline');
  if(timeline) timeline.innerHTML=renderHistoryTimelineHtml(filtered);
  const count=$('#history-count');
  if(count) count.textContent=`${filtered.length} 条`;
  const clearBtn=$('#history-search-clear');
  if(clearBtn) clearBtn.hidden=!(ws.historyQuery || '').length;
 }

 function renderHistoryCalendarBody() {
  const allItems=S.history?.items || [];
  const recordedDays=new Set(allItems.map(x=>String(x.observed_at || '').slice(0,10)).filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d)));
  const latestRecDay=[...recordedDays].sort().pop() || S.day;
  const ym=ws.historyCalMonth || (ws.historyDate ? ws.historyDate.slice(0,7) : latestRecDay.slice(0,7));
  const [yr,mo]=ym.split('-').map(Number);
  const firstDay=new Date(yr, mo-1, 1);
  const startOffset=(firstDay.getDay()+6)%7; // Monday = 0
  const daysInMonth=new Date(yr, mo, 0).getDate();
  const prevMonthDays=new Date(yr, mo-1, 0).getDate();
  const todayStr=(()=>{const n=new Date();return `${n.getFullYear()}-${String(n.getMonth()+1).padStart(2,'0')}-${String(n.getDate()).padStart(2,'0')}`;})();

  const cells=[];
  for(let i=startOffset-1;i>=0;i--) {
   cells.push(`<span class="cal-cell muted">${prevMonthDays-i}</span>`);
  }
  for(let d=1;d<=daysInMonth;d++) {
   const iso=`${yr}-${String(mo).padStart(2,'0')}-${String(d).padStart(2,'0')}`;
   const hasRec=recordedDays.has(iso);
   const isSel=ws.historyDate===iso;
   const isToday=iso===todayStr;
   cells.push(`<button type="button" class="cal-cell ${isSel?'selected':''} ${isToday?'today':''} ${hasRec?'has-rec':''}" data-cal-pick="${iso}"><span>${d}</span>${hasRec?'<i class="cal-dot"></i>':''}</button>`);
  }
  return `<div class="cal-sheet">
   <div class="cal-nav">
    <button type="button" class="cal-nav-btn" data-cal-nav="prev" aria-label="上个月">${icon('back')}</button>
    <strong>${yr}年${mo}月</strong>
    <button type="button" class="cal-nav-btn" data-cal-nav="next" aria-label="下个月">${icon('arrow')}</button>
   </div>
   <div class="cal-weekdays">${['一','二','三','四','五','六','日'].map(w=>`<span>${w}</span>`).join('')}</div>
   <div class="cal-grid">${cells.join('')}</div>
   <div class="cal-legend"><span class="cal-legend-item"><i class="cal-dot"></i>有护理记录</span></div>
   <div class="cal-actions">
    ${latestRecDay?`<button type="button" class="button secondary" data-cal-pick="${latestRecDay}">最近记录日（${shortDateChip(latestRecDay)}）</button>`:''}
    ${ws.historyDate?`<button type="button" class="text-button" data-cal-clear>查看全部日期</button>`:''}
   </div>
  </div>`;
 }

 function openHistoryCalendar(resetMonth=true) {
  if(resetMonth) {
   const allItems=S.history?.items || [];
   const latestRecDay=allItems.map(x=>String(x.observed_at || '').slice(0,10)).filter(d=>/^\d{4}-\d{2}-\d{2}$/.test(d)).sort().pop() || S.day;
   ws.historyCalMonth=ws.historyDate ? ws.historyDate.slice(0,7) : latestRecDay.slice(0,7);
  }
  detail('按日期查看', renderHistoryCalendarBody());
 }

 function historyView() {
  const filtered=filterHistoryItems();
  const tabs=[['all','全部'],['today','今日'],['mine','我发布的']];
  const dateTab=ws.historyDate
   ? `<div class="history-filter history-date-tab active">
      <button type="button" class="history-date-pick" data-open-history-cal>${esc(shortDateChip(ws.historyDate))}</button>
      <button type="button" class="history-date-x" data-history-date-clear aria-label="清除日期">×</button>
     </div>`
   : `<button type="button" class="history-filter history-date-tab" data-open-history-cal>
      ${icon('calendar')}<span>日期</span>
     </button>`;
  return `<a class="page-back" href="#records">${icon('back')} 返回照护记录</a>`
   +`<div class="history-header"><h1>历史护理记录</h1><span id="history-count" class="history-count">${filtered.length} 条</span></div>`
   +`<div class="history-search-box">
    ${icon('search')}
    <input type="search" class="history-search-input" data-history-search placeholder="搜内容、长者或记录人…" value="${esc(ws.historyQuery)}" autocomplete="off">
    <button type="button" id="history-search-clear" class="history-search-clear" data-history-search-clear aria-label="清空搜索" ${ws.historyQuery?'':'hidden'}>×</button>
   </div>`
   +`<div class="history-filters">${tabs.map(([k,label])=>`<button type="button" class="history-filter ${!ws.historyDate && ws.historyFilter===k || (ws.historyDate && k==='mine' && ws.historyFilter==='mine')?'active':''}" data-history-filter="${k}">${label}</button>`).join('')}${dateTab}</div>`
   +`<div id="history-timeline" class="history-timeline">${renderHistoryTimelineHtml(filtered)}</div>`;
 }

 async function showHistoryDetail(id) {
  const item=(S.history?.items || []).find(x=>x.id===id);
  if(!item) return;
  let extraMedia='';
  if(item.source_type==='interactive') {
   try {
    const full=await request(endpoint(item.id)+q());
    cache.set(item.id,full);
    if(full.capture?.media?.length) {
     extraMedia=block('原始语音 / 图片附件',full.capture.media.map(m=>m.kind==='image'
      ? `<a href="${m.url}" target="_blank" rel="noopener" class="capture-image-link"><img src="${m.url}" alt="${esc(m.filename)}"></a>`
      : `<audio class="capture-audio" controls preload="metadata" src="${m.url}"></audio>`).join(''));
    }
   } catch {}
  }
  const s=item.summary_draft;
  const info=s?.basic_info;
  let body='';
  if(info) {
   body+=block('基本信息',`<dl class="info-grid"><dt>涉及长者</dt><dd>${esc(info.resident_name || item.resident_name)}</dd><dt>房号床位</dt><dd>${esc(info.room_bed || '—')}</dd><dt>记录时间</dt><dd>${esc(info.observed_at || item.time_label)}</dd><dt>记录人</dt><dd>${esc(info.caregiver_label || item.author)}</dd></dl>`);
  }
  if(s) {
   body+=block('整体状况',esc(s.status_text || ''));
   if((s.key_changes || []).length) body+=block('关键变化',`<ul>${s.key_changes.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`);
   if((s.completed || []).length) body+=block('已完成事项',`<ul>${s.completed.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`);
   if((s.pending || []).length) body+=block('待跟进',`<ul>${s.pending.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`);
   if((s.tips || []).length) body+=block('照护提示',`<ul>${s.tips.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`);
  } else if(item.structured_record) {
   body+=block('结构化归档',friendlyObject(item.structured_record));
  }
  body+=block('原始记录',esc(item.note || ''));
  body+=extraMedia;
  detail(item.title,body);
 }

 function list(){
  const notes=S.nursing?.items || [];
  return `<a class="button" href="#compose">${icon('plus')} 新增护理记录</a><p class="source-note compact-note">文字 / 语音 / 图片 / 便捷护理卡 · 护工确认后入记忆</p><section class="section">${section('照护记录')}<div>${notes.map(r=>`<a class="record-card interactive-record" href="#review/${r.observation_id}"><div class="record-card-header"><span>${icon('record')} ${dateTime(r.observed_at)}</span>${badge(stages[r.stage],r.stage==='confirmed'?'':'amber')}</div><p>${esc(r.note)}</p><footer><span>${esc(r.caregiver_label)}${r.capture_summary?.media_count?' · '+r.capture_summary.media_count+'份原始材料':''} · ${r.draft_origin?originLabel(r.draft_origin):'原文留存'}</span>${icon('arrow')}</footer></a>`).join('') || empty('还没有本次录入，记下一条观察开始。')}</div></section>`;
 }
 function compose(){
  if(!composeDraft)composeDraft={resident_id:S.overview.resident.resident_id,caregiver_label:'',observed_at:S.day+'T'+new Date().toLocaleTimeString('sv-SE',{hour12:false,timeZone:'Asia/Shanghai'}).slice(0,5),note:'',idempotency_key:crypto.randomUUID()};
  const d=composeDraft;
  return heading('记录这一刻','把当班观察，留给连续照护')+`<a class="page-back" href="#records">${icon('back')} 返回护理记录</a><form id="nursing-compose" class="nursing-form"><fieldset ${saving?'disabled':''}><div class="selected-resident"><div class="avatar">王</div><div><strong>王奶奶 · 王桂芳</strong><small>2号楼 207室 A床</small></div></div><label>记录人称呼<input name="caregiver_label" autocomplete="off" maxlength="40" required value="${esc(d.caregiver_label)}"></label><label>观察发生时间<input name="observed_at" type="datetime-local" min="2026-06-01T00:00" max="${S.overview.latest_day}T23:59" required value="${esc(d.observed_at)}"></label><label>护理观察<textarea name="note" rows="6" maxlength="5000" required placeholder="记录实际观察到的活动、进食、睡眠或情绪，也可以写老人说过的话。">${esc(d.note)}</textarea></label><p class="form-help">原文会先保存。AI整理结果需要你核对后才会进入正式照护记忆。</p><div id="compose-error" class="form-error" role="status"></div><button type="submit" class="button">${icon('spark')} ${saving?'正在保存…':'保存并AI整理'}</button><button type="button" class="button secondary" data-nursing-action="save-only">仅保存原文</button></fieldset></form>`;
 }
 function eventRead(e,row){return `<div class="draft-point"><div class="section-head">${badge(categories[e.category] || '照护观察')}<span class="muted">${esc(e.predicate)}</span></div><p>${esc(e.value)}</p><blockquote>“${esc(e.source_excerpt)}”</blockquote>${CaptureUI.eventLinks(e,row)}</div>`;}
 function eventEdit(e,index){return `<fieldset class="draft-editor" data-event-index="${index}"><div class="section-head"><h3>要点 ${index+1}</h3><button type="button" class="text-button" data-nursing-remove="${index}">移除</button></div><label>类型<select name="category">${Object.entries(categories).map(([v,label])=>`<option value="${v}" ${e.category===v?'selected':''}>${label}</option>`).join('')}</select></label><label>主题<input name="predicate" maxlength="500" required value="${esc(e.predicate)}"></label><label>观察内容<textarea name="value" maxlength="500" rows="2" required>${esc(e.value)}</textarea></label><label>原文证据<textarea name="source_excerpt" maxlength="5000" rows="2" required placeholder="复制上方原文中支撑这一要点的连续片段">${esc(e.source_excerpt)}</textarea></label></fieldset>`;}
 function review(){
  const id=currentId(), row=cache.get(id) || S.nursing?.items.find(x=>x.observation_id===id);
  if(row&&!cache.has(id))cache.set(id,row);
  if(!row){fetchRow(id);return heading('护理记录','读取原文与整理进度')+(errors.has(id)?empty(esc(errors.get(id))):'<div class="loading"><span class="loader"></span>正在读取记录…</div>');}
  const done=row.stage==='confirmed', busy=row.stage==='extracting', edit=editing.has(id), points=edit?editing.get(id):row.events;
  return heading(done?'照护已记下':'核对照护记录',done?'从原文到记忆，每一条都有来源':'先核对，再让观察进入长期照护')+`<a class="page-back" href="#records">${icon('back')} 返回照护记录</a><div class="review-meta">${badge(stages[row.stage],done?'':'amber')}<span>${esc(row.caregiver_label)} · ${dateTime(row.observed_at)}</span></div><div class="source-card"><span class="eyebrow">${row.capture?'合并后的护理原文':'原始观察'}</span><p>${esc(row.note)}</p></div>${CaptureUI.evidence(row)}${row.error?`<p class="workflow-notice" role="status">${esc(row.error)}</p>`:''}${busy?`<div class="loading processing"><span class="loader"></span>正在从原文中整理照护要点…<p>原文已保存，可以离开后再回来查看。</p></div>`:''}
  ${done?`<div class="confirmation-card">${icon('check')}<div><strong>已写入 CareMemory</strong><p>${row.confirmation.event_ids.length} 个事件 · 日记忆已更新</p><small>${esc(row.confirmation.confirmed_by)}于 ${dateTime(row.confirmed_at)} 确认</small></div></div>`:''}
  ${!busy?`<section class="section">${section(done?'已确认的照护要点':edit?'编辑整理要点':'整理草稿')}<p class="form-help">${row.draft_origin?originLabel(row.draft_origin)+(done?'，已由护工核对确认。':'，仍是候选内容，确认前不会进入正式记忆。'):'尚未整理，请根据原文填写要点或使用AI整理。'}</p><form id="nursing-review" class="nursing-form">${points.map((e,i)=>edit?eventEdit(e,i):eventRead(e,row)).join('') || empty('尚无整理要点。可请求AI整理，或根据原文人工填写。')}<div id="review-error" class="form-error" role="status"></div>${!done?`<div class="review-actions">${edit?`<button type="button" class="button secondary" data-nursing-action="add-point">${icon('plus')} 添加要点</button><button type="submit" class="button">保存草稿</button>`:`<button type="button" class="button secondary" data-nursing-action="edit">${points.length?'调整草稿':'人工整理'}</button>${!['manual','llm_edited'].includes(row.draft_origin) && row.stage!=='draft_ready'?`<button type="button" class="button secondary" data-nursing-action="extract">${icon('spark')} ${row.stage==='saved'?'AI整理':'重试AI整理'}</button>`:''}`}<button type="button" class="button" data-nursing-action="confirm" ${edit||!points.length?'disabled':''}>${icon('check')} 确认并发布</button><p class="source-note compact-note">${edit?'修改后请先保存草稿，再确认入记忆。':'请核对要点与原文证据，确认后保留此版本。'}</p></div>`:`<a class="button" href="#memory">${icon('memory')} 查看照护记忆与证据</a>`}</form></section>`:''}<p class="source-note">${done?'原文与确认版本已保存':'尚未写入正式记忆'}</p>`;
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
  if(route==='records') {
   for(const [obsId,row] of Object.entries(ws.session?.observations || {})) {
    if(row?.stage==='extracting') pollWorkspaceExtract(obsId);
   }
   if(pendingComposerMedia().some(m=>m.stage==='recognizing')) pollWorkspaceMedia();
  }
  if(route.startsWith('review/')){
   const id=route.slice(7), row=cache.get(id);
   if(entering)fetchRow(id);
   if(row?.stage==='extracting')timer=setTimeout(()=>{if(currentId()===id)fetchRow(id);},1500);
  }
 }
 function collect(){return [...document.querySelectorAll('.draft-editor')].map(el=>Object.fromEntries(['category','predicate','value','source_excerpt'].map(k=>[k,el.querySelector(`[name="${k}"]`).value])));}
 async function navigate(row){cache.set(row.observation_id,row);ws.activeId=row.observation_id;S.day=row.observed_at.slice(0,10);const url=new URL(location.href);url.searchParams.set('as_of',S.day);url.hash='review/'+row.observation_id;history.pushState(null,'',url);await load();window.scrollTo(0,0);fetchRow(row.observation_id);}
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
  const byDay = new Map();
  for (const event of [...(m?.events || [])].reverse()) {
   const day = event.occurred_at.slice(0,10);
   if (!byDay.has(day)) byDay.set(day, []);
   byDay.get(day).push(event);
  }
  const groups = [...byDay].sort(([a],[b])=>b.localeCompare(a)).map(([day,events],index)=>{
   const cards = events.map(e=>`<button class="record-card" data-memory-event="${e.memory_id}"><div class="record-card-header"><span>${esc(categories[e.category] || '照护观察')} · ${fmtDate(e.occurred_at)} ${e.occurred_at.slice(11,16)}</span>${badge('护工已确认')}</div><h3>${esc(e.predicate)}</h3><p>${esc(e.value)}</p><footer><span>查看原文证据与确认来源</span>${icon('arrow')}</footer></button>`).join('');
   return `<details class="disclosure section" ${index===0?'open':''}><summary>${fmtDate(day)} · ${events.length} 条观察</summary>${cards}</details>`;
  }).join('');
  const facts=(m?.facts || []).map(f=>`<div class="list-row"><span class="row-label">${esc(f.predicate)}</span><p>${esc(f.value)}</p></div>`).join('');
  const trends=(m?.trends || []).map(t=>`<div class="list-row"><span class="row-label">${esc(t.dimension_zh || t.dimension)} · ${esc(t.window_start)}～${esc(t.window_end)}</span><p>${esc(t.content || '')}</p></div>`).join('');
  return heading('照护记忆','')+`<a class="page-back" href="#resident">${icon('back')} 返回老人档案</a><div class="memory-overview"><span class="tile-icon">${icon('memory')}</span><div><strong>${m?.event_count || 0} 个正式照护事件</strong><p>${m?.daily_state_count || 0} 份日记忆 · ${(m?.facts || []).length} 条长期事实 · ${(m?.trends || []).length} 条趋势</p></div></div>${facts?`<section class="section">${section('已确认的长期事实')}<div class="list-card">${facts}</div></section>`:''}${trends?`<section class="section">${section('跨日变化趋势')}<div class="list-card">${trends}</div></section>`:''}<section class="section">${section('已确认的观察')}${groups || empty('还没有正式事件。先录入一条观察，并发布确认。')}</section>`;
 }

 document.addEventListener('input',e=>{
  if(e.target.matches('[data-history-search]')) {
   ws.historyQuery=e.target.value;
   syncHistoryResultsDom();
   return;
  }
  if(e.target.id==='ws-input') {
   ws.text=e.target.value;
   e.target.style.height='auto';
   e.target.style.height=Math.min(e.target.scrollHeight, 96)+'px';
   clearTimeout(ws.previewTimer);
   ws.previewTimer=setTimeout(async()=>{
    const t=ws.text.trim();
    if(!t) { ws.previewText=''; const p=$('.composer-preview'); if(p) p.textContent=''; return; }
    try {
     const res=await send('/api/v0/nursing/preview',{note:t});
     const names=(res.mentions || []).map(x=>x.display_name).filter(Boolean);
     ws.previewText=names.length?`已识别涉及长者：${names.join('、')}`:'';
     const p=$('.composer-preview');
     if(p) p.textContent=ws.previewText;
    } catch {}
   },350);
   return;
  }
  if(e.target.id==='ws-caregiver') { ws.caregiver=e.target.value; localStorage.setItem(caregiverKey,ws.caregiver); return; }
  if(e.target.id==='ws-observed') { ws.observedAt=e.target.value; return; }
  if(e.target.dataset.wsMediaText) {
   const id=e.target.dataset.wsMediaText;
   ws.mediaNotes[id] ||= {text:'',exclude:false};
   ws.mediaNotes[id].text=e.target.value;
   return;
  }
  if(e.target.closest('#nursing-compose')){const values=Object.fromEntries(new FormData($('#nursing-compose')));Object.assign(composeDraft,values);composeDraft.idempotency_key=crypto.randomUUID();}
  if(e.target.closest('#nursing-review')){dirty.add(currentId());editing.set(currentId(),collect());}
 });

 document.addEventListener('change',e=>{
  if(e.target.matches('[data-ws-file]')) {
   const file=e.target.files[0];
   e.target.value='';
   ws.cameraMenuOpen=false;
   if(file) uploadWorkspaceFile(file);
   else if(page()==='records') render();
  }
  if(e.target.matches('[data-history-date]')) {
   ws.historyDate=e.target.value || '';
   if(ws.historyDate && ws.historyFilter==='today') ws.historyFilter='all';
   render();
  }
 });

 document.addEventListener('pointerdown',e=>{
  if(page()!=='records') return;
  const holdBtn=e.target.closest('#ws-hold-btn');
  if(holdBtn && !holdBtn.disabled) {
   e.preventDefault();
   ws.pressActive=true;
   ws.pressStartY=e.clientY;
   ws.recordCancel=false;
   startWorkspaceRecord();
   return;
  }
  const input=e.target.closest('#ws-input');
  if(input && !input.disabled && !ws.text.trim()) {
   ws.pressStartY=e.clientY;
   ws.recordCancel=false;
   clearTimeout(ws.pressTimer);
   ws.pressTimer=setTimeout(()=>{
    ws.pressTimer=null;
    ws.pressActive=true;
    input.blur();
    startWorkspaceRecord();
   },280);
  }
 });

 document.addEventListener('pointermove',e=>{
  if(ws.pressTimer && Math.abs(e.clientY-ws.pressStartY)>16) {
   clearTimeout(ws.pressTimer);
   ws.pressTimer=null;
  }
  if(ws.pressActive && ws.recorder?.state==='recording') {
   const shouldCancel=(ws.pressStartY-e.clientY)>48;
   if(shouldCancel!==ws.recordCancel) {
    ws.recordCancel=shouldCancel;
    const banner=$('.composer-voice-banner');
    if(banner) banner.classList.toggle('cancel',shouldCancel);
    const label=$('#ws-record-label');
    if(label) {
     const sec=Math.floor((Date.now()-ws.recordStarted)/1000);
     label.textContent=shouldCancel?'松开手指，取消本次录音':`正在录音 ${sec}s · 松开结束，上滑取消`;
    }
    const holdBtn=$('#ws-hold-btn');
    if(holdBtn) {
     holdBtn.classList.toggle('cancel',shouldCancel);
     holdBtn.textContent=shouldCancel?'松开 取消录音':'松开 结束录音';
    }
   }
  }
 });

 function endVoicePress(cancel=false) {
  if(ws.pressTimer) { clearTimeout(ws.pressTimer); ws.pressTimer=null; }
  if(!ws.pressActive) return;
  const discard=cancel || ws.recordCancel;
  ws.pressActive=false;
  if(ws.recorder?.state==='recording') stopWorkspaceRecord(discard);
 }
 document.addEventListener('pointerup',()=>endVoicePress(false));
 document.addEventListener('pointercancel',()=>endVoicePress(true));
 document.addEventListener('contextmenu',e=>{
  if(e.target.closest('#ws-hold-btn')) e.preventDefault();
 });

 document.addEventListener('keydown',e=>{
  if(e.target.id==='ws-input' && e.key==='Enter' && !e.shiftKey && !e.isComposing) {
   e.preventDefault();
   submitWorkspace();
  }
 });

 document.addEventListener('submit',async e=>{
  if(e.target.id==='ws-form'){e.preventDefault();return submitWorkspace();}
  if(e.target.classList.contains('ws-summary-form')){e.preventDefault();return saveObservationSummary(e.target.dataset.obsId,e.target);}
  if(e.target.id==='nursing-compose'){e.preventDefault();return create(true);}
  if(e.target.id!=='nursing-review')return;
  e.preventDefault();const id=currentId(),row=cache.get(id),form=e.target;if(!form.reportValidity())return;
  const events=collect();form.querySelectorAll('button').forEach(b=>b.disabled=true);
  try{const saved=await send(endpoint(id)+'/draft',{revision:row.revision,events});cache.set(id,saved);editing.delete(id);dirty.delete(id);render();toast('草稿已保存，尚未写入记忆');}
  catch(err){$('#review-error').textContent=err.message;form.querySelectorAll('button').forEach(b=>b.disabled=false);form.querySelector('[data-nursing-action="confirm"]').disabled=true;}
 });

 document.addEventListener('click',async e=>{
  if(ws.cameraMenuOpen && !e.target.closest('.composer-camera-menu') && !e.target.closest('[data-ws-action="toggle-camera-menu"]')) {
   ws.cameraMenuOpen=false;
   if(page()==='records') render();
  }
  const b=e.target.closest('button,a');if(!b)return;
  if(b.dataset.agentSession) {
   return switchSession(b.dataset.agentSession);
  }
  if(b.dataset.wsSample) {
   ws.text=b.dataset.wsSample; ws.voiceMode=false; ws.cameraMenuOpen=false; ws.error=''; render();
   const input=$('#ws-input'); if(input) { input.focus(); input.style.height='auto'; input.style.height=Math.min(input.scrollHeight, 96)+'px'; }
   return;
  }
  if(b.dataset.wsQuickSend) {
   return submitWorkspace(b.dataset.wsQuickSend);
  }
  if(b.hasAttribute('data-toggle-query-refs')) {
   const drawer=b.closest('.query-card')?.querySelector('.query-refs-drawer');
   if(drawer) drawer.open=!drawer.open;
   return;
  }
  if(b.dataset.obsPublish) {
   return publishObservation(b.dataset.obsPublish);
  }
  if(b.dataset.obsEdit) {
   ws.editingObsId=b.dataset.obsEdit; render(); return;
  }
  if(b.dataset.obsCancelEdit) {
   ws.editingObsId=null; render(); return;
  }
  if(b.dataset.wsToggleExclude) {
   const id=b.dataset.wsToggleExclude;
   ws.mediaNotes[id] ||= {text:'',exclude:false};
   ws.mediaNotes[id].exclude=!ws.mediaNotes[id].exclude;
   render(); return;
  }
  if(b.dataset.wsAction) {
   const act=b.dataset.wsAction;
   if(act==='open-sessions') return openSessionSheet();
   if(act==='new-session') return createNewSession();
   if(act==='finalize-draft') return finalizeDraftNow();
   if(act==='toggle-camera-menu') { ws.cameraMenuOpen=!ws.cameraMenuOpen; render(); return; }
   if(act==='toggle-voice-mode') {
    ws.voiceMode=!ws.voiceMode;
    ws.cameraMenuOpen=false;
    render();
    if(!ws.voiceMode) { const input=$('#ws-input'); if(input) input.focus(); }
    return;
   }
   if(act==='record') return toggleWorkspaceRecord();
  }
  if(b.dataset.factReview && b.dataset.factId) {
   b.disabled=true;
   try {
    const res=await send(`/api/v0/memory/facts/${encodeURIComponent(b.dataset.factId)}/review`,{action:b.dataset.factReview});
    toast(res.message || '已处理');
    await load();
   } catch(err) { toast(err.message); b.disabled=false; }
   return;
  }
  if(b.dataset.historyFilter) {
   ws.historyFilter=b.dataset.historyFilter;
   if(ws.historyFilter==='all' || ws.historyFilter==='today') ws.historyDate='';
   render(); return;
  }
  if(b.hasAttribute('data-open-history-cal')) {
   return openHistoryCalendar(true);
  }
  if(b.dataset.calNav) {
   const [yr,mo]=(ws.historyCalMonth || S.day.slice(0,7)).split('-').map(Number);
   const next=new Date(yr, mo-1+(b.dataset.calNav==='next'?1:-1), 1);
   ws.historyCalMonth=`${next.getFullYear()}-${String(next.getMonth()+1).padStart(2,'0')}`;
   const sheet=$('#detail-content');
   if(sheet) {
    const body=sheet.querySelector('.cal-sheet');
    if(body) body.outerHTML=renderHistoryCalendarBody();
   }
   return;
  }
  if(b.dataset.calPick) {
   ws.historyDate=b.dataset.calPick;
   if(ws.historyFilter==='today') ws.historyFilter='all';
   $('#detail-dialog')?.close();
   render(); return;
  }
  if(b.hasAttribute('data-cal-clear')) {
   ws.historyDate='';
   $('#detail-dialog')?.close();
   render(); return;
  }
  if(b.hasAttribute('data-history-date-clear')) {
   ws.historyDate='';
   render(); return;
  }
  if(b.hasAttribute('data-history-search-clear')) {
   ws.historyQuery='';
   const inp=document.querySelector('[data-history-search]');
   if(inp) { inp.value=''; inp.focus(); }
   syncHistoryResultsDom();
   return;
  }
  if(b.dataset.historyDetail) {
   return showHistoryDetail(b.dataset.historyDetail);
  }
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
  if(b.dataset.memoryEvent){const event=S.memory.events.find(x=>x.memory_id===b.dataset.memoryEvent);detail('照护记忆与原始证据',block('已确认观察',esc(event.predicate+'：'+event.value))+block('原文证据',esc(event.source_excerpt))+event.sources.map(source=>block(source.module==='plantcog'?'活动摘要与参与记录':'完整原始记录',esc(source.note)+(source.capture_id?`<br><button class="text-button" data-capture-review="${source.observation_id}">回看原始录音 / 图片与修订稿</button>`:''))+block('确认来源',`${esc(source.caregiver_label)} · ${dateTime(source.confirmed_at)}<br>${originLabel(source.draft_origin)+'，护工已确认'}<br>观察发生于 ${dateTime(source.observed_at)}`)).join(''));}
 });
 return {workspace,historyView,list,compose,review,mount,memory,navigate,syncAgent,pendingFactCard,getCached:id=>cache.get(id)};
})();
