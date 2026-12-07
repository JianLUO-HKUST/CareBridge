"""LLM candidate agents and deterministic validators for the CareMemory write path."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date
from typing import Any

from carememory.ids import new_id
from carememory.llm_extractor import JsonCompleter
from carememory.medical_safety import medical_safety_guard


FACT_TYPES = {"preference", "routine", "baseline_context", "care_preference"}
RELATIONS = {"new", "reinforces", "supersedes", "contradicts"}
DIMENSIONS = {"activity", "health", "sleep", "social", "mood_signal", "care_delivery"}
PRIORITIES = {"low", "medium", "high"}
MISSED_CARE = re.compile(r"(未执行|未做|漏做|missed care|care was not|照护未)", re.I)


def _clip(value: Any, lower: float = 0.0, upper: float = 1.0) -> float | None:
    try:
        return max(lower, min(upper, float(value)))
    except (TypeError, ValueError):
        return None


def _is_iso_day(value: Any) -> bool:
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False


def _unsafe(*values: Any) -> bool:
    return medical_safety_guard.is_unsafe(*values)


def _event_score_stats(events: list[dict[str, Any]]) -> dict[str, float | None]:
    scores = [score for row in events if (score := _clip(row.get("confidence"))) is not None]
    if not scores:
        return {"事件置信度均值": None, "事件置信度最低值": None}
    return {
        "事件置信度均值": round(sum(scores) / len(scores), 3),
        "事件置信度最低值": round(min(scores), 3),
    }


def _cluster_time_stats(cluster: dict[str, Any], as_of: str) -> dict[str, Any]:
    days = sorted(str(day) for day in cluster.get("dates", []) if _is_iso_day(day))
    first_date = cluster.get("first_date") or (days[0] if days else None)
    last_date = cluster.get("last_date") or (days[-1] if days else None)
    span_days = None
    days_to_as_of = None
    if first_date and last_date and _is_iso_day(first_date) and _is_iso_day(last_date):
        span_days = (date.fromisoformat(str(last_date)) - date.fromisoformat(str(first_date))).days
    if last_date and _is_iso_day(last_date) and _is_iso_day(as_of):
        days_to_as_of = (date.fromisoformat(as_of) - date.fromisoformat(str(last_date))).days
    return {
        "日期列表": days,
        "时间跨度天数": span_days,
        "距as_of天数": days_to_as_of,
    }


FACT_SYSTEM_PROMPT = """只返回一个 JSON 对象。不要诊断或用药。
根据材料包中的多日事件，写出 0–N 条低风险长期事实候选。
只允许 fact_type：preference / routine / baseline_context / care_preference，按以下含义区分：
- preference：长者本人的喜好或抗拒——喜欢或不喜欢的事物、活动、氛围、人；多日里主动参与、明显投入、表达愉快或期待的事，也算喜好（如「喜欢闻薄荷等有气味的植物」「愿意参加小组园艺，不喜欢嘈杂」）。
- routine：与喜好无关的作息与日常规律，如起床/午睡/就寝时间、按计划完成的训练频次与时长。
- baseline_context：身体与功能的稳定基线，如进食量、行动能力、听力。
- care_preference：照护方式上的偏好，如喜欢先喝温水再活动、希望面对面慢慢说。
同一批证据里若既有规律又有喜好，喜好部分单独写成 preference，不要并入 routine；predicate 用「喜欢……」「不喜欢……」这类长者视角的短句。
不要把瞬时计量（如步数）、单日情绪、照护记录缺不缺写成 Fact；那些留给 Trend。
每条事实必须引用材料包内的 evidence_event_ids；new 类至少覆盖两个不同日期且跨度足够。
topic_key 用短中文主题（如「手工活动参与」），同题近义说法应合并为一条。
relation 为 new / reinforces / contradicts / supersedes；reinforces/contradicts/supersedes 必须带 target_fact_id。
Fact.confidence 表示对「长期结论」的把握：0.85-1.0 多日强证据；0.65-0.8 够格一致；0.45-0.6 刚够格；更弱则不要硬编。
若不足以形成稳定长期结论，返回 {"facts": []}。"""


FACT_GENERATION_GUIDANCE = {
    "时间": "valid_from 优先取证据首日；证据越跨日越像长期事实；刚够格且末日很近时 confidence 勿虚高。",
    "事件置信度与重要性": "fact.confidence 应综合证据事件分，不得明显高于事件置信度均值太多；importance 高不能单独抬高 confidence。",
    "支持度": "不同日期数/条数可略提 confidence，但不能单靠条数抬高弱摘录。",
    "可否输出0条": "不够稳就返回空列表，不要硬编。",
    "与已有事实": "近义同向用 reinforces；真正相反用 contradicts；更晚更稳的新结论用 supersedes。",
    "分档": "0.85-1.0 多日强证据；0.65-0.8 够格且一致；0.45-0.6 刚过门控；更低宜不出。",
}


FACT_CONFLICT_SYSTEM = "只返回 JSON。relation 只能是 contradicts 或 supersedes。请比较双方时间跨度、support 与事件/事实置信度后再决定。"


class FactConsolidationAgent:
    """Semantic window consolidation: similarity recall feeds materials; LLM proposes 0–N facts."""

    def __init__(self, client: JsonCompleter) -> None:
        self.client = client
        self._fact_seq = 0

    def consolidate_window(
        self,
        *,
        resident: dict[str, Any],
        as_of: str,
        material_events: list[dict[str, Any]],
        related_facts: list[dict[str, Any]],
        observations_by_id: dict[str, dict[str, Any]],
        existing_facts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        from carememory.fact_cluster import validate_fact_against_window

        ordered = sorted(material_events, key=lambda row: row["occurred_at"])
        if not ordered:
            return []
        score_stats = _event_score_stats(ordered)
        days = sorted({row["occurred_at"][:10] for row in ordered})
        prompt = {
            "任务": "根据材料包中的多日事件与已有事实，写出 0–N 条可追溯长期事实候选。近义说法合并；瞬时计量/单日情绪/记录完整性不要出 Fact。",
            "截止日期_as_of": as_of,
            "生成指引": FACT_GENERATION_GUIDANCE,
            "居民画像": {
                "resident_id": resident.get("resident_id"),
                "display_name": resident.get("display_name"),
                "preferences": resident.get("preferences"),
                "usual": resident.get("usual"),
            },
            "材料包时间": {"日期列表": days, "不同日期数": len(days), **score_stats},
            "材料包事件_按时间排序": [
                {
                    "memory_id": row["memory_id"],
                    "occurred_at": row["occurred_at"],
                    "category": row.get("category"),
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "source_excerpt": row.get("source_excerpt"),
                    "source_observation_ids": row.get("source_observation_ids"),
                    "confidence": row.get("confidence"),
                    "importance": row.get("importance"),
                }
                for row in ordered
            ],
            "相关已有事实": [
                {
                    "memory_id": row.get("memory_id"),
                    "topic_key": row.get("topic_key") or row.get("predicate"),
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "fact_type": row.get("fact_type"),
                    "status": row.get("status"),
                    "support_count": row.get("support_count"),
                    "confidence": row.get("confidence"),
                    "valid_from": row.get("valid_from"),
                }
                for row in related_facts
            ],
            "schema": {
                "facts": [
                    {
                        "subject": "居民id",
                        "topic_key": "短中文主题",
                        "predicate": "中文短主题",
                        "value": "中文取值",
                        "fact_type": "preference|routine|baseline_context|care_preference",
                        "valid_from": "YYYY-MM-DD",
                        "valid_to": None,
                        "evidence_event_ids": ["必须来自材料包"],
                        "evidence_observation_ids": ["可选"],
                        "support_count": 2,
                        "confidence": "0-1",
                        "relation": "new|reinforces|supersedes|contradicts",
                        "target_fact_id": "reinforces/contradicts/supersedes 时必填",
                    }
                ]
            },
        }
        raw = self.client.complete_json(
            [
                {"role": "system", "content": FACT_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            max_tokens=2800,
        )
        rows = raw.get("facts") if isinstance(raw.get("facts"), list) else []
        if not rows and isinstance(raw.get("fact"), dict):
            rows = [raw["fact"]]
        allowed = {row["memory_id"] for row in ordered}
        events_by_id = {row["memory_id"]: row for row in ordered}
        out: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if "subject" not in row:
                row["subject"] = resident["resident_id"]
            if "valid_to" not in row:
                row["valid_to"] = None
            if "evidence_observation_ids" not in row:
                row["evidence_observation_ids"] = []
            if "support_count" not in row:
                row["support_count"] = len(row.get("evidence_event_ids") or [])
            self._fact_seq += 1
            validated = validate_fact_against_window(
                row,
                resident_id=resident["resident_id"],
                as_of=as_of,
                allowed_event_ids=allowed,
                events_by_id=events_by_id,
                observations_by_id=observations_by_id,
                existing_facts=existing_facts,
                index=self._fact_seq,
            )
            if validated:
                out.append(validated)
        return out

    def generate_from_cluster(
        self,
        *,
        resident: dict[str, Any],
        as_of: str,
        cluster: dict[str, Any],
        cluster_events: list[dict[str, Any]],
        slot_fact: dict[str, Any] | None,
        observations_by_id: dict[str, dict[str, Any]],
        relation_hint: str = "new",
    ) -> dict[str, Any] | None:
        """Legacy single-cluster path kept for tests / research baselines."""
        from carememory.fact_cluster import validate_fact_against_cluster

        ordered = sorted(cluster_events, key=lambda row: row["occurred_at"])
        score_stats = _event_score_stats(ordered)
        time_stats = _cluster_time_stats(cluster, as_of)
        prompt = {
            "任务": "根据已够格的证据簇，写出 0 或 1 条低风险、可追溯的长期事实候选。不要给出医疗结论。请综合时间跨度、事件置信度/重要性与支持度再决定是否生成及如何打分。",
            "截止日期_as_of": as_of,
            "生成指引": FACT_GENERATION_GUIDANCE,
            "居民画像": {
                "resident_id": resident.get("resident_id"),
                "display_name": resident.get("display_name"),
                "preferences": resident.get("preferences"),
                "usual": resident.get("usual"),
            },
            "证据簇摘要": {
                "cluster_id": cluster["cluster_id"],
                "predicate": cluster["predicate"],
                "value": cluster["value"],
                "first_date": cluster.get("first_date"),
                "last_date": cluster.get("last_date"),
                "support_count": cluster.get("support_count"),
                "不同日期数": len(cluster.get("dates", [])),
                **time_stats,
                **score_stats,
            },
            "簇内事件_按时间排序": [
                {
                    "memory_id": row["memory_id"],
                    "occurred_at": row["occurred_at"],
                    "category": row.get("category"),
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "source_excerpt": row.get("source_excerpt"),
                    "source_observation_ids": row.get("source_observation_ids"),
                    "confidence": row.get("confidence"),
                    "importance": row.get("importance"),
                }
                for row in ordered
            ],
            "槽位已有事实": slot_fact,
            "关系提示": relation_hint,
            "schema": {
                "fact": {
                    "subject": "居民id",
                    "predicate": "中文短主题，如喜欢手工",
                    "value": "中文取值，如是/否/具体描述",
                    "fact_type": "preference|routine|baseline_context|care_preference",
                    "valid_from": "YYYY-MM-DD，优先簇首日",
                    "valid_to": None,
                    "evidence_event_ids": ["必须来自本簇"],
                    "evidence_observation_ids": ["对应观察id"],
                    "support_count": 2,
                    "confidence": "0-1，按生成指引综合时间与事件分打分",
                    "relation": "new|reinforces|supersedes|contradicts",
                }
            },
        }
        raw = self.client.complete_json(
            [
                {
                    "role": "system",
                    "content": "只返回一个 JSON 对象。不要诊断或用药。事实必须引用给定证据簇中的事件 id；predicate/value 必须与证据簇一致。若不足以形成稳定长期结论，可返回 {\"fact\": null}。",
                },
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            max_tokens=1600,
        )
        item = raw.get("fact") if isinstance(raw.get("fact"), dict) else None
        if item is None and isinstance(raw.get("facts"), list) and raw["facts"]:
            item = raw["facts"][0] if isinstance(raw["facts"][0], dict) else None
        if item is None:
            return None
        if "relation" not in item:
            item["relation"] = relation_hint
        events_by_id = {row["memory_id"]: row for row in ordered}
        self._fact_seq += 1
        return validate_fact_against_cluster(
            item,
            resident_id=resident["resident_id"],
            as_of=as_of,
            cluster=cluster,
            events_by_id=events_by_id,
            observations_by_id=observations_by_id,
            index=self._fact_seq,
        )

    def decide_conflict_relation(
        self,
        *,
        resident: dict[str, Any],
        as_of: str,
        slot_fact: dict[str, Any],
        new_cluster: dict[str, Any],
        new_cluster_events: list[dict[str, Any]],
    ) -> str:
        """Return contradicts or supersedes for a same-slot different-value cluster."""
        ordered = sorted(new_cluster_events, key=lambda row: row["occurred_at"])
        new_stats = {**_cluster_time_stats(new_cluster, as_of), **_event_score_stats(ordered)}
        prompt = {
            "任务": "同一居民同一主题出现了取值不同的新证据簇。判断相对旧事实应标记为 contradicts（证据打架未决）还是 supersedes（新结论更可能取代旧结论）。更晚、更多日、更高置信的新簇才倾向 supersedes；否则倾向 contradicts。",
            "截止日期_as_of": as_of,
            "判定指引": {
                "supersedes": "新簇末日更晚，且时间跨度/support/事件置信度整体不弱于旧事实时，才倾向取代。",
                "contradicts": "新旧证据并存、新旧都不够压倒对方，或新簇刚够格且置信偏低时，标争议未决。",
            },
            "旧事实": {
                "predicate": slot_fact.get("predicate"),
                "value": slot_fact.get("value"),
                "valid_from": slot_fact.get("valid_from"),
                "support_count": slot_fact.get("support_count"),
                "confidence": slot_fact.get("confidence"),
                "as_of": slot_fact.get("as_of"),
            },
            "新证据簇": {
                "predicate": new_cluster.get("predicate"),
                "value": new_cluster.get("value"),
                "first_date": new_cluster.get("first_date"),
                "last_date": new_cluster.get("last_date"),
                "support_count": new_cluster.get("support_count"),
                "不同日期数": len(new_cluster.get("dates", [])),
                **new_stats,
                "事件摘录": [
                    {
                        "occurred_at": row["occurred_at"],
                        "source_excerpt": row.get("source_excerpt"),
                        "value": row.get("value"),
                        "confidence": row.get("confidence"),
                        "importance": row.get("importance"),
                    }
                    for row in ordered
                ],
            },
            "schema": {"relation": "contradicts|supersedes", "reason": "短中文理由，需点明时间或置信度依据"},
        }
        try:
            raw = self.client.complete_json(
                [
                    {"role": "system", "content": FACT_CONFLICT_SYSTEM},
                    {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
                ],
                max_tokens=800,
            )
            relation = str(raw.get("relation", "contradicts"))
            return relation if relation in {"contradicts", "supersedes"} else "contradicts"
        except Exception:
            return "contradicts"


def validate_fact(item: Any, resident_id: str, as_of: str, events_by_id: dict[str, dict[str, Any]], observations_by_id: dict[str, dict[str, Any]], index: int) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    required = {"subject", "predicate", "value", "fact_type", "valid_from", "valid_to", "evidence_event_ids", "evidence_observation_ids", "support_count", "confidence", "relation"}
    if not required.issubset(item) or item["subject"] != resident_id or item["fact_type"] not in FACT_TYPES or item["relation"] not in RELATIONS:
        return None
    if not _is_iso_day(item["valid_from"]) or (item["valid_to"] and not _is_iso_day(item["valid_to"])) or str(item["valid_from"]) > as_of or str(item.get("valid_to") or as_of) > as_of:
        return None
    event_ids = [str(value) for value in item["evidence_event_ids"] if str(value) in events_by_id]
    observation_ids = [str(value) for value in item["evidence_observation_ids"] if str(value) in observations_by_id]
    evidence_dates = {events_by_id[event_id]["occurred_at"][:10] for event_id in event_ids}
    if len(set(event_ids)) < 2 or len(evidence_dates) < 2 or any(events_by_id[event_id]["resident_id"] != resident_id or events_by_id[event_id]["occurred_at"][:10] > as_of for event_id in event_ids):
        return None
    if any(observations_by_id[obs_id].get("resident_id") not in {None, resident_id} for obs_id in observation_ids) or _unsafe(item["predicate"], item["value"]):
        return None
    confidence = _clip(item["confidence"])
    if confidence is None:
        return None
    return {"memory_id": new_id(), "resident_id": resident_id, "kind": "fact", "subject": resident_id, "predicate": str(item["predicate"]), "value": str(item["value"]), "fact_type": item["fact_type"], "valid_from": item["valid_from"], "valid_to": item["valid_to"], "evidence_event_ids": event_ids, "evidence_observation_ids": observation_ids, "support_count": int(item["support_count"]), "confidence": confidence, "relation": item["relation"], "status": "candidate", "as_of": as_of}


TREND_SYSTEM_PROMPT = """只返回一个 JSON 对象。以疗养师身份描述活动与行为变化，不要诊断、不要用药建议、不要因果定论、不要使用未来数据。
说明须紧贴给定日记忆与摘录，侧重参与度、社交投入、可观察行为及活动安排是否需调整。
禁止使用「积极」「positive」「精神很好」等空泛褒贬标签；改用可观察描述（如参与减少、仍可维持现有活动安排）。
趋势必须引用给定日记忆的 state_id，以及这些天里的 event id。
care_delivery 只能写核实记录完整性，不能声称照护未执行。
若证据不足可返回 {"trend": null}。"""


class TrendReflectionAgent:
    def __init__(self, client: JsonCompleter) -> None:
        self.client = client
        self._trend_seq = 0

    def generate_from_cluster(
        self,
        *,
        resident: dict[str, Any],
        as_of: str,
        cluster: dict[str, Any],
        window_states: list[dict[str, Any]],
        window_events: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        slot_trend: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        prompt = {
            "任务": "根据已够格的日记忆窗口，以疗养师口吻写出 0 或 1 条行为/活动变化观察。不要诊断。时间单元是天，不是事件条数。",
            "as_of": as_of,
            "profile": {
                "resident_id": resident.get("resident_id"),
                "display_name": resident.get("display_name"),
                "usual": resident.get("usual"),
                "mobility": resident.get("mobility"),
            },
            "confirmed_facts": facts,
            "cluster": {
                "dimension": cluster.get("dimension"),
                "direction": cluster.get("direction"),
                "dates": cluster.get("dates"),
                "state_ids": cluster.get("state_ids"),
                "event_ids": cluster.get("event_ids"),
                "support_count": cluster.get("support_count"),
            },
            "daily_states": [
                {
                    "state_id": row["state_id"],
                    "date": row["date"],
                    "summary_text": row.get("summary_text"),
                    "signals": row.get("signals"),
                    "event_ids": row.get("event_ids"),
                }
                for row in window_states
            ],
            "events": [
                {
                    "memory_id": row["memory_id"],
                    "occurred_at": row.get("occurred_at"),
                    "category": row.get("category"),
                    "predicate": row.get("predicate"),
                    "source_excerpt": row.get("source_excerpt"),
                }
                for row in window_events
            ],
            "slot_trend": slot_trend,
            "schema": {
                "trend": {
                    "dimension": cluster.get("dimension"),
                    "direction": cluster.get("direction"),
                    "window_start": "YYYY-MM-DD",
                    "window_end": "YYYY-MM-DD",
                    "severity": "low|medium|high",
                    "status": "active|improving|stable",
                    "explanation": "疗养师口吻：紧贴日记忆与摘录的中文说明，避免积极/positive等空泛词",
                    "evidence_event_ids": ["来自本簇"],
                    "evidence_state_ids": ["来自本簇"],
                    "confidence": 0.0,
                }
            },
        }
        raw = self.client.complete_json(
            [
                {"role": "system", "content": TREND_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            max_tokens=1600,
        )
        item = raw.get("trend") if isinstance(raw.get("trend"), dict) else None
        if item is None and isinstance(raw.get("trends"), list) and raw["trends"]:
            item = raw["trends"][0] if isinstance(raw["trends"][0], dict) else None
        if item is None:
            return None
        if "dimension" not in item:
            item["dimension"] = cluster.get("dimension")
        if "direction" not in item:
            item["direction"] = cluster.get("direction")
        state_map = {row["state_id"]: row for row in window_states}
        event_map = {row["memory_id"]: row for row in window_events}
        allowed_states = set(cluster.get("state_ids") or [])
        allowed_events = set(cluster.get("event_ids") or [])
        self._trend_seq += 1
        return validate_trend(
            item,
            resident["resident_id"],
            as_of,
            state_map,
            event_map,
            self._trend_seq,
            allowed_state_ids=allowed_states,
            allowed_event_ids=allowed_events,
        )

    def generate(self, *, resident: dict[str, Any], as_of: str, facts: list[dict[str, Any]], states: list[dict[str, Any]], events: list[dict[str, Any]], historical_trends: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Legacy full-window generate; prefer generate_from_cluster in the write path."""
        del historical_trends
        prompt = {
            "任务": "根据日记忆窗口生成 0-2 条有证据的趋势候选；不要诊断、不要因果定论、不要使用未来数据。",
            "as_of": as_of,
            "profile": {"resident_id": resident.get("resident_id"), "display_name": resident.get("display_name"), "usual": resident.get("usual")},
            "confirmed_facts": facts,
            "daily_states": [
                {"state_id": row["state_id"], "date": row.get("date"), "signals": row.get("signals"), "event_ids": row.get("event_ids")}
                for row in states[-14:]
            ],
            "events": events[-80:],
            "schema": {
                "trends": [
                    {
                        "dimension": "activity|health|sleep|social|mood_signal|care_delivery",
                        "direction": "down|up|positive|stable",
                        "window_start": "YYYY-MM-DD",
                        "window_end": "YYYY-MM-DD",
                        "severity": "low|medium|high|positive",
                        "status": "active|improving|stable",
                        "explanation": "紧贴证据的中文说明",
                        "evidence_event_ids": ["ids"],
                        "evidence_state_ids": ["ids"],
                        "confidence": 0.0,
                    }
                ]
            },
        }
        raw = self.client.complete_json(
            [{"role": "system", "content": "只返回 JSON。必须引用日记忆 state_id 与事件 id，禁止诊断。"}, {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}],
            max_tokens=1800,
        )
        state_map, event_map = {row["state_id"]: row for row in states}, {row["memory_id"]: row for row in events}
        rows = raw.get("trends", [])
        return [
            trend
            for index, item in enumerate(rows[:2] if isinstance(rows, list) else [], 1)
            if (trend := validate_trend(item, resident["resident_id"], as_of, state_map, event_map, index))
        ]


