"""Evidence-grounded LLM event extraction for CareMemory."""

from __future__ import annotations

import json
from typing import Any, Protocol

from carememory.deepseek import DeepSeekChatClient
from carememory.ids import new_id
from carememory.medical_safety import medical_safety_guard
from carememory.polarity import event_polarity


class JsonCompleter(Protocol):
    def complete_json(self, messages: list[dict[str, str]], *, max_tokens: int | None = None, model: str | None = None) -> dict[str, Any]: ...


EVENT_CATEGORIES = {"activity", "health", "sleep", "social", "mood_signal", "care_delivery", "context"}

SYSTEM_PROMPT = """你负责抽取原子级、有证据支撑的照护事件。不要诊断、开药、推断病因，也不要声称照护未执行。
只返回一个 JSON 对象，包含 `events` 数组（0-4 条）。
每条必须包含：category, predicate, value, occurred_at, source_observation_id, source_excerpt, importance, confidence。
source_excerpt 必须是 note 中的连续原文片段。
predicate/value 优先使用简明中文。
category 只能是：activity, health, sleep, social, mood_signal, care_delivery, context。

评分（0.0–1.0，importance 与 confidence 必须分开打分，禁止几乎打成同一个数）：
- confidence = 证据把握：摘录是否直接支撑该事件、有无歧义或推断。不衡量照护重要程度。
  · 0.9–1.0：原文几乎直接断言，无推断
  · 0.7–0.85：表述清楚，略需上下文
  · 0.5–0.65：弱表述或间接（如「好像」「可能」）
  · <0.5：证据很弱——仍可输出，但 confidence 必须如实偏低，不可虚高
- importance = 照护关注度：对当班跟进或后续记忆有多值得关注。不衡量抽取准不准。
  · 0.8–1.0：记录缺口、明显不适/进食明显下降、需跟进
  · 0.55–0.75：活动减少、社交变化、睡眠异常等可观察变化
  · 0.35–0.5：轻度情绪/偏好信号、一般社交
  · ≤0.3：纯环境背景（天气、噪声等）
硬约束：证据弱则 confidence 必须低；context 类 importance 通常 ≤0.6；care_delivery 记录问题可 importance 偏高，但仍禁止声称照护未执行。"""


class DeepSeekEventExtractor:
    """LLM candidate generator followed by deterministic evidence/safety validation."""

    def __init__(self, client: JsonCompleter) -> None:
        self.client = client

    def extract(self, observation: dict[str, Any]) -> list[dict[str, Any]]:
        request = {
            "任务": "从这一条观察记录中抽取有证据支撑、且与已绑定居民有关的事件。",
            "评分提醒": "按 system 中的档位分别给出 importance（关注度）与 confidence（证据把握）；低 confidence 仍可输出，但不得虚高。",
            "resident_id": observation["resident_id"],
            "observed_at": observation["observed_at"],
            "observation_id": observation["observation_id"],
            "source_kind": observation.get("source_kind"),
            "note": observation["note"],
        }
        result = self.client.complete_json(
            [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": json.dumps(request, ensure_ascii=False)}],
            max_tokens=1200,
        )
        raw_events = result.get("events")
        if not isinstance(raw_events, list):
            raise ValueError("LLM event response must contain an events array")
        validated: list[dict[str, Any]] = []
        keys: set[tuple[str, str, str, str]] = set()
        date_token = observation["observed_at"][:10].replace("-", "")
        for index, item in enumerate(raw_events[:4], start=1):
            event = self._validate(item, observation, index, date_token)
            if event is None:
                continue
            key = (event["category"], event["predicate"], event["value"], event["source_excerpt"])
            if key not in keys:
                validated.append(event)
                keys.add(key)
        return validated

    @staticmethod
    def _validate(item: Any, observation: dict[str, Any], index: int, date_token: str) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            return None
        required = {"category", "predicate", "value", "occurred_at", "source_observation_id", "source_excerpt", "importance", "confidence"}
        if not required.issubset(item) or item["category"] not in EVENT_CATEGORIES:
            return None
        if item["source_observation_id"] != observation["observation_id"]:
            return None
        # occurred_at is owned by the observation clock; models often invent
        # morning/afternoon times from note wording — coerce instead of drop.
        excerpt, predicate, value = str(item["source_excerpt"]).strip(), str(item["predicate"]).strip(), str(item["value"]).strip()
        if not excerpt or excerpt not in observation["note"] or medical_safety_guard.is_unsafe(predicate, value, excerpt):
            return None
        try:
            importance, confidence = float(item["importance"]), float(item["confidence"])
        except (TypeError, ValueError):
            return None
        return {
            "memory_id": new_id(),
            "resident_id": observation["resident_id"], "kind": "event", "category": item["category"],
            "predicate": predicate, "value": value, "occurred_at": observation["observed_at"],
            "source_observation_ids": [observation["observation_id"]], "source_excerpt": excerpt,
            "importance": max(0.0, min(1.0, importance)),
            "confidence": max(0.0, min(1.0, confidence)),
            "status": "validated",
            "polarity": event_polarity({"category": item["category"], "predicate": predicate, "value": value, "source_excerpt": excerpt}),
        }


def build_deepseek_event_extractor(config_path: str) -> DeepSeekEventExtractor:
    from pathlib import Path
    from carememory.deepseek import DeepSeekConfig
    return DeepSeekEventExtractor(DeepSeekChatClient(DeepSeekConfig.load(Path(config_path))))
