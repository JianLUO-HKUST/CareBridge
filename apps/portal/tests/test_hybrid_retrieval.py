"""Tests for CareMemory hybrid semantic + BM25 retrieval, multi-turn query rewriting, and real-time horizon."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import manage
from capture import CaptureService
from hybrid_retriever import (
    CareBM25Index,
    DenseEmbedder,
    SQLiteEmbeddingCache,
    expand_care_terms,
    rerank_and_select_evidence,
)
from nursing import NursingService, RESIDENT_ID, now
from nursing_agent import NursingAgentService


class HybridRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(os.environ, {'DEEPSEEK_API_KEY': '', 'CAREBRIDGE_EMBEDDING_PROVIDER': 'none'})
        self.env_patch.start()
        self.temp = tempfile.TemporaryDirectory(prefix='hybrid-retrieval-test-', dir=manage.RUNTIME_ROOT)
        self.path = Path(self.temp.name)
        manage.prepare(self.path)
        self.nursing = NursingService(self.path / 'carememory.sqlite')
        self.capture = CaptureService(self.nursing)
        self.agent = NursingAgentService(self.nursing, self.capture, embedder=DenseEmbedder({'provider': 'none'}))

    def tearDown(self):
        self.nursing.close()
        self.temp.cleanup()
        self.env_patch.stop()

    def test_realtime_horizon_without_as_of_sees_new_confirmed_but_blocks_unconfirmed(self):
        # 1. Create an UNCONFIRMED draft for today -> MUST NOT be leaked by query
        draft = self.nursing.create({
            'resident_id': RESIDENT_ID,
            'caregiver_label': '测试护工',
            'observed_at': now(),
            'note': '王奶奶未发布测试词条：草稿紫丁香实验记录。',
            'idempotency_key': str(uuid.uuid4()),
            'generate_draft': False,
        })
        self.assertEqual(draft['stage'], 'saved')

        # 2. Create & PUBLISH a confirmed record with summary for today -> MUST be visible without passing as_of!
        pub_row = self.nursing.create({
            'resident_id': RESIDENT_ID,
            'caregiver_label': '测试护工',
            'observed_at': now(),
            'note': '王奶奶上午喝了热桂花茶220毫升，情绪非常愉快，和老姐妹聊天很久。',
            'idempotency_key': str(uuid.uuid4()),
            'generate_draft': False,
        })
        summary = self.nursing.build_summary_draft(pub_row)
        summary['status_text'] = '上午饮用桂花茶220ml，精神饱满情绪愉快。'
        pub_row = self.nursing.save_summary(pub_row['observation_id'], pub_row['revision'], summary)
        self.nursing.publish(pub_row['observation_id'], pub_row['revision'])

        sess = self.agent.create_session(caregiver_label='李护工')
        # Call send_message WITHOUT as_of (real-time product mode!)
        after = self.agent.send_message(sess['session_id'], {'text': '王奶奶喝了桂花茶吗？'})
        last = after['messages'][-1]
        self.assertEqual(last['meta']['card_type'], 'query_answer')
        excerpts = ' '.join(
            ref['source_excerpt']
            for c in last['meta']['query_answer']['claims']
            for ref in c.get('evidence_refs') or []
        )
        self.assertIn('桂花茶', excerpts)

        # Unconfirmed draft must never appear in query results
        after_secret = self.agent.send_message(sess['session_id'], {'text': '王奶奶有紫丁香实验记录吗？'})
        secret_text = json.dumps(after_secret['messages'][-1]['meta']['query_answer'], ensure_ascii=False)
        self.assertNotIn('紫丁香实验记录', secret_text)

    def test_synonym_expansion_and_bm25_cross_expression_recall(self):
        # Query uses "胃口/食欲" while records use "午餐/进食/主食/八成"
        terms = expand_care_terms('王奶奶最近胃口和食欲怎么样？')
        self.assertIn('进食', terms)
        self.assertIn('午饭', terms)

        docs = {
            'd_meal': '2026-08-26 午餐吃了约五成，主食剩得比较多，喝温水150ml',
            'd_walk': '2026-08-26 下午在走廊散步15分钟，情绪平稳',
            'd_sleep': '2026-08-26 夜间醒了两次，早上精神略困倦',
        }
        bm25 = CareBM25Index().fit(docs)
        scores = bm25.score_all('王奶奶胃口和食欲怎么样', expanded_terms=terms)
        self.assertGreater(scores['d_meal'], scores['d_walk'])
        self.assertGreater(scores['d_meal'], scores['d_sleep'])

    def test_multiturn_elliptical_query_rewriting_and_mid_month_date_range(self):
        sess = self.agent.create_session(caregiver_label='陈护工')
        sid = sess['session_id']

        # Turn 1: Ask about eating/appetite
        t1 = self.agent.send_message(sid, {'text': '王奶奶最近胃口怎么样？'}, as_of='2026-08-28')
        self.assertEqual(t1['messages'][-1]['meta']['card_type'], 'query_answer')

        # Turn 2: Elliptical follow-up "那8月中旬呢？" -> inherits "饮食进食情况" + parses 2026-08-11~2026-08-20
        t2 = self.agent.send_message(sid, {'text': '那8月中旬呢？'}, as_of='2026-08-28')
        diag = t2['messages'][-1]['meta']['retrieval_diagnostics']
        self.assertIn('饮食', diag['standalone_query'])
        self.assertEqual(diag['from_date'], '2026-08-11')
        self.assertEqual(diag['to_date'], '2026-08-20')

    def test_dense_embedder_sqlite_cache_and_openai_compatible_api(self):
        # 1. Verify SQLite cache avoids duplicate encoding across repeated queries
        call_counter = {'docs': 0, 'queries': 0}

        def fake_embed(texts: list[str]) -> list[list[float]]:
            vecs = []
            for t in texts:
                if '食欲' in t or '胃口' in t or '进食' in t or '主食' in t:
                    vecs.append([0.95, 0.1, 0.05])
                elif '睡眠' in t or '夜醒' in t:
                    vecs.append([0.05, 0.95, 0.1])
                else:
                    vecs.append([0.1, 0.1, 0.95])
            if len(texts) == 1 and '胃口' in texts[0]:
                call_counter['queries'] += 1
            else:
                call_counter['docs'] += len(texts)
            return vecs

        custom_emb = DenseEmbedder({'provider': 'none'}, custom_embed_fn=fake_embed, custom_model_id='test:bge-zh')
        candidates = [
            {'evidence_id': 'e1', 'kind': 'observed_change', 'status': 'confirmed', 'occurred_at': '2026-08-27', 'content': '今天主食吃了约八成，饮水充足', 'source_excerpt': '主食吃了约八成'},
            {'evidence_id': 'e2', 'kind': 'observed_change', 'status': 'confirmed', 'occurred_at': '2026-08-27', 'content': '走廊散步15分钟，听粤曲', 'source_excerpt': '走廊散步15分钟'},
        ]
        with self.nursing.store() as store:
            sel1, diag1 = rerank_and_select_evidence(
                candidates,
                store=store,
                embedder=custom_emb,
                standalone_query='王奶奶胃口好不好',
                expanded_terms=[],
                anchor_day='2026-08-28',
            )
            self.assertTrue(diag1['dense_used'])
            self.assertEqual(sel1[0]['evidence_id'], 'e1')
            first_doc_calls = call_counter['docs']
            self.assertEqual(first_doc_calls, 2)

            # Second identical retrieval must reuse SQLite cached doc vectors (0 new doc encodings!)
            sel2, diag2 = rerank_and_select_evidence(
                candidates,
                store=store,
                embedder=custom_emb,
                standalone_query='王奶奶胃口好不好',
                expanded_terms=[],
                anchor_day='2026-08-28',
            )
            self.assertTrue(diag2['dense_used'])
            self.assertEqual(call_counter['docs'], first_doc_calls)
            self.assertEqual(sel2[0]['evidence_id'], 'e1')

        # 2. Verify OpenAI-compatible HTTP /v1/embeddings mode
        class MockEmbHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(length))
                inputs = body.get('input') or []
                data = [{'index': i, 'embedding': [0.8, 0.2, 0.1]} for i, _ in enumerate(inputs)]
                raw = json.dumps({'data': data}).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format, *args):
                pass

        httpd = HTTPServer(('127.0.0.1', 0), MockEmbHandler)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            with patch.dict(os.environ, {'CAREBRIDGE_EMBEDDING_PROVIDER': 'api', 'CAREBRIDGE_EMBEDDING_API_KEY': 'test-key'}):
                api_emb = DenseEmbedder({
                    'provider': 'api',
                    'api_base_url': f'http://127.0.0.1:{httpd.server_port}/v1',
                    'api_key_environment': 'CAREBRIDGE_EMBEDDING_API_KEY',
                    'api_model': 'BAAI/bge-m3',
                })
                self.assertEqual(api_emb.provider, 'api')
                vecs = api_emb.embed_documents(['王奶奶午饭吃了八成'])
                self.assertEqual(len(vecs), 1)
                self.assertEqual(len(vecs[0]), 3)
        finally:
            httpd.shutdown()
            httpd.server_close()
            t.join(timeout=2)

    def test_daily_states_tiered_quota_and_adaptive_history_widening(self):
        # Insert a daily_state AND an early-August distinctive intake + 18 filler events to test:
        # (a) daily_states recall
        # (b) tiered quota protecting profile/daily_states even when 18 events exist
        # (c) adaptive widening from recent 14-day window to early August when unique keyword is earlier
        with self.nursing.store() as store:
            store.upsert_daily_state({
                'state_id': 'ds-2026-08-27',
                'resident_id': RESIDENT_ID,
                'date': '2026-08-27',
                'summary_text': '全天情绪平稳，午后阳台照看薄荷并饮水充足。',
                'signals': [{'dimension': 'activity', 'polarity': 'positive'}],
                'evidence_observation_ids': [],
                'evidence_event_ids': [],
            })
            # Insert an early August intake (2026-08-02) with a distinctive term outside the recent 14-day window
            store.upsert_intake({
                'observation_id': 'obs-early-0802',
                'observed_at': '2026-08-02T10:15:00+08:00',
                'caregiver_id': 'cg-early',
                'note': '王奶奶上午在院子里听了一段特别喜欢的荔枝颂粤剧选段。',
            }, resolve_status='resolved')
            store.replace_mentions('obs-early-0802', [{
                'resident_id': RESIDENT_ID,
                'display_name': '王奶奶',
                'source_excerpt': '王奶奶上午在院子里听了一段特别喜欢的荔枝颂粤剧选段',
                'note_slice': '王奶奶上午在院子里听了一段特别喜欢的荔枝颂粤剧选段。',
                'confidence': 1.0,
            }])
            # Add 16 filler recent events to stress-test tiered quota
            for i in range(16):
                store.upsert_event({
                    'memory_id': f'ev-filler-{i}',
                    'resident_id': RESIDENT_ID,
                    'category': 'care_delivery',
                    'predicate': 'routine_check',
                    'value': f'常规巡视第{i}次正常',
                    'occurred_at': f'2026-08-27T{8 + (i % 10):02d}:00:00+08:00',
                    'source_excerpt': f'常规巡视第{i}次正常',
                    'importance': 0.3,
                    'confidence': 0.9,
                    'polarity': 'neutral',
                    'status': 'active',
                    'source_observation_ids': [],
                })
            store.commit()

        sess = self.agent.create_session(caregiver_label='周护工')
        # 1. Adaptive widening: ask about "荔枝颂" on as_of=2026-08-28 (outside default 14-day window!)
        after_widen = self.agent.send_message(sess['session_id'], {'text': '王奶奶什么时候听过荔枝颂？'}, as_of='2026-08-28')
        diag = after_widen['messages'][-1]['meta']['retrieval_diagnostics']
        self.assertTrue(diag['widened_window'])
        excerpts = ' '.join(
            ref['source_excerpt']
            for c in after_widen['messages'][-1]['meta']['query_answer']['claims']
            for ref in c.get('evidence_refs') or []
        )
        self.assertIn('荔枝颂', excerpts)

        # 2. Tiered quota: even with 16 recent events, daily_state + profile baseline are preserved in selected pool
        after_overview = self.agent.send_message(sess['session_id'], {'text': '王奶奶平时有什么偏好，近期整体状态总结怎么样？'}, as_of='2026-08-28')
        claims_text = json.dumps(after_overview['messages'][-1]['meta']['query_answer'], ensure_ascii=False)
        self.assertTrue('偏好' in claims_text or '常态' in claims_text or '日小结' in claims_text)

    def test_root_env_loader_and_precedence(self):
        import paths

        env_file = self.path / '.env.test'
        env_file.write_text(
            '# comment line\n'
            'DEEPSEEK_API_KEY="sk-from-dotenv"\n'
            'export CAREBRIDGE_TEST_CUSTOM=\'val123\'\n'
            'CAREBRIDGE_TEST_INLINE=hello # trailing comment\n',
            encoding='utf-8',
        )
        parsed = paths.read_env_file(env_file)
        self.assertEqual(parsed['DEEPSEEK_API_KEY'], 'sk-from-dotenv')
        self.assertEqual(parsed['CAREBRIDGE_TEST_CUSTOM'], 'val123')
        self.assertEqual(parsed['CAREBRIDGE_TEST_INLINE'], 'hello')

        # Existing os.environ (even empty string '') MUST NOT be overridden by .env
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY': ''}, clear=False):
            os.environ.pop('CAREBRIDGE_TEST_CUSTOM', None)
            loaded = paths.load_root_env(env_file)
            self.assertEqual(os.environ['DEEPSEEK_API_KEY'], '')
            self.assertNotIn('DEEPSEEK_API_KEY', loaded)
            self.assertEqual(os.environ['CAREBRIDGE_TEST_CUSTOM'], 'val123')
            os.environ.pop('CAREBRIDGE_TEST_CUSTOM', None)
            os.environ.pop('CAREBRIDGE_TEST_INLINE', None)


if __name__ == '__main__':
    unittest.main()
