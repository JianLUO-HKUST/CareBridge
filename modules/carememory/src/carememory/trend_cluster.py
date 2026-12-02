"""Cluster daily_state signals into updatable Trend slots."""

from __future__ import annotations

from datetime import date
from typing import Any

from carememory.ids import stable_id
from carememory.llm_memory import _clip, _unsafe
from carememory.polarity import polarity_to_direction

MIN_DISTINCT_DATES = 2
MIN_SPAN_DAYS = 3

CLUSTER_ACTIVE = "active"
CLUSTER_ABSORBED = "absorbed"
CLUSTER_CONTESTED = "contested"
ROLE_CURRENT = "current"
ROLE_HISTORICAL = "historical"
ROLE_NONE = "none"

ACTIVE_TREND_STATUSES = {"candidate", "active", "improving", "stable", "contested"}
OPPOSITE = {"down": "positive", "positive": "down", "up": "down"}


def cluster_key(resident_id: str, dimension: str, direction: str) -> tuple[str, str, str]:
    return (str(resident_id), str(dimension), str(direction))


def slot_key(resident_id: str, dimension: str) -> tuple[str, str]:
    return (str(resident_id), str(dimension))


def make_cluster_id(key: tuple[str, str, str]) -> str:
    return stable_id("trend-cluster", *key)


def cluster_span_days(cluster: dict[str, Any]) -> int:
    days = sorted(cluster.get("dates", []))
    if len(days) < 2:
        return 0
    return (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days


def is_cluster_eligible(cluster: dict[str, Any]) -> bool:
    if cluster.get("status") == CLUSTER_ABSORBED:
        return False
    dates = cluster.get("dates", [])
    if len(dates) < MIN_DISTINCT_DATES:
        return False
    if cluster_span_days(cluster) < MIN_SPAN_DAYS:
        return False
    if _unsafe(cluster.get("dimension"), cluster.get("direction")):
        return False
    return True


def empty_cluster(key: tuple[str, str, str]) -> dict[str, Any]:
    resident_id, dimension, direction = key
    return {
        "cluster_id": make_cluster_id(key),
        "resident_id": resident_id,
        "dimension": dimension,
        "direction": direction,
        "state_ids": [],
        "event_ids": [],
        "dates": [],
        "first_date": None,
        "last_date": None,
        "support_count": 0,
        "status": CLUSTER_ACTIVE,
        "role": ROLE_NONE,
        "trend_id": None,
        "llm_generated": False,
    }


def add_state_to_cluster(cluster: dict[str, Any], state: dict[str, Any], event_ids: list[str]) -> bool:
    state_id = state["state_id"]
    changed = False
    if state_id not in cluster["state_ids"]:
        cluster["state_ids"].append(state_id)
        changed = True
    for event_id in event_ids:
        if event_id not in cluster["event_ids"]:
            cluster["event_ids"].append(event_id)
            changed = True
    day = state["date"]
    if day not in cluster["dates"]:
        cluster["dates"].append(day)
        cluster["dates"] = sorted(cluster["dates"])
        changed = True
    if cluster["dates"]:
        cluster["first_date"] = cluster["dates"][0]
        cluster["last_date"] = cluster["dates"][-1]
    cluster["support_count"] = len(cluster["state_ids"])
    return changed


def drop_state_from_clusters(clusters: dict[str, dict[str, Any]], state_id: str) -> None:
    for cluster in clusters.values():
        if state_id not in cluster.get("state_ids", []):
            continue
        cluster["state_ids"] = [item for item in cluster["state_ids"] if item != state_id]
        cluster["support_count"] = len(cluster["state_ids"])


def signals_for_dimension(state: dict[str, Any], dimension: str) -> list[dict[str, Any]]:
    return [row for row in state.get("signals") or [] if row.get("dimension") == dimension]


def day_direction(state: dict[str, Any], dimension: str) -> str | None:
    """One direction per dimension per day; concerning/care_gap beats positive."""
    polarities = {row.get("polarity") for row in signals_for_dimension(state, dimension)}
    if "care_gap" in polarities and dimension == "care_delivery":
        return "down"
    if "concerning" in polarities:
        return "down"
    if "positive" in polarities:
        return "positive"
    return None


def event_ids_for_direction(state: dict[str, Any], dimension: str, direction: str) -> list[str]:
    wanted = {"down": {"concerning", "care_gap"}, "positive": {"positive"}}.get(direction, set())
    ids: list[str] = []
    for row in signals_for_dimension(state, dimension):
        if row.get("polarity") in wanted:
            ids.extend(row.get("event_ids") or [])
    return ids


def active_trend_for_slot(trends: list[dict[str, Any]], resident_id: str, dimension: str) -> dict[str, Any] | None:
    slot = slot_key(resident_id, dimension)
    matches = [
        row
        for row in trends
        if slot_key(row["resident_id"], row.get("dimension")) == slot
        and row.get("status") in ACTIVE_TREND_STATUSES
    ]
    if not matches:
        return None
    matches.sort(key=lambda row: (row.get("detected_on", ""), row.get("memory_id", "")), reverse=True)
    return matches[0]


def local_reinforce_trend(trend: dict[str, Any], cluster: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if state["state_id"] not in trend.get("evidence_state_ids", []):
        trend.setdefault("evidence_state_ids", []).append(state["state_id"])
    for event_id in cluster.get("event_ids", []):
        if event_id not in trend.get("evidence_memory_ids", []):
            trend.setdefault("evidence_memory_ids", []).append(event_id)
    trend["window_end"] = max(str(trend.get("window_end") or state["date"]), state["date"])
    if cluster.get("first_date"):
        trend["window_start"] = min(str(trend.get("window_start") or cluster["first_date"]), cluster["first_date"])
    confidence = _clip(trend.get("confidence", 0.5)) or 0.5
    trend["confidence"] = min(1.0, round(confidence + 0.02, 3))
    cluster["trend_id"] = trend["memory_id"]
    if cluster.get("role") == ROLE_NONE:
        cluster["role"] = ROLE_CURRENT
    return trend


def mark_improving(trend: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    trend["status"] = "improving"
    trend["window_end"] = max(str(trend.get("window_end") or state["date"]), state["date"])
    if state["state_id"] not in trend.get("evidence_state_ids", []):
        trend.setdefault("evidence_state_ids", []).append(state["state_id"])
    return trend


def mark_resolved(trend: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    trend["status"] = "resolved"
    trend["window_end"] = max(str(trend.get("window_end") or state["date"]), state["date"])
    return trend


def opposite_direction(direction: str) -> str | None:
    return OPPOSITE.get(direction)


def recompute_cluster_dates(cluster: dict[str, Any], states_by_id: dict[str, dict[str, Any]]) -> None:
    days = sorted(
        states_by_id[state_id]["date"]
        for state_id in cluster.get("state_ids", [])
        if state_id in states_by_id
    )
    cluster["dates"] = days
    cluster["first_date"] = days[0] if days else None
    cluster["last_date"] = days[-1] if days else None
    cluster["support_count"] = len(cluster.get("state_ids", []))
