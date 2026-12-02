"""JSON-only retrieval planning, separated from CareMemory evidence selection."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from carememory.llm_extractor import EVENT_CATEGORIES
from carememory.llm_memory import FACT_TYPES
from carememory.medical_safety import medical_safety_guard


INTENTS = {"explain_trend", "handoff_action", "preference", "event_lookup", "general"}
MEMORY_KINDS = {"profile", "fact", "trend", "daily_state", "event", "follow_up"}
EVENT_SCOPES = {"linked_only", "recent", "linked_and_recent"}
FACT_STATUSES = {"confirmed", "candidate"}
TREND_STATUSES = {"active", "improving", "resolved", "candidate", "monitoring", "closed"}
FOLLOW_UP_STATUSES = {"open", "closed"}

_DEFAULT_KIND_PARAMS: dict[str, dict[str, Any]] = {
    "profile": {},
    "daily_state": {"days": 3},
    "event": {"scope": "linked_only", "days": 3, "categories": [], "limit": 20, "min_importance": 0.0},
    "fact": {"statuses": ["confirmed"], "fact_types": [], "limit": 15},
    "trend": {"statuses": ["active", "improving", "resolved", "candidate"], "limit": 10},
    "follow_up": {"statuses_as_of": ["open", "closed"], "limit": 10},
}

INTENT_POLICY: dict[str, dict[str, Any]] = {
    "explain_trend": {
        "min_kinds": {"profile", "trend", "daily_state", "event", "follow_up"},
        "state_days": 7,
        "event_scope": "linked_only",
        "kind_params": {
            "daily_state": {"days": 7},
            "event": {"scope": "linked_only", "days": 7, "limit": 20},
            "follow_up": {"statuses_as_of": ["open", "closed"], "limit": 10},
        },
    },
    "handoff_action": {
        "min_kinds": {"profile", "follow_up", "trend", "event"},
        "state_days": 3,
        "event_scope": "linked_only",
        "kind_params": {
            "event": {"scope": "linked_only", "days": 3, "limit": 15},
            "follow_up": {"statuses_as_of": ["open"], "limit": 10},
            "trend": {"limit": 5},
        },
    },
    "preference": {
        "min_kinds": {"profile", "fact"},
        "state_days": 3,
        "event_scope": "linked_only",
        "kind_params": {
            "fact": {"statuses": ["confirmed"], "fact_types": ["preference", "care_preference"], "limit": 15},
        },
    },
    "event_lookup": {
        "min_kinds": {"profile", "event"},
        "state_days": 7,
        "event_scope": "recent",
        "kind_params": {
            "event": {"scope": "recent", "days": 7, "limit": 30},
            "daily_state": {"days": 7},
        },
    },
    "general": {
        "min_kinds": {"profile", "fact", "trend", "daily_state"},
        "state_days": 3,
        "event_scope": "linked_only",
        "kind_params": {
            "daily_state": {"days": 3},
            "fact": {"statuses": ["confirmed"], "fact_types": [], "limit": 15},
            "event": {"scope": "linked_only", "days": 3, "limit": 10},
        },
    },
}


class JsonCompleter(Protocol):
    def complete_json(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        model: str | None = None,
        thinking: bool = False,
    ) -> dict[str, Any]: ...


@dataclass(frozen=True)
class RetrievalPlan:
    resident_id: str | None
    intents: tuple[str, ...]
    as_of: str
    state_days: int
    memory_kinds: tuple[str, ...]
    event_scope: str
    kind_params: dict[str, Any] = field(default_factory=dict)
    raw_evidence_mode: str = "excerpt_only"
    clarification_needed: bool = False
    clarification_question: str | None = None
    router_source: str = "keyword"
    fallback_reason: str | None = None
    policy_applied: tuple[str, ...] = ()
    normalized_from: dict[str, Any] | None = None
    allowed_tools: tuple[str, ...] = ()
    max_tool_calls: int = 8


@dataclass(frozen=True)
class ToolRetrievalPlan:
    """Coordinator-facing plan: intent, scope, allow-list, and budget only."""

    intents: tuple[str, ...]
    state_days: int
    allowed_tools: tuple[str, ...]
    max_tool_calls: int = 8
    clarification_needed: bool = False
    clarification_question: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "intents": list(self.intents),
            "state_days": self.state_days,
            "allowed_tools": list(self.allowed_tools),
            "max_tool_calls": self.max_tool_calls,
            "clarification_needed": self.clarification_needed,
            "clarification_question": self.clarification_question,
        }


def detect_intents(question: str) -> list[str]:
    text = question.lower()
    compact = re.sub(r"[\s，。！？、,.!?]+", "", text)
    if compact in {
        "你好",
        "您好",
        "嗨",
        "hi",
        "hello",
        "谢谢",
        "谢谢你",
        "再见",
        "你是谁",
        "你能做什么",
        "怎么用",
        "帮助",
    }:
        return ["smalltalk"]
    intents: list[str] = []
    if any(token in text for token in ("why", "trend", "change", "为什么", "趋势", "变化", "下降", "改善")):
        intents.append("explain_trend")
    if any(token in text for token in ("handoff", "follow", "action", "交接", "跟进", "提醒", "注意")):
        intents.append("handoff_action")
    if any(token in text for token in ("preference", "prefer", "偏好", "喜欢", "适合")):
        intents.append("preference")
    if any(token in text for token in ("event", "record", "发生", "记录", "哪天")):
        intents.append("event_lookup")
    return list(dict.fromkeys(intents or ["general"]))


def plan_tool_retrieval(
    question: str,
    *,
    operation: str,
    resident_id: str | None,
    clarification_needed: bool = False,
) -> ToolRetrievalPlan:
    intents = detect_intents(question)
    if clarification_needed:
        return ToolRetrievalPlan(tuple(intents), 7, (), clarification_needed=True, clarification_question="请明确要查询或处理哪一位居民。")
    tools = list(_tools_for_intents(intents)) if resident_id else []
    if operation in {"handoff", "create_follow_up"} and resident_id:
        tools.extend(("search_resident_events", "get_resident_facts", "get_resident_trends", "get_open_followups", "get_evidence_chain"))
    if not resident_id and any(token in question for token in ("待办", "待跟进", "跟进事项", "任务")):
        tools.append("get_open_followups")
    return ToolRetrievalPlan(
        tuple(intents),
        14 if "explain_trend" in intents else 7,
        tuple(dict.fromkeys(tools)),
    )


def _merge_kind_params(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for kind, params in overlay.items():
        if kind not in MEMORY_KINDS or not isinstance(params, dict):
            continue
        bucket = merged.setdefault(kind, {})
        for key, value in params.items():
            bucket[key] = value
    return merged


def _clamp_kind_params(params: dict[str, Any], *, event_scope: str) -> tuple[dict[str, Any], list[str]]:
    """Clamp enums/ranges; drop illegal category/fact_type entries and note them."""
    notes: list[str] = []
    out = deepcopy(_DEFAULT_KIND_PARAMS)
    out = _merge_kind_params(out, params)

    days = int(out["daily_state"].get("days", 3))
    out["daily_state"]["days"] = min(14, max(1, days))

    event = out["event"]
    scope = str(event.get("scope") or event_scope)
    if scope not in EVENT_SCOPES:
        notes.append(f"dropped_invalid_event_scope:{scope}")
        scope = event_scope if event_scope in EVENT_SCOPES else "linked_only"
    event["scope"] = scope
    event["days"] = min(14, max(1, int(event.get("days", out["daily_state"]["days"]))))
    event["limit"] = min(50, max(1, int(event.get("limit", 20))))
    event["min_importance"] = min(1.0, max(0.0, float(event.get("min_importance", 0.0))))
    categories = event.get("categories") or []
    if not isinstance(categories, list):
        categories = []
    kept_cat = [item for item in categories if item in EVENT_CATEGORIES]
    if len(kept_cat) != len(categories):
        notes.append("dropped_invalid_event_categories")
    event["categories"] = kept_cat

    fact = out["fact"]
    statuses = [item for item in (fact.get("statuses") or ["confirmed"]) if item in FACT_STATUSES]
    fact["statuses"] = statuses or ["confirmed"]
    fact_types = fact.get("fact_types") or []
    if not isinstance(fact_types, list):
        fact_types = []
    kept_types = [item for item in fact_types if item in FACT_TYPES]
    if len(kept_types) != len(fact_types):
        notes.append("dropped_invalid_fact_types")
    fact["fact_types"] = kept_types
    fact["limit"] = min(30, max(1, int(fact.get("limit", 15))))

    trend = out["trend"]
    trend_statuses = [item for item in (trend.get("statuses") or list(TREND_STATUSES)) if item in TREND_STATUSES]
    trend["statuses"] = trend_statuses or ["active", "improving", "resolved", "candidate"]
    trend["limit"] = min(20, max(1, int(trend.get("limit", 10))))

    follow = out["follow_up"]
    fu_statuses = [item for item in (follow.get("statuses_as_of") or ["open", "closed"]) if item in FOLLOW_UP_STATUSES]
    follow["statuses_as_of"] = fu_statuses or ["open", "closed"]
    follow["limit"] = min(20, max(1, int(follow.get("limit", 10))))

    return out, notes


def normalize_plan(
    *,
    resident_id: str | None,
    intents: list[str] | tuple[str, ...],
    as_of: str,
    state_days: int,
    memory_kinds: list[str] | tuple[str, ...],
    event_scope: str,
    kind_params: dict[str, Any] | None = None,
    router_source: str,
    clarification_needed: bool = False,
    clarification_question: str | None = None,
    fallback_reason: str | None = None,
) -> RetrievalPlan:
    """Apply INTENT_POLICY: fill min kinds, merge/clamp kind_params, resolve scope/window."""
    intent_list = list(dict.fromkeys(intents))
    if clarification_needed:
        return RetrievalPlan(
            None,
            (),
            as_of,
            min(14, max(1, int(state_days))),
            (),
            "linked_only",
            deepcopy(_DEFAULT_KIND_PARAMS),
            clarification_needed=True,
            clarification_question=clarification_question,
            router_source=router_source,
            fallback_reason=fallback_reason,
        )

    normalized_from = {
        "memory_kinds": list(memory_kinds),
        "event_scope": event_scope,
        "state_days": state_days,
        "kind_params": deepcopy(kind_params or {}),
    }
    kinds = set(memory_kinds)
    policy_params = deepcopy(_DEFAULT_KIND_PARAMS)
    policy_days = int(state_days)
    policy_scope = event_scope if event_scope in EVENT_SCOPES else "linked_only"
    applied: list[str] = []

    for intent in intent_list:
        policy = INTENT_POLICY.get(intent)
        if not policy:
            continue
        applied.append(intent)
        kinds |= set(policy["min_kinds"])
        policy_days = max(policy_days, int(policy["state_days"]))
        policy_params = _merge_kind_params(policy_params, policy.get("kind_params") or {})
        # later intents may widen scope toward recent / linked_and_recent
        suggested = policy["event_scope"]
        if suggested == "recent" or policy_scope == "recent":
            policy_scope = "recent"
        elif suggested == "linked_and_recent" or policy_scope == "linked_and_recent":
            policy_scope = "linked_and_recent"
        elif "event_lookup" not in intent_list and event_scope == "linked_only":
            policy_scope = suggested

    if "event_lookup" in intent_list:
        policy_scope = "recent"
    elif event_scope in EVENT_SCOPES:
        # honor explicit router scope when it is at least as wide
        if event_scope == "recent":
            policy_scope = "recent"
        elif event_scope == "linked_and_recent" and policy_scope != "recent":
            policy_scope = "linked_and_recent"
        elif event_scope == "linked_only" and policy_scope == "linked_only":
            policy_scope = "linked_only"

    if not kinds:
        kinds = {"profile"}
    merged_params = _merge_kind_params(policy_params, kind_params or {})
    # keep event.scope aligned with resolved plan scope unless model overrode inside kind_params
    if not (kind_params or {}).get("event", {}).get("scope"):
        merged_params.setdefault("event", {})["scope"] = policy_scope
    clamped, clamp_notes = _clamp_kind_params(merged_params, event_scope=policy_scope)
    final_scope = clamped["event"]["scope"]
    final_days = max(int(state_days), int(clamped["daily_state"]["days"]), int(clamped["event"]["days"]))
    final_days = min(14, max(1, final_days))
    clamped["daily_state"]["days"] = max(int(clamped["daily_state"]["days"]), final_days) if "daily_state" in kinds else int(clamped["daily_state"]["days"])
    # state window follows the larger of policy/model days for kinds that use it
    if "daily_state" in kinds or "event" in kinds:
        window = max(int(clamped["daily_state"]["days"]), int(clamped["event"]["days"]), policy_days)
        final_days = min(14, window)
        clamped["daily_state"]["days"] = final_days
        if clamped["event"]["scope"] in {"recent", "linked_and_recent"}:
            clamped["event"]["days"] = max(int(clamped["event"]["days"]), final_days)

    return RetrievalPlan(
        resident_id,
        tuple(intent_list),
        as_of,
        final_days,
        tuple(sorted(kinds)),
        final_scope,
        clamped,
        router_source=router_source,
        fallback_reason=fallback_reason,
        policy_applied=tuple(applied + clamp_notes),
        normalized_from=normalized_from,
        allowed_tools=_tools_for_intents(intent_list),
        max_tool_calls=8,
    )


def _tools_for_intents(intents: list[str]) -> tuple[str, ...]:
    tools: list[str] = []
    if "preference" in intents:
        tools.append("get_resident_facts")
    if "explain_trend" in intents:
        tools.extend(("search_resident_events", "get_resident_trends", "get_evidence_chain"))
    if "event_lookup" in intents:
        tools.append("search_resident_events")
    if "handoff_action" in intents:
        tools.extend(("search_resident_events", "get_resident_facts", "get_resident_trends", "get_open_followups", "get_evidence_chain"))
    if intents == ["general"]:
        tools.extend(("search_resident_events", "get_resident_facts", "get_resident_trends"))
    return tuple(dict.fromkeys(tools))


class KeywordRetrievalRouter:
    """Deterministic baseline and safe fallback; it never guesses a resident."""

    def route(self, question: str, *, as_of: str, residents: list[dict[str, str]], **_: Any) -> RetrievalPlan:
        matches = [
            resident
            for resident in residents
            if any(name and name in question for name in (resident.get("display_name"), resident.get("full_name"), resident.get("form_of_address")))
        ]
        if len(matches) != 1:
            return normalize_plan(
                resident_id=None,
                intents=(),
                as_of=as_of,
                state_days=3,
                memory_kinds=(),
                event_scope="linked_only",
                router_source="keyword",
                clarification_needed=True,
                clarification_question="请明确要查询哪一位居民。",
            )
        intents = detect_intents(question)
        return normalize_plan(
            resident_id=matches[0]["resident_id"],
            intents=intents,
            as_of=as_of,
            state_days=3,
            memory_kinds=["profile"],
            event_scope="linked_only",
            router_source="keyword",
        )


class LLMRetrievalRouter:
    """DeepSeek candidate planner; local validation prevents it from selecting evidence."""

    system_prompt = """You are a CareMemory retrieval planner. Return one JSON object only, never an answer.
