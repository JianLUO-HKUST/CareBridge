"""Multi-source staging, immutable evidence, recovery and existing memory boundary."""
import copy
import hashlib
import json
import tempfile
import threading
import time
import unittest
import uuid
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

import manage
from nursing import NursingService,RESIDENT_ID,WorkflowError,now,latest_day
from capture import CaptureService
from portal_server import create_server


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='capture-test-',dir=manage.RUNTIME_ROOT)
        manage.prepare(Path(self.temp.name));self.nursing=NursingService(Path(self.temp.name)/'carememory.sqlite')
        self.service=CaptureService(self.nursing,recognizer=lambda row,path:{'kind':row['kind'],'engine':'explicit-test-fixture','text':'午餐进食比例80%，饮水200毫升。','lines':[]})
        self.bundle=self.service.create({'resident_id':RESIDENT_ID,'request_key':str(uuid.uuid4())})
        self.draft={'caregiver_label':'多源隔离测试护工','observed_at':now(),'note':'【隔离测试】下午观察薄荷。','quick':{'water_ml':'200'},'sources':{},'reviewed':False}

    def tearDown(self):
        self.nursing.close();self.temp.cleanup()

    def media(self):
        return self.service.upload(self.bundle['capture_id'],str(uuid.uuid4()),'测试图片.png','image/png',b'\x89PNG\r\n\x1a\nexplicit-fixture')

    def recognized(self):
        m=self.media();self.service.recognize(self.bundle['capture_id'],m['media_id'],{'revision':m['revision']})
        for _ in range(100):
            bundle=self.service.get(self.bundle['capture_id']);m=bundle['media'][0]
            if m['stage']!='recognizing':break
            time.sleep(.01)
        self.assertEqual(m['stage'],'ready')
        self.draft['sources'][m['media_id']]={'text':'午餐吃了80%，饮水200毫升。','exclude':False};self.draft['reviewed']=True
        return m

    def test_duplicate_bytes_and_key_conflict_and_file_boundary(self):
        m=self.media()
        duplicate=self.service.upload(self.bundle['capture_id'],str(uuid.uuid4()),'同一图.png','image/png',b'\x89PNG\r\n\x1a\nexplicit-fixture')
        self.assertEqual(m['media_id'],duplicate['media_id']);self.assertTrue(duplicate['duplicate'])
        self.assertEqual(len(self.service.get(self.bundle['capture_id'])['media']),1)
        with self.assertRaises(WorkflowError):self.service.upload(self.bundle['capture_id'],str(uuid.uuid4()),'bad.jpg','image/jpeg',b'<script>bad</script>')
        with self.assertRaises(WorkflowError):self.service.upload(self.bundle['capture_id'],str(uuid.uuid4()),'bad.wav','audio/wav',b'\xff')
        with self.assertRaises(WorkflowError):self.service.file('../../outside')

    def test_raw_recognition_correction_confirm_and_provenance(self):
        m=self.recognized()
        saved=self.service.save(self.bundle['capture_id'],{'revision':self.bundle['revision'],'draft':self.draft})
        row=self.service.commit(self.bundle['capture_id'],{'revision':saved['revision'],'draft':self.draft,'generate_draft':False})
        self.assertEqual(self.nursing.memory(latest_day())['event_count'],0)
        self.assertIn('午餐吃了80%',row['note'])
        self.assertEqual(row['capture']['media'][0]['result']['text'],'午餐进食比例80%，饮水200毫升。')
        with self.nursing.store() as store:
            version=store.execute('SELECT result_json FROM v0_media_versions WHERE media_id=? AND revision=?',(m['media_id'],m['revision'])).fetchone()
        self.assertIsNotNone(version)
        row=self.nursing.save_draft(row['observation_id'],row['revision'],[{'category':'health','predicate':'本次进食','value':'午餐吃了80%','source_excerpt':'午餐吃了80%'}])
        self.nursing.confirm(row['observation_id'],row['revision'])
        event=self.nursing.memory(latest_day())['events'][0]
        self.assertEqual(event['sources'][0]['capture_id'],self.bundle['capture_id'])
        final=self.service.enrich(self.nursing.get(row['observation_id']))
        source=next(s for s in final['capture']['sources'] if s['source_id']==m['media_id'])
        self.assertEqual(final['note'][source['note_start']:source['note_end']],source['text'])
        with self.assertRaises(WorkflowError):self.service.recognize(self.bundle['capture_id'],m['media_id'],{'revision':m['revision']})

    def test_human_check_version_and_quick_units(self):
        self.recognized();payload={'revision':1,'draft':self.draft,'generate_draft':False}
        payload['draft']['reviewed']=False
        with self.assertRaises(WorkflowError):self.service.commit(self.bundle['capture_id'],payload)
        payload['draft']['reviewed']=True
        payload['draft']['quick']['meal_pct']='180';payload['draft']['quick']['meal']='午餐'
        with self.assertRaises(WorkflowError):self.service.commit(self.bundle['capture_id'],payload)
        payload['draft']['quick']['meal_pct']='80'
        saved=self.service.save(self.bundle['capture_id'],payload)
        with self.assertRaises(WorkflowError):self.service.commit(self.bundle['capture_id'],payload)
        payload['revision']=saved['revision'];self.service.commit(self.bundle['capture_id'],payload)

    def test_unknown_delivery_retries_one_intake_and_freezes_original_submission(self):
        payload={'revision':1,'draft':self.draft,'generate_draft':False}
        original=self.nursing.create
        def delivered_then_lost(data):original(data);raise OSError('explicit lost receipt fixture')
        with patch.object(self.nursing,'create',side_effect=delivered_then_lost):
            with self.assertRaises(OSError):self.service.commit(self.bundle['capture_id'],payload)
        self.assertEqual(self.service.get(self.bundle['capture_id'])['stage'],'committing')
        changed=copy.deepcopy(payload);changed['draft']['note']='不能覆盖原提交'
        with self.assertRaises(WorkflowError):self.service.commit(self.bundle['capture_id'],changed)
        row=self.service.commit(self.bundle['capture_id'],payload)
        repeated=self.service.commit(self.bundle['capture_id'],payload)
        self.assertEqual(row['observation_id'],repeated['observation_id'])
        with self.nursing.store() as store:self.assertEqual(store.execute('SELECT COUNT(*) FROM v0_nursing').fetchone()[0],1)
        self.nursing.close();self.nursing=NursingService(Path(self.temp.name)/'carememory.sqlite');self.service=CaptureService(self.nursing)
        self.assertEqual(self.service.get(self.bundle['capture_id'])['observation_id'],row['observation_id'])

    def test_failed_recognition_retains_original_for_manual_transcription(self):
        m=self.media();self.service.recognizer=lambda row,path:(_ for _ in ()).throw(RuntimeError('no_text'))
        self.service.recognize(self.bundle['capture_id'],m['media_id'],{'revision':1})
        for _ in range(100):
            state=self.service.get(self.bundle['capture_id'])
            if state['media'][0]['stage']!='recognizing':break
            time.sleep(.01)
        self.assertEqual(state['media'][0]['error_code'],'no_text')
        path,mime=self.service.file(m['media_id']);self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),m['sha256'])
        self.draft['sources'][m['media_id']]={'text':'护工人工补充：午餐约八成。','exclude':False};self.draft['reviewed']=True
        row=self.service.commit(self.bundle['capture_id'],{'revision':1,'draft':self.draft,'generate_draft':False})
        self.assertIn('护工人工补充',row['note']);self.assertEqual(self.nursing.memory(latest_day())['event_count'],0)

    def test_http_binary_upload_same_origin_range_and_confirmation_boundary(self):
        server=create_server(0,health_port=0,garden_port=0,nursing_service=self.nursing)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        base=f'http://127.0.0.1:{server.server_port}'
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        path='/api/v0/captures/'+self.bundle['capture_id']+'/files'
        data=b'\x89PNG\r\n\x1a\nexplicit-http-fixture'
        headers={'Content-Type':'image/png','X-Upload-Key':str(uuid.uuid4()),'X-File-Name':'../../fixture.png'}
        try:
            bad=urllib.request.Request(base+path,data=data,headers={**headers,'Origin':'https://unrelated.invalid'})
            with self.assertRaises(urllib.error.HTTPError) as error:opener.open(bad)
            self.assertEqual(error.exception.code,403)
            with opener.open(urllib.request.Request(base+path,data=data,headers=headers)) as response:media=json.load(response)
            with opener.open(urllib.request.Request(base+media['url'],headers={'Range':'bytes=0-7'})) as response:
                self.assertEqual(response.status,206);self.assertEqual(response.read(),data[:8]);self.assertEqual(response.headers['Content-Type'],'image/png')
            changed=urllib.request.Request(base+path,data=data+b'changed',headers=headers)
            with self.assertRaises(urllib.error.HTTPError) as error:opener.open(changed)
            self.assertEqual(error.exception.code,409)
            self.draft['sources'][media['media_id']]={'text':'人工核对图片：饮水200毫升。','exclude':False};self.draft['reviewed']=True
            req=urllib.request.Request(base+'/api/v0/captures/'+self.bundle['capture_id']+'/commit',data=json.dumps({'revision':1,'draft':self.draft,'generate_draft':False}).encode(),headers={'Content-Type':'application/json'})
            with opener.open(req) as response:row=json.load(response)
            self.assertEqual(row['stage'],'saved');self.assertEqual(row['capture']['media'][0]['filename'],'fixture.png')
            with opener.open(base+'/api/v0/memory?as_of='+latest_day()) as response:self.assertEqual(json.load(response)['event_count'],0)
        finally:server.shutdown();worker.join();server.server_close()

    def test_original_changed_after_recognition_cannot_be_submitted_as_evidence(self):
        m=self.recognized();path,mime=self.service.file(m['media_id']);path.write_bytes(b'changed explicit fixture')
        with self.assertRaises(WorkflowError):self.service.file(m['media_id'])
        with self.assertRaises(WorkflowError):self.service.commit(self.bundle['capture_id'],{'revision':1,'draft':self.draft,'generate_draft':False})
        self.assertEqual(self.service.get(self.bundle['capture_id'])['stage'],'open')
        self.assertEqual(self.nursing.memory(latest_day())['event_count'],0)

    def test_failed_retry_retains_previous_recognition_version_and_manual_text(self):
        m=self.recognized()
        self.service.recognizer=lambda row,path:(_ for _ in ()).throw(RuntimeError('no_text'))
        self.service.recognize(self.bundle['capture_id'],m['media_id'],{'revision':m['revision']})
        for _ in range(100):
            current=self.service.get(self.bundle['capture_id'])['media'][0]
            if current['stage']!='recognizing':break
            time.sleep(.01)
        self.assertIsNone(current['result']);self.assertEqual(len(current['versions']),2)
        self.assertEqual(current['versions'][0]['result']['text'],'午餐进食比例80%，饮水200毫升。')
        row=self.service.commit(self.bundle['capture_id'],{'revision':1,'draft':self.draft,'generate_draft':False})
        source=next(s for s in row['capture']['sources'] if s['source_id']==m['media_id'])
        self.assertIsNone(source['recognition_version']);self.assertIn('午餐吃了80%',row['note'])


if __name__=='__main__':unittest.main()
