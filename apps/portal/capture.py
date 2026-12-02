"""Durable multi-source capture before the existing nursing confirmation boundary."""
import base64
import hashlib
import json
import os
import re
import subprocess
import threading
import urllib.request
import uuid
from pathlib import Path

import manage
from nursing import RESIDENT_ID, WorkflowError, now


def encoded(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def uid(value):
    try:return str(uuid.UUID(value))
    except (ValueError,TypeError,AttributeError):raise WorkflowError('提交标识无效',422)


class CaptureService:
    def __init__(self,nursing,recognizer=None):
        self.nursing=nursing;self.recognizer=recognizer;self.lock=threading.RLock()
        self.root=nursing.db.parent/'media';self.root.mkdir(exist_ok=True)
        self.config=manage.read_json(manage.V0/'config/multimodal.json')
        self.model_manifest=manage.read_json(manage.V0/'config/whisper-base.manifest.json')
        with nursing.store() as store:
            store.conn.executescript('''
CREATE TABLE IF NOT EXISTS v0_captures (
 capture_id TEXT PRIMARY KEY,request_key TEXT UNIQUE NOT NULL,resident_id TEXT NOT NULL,
 stage TEXT NOT NULL,revision INTEGER NOT NULL,draft_json TEXT NOT NULL,
 submission_json TEXT,submission_hash TEXT,observation_id TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v0_capture_media (
 media_id TEXT PRIMARY KEY,capture_id TEXT NOT NULL REFERENCES v0_captures(capture_id),upload_key TEXT NOT NULL,
 kind TEXT NOT NULL,mime TEXT NOT NULL,filename TEXT NOT NULL,sha256 TEXT NOT NULL,byte_count INTEGER NOT NULL,
 relative_path TEXT NOT NULL,stage TEXT NOT NULL,revision INTEGER NOT NULL,result_json TEXT,error_code TEXT,created_at TEXT NOT NULL,
 UNIQUE(capture_id,upload_key),UNIQUE(capture_id,sha256));
CREATE TABLE IF NOT EXISTS v0_media_versions (
 media_id TEXT NOT NULL,revision INTEGER NOT NULL,result_json TEXT,error_code TEXT,created_at TEXT NOT NULL,
 PRIMARY KEY(media_id,revision));
''')
            for interrupted in store.execute("SELECT media_id,revision FROM v0_capture_media WHERE stage='recognizing'").fetchall():
                store.execute('INSERT OR IGNORE INTO v0_media_versions VALUES(?,?,NULL,?,?)',(interrupted['media_id'],interrupted['revision']+1,'interrupted',now()))
            store.execute("UPDATE v0_capture_media SET stage='failed',result_json=NULL,error_code='interrupted',revision=revision+1 WHERE stage='recognizing'")
            store.commit()

    @staticmethod
    def _vision_config():
        key = os.environ.get('CAREBRIDGE_VISION_API_KEY', '').strip()
        base = os.environ.get('CAREBRIDGE_VISION_BASE_URL', '').strip().rstrip('/')
        model = os.environ.get('CAREBRIDGE_VISION_MODEL', '').strip()
        if key and base and model:
            return {'api_key': key, 'base_url': base, 'model': model}
        return None

    def _recognize_vision_fallback(self, path, mime):
        cfg = self._vision_config()
        if not cfg:
            return None
        b64 = base64.b64encode(path.read_bytes()).decode('ascii')
        payload = {
            'model': cfg['model'],
            'temperature': 0.1,
            'max_tokens': 500,
            'messages': [{
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': '请客观、简洁地用中文描述这张养老照护现场图片中可直接观察到的文字、餐食情况、数值或环境信息。禁止做医疗诊断或推测未拍到的内容。'},
                    {'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{b64}'}},
                ],
            }],
        }
        url = cfg['base_url'] + ('/chat/completions' if not cfg['base_url'].endswith('/chat/completions') else '')
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cfg['api_key']},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode('utf-8'))
        text = (((body.get('choices') or [{}])[0].get('message') or {}).get('content') or '').strip()
        if not text:
            return None
        return {'engine': 'vision-fallback/' + cfg['model'], 'kind': 'image', 'lines': [], 'text': text[:8000], 'truncated': len(text) > 8000}

    def capabilities(self):
        python=manage.workspace_path(self.config['worker_python'])
        model=manage.workspace_path(self.config['whisper_model'])
        model_ready=all((model/f['path']).is_file() and (model/f['path']).stat().st_size==f['bytes'] for f in self.model_manifest['files'])
        vision_ready = self._vision_config() is not None
        return {'image':python.is_file() or vision_ready,'audio':python.is_file() and model_ready,
                'local_image':python.is_file(),'vision_fallback':vision_ready,
                'processing':'local+vision_fallback' if vision_ready else 'local',
                'max_file_bytes':self.config['max_file_bytes'],'max_audio_seconds':self.config['max_audio_seconds']}

    @staticmethod
    def row(store,capture_id):
        row=store.execute('SELECT * FROM v0_captures WHERE capture_id=?',(capture_id,)).fetchone()
        if not row:raise WorkflowError('采集草稿不存在',404)
        return dict(row)

    def create(self,payload):
        req_resident_id=payload.get('resident_id')
        if req_resident_id not in (None,'') and req_resident_id!=RESIDENT_ID:raise WorkflowError('请选择王奶奶的统一档案',422)
        key=uid(payload.get('request_key'))
        with self.lock,self.nursing.store() as store:
            old=store.execute('SELECT capture_id FROM v0_captures WHERE request_key=?',(key,)).fetchone()
            capture_id=old[0] if old else str(uuid.uuid4())
            if not old:
                stamp=now();store.execute("INSERT INTO v0_captures VALUES(?,?,?,'open',1,'{}',NULL,NULL,NULL,?,?)",(capture_id,key,RESIDENT_ID,stamp,stamp));store.commit()
        return self.get(capture_id)

    def get(self,capture_id):
        with self.nursing.store() as store:
            row=self.row(store,capture_id)
            media=[self.public_media(dict(r)) for r in store.execute('SELECT * FROM v0_capture_media WHERE capture_id=? ORDER BY created_at,media_id',(capture_id,))]
            for item in media:
                item['versions']=[{'revision':r['revision'],'result':json.loads(r['result_json']) if r['result_json'] else None,'error_code':r['error_code'],'created_at':r['created_at']} for r in store.execute('SELECT * FROM v0_media_versions WHERE media_id=? ORDER BY revision',(item['media_id'],))]
        submission=json.loads(row['submission_json']) if row['submission_json'] else None
        return {k:row[k] for k in ('capture_id','stage','revision','observation_id','created_at','updated_at')}|{'draft':json.loads(row['draft_json']),'media':media,'capabilities':self.capabilities(),'pending_generate':submission.get('generate_draft',False) if submission else None}

    @staticmethod
    def public_media(row):
        result={k:row[k] for k in ('media_id','kind','mime','filename','sha256','byte_count','stage','revision','error_code','created_at')}
        result.update(url='/api/v0/media/'+row['media_id'],result=json.loads(row['result_json']) if row['result_json'] else None)
        return result

    @staticmethod
    def normalize(draft):
        if not isinstance(draft,dict):raise WorkflowError('采集内容格式无效',422)
        out={}
        for key,limit in [('caregiver_label',40),('observed_at',40),('note',5000)]:
            value=draft.get(key,'')
            if not isinstance(value,str) or len(value)>limit:raise WorkflowError('采集文字超长或格式无效',422)
            out[key]=value.strip()
        quick=draft.get('quick',{})
        if not isinstance(quick,dict):raise WorkflowError('便捷记录格式无效',422)
        out['quick']={}
        for key in ('water_ml','meal_pct','meal','activity_min','mood'):
            value=quick.get(key,'')
            if not isinstance(value,str) or len(value)>50:raise WorkflowError('便捷记录格式无效',422)
            out['quick'][key]=value.strip()
        sources=draft.get('sources',{})
        if not isinstance(sources,dict) or len(sources)>5:raise WorkflowError('材料数量无效',422)
        out['sources']={}
        for key,value in sources.items():
            uid(key)
            if not isinstance(value,dict) or not isinstance(value.get('text',''),str) or len(value.get('text',''))>5000 or type(value.get('exclude',False)) is not bool:
                raise WorkflowError('材料修订文字无效',422)
            out['sources'][key]={'text':value.get('text','').strip(),'exclude':value.get('exclude',False)}
        out['reviewed']=draft.get('reviewed') is True
        return out

    def save(self,capture_id,payload):
        draft=self.normalize(payload.get('draft'))
        with self.lock,self.nursing.store() as store:
            row=self.row(store,capture_id)
            if row['stage']!='open' or type(payload.get('revision')) is not int or payload['revision']!=row['revision']:raise WorkflowError('采集稿已更新或提交，请重新核对',409)
            media_ids={r[0] for r in store.execute('SELECT media_id FROM v0_capture_media WHERE capture_id=?',(capture_id,))}
            if not set(draft['sources'])<=media_ids:raise WorkflowError('材料不属于本条采集稿',409)
            store.execute('UPDATE v0_captures SET draft_json=?,revision=revision+1,updated_at=? WHERE capture_id=?',(encoded(draft),now(),capture_id));store.commit()
        return self.get(capture_id)

    def upload(self,capture_id,key,filename,mime,data):
        key=uid(key)
        if not data or len(data)>self.config['max_file_bytes']:raise WorkflowError('文件为空或超过20MB',413)
        mime=mime.split(';')[0].lower()
        mime={'audio/x-m4a':'audio/mp4','audio/mp3':'audio/mpeg','audio/vnd.wave':'audio/wav'}.get(mime,mime)
        images={'image/jpeg':('jpg',b'\xff\xd8\xff'),'image/png':('png',b'\x89PNG\r\n\x1a\n'),'image/webp':('webp',b'RIFF')}
        audio={'audio/webm':'webm','audio/ogg':'ogg','audio/wav':'wav','audio/x-wav':'wav','audio/mpeg':'mp3','audio/mp4':'m4a','audio/flac':'flac'}
        if mime in images:
            suffix,magic=images[mime]
            if not data.startswith(magic) or (mime=='image/webp' and data[8:12]!=b'WEBP'):raise WorkflowError('图片内容与格式不符',415)
            kind='image'
        elif mime in audio:
            suffix=audio[mime];kind='audio'
            valid=(data.startswith((b'RIFF',b'OggS',b'\x1aE\xdf\xa3',b'ID3',b'fLaC')) or data[4:8]==b'ftyp' or (len(data)>=2 and data[0]==255 and data[1]&224==224))
            if not valid:raise WorkflowError('音频内容与格式不符',415)
        else:raise WorkflowError('请选择JPEG/PNG/WebP图片或常用音频文件',415)
        filename=filename.replace('\\','/').split('/')[-1][:150] or '采集材料.'+suffix
        sha=hashlib.sha256(data).hexdigest()
        with self.lock,self.nursing.store() as store:
            row=self.row(store,capture_id)
            if row['stage']!='open':raise WorkflowError('已提交采集稿不能新增材料',409)
            old=store.execute('SELECT * FROM v0_capture_media WHERE capture_id=? AND (upload_key=? OR sha256=?)',(capture_id,key,sha)).fetchone()
            if old:
                if old['sha256']!=sha:raise WorkflowError('上传标识已用于另一文件',409)
                return self.public_media(dict(old))|{'duplicate':True}
            count,total=store.execute('SELECT COUNT(*),COALESCE(SUM(byte_count),0) FROM v0_capture_media WHERE capture_id=?',(capture_id,)).fetchone()
            if count>=5 or total+len(data)>50*1024*1024:raise WorkflowError('每条记录最多5份材料，总计50MB',413)
            media_id=str(uuid.uuid4());relative=media_id+'.'+suffix;path=self.root/relative
            path.write_bytes(data)
            try:
                store.execute("INSERT INTO v0_capture_media VALUES(?,?,?,?,?,?,?,?,?,'uploaded',1,NULL,NULL,?)",(media_id,capture_id,key,kind,mime,filename,sha,len(data),relative,now()));store.commit()
            except BaseException:
                path.unlink(missing_ok=True);raise
            return self.public_media(dict(store.execute('SELECT * FROM v0_capture_media WHERE media_id=?',(media_id,)).fetchone()))

    def file(self,media_id):
        with self.nursing.store() as store:
            row=store.execute('SELECT * FROM v0_capture_media WHERE media_id=?',(media_id,)).fetchone()
        if not row:raise WorkflowError('材料不存在',404)
        path=(self.root/row['relative_path']).resolve()
        if not path.is_relative_to(self.root.resolve()) or not path.is_file():raise WorkflowError('原始材料暂不可用',404)
        if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise WorkflowError('原始材料校验失败，请核对备份；未将变更文件当作原件',409)
        return path,row['mime']

    def recognize(self,capture_id,media_id,payload):
        with self.lock,self.nursing.store() as store:
            capture=self.row(store,capture_id)
            media=store.execute('SELECT * FROM v0_capture_media WHERE media_id=? AND capture_id=?',(media_id,capture_id)).fetchone()
            if not media:raise WorkflowError('材料不存在',404)
            if capture['stage']!='open':raise WorkflowError('已提交的识别版本已冻结',409)
            if media['stage']=='recognizing':return self.get(capture_id)
            if type(payload.get('revision')) is not int or payload.get('revision')!=media['revision']:raise WorkflowError('材料版本已更新',409)
            version=media['revision']+1
            store.execute("UPDATE v0_capture_media SET stage='recognizing',revision=?,result_json=NULL,error_code=NULL WHERE media_id=?",(version,media_id));store.commit()
        self.nursing.pool.submit(self._recognize,media_id,version)
        return self.get(capture_id)

    def _recognize(self,media_id,version):
        with self.nursing.store() as store:row=dict(store.execute('SELECT * FROM v0_capture_media WHERE media_id=?',(media_id,)).fetchone())
        result=None;error=None
        try:
            path,mime=self.file(media_id)
            if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise RuntimeError('source_changed')
            if self.recognizer:result=self.recognizer(row,path)
            else:
                worker=manage.workspace_path(self.config['worker_python']);model=manage.workspace_path(self.config['whisper_model'])
                local_ready = worker.exists() and (row['kind']!='audio' or (model/'model.bin').exists())
                if not local_ready:
                    if row['kind']=='image':
                        result = self._recognize_vision_fallback(path, mime)
                    if not result:
                        raise RuntimeError('not_configured')
                else:
                    from launch import OwnedProcesses
                    owner=OwnedProcesses();process=None
                    try:
                        env={k:v for k,v in os.environ.items() if not k.endswith(('_API_KEY','_TOKEN'))}
                        env.update(PYTHONIOENCODING='utf-8',HF_HUB_OFFLINE='1')
                        process=subprocess.Popen([str(worker),str(manage.V0/'media_worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                        owner.add(process)
                        job={'path':str(path),'kind':row['kind'],'model':str(model),**{k:self.config[k] for k in ('max_image_pixels','max_audio_seconds')}}
                        output,_=process.communicate(encoded(job),timeout=self.config['worker_timeout_seconds'])
                        response=json.loads(output)
                        if not response.get('ok'):raise RuntimeError(response.get('error_code','recognition_failed'))
                        result=response['result']
                    finally:
                        if process and process.poll() is None:process.kill();process.wait()
                        owner.close()
                    if row['kind']=='image' and not (result or {}).get('text','').strip():
                        fallback = self._recognize_vision_fallback(path, mime)
                        if fallback:
                            result = fallback
            if not (result or {}).get('text','').strip():raise RuntimeError('no_text')
        except Exception as failure:
            allowed={'source_changed','not_configured','no_text','audio_too_long','no_audio','image_too_large','animated_image','interrupted'}
            error='source_changed' if isinstance(failure,WorkflowError) and failure.status==409 else str(failure) if str(failure) in allowed else 'recognition_failed';result=None
        with self.nursing.store() as store:
            store.execute('INSERT OR IGNORE INTO v0_media_versions VALUES(?,?,?,?,?)',(media_id,version+1,encoded(result) if result else None,error,now()))
            store.execute("UPDATE v0_capture_media SET stage=?,revision=revision+1,result_json=?,error_code=? WHERE media_id=? AND revision=? AND stage='recognizing'",('failed' if error else 'ready',encoded(result) if result else None,error,media_id,version));store.commit()

    @staticmethod
    def quick_text(quick):
        lines=[]
        for key,label,unit,limit in [('water_ml','饮水','毫升',10000),('meal_pct','进食比例','%',100),('activity_min','活动时长','分钟',1440)]:
            value=quick.get(key,'')
            if not value:continue
            if not re.fullmatch(r'\d{1,5}(\.\d{1,2})?',value) or not 0<=float(value)<=limit:raise WorkflowError('请核对'+label+'及单位',422)
            if key=='meal_pct':
                if quick.get('meal') not in {'早餐','午餐','晚餐','加餐'}:raise WorkflowError('请选择这次进食的餐次',422)
                label=quick['meal']+'进食比例'
            lines.append(label+'：'+f'{float(value):g}'+unit)
        if quick.get('mood'):
            if quick['mood'] not in {'平稳','愉快','低落','烦躁','未观察'}:raise WorkflowError('请选择实际观察到的情绪',422)
            if quick['mood']!='未观察':lines.append('情绪观察：'+quick['mood'])
        return '；'.join(lines)

    def commit(self,capture_id,payload):
        draft=self.normalize(payload.get('draft'));generate=payload.get('generate_draft',True)
        if type(generate) is not bool:raise WorkflowError('整理选项无效',422)
        request_hash=hashlib.sha256(encoded([draft,generate]).encode()).hexdigest()
        with self.lock:
            with self.nursing.store() as store:
                row=self.row(store,capture_id)
                if row['stage']!='open':
                    if row['submission_hash']!=request_hash:raise WorkflowError('采集稿已经提交，请使用原内容重试核对',409)
                    snapshot=json.loads(row['submission_json'])
                else:
                    if type(payload.get('revision')) is not int or payload.get('revision')!=row['revision']:raise WorkflowError('采集稿已在其他窗口更新，请重新核对',409)
                    media=[dict(r) for r in store.execute('SELECT * FROM v0_capture_media WHERE capture_id=? ORDER BY created_at,media_id',(capture_id,))]
                    for material in media:self.file(material['media_id'])
                    if set(draft['sources'])-{m['media_id'] for m in media}:raise WorkflowError('材料身份不匹配',409)
                    if any(m['stage']=='recognizing' for m in media):raise WorkflowError('材料仍在识别，请稍候或等识别结束后人工补充',409)
                    parts=[];sources=[];position=0
                    def add(label,text,kind,source_id,version=None):
                        nonlocal position
                        if not text:return
                        block='【'+label+'】\n'+text+'\n'
                        sources.append({'kind':kind,'source_id':source_id,'text':text,'note_start':position+len(label)+3,'note_end':position+len(block)-1,'recognition_version':version})
                        parts.append(block);position+=len(block)
                    add('文字补充',draft['note'],'text',capture_id)
                    add('便捷护理记录',self.quick_text(draft['quick']),'form',capture_id)
                    for index,m in enumerate(media):
                        source=draft['sources'].get(m['media_id'],{})
                        if source.get('exclude'):continue
                        text=source.get('text','').strip()
                        if not text:raise WorkflowError('请补充材料文字，或选择“仅保留附件”',422)
                        if draft['reviewed'] is not True:raise WorkflowError('请先核对识别文字与原始录音或图片',422)
                        add(('录音' if m['kind']=='audio' else '图片')+str(index+1)+'／护工核对文字',text,m['kind'],m['media_id'],m['revision'] if m['result_json'] else None)
                    note=''.join(parts).strip()
                    if not note or len(note)>5000:raise WorkflowError('请保留1–5000字的相关观察，材料过长可分条记录',422)
                    snapshot={'note':note,'sources':sources,'draft':draft,'generate_draft':generate,'media':[{'media_id':m['media_id'],'sha256':m['sha256'],'revision':m['revision']} for m in media]}
                    # Validate actor/time before freezing a capture intent.
                    if not draft['caregiver_label'] or not draft['observed_at']:raise WorkflowError('请填写记录人和观察时间',422)
                    from datetime import datetime,timedelta
                    from nursing import SHANGHAI
                    try:
                        observed=datetime.fromisoformat(draft['observed_at'])
                        if not observed.tzinfo or observed>datetime.now(SHANGHAI)+timedelta(minutes=1) or observed.date().isoformat()<'2026-06-01':raise ValueError()
                    except ValueError:raise WorkflowError('请核对观察发生时间，不能晚于当前时间',422)
                    store.execute("UPDATE v0_captures SET stage='committing',draft_json=?,submission_json=?,submission_hash=?,updated_at=? WHERE capture_id=?",(encoded(draft),encoded(snapshot),request_hash,now(),capture_id));store.commit()
            record=self.nursing.create({'resident_id':RESIDENT_ID,'caregiver_label':draft['caregiver_label'],'observed_at':draft['observed_at'],'note':snapshot['note'],'idempotency_key':str(uuid.uuid5(uuid.NAMESPACE_URL,'carebridge:capture:'+capture_id)),'generate_draft':False})
            with self.nursing.store() as store:
                store.execute("UPDATE v0_captures SET stage='committed',observation_id=?,revision=revision+1,updated_at=? WHERE capture_id=? AND stage='committing'",(record['observation_id'],now(),capture_id));store.commit()
            if generate and record['stage']=='saved':record=self.nursing.start_extract(record['observation_id'],record['revision'])
            return self.enrich(record)

    def enrich(self,record):
        with self.nursing.store() as store:
            capture=store.execute('SELECT capture_id,submission_json FROM v0_captures WHERE observation_id=?',(record['observation_id'],)).fetchone()
        if not capture:return record
        snapshot=json.loads(capture['submission_json'])
        enriched = record|{'capture':self.get(capture['capture_id'])|{'sources':snapshot['sources']}}
        kind_labels = {'text': '文字', 'form': '便捷护理卡', 'audio': '语音', 'image': '图片'}
        labels = []
        for s in snapshot.get('sources') or []:
            label = kind_labels.get(s.get('kind'))
            if label and label not in labels:
                labels.append(label)
        if labels and isinstance(enriched.get('summary_draft'), dict) and isinstance(enriched['summary_draft'].get('basic_info'), dict):
            enriched['summary_draft'] = {**enriched['summary_draft'], 'basic_info': {**enriched['summary_draft']['basic_info'], 'sources': labels}}
        return enriched

    def summary(self,record):
        # The day list must not preload every OCR box / transcript on a phone.
        with self.nursing.store() as store:
            row=store.execute('SELECT capture_id,submission_json FROM v0_captures WHERE observation_id=?',(record['observation_id'],)).fetchone()
            if not row:return record
            kinds=[r[0] for r in store.execute('SELECT DISTINCT kind FROM v0_capture_media WHERE capture_id=?',(row['capture_id'],))]
            count=store.execute('SELECT COUNT(*) FROM v0_capture_media WHERE capture_id=?',(row['capture_id'],)).fetchone()[0]
        return record|{'capture_summary':{'capture_id':row['capture_id'],'media_count':count,'kinds':kinds}}
