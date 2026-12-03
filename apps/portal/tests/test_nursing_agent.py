"""Tests for the unified multi-turn Query + Record Nursing Agent."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import manage
from capture import CaptureService
from nursing import NursingService, RESIDENT_ID, WorkflowError
from nursing_agent import (
    INTENT_ROUTER_SYSTEM_PROMPT,
    QUERY_AGENT_SYSTEM_PROMPT,
    RECORD_AGENT_SYSTEM_PROMPT,
    NursingAgentService,
)
from portal_server import create_server


class NursingAgentTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {'DEEPSEEK_API_KEY': ''})
        self.env_patch.start()
        self.temp = tempfile.TemporaryDirectory(prefix='nursing-agent-test-', dir=manage.RUNTIME_ROOT)
        self.path = Path(self.temp.name)
        manage.prepare(self.path)
        self.nursing = NursingService(self.path / 'carememory.sqlite')
        self.capture = CaptureService(self.nursing)
        self.agent = NursingAgentService(self.nursing, self.capture)

    def tearDown(self):
        self.nursing.close()
        self.temp.cleanup()
        self.env_patch.stop()

    def count(self, table: str) -> int:
        with closing(sqlite3.connect(self.nursing.db)) as conn:
            return conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def test_intent_routing_and_distinct_system_prompts(self):
        system_prompts_seen: list[str] = []

        class MockAgentClient:
            def complete_json(self, messages, *, max_tokens=None, model=None, thinking=False):
                sys_text = messages[0]['content']
                system_prompts_seen.append(sys_text)
                user_payload = json.loads(messages[-1]['content'])
                if INTENT_ROUTER_SYSTEM_PROMPT[:30] in sys_text:
                    txt = user_payload.get('user_input', '')
                    if '变化' in txt or '？' in txt:
                        return {'intent': 'query', 'finalize_intent': False, 'preserve_draft': False, 'reason': '查询近况'}
                    return {'intent': 'record', 'finalize_intent': False, 'preserve_draft': False, 'reason': '照护记录'}
                if QUERY_AGENT_SYSTEM_PROMPT[:30] in sys_text:
                    ev = user_payload['evidence'][0]
                    return {
                        'answer_text': f"近期交班记录显示王奶奶状态正在回升。[C1]",
                        'conclusion': '近期交班记录显示王奶奶活动与交流正在回升。',
                        'claims': [{
                            'claim_id': 'C1',
                            'text': '近期交班记录显示王奶奶状态正在回升',
                            'claim_type': 'observed_change',
                            'confidence': 'supported',
                            'evidence_ids': [ev['evidence_id']],
                        }],
                        'suggestions': ['继续观察午后出房意愿与三餐摄入比例'],
                    }
                if RECORD_AGENT_SYSTEM_PROMPT[:30] in sys_text:
                    return {
                        'slots': {
                            'resident_name': '王奶奶',
                            'time_expression': '午饭',
                            'normalized_time': '12:10',
                            'day_offset': 0,
                            'core_observation': '午饭吃得偏少',
                        },
                        'context_richness': 'thin',
                        'reply_text': '记下了王奶奶今天午饭吃得偏少。她平时每餐吃八成左右，请问今天大概吃了几成、饭后精神状态怎么样？',
                        'quick_replies': ['大概吃了六成，精神平稳'],
                    }
                raise AssertionError('unexpected system prompt')

        custom_agent = NursingAgentService(self.nursing, self.capture, agent_client=MockAgentClient())
        sess = custom_agent.create_session(as_of='2026-08-28', caregiver_label='李护工')

        # 1. Query turn -> Router + QUERY_AGENT_SYSTEM_PROMPT
        after_q = custom_agent.send_message(sess['session_id'], {'text': '王奶奶最近有什么变化？'}, as_of='2026-08-28')
        last_q = after_q['messages'][-1]
        self.assertEqual(last_q['intent'], 'query')
        self.assertEqual(last_q['meta']['system_prompt_key'], 'QUERY_AGENT_SYSTEM_PROMPT')
        self.assertEqual(last_q['meta']['card_type'], 'query_answer')
        self.assertEqual(len(last_q['meta']['query_answer']['claims']), 1)
        self.assertTrue(any(QUERY_AGENT_SYSTEM_PROMPT[:30] in s for s in system_prompts_seen))

        # 2. Record turn -> Router + RECORD_AGENT_SYSTEM_PROMPT (with <resident_baseline>)
        system_prompts_seen.clear()
        after_r = custom_agent.send_message(sess['session_id'], {'text': '王奶奶今天午饭吃得偏少'}, as_of='2026-08-28')
        last_r = after_r['messages'][-1]
        self.assertEqual(last_r['intent'], 'record')
        self.assertEqual(last_r['meta']['system_prompt_key'], 'RECORD_AGENT_SYSTEM_PROMPT')
        self.assertEqual(last_r['meta']['card_type'], 'record_clarification')
        self.assertTrue(last_r['meta']['can_finalize_now'])
        self.assertTrue(any(RECORD_AGENT_SYSTEM_PROMPT[:30] in s and '<resident_baseline>' in s for s in system_prompts_seen))

    def test_record_missing_slots_clarification_before_intake(self):
        sess = self.agent.create_session(as_of='2026-08-28', caregiver_label='张护工')
        sid = sess['session_id']

        # Turn 1: Missing BOTH resident and time -> must ask back, must NOT create intake
        t1 = self.agent.send_message(sid, {'text': '散步15分钟后说有点累'}, as_of='2026-08-28')
        m1 = t1['messages'][-1]
        self.assertEqual(m1['meta']['card_type'], 'record_clarification')
        self.assertIn('resident', m1['meta']['missing_slots'])
        self.assertIn('time', m1['meta']['missing_slots'])
        self.assertFalse(m1['meta']['can_finalize_now'])
        self.assertEqual(self.count('intakes'), 30)

        # Cannot force-finalize when hard slots are still missing
        with self.assertRaises(WorkflowError) as ctx:
            self.agent.finalize_draft(sid, as_of='2026-08-28')
        self.assertEqual(ctx.exception.status, 422)

        # Turn 2: Supply resident only -> time is still missing!
        t2 = self.agent.send_message(sid, {'text': '是王奶奶'}, as_of='2026-08-28')
        m2 = t2['messages'][-1]
        self.assertEqual(m2['meta']['card_type'], 'record_clarification')
        self.assertEqual(m2['meta']['missing_slots'], ['time'])
        self.assertEqual(m2['meta']['slots']['resident_id'], RESIDENT_ID)
        self.assertEqual(self.count('intakes'), 30)

        # Turn 3: Supply time + rich recovery context -> immediately finalizes to handoff card!
        t3 = self.agent.send_message(sid, {'text': '下午3点半，扶她回房喝了温水休息后精神平稳多了'}, as_of='2026-08-28')
        m3 = t3['messages'][-1]
        self.assertEqual(m3['meta']['card_type'], 'handoff_draft')
        self.assertIsNone(t3['working_draft'])
        self.assertEqual(self.count('intakes'), 31)

        obs_id = m3['meta']['observation_id']
        obs = t3['observations'][obs_id]
        self.assertEqual(obs['observed_at'], '2026-08-28T15:30:00+08:00')
        self.assertIn('散步15分钟后说有点累', obs['note'])
        self.assertIn('喝了温水休息后精神平稳多了', obs['note'])

        # Publish the finalized draft -> enters CareMemory events & history
        published = self.nursing.publish(obs_id, obs['revision'])
        self.assertTrue(published['published'])
        self.assertEqual(self.count('events'), 1)

    def test_record_richness_followup_and_direct_finalize(self):
        # Path A: Brief record with complete hard slots -> 1 round of resident-aware richness follow-up -> answered
        s1 = self.agent.create_session(as_of='2026-08-28', caregiver_label='王护工')
        r1 = self.agent.send_message(s1['session_id'], {'text': '王奶奶今天午饭吃得少'}, as_of='2026-08-28')
        asst1 = r1['messages'][-1]
        self.assertEqual(asst1['meta']['card_type'], 'record_clarification')
        self.assertEqual(asst1['meta']['missing_slots'], [])
        self.assertTrue(asst1['meta']['can_finalize_now'])
        self.assertIn('八成', asst1['content'])  # References resident's usual eating baseline!
        self.assertEqual(self.count('intakes'), 30)

        r2 = self.agent.send_message(s1['session_id'], {'text': '大概吃了五成，主食剩了一些'}, as_of='2026-08-28')
        asst2 = r2['messages'][-1]
        self.assertEqual(asst2['meta']['card_type'], 'handoff_draft')
        obs1 = r2['observations'][asst2['meta']['observation_id']]
        self.assertIn('王奶奶今天午饭吃得少', obs1['note'])
        self.assertIn('大概吃了五成', obs1['note'])

        # Path B: Richness follow-up -> caregiver clicks "信息够了，直接生成摘要" (finalize_draft)
        s2 = self.agent.create_session(as_of='2026-08-28', caregiver_label='王护工')
        r3 = self.agent.send_message(s2['session_id'], {'text': '王奶奶上午10点散步有点累'}, as_of='2026-08-28')
        self.assertTrue(r3['messages'][-1]['meta']['can_finalize_now'])
        r4 = self.agent.finalize_draft(s2['session_id'], as_of='2026-08-28')
        self.assertEqual(r4['messages'][-1]['meta']['card_type'], 'handoff_draft')
        self.assertIsNone(r4['working_draft'])

    def test_query_carememory_evidence_clarification_and_date_isolation(self):
        sess = self.agent.create_session(as_of='2026-08-28', caregiver_label='陈护工')
        sid = sess['session_id']

        # 1. Query without specifying resident in a fresh session -> asks who to query
        q1 = self.agent.send_message(sid, {'text': '8月23日状态怎么样？'}, as_of='2026-08-28')
        self.assertEqual(q1['messages'][-1]['meta']['card_type'], 'query_clarification')
        self.assertTrue(q1['messages'][-1]['meta']['awaiting_query_clarification'])

        # 2. Reply with "王奶奶" -> resolves pending question + retrieves 2026-08-23 intake evidence
        q2 = self.agent.send_message(sid, {'text': '王奶奶'}, as_of='2026-08-28')
        last = q2['messages'][-1]
        self.assertEqual(last['meta']['card_type'], 'query_answer')
        qa = last['meta']['query_answer']
        self.assertIn('[C1]', qa['answer_text'])
        excerpts = ' '.join(
            ref['source_excerpt']
            for c in qa['claims']
            for ref in c.get('evidence_refs') or []
        )
        self.assertIn('醒了3次', excerpts)

        # 3. Date isolation: querying on as_of=2026-08-20 must never leak 2026-08-23 evidence
        early_sess = self.agent.create_session(as_of='2026-08-20', caregiver_label='陈护工')
        q_early = self.agent.send_message(early_sess['session_id'], {'text': '王奶奶最近睡眠和活动怎么样？'}, as_of='2026-08-20')
        early_qa = q_early['messages'][-1]['meta']['query_answer']
        for claim in early_qa['claims']:
            for ref in claim.get('evidence_refs') or []:
                when = str(ref.get('occurred_at') or '')[:10]
                if when:
                    self.assertLessEqual(when, '2026-08-20')

        # 4. Querying unknown resident does not wrongly inherit active_resident_id
        q_unknown = self.agent.send_message(sid, {'text': '李爷爷最近有什么变化？'}, as_of='2026-08-28')
        self.assertEqual(q_unknown['messages'][-1]['meta']['card_type'], 'query_clarification')
        self.assertIn('李爷爷', q_unknown['messages'][-1]['content'])

    def test_context_window_compaction_pronoun_and_multisession_http(self):
        # Configure tight window (max_window_messages=4) to verify automatic rolling summary compaction
        compact_agent = NursingAgentService(self.nursing, self.capture, max_window_messages=4, max_window_chars=800)
        server = create_server(0, nursing_service=self.nursing, agent_service=compact_agent)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f'http://127.0.0.1:{server.server_port}'

        def req(method: str, path: str, body: dict | None = None):
            headers = {'Content-Type': 'application/json'} if body is not None else {}
            data = json.dumps(body).encode('utf-8') if body is not None else None
            request = urllib.request.Request(base + path + '?as_of=2026-08-28', data=data, headers=headers, method=method)
            with opener.open(request, timeout=5) as resp:
                return resp.status, json.load(resp)

        try:
            # 1. Initial GET creates default session
            st, listing = req('GET', '/api/v0/nursing/agent/sessions')
            self.assertEqual(st, 200)
            s1_id = listing['active_session']['session_id']

            # 2. Turn 1 (Query about 王奶奶 -> sets active_resident_id = 王奶奶)
            _, s1 = req('POST', f'/api/v0/nursing/agent/sessions/{s1_id}/messages', {'text': '王奶奶平时有什么喜好？', 'caregiver_label': '赵护工'})
            self.assertEqual(s1['active_resident_id'], RESIDENT_ID)
            self.assertIn('查询：', s1['title'])

            # 3. Turn 2 (Record using pronoun "她", WITHOUT repeating "王奶奶", rich details -> inherits 王奶奶!)
            _, s1 = req('POST', f'/api/v0/nursing/agent/sessions/{s1_id}/messages', {
                'text': '刚才上午10点带她去看了薄荷，情绪愉快，喝水约200毫升',
                'caregiver_label': '赵护工',
            })
            self.assertEqual(s1['messages'][-1]['meta']['card_type'], 'handoff_draft')

            # 4. Turn 3 (Start incomplete record -> interleave a side query -> draft preserved!)
            _, s1 = req('POST', f'/api/v0/nursing/agent/sessions/{s1_id}/messages', {'text': '下午散步15分钟', 'caregiver_label': '赵护工'})
            # Note: active_resident_id is already 王奶奶 and "下午" gives time, thin context -> collecting draft
            self.assertEqual(s1['working_draft']['status'], 'collecting')

            _, s1 = req('POST', f'/api/v0/nursing/agent/sessions/{s1_id}/messages', {'text': '她平时每次活动多久？', 'caregiver_label': '赵护工'})
            self.assertEqual(s1['messages'][-1]['intent'], 'query')
            self.assertTrue(s1['messages'][-1]['meta']['draft_preserved'])
            self.assertEqual(s1['working_draft']['status'], 'collecting')

            # Verify rolling summary compaction triggered after > 4 messages (now 8 messages total)
            self.assertGreater(s1['summarized_up_to_seq'], 0)
            self.assertTrue(len(s1['rolling_summary']) > 0)
            self.assertLessEqual(s1['context_window']['window_count'], 4)

            # 5. Create a second independent session -> clean active_resident_id and empty messages
            st_new, s2 = req('POST', '/api/v0/nursing/agent/sessions', {'caregiver_label': '赵护工', 'title': '晚班对话'})
            self.assertEqual(st_new, 201)
            self.assertIsNone(s2['active_resident_id'])
            self.assertEqual(len(s2['messages']), 0)

            _, all_list = req('GET', '/api/v0/nursing/agent/sessions')
            self.assertEqual(len(all_list['sessions']), 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        # 6. Restart NursingService + NursingAgentService and verify SQLite durability
        self.nursing.close()
        self.nursing = NursingService(self.path / 'carememory.sqlite')
        self.capture = CaptureService(self.nursing)
        reloaded_agent = NursingAgentService(self.nursing, self.capture, max_window_messages=4)
        reloaded = reloaded_agent.get_session(s1_id, as_of='2026-08-28')
        self.assertEqual(len(reloaded['messages']), 8)
        self.assertGreater(reloaded['summarized_up_to_seq'], 0)
        self.assertEqual(reloaded['working_draft']['status'], 'collecting')

    def test_multimodal_capture_through_multiturn_clarification(self):
        import time
        import uuid

        recog_capture = CaptureService(
            self.nursing,
            recognizer=lambda row, path: {
                'kind': row['kind'],
                'engine': 'test-fixture',
                'text': '王奶奶吃了约七成主食，喝水200毫升，情绪愉快',
                'lines': [],
            },
        )
        mm_agent = NursingAgentService(self.nursing, recog_capture)
        bundle = recog_capture.create({'resident_id': RESIDENT_ID, 'request_key': str(uuid.uuid4())})
        media = recog_capture.upload(bundle['capture_id'], str(uuid.uuid4()), 'lunch.png', 'image/png', b'\x89PNG\r\n\x1a\nexplicit-fixture')
        recog_capture.recognize(bundle['capture_id'], media['media_id'], {'revision': media['revision']})
        for _ in range(80):
            cur = recog_capture.get(bundle['capture_id'])['media'][0]
            if cur['stage'] != 'recognizing':
                break
            time.sleep(0.01)

        sess = mm_agent.create_session(as_of='2026-08-28', caregiver_label='林护工')
        # Turn 1: Send photo without time -> recognizes resident + rich meal observation, asks for time!
        t1 = mm_agent.send_message(
            sess['session_id'],
            {
                'text': '',
                'capture_id': bundle['capture_id'],
                'media_notes': {media['media_id']: {'text': '王奶奶吃了约七成主食，喝水200毫升，情绪愉快', 'exclude': False}},
            },
            as_of='2026-08-28',
        )
        self.assertEqual(t1['messages'][-1]['meta']['card_type'], 'record_clarification')
        self.assertEqual(t1['messages'][-1]['meta']['missing_slots'], ['time'])

        # Turn 2: Supply time -> commits CaptureService bundle with immutable provenance & pre-built summary!
        t2 = mm_agent.send_message(sess['session_id'], {'text': '今天中午12点20分'}, as_of='2026-08-28')
        last = t2['messages'][-1]
        self.assertEqual(last['meta']['card_type'], 'handoff_draft')
        obs = t2['observations'][last['meta']['observation_id']]
        self.assertEqual(obs['capture']['capture_id'], bundle['capture_id'])
        self.assertIn('basic_info', obs['summary_draft'])
        published = self.nursing.publish(obs['observation_id'], obs['revision'])
        self.assertTrue(published['published'])

    def test_query_fallback_human_readable_summary_and_quick_replies(self):
        sess = self.agent.create_session(as_of='2026-08-28', caregiver_label='林护工')
        res = self.agent.send_message(
            sess['session_id'],
            {'text': '王奶奶最近活动怎么样？'},
            as_of='2026-08-28',
        )
        last = res['messages'][-1]
        self.assertEqual(last['meta']['card_type'], 'query_answer')
        qa = last['meta']['query_answer']
        # No machine bracket prefixes or citation markers in caregiver-facing conclusion
        self.assertFalse(qa['conclusion'].startswith('['))
        self.assertNotIn('[C1]', qa['conclusion'])
        self.assertNotIn('交班记录]', qa['conclusion'])
        # Boilerplate filler suggestion must be filtered out
        self.assertNotIn('请结合后续可观察记录继续核实。', qa['suggestions'])
        # Quick replies should be generated for follow-up conversation
        quicks = last['meta'].get('quick_replies') or []
        self.assertGreaterEqual(len(quicks), 2)
        self.assertTrue(any('王奶奶' in q for q in quicks))


if __name__ == '__main__':
    unittest.main()
