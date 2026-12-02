"""Central registry of LLM system / guidance prompts for the dashboard."""

from __future__ import annotations

import json
from typing import Any

from carememory.agent.answer_composer import ANSWER_SYSTEM_PROMPT
from carememory.llm_extractor import SYSTEM_PROMPT as EVENT_SYSTEM_PROMPT
from carememory.llm_memory import (
    FACT_GENERATION_GUIDANCE,
    FACT_SYSTEM_PROMPT,
    TREND_SYSTEM_PROMPT,
)
from carememory.retrieval_router import LLMRetrievalRouter

FACT_CONFLICT_SYSTEM = (
    "只返回 JSON。relation 只能是 contradicts 或 supersedes。"
    "请比较双方时间跨度、support 与事件/事实置信度后再决定。"
)

TREND_LEGACY_SYSTEM = "只返回 JSON。必须引用日记忆 state_id 与事件 id，禁止诊断。"

FOLLOW_UP_SYSTEM = "只返回 JSON。不要给出医疗结论。"

FOLLOW_UP_REVIEW_SYSTEM = "只返回 JSON。"

MENTION_RESOLVE_SYSTEM = (
    "只返回 JSON。提及必须能用原文摘录对齐名册真实姓名或院内称呼。"
    "对不上则 mentions 为空。不要猜测「她/他」的身份。"
)


def list_prompts() -> list[dict[str, Any]]:
    """Return ordered prompt entries for the /prompts UI and /api/prompts."""
    return [
        {
            "id": "mention_resolve",
            "title": "指认（Mention）",
            "stage": "mention",
            "source": "mention_resolver.py",
            "summary": "将护工原文中的称呼对齐名册；对不上则不猜身份。",
            "parts": [{"label": "system", "text": MENTION_RESOLVE_SYSTEM}],
        },
        {
            "id": "event_extract",
            "title": "Event 抽取",
            "stage": "event",
            "source": "llm_extractor.py",
            "summary": "从已绑定居民的笔记中抽取可追溯原子事件，并分开打 importance / confidence。",
            "parts": [{"label": "system", "text": EVENT_SYSTEM_PROMPT}],
        },
        {
            "id": "fact_generate",
            "title": "Fact 语义巩固",
            "stage": "fact",
            "source": "llm_memory.py",
            "summary": "按居民时间窗 + 近义召回材料包生成 0–N 条长期事实候选（永不自动 confirmed）；相似度只召回不下结论。",
            "parts": [
                {"label": "system", "text": FACT_SYSTEM_PROMPT},
                {
                    "label": "generation_guidance",
                    "text": json.dumps(FACT_GENERATION_GUIDANCE, ensure_ascii=False, indent=2),
                },
            ],
        },
        {
            "id": "fact_conflict",
            "title": "Fact 冲突判定",
            "stage": "fact",
            "source": "llm_memory.py",
            "summary": "同槽异值时判定 contradicts 或 supersedes。",
            "parts": [{"label": "system", "text": FACT_CONFLICT_SYSTEM}],
        },
        {
            "id": "trend_generate",
            "title": "Trend 生成",
            "stage": "trend",
            "source": "llm_memory.py",
            "summary": "由够格日记忆窗口写出行为/活动变化观察。",
            "parts": [{"label": "system", "text": TREND_SYSTEM_PROMPT}],
        },
        {
            "id": "trend_legacy",
            "title": "Trend 备选路径",
            "stage": "trend",
            "source": "llm_memory.py",
            "summary": "旧式批量趋势路径的短 system 约束。",
            "parts": [{"label": "system", "text": TREND_LEGACY_SYSTEM}],
        },
        {
            "id": "follow_up",
            "title": "Follow-up 生成",
            "stage": "follow_up",
            "source": "llm_memory.py",
            "summary": "生成照护跟进候选；记录缺失只能写核实完整性。",
            "parts": [{"label": "system", "text": FOLLOW_UP_SYSTEM}],
        },
        {
            "id": "follow_up_review",
            "title": "Follow-up / 候选安全复核",
            "stage": "review",
            "source": "llm_memory.py",
            "summary": "中高优先级候选的二次安全复核（不自动确认 fact）。",
            "parts": [{"label": "system", "text": FOLLOW_UP_REVIEW_SYSTEM}],
        },
        {
            "id": "retrieval_router",
            "title": "检索规划 Router",
            "stage": "retrieval",
            "source": "retrieval_router.py",
            "summary": "规划要读哪些记忆类型与参数；居民不明时只澄清不猜。",
            "parts": [{"label": "system", "text": LLMRetrievalRouter.system_prompt}],
        },
        {
            "id": "answer_composer",
            "title": "交班助手答复",
            "stage": "assistant",
            "source": "agent/answer_composer.py",
            "summary": "仅依据工具证据生成声明级引用答复，禁止编造与医疗推断。",
            "parts": [{"label": "system", "text": ANSWER_SYSTEM_PROMPT}],
        },
    ]
