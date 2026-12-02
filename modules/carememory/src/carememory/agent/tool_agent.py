"""Bounded tool-calling loop with a deterministic offline fallback."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Callable

from carememory.agent.repository import AgentRepository
from carememory.agent.tools import CareMemoryTools


MAX_TOOL_CALLS = 8


class BoundedToolAgent:
    def __init__(self, tools: CareMemoryTools, repository: AgentRepository, chat_model: Any | None = None) -> None:
        self.tools = tools
        self.repository = repository
        self.chat_model = chat_model

    def run(
        self,
        *,
        run_id: str,
        question: str,
        plan: dict[str, Any],
        resident_id: str | None,
        as_of: str,
        actor_id: str,
        used_calls: int = 0,
        previous_tool_names: list[str] | None = None,
        repair_feedback: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        kwargs = {
            "run_id": run_id, "question": question, "plan": plan, "resident_id": resident_id, "as_of": as_of, "actor_id": actor_id,
            "used_calls": used_calls, "previous_tool_names": previous_tool_names or [], "repair_feedback": repair_feedback or [],
        }
        if self.chat_model is not None:
            try:
                return self._run_langchain(**kwargs)
            except Exception as error:
                result = self._run_deterministic(**kwargs)
                result["fallback_reason"] = f"tool agent failed: {error}"
                return result
        return self._run_deterministic(**kwargs)

    def _run_deterministic(self, *, run_id: str, question: str, plan: dict[str, Any], resident_id: str | None, as_of: str, actor_id: str, used_calls: int, previous_tool_names: list[str], repair_feedback: list[dict[str, Any]]) -> dict[str, Any]:
        allowed = set(plan.get("allowed_tools") or [])
        calls: list[dict[str, Any]] = []
        evidence: list[dict[str, Any]] = []
        previous = set(previous_tool_names)

        def invoke(name: str, arguments: dict[str, Any], function: Callable[[], Any]) -> Any:
            if name not in allowed:
                raise PermissionError(f"tool is outside retrieval plan: {name}")
            if used_calls + len(calls) >= MAX_TOOL_CALLS:
                raise RuntimeError("tool call budget exceeded")
            safe_arguments = {**arguments, "actor_id": actor_id, "as_of": as_of}
            result = function()
            call = {"tool": name, "arguments": safe_arguments, "result_count": len(result) if isinstance(result, list) else 1}
            calls.append(call)
            self.repository.record_tool_call(run_id, name, f"read:{len(calls)}:{name}", safe_arguments, {"result": result})
            return result

        def may_call(name: str) -> bool:
            return name in allowed and name not in previous and used_calls + len(calls) < MAX_TOOL_CALLS

        if resident_id:
            days = int(plan.get("state_days") or 7)
            from_date = (date.fromisoformat(as_of) - timedelta(days=days - 1)).isoformat()
            if may_call("search_resident_events"):
                evidence.extend(invoke("search_resident_events", {"resident_id": resident_id, "query": question, "from_date": from_date, "as_of": as_of}, lambda: self.tools.search_resident_events(resident_id, query=question, from_date=from_date, as_of=as_of)))
            if may_call("get_resident_facts"):
                evidence.extend(invoke("get_resident_facts", {"resident_id": resident_id, "query": question, "as_of": as_of}, lambda: self.tools.get_resident_facts(resident_id, query=question, as_of=as_of)))
            if may_call("get_resident_trends"):
                evidence.extend(invoke("get_resident_trends", {"resident_id": resident_id, "query": question, "as_of": as_of}, lambda: self.tools.get_resident_trends(resident_id, query=question, as_of=as_of)))
        if may_call("get_open_followups"):
            evidence.extend(invoke("get_open_followups", {"resident_id": resident_id, "as_of": as_of}, lambda: self.tools.get_open_followups(resident_id=resident_id, as_of=as_of)))
        return {"evidence": _dedupe(evidence), "calls": calls, "source": "deterministic"}

    def _run_langchain(self, *, run_id: str, question: str, plan: dict[str, Any], resident_id: str | None, as_of: str, actor_id: str, used_calls: int, previous_tool_names: list[str], repair_feedback: list[dict[str, Any]]) -> dict[str, Any]:
        from langchain.agents import create_agent
        from langchain.agents.middleware import AgentMiddleware
        from langchain_core.tools import StructuredTool

        allowed = set(plan.get("allowed_tools") or [])
        call_count = used_calls
        captured: list[dict[str, Any]] = []
        calls: list[dict[str, Any]] = []

        class CareToolMiddleware(AgentMiddleware):
            """Final hook boundary for tool allow-list and call budget."""

            def wrap_tool_call(self, request: Any, handler: Callable[[Any], Any]) -> Any:
                name = str((request.tool_call or {}).get("name") or "")
                if name not in allowed:
                    raise PermissionError(f"tool is outside retrieval plan: {name}")
                if call_count >= MAX_TOOL_CALLS:
                    raise RuntimeError("tool call budget exceeded")
                return handler(request)

        def guarded(name: str, arguments: dict[str, Any], function: Callable[[], Any]) -> Any:
            nonlocal call_count
            if name not in allowed:
                raise PermissionError(f"tool is outside retrieval plan: {name}")
            call_count += 1
            if call_count > MAX_TOOL_CALLS:
                raise RuntimeError("tool call budget exceeded")
            safe_arguments = {**arguments, "actor_id": actor_id, "as_of": as_of}
            result = function()
            captured.extend(result if isinstance(result, list) else [result])
            self.repository.record_tool_call(run_id, name, f"read:{call_count}:{name}", safe_arguments, {"result": result})
            calls.append({"tool": name, "arguments": safe_arguments, "result_count": len(result) if isinstance(result, list) else 1})
            return result

        tool_defs = {
            "search_resident_events": StructuredTool.from_function(
                name="search_resident_events",
                description="Search dated resident observations. as_of is enforced by the server.",
                func=lambda query, from_date=None, limit=12: guarded(
                    "search_resident_events",
                    {"resident_id": resident_id, "query": query, "from_date": from_date, "as_of": as_of, "limit": limit},
                    lambda: self.tools.search_resident_events(str(resident_id), query=query, from_date=from_date, as_of=as_of, limit=limit),
                ),
            ),
            "get_resident_facts": StructuredTool.from_function(
                name="get_resident_facts",
                description="Get current resident facts. Defaults to confirmed facts.",
                func=lambda query="", limit=12: guarded(
                    "get_resident_facts",
                    {"resident_id": resident_id, "query": query, "as_of": as_of, "limit": limit},
                    lambda: self.tools.get_resident_facts(str(resident_id), query=query, as_of=as_of, limit=limit),
                ),
            ),
            "get_resident_trends": StructuredTool.from_function(
                name="get_resident_trends",
                description="Get resident trends valid at as_of.",
                func=lambda query="", limit=8: guarded(
                    "get_resident_trends",
                    {"resident_id": resident_id, "query": query, "as_of": as_of, "limit": limit},
                    lambda: self.tools.get_resident_trends(str(resident_id), query=query, as_of=as_of, limit=limit),
                ),
            ),
            "get_open_followups": StructuredTool.from_function(
                name="get_open_followups",
                description="Get open follow-up work, optionally for the current resident.",
                func=lambda limit=20: guarded(
                    "get_open_followups",
                    {"resident_id": resident_id, "as_of": as_of, "limit": limit},
                    lambda: self.tools.get_open_followups(resident_id=resident_id, as_of=as_of, limit=limit),
                ),
            ),
            "get_evidence_chain": StructuredTool.from_function(
                name="get_evidence_chain",
                description="Expand one evidence ID to its source chain.",
                func=lambda evidence_id: guarded(
                    "get_evidence_chain",
                    {"evidence_id": evidence_id},
                    lambda: self.tools.get_evidence_chain(evidence_id),
                ),
            ),
        }
        selected = [tool_defs[name] for name in allowed if name in tool_defs and name not in set(previous_tool_names)]
        agent = create_agent(
            self.chat_model,
            tools=selected,
            middleware=[CareToolMiddleware()],
            system_prompt=(
                "You plan retrieval only. Use at most 8 calls and only the supplied tools. "
                "Gather evidence for the question; do not diagnose, prescribe, or answer from memory. "
                f"Repair context: {json.dumps(repair_feedback, ensure_ascii=False)}"
            ),
        )
        agent.invoke({"messages": [{"role": "user", "content": question}]})
        return {"evidence": _dedupe(captured), "calls": calls, "source": "langchain"}


def _dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        evidence_id = str(row.get("evidence_id") or "")
        if evidence_id and evidence_id not in seen:
            seen.add(evidence_id)
            out.append(row)
    return out
