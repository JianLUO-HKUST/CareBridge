"""Mobile portal, reviewed nursing writes and owned-module proxy."""
from __future__ import annotations

import json
import mimetypes
import os
import sqlite3
import traceback
import urllib.error
import urllib.request
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import manage
import paths
from nursing import NursingService, WorkflowError, latest_day
from nursing_agent import NursingAgentService
from care_loop import CareLoop
from rhythm import RhythmService
from capture import CaptureService
from handover import HandoverService
from family import family_summary

ROOT = paths.PORTAL_ROOT
PUBLIC = ROOT / 'portal'
RESIDENT_ID = paths.canonical_resident_id()
# Windows mimetypes often maps .js -> text/plain; nosniff then blocks script execution.
STATIC_TYPES = {
    '.css': 'text/css',
    '.html': 'text/html',
    '.js': 'application/javascript',
    '.json': 'application/json',
    '.svg': 'image/svg+xml',
}


def content_type(path):
    suffix = Path(path).suffix.lower()
    mime = STATIC_TYPES.get(suffix) or mimetypes.guess_type(Path(path).name)[0] or 'application/octet-stream'
    if mime.startswith('text/') or mime in {'application/javascript', 'application/json'}:
        mime += '; charset=utf-8'
    return mime


def read_json(rel, base=None):
    root = base or paths.dataset_source_dir()
    return json.loads((root / rel).read_text(encoding='utf-8'))


def read_lines(rel, base=None):
    root = base or paths.dataset_source_dir()
    return [json.loads(line) for line in (root / rel).read_text(encoding='utf-8').splitlines() if line.strip()]


class PortalData:
    def __init__(self, dataset=None):
        self.dataset_dir = paths.dataset_dir(dataset)
        self.dataset_meta = paths.dataset_config(self.dataset_dir)
        self.source_dir = paths.dataset_source_dir(self.dataset_dir)
        self.master = read_json('01_core_profile/resident_master.json', self.source_dir)
        self.daily = read_lines('02_longitudinal/daily_health_summary.jsonl', self.source_dir)
        self.events = read_lines('02_longitudinal/unified_event_log.jsonl', self.source_dir)
        self.raw = read_lines('03_situated_ui_intake/raw_multimodal_intakes.jsonl', self.source_dir)
        self.drafts = {r['source_input_id']: r for r in read_lines('03_situated_ui_intake/ai_structured_drafts.jsonl', self.source_dir)}
        self.plans = read_json('05_health_plan/health_plan_snapshots.json', self.source_dir)
        self.garden = read_json('07_garden_care/garden_sessions.json', self.source_dir)
        self.rhythm = read_json('06_rhythm_hand_heal/rhythm_hand_heal_sessions.json', self.source_dir)

    @staticmethod
    def valid_day(value):
        try:
            if date.fromisoformat(value).isoformat() != value or not '2026-06-01' <= value <= latest_day():
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError('请选择2026年6月1日至今天之间的日期')
        return value

    def overview(self, day):
        day = self.valid_day(day)
        snapshot = next((s for s in self.plans if s['input']['resident']['careMemory']['updatedAt'][:10] == day), None)
        # Do not deliver historical snapshot narratives that describe dates after as_of.
        plan = None if snapshot is None else {'tasks': snapshot['output']['generated_daily_tasks'], 'feedback': snapshot['input']['feedback'], 'source': 'shared_mock_snapshot'}
        raw = [r for r in self.raw if r['captured_at'][:10] == day]
        return {'resident': self.master, 'as_of': day, 'mode': 'historical_synthetic_replay', 'daily': next((r for r in self.daily if r['date'] == day), None), 'plan': plan,
                'garden_count': sum(s['activity_time'][:10] <= day for s in self.garden), 'rhythm_count': sum(s['started_at'][:10] <= day for s in self.rhythm),
                'recent_daily': [r for r in self.daily if (date.fromisoformat(day) - timedelta(days=6)).isoformat() <= r['date'] <= day],
                'record_count': len(raw), 'pending_count': sum(self.drafts[r['input_id']]['review_status'] == 'pending_review' for r in raw),
                'scenarios': self.dataset_meta.get('scenarios', [{'date': '2026-08-18', 'label': '稳定期'}, {'date': '2026-08-23', 'label': '低参与期'}, {'date': '2026-08-28', 'label': '恢复期'}, {'date': '2026-08-30', 'label': '待确认演示'}])}

    def records(self, day):
        self.valid_day(day)
        return [{'raw': r, 'draft': self.drafts.get(r['input_id'])} for r in self.raw if r['captured_at'][:10] == day]

    def records_upto(self, day):
        self.valid_day(day)
        return [{'raw': r, 'draft': self.drafts.get(r['input_id'])} for r in self.raw if r['captured_at'][:10] <= day]

    def activities(self, day):
        self.valid_day(day)
        return {'garden': [s for s in self.garden if s['activity_time'][:10] <= day], 'rhythm': [s for s in self.rhythm if s['started_at'][:10] <= day], 'rhythm_runtime_connected': False}