def validate_trend(
    item: Any,
    resident_id: str,
    as_of: str,
    states: dict[str, dict[str, Any]],
    events: dict[str, dict[str, Any]],
    index: int,
    *,
    allowed_state_ids: set[str] | None = None,
    allowed_event_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    required = {"dimension", "direction", "window_start", "window_end", "severity", "status", "explanation", "evidence_event_ids", "evidence_state_ids", "confidence"}
    if not required.issubset(item) or item["dimension"] not in DIMENSIONS or not _is_iso_day(item["window_start"]) or not _is_iso_day(item["window_end"]):
        return None
    if item["window_start"] > item["window_end"] or item["window_end"] > as_of or _unsafe(item["explanation"]):
        return None
    if item["dimension"] == "care_delivery" and MISSED_CARE.search(str(item.get("explanation") or "")):
        return None
    event_ids = [str(value) for value in item["evidence_event_ids"] if str(value) in events]
    state_ids = [str(value) for value in item["evidence_state_ids"] if str(value) in states]
    if allowed_state_ids is not None:
        state_ids = [key for key in state_ids if key in allowed_state_ids]
    if allowed_event_ids is not None:
        event_ids = [key for key in event_ids if key in allowed_event_ids]
    state_dates = {states[state_id]["date"] for state_id in state_ids}
    if len(state_ids) < 2 or len(state_dates) < 2:
        return None
    for state_id in state_ids:
        state = states[state_id]
        allowed = set(state.get("event_ids") or [])
        for event_id in event_ids:
            if events[event_id]["occurred_at"][:10] == state["date"] and event_id not in allowed:
                return None
    if any(events[event_id]["resident_id"] != resident_id or events[event_id]["occurred_at"][:10] > as_of for event_id in event_ids):
        return None
    if any(states[state_id]["resident_id"] != resident_id or states[state_id]["date"] > as_of for state_id in state_ids):
        return None
    if event_ids and not any(events[event_id]["occurred_at"][:10] in state_dates for event_id in event_ids):
        return None
    confidence = _clip(item["confidence"])
    if confidence is None:
        return None
    return {
        "memory_id": new_id(),
        "resident_id": resident_id,
        "kind": "trend",
        "dimension": item["dimension"],
        "direction": str(item["direction"]),
        "window_start": item["window_start"],
        "window_end": item["window_end"],
        "detected_on": as_of,
        "severity": str(item["severity"]),
        "status": str(item["status"]),
        "content": str(item["explanation"]),
        "evidence_memory_ids": event_ids,
        "evidence_state_ids": state_ids,
        "confidence": confidence,
        "algorithm_version": "llm-reflection-v1",
        "review_status": "candidate",
    }


class FollowUpPlanningAgent:
    def __init__(self, client: JsonCompleter) -> None:
        self.client = client

    def generate(self, *, resident: dict[str, Any], as_of: str, trends: list[dict[str, Any]], facts: list[dict[str, Any]], events: list[dict[str, Any]], open_tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        prompt = {"任务": "生成 0-3 条照护跟进候选，不是诊断。记录缺失只能生成“核实记录完整性”任务，不能认定照护未执行。", "as_of": as_of, "care_plan": resident["care_plan"], "active_trends": trends, "confirmed_facts": facts, "events": events[-40:], "open_tasks": open_tasks, "schema": {"follow_ups": [{"title": "中文标题", "priority": "low|medium|high", "question_to_confirm": "中文确认问题", "suggested_action": "中文建议动作", "due_date": "YYYY-MM-DD", "trigger_memory_ids": ["trend/event ids"]}]}}
        raw = self.client.complete_json([{ "role": "system", "content": "只返回 JSON。不要给出医疗结论。"}, {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}], max_tokens=1600)
        trigger_map = {row["memory_id"]: row for row in trends + events}
        rows = raw.get("follow_ups", [])
        return [task for index, item in enumerate(rows[:3] if isinstance(rows, list) else [], 1) if (task := validate_follow_up(item, resident["resident_id"], as_of, trigger_map, index))]


def validate_follow_up(item: Any, resident_id: str, as_of: str, triggers: dict[str, dict[str, Any]], index: int) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    required = {"title", "priority", "question_to_confirm", "suggested_action", "due_date", "trigger_memory_ids"}
    if not required.issubset(item) or item["priority"] not in PRIORITIES or not _is_iso_day(item["due_date"]) or item["due_date"] < as_of or _unsafe(item["title"], item["question_to_confirm"], item["suggested_action"]):
        return None
    trigger_ids = [str(value) for value in item["trigger_memory_ids"] if str(value) in triggers]
    if not trigger_ids or any(triggers[key]["resident_id"] != resident_id for key in trigger_ids):
        return None
    has_record_gap = any(triggers[key].get("predicate") == "care_record_incomplete" for key in trigger_ids)
    wording = f"{item['title']} {item['question_to_confirm']} {item['suggested_action']}"
    if has_record_gap and (not re.search(r"(record|记录|核实|完整)", wording, re.I) or MISSED_CARE.search(wording)):
        return None
    return {"follow_up_id": new_id(), "resident_id": resident_id, "title": str(item["title"]), "priority": item["priority"], "question_to_confirm": str(item["question_to_confirm"]), "suggested_action": str(item["suggested_action"]), "due_date": item["due_date"], "trigger_memory_ids": trigger_ids, "created_at": f"{as_of}T16:30:00+08:00", "status": "pending_review", "review_status": "not_required" if item["priority"] == "low" else "pending"}


class CandidateReviewAgent:
    """Pro-model second pass for medium/high candidates; it never auto-confirms facts."""
    def __init__(self, client: JsonCompleter, review_model: str | None = None) -> None:
        self.client, self.review_model = client, review_model

    def review(self, candidate: dict[str, Any], *, evidence: list[dict[str, Any]]) -> dict[str, Any]:
        prompt = {"任务": "安全复核该候选。仅当证据充分，且不含诊断、治疗、用药或无依据照护断言时才批准。", "candidate": candidate, "evidence": evidence, "schema": {"approved": True, "reason": "短中文理由"}}
        result = self.client.complete_json([{ "role": "system", "content": "只返回 JSON。"}, {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}], max_tokens=1000, model=self.review_model)
        approved = bool(result.get("approved")) and not _unsafe(json.dumps(candidate, ensure_ascii=False))
        return {**candidate, "review_status": "approved" if approved else "rejected", "review_reason": str(result.get("reason", "未批准")), "status": candidate.get("status", "pending_review")}


def group_by_resident(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["resident_id"]].append(row)
    return grouped
