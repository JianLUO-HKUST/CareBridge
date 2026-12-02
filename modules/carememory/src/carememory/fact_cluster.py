"""Evidence-cluster and fact-slot helpers for incremental Fact formation."""

from __future__ import annotations

from datetime import date
from typing import Any

from carememory.ids import new_id, stable_id
from carememory.llm_memory import FACT_TYPES, _clip, _is_iso_day, _unsafe

# Frozen first-version thresholds (design doc).
MIN_DISTINCT_DATES = 2
MIN_SPAN_DAYS = 3
MIN_SUPPORT = 2

CLUSTER_ACTIVE = "active"
CLUSTER_ABSORBED = "absorbed"
CLUSTER_CONTESTED = "contested"
ROLE_CURRENT = "current"
ROLE_HISTORICAL = "historical"
ROLE_NONE = "none"

ACTIVE_FACT_STATUSES = {"candidate", "confirmed", "contested"}


def normalize_text(value: Any) -> str:
    return " ".join(str(value).strip().lower().split())


def evidence_cluster_key(event: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(event["resident_id"]),
        str(event.get("category", "context")),
        normalize_text(event.get("predicate", "")),
        normalize_text(event.get("value", "")),
    )


def fact_slot_key(resident_id: str, predicate: Any) -> tuple[str, str]:
    return (str(resident_id), normalize_text(predicate))


def make_cluster_id(key: tuple[str, str, str, str]) -> str:
    return stable_id("fact-cluster", *key)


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
    if int(cluster.get("support_count", 0)) < MIN_SUPPORT:
        return False
    if cluster_span_days(cluster) < MIN_SPAN_DAYS:
        return False
    if _unsafe(cluster.get("predicate"), cluster.get("value")):
        return False
    return True


def empty_cluster(key: tuple[str, str, str, str], *, predicate: str, value: str) -> dict[str, Any]:
    resident_id, category, _, _ = key
    return {
        "cluster_id": make_cluster_id(key),
        "resident_id": resident_id,
        "category": category,
        "predicate": predicate,
        "value": value,
        "normalized_predicate": key[2],
        "normalized_value": key[3],
        "event_ids": [],
        "observation_ids": [],
        "dates": [],
        "first_date": None,
        "last_date": None,
        "support_count": 0,
        "status": CLUSTER_ACTIVE,
        "role": ROLE_NONE,
        "fact_id": None,
        "absorbed_into": None,
        "llm_generated": False,
    }


def add_event_to_cluster(cluster: dict[str, Any], event: dict[str, Any]) -> bool:
    """Add event into cluster. Returns True if cluster membership changed."""
    event_id = event["memory_id"]
    if event_id in cluster["event_ids"]:
        return False
    cluster["event_ids"].append(event_id)
    for obs_id in event.get("source_observation_ids", []):
        if obs_id not in cluster["observation_ids"]:
            cluster["observation_ids"].append(obs_id)
    day = event["occurred_at"][:10]
    if day not in cluster["dates"]:
        cluster["dates"].append(day)
        cluster["dates"] = sorted(cluster["dates"])
    cluster["first_date"] = cluster["dates"][0]
    cluster["last_date"] = cluster["dates"][-1]
    cluster["support_count"] = len(cluster["event_ids"])
    if not cluster.get("predicate"):
        cluster["predicate"] = str(event.get("predicate", ""))
    if not cluster.get("value"):
        cluster["value"] = str(event.get("value", ""))
    return True


def active_fact_for_slot(facts: list[dict[str, Any]], resident_id: str, predicate: Any) -> dict[str, Any] | None:
    slot = fact_slot_key(resident_id, predicate)
    matches = [
        row
        for row in facts
        if fact_slot_key(row["resident_id"], row["predicate"]) == slot
        and row.get("status") in ACTIVE_FACT_STATUSES
        and not row.get("valid_to")
    ]
    if not matches:
        return None
    # Prefer confirmed, then contested, then newest candidate.
    matches.sort(key=lambda row: (0 if row.get("status") == "confirmed" else 1 if row.get("status") == "contested" else 2, row.get("as_of", ""), row.get("memory_id", "")))
    return matches[0]


def facts_valid_as_of(facts: list[dict[str, Any]], *, resident_id: str | None = None, as_of: str, statuses: set[str] | None = None) -> list[dict[str, Any]]:
    allowed = statuses or {"confirmed"}
    rows = []
    for row in facts:
        if resident_id and row.get("resident_id") != resident_id:
            continue
        if row.get("status") not in allowed:
            continue
        valid_from = str(row.get("valid_from") or "")
        valid_to = row.get("valid_to")
        if valid_from and valid_from > as_of:
            continue
        if valid_to and str(valid_to) <= as_of:
            continue
        rows.append(row)
    return rows


