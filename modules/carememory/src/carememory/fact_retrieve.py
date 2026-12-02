"""Similarity recall helpers for Fact window consolidation."""

from __future__ import annotations

from typing import Any

from carememory.embeddings import EmbeddingIndex, event_embed_text, fact_embed_text


DEFAULT_EVENT_K = 8
DEFAULT_FACT_M = 3
DEFAULT_MIN_SCORE = 0.35


def build_event_fact_index(events: list[dict[str, Any]], facts: list[dict[str, Any]]) -> EmbeddingIndex:
    index = EmbeddingIndex()
    for event in events:
        if event.get("memory_id") and event.get("resident_id"):
            index.upsert_event(event)
    for fact in facts:
        if fact.get("memory_id") and fact.get("resident_id") and fact.get("status") in {
            "candidate",
            "confirmed",
            "contested",
        }:
            index.upsert_fact(fact)
    return index


def retrieve_for_window(
    *,
    index: EmbeddingIndex,
    resident_id: str,
    window_events: list[dict[str, Any]],
    events_by_id: dict[str, dict[str, Any]],
    facts: list[dict[str, Any]],
    event_k: int = DEFAULT_EVENT_K,
    fact_m: int = DEFAULT_FACT_M,
    min_score: float = DEFAULT_MIN_SCORE,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (material_events, related_facts) for consolidation prompt."""
    window_ids = {str(row["memory_id"]) for row in window_events}
    retrieved_ids: set[str] = set()
    related_fact_ids: set[str] = set()

    for seed in window_events:
        text = event_embed_text(seed)
        for hit in index.top_k(
            query_text=text,
            resident_id=resident_id,
            kind="event",
            k=event_k,
            min_score=min_score,
            exclude_ids=window_ids,
        ):
            retrieved_ids.add(hit["item_id"])
        for hit in index.top_k(
            query_text=text,
            resident_id=resident_id,
            kind="fact",
            k=fact_m,
            min_score=min_score,
        ):
            related_fact_ids.add(hit["item_id"])

    # Also match each active fact against window seeds (reinforce candidates).
    facts_by_id = {row["memory_id"]: row for row in facts}
    for fact in facts:
        if fact.get("resident_id") != resident_id:
            continue
        if fact.get("status") not in {"candidate", "confirmed", "contested"}:
            continue
        text = fact_embed_text(fact)
        for hit in index.top_k(
            query_text=text,
            resident_id=resident_id,
            kind="event",
            k=event_k,
            min_score=min_score,
        ):
            if hit["item_id"] in window_ids or hit["item_id"] in events_by_id:
                retrieved_ids.add(hit["item_id"])
                related_fact_ids.add(fact["memory_id"])

    material_ids = list(dict.fromkeys([*sorted(window_ids), *sorted(retrieved_ids)]))
    material_events = [events_by_id[eid] for eid in material_ids if eid in events_by_id]
    material_events.sort(key=lambda row: (row.get("occurred_at", ""), row.get("memory_id", "")))
    related_facts = [facts_by_id[fid] for fid in sorted(related_fact_ids) if fid in facts_by_id]
    return material_events, related_facts
