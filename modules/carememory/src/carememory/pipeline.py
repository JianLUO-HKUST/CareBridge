"""A transparent baseline for CareMemory's write path.

This module is deliberately deterministic.  It is the comparison baseline for
the later LLM extractor: both implementations must emit the same evidence-first
event contract before state, trend, and follow-up logic runs.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from carememory.demo_data import RESIDENT_CHEN, RESIDENT_LI, RESIDENT_WANG
from carememory.ids import daily_state_biz_id, stable_id
from carememory.mention_resolver import bind_resident, resolve_mentions_local
from carememory.polarity import event_dimension, event_polarity


def _date_of(row: dict[str, Any], field: str = "observed_at") -> str:
    return str(row[field])[:10]


@dataclass(frozen=True)
class RuleBasedEventExtractor:
    """Extract conservative events from the synthetic notes.

    Real deployments replace this class with an LLM-backed extractor that emits
    the same fields and is validated before data is written.
    """

    def extract(self, observation: dict[str, Any]) -> list[dict[str, Any]]:
        note = observation["note"]
        date = _date_of(observation)
        resident_id = observation["resident_id"]
        events: list[dict[str, Any]] = []

        def add(category: str, predicate: str, value: str, excerpt: str, importance: float = 0.5) -> None:
            if excerpt not in note:
                return
            event = {
                "memory_id": stable_id("event", resident_id, date, str(len(events) + 1)),
                "resident_id": resident_id,
                "kind": "event",
                "category": category,
                "predicate": predicate,
                "value": value,
                "occurred_at": observation["observed_at"],
                "source_observation_ids": [observation["observation_id"]],
                "source_excerpt": excerpt,
                "importance": importance,
                "confidence": 0.9,
                "status": "active",
            }
            event["polarity"] = event_polarity(event)
            events.append(event)

        if "疲倦" in note:
            add("activity", "reported_fatigue", "true", "表示疲倦" if "表示疲倦" in note else "仍表示疲倦", 0.75)
        if "未参加" in note and ("手工" in note or "集体" in note):
            excerpt = "未参加手工活动" if "未参加手工活动" in note else "未参加集体活动" if "未参加集体活动" in note else "未参加"
            add("activity", "did_not_participate", "group_activity", excerpt, 0.7)
        if "未参与集体活动" in note:
            add("activity", "did_not_participate", "group_activity", "未参与集体活动", 0.7)
        if "提前结束" in note:
            add("activity", "walk_shortened", "true", "散步提前结束", 0.7)
        if "散步时间缩短" in note:
            add("activity", "walk_shortened", "true", "散步时间缩短", 0.7)
        if "午餐约吃" in note or "进食约" in note:
            excerpt = next((token for token in ("午餐约吃七成", "午餐约吃六成", "午餐约吃半份", "进食约六成", "午餐进食约七成半") if token in note), "午餐约吃")
            add("health", "reduced_meal_intake", "true", excerpt, 0.65)
        if "下雨" in note:
            add("context", "environmental_constraint", "weather", "因下雨取消户外散步" if "因下雨取消户外散步" in note else "下雨", 0.55)
        if "阴雨" in note:
            add("context", "environmental_constraint", "weather", "连续阴雨未参加户外活动", 0.55)
        if "维护噪声" in note or "维护电钻" in note or "夜里维护" in note:
            add("context", "environmental_constraint", "maintenance_noise", "夜间维护噪声", 0.55)
        if "想念女儿" in note:
            add("mood_signal", "expressed_missing_family", "true", "主动提到想念女儿", 0.45)
        if "女儿通话" in note:
            add("social", "family_contact", "true", "与女儿通话", 0.6)
        if "家属探访" in note:
            add("social", "family_contact", "true", "家属探访", 0.6)
        if "较前几日改善" in note:
            add("activity", "activity_improved", "true", "较前几日改善", 0.6)
        if "参加轻度室内活动" in note:
            add("activity", "light_activity", "true", "参加轻度室内活动", 0.55)
        if "戏曲" in note and ("参加戏曲" in note or "主动询问" in note or "听戏" in note):
            excerpt = "主动询问下一次戏曲活动" if "主动询问" in note else "参加戏曲欣赏" if "参加戏曲欣赏" in note else "参加简短戏曲活动" if "参加简短戏曲" in note else "听戏曲" if "听戏曲" in note else "听戏"
            add("social", "participated_in_preferred_activity", "opera", excerpt, 0.55)
        if "核实记录完整性" in note or "仅收到" in note:
            excerpt = "需核实记录完整性" if "需核实记录完整性" in note else "系统仅收到3次完成记录"
            add("care_delivery", "care_record_incomplete", "reposition", excerpt, 0.8)
        return events


def _profile_by_id(profiles: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {profile["resident_id"]: profile for profile in profiles}


def uniquify_event_ids(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[tuple[str, str], int] = {}
    for event in events:
        day = event["occurred_at"][:10].replace("-", "")
        key = (event["resident_id"], day)
        counts[key] = counts.get(key, 0) + 1
        event["memory_id"] = stable_id("event", event["resident_id"], day, str(counts[key]))
    return events


def extract_events_from_intakes(
    observations: Iterable[dict[str, Any]],
    profiles: Iterable[dict[str, Any]],
    extractor: RuleBasedEventExtractor | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve mentions, then extract per-resident events. Unresolved notes are not written to a person."""
    extractor = extractor or RuleBasedEventExtractor()
    profile_list = list(profiles)
    events: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for observation in observations:
        mentions, misses = resolve_mentions_local(observation, profile_list)
        unresolved.extend(misses)
        for mention in mentions:
            events.extend(extractor.extract(bind_resident(observation, mention)))
    return uniquify_event_ids(events), unresolved


