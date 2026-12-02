"""Unified, repairable CareCoordinator graph for answers, handoffs, and approved writes."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from carememory.agent.answer_composer import AnswerComposer, safe_fallback, validate_rule_answer
from carememory.agent.goal_validator import GoalValidator
from carememory.agent.policy import evaluate_action
from carememory.agent.repository import AgentRepository
from carememory.agent.tool_agent import BoundedToolAgent, MAX_TOOL_CALLS
from carememory.agent.tools import CareMemoryTools
from carememory.agent.types import CareAgentState
from carememory.medical_safety import medical_safety_guard
from carememory.retrieval_router import detect_intents, plan_tool_retrieval


MAX_REPAIRS = 2


def _dedupe_evidence(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for row in rows:
        evidence_id = str(row.get("evidence_id") or "")
        if evidence_id and evidence_id not in seen:
            seen.add(evidence_id)
            out.append(row)
    return out


def build_care_coordinator_graph(
    tools: CareMemoryTools,
    repository: AgentRepository,
    *,
    checkpointer: Any,
    answer_client: Any | None = None,
    review_client: Any | None = None,
    review_model: str | None = None,
    chat_model: Any | None = None,
):
    composer = AnswerComposer(answer_client)
    goal_validator = GoalValidator(review_client, model=review_model)
    tool_agent = BoundedToolAgent(tools, repository, chat_model)

    def normalize_request(state: CareAgentState) -> dict[str, Any]:
        if state["operation"] == "create_follow_up":
            safety = medical_safety_guard.check(state["input"], mode="write")
            if not safety.allowed:
                raise ValueError(f"unsafe write request: {', '.join(safety.violations)}")
        repository.record_step(state["run_id"], "normalize_request", input_data={"input": state["input"], "operation": state["operation"]})
        return {
            "repair_count": 0, "repair_feedback": [], "repair_history": [], "tool_calls_used": 0, "new_tool_calls": [], "stop_reason": None,
            "tool_results": [], "tool_calls": [], "claims": [], "messages": [{"role": "user", "content": state["input"]}],
            "answer": {}, "validation": {}, "goal_assessment": {}, "safety_result": {}, "timeline": {}, "evidence_capsule": {},
            "handoff": {}, "policy": {}, "proposed_action": {}, "approval": {}, "execution_result": {}, "verification": {}, "final_result": {},
        }

    def intent_and_scope(state: CareAgentState) -> dict[str, Any]:
        resident_id = state.get("resident_id")
        resolution: dict[str, Any] | None = None
        if resident_id:
            tools._require_resident(resident_id)
        else:
            resolution = tools.resolve_resident(state["input"])
            if resolution["resolved"]:
                resident_id = resolution["matches"][0]["resident_id"]
        intents = detect_intents(state["input"])
        resident_language = any(token in state["input"] for token in ("她", "他", "该老人", "这个老人", "这位居民"))
        needs_resident = state["operation"] in {"handoff", "create_follow_up"} or resident_language or any(intent != "general" for intent in intents)
        clarification = "匹配到多位居民，请明确本次要查询或处理哪一位。" if resolution and len(resolution.get("matches") or []) > 1 else None
        if not clarification and not resident_id and needs_resident:
            clarification = "请明确要查询或处理哪一位居民。"
        plan = plan_tool_retrieval(state["input"], operation=state["operation"], resident_id=resident_id, clarification_needed=bool(clarification)).to_dict()
        if clarification:
            plan["clarification_question"] = clarification
        scope = {"type": "resident" if resident_id else "general", "resident_id": resident_id}
        if resident_id:
            repository.update_run_resident(state["run_id"], resident_id)
        repository.record_step(state["run_id"], "intent_and_scope", output_data={"scope": scope, "plan": plan, "resolution": resolution})
        return {"resident_id": resident_id, "scope": scope, "retrieval_plan": plan}

    def bounded_tool_agent(state: CareAgentState) -> dict[str, Any]:
        if state["retrieval_plan"].get("clarification_needed"):
            return {"new_tool_calls": [], "tool_calls": state.get("tool_calls") or [], "tool_results": state.get("tool_results") or []}
        result = tool_agent.run(
            run_id=state["run_id"], question=state["input"], plan=state["retrieval_plan"], resident_id=state.get("resident_id"),
            as_of=state["as_of"], actor_id=state["created_by"], used_calls=int(state.get("tool_calls_used") or 0),
            previous_tool_names=[str(item.get("tool") or "") for item in state.get("tool_calls") or []],
            repair_feedback=state.get("repair_feedback") or [],
        )
        new_calls = result.get("calls") or []
        evidence = _dedupe_evidence((state.get("tool_results") or []) + (result.get("evidence") or []))
        calls = (state.get("tool_calls") or []) + new_calls
        repository.record_step(state["run_id"], "bounded_tool_agent", output_data={"source": result.get("source"), "fallback_reason": result.get("fallback_reason"), "new_tool_calls": new_calls, "evidence_count": len(evidence), "tool_calls_used": len(calls)})
        return {"tool_results": evidence, "tool_calls": calls, "new_tool_calls": new_calls, "tool_calls_used": len(calls)}

    def build_operation_context(state: CareAgentState) -> dict[str, Any]:
        resident_id = state.get("resident_id")
        if not resident_id:
            return {"timeline": {}, "evidence_capsule": {}, "handoff": {}}
        timeline = tools.get_resident_timeline(resident_id, state["as_of"])
        capsule = tools.build_evidence_capsule(timeline)
        return {"timeline": timeline, "evidence_capsule": capsule, "handoff": tools.generate_shift_handoff(timeline, capsule)}

    def plan_action(state: CareAgentState) -> dict[str, Any]:
        if state["operation"] != "create_follow_up":
            return {"policy": {"allowed": True, "requires_approval": False}, "proposed_action": {}}
        policy = evaluate_action("create_follow_up", state.get("evidence_capsule") or {})
        proposal = tools.propose_follow_up(state["timeline"], state["evidence_capsule"]) if policy["allowed"] and policy["requires_approval"] else {}
        repository.record_step(state["run_id"], "plan_action", output_data={"policy": policy, "proposal": proposal})
        return {"policy": policy, "proposed_action": proposal}

    def answer_composer(state: CareAgentState) -> dict[str, Any]:
        clarification = state["retrieval_plan"].get("clarification_question") if state["retrieval_plan"].get("clarification_needed") else None
        if "smalltalk" in (state["retrieval_plan"].get("intents") or []):
            answer = composer.compose_smalltalk(state["input"])
        else:
            answer = composer.compose(
                question=state["input"], evidence=state.get("tool_results") or [], as_of=state["as_of"], clarification=clarification,
                operation=state["operation"], operation_context={"handoff": state.get("handoff") or {}, "policy": state.get("policy") or {}},
                proposed_action=state.get("proposed_action") or {}, repair_feedback=state.get("repair_feedback") or [],
            )
        repository.record_step(state["run_id"], "answer_composer", output_data={"claim_count": len(answer.get("claims") or []), "repair_count": state.get("repair_count") or 0})
        return {"answer": answer, "claims": answer.get("claims") or [], "safety_result": {}, "goal_assessment": {}}

    def claim_validator(state: CareAgentState) -> dict[str, Any]:
        validation = validate_rule_answer(state["answer"], evidence=state.get("tool_results") or [], as_of=state["as_of"], resident_id=state.get("resident_id"))
        repository.record_step(state["run_id"], "claim_validator", output_data=validation)
        return {"validation": validation}

    def route_after_rule_validation(state: CareAgentState) -> str:
        return "llm_goal_validator" if state.get("validation", {}).get("valid") else "loop_engineer"

    def llm_goal_validator(state: CareAgentState) -> dict[str, Any]:
        assessment = goal_validator.validate(
            operation=state["operation"], question=state["input"], answer=state["answer"], evidence=state.get("tool_results") or [],
            handoff=state.get("handoff") or {}, proposed_action=state.get("proposed_action") or {},
        )
        repository.record_step(state["run_id"], "llm_goal_validator", output_data=assessment)
        return {"goal_assessment": assessment}

    def medical_safety_guard_node(state: CareAgentState) -> dict[str, Any]:
        safety = medical_safety_guard.check(state["answer"].get("answer_text"), state["answer"].get("conclusion"), state["answer"].get("claims"), state["answer"].get("suggestions"), mode="read")
        repository.record_step(state["run_id"], "medical_safety_guard", output_data=safety.to_dict())
        return {"safety_result": safety.to_dict()}

    def _fallback(state: CareAgentState, reason: str, feedback: list[dict[str, Any]]) -> dict[str, Any]:
        repository.record_step(state["run_id"], "loop_engineer", output_data={"route": "finalize", "stop_reason": reason, "feedback": feedback, "repair_count": state.get("repair_count") or 0})
        return {"answer": safe_fallback(), "claims": [], "proposed_action": {}, "stop_reason": reason, "repair_feedback": feedback}

    def loop_engineer(state: CareAgentState) -> dict[str, Any]:
        rule, goal, safety = state.get("validation") or {}, state.get("goal_assessment") or {}, state.get("safety_result") or {}
        phase, feedback = "", []
        if not rule.get("valid", False):
            phase, feedback = "rule", list(rule.get("findings") or [])
        elif goal and not goal.get("valid", False):
            phase, feedback = "goal", list(goal.get("findings") or [])
            if goal.get("unavailable"):
                return _fallback(state, "semantic_validation_unavailable", feedback)
        elif not safety:
            repository.record_step(state["run_id"], "loop_engineer", output_data={"route": "medical_safety_guard", "repair_count": state.get("repair_count") or 0})
            return {"repair_feedback": []}
        elif not safety.get("allowed", False):
            phase = "safety"
            feedback = [{"code": f"MEDICAL_SAFETY_{item.upper()}", "message": safety.get("repair_instruction") or "删除越界医疗表述，仅保留可观察事实。", "repair_target": "composer"} for item in safety.get("violations") or []]
        else:
            repository.record_step(state["run_id"], "loop_engineer", output_data={"route": "after_validation", "repair_count": state.get("repair_count") or 0})
            return {"repair_feedback": []}
        count = int(state.get("repair_count") or 0)
        signature = hashlib.sha256(json.dumps({"phase": phase, "feedback": feedback, "answer": state.get("answer", {}).get("answer_text"), "evidence": [item.get("evidence_id") for item in state.get("tool_results") or []]}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if count >= MAX_REPAIRS:
            return _fallback(state, "repair_budget_exhausted", feedback)
        history = state.get("repair_history") or []
        if history and history[-1].get("signature") == signature:
            return _fallback(state, "repair_no_progress", feedback)
        wants_tools = any(item.get("repair_target") == "tool_agent" for item in feedback)
        route = "bounded_tool_agent" if wants_tools and int(state.get("tool_calls_used") or 0) < MAX_TOOL_CALLS else "answer_composer"
        event = {"attempt": count + 1, "phase": phase, "route": route, "feedback": feedback, "signature": signature}
        repository.record_step(state["run_id"], "loop_engineer", output_data=event)
        return {"repair_count": count + 1, "repair_feedback": feedback, "repair_history": history + [event]}

    def route_after_loop(state: CareAgentState) -> str:
        if state.get("stop_reason"):
            return "finalize"
        rule, goal, safety = state.get("validation") or {}, state.get("goal_assessment") or {}, state.get("safety_result") or {}
        if not rule.get("valid", False):
            return "answer_composer"
        if goal and not goal.get("valid", False):
            return "bounded_tool_agent" if any(item.get("repair_target") == "tool_agent" for item in state.get("repair_feedback") or []) and int(state.get("tool_calls_used") or 0) < MAX_TOOL_CALLS else "answer_composer"
        if not safety:
            return "medical_safety_guard"
        if not safety.get("allowed", False):
            return "answer_composer"
        return "after_validation"

    def after_validation(state: CareAgentState) -> dict[str, Any]:
        return {}

    def route_after_validation(state: CareAgentState) -> str:
        return "approval_gate" if state["operation"] == "create_follow_up" and state.get("proposed_action") else "finalize"

    def approval_gate(state: CareAgentState) -> dict[str, Any]:
        approval_id = str(uuid5(NAMESPACE_URL, f"approval:{state['run_id']}"))
        repository.request_approval(state["run_id"], approval_id, state["proposed_action"])
        repository.update_run(state["run_id"], "awaiting_approval")
        decision = dict(interrupt({"approval_id": approval_id, "risk_level": "write", "message": "创建照护跟进任务需要人工审批。", "action": state["proposed_action"]}) or {})
        repository.resolve_approval(state["run_id"], decision)
        proposal = dict(state["proposed_action"])
        if decision.get("revised_title"):
            proposal["title"] = str(decision["revised_title"])
        if decision.get("revised_action"):
            proposal["suggested_action"] = str(decision["revised_action"])
        return {"approval": decision, "proposed_action": proposal}

    def route_after_approval(state: CareAgentState) -> str:
        return "execute_action" if state.get("approval", {}).get("approved") else "finalize"

    def execute_action(state: CareAgentState) -> dict[str, Any]:
        return {"execution_result": tools.create_care_task(state["run_id"], state["proposed_action"])}

    def verify_action(state: CareAgentState) -> dict[str, Any]:
        verification = tools.verify_task(state["execution_result"]["follow_up_id"])
        if not verification["verified"]:
            raise RuntimeError("创建后的跟进任务未通过持久化核验")
        return {"verification": verification}

    def finalize(state: CareAgentState) -> dict[str, Any]:
        rejected = bool(state.get("proposed_action")) and not state.get("approval", {}).get("approved")
        result = {
            "answer": state.get("answer"), "handoff": state.get("handoff") if state["operation"] in {"handoff", "create_follow_up"} else None,
            "scope": state.get("scope"), "retrieval_plan": state.get("retrieval_plan"), "tool_calls": state.get("tool_calls") or [],
            "tool_calls_used": state.get("tool_calls_used") or 0, "validation": state.get("validation"), "goal_assessment": state.get("goal_assessment"),
            "repair_history": state.get("repair_history") or [], "stop_reason": state.get("stop_reason"), "action": state.get("execution_result"),
            "verification": state.get("verification"), "approval_status": "rejected" if rejected else ("approved" if state.get("approval") else "not_required"),
        }
        status = "rejected" if rejected else "completed"
        repository.record_step(state["run_id"], "finalize", output_data={"status": status, "stop_reason": state.get("stop_reason")})
        repository.update_run(state["run_id"], status, result=result)
        return {"final_result": result, "status": status}

    builder = StateGraph(CareAgentState)
    for name, node in (
        ("normalize_request", normalize_request), ("intent_and_scope", intent_and_scope), ("bounded_tool_agent", bounded_tool_agent),
        ("build_operation_context", build_operation_context), ("plan_action", plan_action), ("answer_composer", answer_composer),
        ("claim_validator", claim_validator), ("llm_goal_validator", llm_goal_validator), ("loop_engineer", loop_engineer),
        ("medical_safety_guard", medical_safety_guard_node), ("after_validation", after_validation), ("approval_gate", approval_gate),
        ("execute_action", execute_action), ("verify_action", verify_action), ("finalize", finalize),
    ):
        builder.add_node(name, node)
    builder.add_edge(START, "normalize_request")
    builder.add_edge("normalize_request", "intent_and_scope")
    builder.add_edge("intent_and_scope", "bounded_tool_agent")
    builder.add_edge("bounded_tool_agent", "build_operation_context")
    builder.add_edge("build_operation_context", "plan_action")
    builder.add_edge("plan_action", "answer_composer")
    builder.add_edge("answer_composer", "claim_validator")
    builder.add_conditional_edges("claim_validator", route_after_rule_validation)
    builder.add_edge("llm_goal_validator", "loop_engineer")
    builder.add_edge("medical_safety_guard", "loop_engineer")
    builder.add_conditional_edges("loop_engineer", route_after_loop)
    builder.add_conditional_edges("after_validation", route_after_validation)
    builder.add_conditional_edges("approval_gate", route_after_approval)
    builder.add_edge("execute_action", "verify_action")
    builder.add_edge("verify_action", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
