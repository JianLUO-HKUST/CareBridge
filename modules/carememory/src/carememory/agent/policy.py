"""Deterministic safety boundary for CareMemory agent actions."""

from __future__ import annotations

from typing import Any


def evaluate_action(operation: str, evidence_capsule: dict[str, Any]) -> dict[str, Any]:
    if operation in {"answer", "handoff"}:
        return {"allowed": True, "requires_approval": False, "reason": "read_only"}
    has_evidence = bool(evidence_capsule.get("evidence") or evidence_capsule.get("trend_ids"))
    if not has_evidence:
        return {
            "allowed": False,
            "requires_approval": False,
            "reason": "当前没有足够的居民证据，不能创建跟进任务。",
        }
    return {"allowed": True, "requires_approval": True, "reason": "care_task_write"}
