'use strict';
const FamilyUI=(()=>{
 let data=null,selected=new Set(),reviewed=false,sequence=0;
 function panel(){return heading('家属今日摘要','把确认过的照护，整理成一份小记')+`<p class="module-description">选择适合家属了解的内容，核对后可复制或下载。此页为合成数据演示，不会自动发送给家属。</p><div id="family-body">${empty('正在读取已确认记录…')}</div>`;}
 function text(){return `${data.display_name} · ${data.day}照护小记\n合成数据演示\n\n${data.items.filter(i=>selected.has(i.id)).map(i=>`${i.occurred_at.slice(11,16)} ${i.title}：${i.text}`).join('\n')}\n\n以上为当日已确认记录，未记录不代表未照护。`;}
 function paint(){
  const el=$('#family-body');if(!el||!data)return;
  el.innerHTML=`<p class="source-note">${esc(data.notice)}</p><section class="section">${section('选择今日内容')}${data.items.map(i=>`<article class="record-card"><label class="capture-check"><input type="checkbox" data-family-select="${esc(i.id)}" ${selected.has(i.id)?'checked':''}><span><strong>${esc(i.title)}</strong><br>${esc(i.text)}</span></label><p class="source-note">${esc(i.occurred_at.slice(11,16))} · ${esc(i.confirmed_by.join('、'))} 已确认</p><button class="text-button" data-family-source="${esc(i.id)}">核对原文与确认来源 ${icon('arrow')}</button></article>`).join('')||empty('当天暂无已确认记录。可先录入并审核一条护理观察。')}</section><section class="section">${section('摘要预览')}<div class="record-card"><p style="white-space:pre-wrap;overflow-wrap:anywhere">${selected.size?esc(text()):'请选择已确认内容，生成今日小记。'}</p></div></section><label class="capture-check"><input type="checkbox" id="family-reviewed" ${reviewed?'checked':''} ${selected.size?'':'disabled'}>我已核对所选内容，适合向家属展示</label><div class="capture-submit"><button class="button" data-family-copy ${reviewed&&selected.size?'':'disabled'}>复制摘要</button><button class="button secondary" data-family-download ${reviewed&&selected.size?'':'disabled'}>下载文字版</button></div><a class="text-button" href="#records">查看护理记录 ${icon('arrow')}</a>`;
 }
 async function mount(route){
  const ticket=++sequence;data=null;reviewed=false;selected=new Set();
  if(route!=='family')return;
  try{const result=await request('/api/v0/family?as_of='+encodeURIComponent(S.day));if(ticket!==sequence||page()!=='family')return;data=result;paint();}catch(e){if(ticket===sequence&&page()==='family')$('#family-body').innerHTML=empty(e.message);}
 }
 document.addEventListener('change',e=>{
  if(e.target.dataset.familySelect){const id=e.target.dataset.familySelect;e.target.checked?selected.add(id):selected.delete(id);reviewed=false;paint();}
  if(e.target.id==='family-reviewed'){reviewed=e.target.checked;paint();}
 });
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b||!data)return;
  if(b.dataset.familySource){const item=data.items.find(i=>i.id===b.dataset.familySource);if(item)detail('摘要来源核对',block('已确认观察',esc(item.title+'：'+item.text))+block('原文证据',esc(item.evidence))+block('确认人',esc(item.confirmed_by.join('、')))+item.source_ids.map(id=>`<a class="text-button" href="#review/${encodeURIComponent(id)}" data-close="detail-dialog">查看完整原始记录</a>`).join(''));return;}
  if(!reviewed||!selected.size)return;
  if(b.hasAttribute('data-family-copy')){try{await navigator.clipboard.writeText(text());toast('摘要已复制');}catch{toast('浏览器未允许复制，请下载文字版');}}
  if(b.hasAttribute('data-family-download')){const blob=new Blob(['\ufeff'+text()],{type:'text/plain;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`CareBridge-${data.day}-家属摘要.txt`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('已生成文字版摘要');}
 });
 return {panel,mount};
})();