def create_server(port=8760, health_port=8761, garden_port=8762, host='127.0.0.1', nursing_service=None, agent_service=None):
    data = PortalData()
    nursing = nursing_service or NursingService()
    loop = CareLoop(nursing, data.master, health_port, garden_port)
    rhythm = RhythmService(nursing)
    capture = CaptureService(nursing)
    agent = agent_service or NursingAgentService(nursing, capture)
    handover = HandoverService(nursing, loop)
    upstream = {'health_plan': f'http://127.0.0.1:{health_port}', 'plantcog': f'http://127.0.0.1:{garden_port}'}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def module_status():
        modules = []
        for key, path, title in [('health_plan', '/api/health', '健康计划'), ('plantcog', '/api/v1/garden/meta/health', '园艺共护')]:
            ready = False
            try:
                with opener.open(upstream[key] + path, timeout=1) as response:
                    ready = response.status == 200 and bool(json.load(response).get('ok'))
            except (OSError, ValueError):
                pass
            modules.append({'module': key, 'title': title, 'status': 'ready' if ready else 'unavailable', 'integration_status': 'reviewed_loop_connected'})
        db = nursing.db
        counts = None
        if db.exists():
            with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
                counts = {t: conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ['residents', 'intakes', 'events', 'facts']}
        rhythm_ready = (paths.RHYTHM_DIR / 'js/carebridge-bridge.js').is_file()
        modules += [{'module': 'carememory', 'title': '照护记忆', 'status': 'ready' if counts else 'unavailable', 'integration_status': 'reviewed_nursing_connected', 'counts': counts}, {'module': 'rhythm_hand_heal', 'title': '节奏手愈', 'status': 'ready' if rhythm_ready else 'unavailable', 'integration_status': 'rhythm_review_connected' if rhythm_ready else 'not_connected', 'camera_verified':False}]
        return {'modules': modules, 'cross_module_loop_connected': all(m['status']=='ready' for m in modules[:3])}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send_bytes(self, status, blob, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(blob)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(blob)

        def json(self, status, obj):
            self.send_bytes(status, json.dumps(obj, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

        def proxy(self, module, path, theme=False):
            length = int(self.headers.get('Content-Length', '0'))
            if length > 12 * 1024 * 1024:
                return self.json(413, {'error': '上传内容过大'})
            body = self.rfile.read(length) if length else None
            headers = {k: self.headers[k] for k in ('Content-Type', 'Accept') if k in self.headers}
            req = urllib.request.Request(upstream[module] + path, data=body, headers=headers, method=self.command)
            try:
                response = opener.open(req, timeout=120)
            except urllib.error.HTTPError as error:
                response = error
            except OSError:
                return self.json(503, {'error': '模块暂时无法连接，请返回主平台查看运行状态'})
            with response:
                content_type = response.headers.get('Content-Type', 'application/octet-stream')
                blob = response.read()
                if theme and response.status == 200 and content_type.startswith('text/html'):
                    styles = (f'<link rel="stylesheet" href="/assets/theme.css">'
                              f'<link rel="stylesheet" href="/assets/module-theme.css" data-module="{module}">')
                    blob = blob.replace(b'</head>', styles.encode() + b'</head>', 1)
                self.send_bytes(response.status, blob, content_type)

        def do_GET(self):
            self.handle_request()

        def do_HEAD(self):
            self.handle_request()

        def do_POST(self):
            self.handle_request()

        def do_PATCH(self):
            self.handle_request()

        def do_DELETE(self):
            self.handle_request()

        def check_origin(self):
            origin = self.headers.get('Origin')
            allowed = {f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}'}
            extra = os.environ.get('CAREBRIDGE_ALLOWED_ORIGINS', '')
            for item in extra.split(','):
                cleaned = item.strip().rstrip('/')
                if cleaned:
                    allowed.add(cleaned)
            if origin and origin.rstrip('/') not in allowed:
                raise WorkflowError('不接受其他站点提交的护理数据', 403)

        def read_payload(self, max_bytes=65536):
            self.check_origin()
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                raise WorkflowError('请使用JSON格式提交', 415)
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= max_bytes:
                raise WorkflowError('提交内容为空或过大', 413)
            try:
                payload = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise WorkflowError('提交内容格式不正确')
            if not isinstance(payload, dict):
                raise WorkflowError('提交内容格式不正确')
            return payload

        def resident_route(self, path, day, query=None):
            data.valid_day(day)
            query = query or {}
            resident_id = query.get('resident_id', [None])[0]
            parts = path.strip('/').split('/')
            if path == '/api/v0/residents':
                if self.command in {'GET', 'HEAD'}:
                    return self.json(200, {'items': nursing.list_residents(data.master)})
                if self.command == 'POST':
                    payload = self.read_payload()
                    return self.json(201, {'resident': nursing.create_resident(payload)})
                return self.json(405, {'error': '不支持此操作'})
            if path == '/api/v0/resident/profile':
                if self.command != 'PATCH':
                    return self.json(405, {'error': '不支持此操作'})
                payload = self.read_payload()
                updated = nursing.update_profile_overrides(payload, data.master, resident_id=resident_id)
                return self.json(200, {'resident': updated})
            if path == '/api/v0/resident/items':
                if self.command in {'GET', 'HEAD'}:
                    return self.json(200, nursing.list_personal_items(day, resident_id=resident_id))
                if self.command == 'POST':
                    payload = self.read_payload()
                    return self.json(201, nursing.create_personal_item(payload, default_date=day, resident_id=resident_id))
                return self.json(405, {'error': '不支持此操作'})
            if len(parts) == 5 and parts[:4] == ['api', 'v0', 'resident', 'items']:
                item_id = parts[4]
                if self.command == 'PATCH':
                    payload = self.read_payload()
                    return self.json(200, nursing.update_personal_item(item_id, payload))
                if self.command == 'DELETE':
                    self.check_origin()
                    return self.json(200, nursing.delete_personal_item(item_id, resident_id=resident_id))
                return self.json(405, {'error': '不支持此操作'})
            return self.json(404, {'error': '未找到对应档案接口'})

        def nursing_route(self, path, day, query=None):
            data.valid_day(day)
            query = query or {}
            parts = path.strip('/').split('/')
            if self.command in {'GET', 'HEAD'}:
                if path == '/api/v0/nursing':
                    result=nursing.list(day)
                    result['items']=[capture.summary(row) for row in result['items']]
                    return self.json(200,result)
                if path == '/api/v0/nursing/history':
                    filter_key = query.get('filter', ['all'])[0]
                    author = query.get('author', [''])[0]
                    return self.json(200, nursing.history(day, filter_key=filter_key, author=author, static_records=data.records_upto(day), capture_service=capture))
                if path == '/api/v0/nursing/agent/sessions':
                    caregiver = query.get('caregiver', ['当班护工'])[0]
                    explicit_as_of = query.get('as_of', [None])[0]
                    return self.json(200, agent.list_sessions(as_of=explicit_as_of, caregiver_label=caregiver))
                if len(parts) == 6 and parts[:5] == ['api', 'v0', 'nursing', 'agent', 'sessions']:
                    explicit_as_of = query.get('as_of', [None])[0]
                    return self.json(200, agent.get_session(parts[5], as_of=explicit_as_of))
                if path == '/api/v0/memory': return self.json(200, nursing.memory(day))
                if path == '/api/v0/memory/insights': return self.json(200, nursing.insights(day))
                if len(parts) == 5 and parts[:4] == ['api', 'v0', 'nursing', 'intakes']:
                    return self.json(200, capture.enrich(nursing.get(parts[4], day)))
                return self.json(404, {'error': '未找到对应记录'})
            if self.command != 'POST': return self.json(405, {'error': '不支持此操作'})
            payload = self.read_payload()
            if path == '/api/v0/nursing/agent/sessions':
                explicit_as_of = query.get('as_of', [None])[0]
                return self.json(201, agent.create_session(as_of=explicit_as_of, caregiver_label=payload.get('caregiver_label', '当班护工'), title=payload.get('title', '新对话')))
            if len(parts) == 7 and parts[:5] == ['api', 'v0', 'nursing', 'agent', 'sessions']:
                session_id, action = parts[5], parts[6]
                explicit_as_of = query.get('as_of', [None])[0]
                if action == 'messages':
                    return self.json(200, agent.send_message(session_id, payload, as_of=explicit_as_of))
                if action == 'finalize':
                    return self.json(200, agent.finalize_draft(session_id, payload, as_of=explicit_as_of))
                return self.json(404, {'error': '不支持此会话操作'})
            if path == '/api/v0/nursing/preview':
                return self.json(200, nursing.preview_mentions(payload.get('note', '')))
            if len(parts) == 6 and parts[:4] == ['api', 'v0', 'memory', 'facts'] and parts[5] == 'review':
                return self.json(200, nursing.review_fact(parts[4], payload.get('action')))
            if path == '/api/v0/nursing/intakes':
                if payload.get('generate_draft', True) is not True and payload.get('generate_draft') is not False:
                    raise WorkflowError('请选择是否整理草稿', 422)
                row = nursing.create(payload)
                if payload.get('generate_draft', True) and row['stage'] == 'saved':
                    row = nursing.start_extract(row['observation_id'], row['revision'])
                return self.json(201, capture.enrich(row))
            if len(parts) == 6 and parts[:4] == ['api', 'v0', 'nursing', 'intakes']:
                observation_id, action = parts[4:]
                nursing.get(observation_id, day)
                if action == 'extract': result = nursing.start_extract(observation_id, payload.get('revision'))
                elif action == 'draft': result = nursing.save_draft(observation_id, payload.get('revision'), payload.get('events'))
                elif action == 'summary': result = nursing.save_summary(observation_id, payload.get('revision'), payload.get('summary'))
                elif action == 'publish': result = nursing.publish(observation_id, payload.get('revision'), payload.get('summary'))
                elif action == 'confirm': result = nursing.confirm(observation_id, payload.get('revision'))
                else: return self.json(404, {'error': '不支持此操作'})
                return self.json(200, capture.enrich(result))
            return self.json(404, {'error': '不支持此操作'})

        def handle_request(self):
            url = urlsplit(self.path)
            path = unquote(url.path)
            query = parse_qs(url.query)
            day = query.get('as_of', ['2026-08-28'])[0]
            try:
                if path == '/api/v0/family':
                    data.valid_day(day)
                    if self.command in {'GET','HEAD'}: return self.json(200,family_summary(nursing,day,data.master))
                    return self.json(405,{'error':'家属摘要只读'})
                if path == '/api/v0/handover':
                    data.valid_day(day)
                    if self.command in {'GET','HEAD'}: return self.json(200,handover.board(day))
                    if self.command == 'POST': return self.json(200,handover.receive(day,self.read_payload()))
                    return self.json(405,{'error':'不支持此操作'})
                if path=='/api/v0/captures' or path.startswith('/api/v0/captures/'):
                    parts=path.strip('/').split('/')
                    if self.command in {'GET','HEAD'}:
                        if len(parts)==4:return self.json(200,capture.get(parts[3]))
                        if path=='/api/v0/captures':return self.json(200,{'capabilities':capture.capabilities()})
                    elif self.command=='POST':
                        if len(parts)==5 and parts[4]=='files':
                            self.check_origin()
                            length=int(self.headers.get('Content-Length','0'))
                            if not 0<length<=capture.config['max_file_bytes']:raise WorkflowError('文件为空或超过20MB',413)
                            blob=self.rfile.read(length)
                            if len(blob)!=length:raise WorkflowError('上传未完整接收，请用同一文件重试',400)
                            return self.json(201,capture.upload(parts[3],self.headers.get('X-Upload-Key'),unquote(self.headers.get('X-File-Name','')),self.headers.get('Content-Type',''),blob))
                        payload=self.read_payload(131072)
                        if path=='/api/v0/captures':return self.json(201,capture.create(payload))
                        if len(parts)==5 and parts[4]=='draft':return self.json(200,capture.save(parts[3],payload))
                        if len(parts)==5 and parts[4]=='commit':return self.json(200,capture.commit(parts[3],payload))
                        if len(parts)==7 and parts[4]=='media' and parts[6]=='recognize':return self.json(202,capture.recognize(parts[3],parts[5],payload))
                    return self.json(404,{'error':'采集接口不存在'})
                if path.startswith('/api/v0/media/'):
                    if self.command not in {'GET','HEAD'}:return self.json(405,{'error':'原始材料只读'})
                    file,mime=capture.file(path.rsplit('/',1)[-1])
                    span=self.headers.get('Range')
                    if span:
                        import re
                        size=file.stat().st_size;match=re.fullmatch(r'bytes=(\d+)-(\d*)',span)
                        if not match:return self.json(416,{'error':'资源范围无效'})
                        start=int(match[1]);end=min(int(match[2]) if match[2] else size-1,size-1)
                        if start>end:return self.json(416,{'error':'资源范围无效'})
                        self.send_response(206);self.send_header('Content-Type',mime);self.send_header('Content-Range',f'bytes {start}-{end}/{size}');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
                        if self.command!='HEAD':
                            with file.open('rb') as stream:stream.seek(start);self.wfile.write(stream.read(end-start+1))
                        return
                    return self.send_bytes(200,file.read_bytes(),mime)
                if path == '/api/v0/rhythm' or path.startswith('/api/v0/rhythm/'):
                    data.valid_day(day)
                    parts=path.strip('/').split('/')
                    if self.command in {'GET','HEAD'}:
                        if path=='/api/v0/rhythm':return self.json(200,rhythm.list(day))
                        if len(parts)==5 and parts[3]=='runs':return self.json(200,rhythm.get(parts[4]))
                    elif self.command=='POST':
                        payload=self.read_payload()
                        if path=='/api/v0/rhythm/runs':return self.json(201,rhythm.launch(payload))
                        if len(parts)==6 and parts[3]=='runs' and parts[5]=='trials':return self.json(200,rhythm.submit(parts[4],payload))
                    return self.json(404,{'error':'训练接口不存在'})
                if path.startswith('/modules/rhythm/'):
                    if self.command not in {'GET','HEAD'}:return self.json(405,{'error':'此路径只读'})
                    base = paths.RHYTHM_DIR
                    relative=path[len('/modules/rhythm/'): ] or 'index.html'
                    file=(base/relative).resolve()
                    if not file.is_relative_to(base.resolve()) or not file.is_file() or file.suffix not in {'.html','.js','.css','.png','.jpg','.mp4','.m4a'}:
                        return self.json(404,{'error':'训练资源不存在'})
                    mime=content_type(file)
                    if file.suffix == '.html':
                        styles = b'<link rel="stylesheet" href="/assets/theme.css"><link rel="stylesheet" href="/assets/rhythm-theme.css">'
                        return self.send_bytes(200, file.read_bytes().replace(b'</head>', styles + b'</head>', 1), mime)
                    # Browser video seeking uses a single byte range.
                    span=self.headers.get('Range')
                    if span:
                        import re
                        match=re.fullmatch(r'bytes=(\d+)-(\d*)',span)
                        size=file.stat().st_size
                        if not match:return self.json(416,{'error':'不支持该资源范围'})
                        start=int(match[1]);end=min(int(match[2]) if match[2] else size-1,size-1)
                        if start>end:return self.json(416,{'error':'资源范围无效'})
                        self.send_response(206);self.send_header('Content-Type',mime);self.send_header('Accept-Ranges','bytes');self.send_header('Content-Range',f'bytes {start}-{end}/{size}');self.send_header('Content-Length',str(end-start+1));self.end_headers()
                        if self.command!='HEAD':
                            with file.open('rb') as stream:
                                stream.seek(start);self.wfile.write(stream.read(end-start+1))
                        return
                    return self.send_bytes(200,file.read_bytes(),mime)
                if path.startswith('/api/v0/'):
                    if path == '/api/v0/loop' or path.startswith('/api/v0/loop/'):
                        data.valid_day(day)
                        parts=path.strip('/').split('/')
                        if self.command in {'GET','HEAD'}:
                            if path=='/api/v0/loop': return self.json(200,loop.state(day))
                            if len(parts)==5 and parts[3]=='activities':
                                result=loop.activity(parts[4])
                                if result['created_at'][:10]>day: return self.json(404,{'error':'此日期还没有该活动'})
                                return self.json(200,result)
                            return self.json(404,{'error':'未找到该闭环记录'})
                        if self.command!='POST': return self.json(405,{'error':'不支持此操作'})
                        payload=self.read_payload()
                        if path=='/api/v0/loop/plans': return self.json(202,loop.generate(day,payload))
                        if len(parts)==6:
                            _,_,_,kind,record_id,action=parts
                            if kind=='plans':
                                record=loop.plan(record_id)
                                if record['plan_date']!=day: raise WorkflowError('计划日期不匹配',409)
                                if action=='edit': return self.json(200,loop.edit(record_id,payload))
                                if action=='approve': return self.json(200,loop.approve(record_id,payload))
                                if action=='launch': return self.json(200,loop.launch(record_id,payload))
                            if kind=='activities':
                                record=loop.activity(record_id)
                                if record['created_at'][:10]>day: raise WorkflowError('此日期还没有该活动',404)
                                if action=='responses': return self.json(200,loop.responses(record_id,payload))
                                if action=='confirm': return self.json(200,loop.confirm_activity(record_id,payload))
                                if action=='sync': return self.json(200,loop.sync(record_id))
                        return self.json(404,{'error':'不支持此操作'})
                    if path == '/api/v0/residents' or path.startswith('/api/v0/resident/'):
                        return self.resident_route(path, day, query)
                    if path.startswith('/api/v0/nursing') or path == '/api/v0/memory' or path.startswith('/api/v0/memory/'):
                        return self.nursing_route(path, day, query)
                    if self.command not in {'GET', 'HEAD'}:
                        return self.json(405, {'error': '此接口仅供历史浏览'})
                    if path == '/api/v0/health': return self.json(200, {'ok': True, 'phase': 4, 'nursing_memory_connected': True, 'cross_module_loop_connected': module_status()['cross_module_loop_connected']})
                    if path == '/api/v0/overview':
                        overview = data.overview(day)
                        overview['resident'] = nursing.apply_profile_overrides(overview['resident'])
                        overview['recent_daily'] = nursing.merge_recent_activity_minutes(overview['recent_daily'], day)
                        notes = nursing.list(day)
                        overview.update(interactive_record_count=len(notes['items']), interactive_pending_count=sum(r['stage'] != 'confirmed' for r in notes['items']), latest_day=notes['latest_day'])
                        return self.json(200, overview)
                    if path == '/api/v0/records': return self.json(200, {'items': data.records(day)})
                    if path == '/api/v0/activities': return self.json(200, data.activities(day))
                    if path == '/api/v0/modules': return self.json(200, module_status())
                    if path == f'/api/v0/residents/{RESIDENT_ID}/timeline':
                        data.valid_day(day)
                        shared = [{**e, 'origin': 'shared_mock'} for e in data.events if e['occurred_at'][:10] <= day]
                        actual = [{'event_id': e['memory_id'], 'event_type': 'reviewed_nursing', 'occurred_at': e['occurred_at'], 'origin': 'interactive_synthetic', 'payload': {'note': e['predicate'] + '：' + e['value']}, 'source_observation_id': e['source_observation_ids'][0]} for e in nursing.memory(day)['events']]
                        return self.json(200, {'items': sorted(shared + actual, key=lambda e: e['occurred_at'])[-24:]})
                    return self.json(404, {'error': '未找到对应记录'})
                if path in {'/modules/health-plan', '/modules/health-plan/'}:
                    return self.proxy('health_plan', '/index.html' + ('?' + url.query if url.query else ''), theme=True)
                if path in {'/modules/health-plan/app.js', '/modules/health-plan/styles.css', '/modules/health-plan/care-policy.js'}:
                    return self.proxy('health_plan', '/' + path.rsplit('/', 1)[-1])
                if path in {'/modules/garden', '/modules/garden/'}:
                    return self.proxy('plantcog', '/', theme=True)
                if path.startswith('/api/v1/garden/') or path.startswith(('/js/', '/css/', '/img/', '/uploads/', '/seed-media/')):
                    return self.proxy('plantcog', self.path)
                if path in {'/api/health', '/api/date', '/api/day', '/api/state', '/api/generate-plan'}:
                    return self.proxy('health_plan', self.path)
                if self.command not in {'GET', 'HEAD'}:
                    return self.json(405, {'error': '不支持此操作'})
                if path in {'/workbench/health-plan', '/workbench/garden'}:
                    return self.send_bytes(200, (PUBLIC / 'workbench.html').read_bytes(), 'text/html; charset=utf-8')
                relative = 'index.html' if path == '/' else path.lstrip('/')
                file = (PUBLIC / relative).resolve()
                if not file.is_relative_to(PUBLIC.resolve()) or not file.is_file():
                    return self.json(404, {'error': '页面不存在'})
                self.send_bytes(200, file.read_bytes(), content_type(file))
            except WorkflowError as error:
                self.json(error.status, {'error': str(error)})
            except ValueError as error:
                self.json(400, {'error': str(error)})
            except (OSError, sqlite3.Error):
                self.json(500, {'error': '数据读取失败，请重新准备联调环境'})
            except Exception:
                # 兜底：未预期异常也要给前端返回可读错误，避免连接被直接断开后只显示“Failed to fetch”。
                traceback.print_exc()
                self.json(500, {'error': '服务处理出错，请稍后重试；若仍失败请联系管理员查看服务日志'})

    server = ThreadingHTTPServer((host, port), Handler)
    server.nursing = nursing
    server.care_loop = loop
    server.capture = capture
    server.agent = agent
    close = server.server_close
    def server_close():
        close()
        nursing.close()
    server.server_close = server_close
    return server


if __name__ == '__main__':
    create_server().serve_forever()
