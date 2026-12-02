"""Type-aware, run-scoped evidence retrieval driven by a validated router plan."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from carememory.demo_data import RESIDENT_WANG
from carememory.retrieval_router import KeywordRetrievalRouter, LLMRetrievalRouter, RetrievalPlan
from carememory.run_store import read_jsonl, resolve_run_dir
from carememory.store import MemoryStore, public_name


def _status_as_of(task: dict[str, Any], as_of: str) -> str:
    if task.get("closed_at") and task["closed_at"][:10] <= as_of:
        return "closed"
    return "open" if task.get("created_at", "9999")[:10] <= as_of else "not_created"


def _excerpt(text: str, limit: int = 60) -> str:
    text = str(text or "").strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


class TypeAwareRetriever:
    """Select only evidence kinds authorized by an LLM or keyword retrieval plan."""

    def __init__(
        self,
        data_root: Path,
        run_id: str | None = None,
        *,
        router: Any | None = None,
        router_mode: str = "auto",
        router_thinking: bool = False,
        demo_trend_patch: bool = False,
        db_path: Path | str | None = None,
    ) -> None:
        if router_mode not in {"auto", "llm", "keyword"}:
            raise ValueError("router_mode must be auto, llm, or keyword")
        self.data_root, self.router_mode = data_root, router_mode
        self.router_thinking = router_thinking
        self.demo_trend_patch = demo_trend_patch
        self.router = router
        self._load_source(data_root, run_id, db_path)
        self._events_by_resident = self._index_by_resident(self.events)
        self._states_by_resident = self._index_by_resident(self.states)
        self._facts_by_resident = self._index_by_resident(self.facts)
        self._trends_by_resident = self._index_by_resident(self.trends)
        self._follow_ups_by_resident = self._index_by_resident(self.follow_ups)

    def _load_source(self, data_root: Path, run_id: str | None, db_path: Path | str | None) -> None:
        if db_path is not None:
            store = MemoryStore.connect(db_path)
            try:
                memory = store.load_memory()
            finally:
                store.close()
            self.profiles = memory["profiles"]
            self.events = memory["events"]
            self.states = memory["daily_states"]
            self.facts = memory["facts"]
            self.trends = memory["trends"]
            self.follow_ups = memory["follow_ups"]
            self.run_dir = Path(db_path)
            return
        self.profiles = json.loads((data_root / "generated" / "profiles.json").read_text(encoding="utf-8"))
        self.run_dir = resolve_run_dir(data_root / "derived", run_id)
        self.events = read_jsonl(self.run_dir / "llm_events.jsonl") or read_jsonl(self.run_dir / "rule_events.jsonl")
        self.states = read_jsonl(self.run_dir / "daily_states.jsonl") or read_jsonl(self.run_dir / "rule_daily_states.jsonl")
        self.facts = read_jsonl(self.run_dir / "llm_facts.jsonl") or read_jsonl(self.run_dir / "rule_facts.jsonl")
        self.trends = read_jsonl(self.run_dir / "llm_trends.jsonl") or read_jsonl(self.run_dir / "rule_trends.jsonl")
        follow_up_path = self.run_dir / "llm_follow_ups.json"
        fallback = self.run_dir / "rule_follow_ups.json"
        target = follow_up_path if follow_up_path.exists() else fallback
        self.follow_ups = json.loads(target.read_text(encoding="utf-8")) if target.exists() else []

    @staticmethod
    def _index_by_resident(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        indexed: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            indexed.setdefault(str(row.get("resident_id")), []).append(row)
        return indexed

    @property
    def residents(self) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        for row in self.profiles:
            item = {
                "resident_id": row["resident_id"],
                "display_name": row.get("form_of_address") or row.get("display_name") or public_name(row),
                "full_name": str(row.get("full_name") or ""),
                "form_of_address": str(row.get("form_of_address") or ""),
            }
            rows.append(item)
        return rows

    def plan(self, question: str, as_of: str = "2026-08-30") -> RetrievalPlan:
        if self.router_mode == "keyword":
            return KeywordRetrievalRouter().route(question, as_of=as_of, residents=self.residents)
        router = self.router or self._default_llm_router()
        if router is None:
            return self._fallback(question, as_of, "LLM router unavailable: API key is not configured")
        try:
            return router.route(question, as_of=as_of, residents=self.residents, run_id=self.run_dir.name)
        except Exception as error:
            return self._fallback(question, as_of, f"LLM router failed: {error}")

    def _default_llm_router(self) -> LLMRetrievalRouter | None:
        try:
            from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig

            return LLMRetrievalRouter(
                DeepSeekChatClient(DeepSeekConfig.load(self.data_root.parent / "config" / "deepseek.local.toml")),
                thinking=self.router_thinking,
            )
        except Exception:
            return None

    def _fallback(self, question: str, as_of: str, reason: str) -> RetrievalPlan:
        plan = KeywordRetrievalRouter().route(question, as_of=as_of, residents=self.residents)
        return RetrievalPlan(**{**plan.__dict__, "router_source": "fallback", "fallback_reason": reason})

    def retrieve(self, plan: RetrievalPlan) -> dict[str, Any]:
        audit = {
            "router_source": plan.router_source,
            "fallback_reason": plan.fallback_reason,
            "validated_plan": self._plan_dict(plan),
            "requested_memory_kinds": list(plan.memory_kinds),
            "policy_applied": list(plan.policy_applied),
            "normalized_from": plan.normalized_from,
            "kind_params": plan.kind_params,
            "thinking_enabled": self.router_thinking,
        }
        if plan.clarification_needed:
            return {
                "run_id": self.run_dir.name,
                "plan": self._plan_dict(plan),
                "clarification_needed": True,
                "clarification_question": plan.clarification_question,
                "router_audit": {**audit, "returned_counts": {}, "truncated_counts": {}},
            }
        assert plan.resident_id is not None
        params = plan.kind_params or {}
        profile_row = next(row for row in self.profiles if row["resident_id"] == plan.resident_id)
        state_days = int((params.get("daily_state") or {}).get("days", plan.state_days))
        start = (date.fromisoformat(plan.as_of) - timedelta(days=state_days - 1)).isoformat()
        events_by_id = {row["memory_id"]: row for row in self.events}
        states_by_id = {row["state_id"]: row for row in self.states}

        truncated: dict[str, int] = {}
        trends: list[dict[str, Any]] = []
        if "trend" in plan.memory_kinds:
            trend_params = params.get("trend") or {}
            allowed = set(trend_params.get("statuses") or [])
            limit = int(trend_params.get("limit", 10))
            raw_trends = [
                self._trend_snapshot(row, plan.as_of, events_by_id, states_by_id)
                for row in self._trends_by_resident.get(plan.resident_id, [])
                if row.get("detected_on", "") <= plan.as_of
            ]
            if allowed:
                raw_trends = [row for row in raw_trends if row.get("status") in allowed]
            raw_trends.sort(
                key=lambda row: (
                    0 if row.get("status") in {"active", "improving"} else 1,
                    # ISO dates sort ascending; negate by reversing string compare via tuple trick
                    tuple(-ord(c) for c in row.get("detected_on", "")),
                )
            )
            if len(raw_trends) > limit:
                truncated["trends"] = len(raw_trends) - limit
            trends = raw_trends[:limit]

        linked_event_ids = {key for trend in trends for key in trend.get("evidence_memory_ids", [])}
        event_params = params.get("event") or {}
        event_scope = str(event_params.get("scope") or plan.event_scope)
        event_days = int(event_params.get("days", plan.state_days))
        event_start = (date.fromisoformat(plan.as_of) - timedelta(days=event_days - 1)).isoformat()
        events: list[dict[str, Any]] = []
        if "event" in plan.memory_kinds:
            pool = self._events_by_resident.get(plan.resident_id, [])
            selected = []
            for row in pool:
                day = row["occurred_at"][:10]
                if day > plan.as_of:
                    continue
                in_recent = day >= event_start
                in_linked = row["memory_id"] in linked_event_ids
                if event_scope == "recent" and in_recent:
                    selected.append(row)
                elif event_scope == "linked_only" and in_linked:
                    selected.append(row)
                elif event_scope == "linked_and_recent" and (in_recent or in_linked):
                    selected.append(row)
            categories = set(event_params.get("categories") or [])
            if categories:
                selected = [row for row in selected if row.get("category") in categories]
            min_importance = float(event_params.get("min_importance", 0.0))
            if min_importance > 0:
                selected = [row for row in selected if float(row.get("importance") or 0) >= min_importance]
            selected.sort(key=lambda row: (row.get("occurred_at", ""), float(row.get("importance") or 0), float(row.get("confidence") or 0)), reverse=True)
            limit = int(event_params.get("limit", 20))
            if len(selected) > limit:
                truncated["events"] = len(selected) - limit
            events = selected[:limit]

        facts: list[dict[str, Any]] = []
        if "fact" in plan.memory_kinds:
            fact_params = params.get("fact") or {}
            statuses = set(fact_params.get("statuses") or ["confirmed"])
            fact_types = set(fact_params.get("fact_types") or [])
            selected = []
            for row in self._facts_by_resident.get(plan.resident_id, []):
                if row.get("status") not in statuses:
                    continue
                if str(row.get("valid_from") or "0000-01-01") > plan.as_of:
                    continue
                if row.get("valid_to") and str(row["valid_to"]) <= plan.as_of:
                    continue
                fact_type = row.get("fact_type")
                if fact_types and fact_type not in fact_types and fact_type not in (None, ""):
                    continue
                selected.append(row)
            selected.sort(key=lambda row: float(row.get("confidence") or 0), reverse=True)
            # keep one current fact per predicate
            deduped: list[dict[str, Any]] = []
            seen: set[str] = set()
            for row in selected:
                key = str(row.get("predicate") or row.get("memory_id"))
                if key in seen:
                    continue
                seen.add(key)
                deduped.append(row)
            limit = int(fact_params.get("limit", 15))
            if len(deduped) > limit:
                truncated["facts"] = len(deduped) - limit
            facts = deduped[:limit]

        states: list[dict[str, Any]] = []
        if "daily_state" in plan.memory_kinds:
            states = [
                row
                for row in self._states_by_resident.get(plan.resident_id, [])
                if start <= row["date"] <= plan.as_of
            ]
            states.sort(key=lambda row: row.get("date", ""))

        follow_ups: list[dict[str, Any]] = []
        if "follow_up" in plan.memory_kinds:
            fu_params = params.get("follow_up") or {}
            allowed_status = set(fu_params.get("statuses_as_of") or ["open", "closed"])
            selected = []
            for row in self._follow_ups_by_resident.get(plan.resident_id, []):
                status = _status_as_of(row, plan.as_of)
                if status == "not_created" or status not in allowed_status:
                    continue
                selected.append({**row, "status_as_of": status})
            selected.sort(key=lambda row: (0 if row["status_as_of"] == "open" else 1, row.get("created_at", "")), reverse=False)
            limit = int(fu_params.get("limit", 10))
            if len(selected) > limit:
                truncated["follow_ups"] = len(selected) - limit
            follow_ups = selected[:limit]

        result = {
            "run_id": self.run_dir.name,
            "plan": self._plan_dict(plan),
            "profile": (
                {
                    key: profile_row[key]
                    for key in ("display_name", "full_name", "form_of_address", "sex", "birth_date", "mobility", "preferences", "usual", "baseline")
                    if key in profile_row
                }
                | {"display_name": public_name(profile_row)}
                if "profile" in plan.memory_kinds
                else None
            ),
            "facts": facts,
            "trends": trends,
            "states": states,
            "events": events,
            "follow_ups": follow_ups,
        }
        counts = {key: len(value) for key, value in result.items() if isinstance(value, list)}
        counts["profile"] = 1 if result["profile"] is not None else 0
        result["router_audit"] = {**audit, "returned_counts": counts, "truncated_counts": truncated}
        return result

    @staticmethod
    def _plan_dict(plan: RetrievalPlan) -> dict[str, Any]:
        return {
            "resident_id": plan.resident_id,
            "intents": list(plan.intents),
            "as_of": plan.as_of,
            "state_days": plan.state_days,
            "memory_kinds": list(plan.memory_kinds),
            "event_scope": plan.event_scope,
            "kind_params": plan.kind_params,
            "raw_evidence_mode": plan.raw_evidence_mode,
            "router_source": plan.router_source,
            "policy_applied": list(plan.policy_applied),
            "allowed_tools": list(plan.allowed_tools),
            "max_tool_calls": plan.max_tool_calls,
        }

    def _trend_snapshot(self, trend: dict[str, Any], as_of: str, events: dict[str, dict[str, Any]], states: dict[str, dict[str, Any]]) -> dict[str, Any]:
        snapshot = {
            **trend,
            "window_end": min(trend["window_end"], as_of),
            "evidence_memory_ids": [key for key in trend.get("evidence_memory_ids", []) if key in events and events[key]["occurred_at"][:10] <= as_of],
            "evidence_state_ids": [key for key in trend.get("evidence_state_ids", []) if key in states and states[key]["date"] <= as_of],
        }
        if self.demo_trend_patch and trend["resident_id"] == RESIDENT_WANG and as_of < "2026-08-28":
            snapshot["status"] = "active"
            snapshot["content"] = str(snapshot.get("content", "")).split("；8月28日后", 1)[0]
        return snapshot


def render_baseline_response(context: dict[str, Any]) -> str:
    """Intent-aware Chinese template over retrieved context; no LLM rewrite."""
    if context.get("clarification_needed"):
        return str(context["clarification_question"])

    profile = context.get("profile") or {}
    plan = context["plan"]
    intents = list(plan.get("intents") or [])
    name = profile.get("display_name") or "Resident"
    lines = [f"{name} — as of {plan['as_of']}（run {context['run_id']}；router {plan['router_source']}）"]

    shown: set[str] = set()

    def section(title: str, body_lines: list[str], empty: str = "暂无") -> None:
        lines.append(f"【{title}】")
        if body_lines:
            lines.extend(body_lines)
        else:
            lines.append(f"- {empty}")

    def fact_lines() -> list[str]:
        out = []
        for row in context.get("facts") or []:
            text = row.get("content") or f"{row.get('predicate')}={row.get('value')}"
            out.append(f"- {text} [{row.get('status')}]")
        return out

    def trend_lines() -> list[str]:
        return [f"- {row.get('content', '')} [{row.get('status')}]" for row in context.get("trends") or []]

    def follow_up_lines() -> list[str]:
        rows = list(context.get("follow_ups") or [])
        rows.sort(key=lambda row: (0 if row.get("status_as_of") == "open" else 1, row.get("created_at", "")))
        return [f"- {row.get('title')} [{row.get('status_as_of')}]" for row in rows]

    def event_lines(*, limit: int = 8) -> list[str]:
        out = []
        for row in (context.get("events") or [])[:limit]:
            day = str(row.get("occurred_at", ""))[:10]
            out.append(f"- {day}「{_excerpt(row.get('source_excerpt') or row.get('value') or row.get('predicate') or '')}」")
        return out

    def state_lines() -> list[str]:
        states = context.get("states") or []
        if not states:
            return []
        out = []
        for row in states[-7:]:
            signals = row.get("signals") or []
            if signals:
                bits = [f"{item.get('dimension')}={item.get('polarity')}" for item in signals]
                out.append(f"- {row.get('date')}：{'；'.join(bits)}")
            else:
                out.append(f"- {row.get('date')}：有记录，无维度信号")
        if len(states) > 7:
            out.append(f"- …共 {len(states)} 天")
        return out

    if any(intent in intents for intent in ("explain_trend", "general")):
        section("风险/变化", trend_lines())
        shown.add("trends")
        state_body = state_lines()
        if "daily_state" in (plan.get("memory_kinds") or []) or state_body:
            section("状态", state_body)
            shown.add("states")
        section("相关事件", event_lines())
        shown.add("events")

    if "handoff_action" in intents:
        section("待跟进", follow_up_lines())
        shown.add("follow_ups")

    if any(intent in intents for intent in ("preference", "general")):
        section("长期事实", fact_lines())
        shown.add("facts")

    if "event_lookup" in intents:
        section("事件记录", event_lines(limit=20))
        shown.add("events")

    # Appendix for kinds retrieved but not covered by intent sections
    extras: list[str] = []
    if "trends" not in shown and context.get("trends"):
        extras.extend(f"趋势：{row.get('content', '')} [{row.get('status')}]" for row in context["trends"][:3])
    if "follow_ups" not in shown and context.get("follow_ups"):
        extras.extend(f"待跟进：{row.get('title')} [{row.get('status_as_of')}]" for row in context["follow_ups"][:3])
    if "facts" not in shown and context.get("facts"):
        for row in context["facts"][:3]:
            text = row.get("content") or f"{row.get('predicate')}={row.get('value')}"
            extras.append(f"事实：{text} [{row.get('status')}]")
    if "events" not in shown and context.get("events"):
        for row in context["events"][:3]:
            extras.append(f"事件：{str(row.get('occurred_at', ''))[:10]}「{_excerpt(row.get('source_excerpt') or '')}」")
    if "states" not in shown and context.get("states"):
        extras.extend(state_lines())
    if extras:
        section("补充", [f"- {item}" for item in extras])

    lines.append("照护跟进信息，非医疗诊断。")
    return "\n".join(lines)
