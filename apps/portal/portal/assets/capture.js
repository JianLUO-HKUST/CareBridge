'use strict';
const CaptureUI=(()=>{
 let bundle=null,draft=null,loading=false,error='',queue=Promise.resolve(),pollTimer,saveTimer,saveLabel='',dirty=false,uploading=false,submitting=false,captureGeneration=0;
 let recorder=null,stream=null,recordTimer,recordStarted=0,retryFile=null,micStarting=false,micGeneration=0;
 const touched=new Set(),keyName='carebridgeCaptureCurrent',requestName='carebridgeCaptureRequest';
 const problems={animated_image:'请上传静态图片；原材料已保留，也可人工补充说明。',not_configured:'暂时无法自动识别，可保留材料并人工填写。',no_text:'未识别到清晰文字，可回看/回听后人工补充。',audio_too_long:'录音超过3分钟，请拆分后上传。',no_audio:'未找到可解码的音轨，请换一个音频文件。',image_too_large:'图片像素过大，请缩小后上传。',source_changed:'原始材料校验失败，请重新采集。',interrupted:'上次识别中断，可重试，原材料已保留。',recognition_failed:'本次识别未完成，可重试或人工填写。'};
 async function api(path,data){const r=await fetch('/api/v0/captures'+path,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const out=await r.json();if(!r.ok)throw Error(out.error||'采集请求未完成');return out;}
 const atCompose=()=>page()==='compose';
 function defaults(){return {caregiver_label:'',observed_at:S.overview.latest_day+'T'+new Date().toLocaleTimeString('sv-SE',{hour12:false,timeZone:'Asia/Shanghai'}).slice(0,5)+':00+08:00',note:'',quick:{water_ml:'',meal_pct:'',meal:'',activity_min:'',mood:''},sources:{},reviewed:false};}
 function merge(row){
  const previous=bundle?.media || [],all=new Map(previous.map(m=>[m.media_id,m]));
  for(const m of row.media){if(!all.has(m.media_id)||all.get(m.media_id).revision<=m.revision)all.set(m.media_id,m);}
  bundle={...row,media:[...all.values()]};
  if(!draft)draft={...defaults(),...row.draft,quick:{...defaults().quick,...row.draft.quick},sources:{...row.draft.sources}};
  for(const m of bundle.media){
   draft.sources[m.media_id] ||= {text:'',exclude:false};
   if(m.stage==='ready'&&!draft.sources[m.media_id].text&&!touched.has(m.media_id)&&!draft.sources[m.media_id].exclude){draft.sources[m.media_id].text=m.result.text.slice(0,5000);draft.reviewed=false;dirty=true;}
  }
 }
 async function ensure(){
  if(bundle)return bundle;if(loading)return;loading=true;
  try{const id=localStorage.getItem(keyName);let row;
   if(id)row=await api('/'+id);
   else{let key=localStorage.getItem(requestName);if(!key){key=crypto.randomUUID();localStorage.setItem(requestName,key);}row=await api('',{request_key:key,resident_id:S.overview.resident.resident_id});localStorage.setItem(keyName,row.capture_id);localStorage.removeItem(requestName);}
   merge(row);error='';
  }catch(e){error=e.message;}finally{loading=false;if(atCompose())render();}
 }
 function repaint(){
  if(!atCompose())return;
  const active=document.activeElement;
  if(recorder?.state==='recording'||active?.type==='file'||[...document.querySelectorAll('.capture-audio')].some(a=>!a.paused)){
   const status=$('#capture-status');if(status)status.textContent=saveLabel||'识别状态已更新，离开输入框后显示';return;
  }
  const focus=active?.closest('#capture-form')?{name:active.name,source:active.dataset.sourceText,start:active.selectionStart,end:active.selectionEnd}:null;
  render();
  if(focus){const next=focus.source?document.querySelector(`[data-source-text="${focus.source}"]`):focus.name?document.querySelector(`#capture-form [name="${focus.name}"]`):null;if(next){next.focus({preventScroll:true});if(typeof focus.start==='number')try{next.setSelectionRange(focus.start,focus.end);}catch{}}}
 }
 function persist(){
  clearTimeout(saveTimer);
  if(!bundle||!draft||bundle.stage!=='open')return queue;
  const copy=structuredClone(draft);
  const id=bundle.capture_id,generation=captureGeneration;
  queue=queue.catch(()=>{}).then(async()=>{if(bundle?.capture_id!==id||generation!==captureGeneration)return;const row=await api('/'+id+'/draft',{revision:bundle.revision,draft:copy});if(bundle?.capture_id!==id||generation!==captureGeneration)return row;merge(row);saveLabel='采集草稿已保存';dirty=JSON.stringify(copy)!==JSON.stringify(draft);const status=$('#capture-status');if(status)status.textContent=saveLabel;return row;});
  return queue;
 }
 function changed(){dirty=true;saveLabel='等待保存…';const hint=$('#capture-hints');if(hint)hint.innerHTML=hints();clearTimeout(saveTimer);saveTimer=setTimeout(()=>persist().catch(e=>{error=e.message;saveLabel='尚未保存，请重试';repaint();}),800);}
 function collectForm(){
  const form=$('#capture-form');if(!form||!draft)return;
  for(const name of ['caregiver_label','note'])draft[name]=form.elements.namedItem(name).value;
  const date=form.elements.namedItem('observed_at').value;draft.observed_at=date?date+':00+08:00':'';
  for(const name of Object.keys(draft.quick))draft.quick[name]=form.elements.namedItem(name).value;
  for(const el of form.querySelectorAll('[data-source-text]'))draft.sources[el.dataset.sourceText].text=el.value;
  for(const el of form.querySelectorAll('[data-source-exclude]'))draft.sources[el.dataset.sourceExclude].exclude=el.checked;
  draft.reviewed=!!form.elements.namedItem('reviewed')?.checked;
 }
 function material(m,readonly=false,sourceText){
  const source=readonly?{text:sourceText||'',exclude:false}:draft.sources[m.media_id] || {text:'',exclude:false};
  const state=readonly?'原材料已保留':{uploaded:'原材料已保存',recognizing:'本机识别中',ready:'识别稿待核对',failed:'可重试或人工补充'}[m.stage];
  const preview=m.kind==='image'?`<a href="${m.url}" target="_blank" rel="noopener" class="capture-image-link"><img src="${m.url}" alt="${esc(m.filename)}的原始图片" loading="lazy"></a>`:`<audio class="capture-audio" controls preload="metadata" src="${m.url}"></audio>`;
  const result=m.result;
  return `<article class="capture-material source-card" data-material="${m.media_id}"><div class="section-head"><strong>${m.kind==='image'?'图片':'录音'} · ${esc(m.filename)}</strong>${badge(state,m.stage==='failed'?'amber':'gray')}</div>${preview}${m.error_code?`<p class="workflow-notice">${esc(problems[m.error_code]||'识别未完成，原材料已保留。')}</p>`:''}${result?.truncated?'<p class="workflow-notice">材料文字较多，显示部分识别稿；请只整理与本条观察有关的片段。</p>':''}
  ${m.kind==='image'&&result?.lines?`<details class="capture-fragments"><summary>查看识别行与原图位置</summary><div class="capture-lines">${result.lines.map((line,i)=>`<button type="button" class="capture-line" data-ocr-line="${i}" data-media-id="${m.media_id}">${esc(line.text)}${line.confidence<.85?' · 需重点核对':''}</button>`).join('')}</div></details>`:''}
  ${m.kind==='audio'&&result?.segments?`<details class="capture-fragments"><summary>按录音片段回听</summary>${result.segments.map((seg,i)=>`<button type="button" class="capture-line" data-audio-segment="${i}" data-media-id="${m.media_id}">${seg.start.toFixed(1)}–${seg.end.toFixed(1)}秒 · ${esc(seg.text)}</button>`).join('')}</details>`:''}
  ${m.versions?.length>1?`<details class="capture-fragments"><summary>识别历史 · 原稿保留</summary>${m.versions.map(v=>`<p>版本 ${v.revision} · ${esc(v.created_at.slice(0,16).replace('T',' '))}</p><p>${esc(v.result?.text || problems[v.error_code] || '本次识别未完成')}</p>`).join('')}</details>`:''}
  ${readonly?`<p class="form-help">提交时护工核对的文字</p><p>${esc(sourceText||'仅作为原始附件保留')}</p>${result?`<details class="capture-fragments"><summary>查看未经修改的识别稿</summary><p>${esc(result.text)}</p></details>`:''}`:`<label>核对后的材料文字<textarea data-source-text="${m.media_id}" rows="3" maxlength="5000" placeholder="识别完成后可修订；也可以对照原材料人工填写。">${esc(source.text)}</textarea></label><label class="capture-check"><input type="checkbox" data-source-exclude="${m.media_id}" ${source.exclude?'checked':''}>仅保留附件，不用其中的文字整理要点</label><div class="capture-material-actions">${m.stage!=='recognizing'?`<button type="button" class="text-button" data-capture-recognize="${m.media_id}">${m.stage==='uploaded'?'开始识别':'重试识别'}</button>`:''}${result?`<button type="button" class="text-button" data-capture-use="${m.media_id}">使用这份识别稿</button>`:''}</div>`}</article>`;
 }
 function hints(){
  const values=new Set();const texts=[draft.note,...Object.values(draft.sources).filter(s=>!s.exclude).map(s=>s.text)];
  if(draft.quick.meal_pct)values.add(Number(draft.quick.meal_pct));
  for(const t of texts){for(const match of t.matchAll(/(?:进食(?:比例)?|午饭|午餐|晚饭|晚餐|早餐|吃了)[^。\n；]{0,12}?([一二三四五六七八九十]|\d{1,3})\s*([%％成])/g)){const n=Number.isNaN(Number(match[1]))?'一二三四五六七八九十'.indexOf(match[1])+1:Number(match[1]);values.add(match[2]==='成'?n*10:n);}}
  const otherNames=new Set();for(const t of texts){for(const match of t.matchAll(/([\u4e00-\u9fff])(?:奶奶|爷爷)/g)){if(!['老','这','那','的',S.overview.resident.full_name[0]].includes(match[1]))otherNames.add(match[0]);}}
  return (values.size>1?'<p class="capture-hint">不同材料中的进食比例不一致。请核对是否为同一餐次、同一时间；系统不会替你选一个数值。</p>':'')+(otherNames.size?`<p class="capture-hint">材料中出现“${esc([...otherNames].join('、'))}”，当前档案是${esc(S.overview.resident.display_name)}。请核对记录对象或转写是否正确。</p>`:'');
 }
 function compose(){
  const modeBar=`<div class="record-mode-bar"><a class="record-mode-btn" href="#records">${icon('swap')}<span>切换为对话记录模式</span></a></div>`;
  if(!bundle){if(!loading&&!error)ensure();return modeBar+heading('记下一次照护','说一说、拍一拍，把现场观察留住')+(error?`<div class="workflow-notice">${esc(error)}<button class="button secondary" data-capture-reload>重试读取采集稿</button></div>`:'<div class="loading"><span class="loader"></span>正在准备采集草稿…</div>');}
  if(bundle.stage!=='open')return modeBar+heading('材料已提交','原始材料与核对版本已保留')+`<p class="module-description">这份采集稿已经冻结，不会覆盖原材料。</p>${bundle.observation_id?`<a class="button" href="#review/${bundle.observation_id}">继续核对护理要点</a><button class="button secondary" data-capture-new>另记一条观察</button>`:`<button class="button" data-capture-commit="${bundle.pending_generate?'true':'false'}">检查上次提交</button>`}`;
  return modeBar+heading('记下一次照护','说一说、拍一拍，把现场观察留住')+`<div class="capture-resident"><span class="tile-icon">${icon('person')}</span><div><strong>${esc(S.overview.resident.display_name)}</strong><small>${esc(S.overview.resident.room)} · 同一条记录可以组合多份材料</small></div></div><form id="capture-form" class="nursing-form"><div class="capture-meta"><label>记录人称呼<input name="caregiver_label" maxlength="40" required value="${esc(draft.caregiver_label)}"></label><label>观察发生时间<input name="observed_at" type="datetime-local" min="2026-06-01T00:00" max="${S.overview.latest_day}T23:59" required value="${esc(draft.observed_at.slice(0,16))}"></label></div>
  <section class="capture-section"><div class="section-head"><h2>留下现场材料</h2></div><div class="capture-tools"><button type="button" class="capture-tool ${recorder?.state==='recording'?'recording':''}" data-capture-record ${uploading||retryFile||micStarting?'disabled':''}>${icon(recorder?.state==='recording'?'check':'mic')}<strong>${recorder?.state==='recording'?'结束并保存录音':'录一段语音'}</strong><small id="capture-record-time">${recorder?.state==='recording'?'正在录音':'最长3分钟，也可上传音频'}</small></button><label class="capture-tool">${icon('camera')}<strong>拍照或选图片</strong><small>护理表、仪表文字或纸质记录</small><input class="capture-file" type="file" ${uploading||recorder?.state==='recording'||retryFile?'disabled':''} accept="image/jpeg,image/png,image/webp" capture="environment" data-capture-file></label></div><label class="text-button capture-upload-label">已有录音？上传音频<input class="capture-file" type="file" ${uploading||recorder?.state==='recording'||retryFile?'disabled':''} accept="audio/webm,audio/ogg,audio/wav,audio/mpeg,audio/mp4,audio/flac,.m4a,.mp3,.wav,.ogg,.webm,.flac" data-capture-file></label><p class="form-help">原音和原图先保存，再在本机识别。照片只识别文字；请核对仪表数字、单位和记录对象。</p>${uploading?'<p class="workflow-notice">正在保存材料，请稍候…</p>':''}${retryFile&&!uploading?'<button class="button secondary" type="button" data-capture-retry-file>重试保存上次材料</button><button type="button" class="text-button" data-capture-skip-file>本条不使用这份未保存材料</button>':''}${bundle.media.map(m=>material(m)).join('')}</section>
  <section class="capture-section"><h2>补充几句话</h2><label>文字观察<textarea name="note" rows="4" maxlength="5000" placeholder="例如：午饭后主动去看薄荷；活动结束说有点累，坐下休息。">${esc(draft.note)}</textarea></label><details class="capture-quick" ${Object.values(draft.quick).some(Boolean)?'open':''}><summary>便捷护理卡 · 少打几个字</summary><div class="capture-quick-grid"><label>饮水（毫升）<input type="number" min="0" max="10000" step="0.1" name="water_ml" value="${esc(draft.quick.water_ml)}"></label><label>餐次<select name="meal"><option value="">请选择</option>${['早餐','午餐','晚餐','加餐'].map(x=>`<option ${draft.quick.meal===x?'selected':''}>${x}</option>`).join('')}</select></label><label>进食比例（%）<input type="number" min="0" max="100" step="1" name="meal_pct" value="${esc(draft.quick.meal_pct)}"></label><label>活动（分钟）<input type="number" min="0" max="1440" step="0.1" name="activity_min" value="${esc(draft.quick.activity_min)}"></label><label>实际观察到的情绪<select name="mood"><option value="">未填写</option>${['平稳','愉快','低落','烦躁','未观察'].map(x=>`<option ${draft.quick.mood===x?'selected':''}>${x}</option>`).join('')}</select></label></div><p class="form-help">只填本次实际记录到的内容，留空不会补成零。</p></details></section><div id="capture-hints">${hints()}</div>
  ${bundle.media.length?`<label class="capture-check capture-review-check"><input type="checkbox" name="reviewed" ${draft.reviewed?'checked':''}>我已回看/回听，并核对要用于整理的材料文字</label>`:''}<p id="capture-status" class="source-note" role="status">${esc(saveLabel||'采集草稿保留在本机，尚未进入正式记忆')}</p>${error?`<p class="form-error" role="alert">${esc(error)}</p>`:''}<div class="capture-submit"><button class="button" type="submit" ${submitting||uploading||recorder?.state==='recording'?'disabled':''}>${icon('spark')} 下一步，整理照护要点</button><button class="button secondary" type="button" data-capture-commit="false" ${submitting||uploading||recorder?.state==='recording'?'disabled':''}>提交原文，稍后人工整理</button><button class="text-button" type="button" data-capture-save>保存采集草稿，稍后继续</button><p class="form-help">AI整理只使用核对后的文字；最终还需你确认照护要点，才会写入CareMemory。</p></div></form>`;
 }
 async function refresh(){if(!bundle)return;const id=bundle.capture_id,generation=captureGeneration;try{const row=await api('/'+id);if(bundle?.capture_id!==id||generation!==captureGeneration)return;merge(row);error='';if(dirty)changed();repaint();}catch(e){error=e.message;repaint();}finally{if(atCompose()&&bundle?.media.some(m=>m.stage==='recognizing')){clearTimeout(pollTimer);pollTimer=setTimeout(refresh,1200);}}}
 function mount(route){clearTimeout(pollTimer);if(route==='compose'&&bundle?.media.some(m=>m.stage==='recognizing'))pollTimer=setTimeout(refresh,1200);}
 async function recognize(id){try{await persist();const m=bundle.media.find(x=>x.media_id===id);merge(await api('/'+bundle.capture_id+'/media/'+id+'/recognize',{revision:m.revision}));error='';repaint();}catch(e){error=e.message;repaint();}}
 async function upload(file){
  if(uploading)return;uploading=true;retryFile=file;error='';repaint();
  try{await ensure();await persist();const mime=file.type||({'jpg':'image/jpeg','jpeg':'image/jpeg','png':'image/png','webp':'image/webp','m4a':'audio/mp4','wav':'audio/wav','mp3':'audio/mpeg','ogg':'audio/ogg','webm':'audio/webm','flac':'audio/flac'}[file.name.split('.').pop().toLowerCase()]||'');const response=await fetch('/api/v0/captures/'+bundle.capture_id+'/files',{method:'POST',headers:{'Content-Type':mime,'X-Upload-Key':crypto.randomUUID(),'X-File-Name':encodeURIComponent(file.name)},body:file});const m=await response.json();if(!response.ok)throw Error(m.error);bundle.media=[...bundle.media.filter(x=>x.media_id!==m.media_id),m];draft.sources[m.media_id] ||= {text:'',exclude:false};draft.reviewed=false;await persist();retryFile=null;if(m.duplicate)toast('相同材料已保存，已找到原附件');if(m.stage==='uploaded'||m.stage==='failed')await recognize(m.media_id);}
  catch(e){error=e.message+'。原文件可用同一内容重试，不会重复添加。';}finally{uploading=false;repaint();}
 }
 function stopRecording(){if(recorder&&recorder.state==='recording')recorder.stop();clearInterval(recordTimer);stream?.getTracks().forEach(t=>t.stop());stream=null;}
 async function toggleRecord(){
  if(recorder?.state==='recording'){stopRecording();return;}
  if(uploading||recorder||micStarting)return;if(retryFile){error='请先重试保存上次材料，或明确选择不使用。';repaint();return;}micStarting=true;const generation=micGeneration;error='';
  try{if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)throw Error('当前浏览器无法直接录音，可改用上传音频');stream=await navigator.mediaDevices.getUserMedia({audio:true});if(!atCompose()||generation!==micGeneration){stream.getTracks().forEach(t=>t.stop());stream=null;return;}const type=['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));recorder=new MediaRecorder(stream,type?{mimeType:type}:undefined);const chunks=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};recorder.onstop=()=>{clearInterval(recordTimer);stream?.getTracks().forEach(t=>t.stop());stream=null;const blob=new Blob(chunks,{type:recorder.mimeType});const suffix=recorder.mimeType.includes('mp4')?'m4a':recorder.mimeType.includes('ogg')?'ogg':'webm';recorder=null;if(blob.size)upload(new File([blob],'护理录音-'+Date.now()+'.'+suffix,{type:blob.type}));else{error='没有录到声音，请重试或上传音频';repaint();}};recordStarted=Date.now();recorder.start(1000);render();recordTimer=setInterval(()=>{const seconds=Math.floor((Date.now()-recordStarted)/1000);const node=$('#capture-record-time');if(node)node.textContent=seconds+'秒 · 点击结束保存';if(seconds>=178)stopRecording();},500);}
   catch(e){stream?.getTracks().forEach(t=>t.stop());stream=null;error=e.name==='NotAllowedError'?'没有获得麦克风权限，可选择上传音频。':e.message;repaint();}
  finally{micStarting=false;if(atCompose())render();}
 }
 async function commit(generate){
  if(submitting||uploading||recorder?.state==='recording')return;if(retryFile){error='还有一份未确认保存的材料，请先重试保存或明确选择不使用。';repaint();return;}const form=$('#capture-form');if(form&&!form.reportValidity())return;
  collectForm();submitting=true;error='';form?.querySelectorAll('button,input,textarea,select').forEach(el=>el.disabled=true);
  try{await persist();const row=await api('/'+bundle.capture_id+'/commit',{revision:bundle.revision,draft,generate_draft:generate});localStorage.removeItem(keyName);captureGeneration++;bundle=null;draft=null;touched.clear();dirty=false;await NursingUI.navigate(row);}
  catch(e){error=e.message;try{const row=await api('/'+bundle.capture_id);merge(row);}catch{}repaint();}
  finally{submitting=false;if(atCompose())repaint();}
 }
 function evidence(row){if(!row.capture)return '';return `<section class="section capture-evidence"><div class="section-head"><h2>原始材料与修订留痕</h2>${badge('原材料保留')}</div>${row.capture.media.map(m=>material(m,true,row.capture.sources.find(s=>s.source_id===m.media_id)?.text)).join('')}</section>`;}
 function eventLinks(event,row){
  if(!row?.capture)return '';
  return row.capture.sources.filter(s=>s.text.includes(event.source_excerpt)).map(s=>['audio','image'].includes(s.kind)?`<button class="text-button capture-origin" type="button" data-capture-origin="${s.source_id}" data-capture-excerpt="${esc(event.source_excerpt)}">${s.kind==='image'?'查看对应图片来源':'回听对应录音来源'} ${icon('arrow')}</button>`:`<p class="form-help">来源：${s.kind==='form'?'便捷护理卡':'文字补充'}</p>`).join('');
 }
 function findMedia(id){return bundle?.media.find(m=>m.media_id===id);}
 function sourceFromPage(id){const rowId=page().startsWith('review/')?page().slice(7):null;return rowId?NursingUI.getCached(rowId)?.capture?.media.find(m=>m.media_id===id):findMedia(id);}
 document.addEventListener('input',e=>{
  if(!e.target.closest('#capture-form')||!draft)return;
  const el=e.target;
  if(el.dataset.sourceText){draft.sources[el.dataset.sourceText].text=el.value;touched.add(el.dataset.sourceText);draft.reviewed=false;const check=$('#capture-form [name="reviewed"]');if(check)check.checked=false;}
  else if(el.dataset.sourceExclude){draft.sources[el.dataset.sourceExclude].exclude=el.checked;draft.reviewed=false;const check=$('#capture-form [name="reviewed"]');if(check)check.checked=false;}
  else if(el.name==='observed_at')draft.observed_at=el.value?el.value+':00+08:00':'';
  else if(el.name==='reviewed')draft.reviewed=el.checked;
  else if(el.name in draft.quick)draft.quick[el.name]=el.value;
  else if(['caregiver_label','note'].includes(el.name))draft[el.name]=el.value;
  changed();
 });
 document.addEventListener('change',e=>{if(e.target.matches('[data-capture-file]')){const file=e.target.files[0];e.target.blur();if(file)upload(file);}});
 document.addEventListener('focusout',e=>{if(e.target.closest('#capture-form')&&!recorder)setTimeout(()=>{if(!document.activeElement?.closest('#capture-form')&&atCompose())repaint();},50);});
 document.addEventListener('submit',e=>{if(e.target.id==='capture-form'){e.preventDefault();commit(true);}});
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button,a');if(!b)return;
  if(b.hasAttribute('data-capture-record'))return toggleRecord();
  if(b.hasAttribute('data-capture-reload')){error='';return ensure();}
  if(b.hasAttribute('data-capture-new')){localStorage.removeItem(keyName);captureGeneration++;bundle=null;draft=null;return render();}
  if(b.hasAttribute('data-capture-save')){collectForm();try{await persist();toast('采集草稿已保存，可稍后继续');}catch(e){error=e.message;repaint();}return;}
  if(b.hasAttribute('data-capture-commit'))return commit(b.dataset.captureCommit!=='false');
  if(b.dataset.captureRecognize)return recognize(b.dataset.captureRecognize);
  if(b.hasAttribute('data-capture-retry-file')&&retryFile)return upload(retryFile);
  if(b.hasAttribute('data-capture-skip-file')){retryFile=null;error='';return repaint();}
  if(b.dataset.captureUse){const m=findMedia(b.dataset.captureUse);draft.sources[m.media_id].text=m.result.text.slice(0,5000);draft.reviewed=false;touched.delete(m.media_id);changed();return render();}
  if(b.dataset.ocrLine!==undefined){const m=sourceFromPage(b.dataset.mediaId),line=m.result.lines[Number(b.dataset.ocrLine)];const box=line.box.map(([x,y])=>`${x/m.result.width*100},${y/m.result.height*100}`).join(' ');detail('对照原图位置',`<div class="capture-located"><img src="${m.url}" alt="原始图片"><svg viewBox="0 0 100 100" preserveAspectRatio="none"><polygon points="${box}"/></svg></div><p>${esc(line.text)}</p><p class="form-help">方框来自本机文字识别；请以原图为准。修订文字不会覆盖原识别稿。</p>`);}
  if(b.dataset.audioSegment!==undefined){const m=sourceFromPage(b.dataset.mediaId);const segment=m.result.segments[Number(b.dataset.audioSegment)];const audio=document.querySelector(`[data-material="${m.media_id}"] audio`);audio.currentTime=segment.start;try{await audio.play();}catch{toast('请点录音播放键回听');}}
  if(b.dataset.captureReview){$('#detail-dialog')?.close();location.hash='review/'+b.dataset.captureReview;}
  if(b.dataset.captureOrigin){
   const m=sourceFromPage(b.dataset.captureOrigin),excerpt=b.dataset.captureExcerpt;if(!m)return;
   if(m.kind==='image'){
    const line=m.result?.lines?.find(x=>x.text.includes(excerpt)||excerpt.includes(x.text));
    const overlay=line?`<svg viewBox="0 0 100 100" preserveAspectRatio="none"><polygon points="${line.box.map(([x,y])=>`${x/m.result.width*100},${y/m.result.height*100}`).join(' ')}"/></svg>`:'';
    detail('此条观察的图片来源',`<div class="capture-located"><img src="${m.url}" alt="原始图片">${overlay}</div>${block('护工核对的原文片段',esc(excerpt))}<p class="form-help">${line?'位置框来自原图识别行。':'修订文字未与原识别行直接对齐，请对照整张原图。'}</p>`);
   }else{
    const segment=m.result?.segments?.find(x=>x.text.includes(excerpt)||excerpt.includes(x.text));
    detail('此条观察的录音来源',`<audio controls preload="metadata" style="width:100%" src="${m.url}${segment?'#t='+segment.start+','+segment.end:''}"></audio>${block('护工核对的原文片段',esc(excerpt))}<p class="form-help">${segment?`对应识别片段 ${segment.start}–${segment.end} 秒；请回听确认。`:'修订文字未与识别片段直接对齐，从录音开头回听。'}</p>`);
   }
  }
 });
 window.addEventListener('hashchange',()=>{if(!atCompose()){micGeneration++;clearTimeout(pollTimer);if(recorder?.state==='recording')stopRecording();if(dirty)persist().catch(()=>{});}});
 window.addEventListener('beforeunload',e=>{if(recorder?.state==='recording'||uploading||retryFile||dirty){e.preventDefault();e.returnValue='';}});
 async function resume(id){
  if(uploading||submitting||micStarting||recorder?.state==='recording')throw Error('请先完成当前采集操作');
  await persist();await queue;
  const row=await api('/'+encodeURIComponent(id));
  if(row.stage==='committed')throw Error('材料已提交，请刷新交班卡查看审核记录');
  clearTimeout(saveTimer);clearTimeout(pollTimer);captureGeneration++;
  bundle=null;draft=null;touched.clear();dirty=false;retryFile=null;
  merge(row);localStorage.setItem(keyName,id);error='';
  if(atCompose())render();else location.hash='compose';
 }
 return {compose,mount,evidence,eventLinks,resume};
})();
