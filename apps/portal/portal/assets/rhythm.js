'use strict';
const RhythmUI=(()=>{
 let key=null;
 const phases={sync:'同步训练','async-basic':'初级异步','async-advanced':'高级异步'};
 function panel(){
  const rows=S.rhythm?.items || [];
  return heading('节奏手愈','同一份老人档案，保留每次训练表现')+`<p class="module-description">跟随节奏练习双手拳掌，可选择同步、初级异步或高级异步。首次使用请允许摄像头，并保持联网；手机建议横屏。开始前请核对训练设置。目标时长供护工参考，到时请手动结束，或随音乐结束。训练结果经护工确认后更新照护记忆。</p>${S.day!==S.rhythm?.today?`<button class="button secondary" data-rhythm-today>切到今天，开展本次训练</button>`:`<form id="rhythm-launch" class="nursing-form"><label>本次护工称呼<input name="actor" placeholder="姓名或工号" maxlength="40" required></label><button class="button" type="submit">${icon('music')} 进入训练与摄像头设置</button><p class="form-error" role="status"></p></form>`}<section class="section">${section('本次训练记录')} ${rows.map(r=>`<a class="record-card" href="#review/${r.observation_id}"><div class="record-card-header"><span>${esc(phases[r.trial.phase_code])} · ${esc(r.occurred_at.slice(0,16).replace('T',' '))}</span>${badge(r.stage==='confirmed'?'已确认入记忆':'待核对',r.stage==='confirmed'?'':'amber')}</div><p>训练 ${(r.trial.duration_ms/1000).toFixed(1)} 秒 · 整体 ${r.trial.overall_accuracy}%</p><p class="form-help">左手 ${r.trial.left_accuracy}% · 右手 ${r.trial.right_accuracy}% · ${r.trial.end_reason==='stopped'?'手动结束':'训练结束'}</p><footer>核对原始指标与正式记忆 ${icon('arrow')}</footer></a>`).join('') || empty('完成训练后，结果会显示在这里，等待护工核对。')}</section>${activityHistory(false)}<a class="button secondary" href="#activities">返回活动</a>`;
 }
 document.addEventListener('click',e=>{if(e.target.closest('[data-rhythm-today]'))changeDate(S.rhythm.today);});
 document.addEventListener('submit',async e=>{
  if(e.target.id!=='rhythm-launch')return;e.preventDefault();const form=e.target;if(!form.reportValidity())return;
  const button=form.querySelector('button');button.disabled=true;
  try{key ||= crypto.randomUUID();const response=await fetch('/api/v0/rhythm/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({actor:new FormData(form).get('actor'),request_key:key})});const row=await response.json();if(!response.ok)throw Error(row.error);location.href='/modules/rhythm/?cb_session='+encodeURIComponent(row.run_id);}
  catch(error){form.querySelector('.form-error').textContent=error.message;button.disabled=false;}
 });
 return {panel};
})();
