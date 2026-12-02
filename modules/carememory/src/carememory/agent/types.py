"""Public inputs and state for the unified CareCoordinator."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field, field_validator


Operation = Literal["answer", "handoff", "create_follow_up"]


class AgentStartRequest(BaseModel):
    input: str = Field(min_length=1, max_length=2000)
    operation: Operation = "answer"
    resident_id: str | None = None
    thread_id: str | None = None
    as_of: str
    created_by: str = "demo-user"

    @field_validator("as_of")
    @classmethod
    def validate_as_of(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


class ApprovalDecision(BaseModel):
    approved: bool
    decided_by: str = Field(min_length=1)
    note: str = ""
    revised_title: str | None = None
    revised_action: str | None = None


class CareAgentState(TypedDict, total=False):
    run_id: str
    thread_id: str
    input: str
    operation: Operation
    resident_id: str | None
    as_of: str
    created_by: str
    scope: dict[str, Any]
    retrieval_plan: dict[str, Any]
    tool_results: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    answer: dict[str, Any]
    validation: dict[str, Any]
    goal_assessment: dict[str, Any]
    safety_result: dict[str, Any]
    repair_count: int
    repair_feedback: list[dict[str, Any]]
    repair_history: list[dict[str, Any]]
    tool_calls_used: int
    new_tool_calls: list[dict[str, Any]]
    stop_reason: str | None
    messages: list[dict[str, Any]]
    timeline: dict[str, Any]
    evidence_capsule: dict[str, Any]
    handoff: dict[str, Any]
    policy: dict[str, Any]
    proposed_action: dict[str, Any]
    approval: dict[str, Any]
    execution_result: dict[str, Any]
    verification: dict[str, Any]
    final_result: dict[str, Any]
    status: str
