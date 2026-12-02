"""Map extracted events onto daily-state dimension polarities."""

from __future__ import annotations

from typing import Any

DIMENSIONS = {"activity", "health", "sleep", "social", "mood_signal", "care_delivery"}
POLARITIES = {"concerning", "positive", "context", "care_gap", "neutral"}

_CONCERNING = (
    "疲倦",
    "未参加",
    "未参与",
    "缩短",
    "减少",
    "约吃",
    "半份",
    "六成",
    "七成",
    "休息",
    "incomplete",
    "fatigue",
    "did_not",
    "reduced",
    "shortened",
    "reported_fatigue",
    "walk_shortened",
    "reduced_meal",
)
_POSITIVE = (
    "探访",
    "戏曲",
    "通话",
    "积极",
    "family_contact",
    "participated",
    "改善",
    "交流时间增加",
    "社交参与较",
)
_CONTEXT = ("下雨", "阴雨", "噪声", "weather", "maintenance", "environmental")
_CARE_GAP = ("记录完整性", "仅收到", "记录缺失", "记录缺口", "care_record_incomplete", "one_record_missing")
_NEUTRAL = ("正常", "符合个人常态", "无异常", "记录完整")


def event_dimension(event: dict[str, Any]) -> str:
    category = str(event.get("category") or "context")
    return category if category in DIMENSIONS else "context"


def _blob(event: dict[str, Any]) -> str:
    return " ".join(
        str(event.get(key) or "")
        for key in ("predicate", "value", "source_excerpt")
    )


def event_polarity(event: dict[str, Any]) -> str:
    if event.get("polarity") in POLARITIES:
        return str(event["polarity"])
    category = str(event.get("category") or "")
    blob = _blob(event)
    if category == "care_delivery" or any(token in blob for token in _CARE_GAP):
        return "care_gap"
    if category == "context" or any(token in blob for token in _CONTEXT):
        return "context"
    if any(token in blob for token in _CONCERNING):
        return "concerning"
    if any(token in blob for token in _POSITIVE):
        return "positive"
    if any(token in blob for token in _NEUTRAL):
        return "neutral"
    if category in {"social", "mood_signal"}:
        return "positive"
    if category in {"activity", "health", "sleep"}:
        return "concerning"
    return "neutral"


def polarity_to_direction(polarity: str) -> str | None:
    if polarity == "concerning":
        return "down"
    if polarity == "positive":
        return "positive"
    if polarity == "care_gap":
        return "down"
    return None
