"""Auditable CareMemory agent workflow."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from carememory.agent.runtime import CareCoordinatorRuntime
    from carememory.agent.types import AgentStartRequest, ApprovalDecision

__all__ = ["AgentStartRequest", "ApprovalDecision", "CareCoordinatorRuntime"]


def __getattr__(name: str):
    if name == "CareCoordinatorRuntime":
        from carememory.agent.runtime import CareCoordinatorRuntime

        return CareCoordinatorRuntime
    if name in {"AgentStartRequest", "ApprovalDecision"}:
        from carememory.agent import types

        return getattr(types, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

