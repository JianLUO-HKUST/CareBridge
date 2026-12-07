"""Training capture and confirmation with isolated synthetic results, no camera fake."""
import copy
import json
import tempfile
import subprocess
import shutil
import threading
import urllib.request
import unittest
import uuid
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import patch

import manage
import paths
from nursing import NursingService, WorkflowError, SHANGHAI, latest_day
from rhythm import RhythmService
from care_loop import CareLoop
from portal_server import PortalData, create_server


class RhythmTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='rhythm-test-',dir=manage.RUNTIME_ROOT)
        manage.prepare(Path(self.temp.name))
        self.nursing=NursingService(Path(self.temp.name)/'carememory.sqlite')
        self.service=RhythmService(self.nursing)
        self.run=self.service.launch({'actor':'隔离测试护工','request_key':str(uuid.uuid4())})
        start=datetime.now(SHANGHAI)-timedelta(seconds=10)
        # Independent fixture window, explicitly tied to this isolated run.
        with self.nursing.store() as store:
            store.execute('UPDATE v0_rhythm_runs SET created_at=? WHERE run_id=?',((start-timedelta(seconds=1)).isoformat(),self.run['run_id']));store.commit()
        self.trial={'trial_id':'isolated-test-'+str(uuid.uuid4()),'participant_id':'CB-1001','carebridge_session_id':self.run['run_id'],'phase_code':'sync','started_at':start.isoformat(),'ended_at':datetime.now(SHANGHAI).isoformat(),'duration_ms':8000,'end_reason':'stopped','left_hits':3,'left_total':4,'right_hits':2,'right_total':4,'left_accuracy':75,'right_accuracy':50,'overall_accuracy':63,'async_accuracy':None,'avg_timing_bias_ms':123}

    def tearDown(self):
        self.nursing.close();self.temp.cleanup()

    def test_draft_then_confirmation_restart_and_plan_projection(self):
        result=self.service.submit(self.run['run_id'],self.trial)
        self.assertEqual(result['stage'],'draft_ready')
        self.assertEqual(self.nursing.memory(latest_day())['event_count'],0)
        self.assertEqual(self.service.submit(self.run['run_id'],self.trial),result)
        self.assertEqual(len(self.service.list(latest_day())['items']),1)
        loop=CareLoop(self.nursing,PortalData().master,0,0)
        self.assertEqual(loop.memory_projection(latest_day())[0]['training_results'],[])
        row=self.nursing.get(result['observation_id'])
        self.nursing.confirm(row['observation_id'],row['revision'])
        event=self.nursing.memory(latest_day())['events'][0]
        self.assertEqual(event['sources'][0]['source_ref'],'rhythm:trial:'+self.trial['trial_id'])
        self.assertEqual(loop.memory_projection(latest_day())[0]['training_results'][0]['trial_id'],self.trial['trial_id'])
        self.assertEqual(self.service.submit(self.run['run_id'],self.trial)['stage'],'confirmed')
        self.assertEqual(self.nursing.memory(latest_day())['event_count'],1)
        self.nursing.close();self.nursing=NursingService(Path(self.temp.name)/'carememory.sqlite');self.service=RhythmService(self.nursing)
        self.assertEqual(self.service.list(latest_day())['items'][0]['stage'],'confirmed')

    def test_plan_projection_tolerates_backfilled_trials_without_phase_fields(self):
        result=self.service.submit(self.run['run_id'],self.trial)
        row=self.nursing.get(result['observation_id'])
        self.nursing.confirm(row['observation_id'],row['revision'])
        slim={'trial_id':self.trial['trial_id'],'duration_ms':8000,'included_in_daily_activity_minutes':True,'overall_accuracy':63}
        with self.nursing.store() as store:
            store.execute('UPDATE v0_rhythm_trials SET raw_json=? WHERE trial_id=?',(json.dumps(slim),self.trial['trial_id']));store.commit()
            occurred=store.execute('SELECT occurred_at FROM v0_rhythm_trials WHERE trial_id=?',(self.trial['trial_id'],)).fetchone()[0]
        loop=CareLoop(self.nursing,PortalData().master,0,0)
        training=loop.memory_projection(latest_day())[0]['training_results']
        self.assertEqual(training[0]['trial_id'],self.trial['trial_id'])
        self.assertIsNone(training[0]['phase_code'])
        self.assertEqual(training[0]['started_at'],occurred)

    def test_identity_scores_conflicts_and_date_validation(self):
        for change in [{'participant_id':'OTHER'},{'left_hits':8},{'left_accuracy':.75},{'duration_ms':999999},{'overall_accuracy':62},{'started_at':'2026-01-01T00:00:00Z'},{'carebridge_session_id':'other'}]:
            bad={**self.trial,**change}
            with self.assertRaises(WorkflowError):self.service.submit(self.run['run_id'],bad)
        self.assertEqual(self.service.list(latest_day())['items'],[])
        self.service.submit(self.run['run_id'],self.trial)
        with self.assertRaises(WorkflowError) as error:self.service.submit(self.run['run_id'],{**self.trial,'avg_timing_bias_ms':124})
        self.assertEqual(error.exception.status,409)

    def test_native_recorder_bridge_and_csv_with_explicit_fixture(self):
        root = paths.RHYTHM_DIR
        code='''
class Storage {constructor(){this.values=new Map()}getItem(k){return this.values.get(k)??null}setItem(k,v){this.values.set(k,String(v))}removeItem(k){this.values.delete(k)}}
globalThis.localStorage=new Storage();globalThis.sessionStorage=new Storage();
globalThis.CustomEvent=class {constructor(type,options){this.type=type;this.detail=options.detail}};
let captured=[];globalThis.window={dispatchEvent:e=>captured.push(e)};
sessionStorage.setItem('carebridgeRhythmRun',RUN);sessionStorage.setItem('carebridgeRhythmReady',RUN);sessionStorage.setItem('carebridgeRhythmParticipantId','CB-1001');
localStorage.setItem('handHealExperimentParticipants','preserve-original');
const m=await import(MODULE);
const p=m.upsertParticipant({participantId:'CB-1001',name:'隔离测试合成画像'});m.setActiveParticipantId(p.id);
const trial=m.recordTrial({phaseKey:'sync',startedAt:Date.now()-1000,durationMs:800,endReason:'stopped',result:{leftSuccessCount:3,rightSuccessCount:2,leftTotalRounds:4,rightTotalRounds:4,leftAccuracy:75,rightAccuracy:50,overallAccuracy:63}});
process.stdout.write(JSON.stringify({trial,event:captured[0].type,eventCount:captured.length,csv:m.trialsToCsv().includes('总准确率'),preserved:localStorage.getItem('handHealExperimentParticipants')}));
'''.replace('RUN',json.dumps(self.run['run_id'])).replace('MODULE',json.dumps((root/'js/experiment.js').as_uri()))
        out=json.loads(subprocess.check_output(['node','--input-type=module','-'],input=code,text=True,encoding='utf-8'))
        self.assertEqual(out['event'],'carebridge:rhythm-trial');self.assertEqual(out['eventCount'],1);self.assertTrue(out['csv']);self.assertEqual(out['preserved'],'preserve-original')
        server=create_server(0,health_port=0,garden_port=0,nursing_service=self.nursing)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def request(path,payload=None):
            req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,data=json.dumps(payload).encode() if payload is not None else None,headers={'Content-Type':'application/json'})
            with opener.open(req) as response:return json.load(response)
        try:
            result=request('/api/v0/rhythm/runs/'+self.run['run_id']+'/trials',out['trial'])
            self.assertEqual(result['stage'],'draft_ready')
            listed=request('/api/v0/rhythm?as_of='+latest_day())
            self.assertEqual(len(listed['items']),1)
            row=self.nursing.get(result['observation_id'])
            request('/api/v0/nursing/intakes/'+row['observation_id']+'/confirm?as_of='+latest_day(),{'revision':row['revision']})
            self.assertEqual(request('/api/v0/memory?as_of='+latest_day())['event_count'],1)
        finally:
            server.shutdown();worker.join();server.server_close()


if __name__=='__main__':unittest.main()
