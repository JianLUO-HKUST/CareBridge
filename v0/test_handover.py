import unittest
from unittest.mock import Mock
import test_nursing
from handover import HandoverService
from nursing import WorkflowError
from capture import CaptureService
import uuid

class HandoverTests(unittest.TestCase):
    setUp = test_nursing.NursingTests.setUp
    tearDown = test_nursing.NursingTests.tearDown
    payload = test_nursing.NursingTests.payload
    draft = test_nursing.NursingTests.draft
    def board_service(self):
        loop=Mock()
        loop.rpc.return_value={'tasks':[{'id':'a','residentId':1001,'status':'pending','title':'饮水提醒'},{'id':'b','residentId':1001,'status':'completed','title':'完成项'},{'id':'c','residentId':1002,'status':'pending','title':'其他老人'}]}
        return HandoverService(self.service,loop),loop

    def test_board_and_receipt_does_not_complete_task(self):
        row=self.service.create(self.payload())
        service,loop=self.board_service()
        board=service.board('2026-08-28')
        self.assertEqual({i['kind'] for i in board['items']},{'review','task'})
        key='intake:'+row['observation_id']
        result=service.receive('2026-08-28',{'key':key,'actor':'接班护工'})
        service.receive('2026-08-28',{'key':key,'actor':'重复点击'})
        self.assertEqual(next(i for i in result['items'] if i['key']==key)['receipt']['actor'],'接班护工')
        self.assertEqual(self.service.get(row['observation_id'])['stage'],'saved')
        self.assertTrue(all(len(c.args)==2 for c in loop.rpc.call_args_list))
        self.assertFalse(service.board('2026-08-27')['items'][0]['receipt'])
        with self.assertRaises(WorkflowError):service.receive('2026-08-28',{'key':'missing','actor':'护工'})

    def test_confirmed_and_outage(self):
        row=self.draft(self.service.create(self.payload()))
        self.service.confirm(row['observation_id'],row['revision'])
        service,loop=self.board_service()
        loop.rpc.side_effect=WorkflowError('离线',503)
        board=service.board('2026-08-28')
        self.assertTrue(board['error'])
        self.assertEqual(board['items'][0]['kind'],'observation')
        self.assertEqual(board['items'][0]['text'],'观察薄荷')
        self.assertFalse(service.board('2026-08-27')['items'])

    def test_carryover_and_nonempty_capture(self):
        row=self.service.create(self.payload())
        captures=CaptureService(self.service)
        empty=captures.create({'request_key':str(uuid.uuid4()),'resident_id':self.payload()['resident_id']})
        full=captures.create({'request_key':str(uuid.uuid4()),'resident_id':self.payload()['resident_id']})
        captures.save(full['capture_id'],{'revision':full['revision'],'draft':{'note':'待核对饮水记录','observed_at':'2026-08-28T10:00:00+08:00'}})
        service,loop=self.board_service()
        key='intake:'+row['observation_id']
        service.receive('2026-08-28',{'key':key,'actor':'早班'})
        board=service.board('2026-08-29')
        intake=next(i for i in board['items'] if i['key']==key)
        self.assertIsNone(intake['receipt'])
        self.assertEqual(intake['source_day'],'2026-08-28')
        keys={i['key'] for i in board['items']}
        self.assertIn('capture:'+full['capture_id'],keys)
        self.assertNotIn('capture:'+empty['capture_id'],keys)
        self.assertFalse(any(i['kind']=='capture' for i in service.board('2026-08-27')['items']))
        draft=self.draft(self.service.get(row['observation_id']))
        self.service.confirm(row['observation_id'],draft['revision'])
        self.assertFalse(any(i['key']==key for i in service.board('2026-08-29')['items']))

    def test_old_plan_uses_latest_native_status_and_survives_partial_outage(self):
        service,loop=self.board_service()
        with self.service.store() as store:
            store.execute('CREATE TABLE v0_loop_plans(resident_id TEXT,stage TEXT,plan_date TEXT)')
            store.execute('INSERT INTO v0_loop_plans VALUES(?,?,?)',(self.payload()['resident_id'],'approved','2026-08-28'))
            store.commit()
        def ledger(module,path):
            if path.endswith('2026-08-29'):raise WorkflowError('断连',503)
            return {'tasks':[{'id':'old','residentId':1001,'title':'遗留任务','status':'pending'}]}
        loop.rpc.side_effect=ledger
        board=service.board('2026-08-29')
        self.assertTrue(board['error'])
        self.assertEqual(board['items'][0]['source_day'],'2026-08-28')
        self.assertIn('live=1',board['items'][0]['href'])
        loop.rpc.side_effect=None
        loop.rpc.return_value={'tasks':[{'id':'old','residentId':1001,'title':'遗留任务','status':'completed'}]}
        self.assertFalse(service.board('2026-08-29')['items'])

if __name__=='__main__':unittest.main()
