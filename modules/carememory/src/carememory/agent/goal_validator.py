"""LLM-backed semantic and operation-goal validation for CareCoordinator."""

from __future__ import annotations

import json
from typing import Any

from carememory.deepseek import DeepSeekError


GOAL_CONTRACTS = {
    "answer": [
        "Directly address every identifiable core question, or explicitly say what cannot be confirmed.",
        "Keep factual statements traceable to the supplied evidence and avoid irrelevant material.",
    ],
    "handoff": [
        "State current status or recent changes, risks or attention items, and unfinished work; explicitly say when a category has no record.",
        "Make the handoff usable by the next shift without inventing facts.",
    ],
    "create_follow_up": [
        "The proposed follow-up must identify the resident, evidence-backed rationale, suggested action, and that approval is required.",
        "Do not manufacture a follow-up rationale when evidence is insufficient.",
    ],
}


class GoalValidator:
    def __init__(self, client: Any | None = None, *, model: str | None = None) -> None:
        self.client, self.model = client, model

    def validate(
        self,
        *,
        operation: str,
        question: str,
        answer: dict[str, Any],
        evidence: list[dict[str, Any]],
        handoff: dict[str, Any],
        proposed_action: dict[str, Any],
    ) -> dict[str, Any]:
        # Clarifications and smalltalk make no factual claim and have no semantic-review need.
        if not (answer.get("claims") or evidence):
            return {"valid": True, "skipped": True, "objectives": [], "findings": [], "reason": "no_factual_claims"}
        if self.client is None:
            return self._unavailable("semantic_validation_unavailable: no review client")
        payload = {
            "operation": operation,
            "operation_contract": GOAL_CONTRACTS.get(operation, GOAL_CONTRACTS["answer"]),
            "user_goal": question,
            "candidate": {"answer": answer, "handoff": handoff, "proposed_action": proposed_action},
            "evidence": evidence,
            "required_schema": {
                "passed": "boolean",
                "objectives": [{"objective": "string", "status": "addressed|explicitly_unknown|missing", "reason": "string"}],
                "findings": [{"code": "UNSUPPORTED_CLAIM|OVERSTATED_CLAIM|MISSED_USER_GOAL|MISSING_OPERATION_ARTIFACT|INSUFFICIENT_EVIDENCE|IRRELEVANT_CONTENT", "message": "string", "claim_id": "string|null", "evidence_ids": ["string"], "repair_target": "composer|tool_agent"}],
            },
        }
        try:
            raw = self.client.complete_json(
                [
                    {"role": "system", "content": "You are a strict evidence and task-completion reviewer. Use only supplied evidence. Do not diagnose. Return JSON only."},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                max_tokens=1600,
                model=self.model,
            )
        except (DeepSeekError, TimeoutError, ConnectionError, RuntimeError, ValueError) as error:
            return self._unavailable(f"semantic_validation_unavailable: {error}")
        return self._normalize(raw)

    @staticmethod
    def _unavailable(reason: str) -> dict[str, Any]:
        return {"valid": False, "unavailable": True, "objectives": [], "findings": [{"code": "SEMANTIC_VALIDATION_UNAVAILABLE", "message": reason, "repair_target": "fallback"}], "reason": reason}

    @staticmethod
    def _normalize(raw: Any) -> dict[str, Any]:
        if not isinstance(raw, dict) or not isinstance(raw.get("passed"), bool):
            return GoalValidator._unavailable("semantic_validation_unavailable: invalid review JSON")
        objectives = raw.get("objectives")
        findings = raw.get("findings")
        if not isinstance(objectives, list) or not isinstance(findings, list):
            return GoalValidator._unavailable("semantic_validation_unavailable: missing objectives or findings")
        normalized_objectives = [item for item in objectives if isinstance(item, dict)]
        normalized_findings = []
        for item in findings:
            if not isinstance(item, dict) or not str(item.get("code") or "").strip():
                return GoalValidator._unavailable("semantic_validation_unavailable: invalid finding")
            normalized_findings.append(
                {
                    "code": str(item["code"]),
                    "message": str(item.get("message") or item["code"]),
                    "claim_id": item.get("claim_id"),
                    "evidence_ids": [str(value) for value in item.get("evidence_ids") or []],
                    "repair_target": "tool_agent" if item.get("repair_target") == "tool_agent" else "composer",
                }
            )
        objectives_complete = bool(normalized_objectives) and all(item.get("status") in {"addressed", "explicitly_unknown"} for item in normalized_objectives)
        valid = bool(raw["passed"]) and objectives_complete and not normalized_findings
        return {"valid": valid, "unavailable": False, "objectives": normalized_objectives, "findings": normalized_findings}