Do not diagnose, prescribe, recommend treatment, or infer care delivery. Choose only supplied resident IDs,
allowed intents and memory kinds. If the resident is not explicit, set clarification_needed true and do not guess.
Prefer filling kind_params (per-type days/limit/scope) when useful; local code will clamp and apply intent minimums."""

    def __init__(self, client: JsonCompleter, *, thinking: bool = False) -> None:
        self.client = client
        self.thinking = thinking

    def route(self, question: str, *, as_of: str, residents: list[dict[str, str]], run_id: str | None = None) -> RetrievalPlan:
        policy_digest = {
            intent: {"min_kinds": sorted(policy["min_kinds"]), "default_days": policy["state_days"], "default_event_scope": policy["event_scope"]}
            for intent, policy in INTENT_POLICY.items()
        }
        request = {
            "question": question,
            "as_of": as_of,
            "run_id": run_id,
            "residents": residents,
            "allowed_intents": sorted(INTENTS),
            "allowed_memory_kinds": sorted(MEMORY_KINDS),
            "allowed_event_categories": sorted(EVENT_CATEGORIES),
            "allowed_fact_types": sorted(FACT_TYPES),
            "intent_policy": policy_digest,
            "schema": {
                "resident_id": "string or null",
                "intents": ["allowed intent"],
                "as_of": "YYYY-MM-DD",
                "state_days": "integer 1-14",
                "memory_kinds": ["allowed kind"],
                "event_scope": "linked_only|recent|linked_and_recent",
                "kind_params": {
                    "daily_state": {"days": "1-14"},
                    "event": {"scope": "linked_only|recent|linked_and_recent", "days": "1-14", "categories": [], "limit": "1-50", "min_importance": "0-1"},
                    "fact": {"statuses": ["confirmed|candidate"], "fact_types": [], "limit": "1-30"},
                    "trend": {"statuses": [], "limit": "1-20"},
                    "follow_up": {"statuses_as_of": ["open|closed"], "limit": "1-20"},
                },
                "raw_evidence_mode": "excerpt_only",
                "clarification_needed": "boolean",
                "clarification_question": "short string or null",
            },
        }
        result = self.client.complete_json(
            [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": json.dumps(request, ensure_ascii=False)}],
            max_tokens=1000,
            thinking=self.thinking,
        )
        return validate_router_output(result, as_of=as_of, residents=residents)


def validate_router_output(value: Any, *, as_of: str, residents: list[dict[str, str]]) -> RetrievalPlan:
    if not isinstance(value, dict) or medical_safety_guard.is_unsafe(value):
        raise ValueError("unsafe or non-object router output")
    required = {"resident_id", "intents", "as_of", "state_days", "memory_kinds", "event_scope", "raw_evidence_mode", "clarification_needed", "clarification_question"}
    if not required.issubset(value) or value["as_of"] != as_of or value["raw_evidence_mode"] != "excerpt_only":
        raise ValueError("router schema mismatch")
    try:
        date.fromisoformat(as_of)
        state_days = int(value["state_days"])
    except (TypeError, ValueError) as error:
        raise ValueError("invalid date or state_days") from error
    intents, kinds = value["intents"], value["memory_kinds"]
    if (
        not isinstance(intents, list)
        or not isinstance(kinds, list)
        or not 1 <= state_days <= 14
        or not set(intents).issubset(INTENTS)
        or not set(kinds).issubset(MEMORY_KINDS)
        or value["event_scope"] not in EVENT_SCOPES
    ):
        raise ValueError("router enum out of range")
    clarification = value["clarification_needed"]
    if not isinstance(clarification, bool):
        raise ValueError("clarification_needed must be boolean")
    kind_params = value.get("kind_params") or {}
    if kind_params is not None and not isinstance(kind_params, dict):
        raise ValueError("kind_params must be an object")

    resident_ids = {resident["resident_id"] for resident in residents}
    resident_id = value["resident_id"]
    if clarification:
        if resident_id is not None or not isinstance(value["clarification_question"], str) or not value["clarification_question"].strip():
            raise ValueError("invalid clarification")
        return normalize_plan(
            resident_id=None,
            intents=(),
            as_of=as_of,
            state_days=state_days,
            memory_kinds=(),
            event_scope="linked_only",
            router_source="llm",
            clarification_needed=True,
            clarification_question=value["clarification_question"].strip(),
        )
    if resident_id not in resident_ids or not intents or not kinds:
        raise ValueError("invalid resident or empty route")
    return normalize_plan(
        resident_id=resident_id,
        intents=list(dict.fromkeys(intents)),
        as_of=as_of,
        state_days=state_days,
        memory_kinds=list(dict.fromkeys(kinds)),
        event_scope=value["event_scope"],
        kind_params=kind_params,
        router_source="llm",
    )
