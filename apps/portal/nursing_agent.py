"""Unified multi-turn Nursing & CareMemory Query Agent for the CareBridge portal.

Integrates:
1. Intent routing (query vs. record vs. smalltalk) with dedicated system prompts.
2. CareMemory evidence-grounded query assistant (CareMemoryTools + baseline intakes/profile bridge + AnswerComposer + medical safety guard).
3. Conversational nursing record assistant combining structured key-slot checks (resident, observed time, core observation) with resident-baseline-aware richness follow-ups.
4. SQLite-persisted multi-session management and sliding-window + rolling-summary context management.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import uuid
from datetime import date, datetime, time as dtime, timedelta
from typing import Any

import paths
from hybrid_retriever import (
    EMBEDDING_CACHE_SCHEMA,
    DenseEmbedder,
    detect_query_facets,
    expand_care_terms,
    rerank_and_select_evidence,
)
from nursing import CATEGORY_ZH, RESIDENT_ID, SHANGHAI, WorkflowError, latest_day, now

SOURCE = paths.CAREMEMORY_DIR
if str(SOURCE / 'src') not in sys.path:
    sys.path.insert(0, str(SOURCE / 'src'))

from carememory.agent.answer_composer import (
    SAFETY_NOTICE,
    AnswerComposer,
    evidence_reference,
    normalize_answer,
    safe_fallback,
    validate_rule_answer,
)
from carememory.agent.repository import AgentRepository
from carememory.agent.tools import CareMemoryTools, _keyword_score, _rrf
from carememory.embeddings import EmbeddingIndex
from carememory.medical_safety import medical_safety_guard
from carememory.mention_resolver import resolve_mentions_local
from carememory.retrieval_router import detect_intents, plan_tool_retrieval
from carememory.store import public_name, roster_aliases


AGENT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS v0_agent_sessions (
  session_id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  caregiver_label TEXT NOT NULL,
  as_of_day TEXT NOT NULL,
  active_resident_id TEXT,
  rolling_summary TEXT NOT NULL DEFAULT '',
  summarized_up_to_seq INTEGER NOT NULL DEFAULT 0,
  working_draft_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS v0_agent_messages (
  message_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL REFERENCES v0_agent_sessions(session_id),
  seq INTEGER NOT NULL,
  role TEXT NOT NULL,
  intent TEXT,
  content TEXT NOT NULL,
  meta_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  UNIQUE(session_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_v0_agent_sessions_updated ON v0_agent_sessions(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_v0_agent_messages_session ON v0_agent_messages(session_id, seq);
'''


INTENT_ROUTER_SYSTEM_PROMPT = '''你是养老机构「查记一体照护助手」的意图路由器。请结合会话上下文（rolling_summary、active_resident、working_draft）与护工当前输入，判断本轮对话意图，只返回严格 JSON：
{
  "intent": "query" | "record" | "smalltalk",
  "finalize_intent": boolean,
  "preserve_draft": boolean,
  "reason": "简短中文理由"
}
判定准则：
1. 若护工在询问长者近况、近期趋势变化、某天记录、个人偏好/常态、交班重点或待跟进任务（如“王奶奶最近睡眠怎样？”“她喜欢什么？”“今天有哪些待办？”），或正在补充上一轮查询的对象澄清，返回 "query"；若当前存在未完结的 working_draft，设 preserve_draft=true。
2. 若护工在汇报或补充当班照护观察、进食饮水、活动康复、睡眠、情绪社交、体征表现，或在回答上一轮记录追问（补充哪位长者、什么时间、具体吃了几成/精神状态等），返回 "record"。
3. 若护工在 working_draft 进行中明确表示“信息够了”“直接生成摘要”“就这些”“不用补充了”，返回 intent="record" 且 finalize_intent=true。
4. 若仅为日常打招呼、致谢或询问助手功能（如“你好”“你能做什么”“谢谢”），且不是在回答追问，返回 "smalltalk"。'''


QUERY_AGENT_SYSTEM_PROMPT = '''你是养老照护长期记忆查询助手（CareCoordinator Query Agent），像一位细心靠谱的值班搭档一样服务一线护工。
请结合多轮会话上下文理解指代（如“她”“那饮食呢”）并严格遵守以下规则：
1. 只能依据提供的 evidence 回答事实性问题，严禁编造记录中不存在的时间、数值或事件。
2. 严禁作出医疗诊断、推断病因或给出处方/用药调整建议；照护建议只能围绕日常观察、温和沟通与交班核实展开。
3. 区分「已确认长期事实（confirmed fact）」「跨日趋势（trend）」与「单次交班观察（event/intake）」；对 status="candidate" 的证据需注明“待确认”。
4. 返回严格 JSON 对象：
   - answer_text: 字符串，供系统核验的完整回答，每个事实句末尾必须标注对应 [C1]、[C2] 引用标记。
   - conclusion: 字符串，1-3 句直接给一线护工看的自然口语化交班总结（概括整体状态、变化趋势或最新情况）。严禁在 conclusion 中出现 [2026-08-02 交班记录] 这类方括号前缀或 [C1] 编号，也不要机械照抄单条原始记录。
   - claims: 数组，每项包含 {"claim_id": "C1", "text": "事实声明", "claim_type": "observed_change|fact|trend|follow_up", "confidence": "supported|limited", "evidence_ids": ["证据ID"]}。
   - suggestions: 字符串数组（0-2 条），仅在证据中确有具体可留意的观察点或交班事项时提供简短、可执行的当班提醒；若无明确需要特别留意的点，返回空数组 []，切勿输出“请结合后续可观察记录继续核实”等空泛套话。'''


RECORD_AGENT_SYSTEM_PROMPT = '''你是养老机构资深照护交班搭档（CareBridge Record Agent）。
你的任务是通过自然、温暖、有上下文感知的多轮对话协助护工完成高质量照护记录，而不是生硬地让护工填表。
请结合 <session_memory>、<resident_baseline>（长者日常作息/进食/活动常态与偏好）和 <working_draft> 分析护工本轮输入，返回严格 JSON：
{
  "slots": {
    "resident_name": "本轮提到的长者称呼或姓名，未提及则为 null",
    "time_expression": "本轮原文中的时间词（如'刚才'、'上午9点半'、'午饭后'），未提及则为 null",
    "normalized_time": "若能从时间词推算则为 'HH:MM'（24小时制），否则为 null",
    "day_offset": 0 或 -1（昨晚/昨天为 -1，其余为 0）,
    "core_observation": "提炼本轮新增的可观察照护内容，无实质观察则为 null"
  },
  "context_richness": "rich" | "thin",
  "reply_text": "给护工的自然中文回复（1-2句，温和专业）",
  "quick_replies": ["2-3个简短可点击的补充回复建议"]
}
交互准则：
1. 严禁虚构护工未提及的对象、时间或细节！若护工原文与前文均未指明哪位长者或观察发生时间，对应槽位必须为 null，并在 reply_text 中自然询问缺失项。
2. 当对象、时间、核心观察均已明确，但描述过于简略（如只说“午饭吃得少”“散步有点累”，缺少程度、伴随情绪或处理结果）时，设 context_richness="thin"，并在 reply_text 中结合 <resident_baseline> 的个人常态温和追问 1 个最关键的交班细节（例如结合平时吃八成追问今天吃了几成及饭后精神）。
3. 当对象、时间明确且观察已包含具体表现/程度/状态反应时，设 context_richness="rich"。'''


SUMMARY_COMPACTION_PROMPT = '''请将以下较早的护工-AI多轮对话压缩为一段不超过 260 字的中文上下文摘要，供后续对话衔接。
要求：保留涉及的长者姓名/称呼、已查询过的关键结论、已记录或讨论过的观察时间与事项；不添加原文没有的推断。只返回 JSON：{"summary": "..."}。'''


QUERY_PLANNER_SYSTEM_PROMPT = '''你是养老照护长期记忆（CareMemory）的检索规划器。
请结合 <session_memory> 与最近对话历史，把护工本轮提问改写为可独立检索的结构化计划，只返回严格 JSON：
{
  "standalone_query": "补全省略主语、主题与时间指代后的完整中文查询句（例如把'那上周呢？'改写为'王奶奶上周的进食情况'）",
  "expanded_terms": ["3-8个照护同义检索词，如胃口对应进食/食量/午饭/主食"],
  "from_date": "YYYY-MM-DD 或 null（未限定起始日时为 null）",
  "to_date": "YYYY-MM-DD 或 null（未限定结束日时为 null）",
  "is_explicit_narrow_date": true 或 false（仅当用户明确追问某一天或某几天时为 true）,
  "focus_facets": ["从 trend_change / daily_overview / specific_event / preference_profile / followup_handoff 中选1-3个"]
}
要求：严禁编造事实或诊断，仅做查询理解与时间范围推算。'''


_SMALLTALK_SET = {
    '你好', '您好', '嗨', 'hi', 'hello', '谢谢', '谢谢你', '多谢', '再见',
    '你是谁', '你能做什么', '怎么用', '帮助', '在吗',
}

_FINALIZE_PHRASES = (
    '直接生成', '生成摘要', '信息够了', '差不多了', '就这些', '没有别的',
    '没别的了', '不用补充', '先这样', '可以了生成', '直接整理',
)

_QUERY_PATTERNS = (
    '吗', '呢', '？', '?', '怎么', '怎样', '如何', '为什么', '为何',
    '多少', '哪些', '哪天', '什么时候', '有没有', '是否', '什么变化',
    '最近', '近期', '趋势', '偏好', '喜欢什么', '常态', '待办', '待跟进',
    '跟进事项', '交班重点', '查一下', '查询', '看看她', '看看王', '问一下',
)

_RECORD_VERBS = (
    '喝水', '喝了', '吃了', '进食', '早饭', '午饭', '晚饭', '早餐', '午餐', '晚餐',
    '散步', '活动', '薄荷', '茉莉', '园艺', '训练', '休息', '回房', '睡觉', '夜醒',
    '醒了', '翻身', '血压', '体温', '脉搏', '情绪', '开心', '愉快', '低落', '累',
    '腿酸', '聊天', '通话', '探访', '记一下', '记录', '帮我记', '扶她', '陪同',
)

_PRONOUN_TOKENS = ('她', '他', '老人', '奶奶', '爷爷', '这位长者')

# Explicit time-of-day or relative-clock expressions (bare "今天" alone is intentionally NOT sufficient).
_TIME_PATTERNS: list[tuple[re.Pattern[str], Any]] = [
    # Explicit HH:MM or H点(半|M分)
    (re.compile(r'(昨晚|昨天晚上|昨夜)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', -1, 'pm_night')),
    (re.compile(r'(凌晨|半夜|夜里)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', 0, 'am')),
    (re.compile(r'(早上|上午|晨间|早班)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', 0, 'am')),
    (re.compile(r'(中午|午间)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', 0, 'noon')),
    (re.compile(r'(下午|午后|傍晚)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', 0, 'pm')),
    (re.compile(r'(晚上|晚间|夜班)\s*(\d{1,2})\s*(?:[:：点时])\s*(半|\d{1,2})?'), ('clock', 0, 'pm_night')),
    (re.compile(r'(?<!\d)(\d{1,2})\s*[:：]\s*(\d{2})(?!\d)'), ('clock_24', 0, None)),
    (re.compile(r'(\d{1,2})\s*[点时](?!心)\s*(半|\d{1,2}\s*分?)?'), ('clock_plain', 0, None)),
    # Relative / shift / meal anchors
    (re.compile(r'刚才|刚刚|这会儿|现在|刚带|刚看|刚喝|刚吃|刚散步|刚回房'), ('now', 0, None)),
    (re.compile(r'早餐后|早饭后'), ('fixed', 0, (8, 15))),
    (re.compile(r'早餐前|早饭前'), ('fixed', 0, (7, 15))),
    (re.compile(r'早餐|早饭'), ('fixed', 0, (7, 45))),
    (re.compile(r'午餐后|午饭后'), ('fixed', 0, (12, 40))),
    (re.compile(r'午餐前|午饭前'), ('fixed', 0, (11, 30))),
    (re.compile(r'午餐|午饭'), ('fixed', 0, (12, 10))),
    (re.compile(r'午休后|午睡后'), ('fixed', 0, (14, 30))),
    (re.compile(r'午休|午睡'), ('fixed', 0, (13, 30))),
    (re.compile(r'晚餐后|晚饭后'), ('fixed', 0, (18, 30))),
    (re.compile(r'晚餐前|晚饭前'), ('fixed', 0, (17, 15))),
    (re.compile(r'晚餐|晚饭'), ('fixed', 0, (17, 45))),
    (re.compile(r'昨晚|昨天晚上|昨夜'), ('fixed', -1, (22, 0))),
    (re.compile(r'凌晨|半夜'), ('fixed', 0, (2, 30))),
    (re.compile(r'早班|晨检|一早|早上|今早|清早'), ('fixed', 0, (8, 30))),
    (re.compile(r'上午'), ('fixed', 0, (10, 0))),
    (re.compile(r'中午|午间'), ('fixed', 0, (12, 15))),
    (re.compile(r'下午|午后'), ('fixed', 0, (15, 0))),
    (re.compile(r'傍晚'), ('fixed', 0, (17, 30))),
    (re.compile(r'晚上|晚间|夜班|睡前|夜里'), ('fixed', 0, (20, 0))),
]


def _clamp_observed_iso(day_str: str, hour: int, minute: int, day_offset: int = 0) -> str:
    base_date = date.fromisoformat(day_str) + timedelta(days=day_offset)
    if base_date.isoformat() < '2026-06-01':
        base_date = date(2026, 6, 1)
    hour = max(0, min(23, int(hour)))
    minute = max(0, min(59, int(minute)))
    dt = datetime.combine(base_date, dtime(hour=hour, minute=minute), tzinfo=SHANGHAI)
    current = datetime.now(SHANGHAI)
    if dt > current:
        dt = current.replace(microsecond=0)
    return dt.isoformat(timespec='seconds')


def extract_time_slot(text: str, as_of: str) -> dict[str, Any] | None:
    """Parse explicit or relative care time expressions from caregiver text."""
    cleaned = str(text or '').strip()
    if not cleaned:
        return None
    # Avoid mistaking duration like "15分钟" or "200毫升" for clock time.
    for pattern, spec in _TIME_PATTERNS:
        match = pattern.search(cleaned)
        if not match:
            continue
        kind, offset, extra = spec
        expr = match.group(0).strip()
        if kind == 'now':
            current = datetime.now(SHANGHAI)
            return {
                'time_expression': expr,
                'observed_at': _clamp_observed_iso(as_of, current.hour, current.minute, 0),
                'time_label': f'{current.hour:02d}:{current.minute:02d}',
            }
        if kind == 'fixed':
            h, m = extra
            iso = _clamp_observed_iso(as_of, h, m, offset)
            return {'time_expression': expr, 'observed_at': iso, 'time_label': iso[11:16]}
        if kind == 'clock':
            h = int(match.group(2))
            m_raw = match.group(3) or ''
            m = 30 if m_raw == '半' else (int(re.sub(r'\D', '', m_raw)) if re.sub(r'\D', '', m_raw) else 0)
            if extra == 'pm' and 1 <= h <= 11:
                h += 12
            elif extra == 'pm_night' and 1 <= h <= 11:
                h += 12
            elif extra == 'noon' and 1 <= h <= 4:
                h += 12
            iso = _clamp_observed_iso(as_of, h, m, offset)
            return {'time_expression': expr, 'observed_at': iso, 'time_label': iso[11:16]}
        if kind == 'clock_24':
            h, m = int(match.group(1)), int(match.group(2))
            if 0 <= h <= 23 and 0 <= m <= 59:
                iso = _clamp_observed_iso(as_of, h, m, 0)
                return {'time_expression': expr, 'observed_at': iso, 'time_label': iso[11:16]}
        if kind == 'clock_plain':
            h = int(match.group(1))
            if not 0 <= h <= 23:
                continue
            m_raw = match.group(2) or ''
            m = 30 if '半' in m_raw else (int(re.sub(r'\D', '', m_raw)) if re.sub(r'\D', '', m_raw) else 0)
            iso = _clamp_observed_iso(as_of, h, m, 0)
            return {'time_expression': expr, 'observed_at': iso, 'time_label': iso[11:16]}
    return None


def _strip_slot_filler(text: str, resident_names: list[str], time_expr: str | None) -> str:
    """Check if substantive observation content exists beyond bare resident name + time."""
    rest = str(text or '').strip()
    for name in sorted(resident_names, key=len, reverse=True):
        if name:
            rest = rest.replace(name, '')
    if time_expr:
        rest = rest.replace(time_expr, '')
    for filler in ('记录一下', '帮我记一下', '帮我记录', '记一下', '记录', '新增一条', '今天', '昨天', '刚才', '的观察', '的情况'):
        rest = rest.replace(filler, '')
    rest = re.sub(r'[\s，。！？、,.:：；;·~～]+', '', rest)
    return rest


class ContextWindowManager:
    """Manages sliding message windows, rolling summary compaction, and structured session state."""

    def __init__(self, *, max_window_messages: int = 8, max_window_chars: int = 3600) -> None:
        self.max_window_messages = max(2, int(max_window_messages))
        self.max_window_chars = max(400, int(max_window_chars))

    def select_window(self, session: dict[str, Any], messages: list[dict[str, Any]]) -> dict[str, Any]:
        summarized_seq = int(session.get('summarized_up_to_seq') or 0)
        unsummarized = [m for m in messages if int(m['seq']) > summarized_seq]
        kept: list[dict[str, Any]] = []
        used_chars = 0
        for msg in reversed(unsummarized):
            text_len = len(msg.get('content') or '')
            if kept and (len(kept) >= self.max_window_messages or used_chars + text_len > self.max_window_chars):
                break
            kept.append(msg)
            used_chars += text_len
        kept.reverse()
        return {
            'rolling_summary': session.get('rolling_summary') or '',
            'summarized_up_to_seq': summarized_seq,
            'window_messages': kept,
            'window_count': len(kept),
            'total_messages': len(messages),
            'window_chars': used_chars,
            'max_window_messages': self.max_window_messages,
            'max_window_chars': self.max_window_chars,
        }

    def build_session_memory_block(
        self,
        session: dict[str, Any],
        *,
        active_resident: dict[str, Any] | None,
        working_draft: dict[str, Any] | None,
        as_of: str,
    ) -> str:
        payload = {
            'as_of': as_of,
            'rolling_summary': session.get('rolling_summary') or None,
            'active_resident': (
                {
                    'resident_id': active_resident['resident_id'],
                    'display_name': active_resident.get('form_of_address') or public_name(active_resident),
                    'full_name': active_resident.get('full_name'),
                }
                if active_resident
                else None
            ),
            'working_draft': (
                {
                    'status': working_draft.get('status'),
                    'slots': working_draft.get('slots'),
                    'raw_turns': working_draft.get('raw_turns'),
                    'clarify_rounds': working_draft.get('clarify_rounds', 0),
                }
                if working_draft
                else None
            ),
        }
        return '<session_memory>\n' + json.dumps(payload, ensure_ascii=False) + '\n</session_memory>'

    def build_llm_messages(
        self,
        *,
        system_prompt: str,
        session_memory_block: str,
        window_messages: list[dict[str, Any]],
        current_user_payload: str,
    ) -> list[dict[str, str]]:
        msgs: list[dict[str, str]] = [
            {'role': 'system', 'content': system_prompt + '\n\n' + session_memory_block}
        ]
        for item in window_messages:
            role = 'assistant' if item['role'] == 'assistant' else 'user'
            msgs.append({'role': role, 'content': str(item.get('content') or '')[:1000]})
        msgs.append({'role': 'user', 'content': current_user_payload})
        return msgs

    def needs_compaction(self, session: dict[str, Any], messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        summarized_seq = int(session.get('summarized_up_to_seq') or 0)
        unsummarized = [m for m in messages if int(m['seq']) > summarized_seq]
        total_chars = sum(len(m.get('content') or '') for m in unsummarized)
        if len(unsummarized) <= self.max_window_messages and total_chars <= self.max_window_chars:
            return []
        keep_tail = max(2, self.max_window_messages // 2)
        if len(unsummarized) <= keep_tail:
            return []
        return unsummarized[:-keep_tail]

    @staticmethod
    def compact_messages(
        prior_summary: str,
        to_fold: list[dict[str, Any]],
        *,
        client: Any | None = None,
    ) -> str:
        if not to_fold:
            return prior_summary
        if client is not None:
            try:
                transcript = [
                    {'seq': m['seq'], 'role': m['role'], 'intent': m.get('intent'), 'content': (m.get('content') or '')[:300]}
                    for m in to_fold
                ]
                res = client.complete_json(
                    [
                        {'role': 'system', 'content': SUMMARY_COMPACTION_PROMPT},
                        {'role': 'user', 'content': json.dumps({'prior_summary': prior_summary, 'turns': transcript}, ensure_ascii=False)},
                    ],
                    max_tokens=450,
                )
                if isinstance(res, dict) and isinstance(res.get('summary'), str) and res['summary'].strip():
                    return res['summary'].strip()[:500]
            except Exception:
                pass
        # Deterministic compaction preserving key turns, intents, and resident/observation cues
        pieces: list[str] = []
        if prior_summary.strip():
            pieces.append(prior_summary.strip())
        for m in to_fold:
            role_zh = '护工' if m['role'] == 'user' else '助手'
            intent_zh = {'query': '查询', 'record': '记录', 'smalltalk': '问候'}.get(m.get('intent') or '', '对话')
            snippet = re.sub(r'\s+', ' ', str(m.get('content') or '').strip())[:72]
            if snippet:
                pieces.append(f'{role_zh}({intent_zh}): {snippet}')
        merged = '；'.join(pieces)
        if len(merged) > 480:
            merged = '…' + merged[-475:]
        return merged


class NursingAgentService:
    """Fused Query + Record Conversational Agent backed by CareMemory & NursingService."""

    def __init__(
        self,
        nursing_service,
        capture_service=None,
        *,
        agent_client: Any | None = None,
        embedder: DenseEmbedder | None = None,
        max_window_messages: int = 8,
        max_window_chars: int = 3600,
    ) -> None:
        self.nursing = nursing_service
        self.capture = capture_service
        self.agent_client = agent_client
        self.embedder = embedder if embedder is not None else DenseEmbedder()
        self.window = ContextWindowManager(
            max_window_messages=max_window_messages,
            max_window_chars=max_window_chars,
        )
        with self.nursing.store() as store:
            store.conn.executescript(AGENT_SCHEMA)
            store.conn.executescript(EMBEDDING_CACHE_SCHEMA)
            store.commit()

    def _client(self) -> Any | None:
        if self.agent_client is not None:
            return self.agent_client
        return self.nursing._chat_client()

    # --------------------------------------------------------- Session CRUD
    def create_session(self, *, as_of: str | None = None, caregiver_label: str = '当班护工', title: str = '新对话') -> dict[str, Any]:
        day = as_of or latest_day()
        actor = (str(caregiver_label or '当班护工').strip()[:40]) or '当班护工'
        clean_title = (str(title or '新对话').strip()[:60]) or '新对话'
        session_id = str(uuid.uuid4())
        stamp = now()
        with self.nursing.store() as store:
            store.execute(
                '''INSERT INTO v0_agent_sessions(
                     session_id, title, caregiver_label, as_of_day, active_resident_id,
                     rolling_summary, summarized_up_to_seq, working_draft_json, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, NULL, '', 0, NULL, ?, ?)''',
                (session_id, clean_title, actor, day, stamp, stamp),
            )
            store.commit()
        return self.get_session(session_id, as_of=day)

    def list_sessions(self, *, as_of: str | None = None, caregiver_label: str = '当班护工', limit: int = 20) -> dict[str, Any]:
        day = as_of or latest_day()
        with self.nursing.store() as store:
            rows = store.execute(
                '''SELECT s.*,
                          (SELECT COUNT(*) FROM v0_agent_messages m WHERE m.session_id = s.session_id) AS message_count
                   FROM v0_agent_sessions s
                   ORDER BY s.updated_at DESC, s.rowid DESC
                   LIMIT ?''',
                (max(1, min(50, int(limit))),),
            ).fetchall()
        if not rows:
            active = self.create_session(as_of=day, caregiver_label=caregiver_label)
            return {
                'sessions': [self._session_brief(active, message_count=0)],
                'active_session': active,
            }
        briefs = [self._session_brief(dict(r), message_count=r['message_count']) for r in rows]
        active = self.get_session(briefs[0]['session_id'], as_of=day)
        return {
            'sessions': briefs,
            'active_session': active,
        }

    @staticmethod
    def _session_brief(row: dict[str, Any], *, message_count: int | None = None) -> dict[str, Any]:
        draft = json.loads(row['working_draft_json']) if row.get('working_draft_json') else row.get('working_draft')
        return {
            'session_id': row['session_id'],
            'title': row['title'],
            'caregiver_label': row['caregiver_label'],
            'as_of_day': row['as_of_day'],
            'active_resident_id': row.get('active_resident_id'),
            'has_pending_draft': bool(draft and draft.get('status') == 'collecting'),
            'message_count': int(message_count if message_count is not None else len(row.get('messages') or [])),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    def get_session(self, session_id: str, *, as_of: str | None = None) -> dict[str, Any]:
        day = as_of or latest_day()
        with self.nursing.store() as store:
            s_row = store.execute('SELECT * FROM v0_agent_sessions WHERE session_id = ?', (session_id,)).fetchone()
            if not s_row:
                raise WorkflowError('未找到该对话会话', 404)
            m_rows = store.execute(
                'SELECT * FROM v0_agent_messages WHERE session_id = ? ORDER BY seq ASC',
                (session_id,),
            ).fetchall()
            residents = {r['resident_id']: r for r in store.load_residents()}

        session = dict(s_row)
        working_draft = json.loads(session['working_draft_json']) if session.get('working_draft_json') else None
        messages: list[dict[str, Any]] = []
        observations_map: dict[str, Any] = {}
        for r in m_rows:
            item = dict(r)
            meta = json.loads(item.pop('meta_json') or '{}')
            obs_id = meta.get('observation_id')
            if obs_id and obs_id not in observations_map:
                try:
                    obs_row = self.nursing.get(obs_id)
                    if self.capture is not None:
                        obs_row = self.capture.enrich(obs_row)
                    observations_map[obs_id] = obs_row
                except WorkflowError:
                    pass
            messages.append({
                'message_id': item['message_id'],
                'seq': item['seq'],
                'role': item['role'],
                'intent': item['intent'],
                'content': item['content'],
                'meta': meta,
                'created_at': item['created_at'],
            })
        win_stats = self.window.select_window(session, messages)
        active_res = residents.get(session.get('active_resident_id') or '')
        return {
            'session_id': session['session_id'],
            'title': session['title'],
            'caregiver_label': session['caregiver_label'],
            'as_of_day': day,
            'active_resident_id': session.get('active_resident_id'),
            'active_resident_name': (active_res.get('form_of_address') or public_name(active_res)) if active_res else None,
            'rolling_summary': session.get('rolling_summary') or '',
            'summarized_up_to_seq': session.get('summarized_up_to_seq') or 0,
            'working_draft': working_draft,
            'messages': messages,
            'observations': observations_map,
            'context_window': {
                k: win_stats[k]
                for k in ('window_count', 'total_messages', 'summarized_up_to_seq', 'window_chars', 'max_window_messages', 'max_window_chars')
            },
            'model': self.nursing.model_info(),
            'created_at': session['created_at'],
            'updated_at': session['updated_at'],
        }

    # --------------------------------------------------------- Turn Execution
    def send_message(self, session_id: str, payload: dict[str, Any], *, as_of: str | None = None) -> dict[str, Any]:
        day = as_of or latest_day()
        raw_text = str(payload.get('text') or '').strip()
        actor = (str(payload.get('caregiver_label') or '').strip()[:40]) or None
        capture_id = str(payload.get('capture_id') or '').strip() or None
        media_notes = payload.get('media_notes') if isinstance(payload.get('media_notes'), dict) else {}
        force_finalize = bool(payload.get('force_finalize', False))

        media_Attachments, media_text_parts = self._collect_turn_media(capture_id, media_notes)
        combined_input = '\n'.join(part for part in ([raw_text] if raw_text else []) + media_text_parts if part).strip()
        if not combined_input and not force_finalize:
            raise WorkflowError('请输入要询问或记录的内容，或先录音、上传图片后再发送', 422)
        if len(combined_input) > 5000:
            raise WorkflowError('单轮输入内容请控制在 5000 字以内', 422)

        with self.nursing.store() as store:
            s_row = store.execute('SELECT * FROM v0_agent_sessions WHERE session_id = ?', (session_id,)).fetchone()
            if not s_row:
                raise WorkflowError('未找到该对话会话', 404)
            session = dict(s_row)
            prior_messages = [
                {
                    **dict(r),
                    'meta': json.loads(r['meta_json'] or '{}'),
                }
                for r in store.execute(
                    'SELECT * FROM v0_agent_messages WHERE session_id = ? ORDER BY seq ASC',
                    (session_id,),
                ).fetchall()
            ]
            residents = store.load_residents(as_of=day)

        caregiver = actor or session['caregiver_label'] or '当班护工'
        working_draft = json.loads(session['working_draft_json']) if session.get('working_draft_json') else None
        residents_by_id = {r['resident_id']: r for r in residents}
        active_resident = residents_by_id.get(session.get('active_resident_id') or '')

        win = self.window.select_window(session, prior_messages)
        mem_block = self.window.build_session_memory_block(
            session,
            active_resident=active_resident,
            working_draft=working_draft,
            as_of=day,
        )

        # 1. Route Intent
        route_info = self._route_intent(
            user_text=combined_input or '直接生成摘要',
            has_media=bool(media_Attachments),
            force_finalize=force_finalize,
            working_draft=working_draft,
            prior_messages=prior_messages,
            window_messages=win['window_messages'],
            mem_block=mem_block,
            residents=residents,
        )
        intent = route_info['intent']
        finalize_intent = bool(force_finalize or route_info.get('finalize_intent'))

        # 2. Execute Dedicated Branch & System Prompt
        new_active_resident_id = session.get('active_resident_id')
        next_working_draft = working_draft

        if intent == 'smalltalk':
            reply_content, assistant_meta = self._handle_smalltalk(combined_input, working_draft=working_draft)
        elif intent == 'query':
            reply_content, assistant_meta, resolved_rid = self._handle_query(
                question=combined_input,
                explicit_as_of=as_of,
                session=session,
                prior_messages=prior_messages,
                window_messages=win['window_messages'],
                mem_block=mem_block,
                residents=residents,
                working_draft=working_draft,
                caregiver_label=caregiver,
            )
            if resolved_rid:
                new_active_resident_id = resolved_rid
        else:
            reply_content, assistant_meta, next_working_draft, resolved_rid = self._handle_record(
                user_text=raw_text,
                combined_text=combined_input,
                media_items=media_Attachments,
                capture_id=capture_id,
                media_notes=media_notes,
                finalize_intent=finalize_intent,
                as_of=day,
                caregiver_label=caregiver,
                session=session,
                window_messages=win['window_messages'],
                mem_block=mem_block,
                residents=residents,
                working_draft=working_draft,
            )
            if resolved_rid:
                new_active_resident_id = resolved_rid

        # 3. Persist User + Assistant Turns & Run Context Window Compaction
        user_display = raw_text or ('；'.join(media_text_parts)[:240] if media_text_parts else '信息够了，直接生成摘要')
        user_meta: dict[str, Any] = {'caregiver_label': caregiver}
        if media_Attachments:
            user_meta['media'] = media_Attachments
        if capture_id:
            user_meta['capture_id'] = capture_id

        self._save_turn_and_compact(
            session_id=session_id,
            session=session,
            prior_messages=prior_messages,
            caregiver_label=caregiver,
            as_of=day,
            intent=intent,
            user_content=user_display,
            user_meta=user_meta,
            assistant_content=reply_content,
            assistant_meta=assistant_meta,
            active_resident_id=new_active_resident_id,
            working_draft=next_working_draft,
        )
        return self.get_session(session_id, as_of=day)

    def finalize_draft(self, session_id: str, payload: dict[str, Any] | None = None, *, as_of: str | None = None) -> dict[str, Any]:
        """Finalize an active collecting record draft immediately when hard slots are complete."""
        day = as_of or latest_day()
        payload = payload or {}
        with self.nursing.store() as store:
            s_row = store.execute('SELECT * FROM v0_agent_sessions WHERE session_id = ?', (session_id,)).fetchone()
            if not s_row:
                raise WorkflowError('未找到该对话会话', 404)
            working_draft = json.loads(s_row['working_draft_json']) if s_row['working_draft_json'] else None
        if not working_draft or working_draft.get('status') != 'collecting':
            raise WorkflowError('当前没有待收口的记录草稿', 409)
        slots = working_draft.get('slots') or {}
        missing = []
        if not slots.get('resident_id'):
            missing.append('照护对象（哪位长者）')
        if not slots.get('observed_at'):
            missing.append('观察发生时间')
        if not (working_draft.get('raw_turns') or slots.get('core_observation')):
            missing.append('具体观察内容')
        if missing:
            raise WorkflowError('尚缺关键信息（' + '、'.join(missing) + '），请先补充后再生成摘要', 422)
        return self.send_message(
            session_id,
            {
                'text': str(payload.get('text') or '信息够了，直接生成摘要'),
                'caregiver_label': payload.get('caregiver_label') or s_row['caregiver_label'],
                'force_finalize': True,
            },
            as_of=as_of,
        )

    # --------------------------------------------------------- Intent Router
    def _route_intent(
        self,
        *,
        user_text: str,
        has_media: bool,
        force_finalize: bool,
        working_draft: dict[str, Any] | None,
        prior_messages: list[dict[str, Any]],
        window_messages: list[dict[str, Any]],
        mem_block: str,
        residents: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if force_finalize:
            return {'intent': 'record', 'finalize_intent': True, 'router_source': 'explicit_finalize'}

        compact = re.sub(r'[\s，。！？、,.!?~～]+', '', user_text.lower())
        last_assistant = next((m for m in reversed(prior_messages) if m['role'] == 'assistant'), None)
        awaiting_query_who = bool(last_assistant and (last_assistant.get('meta') or {}).get('awaiting_query_clarification'))
        draft_active = bool(working_draft and working_draft.get('status') == 'collecting')

        # Media upload (voice recording / site photo) without question marks is strongly record-oriented unless clearly a question.
        has_question_mark = ('？' in user_text or '?' in user_text)
        explicit_finalize = draft_active and any(p in user_text for p in _FINALIZE_PHRASES)
        if explicit_finalize:
            return {'intent': 'record', 'finalize_intent': True, 'router_source': 'rule'}

        # If previous assistant turn asked "which resident do you want to query?" and user replies with a resident name
        if awaiting_query_who and not has_media:
            matched_res = self._match_resident_in_text(user_text, residents)
            if matched_res and len(compact) <= 16:
                return {'intent': 'query', 'finalize_intent': False, 'router_source': 'query_clarification_followup'}

        if not draft_active and not awaiting_query_who and not has_media and compact in _SMALLTALK_SET:
            return {'intent': 'smalltalk', 'finalize_intent': False, 'router_source': 'rule'}

        # Try LLM router when configured
        client = self._client()
        if client is not None:
            try:
                router_msgs = self.window.build_llm_messages(
                    system_prompt=INTENT_ROUTER_SYSTEM_PROMPT,
                    session_memory_block=mem_block,
                    window_messages=window_messages,
                    current_user_payload=json.dumps(
                        {
                            'user_input': user_text,
                            'has_media_attachment': has_media,
                            'has_active_record_draft': draft_active,
                            'awaiting_query_clarification': awaiting_query_who,
                        },
                        ensure_ascii=False,
                    ),
                )
                raw = client.complete_json(router_msgs, max_tokens=220)
                if isinstance(raw, dict) and raw.get('intent') in {'query', 'record', 'smalltalk'}:
                    return {
                        'intent': raw['intent'],
                        'finalize_intent': bool(raw.get('finalize_intent', False)),
                        'preserve_draft': bool(raw.get('preserve_draft', draft_active)),
                        'router_source': 'llm',
                        'reason': str(raw.get('reason') or ''),
                    }
            except Exception:
                pass

        # Deterministic heuristic fallback
        is_query_like = has_question_mark or any(tok in user_text for tok in _QUERY_PATTERNS)
        is_record_like = has_media or any(tok in user_text for tok in _RECORD_VERBS)

        if draft_active:
            # While collecting a record, short slot replies ("王奶奶", "下午三点", "吃了大概五成") continue the record,
            # unless the user clearly asks a standalone question!
            if is_query_like and not any(tok in user_text for tok in ('记一下', '帮我记', '补充记录')):
                return {'intent': 'query', 'finalize_intent': False, 'preserve_draft': True, 'router_source': 'heuristic'}
            return {'intent': 'record', 'finalize_intent': False, 'router_source': 'heuristic'}

        if is_query_like and not any(tok in user_text for tok in ('记一下', '帮我记', '新增记录')):
            return {'intent': 'query', 'finalize_intent': False, 'router_source': 'heuristic'}
        if is_record_like:
            return {'intent': 'record', 'finalize_intent': False, 'router_source': 'heuristic'}
        return {'intent': 'record', 'finalize_intent': False, 'router_source': 'heuristic_default'}

    # --------------------------------------------------------- Smalltalk Branch
    @staticmethod
    def _handle_smalltalk(user_text: str, *, working_draft: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
        base = AnswerComposer.compose_smalltalk(user_text)
        msg = (
            '你好！我是集成了「照护记忆查询」与「多轮交班记录」的智能照护助手。\n'
            '你可以直接问我长者近况、偏好与待办（如“王奶奶最近有什么变化？”），'
            '也可以随时发语音、图片或文字记下当班观察，缺时间或对象时我会主动提醒你补充。'
        )
        compact = re.sub(r'[\s，。！？、,.!?]+', '', user_text.lower())
        if compact in {'谢谢', '谢谢你', '多谢'}:
            msg = '不客气！随时可以继续查档案近况，或记下一条照护观察。'
        elif compact == '再见':
            msg = base['answer_text']
        if working_draft and working_draft.get('status') == 'collecting':
            msg += '\n（提示：当前还有一条未收口的照护记录草稿已为你保留，可随时继续补充。）'
        return msg, {
            'card_type': 'smalltalk',
            'system_prompt_key': 'INTENT_ROUTER_SYSTEM_PROMPT',
            'quick_replies': ['王奶奶最近有什么变化？', '今天有哪些待跟进事项？', '王奶奶午饭后去看了薄荷'],
        }

    # --------------------------------------------------------- Query Branch (CareMemory)
    def _handle_query(
        self,
        *,
        question: str,
        explicit_as_of: str | None,
        session: dict[str, Any],
        prior_messages: list[dict[str, Any]],
        window_messages: list[dict[str, Any]],
        mem_block: str,
        residents: list[dict[str, Any]],
        working_draft: dict[str, Any] | None,
        caregiver_label: str,
    ) -> tuple[str, dict[str, Any], str | None]:
        # Check if answering a previous query clarification ("请问想查询哪位长者？")
        effective_question = question
        last_assistant = next((m for m in reversed(prior_messages) if m['role'] == 'assistant'), None)
        if last_assistant and (last_assistant.get('meta') or {}).get('awaiting_query_clarification'):
            pending_q = (last_assistant.get('meta') or {}).get('pending_question') or ''
            if pending_q and question not in pending_q:
                effective_question = f'{question} {pending_q}'.strip()

        with self.nursing.store() as store:
            repository = AgentRepository(store)
            tools = CareMemoryTools(store, repository)
            run_id = str(uuid.uuid4())
            repository.create_run({
                'run_id': run_id,
                'thread_id': session['session_id'],
                'resident_id': None,
                'input': effective_question,
                'operation': 'answer',
                'created_by': caregiver_label,
            })

            # Resolve resident from current question OR session active_resident_id
            matched, unknown_names = self._resolve_query_resident(effective_question, session, residents)
            is_global_followup = (
                not matched
                and not unknown_names
                and any(tok in effective_question for tok in ('待办', '待跟进', '跟进事项', '任务', '交班待办'))
                and not any(tok in effective_question for tok in ('她', '他'))
            )

            clarification: str | None = None
            resident_id: str | None = None
            resident_profile: dict[str, Any] | None = None
            if unknown_names and not matched:
                roster_names = '、'.join(
                    f"{r.get('form_of_address') or public_name(r)}（{r.get('full_name')}）" for r in residents[:4]
                )
                clarification = f"未在当前照护名册中找到「{'、'.join(unknown_names)}」。当前可查询档案：{roster_names}，请确认要查询哪一位长者？"
            elif len(matched) > 1:
                clarification = '匹配到多位长者，请明确本次要查询哪一位。'
            elif len(matched) == 1:
                resident_profile = matched[0]
                resident_id = resident_profile['resident_id']
                repository.update_run_resident(run_id, resident_id)
            elif not is_global_followup:
                sample_name = (residents[0].get('form_of_address') or public_name(residents[0])) if residents else '王奶奶'
                clarification = f'请问您想查询哪一位长者的情况？（例如：{sample_name}）'

            # Real-time horizon: when explicit_as_of is omitted (default in product UI),
            # never truncate by a stale replay date — view all confirmed memory up to latest!
            upper_bound, anchor_day = self._resolve_query_horizon(store, explicit_as_of, resident_id)

            plan = plan_tool_retrieval(
                effective_question,
                operation='answer',
                resident_id=resident_id,
                clarification_needed=bool(clarification),
            ).to_dict()
            if clarification:
                plan['clarification_question'] = clarification
            repository.record_step(
                run_id,
                'intent_and_scope',
                output_data={
                    'resident_id': resident_id,
                    'plan': plan,
                    'effective_question': effective_question,
                    'upper_bound': upper_bound,
                    'anchor_day': anchor_day,
                },
            )

            if clarification:
                answer = AnswerComposer().compose(
                    question=effective_question,
                    evidence=[],
                    as_of=upper_bound,
                    clarification=clarification,
                )
                repository.update_run(run_id, 'completed', result={'answer': answer, 'plan': plan})
                sample_name = (residents[0].get('form_of_address') or public_name(residents[0])) if residents else '王奶奶'
                return (
                    clarification,
                    {
                        'card_type': 'query_clarification',
                        'system_prompt_key': 'QUERY_AGENT_SYSTEM_PROMPT',
                        'run_id': run_id,
                        'awaiting_query_clarification': True,
                        'pending_question': question,
                        'quick_replies': [sample_name],
                    },
                    None,
                )

            # 1. Multi-turn Query Rewriting + Elastic Time Planning
            search_spec = self._plan_search_spec(
                question=effective_question,
                resident_profile=resident_profile,
                prior_messages=prior_messages,
                window_messages=window_messages,
                mem_block=mem_block,
                upper_bound=upper_bound,
                anchor_day=anchor_day,
            )

            # 2. Full-Layer CareMemory Hybrid Recall + Tiered Rerank + Adaptive Widening
            evidence, tool_calls, retrieval_diagnostics = self._gather_query_evidence(
                store=store,
                tools=tools,
                repository=repository,
                run_id=run_id,
                search_spec=search_spec,
                resident_id=resident_id,
                residents=residents,
                upper_bound=upper_bound,
                anchor_day=anchor_day,
                actor_id=caregiver_label,
            )

            answer = self._compose_validated_query_answer(
                question=search_spec['standalone_query'],
                evidence=evidence,
                as_of=upper_bound,
                resident_id=resident_id,
                window_messages=window_messages,
                mem_block=mem_block,
            )
            repository.update_run(
                run_id,
                'completed',
                result={
                    'answer': answer,
                    'plan': plan,
                    'search_spec': search_spec,
                    'tool_calls': tool_calls,
                    'evidence_count': len(evidence),
                    'retrieval_diagnostics': retrieval_diagnostics,
                },
            )

        resident_name = None
        if resident_id:
            for item in residents:
                if item.get('resident_id') == resident_id:
                    resident_name = item.get('form_of_address') or public_name(item)
                    break
        quick_replies = self._build_query_quick_replies(
            question=search_spec['standalone_query'],
            resident_name=resident_name,
            has_evidence=bool(evidence),
        )

        note_suffix = ''
        if working_draft and working_draft.get('status') == 'collecting':
            note_suffix = '\n\n（注：刚才未完成的护理记录草稿仍已保留，你可以继续补充并生成摘要。）'
        display_text = (answer.get('conclusion') or answer.get('answer_text') or '') + note_suffix
        return (
            display_text.strip(),
            {
                'card_type': 'query_answer',
                'system_prompt_key': 'QUERY_AGENT_SYSTEM_PROMPT',
                'run_id': run_id,
                'resident_id': resident_id,
                'query_answer': answer,
                'quick_replies': quick_replies,
                'tool_calls': tool_calls,
                'evidence_count': len(evidence),
                'retrieval_diagnostics': retrieval_diagnostics,
                'draft_preserved': bool(working_draft and working_draft.get('status') == 'collecting'),
            },
            resident_id,
        )

    @staticmethod
    def _resolve_query_horizon(store, explicit_as_of: str | None, resident_id: str | None) -> tuple[str, str]:
        """Resolve (upper_bound_date, relative_time_anchor_day).

        - When `explicit_as_of` is supplied (e.g. replay tests), honor it strictly.
        - When omitted (real-time product mode), never truncate recent confirmed records:
          `upper_bound` = max(today, latest_confirmed_record_date).
          `anchor_day` = today if latest record is within 7 days of today, else latest record date
          (so relative expressions like "最近一周/上周" work naturally on both live & historical datasets).
        """
        if explicit_as_of:
            return explicit_as_of, explicit_as_of

        today_str = latest_day()
        params: tuple[Any, ...] = (resident_id,) if resident_id else ()
        where_res = 'AND m.resident_id = ?' if resident_id else ''
        row_intake = store.execute(
            f'''SELECT MAX(substr(i.observed_at, 1, 10)) AS max_day
                FROM intakes i
                JOIN intake_mentions m ON m.observation_id = i.observation_id
                LEFT JOIN v0_nursing n ON n.observation_id = i.observation_id
                WHERE (n.observation_id IS NULL OR n.stage = 'confirmed') {where_res}''',
            params,
        ).fetchone()
        where_ev = 'WHERE resident_id = ?' if resident_id else ''
        row_ev = store.execute(
            f'SELECT MAX(substr(occurred_at, 1, 10)) AS max_day FROM events {where_ev}',
            params,
        ).fetchone()
        max_days = [d for d in (row_intake['max_day'] if row_intake else None, row_ev['max_day'] if row_ev else None) if d]
        latest_db_day = max(max_days) if max_days else today_str

        upper_bound = max(today_str, latest_db_day)
        try:
            gap = (date.fromisoformat(today_str) - date.fromisoformat(latest_db_day)).days
            anchor_day = today_str if 0 <= gap <= 7 else latest_db_day
        except ValueError:
            anchor_day = today_str
        return upper_bound, anchor_day

    def _plan_search_spec(
        self,
        *,
        question: str,
        resident_profile: dict[str, Any] | None,
        prior_messages: list[dict[str, Any]],
        window_messages: list[dict[str, Any]],
        mem_block: str,
        upper_bound: str,
        anchor_day: str,
    ) -> dict[str, Any]:
        """Rewrite multi-turn elliptical queries & parse elastic date ranges."""
        res_name = (resident_profile.get('form_of_address') or public_name(resident_profile)) if resident_profile else ''
        parsed_from, parsed_to, explicit_day, is_narrow, range_label = self._parse_chinese_date_range(
            question,
            anchor_day=anchor_day,
            upper_bound=upper_bound,
            admission_date=str((resident_profile or {}).get('admission_date') or '2026-06-01')[:10],
        )

        # Offline multi-turn ellipsis carry-over (e.g. prev: "王奶奶最近午饭吃得怎么样" -> cur: "那8月中旬呢？")
        standalone = question
        if self._is_elliptical_followup(question):
            inherited_topic = self._extract_prior_query_topic(prior_messages)
            if inherited_topic:
                standalone = f'{res_name} {inherited_topic} {question}'.strip() if res_name and res_name not in question else f'{inherited_topic} {question}'.strip()
        elif res_name and res_name not in question and any(p in question for p in ('她', '他')):
            standalone = re.sub(r'[她他]', res_name, question, count=1)

        llm_expanded: list[str] = []
        llm_facets: list[str] = []
        planner_source = 'rule'

        client = self._client()
        if client is not None:
            try:
                planner_msgs = self.window.build_llm_messages(
                    system_prompt=QUERY_PLANNER_SYSTEM_PROMPT,
                    session_memory_block=mem_block,
                    window_messages=window_messages,
                    current_user_payload=json.dumps(
                        {
                            'question': question,
                            'resident_name': res_name or None,
                            'reference_anchor_date': anchor_day,
                            'upper_bound_date': upper_bound,
                        },
                        ensure_ascii=False,
                    ),
                )
                raw = client.complete_json(planner_msgs, max_tokens=360)
                if isinstance(raw, dict):
                    if isinstance(raw.get('standalone_query'), str) and raw['standalone_query'].strip():
                        standalone = raw['standalone_query'].strip()[:200]
                        planner_source = 'llm'
                    if isinstance(raw.get('expanded_terms'), list):
                        llm_expanded = [str(x).strip() for x in raw['expanded_terms'] if isinstance(x, str) and x.strip()][:10]
                    if isinstance(raw.get('focus_facets'), list):
                        llm_facets = [str(x).strip() for x in raw['focus_facets'] if isinstance(x, str) and x.strip()]
                    # Accept LLM date range only when local regex didn't already parse an explicit date
                    if parsed_from is None and isinstance(raw.get('from_date'), str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw['from_date']):
                        parsed_from = raw['from_date']
                    if parsed_to is None and isinstance(raw.get('to_date'), str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw['to_date']):
                        parsed_to = min(raw['to_date'], upper_bound)
                    if not is_narrow and raw.get('is_explicit_narrow_date') is True:
                        is_narrow = True
            except Exception:
                pass

        # Default initial window: last 14 days ending at anchor_day (or upper_bound if newer)
        effective_to = min(parsed_to or upper_bound, upper_bound)
        if parsed_from:
            effective_from = min(parsed_from, effective_to)
        else:
            anchor_dt = date.fromisoformat(anchor_day)
            effective_from = (anchor_dt - timedelta(days=13)).isoformat()
            if effective_from > effective_to:
                effective_from = (date.fromisoformat(effective_to) - timedelta(days=13)).isoformat()

        # Infer focus facets from standalone query
        facets = set(llm_facets)
        q_intents = set(detect_intents(standalone))
        if 'explain_trend' in q_intents or any(k in standalone for k in ('变化', '趋势', '改善', '下降', '对比')):
            facets.add('trend_change')
        if 'preference' in q_intents or any(k in standalone for k in ('偏好', '喜欢', '平时', '常态', '爱好', '习惯', '档案', '行动')):
            facets.add('preference_profile')
        if 'handoff_action' in q_intents or any(k in standalone for k in ('待办', '跟进', '交班', '提醒', '任务', '注意')):
            facets.add('followup_handoff')
        if any(k in standalone for k in ('每天', '每日', '总结', '整体', '概况', '近期状态', '最近怎么样')):
            facets.add('daily_overview')
        if not facets:
            facets.add('specific_event')

        expanded_terms = expand_care_terms(standalone, extra_terms=llm_expanded)
        return {
            'raw_question': question,
            'standalone_query': standalone,
            'expanded_terms': expanded_terms,
            'from_date': effective_from,
            'to_date': effective_to,
            'explicit_day': explicit_day,
            'is_explicit_narrow_date': is_narrow,
            'range_label': range_label or f'{effective_from} ~ {effective_to}',
            'focus_facets': sorted(facets),
            'planner_source': planner_source,
        }

    @staticmethod
    def _is_elliptical_followup(question: str) -> bool:
        q = question.strip()
        if len(q) <= 12 and (q.startswith(('那', '还有', '另外', '再问', '再查')) or q.endswith(('呢？', '呢?', '呢'))):
            return True
        return False

    @staticmethod
    def _extract_prior_query_topic(prior_messages: list[dict[str, Any]]) -> str:
        """Pull core domain topic from the most recent prior user query turn for offline ellipsis carry-over."""
        for msg in reversed(prior_messages):
            if msg.get('role') == 'user' and msg.get('intent') == 'query':
                prev = str(msg.get('content') or '').strip()
                facets = detect_query_facets(prev)
                if facets:
                    topic_map = {
                        'eating': '饮食进食情况',
                        'sleep': '睡眠情况',
                        'activity': '日常活动情况',
                        'mood_social': '情绪与社交情况',
                        'preference': '个人偏好与常态',
                        'handoff': '交班待办事项',
                    }
                    return '、'.join(topic_map[f] for f in sorted(facets) if f in topic_map)
                cleaned = re.sub(r'(请问|帮我查一下|查一下|怎么样|如何|[？?，。])', '', prev).strip()
                if cleaned:
                    return cleaned[:24]
        return ''

    @staticmethod
    def _parse_chinese_date_range(
        question: str,
        *,
        anchor_day: str,
        upper_bound: str,
        admission_date: str = '2026-06-01',
    ) -> tuple[str | None, str | None, str | None, bool, str | None]:
        """Parse explicit or elastic Chinese date ranges -> (from_date, to_date, explicit_day, is_narrow, label)."""
        anchor_dt = date.fromisoformat(anchor_day)
        year = anchor_dt.year

        # 1. Explicit date range: "8月10日到8月20日" / "2026-08-10至2026-08-20"
        m_iso_range = re.search(r'(202\d-\d{2}-\d{2})\s*[到至\-~]\s*(202\d-\d{2}-\d{2})', question)
        if m_iso_range:
            d1, d2 = sorted((m_iso_range.group(1), m_iso_range.group(2)))
            d2 = min(d2, upper_bound)
            return d1, d2, None, True, f'{d1} ~ {d2}'

        m_md_range = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?\s*[到至\-~]\s*(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*[日号]?', question)
        if m_md_range:
            m1, d1 = int(m_md_range.group(1)), int(m_md_range.group(2))
            m2 = int(m_md_range.group(3)) if m_md_range.group(3) else m1
            d2 = int(m_md_range.group(4))
            try:
                s1, s2 = sorted((date(year, m1, d1).isoformat(), date(year, m2, d2).isoformat()))
                s2 = min(s2, upper_bound)
                return s1, s2, None, True, f'{s1} ~ {s2}'
            except ValueError:
                pass

        # 2. Single explicit date: YYYY-MM-DD or X月X日
        iso_match = re.search(r'(202\d-\d{2}-\d{2})', question)
        if iso_match:
            day = iso_match.group(1)
            if day <= upper_bound:
                return (date.fromisoformat(day) - timedelta(days=1)).isoformat(), min((date.fromisoformat(day) + timedelta(days=1)).isoformat(), upper_bound), day, True, day

        md_match = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?', question)
        if md_match:
            m, d = int(md_match.group(1)), int(md_match.group(2))
            try:
                day = date(year, m, d).isoformat()
                if day <= upper_bound:
                    return (date.fromisoformat(day) - timedelta(days=1)).isoformat(), min((date.fromisoformat(day) + timedelta(days=1)).isoformat(), upper_bound), day, True, day
            except ValueError:
                pass

        # 3. X月初 / X月中旬 / X月底
        m_part = re.search(r'(\d{1,2})\s*月\s*(初|上旬|中旬|下旬|底)', question)
        if m_part:
            m = int(m_part.group(1))
            part = m_part.group(2)
            try:
                if part in {'初', '上旬'}:
                    s1, s2 = date(year, m, 1).isoformat(), date(year, m, 10).isoformat()
                elif part == '中旬':
                    s1, s2 = date(year, m, 11).isoformat(), date(year, m, 20).isoformat()
                else:
                    next_m = date(year + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
                    s1, s2 = date(year, m, 21).isoformat(), (next_m - timedelta(days=1)).isoformat()
                s2 = min(s2, upper_bound)
                if s1 <= s2:
                    return s1, s2, None, True, f'{m}月{part}（{s1}~{s2}）'
            except ValueError:
                pass

        # 4. Relative expressions
        if any(k in question for k in ('全部历史', '所有记录', '入驻以来', '入院以来', '刚入院', '最早')):
            return admission_date, upper_bound, None, False, f'全量历史（{admission_date}~{upper_bound}）'
        if '昨天' in question or '昨日' in question:
            d = (anchor_dt - timedelta(days=1)).isoformat()
            return d, min(d, upper_bound), d, True, f'昨天（{d}）'
        if '前天' in question:
            d = (anchor_dt - timedelta(days=2)).isoformat()
            return d, min(d, upper_bound), d, True, f'前天（{d}）'
        if '上周' in question:
            # 7 to 13 days before anchor_day
            s1 = (anchor_dt - timedelta(days=13)).isoformat()
            s2 = min((anchor_dt - timedelta(days=7)).isoformat(), upper_bound)
            return s1, s2, None, False, f'上周（{s1}~{s2}）'
        m_recent_days = re.search(r'(?:最近|近)\s*(\d{1,2}|[一二三四五六七八九十两半]+)\s*(天|周|星期|个月)', question)
        if m_recent_days:
            num_raw, unit = m_recent_days.group(1), m_recent_days.group(2)
            zh_nums = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10, '半': 15}
            n = int(num_raw) if num_raw.isdigit() else zh_nums.get(num_raw, 7)
            days = n * 7 if unit in {'周', '星期'} else (n * 30 if unit == '个月' else n)
            days = max(1, min(days, 90))
            s1 = (anchor_dt - timedelta(days=days - 1)).isoformat()
            return s1, upper_bound, None, False, f'近{days}天（{s1}~{upper_bound}）'

        return None, None, None, False, None

    def _resolve_query_resident(
        self,
        question: str,
        session: dict[str, Any],
        residents: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        direct = self._match_residents_all(question, residents)
        if direct:
            return direct, []
        unknown = self._extract_unknown_elder_mentions(question, residents)
        if unknown:
            return [], unknown
        active_id = session.get('active_resident_id')
        if active_id:
            found = [r for r in residents if r['resident_id'] == active_id]
            if found:
                return found, []
        return [], []

    def _gather_query_evidence(
        self,
        *,
        store,
        tools: CareMemoryTools,
        repository: AgentRepository,
        run_id: str,
        search_spec: dict[str, Any],
        resident_id: str | None,
        residents: list[dict[str, Any]],
        upper_bound: str,
        anchor_day: str,
        actor_id: str,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        standalone_query = search_spec['standalone_query']
        expanded_terms = search_spec['expanded_terms']
        from_date = search_spec['from_date']
        to_date = min(search_spec['to_date'], upper_bound)
        explicit_day = search_spec['explicit_day']
        focus_facets = search_spec['focus_facets']
        calls: list[dict[str, Any]] = []

        def call_tool(name: str, args: dict[str, Any], fn) -> list[dict[str, Any]]:
            rows = fn()
            res_list = rows if isinstance(rows, list) else [rows]
            calls.append({'tool': name, 'arguments': args, 'result_count': len(res_list)})
            repository.record_tool_call(run_id, name, f'read:{len(calls)}:{name}', args, {'result': res_list})
            return res_list

        def collect_pool(win_from: str, win_to: str) -> list[dict[str, Any]]:
            pool: list[dict[str, Any]] = []
            if resident_id:
                # 1. CareMemory formal events
                pool.extend(call_tool(
                    'search_resident_events',
                    {'resident_id': resident_id, 'query': standalone_query, 'from_date': win_from, 'as_of': win_to, 'actor_id': actor_id},
                    lambda: tools.search_resident_events(resident_id, query=standalone_query, from_date=win_from, as_of=win_to, limit=25),
                ))
                # 2. CareMemory daily_states + signals
                pool.extend(call_tool(
                    'search_resident_daily_states',
                    {'resident_id': resident_id, 'query': standalone_query, 'from_date': win_from, 'as_of': win_to, 'actor_id': actor_id},
                    lambda: tools.search_resident_daily_states(resident_id, query=standalone_query, from_date=win_from, as_of=win_to, limit=14),
                ))
                # 3. CareMemory facts (confirmed + candidate)
                pool.extend(call_tool(
                    'get_resident_facts',
                    {'resident_id': resident_id, 'query': standalone_query, 'as_of': win_to, 'actor_id': actor_id},
                    lambda: tools.get_resident_facts(resident_id, query=standalone_query, as_of=win_to, statuses=('confirmed', 'candidate'), limit=16),
                ))
                # 4. CareMemory trends
                pool.extend(call_tool(
                    'get_resident_trends',
                    {'resident_id': resident_id, 'query': standalone_query, 'as_of': win_to, 'actor_id': actor_id},
                    lambda: tools.get_resident_trends(resident_id, query=standalone_query, as_of=win_to, limit=10),
                ))
            # 5. Open follow-ups (always fetch for global followup queries or when resident_id is present)
            pool.extend(call_tool(
                'get_open_followups',
                {'resident_id': resident_id, 'as_of': win_to, 'actor_id': actor_id},
                lambda: tools.get_open_followups(resident_id=resident_id, as_of=win_to, limit=10),
            ))

            if resident_id:
                # 6. Confirmed historical intakes + published v0_nursing_summaries (lineage-deduped against events)
                covered_obs_ids = {
                    obs_id
                    for item in pool
                    if item.get('kind') == 'event'
                    for obs_id in (item.get('source_ids') or item.get('source_observation_ids') or [])
                }
                intake_evidence = self._load_confirmed_intakes_and_summaries(
                    store,
                    resident_id=resident_id,
                    from_date=win_from,
                    to_date=win_to,
                    exclude_obs_ids=covered_obs_ids,
                )
                if intake_evidence:
                    calls.append({
                        'tool': 'search_historical_intakes_and_summaries',
                        'arguments': {'resident_id': resident_id, 'from_date': win_from, 'to_date': win_to},
                        'result_count': len(intake_evidence),
                    })
                    pool.extend(intake_evidence)

                # 7. Resident profile baseline (preferences / usual / mobility)
                profile = next((r for r in residents if r['resident_id'] == resident_id), None)
                if profile:
                    prof_ev = self._profile_evidence_items(profile, as_of=win_to, query=standalone_query)
                    if prof_ev:
                        calls.append({
                            'tool': 'get_resident_profile_baseline',
                            'arguments': {'resident_id': resident_id},
                            'result_count': len(prof_ev),
                        })
                        pool.extend(prof_ev)
            return pool

        # Pass 1: initial planned time window
        pool_1 = collect_pool(from_date, to_date)
        selected, diag = rerank_and_select_evidence(
            pool_1,
            store=store,
            embedder=self.embedder,
            standalone_query=standalone_query,
            expanded_terms=expanded_terms,
            anchor_day=anchor_day,
            explicit_day=explicit_day,
            focus_facets=focus_facets,
            top_k=14,
        )

        # Pass 2: Adaptive History Widening when not locked to a narrow date and episodic relevance is thin
        widened = False
        effective_from_final = from_date
        if resident_id and not search_spec['is_explicit_narrow_date']:
            profile = next((r for r in residents if r['resident_id'] == resident_id), None)
            earliest = str((profile or {}).get('admission_date') or '2026-06-01')[:10]
            need_widen = (
                from_date > earliest
                and (
                    diag['relevant_episodic_hits'] < 2
                    or diag.get('top_primary_coverage', 1.0) < 0.45
                    or (diag['top_episodic_bm25'] < 0.8 and (diag['top_episodic_dense'] or 0.0) < 0.55)
                )
            )
            if need_widen:
                pool_2 = collect_pool(earliest, upper_bound)
                if len(pool_2) > len(pool_1):
                    selected_2, diag_2 = rerank_and_select_evidence(
                        pool_2,
                        store=store,
                        embedder=self.embedder,
                        standalone_query=standalone_query,
                        expanded_terms=expanded_terms,
                        anchor_day=anchor_day,
                        explicit_day=explicit_day,
                        focus_facets=focus_facets,
                        top_k=14,
                    )
                    if selected_2:
                        selected, diag = selected_2, diag_2
                        widened = True
                        effective_from_final = earliest

        diagnostics = {
            **diag,
            'standalone_query': standalone_query,
            'expanded_terms': expanded_terms[:8],
            'from_date': effective_from_final,
            'to_date': upper_bound if widened else to_date,
            'widened_window': widened,
            'planner_source': search_spec['planner_source'],
            'focus_facets': focus_facets,
        }
        return selected, calls, diagnostics

    @staticmethod
    def _load_confirmed_intakes_and_summaries(
        store,
        *,
        resident_id: str,
        from_date: str,
        to_date: str,
        exclude_obs_ids: set[str],
    ) -> list[dict[str, Any]]:
        """Load confirmed intakes & published v0_nursing_summaries within [from_date, to_date].

        Strictly excludes unconfirmed interactive v0_nursing drafts.
        """
        rows = store.execute(
            '''SELECT i.observation_id, i.observed_at, i.note,
                      COALESCE(m.note_slice, i.note) AS slice_text,
                      s.summary_json
               FROM intakes i
               JOIN intake_mentions m ON m.observation_id = i.observation_id AND m.resident_id = ?
               LEFT JOIN v0_nursing n ON n.observation_id = i.observation_id
               LEFT JOIN v0_nursing_summaries s ON s.observation_id = i.observation_id
               WHERE substr(i.observed_at, 1, 10) >= ?
                 AND substr(i.observed_at, 1, 10) <= ?
                 AND (n.observation_id IS NULL OR n.stage = 'confirmed')
               ORDER BY i.observed_at DESC''',
            (resident_id, from_date, to_date),
        ).fetchall()

        out: list[dict[str, Any]] = []
        for r in rows:
            obs_id = r['observation_id']
            if obs_id in exclude_obs_ids:
                continue
            day = str(r['observed_at'])[:10]
            excerpt = str(r['slice_text'] or r['note']).strip()
            summary_bits: list[str] = []
            if r['summary_json']:
                try:
                    sj = json.loads(r['summary_json'])
                    if isinstance(sj, dict):
                        if sj.get('status_text'):
                            summary_bits.append(str(sj['status_text']).strip())
                        for ch in (sj.get('key_changes') or [])[:2]:
                            if str(ch).strip():
                                summary_bits.append(f'变化：{str(ch).strip()}')
                        for pd in (sj.get('pending') or [])[:2]:
                            if str(pd).strip():
                                summary_bits.append(f'待跟进：{str(pd).strip()}')
                except Exception:
                    pass
            if summary_bits:
                content = f'[{day} 交班摘要] ' + '；'.join(summary_bits) + f'（原文：{excerpt[:140]}）'
                eid = f'summary:{obs_id}'
            else:
                content = f'[{day} 交班记录] {excerpt}'
                eid = f'intake:{obs_id}'
            out.append({
                'evidence_id': eid,
                'resident_id': resident_id,
                'kind': 'observed_change',
                'status': 'confirmed',
                'occurred_at': r['observed_at'],
                'content': content,
                'source_excerpt': excerpt,
                'source_ids': [obs_id],
                'evidence_links': [],
            })
        return out

    @staticmethod
    def _profile_evidence_items(profile: dict[str, Any], *, as_of: str, query: str) -> list[dict[str, Any]]:
        rid = profile['resident_id']
        adm = str(profile.get('admission_date') or '2026-06-01')[:10]
        valid_date = adm if adm <= as_of else as_of
        items: list[dict[str, Any]] = []
        prefs = profile.get('preferences') or []
        if prefs:
            pref_text = '个人偏好：' + '；'.join(str(p) for p in prefs)
            items.append({
                'evidence_id': f'profile:{rid}:preferences',
                'resident_id': rid,
                'kind': 'fact',
                'status': 'confirmed',
                'occurred_at': valid_date,
                'content': pref_text,
                'source_excerpt': pref_text,
                'source_ids': ['resident_profile'],
                'evidence_links': [],
            })
        usual = profile.get('usual') or {}
        if isinstance(usual, dict) and usual:
            usual_bits = [v for v in usual.values() if isinstance(v, str) and v.strip()]
            if usual_bits:
                usual_text = '日常常态：' + ' '.join(usual_bits)
                items.append({
                    'evidence_id': f'profile:{rid}:usual',
                    'resident_id': rid,
                    'kind': 'fact',
                    'status': 'confirmed',
                    'occurred_at': valid_date,
                    'content': usual_text,
                    'source_excerpt': usual_text,
                    'source_ids': ['resident_profile'],
                    'evidence_links': [],
                })
        mobility = str(profile.get('mobility') or '').strip()
        if mobility:
            mob_text = f'行动常态：{mobility}'
            items.append({
                'evidence_id': f'profile:{rid}:mobility',
                'resident_id': rid,
                'kind': 'fact',
                'status': 'confirmed',
                'occurred_at': valid_date,
                'content': mob_text,
                'source_excerpt': mob_text,
                'source_ids': ['resident_profile'],
                'evidence_links': [],
            })
        return items

    def _compose_validated_query_answer(
        self,
        *,
        question: str,
        evidence: list[dict[str, Any]],
        as_of: str,
        resident_id: str | None,
        window_messages: list[dict[str, Any]],
        mem_block: str,
    ) -> dict[str, Any]:
        if not evidence:
            return safe_fallback('暂未检索到与该问题直接相关的照护记录，你可以换个时间范围或关键词再试。')

        client = self._client()
        if client is not None:
            repair_feedback: list[dict[str, Any]] = []
            for _attempt in range(2):
                payload = {
                    'question': question,
                    'as_of': as_of,
                    'evidence': [
                        {
                            'evidence_id': e['evidence_id'],
                            'kind': e.get('kind'),
                            'status': e.get('status'),
                            'occurred_at': e.get('occurred_at'),
                            'content': e.get('content'),
                            'source_excerpt': e.get('source_excerpt'),
                        }
                        for e in evidence
                    ],
                    'repair_feedback': repair_feedback,
                }
                msgs = self.window.build_llm_messages(
                    system_prompt=QUERY_AGENT_SYSTEM_PROMPT,
                    session_memory_block=mem_block,
                    window_messages=window_messages,
                    current_user_payload=json.dumps(payload, ensure_ascii=False),
                )
                try:
                    raw = client.complete_json(msgs, max_tokens=1400)
                    candidate = normalize_answer(raw, evidence)
                    rule_check = validate_rule_answer(candidate, evidence=evidence, as_of=as_of, resident_id=resident_id)
                    safety_check = medical_safety_guard.check(
                        candidate.get('answer_text'),
                        candidate.get('conclusion'),
                        candidate.get('claims'),
                        candidate.get('suggestions'),
                        mode='read',
                    )
                    if rule_check['valid'] and safety_check.allowed:
                        if not candidate.get('conclusion'):
                            candidate['conclusion'] = re.sub(r'\s*\[C\d+\]', '', candidate['answer_text']).splitlines()[0][:180]
                        return self._polish_query_answer(candidate, evidence, deterministic=False)
                    repair_feedback = list(rule_check.get('findings') or [])
                    if not safety_check.allowed:
                        repair_feedback.append({
                            'code': 'MEDICAL_SAFETY',
                            'message': safety_check.repair_instruction or '请删除医疗诊断或用药表述，仅保留可观察事实。',
                        })
                except Exception:
                    break

        # Deterministic grounded composer fallback (always passes evidence & safety checks)
        fallback = AnswerComposer._deterministic(evidence)
        polished = self._polish_query_answer(fallback, evidence, deterministic=True)
        safety = medical_safety_guard.check(
            polished.get('answer_text'),
            polished.get('conclusion'),
            polished.get('suggestions'),
            mode='read',
        )
        if not safety.allowed:
            return safe_fallback()
        return polished

    @staticmethod
    def _strip_machine_prefixes(text: str) -> str:
        cleaned = re.sub(r'\s*\[C\d+\]', '', str(text or '')).strip()
        cleaned = re.sub(r'^(?:\[\d{4}-\d{2}-\d{2}[^\]]*\]\s*)+', '', cleaned).strip()
        return cleaned

    @staticmethod
    def _format_short_cn_date(value: str | None) -> str:
        m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', str(value or '').strip())
        if not m:
            return ''
        return f'{int(m.group(2))}月{int(m.group(3))}日'

    @classmethod
    def _polish_query_answer(
        cls,
        answer: dict[str, Any],
        evidence: list[dict[str, Any]],
        *,
        deterministic: bool = False,
    ) -> dict[str, Any]:
        boilerplate = {
            '请结合后续可观察记录继续核实。',
            '请结合后续可观察记录继续核实',
            '请继续观察。',
            '请继续观察',
            '暂无建议。',
            '暂无建议',
        }
        polished = dict(answer)
        polished['suggestions'] = [
            s.strip()
            for s in (answer.get('suggestions') or [])
            if isinstance(s, str) and s.strip() and s.strip() not in boilerplate
        ][:3]

        if not deterministic:
            conc = cls._strip_machine_prefixes(answer.get('conclusion') or '')
            if conc:
                polished['conclusion'] = conc
            return polished

        claims = list(answer.get('claims') or [])
        if not claims:
            return polished

        dated_items: list[tuple[str, str]] = []
        for c in claims:
            refs = c.get('evidence_refs') or []
            occ = str((refs[0].get('occurred_at') if refs else '') or '')
            day = occ[:10] if re.match(r'^\d{4}-\d{2}-\d{2}', occ) else ''
            clean_text = cls._strip_machine_prefixes(c.get('text') or '')
            if clean_text:
                dated_items.append((day, clean_text))

        if not dated_items:
            return polished

        valid_days = sorted({d for d, _ in dated_items if d})
        dated_only = [(d, t) for d, t in dated_items if d]
        latest_day_str, latest_text = (
            max(dated_only, key=lambda pair: pair[0]) if dated_only else ('', dated_items[0][1])
        )
        total = len(claims)
        if len(valid_days) >= 2 and total >= 2:
            start_cn = cls._format_short_cn_date(valid_days[0])
            end_cn = cls._format_short_cn_date(valid_days[-1])
            latest_cn = cls._format_short_cn_date(latest_day_str)
            polished['conclusion'] = (
                f'共查到 {start_cn} 至 {end_cn} 的 {total} 条相关记录。'
                f'最近一次（{latest_cn}）：{latest_text}'
            )
        elif latest_day_str:
            latest_cn = cls._format_short_cn_date(latest_day_str)
            if total >= 2:
                polished['conclusion'] = f'共查到 {total} 条相关记录，最近一次（{latest_cn}）：{latest_text}'
            else:
                polished['conclusion'] = f'{latest_cn}的记录显示：{latest_text}'
        else:
            polished['conclusion'] = latest_text
        return polished

    @staticmethod
    def _build_query_quick_replies(
        *,
        question: str,
        resident_name: str | None,
        has_evidence: bool,
    ) -> list[str]:
        who = resident_name or '她'
        if not has_evidence:
            return [f'{who}最近有哪些交班记录？', f'{who}平时有什么偏好和常态？']

        q = str(question or '')
        candidates: list[str] = []
        if not any(k in q for k in ('吃', '饭', '餐', '胃口', '食', '饮水', '喝水')):
            candidates.append(f'{who}最近吃饭怎么样？')
        if not any(k in q for k in ('睡', '夜醒', '精神', '情绪', '心情')):
            candidates.append(f'{who}最近睡眠和情绪呢？')
        if not any(k in q for k in ('活动', '散步', '园艺', '走路', '锻炼')):
            candidates.append(f'{who}最近愿意参加活动吗？')
        if not any(k in q for k in ('待办', '跟进', '交班重点', '提醒')):
            candidates.append(f'{who}有哪些待跟进事项？')
        return candidates[:3]

    # --------------------------------------------------------- Record Branch
    def _handle_record(
        self,
        *,
        user_text: str,
        combined_text: str,
        media_items: list[dict[str, Any]],
        capture_id: str | None,
        media_notes: dict[str, Any],
        finalize_intent: bool,
        as_of: str,
        caregiver_label: str,
        session: dict[str, Any],
        window_messages: list[dict[str, Any]],
        mem_block: str,
        residents: list[dict[str, Any]],
        working_draft: dict[str, Any] | None,
    ) -> tuple[str, dict[str, Any], dict[str, Any] | None, str | None]:
        draft = working_draft if (working_draft and working_draft.get('status') == 'collecting') else {
            'draft_id': str(uuid.uuid4()),
            'status': 'collecting',
            'raw_turns': [],
            'slots': {
                'resident_id': None,
                'resident_name': None,
                'observed_at': None,
                'time_expression': None,
                'time_label': None,
                'core_observation': None,
            },
            'clarify_rounds': 0,
            'capture_id': None,
            'media_notes': {},
            'media_preview': [],
        }

        # Attach multimodal capture bundle to working draft until finalized
        if capture_id:
            draft['capture_id'] = capture_id
        if media_notes:
            merged_notes = dict(draft.get('media_notes') or {})
            merged_notes.update(media_notes)
            draft['media_notes'] = merged_notes
        if media_items:
            existing_mids = {m['media_id'] for m in (draft.get('media_preview') or [])}
            draft.setdefault('media_preview', []).extend(m for m in media_items if m['media_id'] not in existing_mids)

        is_pure_finalize_cmd = finalize_intent and any(p in combined_text for p in _FINALIZE_PHRASES) and len(combined_text) <= 16
        if combined_text and not is_pure_finalize_cmd:
            draft['raw_turns'].append(combined_text)

        slots = draft['slots']

        # 1. Deterministic Resident Slot Resolution (Current Turn -> Existing Draft -> Session Active Resident)
        explicit_matches = self._match_residents_all(combined_text, residents) if combined_text else []
        unknown_names = self._extract_unknown_elder_mentions(combined_text, residents) if combined_text else []

        if len(explicit_matches) == 1:
            res = explicit_matches[0]
            slots['resident_id'] = res['resident_id']
            slots['resident_name'] = res.get('form_of_address') or public_name(res)
        elif not slots.get('resident_id') and not unknown_names and session.get('active_resident_id'):
            # Inherit resident from prior turns in the SAME session
            prior_res = next((r for r in residents if r['resident_id'] == session['active_resident_id']), None)
            if prior_res:
                slots['resident_id'] = prior_res['resident_id']
                slots['resident_name'] = prior_res.get('form_of_address') or public_name(prior_res)

        # 2. Deterministic Time Slot Resolution
        parsed_time = extract_time_slot(combined_text, as_of) if combined_text else None
        if parsed_time:
            slots['observed_at'] = parsed_time['observed_at']
            slots['time_expression'] = parsed_time['time_expression']
            slots['time_label'] = parsed_time['time_label']

        # 3. Core Observation Extraction across accumulated turns
        all_aliases = [alias for r in residents for alias in roster_aliases(r)]
        substantive_parts = []
        for turn_txt in draft['raw_turns']:
            t_slot = extract_time_slot(turn_txt, as_of)
            rem = _strip_slot_filler(turn_txt, all_aliases, t_slot['time_expression'] if t_slot else None)
            if len(rem) >= 2:
                substantive_parts.append(turn_txt)
        if substantive_parts:
            slots['core_observation'] = '；'.join(substantive_parts)[:600]

        resident_profile = next((r for r in residents if r['resident_id'] == slots.get('resident_id')), None)

        # 4. Run RECORD_AGENT_SYSTEM_PROMPT when LLM client is configured (grounded by hard-slot rules)
        llm_record = self._run_record_llm(
            combined_text=combined_text,
            as_of=as_of,
            draft=draft,
            resident_profile=resident_profile,
            residents=residents,
            window_messages=window_messages,
            mem_block=mem_block,
        )
        if llm_record:
            llm_slots = llm_record.get('slots') if isinstance(llm_record.get('slots'), dict) else {}
            # Allow LLM time normalization ONLY if time_expression actually appears in caregiver text!
            if not slots.get('observed_at'):
                t_expr = str(llm_slots.get('time_expression') or '').strip()
                norm_t = str(llm_slots.get('normalized_time') or '').strip()
                if t_expr and t_expr in combined_text and re.fullmatch(r'\d{1,2}:\d{2}', norm_t):
                    h, m = (int(x) for x in norm_t.split(':'))
                    offset = -1 if llm_slots.get('day_offset') == -1 else 0
                    iso = _clamp_observed_iso(as_of, h, m, offset)
                    slots['observed_at'] = iso
                    slots['time_expression'] = t_expr
                    slots['time_label'] = iso[11:16]
            if not slots.get('core_observation') and isinstance(llm_slots.get('core_observation'), str) and llm_slots['core_observation'].strip():
                # Verify it wasn't just a bare name/time turn
                if substantive_parts:
                    slots['core_observation'] = llm_slots['core_observation'].strip()[:600]

        # 5. Evaluate Missing Hard Slots vs Contextual Richness
        missing_slots: list[str] = []
        if unknown_names and not slots.get('resident_id'):
            missing_slots.append('resident_unknown')
        elif not slots.get('resident_id'):
            missing_slots.append('resident')
        if not slots.get('observed_at'):
            missing_slots.append('time')
        if not slots.get('core_observation'):
            missing_slots.append('core_observation')

        if missing_slots:
            reply_text, quick_replies = self._build_missing_slots_prompt(
                missing_slots=missing_slots,
                unknown_names=unknown_names,
                slots=slots,
                residents=residents,
                resident_profile=resident_profile,
                llm_record=llm_record,
            )
            return (
                reply_text,
                {
                    'card_type': 'record_clarification',
                    'system_prompt_key': 'RECORD_AGENT_SYSTEM_PROMPT',
                    'missing_slots': missing_slots,
                    'slots': dict(slots),
                    'can_finalize_now': False,
                    'quick_replies': quick_replies,
                },
                draft,
                slots.get('resident_id'),
            )

        # Hard slots are complete! Check contextual richness (bounded to max 1 round unless finalize_intent)
        is_rich = self._is_context_rich(draft['raw_turns'], llm_record=llm_record)
        if not finalize_intent and int(draft.get('clarify_rounds') or 0) < 1 and not is_rich:
            draft['clarify_rounds'] = int(draft.get('clarify_rounds') or 0) + 1
            reply_text, quick_replies = self._build_richness_followup(
                draft=draft,
                resident_profile=resident_profile,
                llm_record=llm_record,
            )
            return (
                reply_text,
                {
                    'card_type': 'record_clarification',
                    'system_prompt_key': 'RECORD_AGENT_SYSTEM_PROMPT',
                    'missing_slots': [],
                    'richness_Prompted': True,
                    'slots': dict(slots),
                    'can_finalize_now': True,
                    'quick_replies': quick_replies,
                },
                draft,
                slots.get('resident_id'),
            )

        # 6. All hard slots complete AND (context rich OR 1 round completed OR user requested finalize) -> Create Draft & Summary Card!
        obs_row = self._finalize_to_nursing_record(
            draft=draft,
            caregiver_label=caregiver_label,
            resident_profile=resident_profile,
        )
        res_name = slots.get('resident_name') or '长者'
        time_lbl = slots.get('time_label') or obs_row['observed_at'][11:16]
        reply_text = f'已为你整理好{res_name}（{time_lbl}）的照护记录草稿与交班摘要，核对无误后点击下方「发布到历史护理记录」即可正式入库。'
        return (
            reply_text,
            {
                'card_type': 'handoff_draft',
                'system_prompt_key': 'RECORD_AGENT_SYSTEM_PROMPT',
                'observation_id': obs_row['observation_id'],
                'slots': dict(slots),
                'can_finalize_now': False,
            },
            None,  # Clear working_draft once finalized into a durable v0_nursing draft card!
            slots.get('resident_id'),
        )

    def _run_record_llm(
        self,
        *,
        combined_text: str,
        as_of: str,
        draft: dict[str, Any],
        resident_profile: dict[str, Any] | None,
        residents: list[dict[str, Any]],
        window_messages: list[dict[str, Any]],
        mem_block: str,
    ) -> dict[str, Any] | None:
        client = self._client()
        if client is None or not combined_text:
            return None
        baseline_info = None
        target = resident_profile or (residents[0] if len(residents) == 1 else None)
        if target:
            baseline_info = {
                'resident_name': target.get('form_of_address') or public_name(target),
                'full_name': target.get('full_name'),
                'mobility': target.get('mobility'),
                'preferences': target.get('preferences') or [],
                'usual': target.get('usual') or {},
            }
        prompt_with_baseline = RECORD_AGENT_SYSTEM_PROMPT + '\n\n<resident_baseline>\n' + json.dumps(
            {
                'roster': [
                    {'resident_id': r['resident_id'], 'display_name': r.get('form_of_address') or public_name(r), 'full_name': r.get('full_name')}
                    for r in residents
                ],
                'baseline': baseline_info,
            },
            ensure_ascii=False,
        ) + '\n</resident_baseline>'
        msgs = self.window.build_llm_messages(
            system_prompt=prompt_with_baseline,
            session_memory_block=mem_block,
            window_messages=window_messages,
            current_user_payload=json.dumps(
                {
                    'as_of': as_of,
                    'current_input': combined_text,
                    'current_slots': draft.get('slots'),
                    'accumulated_turns': draft.get('raw_turns'),
                    'clarify_rounds': draft.get('clarify_rounds', 0),
                },
                ensure_ascii=False,
            ),
        )
        try:
            res = client.complete_json(msgs, max_tokens=500)
            return res if isinstance(res, dict) else None
        except Exception:
            return None

    @staticmethod
    def _build_missing_slots_prompt(
        *,
        missing_slots: list[str],
        unknown_names: list[str],
        slots: dict[str, Any],
        residents: list[dict[str, Any]],
        resident_profile: dict[str, Any] | None,
        llm_record: dict[str, Any] | None,
    ) -> tuple[str, list[str]]:
        sample_res = (residents[0].get('form_of_address') or public_name(residents[0])) if residents else '王奶奶'
        quick: list[str] = []

        if 'resident_unknown' in missing_slots:
            roster_str = '、'.join(f"{r.get('form_of_address') or public_name(r)}（{r.get('full_name')}）" for r in residents[:4])
            msg = f"收到记录内容，但名册中暂未找到「{'、'.join(unknown_names)}」。当前在院档案为：{roster_str}——请问这条观察对应哪位长者"
            if 'time' in missing_slots:
                msg += '，以及大概是什么时间发生的？'
                quick = [f'{sample_res}，刚才', f'{sample_res}，今天上午']
            else:
                msg += '？'
                quick = [sample_res]
            return msg, quick

        # Use LLM natural reply if it properly asks about the missing items without pretending it's saved
        if llm_record and isinstance(llm_record.get('reply_text'), str) and llm_record['reply_text'].strip():
            llm_reply = llm_record['reply_text'].strip()
            asks_who_ok = ('resident' not in missing_slots) or any(k in llm_reply for k in ('哪位', '谁', '长者', '老人', sample_res))
            asks_time_ok = ('time' not in missing_slots) or any(k in llm_reply for k in ('时间', '几点', '什么时候', '何时', '上午', '下午', '刚才'))
            asks_obs_ok = ('core_observation' not in missing_slots) or any(k in llm_reply for k in ('观察', '情况', '具体', '什么'))
            if asks_who_ok and asks_time_ok and asks_obs_ok:
                llm_q = [str(x).strip()[:30] for x in (llm_record.get('quick_replies') or []) if isinstance(x, str) and x.strip()][:3]
                if llm_q:
                    return llm_reply, llm_q

        obs_preview = (slots.get('core_observation') or '').strip()
        prefix = f'已记下「{obs_preview[:36]}{"…" if len(obs_preview) > 36 else ""}」。' if obs_preview else '好的，准备为你登记照护观察。'

        if 'resident' in missing_slots and 'time' in missing_slots:
            reply = f'{prefix}请问这是哪位长者（如{sample_res}）、大概什么时间的观察？如果有当时的精神或情绪表现也可以顺带告诉我~'
            quick = [f'{sample_res}，刚才', f'{sample_res}，今天上午10点', f'{sample_res}，午饭后']
        elif 'resident' in missing_slots:
            t_lbl = slots.get('time_expression') or slots.get('time_label') or ''
            reply = f'{prefix}时间已记为{t_lbl}，请问这条记录是关于哪位长者的（如{sample_res}）？'
            quick = [sample_res]
        elif 'time' in missing_slots:
            r_name = slots.get('resident_name') or sample_res
            detail_hint = NursingAgentService._contextual_hint_phrase(obs_preview, resident_profile)
            reply = f'{prefix}请问观察{r_name}大概是什么时间（例如刚才、上午10点或午饭后）？{detail_hint}'
            quick = ['刚才，状态平稳', '今天上午10点', '今天午饭后']
        else:
            r_name = slots.get('resident_name') or sample_res
            t_lbl = slots.get('time_expression') or slots.get('time_label') or '刚才'
            reply = f'好的，记录{r_name}（{t_lbl}）的观察——请告诉我具体观察到了哪些活动、进食、睡眠或情绪表现？'
            quick = ['主动去看薄荷，情绪愉快，喝水约200ml', '散步15分钟后说有点累，已回房休息']
        return reply, quick

    @staticmethod
    def _contextual_hint_phrase(obs_text: str, resident_profile: dict[str, Any] | None) -> str:
        if not obs_text:
            return ''
        if any(k in obs_text for k in ('吃', '饭', '胃口', '食')) and not re.search(r'\d+|几成|[一二三四五六七八九十]成|半份', obs_text):
            return '顺便问一下大概吃了几成、饭后精神怎样？'
        if any(k in obs_text for k in ('累', '酸', '散步', '活动')) and '休息' not in obs_text:
            return '另外休息后状态缓解了吗？'
        return ''

    @staticmethod
    def _is_context_rich(raw_turns: list[str], *, llm_record: dict[str, Any] | None = None) -> bool:
        joined = '；'.join(raw_turns)
        # Count distinct informative facets in the caregiver's description
        facets = 0
        if re.search(r'\d+\s*(?:毫升|ml|ML|分钟|成|%|次|小时|步|口|碗|杯)|[一二三四五六七八九]成|半份|半小时', joined):
            facets += 1
        if any(k in joined for k in ('情绪', '愉快', '开心', '平稳', '精神', '低落', '烦躁', '愿意', '主动', '不想')):
            facets += 1
        if any(k in joined for k in ('回房', '休息', '缓解', '好转', '喝水', '温水', '陪同', '搀扶', '助行器', '轮椅', '观察')):
            facets += 1
        if any(k in joined for k in ('薄荷', '茉莉', '粤曲', '粤剧', '聊天', '通话', '散步', '午饭', '早饭', '晚饭')):
            facets += 1

        if llm_record and llm_record.get('context_richness') in {'rich', 'thin'}:
            if llm_record['context_richness'] == 'rich' and (facets >= 2 or len(joined) >= 22):
                return True
            if llm_record['context_richness'] == 'thin' and facets < 3:
                return False

        return facets >= 3 or (facets >= 2 and len(joined) >= 24)

    @staticmethod
    def _build_richness_followup(
        *,
        draft: dict[str, Any],
        resident_profile: dict[str, Any] | None,
        llm_record: dict[str, Any] | None,
    ) -> tuple[str, list[str]]:
        if llm_record and isinstance(llm_record.get('reply_text'), str) and llm_record['reply_text'].strip():
            reply = llm_record['reply_text'].strip()
            if '?' in reply or '？' in reply:
                q_list = [str(x).strip()[:30] for x in (llm_record.get('quick_replies') or []) if isinstance(x, str) and x.strip()][:3]
                return reply, q_list or ['精神平稳，无其他异常', '已回房休息，继续观察']

        slots = draft['slots']
        r_name = slots.get('resident_name') or '长者'
        text = '；'.join(draft.get('raw_turns') or [])
        usual = (resident_profile or {}).get('usual') or {}

        if any(k in text for k in ('饭', '吃', '餐', '胃口', '食')):
            eating_usual = usual.get('eating') or '平时每餐大约吃八成左右'
            return (
                f'已记下{r_name}（{slots.get("time_label")}）的进食情况。参考档案常态（{eating_usual.rstrip("。")}），请问这餐大概吃了几成、主食和饮水情况如何，饭后精神还平稳吗？',
                ['大概吃了六成，喝了温水，精神平稳', '主食吃得少约五成，说不太饿，已回房休息'],
            )
        if any(k in text for k in ('散步', '活动', '走', '累', '腿酸', '出房')):
            act_usual = usual.get('activity') or '平时轻度活动约20-35分钟，久动容易腿酸'
            return (
                f'已记下{r_name}（{slots.get("time_label")}）的活动情况。结合她平时常态（{act_usual.rstrip("。")}），请问大约活动了多少分钟、回房休息后疲劳感缓解了吗？',
                ['活动约15分钟，回房喝水休息后已缓解', '活动约20分钟，情绪平稳无明显不适'],
            )
        if any(k in text for k in ('醒', '睡', '夜', '失眠')):
            return (
                f'已记下{r_name}（{slots.get("time_label")}）的睡眠观察。请问大约醒了几次或持续多久，目前白天的精神和情绪受影响明显吗？',
                ['夜醒2次但很快入睡，目前精神尚可', '看着有些困倦，上午安排在房内休息'],
            )
        return (
            f'已记下{r_name}（{slots.get("time_label")}）的观察要点。为了方便下一班护工衔接，请问当时她的情绪反应如何，是否有需要下一班重点跟进的事项？',
            ['情绪平稳愉快，按常规巡视即可', '精神略显疲倦，建议下一班多留意饮水与休息'],
        )

    def _finalize_to_nursing_record(
        self,
        *,
        draft: dict[str, Any],
        caregiver_label: str,
        resident_profile: dict[str, Any] | None,
    ) -> dict[str, Any]:
        slots = draft['slots']
        resident_id = slots['resident_id']
        resident_name = slots.get('resident_name') or '王奶奶'
        observed_at = slots['observed_at']
        raw_turns = [t.strip() for t in (draft.get('raw_turns') or []) if t.strip()]

        # Synthesize verbatim caregiver turns while ensuring resident name is present for mention resolution
        joined_turns = '\n'.join(raw_turns)
        if resident_name and resident_name not in joined_turns and (not resident_profile or resident_profile.get('full_name', '') not in joined_turns):
            synthesized_note = f'【涉及长者：{resident_name}】\n{joined_turns}'
        else:
            synthesized_note = joined_turns
        synthesized_note = synthesized_note.strip()[:5000]

        capture_id = draft.get('capture_id')
        generate_ai = bool(self.nursing.model_info()['configured'])

        if capture_id and self.capture is not None:
            bundle = self.capture.get(capture_id)
            if bundle['stage'] == 'open' and bundle.get('media'):
                sources = {}
                saved_media_notes = draft.get('media_notes') or {}
                for m in bundle['media']:
                    mid = m['media_id']
                    entry = saved_media_notes.get(mid) or {}
                    fallback_txt = (m.get('result') or {}).get('text') or (
                        f"已附现场图片（{m['filename']}）" if m['kind'] == 'image' else f"已附现场录音（{m['filename']}）"
                    )
                    sources[mid] = {
                        'text': str(entry.get('text') or fallback_txt).strip()[:5000],
                        'exclude': bool(entry.get('exclude', False)),
                    }
                cap_draft = {
                    'caregiver_label': caregiver_label,
                    'observed_at': observed_at,
                    'note': synthesized_note,
                    'quick': {'water_ml': '', 'meal_pct': '', 'meal': '', 'activity_min': '', 'mood': ''},
                    'sources': sources,
                    'reviewed': True,
                }
                saved_cap = self.capture.save(capture_id, {'revision': bundle['revision'], 'draft': cap_draft})
                row = self.capture.commit(capture_id, {'revision': saved_cap['revision'], 'draft': cap_draft, 'generate_draft': generate_ai})
                if not generate_ai:
                    summary = self.nursing.build_summary_draft(row, events=row.get('events') or [], resident=resident_profile)
                    row = self.capture.enrich(self.nursing.save_summary(row['observation_id'], row['revision'], summary))
                return row

        idempotency_key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"carebridge:agent-draft:{draft['draft_id']}"))
        row = self.nursing.create({
            'resident_id': resident_id if resident_id == RESIDENT_ID else None,
            'caregiver_label': caregiver_label,
            'observed_at': observed_at,
            'note': synthesized_note,
            'idempotency_key': idempotency_key,
            'generate_draft': generate_ai,
        })
        if generate_ai and row['stage'] == 'saved':
            row = self.nursing.start_extract(row['observation_id'], row['revision'])
        else:
            # Persist rich initial summary draft immediately when offline
            summary = self.nursing.build_summary_draft(row, events=row.get('events') or [], resident=resident_profile)
            row = self.nursing.save_summary(row['observation_id'], row['revision'], summary)
        if self.capture is not None:
            row = self.capture.enrich(row)
        return row

    # --------------------------------------------------------- Helpers
    def _collect_turn_media(self, capture_id: str | None, media_notes: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
        if not capture_id or self.capture is None:
            return [], []
        bundle = self.capture.get(capture_id)
        attachments: list[dict[str, Any]] = []
        texts: list[str] = []
        for m in bundle.get('media') or []:
            mid = m['media_id']
            entry = media_notes.get(mid) if isinstance(media_notes.get(mid), dict) else {}
            if entry.get('exclude'):
                continue
            if m['stage'] == 'recognizing':
                raise WorkflowError('语音或图片正在识别中，请稍候几秒再发送', 409)
            rec_text = str(entry.get('text') or (m.get('result') or {}).get('text') or '').strip()
            attachments.append({
                'media_id': mid,
                'kind': m['kind'],
                'filename': m['filename'],
                'url': m['url'],
                'text': rec_text[:300],
            })
            if rec_text:
                texts.append(rec_text)
        return attachments, texts

    @staticmethod
    def _match_residents_all(text: str, residents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        cleaned = str(text or '').strip()
        if not cleaned:
            return []
        matched: list[dict[str, Any]] = []
        seen: set[str] = set()
        for r in residents:
            aliases = roster_aliases(r)
            if any(alias and alias in cleaned for alias in aliases):
                if r['resident_id'] not in seen:
                    seen.add(r['resident_id'])
                    matched.append(r)
        return matched

    @classmethod
    def _match_resident_in_text(cls, text: str, residents: list[dict[str, Any]]) -> dict[str, Any] | None:
        matches = cls._match_residents_all(text, residents)
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _extract_unknown_elder_mentions(text: str, residents: list[dict[str, Any]]) -> list[str]:
        cleaned = str(text or '').strip()
        if not cleaned:
            return []
        known_aliases = {alias for r in residents for alias in roster_aliases(r) if alias}
        generic_prefixes = {'这位', '那位', '哪位', '某位', '各位', '别的', '其他', '老'}
        found: list[str] = []
        for m in re.finditer(r'([一-龥]{1,2})(奶奶|爷爷|大爷|阿婆|阿公)', cleaned):
            prefix, suffix = m.group(1), m.group(2)
            # Strip common leading verbs/prepositions like "问一下李爷爷" -> "李爷爷"
            if len(prefix) == 2 and prefix[0] in '问查记看带扶陪给跟和向对说找':
                prefix = prefix[1:]
            if prefix in generic_prefixes or any(ch in prefix for ch in '这那哪某谁各'):
                continue
            full = prefix + suffix
            if full not in known_aliases and not any(full in a or a in full for a in known_aliases):
                if full not in found:
                    found.append(full)
        return found

    def _save_turn_and_compact(
        self,
        *,
        session_id: str,
        session: dict[str, Any],
        prior_messages: list[dict[str, Any]],
        caregiver_label: str,
        as_of: str,
        intent: str,
        user_content: str,
        user_meta: dict[str, Any],
        assistant_content: str,
        assistant_meta: dict[str, Any],
        active_resident_id: str | None,
        working_draft: dict[str, Any] | None,
    ) -> None:
        stamp = now()
        next_seq = (prior_messages[-1]['seq'] if prior_messages else 0) + 1
        user_msg = {
            'message_id': str(uuid.uuid4()),
            'session_id': session_id,
            'seq': next_seq,
            'role': 'user',
            'intent': intent,
            'content': user_content,
            'meta': user_meta,
            'created_at': stamp,
        }
        asst_msg = {
            'message_id': str(uuid.uuid4()),
            'session_id': session_id,
            'seq': next_seq + 1,
            'role': 'assistant',
            'intent': intent,
            'content': assistant_content,
            'meta': assistant_meta,
            'created_at': stamp,
        }

        all_messages = prior_messages + [user_msg, asst_msg]
        rolling_summary = session.get('rolling_summary') or ''
        summarized_up_to = int(session.get('summarized_up_to_seq') or 0)
        to_fold = self.window.needs_compaction(session, all_messages)
        if to_fold:
            rolling_summary = self.window.compact_messages(rolling_summary, to_fold, client=self._client())
            summarized_up_to = int(to_fold[-1]['seq'])

        # Auto-title new session on first substantive turn
        title = session['title']
        if title in {'新对话', '默认对话'} and user_content:
            prefix = {'query': '查询', 'record': '记录'}.get(intent, '对话')
            snippet = re.sub(r'\s+', ' ', user_content).strip()[:16]
            title = f'{prefix}：{snippet}' + ('…' if len(user_content.strip()) > 16 else '')

        draft_json = json.dumps(working_draft, ensure_ascii=False) if working_draft else None

        with self.nursing.store() as store:
            store.execute('BEGIN IMMEDIATE')
            for m in (user_msg, asst_msg):
                store.execute(
                    '''INSERT INTO v0_agent_messages(
                         message_id, session_id, seq, role, intent, content, meta_json, created_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                    (
                        m['message_id'],
                        session_id,
                        m['seq'],
                        m['role'],
                        m['intent'],
                        m['content'],
                        json.dumps(m['meta'], ensure_ascii=False),
                        m['created_at'],
                    ),
                )
            store.execute(
                '''UPDATE v0_agent_sessions
                   SET title = ?, caregiver_label = ?, as_of_day = ?, active_resident_id = ?,
                       rolling_summary = ?, summarized_up_to_seq = ?, working_draft_json = ?, updated_at = ?
                   WHERE session_id = ?''',
                (
                    title,
                    caregiver_label,
                    as_of,
                    active_resident_id,
                    rolling_summary,
                    summarized_up_to,
                    draft_json,
                    stamp,
                    session_id,
                ),
            )
            store.commit()
