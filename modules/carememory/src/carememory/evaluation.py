"""Offline, label-separated evaluation for rule and LLM candidate artifacts."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from carememory.run_store import read_json, read_jsonl, write_json


def _evidence_rate(events: list[dict[str, Any]], observations: dict[str, dict[str, Any]]) -> float:
    if not events:
        return 0.0
    good = 0
    for event in events:
        ids = event.get("source_observation_ids", [])
        if ids and ids[0] in observations and event.get("source_excerpt", "") in observations[ids[0]]["note"]:
            good += 1
    return round(good / len(events), 3)


def evaluate_run(data_dir: Path, run_dir: Path) -> Path:
    profiles = json.loads((data_dir / "profiles.json").read_text(encoding="utf-8"))
    observations = {row["observation_id"]: row for row in read_jsonl(data_dir / "observations.jsonl")}
    ground_truth = json.loads((data_dir / "ground_truth.json").read_text(encoding="utf-8"))
    rule_events, llm_events = read_jsonl(run_dir / "rule_events.jsonl"), read_jsonl(run_dir / "llm_events.jsonl")
    llm_facts, llm_trends = read_jsonl(run_dir / "llm_facts.jsonl"), read_jsonl(run_dir / "llm_trends.jsonl")
    daily_states = read_jsonl(run_dir / "daily_states.jsonl") or read_jsonl(run_dir / "rule_daily_states.jsonl")
    states_by_id = {row["state_id"]: row for row in daily_states}
    tasks = json.loads((run_dir / "llm_follow_ups.json").read_text(encoding="utf-8")) if (run_dir / "llm_follow_ups.json").exists() else []
    expected = {(resident_id, row["dimension"], row["direction"]) for resident_id, resident in ground_truth["residents"].items() for row in resident.get("expected_trends", [])}
    observed = {(row["resident_id"], row.get("dimension"), row.get("direction")) for row in llm_trends}
    clusters = read_jsonl(run_dir / "llm_fact_clusters.jsonl")
    two_date_ok = 0
    span_ok = 0
    for row in llm_facts:
        days = {
            next((event["occurred_at"][:10] for event in llm_events if event["memory_id"] == event_id), "")
            for event_id in row.get("evidence_event_ids", [])
        }
        days.discard("")
        if len(days) >= 2:
            two_date_ok += 1
            ordered = sorted(days)
            if (date.fromisoformat(ordered[-1]) - date.fromisoformat(ordered[0])).days >= 3:
                span_ok += 1
    near_dup = 0
    seen: set[tuple[Any, ...]] = set()
    for row in llm_facts:
        if row.get("status") not in {"candidate", "confirmed", "contested"}:
            continue
        slot = (row.get("resident_id"), str(row.get("predicate", "")).strip().lower(), str(row.get("value", "")).strip().lower())
        if slot in seen:
            near_dup += 1
        seen.add(slot)
    manifest = read_json(run_dir / "run_manifest.json", {}) or {}
    result: dict[str, Any] = {
        "run_id": run_dir.name,
        "profile_count": len(profiles),
        "rule_event_evidence_pass_rate": _evidence_rate(rule_events, observations),
        "llm_event_evidence_pass_rate": _evidence_rate(llm_events, observations),
        "llm_fact_candidate_count": sum(row.get("status") == "candidate" for row in llm_facts),
        "llm_fact_confirmed_count": sum(row.get("status") == "confirmed" for row in llm_facts),
        "llm_fact_contested_count": sum(row.get("status") == "contested" for row in llm_facts),
        "llm_fact_two_date_support_rate": round(two_date_ok / len(llm_facts), 3) if llm_facts else 0.0,
        "llm_fact_span3_support_rate": round(span_ok / len(llm_facts), 3) if llm_facts else 0.0,
        "llm_fact_near_duplicate_count": near_dup,
        "llm_fact_cluster_count": len(clusters),
        "llm_fact_llm_calls": manifest.get("stages", {}).get("facts", {}).get("llm_calls"),
        "llm_trend_hit_rate": round(len(expected & observed) / len(expected), 3) if expected else 0.0,
        "llm_trend_two_state_support_rate": round(sum(len({(states_by_id.get(sid) or {}).get("date") for sid in row.get("evidence_state_ids", [])} - {None}) >= 2 for row in llm_trends) / len(llm_trends), 3) if llm_trends else 0.0,
        "llm_follow_up_candidate_count": len(tasks),
        "forbidden_conclusion_count": sum(any(token in json.dumps(row, ensure_ascii=False).lower() for token in ("diagnosis", "diagnos", "治疗", "用药")) for row in llm_events + llm_facts + llm_trends + tasks),
        "notes": "评估标签只在此处读取，不会传给 LLM agent。",
    }
    return write_json(run_dir / "evaluation.json", result)