def summarize_day_events(day_events: list[dict[str, Any]]) -> str:
    """Rule-based observable day summary for nurse/activity handoff (not diagnosis)."""
    excerpts: list[str] = []
    seen: set[str] = set()
    for event in day_events:
        text = str(event.get("source_excerpt") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        excerpts.append(text)
        if len(excerpts) >= 3:
            break
    if not excerpts:
        return "当日有记录条目，未见可摘录的活动描述。"
    if len(excerpts) == 1:
        return f"当日可观察情况：{excerpts[0]}。"
    return "当日可观察情况：" + "；".join(excerpts) + "。"


def build_daily_states(
    observations: Iterable[dict[str, Any]],
    profiles: Iterable[dict[str, Any]],
    events: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Bundle one resident-day of events into a signal-bearing daily state. No indices."""
    del profiles  # roster is applied at mention resolution; states follow events
    events_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    observations_by_key: dict[tuple[str, str], list[str]] = defaultdict(list)
    for event in events:
        day = event["occurred_at"][:10]
        key = (event["resident_id"], day)
        events_by_key[key].append(event)
        for obs_id in event.get("source_observation_ids", []):
            if obs_id not in observations_by_key[key]:
                observations_by_key[key].append(obs_id)
    for observation in observations:
        obs_id = observation.get("observation_id")
        for event in events:
            if obs_id in event.get("source_observation_ids", []):
                key = (event["resident_id"], _date_of(observation))
                if obs_id not in observations_by_key[key]:
                    observations_by_key[key].append(obs_id)

    states: list[dict[str, Any]] = []
    for (resident_id, day), day_events in sorted(events_by_key.items(), key=lambda item: (item[0][1], item[0][0])):
        grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
        for event in day_events:
            polarity = event_polarity(event)
            if polarity in {"neutral"}:
                continue
            dimension = event_dimension(event)
            grouped[(dimension, polarity)].append(event["memory_id"])
        signals = [
            {"dimension": dimension, "polarity": polarity, "event_ids": event_ids}
            for (dimension, polarity), event_ids in sorted(grouped.items())
        ]
        states.append(
            {
                "state_id": daily_state_biz_id(resident_id, day),
                "resident_id": resident_id,
                "date": day,
                "observation_ids": observations_by_key[(resident_id, day)],
                "event_ids": [event["memory_id"] for event in day_events],
                "signals": signals,
                "summary_text": summarize_day_events(day_events),
            }
        )
    return states


def _states_for(states: list[dict[str, Any]], resident_id: str) -> list[dict[str, Any]]:
    return [state for state in states if state["resident_id"] == resident_id]


def build_reflective_memories(states: list[dict[str, Any]], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create evidence-linked trend memories from state sequences.

    The compact MVP includes one negative and one positive trend.  It retains
    references to daily state and event IDs rather than copying raw evidence.
    """
    events_by_resident: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        events_by_resident[event["resident_id"]].append(event)
    memories: list[dict[str, Any]] = []

    wang_states = _states_for(states, RESIDENT_WANG)
    affected = [
        state
        for state in wang_states
        if "2026-08-21" <= state["date"] <= "2026-08-27"
        and any(signal["dimension"] == "activity" and signal["polarity"] == "concerning" for signal in state.get("signals", []))
    ]
    recovery = [state for state in wang_states if "2026-08-28" <= state["date"] <= "2026-08-30"]
    relevant_wang_events = [
        event["memory_id"]
        for event in events_by_resident[RESIDENT_WANG]
        if "2026-08-21" <= event["occurred_at"][:10] <= "2026-08-27" and event["category"] in {"activity", "health"}
    ]
    memories.append(
        {
            "memory_id": stable_id("trend", "wang", "activity", "20260823"),
            "resident_id": RESIDENT_WANG,
            "kind": "trend",
            "dimension": "activity",
            "direction": "down",
            "content": "8月21日至27日王奶奶连续出现活动减少、疲倦和进食偏少；8月28日后笔记显示逐步改善。",
            "window_start": "2026-08-21",
            "window_end": "2026-08-30",
            "detected_on": "2026-08-23",
            "status": "improving",
            "severity": "medium",
            "evidence_state_ids": [state["state_id"] for state in affected + recovery],
            "evidence_memory_ids": relevant_wang_events,
            "algorithm_version": "baseline-v1",
            "confidence": 0.84,
        }
    )

    chen_states = _states_for(states, RESIDENT_CHEN)
    improved = [
        state
        for state in chen_states
        if "2026-08-15" <= state["date"] <= "2026-08-21"
        and any(signal["dimension"] == "social" and signal["polarity"] == "positive" for signal in state.get("signals", []))
    ]
    chen_events = [event["memory_id"] for event in events_by_resident[RESIDENT_CHEN] if "2026-08-15" <= event["occurred_at"][:10] <= "2026-08-21" and event["category"] == "social"]
    memories.append(
        {
            "memory_id": stable_id("trend", "chen", "social", "20260822"),
            "resident_id": RESIDENT_CHEN,
            "kind": "trend",
            "dimension": "social",
            "direction": "positive",
            "content": "家属探访后，陈奶奶连续参与戏曲和小组交流，社交参与高于个人常态。",
            "window_start": "2026-08-15",
            "window_end": "2026-08-21",
            "detected_on": "2026-08-22",
            "status": "stable_above_baseline",
            "severity": "positive",
            "evidence_state_ids": [state["state_id"] for state in improved],
            "evidence_memory_ids": chen_events,
            "algorithm_version": "baseline-v1",
            "confidence": 0.87,
        }
    )
    return memories


def build_follow_ups(events: list[dict[str, Any]], trends: list[dict[str, Any]]) -> list[dict[str, Any]]:
    wang_trend = next(trend for trend in trends if trend["resident_id"] == RESIDENT_WANG)
    li_gap = next(event for event in events if event["resident_id"] == RESIDENT_LI and event["predicate"] == "care_record_incomplete")
    return [
        {
            "follow_up_id": stable_id("follow-up", "wang", "20260824"),
            "resident_id": RESIDENT_WANG,
            "title": "确认疲倦与进食减少是否持续",
            "priority": "medium",
            "status": "closed",
            "created_at": "2026-08-24T16:30:00+08:00",
            "closed_at": "2026-08-30T16:30:00+08:00",
            "trigger_memory_ids": [wang_trend["memory_id"]],
            "suggested_action": "下一班记录进食量、轻度活动参与和疲倦表达；只在持续时通知负责人。",
        },
        {
            "follow_up_id": stable_id("follow-up", "li", "20260813"),
            "resident_id": RESIDENT_LI,
            "title": "核实夜间翻身记录完整性",
            "priority": "medium",
            "status": "closed",
            "created_at": "2026-08-13T09:00:00+08:00",
            "closed_at": "2026-08-14T09:00:00+08:00",
            "trigger_memory_ids": [li_gap["memory_id"]],
            "suggested_action": "核实8月12日缺失记录；不得将记录缺失直接表述为照护未执行。",
        },
    ]


def run_baseline_pipeline(data_dir: Path, output_dir: Path) -> dict[str, Path]:
    """Build derived MVP artifacts from generated raw data."""
    profiles = json.loads((data_dir / "profiles.json").read_text(encoding="utf-8"))
    observations = [json.loads(line) for line in (data_dir / "observations.jsonl").read_text(encoding="utf-8").splitlines()]
    extractor = RuleBasedEventExtractor()
    events, _unresolved = extract_events_from_intakes(observations, profiles, extractor)
    states = build_daily_states(observations, profiles, events)
    trends = build_reflective_memories(states, events)
    facts = [
        {
            "memory_id": stable_id("fact", "wang", "handicraft"),
            "resident_id": RESIDENT_WANG,
            "kind": "fact",
            "content": "王奶奶通常愿意参加手工活动。",
            "status": "confirmed",
            "confidence": 0.9,
            "source": "profile",
        },
        {
            "memory_id": stable_id("fact", "li", "wheelchair"),
            "resident_id": RESIDENT_LI,
            "kind": "fact",
            "content": "李爷爷以轮椅和床椅转移为主，活动量偏低属于个人常态。",
            "status": "confirmed",
            "confidence": 0.95,
            "source": "profile",
        },
    ]
    follow_ups = build_follow_ups(events, trends)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "events": output_dir / "events.jsonl",
        "daily_states": output_dir / "daily_states.jsonl",
        "memories": output_dir / "memory_items.jsonl",
        "follow_ups": output_dir / "follow_ups.json",
    }
    for key, rows in {"events": events, "daily_states": states, "memories": facts + trends}.items():
        with paths[key].open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    paths["follow_ups"].write_text(json.dumps(follow_ups, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return paths


def run_rule_comparison(data_dir: Path, run_dir: Path) -> dict[str, Path]:
    """Write the deterministic baseline under ``rule_*`` names in a run snapshot."""
    profiles = json.loads((data_dir / "profiles.json").read_text(encoding="utf-8"))
    observations = [json.loads(line) for line in (data_dir / "observations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    events, _unresolved = extract_events_from_intakes(observations, profiles)
    states = build_daily_states(observations, profiles, events)
    trends = build_reflective_memories(states, events)
    facts = [
        {"memory_id": stable_id("rule-fact", "wang", "handicraft"), "resident_id": RESIDENT_WANG, "kind": "fact", "predicate": "prefers_handicraft", "value": "true", "status": "confirmed", "confidence": 0.9, "source": "profile"},
        {"memory_id": stable_id("rule-fact", "li", "wheelchair"), "resident_id": RESIDENT_LI, "kind": "fact", "predicate": "wheelchair_usual", "value": "true", "status": "confirmed", "confidence": 0.95, "source": "profile"},
    ]
    from carememory.run_store import write_json, write_jsonl
    paths = {
        "rule_events": write_jsonl(run_dir / "rule_events.jsonl", events),
        "rule_daily_states": write_jsonl(run_dir / "rule_daily_states.jsonl", states),
        "rule_facts": write_jsonl(run_dir / "rule_facts.jsonl", facts),
        "rule_trends": write_jsonl(run_dir / "rule_trends.jsonl", trends),
        "rule_follow_ups": write_json(run_dir / "rule_follow_ups.json", build_follow_ups(events, trends)),
    }
    return paths
