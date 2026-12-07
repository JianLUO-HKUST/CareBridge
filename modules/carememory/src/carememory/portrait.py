"""Read-time portrait projection: seed profile + confirmed Facts."""

from __future__ import annotations

from typing import Any

from carememory.fact_cluster import facts_valid_as_of, normalize_text


def fact_display_text(fact: dict[str, Any]) -> str:
    content = str(fact.get("content") or "").strip()
    if content:
        return content
    predicate = str(fact.get("predicate") or "").strip()
    value = str(fact.get("value") or "").strip()
    if predicate and value:
        return f"{predicate}：{value}"
    return predicate or value or fact.get("memory_id", "")


def topic_key_of(fact: dict[str, Any]) -> str:
    raw = fact.get("topic_key") or fact.get("predicate") or ""
    return normalize_text(raw)


def build_portrait(
    profile: dict[str, Any],
    facts: list[dict[str, Any]],
    *,
    as_of: str,
    suppressed_topics: set[str] | None = None,
) -> dict[str, Any]:
    """Compose portrait blocks from seed roster + confirmed facts.

    ``suppressed_topics`` holds normalized topic keys of seed preferences that
    caregivers explicitly removed; they are dropped from the seed layer only.
    """
    suppressed = {normalize_text(t) for t in (suppressed_topics or set())}
    confirmed = facts_valid_as_of(facts, resident_id=profile.get("resident_id"), as_of=as_of, statuses={"confirmed"})
    # Prefer newest valid_from on topic collision.
    confirmed.sort(key=lambda row: (str(row.get("valid_from") or ""), str(row.get("memory_id") or "")), reverse=True)

    by_topic: dict[str, dict[str, Any]] = {}
    for fact in confirmed:
        topic = topic_key_of(fact)
        if not topic or topic in by_topic:
            continue
        by_topic[topic] = fact

    preferences: list[dict[str, Any]] = []
    care_preferences: list[dict[str, Any]] = []
    usual: dict[str, dict[str, Any]] = {}

    for text in profile.get("preferences") or []:
        label = str(text).strip()
        if not label or normalize_text(label) in suppressed:
            continue
        preferences.append({"text": label, "source": "seed", "topic_key": normalize_text(label)})

    seed_usual = profile.get("usual") or {}
    if isinstance(seed_usual, dict):
        for key, value in seed_usual.items():
            label = str(value).strip() if value is not None else ""
            if not label:
                continue
            usual[str(key)] = {"text": label, "source": "seed", "topic_key": normalize_text(key)}

    seed_pref_topics = {row["topic_key"] for row in preferences}
    for topic, fact in by_topic.items():
        fact_type = str(fact.get("fact_type") or "baseline_context")
        entry = {
            "text": fact_display_text(fact),
            "source": "fact",
            "fact_id": fact.get("memory_id"),
            "topic_key": topic,
            "valid_from": fact.get("valid_from"),
            "fact_type": fact_type,
        }
        if fact_type == "preference":
            # Fact wins same topic over seed.
            preferences = [row for row in preferences if row.get("topic_key") != topic]
            preferences.append(entry)
            seed_pref_topics.discard(topic)
        elif fact_type == "care_preference":
            care_preferences.append(entry)
        elif fact_type in {"routine", "baseline_context"}:
            key = str(fact.get("predicate") or topic)[:32]
            # Overwrite seed usual when topic matches key or existing topic_key.
            drop_keys = [k for k, row in usual.items() if normalize_text(k) == topic or row.get("topic_key") == topic]
            for k in drop_keys:
                usual.pop(k, None)
            usual[key] = entry

    return {
        "preferences": preferences,
        "usual": usual,
        "care_preferences": care_preferences,
    }


def portrait_preference_texts(portrait: dict[str, Any]) -> list[str]:
    return [str(row.get("text") or "") for row in portrait.get("preferences") or [] if row.get("text")]


def portrait_usual_summary(portrait: dict[str, Any]) -> str:
    usual = portrait.get("usual") or {}
    if not usual:
        return ""
    parts = []
    for key in ("eating", "activity", "sleep", "social"):
        row = usual.get(key)
        if isinstance(row, dict) and row.get("text"):
            parts.append(str(row["text"]))
    if parts:
        return "；".join(parts)
    # Fallback: first few values
    for row in usual.values():
        if isinstance(row, dict) and row.get("text"):
            parts.append(str(row["text"]))
        if len(parts) >= 2:
            break
    return "；".join(parts)
