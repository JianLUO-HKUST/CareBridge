import { upsertParticipant, setActiveParticipantId, listTrials } from './experiment.js';
import { setStoredUserSettings } from './constants.js';
let booted=false,busy=false,again=false;
export function bootCareBridge(){
 if(booted)return;booted=true;
 const incoming=new URLSearchParams(location.search).get('cb_session');
 if(incoming){sessionStorage.setItem('carebridgeRhythmRun',incoming);sessionStorage.removeItem('carebridgeRhythmReady');}
 const runId=sessionStorage.getItem('carebridgeRhythmRun');
 const pending=new Map();
 const bar=document.createElement('div');bar.className='cb-rhythm-bar';
 let residentLabel='老人';
 const label=document.createElement('span');label.textContent='正在核对训练身份…';
 const back=document.createElement('a');back.textContent='返回平台核对结果';back.href='/?as_of='+new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())+'#rhythm';
 const retry=document.createElement('button');retry.textContent='重试回传';retry.type='button';
 bar.append(label,retry,back);document.body.append(bar);
 async function sync(added){
  if(added?.carebridge_session_id===runId)pending.set(added.trial_id,added);
  if(busy){again=true;return;}busy=true;
  try{
   const trials=[...new Map([...listTrials().filter(t=>t.carebridge_session_id===runId),...pending.values()].map(t=>[t.trial_id,t])).values()];
   for(const trial of trials){
    const response=await fetch('/api/v0/rhythm/runs/'+runId+'/trials',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(trial)});
    const result=await response.json();if(!response.ok)throw Error(result.error);
    pending.delete(trial.trial_id);
   }
   label.textContent=trials.length?`${residentLabel} · 结果已回传，可返回核对；手机建议横屏`:`${residentLabel} · 尚无训练结果；手机建议横屏`;
  }catch(e){label.textContent='回传未确认，结果保留本机：'+e.message;}
  finally{busy=false;if(again){again=false;sync();}}
 }
 retry.addEventListener('click',()=>sync());window.addEventListener('carebridge:rhythm-trial',e=>sync(e.detail));
 if(!runId){label.textContent='请从CareBridge主平台进入，训练结果尚未绑定老人';return;}
 fetch('/api/v0/rhythm/runs/'+runId).then(async r=>{const config=await r.json();if(!r.ok)throw Error(config.error);residentLabel=config.display_name||'老人';sessionStorage.setItem('carebridgeRhythmParticipantId',config.participant_id||'');if(sessionStorage.getItem('carebridgeRhythmSeeded')!==runId){setStoredUserSettings(config.settings_seed);sessionStorage.setItem('carebridgeRhythmSeeded',runId);}const participant=upsertParticipant({participantId:config.participant_id,name:residentLabel,note:'CareBridge统一合成画像；非真实老人实验'});setActiveParticipantId(participant.id);sessionStorage.setItem('carebridgeRhythmReady',runId);window.dispatchEvent(new Event('carebridge:rhythm-ready'));const srcDate=config.settings_source_date?`${config.settings_source_date}共享样例`:'共享样例';label.textContent=`${residentLabel} · 设置源自${srcDate}，请先核对；建议横屏`;if(listTrials().some(t=>t.carebridge_session_id===runId))await sync();}).catch(e=>{sessionStorage.removeItem('carebridgeRhythmReady');label.textContent='身份核对失败：'+e.message;});
}