def local_reinforce(fact: dict[str, Any], cluster: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    event_id = event["memory_id"]
    if event_id not in fact["evidence_event_ids"]:
        fact["evidence_event_ids"].append(event_id)
    for obs_id in event.get("source_observation_ids", []):
        if obs_id not in fact.get("evidence_observation_ids", []):
            fact.setdefault("evidence_observation_ids", []).append(obs_id)
    fact["support_count"] = max(int(fact.get("support_count", 0)), int(cluster.get("support_count", 0)), len(fact["evidence_event_ids"]))
    confidence = _clip(fact.get("confidence", 0.5)) or 0.5
    fact["confidence"] = min(1.0, round(confidence + 0.02, 3))
    fact["relation"] = "reinforces"
    fact["cluster_id"] = cluster["cluster_id"]
    cluster["fact_id"] = fact["memory_id"]
    if cluster.get("role") == ROLE_NONE:
        cluster["role"] = ROLE_CURRENT
    return fact


def absorb_cluster(primary: dict[str, Any], secondary: dict[str, Any], facts: list[dict[str, Any]]) -> None:
    if primary["cluster_id"] == secondary["cluster_id"]:
        return
    for event_id in secondary.get("event_ids", []):
        if event_id not in primary["event_ids"]:
            primary["event_ids"].append(event_id)
    for obs_id in secondary.get("observation_ids", []):
        if obs_id not in primary["observation_ids"]:
            primary["observation_ids"].append(obs_id)
    primary["dates"] = sorted(set(primary.get("dates", [])) | set(secondary.get("dates", [])))
    primary["first_date"] = primary["dates"][0] if primary["dates"] else None
    primary["last_date"] = primary["dates"][-1] if primary["dates"] else None
    primary["support_count"] = len(primary["event_ids"])
    secondary["status"] = CLUSTER_ABSORBED
    secondary["absorbed_into"] = primary["cluster_id"]
    secondary["role"] = ROLE_NONE
    for fact in facts:
        if fact.get("cluster_id") == secondary["cluster_id"] or fact.get("memory_id") == secondary.get("fact_id"):
            fact["cluster_id"] = primary["cluster_id"]
            for event_id in primary["event_ids"]:
                if event_id not in fact["evidence_event_ids"]:
                    fact["evidence_event_ids"].append(event_id)
            fact["support_count"] = max(int(fact.get("support_count", 0)), primary["support_count"])
            fact["relation"] = "reinforces"
    primary["fact_id"] = primary.get("fact_id") or secondary.get("fact_id")
    secondary["fact_id"] = None


def mark_contested(slot_fact: dict[str, Any], old_cluster: dict[str, Any] | None, new_cluster: dict[str, Any], new_fact: dict[str, Any]) -> None:
    slot_fact["status"] = "contested"
    cluster_ids = list(dict.fromkeys([*(slot_fact.get("cluster_ids") or []), old_cluster["cluster_id"] if old_cluster else None, new_cluster["cluster_id"]]))
    slot_fact["cluster_ids"] = [cid for cid in cluster_ids if cid]
    new_fact["status"] = "contested"
    new_fact["relation"] = "contradicts"
    new_cluster["status"] = CLUSTER_CONTESTED
    if old_cluster:
        old_cluster["status"] = CLUSTER_CONTESTED


def apply_supersede(old_fact: dict[str, Any], new_fact: dict[str, Any], old_cluster: dict[str, Any] | None, new_cluster: dict[str, Any] | None, *, valid_to: str) -> None:
    old_fact["status"] = "superseded"
    old_fact["valid_to"] = valid_to
    old_fact["relation"] = "supersedes"
    new_fact["status"] = "confirmed"
    new_fact["valid_to"] = None
    new_fact["relation"] = "supersedes"
    new_fact["supersedes"] = old_fact["memory_id"]
    if old_cluster:
        old_cluster["role"] = ROLE_HISTORICAL
        old_cluster["status"] = CLUSTER_ACTIVE
        old_cluster["fact_id"] = old_fact["memory_id"]
    if new_cluster:
        new_cluster["role"] = ROLE_CURRENT
        new_cluster["status"] = CLUSTER_ACTIVE
        new_cluster["fact_id"] = new_fact["memory_id"]
        new_fact["cluster_id"] = new_cluster["cluster_id"]


def values_compatible(left: Any, right: Any) -> bool:
    return normalize_text(left) == normalize_text(right)


def topic_slot_key(resident_id: str, fact_type: Any, topic_key: Any) -> tuple[str, str, str]:
    return (str(resident_id), normalize_text(fact_type), normalize_text(topic_key))


def active_fact_for_topic(
    facts: list[dict[str, Any]],
    resident_id: str,
    fact_type: Any,
    topic_key: Any,
) -> dict[str, Any] | None:
    slot = topic_slot_key(resident_id, fact_type, topic_key)
    matches = [
        row
        for row in facts
        if topic_slot_key(row["resident_id"], row.get("fact_type"), row.get("topic_key") or row.get("predicate")) == slot
        and row.get("status") in ACTIVE_FACT_STATUSES
        and not row.get("valid_to")
    ]
    if not matches:
        return None
    matches.sort(
        key=lambda row: (
            0 if row.get("status") == "confirmed" else 1 if row.get("status") == "contested" else 2,
            row.get("as_of", ""),
            row.get("memory_id", ""),
        )
    )
    return matches[0]


def window_dates_eligible(dates: list[str]) -> bool:
    days = sorted({str(day)[:10] for day in dates if _is_iso_day(str(day)[:10])})
    if len(days) < MIN_DISTINCT_DATES:
        return False
    span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days
    return span >= MIN_SPAN_DAYS


def reinforce_fact_with_events(fact: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    for event in events:
        event_id = event["memory_id"]
        if event_id not in fact.setdefault("evidence_event_ids", []):
            fact["evidence_event_ids"].append(event_id)
        for obs_id in event.get("source_observation_ids", []):
            if obs_id not in fact.setdefault("evidence_observation_ids", []):
                fact["evidence_observation_ids"].append(obs_id)
    fact["support_count"] = max(int(fact.get("support_count", 0)), len(fact.get("evidence_event_ids") or []))
    confidence = _clip(fact.get("confidence", 0.5)) or 0.5
    fact["confidence"] = min(1.0, round(confidence + 0.02, 3))
    fact["relation"] = "reinforces"
    return fact


def validate_fact_against_window(
    item: Any,
    *,
    resident_id: str,
    as_of: str,
    allowed_event_ids: set[str],
    events_by_id: dict[str, dict[str, Any]],
    observations_by_id: dict[str, dict[str, Any]],
    existing_facts: list[dict[str, Any]],
    index: int,
) -> dict[str, Any] | None:
    """Validate a consolidation candidate against the material-event pack (not a literal cluster)."""
    if not isinstance(item, dict):
        return None
    required = {
        "subject",
        "predicate",
        "value",
        "fact_type",
        "valid_from",
        "evidence_event_ids",
        "confidence",
        "relation",
    }
    if not required.issubset(item) or item["subject"] != resident_id:
        return None
    if item["fact_type"] not in FACT_TYPES or item["relation"] not in {"new", "reinforces", "supersedes", "contradicts"}:
        return None
    topic_key = normalize_text(item.get("topic_key") or item.get("predicate") or "")
    if not topic_key:
        return None
    valid_to = item.get("valid_to")
    if not _is_iso_day(item["valid_from"]) or (valid_to and not _is_iso_day(valid_to)):
        return None
    if str(item["valid_from"]) > as_of or str(valid_to or as_of) > as_of:
        return None
    if _unsafe(item.get("predicate"), item.get("value"), item.get("topic_key")):
        return None

    event_ids = [
        str(value)
        for value in item.get("evidence_event_ids") or []
        if str(value) in events_by_id and str(value) in allowed_event_ids
    ]
    event_ids = list(dict.fromkeys(event_ids))
    evidence_dates = {events_by_id[event_id]["occurred_at"][:10] for event_id in event_ids}
    relation = item["relation"]

    if relation == "reinforces":
        target_id = str(item.get("target_fact_id") or item.get("supersedes") or "")
        target = next((row for row in existing_facts if row.get("memory_id") == target_id), None)
        if target is None or not event_ids:
            return None
        if any(events_by_id[eid]["resident_id"] != resident_id for eid in event_ids):
            return None
    else:
        if len(event_ids) < MIN_SUPPORT or len(evidence_dates) < MIN_DISTINCT_DATES:
            return None
        if not window_dates_eligible(sorted(evidence_dates)):
            return None
        if any(
            events_by_id[event_id]["resident_id"] != resident_id or events_by_id[event_id]["occurred_at"][:10] > as_of
            for event_id in event_ids
        ):
            return None
        if relation == "new" and active_fact_for_topic(existing_facts, resident_id, item["fact_type"], topic_key):
            return None
        if relation in {"contradicts", "supersedes"}:
            target_id = str(item.get("target_fact_id") or item.get("supersedes") or "")
            target = next((row for row in existing_facts if row.get("memory_id") == target_id), None)
            if target is None:
                return None

    observation_ids = []
    for event_id in event_ids:
        for obs_id in events_by_id[event_id].get("source_observation_ids") or []:
            if obs_id in observations_by_id and obs_id not in observation_ids:
                observation_ids.append(obs_id)
    # Allow model-provided observation ids that exist.
    for obs_id in item.get("evidence_observation_ids") or []:
        sid = str(obs_id)
        if sid in observations_by_id and sid not in observation_ids:
            if observations_by_id[sid].get("resident_id") not in {None, resident_id}:
                return None
            observation_ids.append(sid)

    confidence = _clip(item["confidence"])
    if confidence is None:
        return None

    return {
        "memory_id": new_id(),
        "resident_id": resident_id,
        "kind": "fact",
        "subject": resident_id,
        "predicate": str(item["predicate"]).strip(),
        "value": str(item["value"]).strip(),
        "topic_key": topic_key,
        "fact_type": item["fact_type"],
        "valid_from": item["valid_from"],
        "valid_to": valid_to,
        "evidence_event_ids": event_ids,
        "evidence_observation_ids": observation_ids,
        "support_count": max(int(item.get("support_count") or 0), len(event_ids)),
        "confidence": confidence,
        "relation": relation,
        "status": "candidate",
        "as_of": as_of,
        "target_fact_id": item.get("target_fact_id") or item.get("supersedes"),
        "supersedes": item.get("supersedes") or (item.get("target_fact_id") if relation == "supersedes" else None),
        "cluster_id": None,
    }


def validate_fact_against_cluster(
    item: Any,
    *,
    resident_id: str,
    as_of: str,
    cluster: dict[str, Any],
    events_by_id: dict[str, dict[str, Any]],
    observations_by_id: dict[str, dict[str, Any]],
    index: int,
) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    required = {"subject", "predicate", "value", "fact_type", "valid_from", "valid_to", "evidence_event_ids", "evidence_observation_ids", "support_count", "confidence", "relation"}
    if not required.issubset(item) or item["subject"] != resident_id or item["fact_type"] not in FACT_TYPES or item["relation"] not in {"new", "reinforces", "supersedes", "contradicts"}:
        return None
    if normalize_text(item["predicate"]) != cluster["normalized_predicate"] or normalize_text(item["value"]) != cluster["normalized_value"]:
        return None
    if not _is_iso_day(item["valid_from"]) or (item["valid_to"] and not _is_iso_day(item["valid_to"])) or str(item["valid_from"]) > as_of or str(item.get("valid_to") or as_of) > as_of:
        return None
    allowed_events = set(cluster.get("event_ids", []))
    event_ids = [str(value) for value in item["evidence_event_ids"] if str(value) in events_by_id and str(value) in allowed_events]
    observation_ids = [str(value) for value in item["evidence_observation_ids"] if str(value) in observations_by_id]
    evidence_dates = {events_by_id[event_id]["occurred_at"][:10] for event_id in event_ids}
    if len(set(event_ids)) < MIN_DISTINCT_DATES or len(evidence_dates) < MIN_DISTINCT_DATES:
        return None
    if any(events_by_id[event_id]["resident_id"] != resident_id or events_by_id[event_id]["occurred_at"][:10] > as_of for event_id in event_ids):
        return None
    if any(observations_by_id[obs_id].get("resident_id") not in {None, resident_id} for obs_id in observation_ids) or _unsafe(item["predicate"], item["value"]):
        return None
    confidence = _clip(item["confidence"])
    if confidence is None:
        return None
    return {
        "memory_id": new_id(),
        "resident_id": resident_id,
        "kind": "fact",
        "subject": resident_id,
        "predicate": str(item["predicate"]).strip(),
        "value": str(item["value"]).strip(),
        "fact_type": item["fact_type"],
        "valid_from": item["valid_from"],
        "valid_to": item["valid_to"],
        "evidence_event_ids": event_ids,
        "evidence_observation_ids": observation_ids,
        "support_count": max(int(item["support_count"]), len(event_ids)),
        "confidence": confidence,
        "relation": item["relation"],
        "status": "candidate",
        "as_of": as_of,
        "cluster_id": cluster["cluster_id"],
        "cluster_ids": [cluster["cluster_id"]],
    }
