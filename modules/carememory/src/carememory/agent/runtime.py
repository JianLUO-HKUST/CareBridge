"""Public runtime for starting, inspecting, and resuming care agent runs."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from carememory.agent.graph import build_care_coordinator_graph
from carememory.agent.repository import AgentRepository
from carememory.agent.tools import CareMemoryTools
from carememory.agent.types import AgentStartRequest, ApprovalDecision
from carememory.store import MemoryStore


class CareCoordinatorRuntime:
    def __init__(
        self,
        store: MemoryStore,
        checkpoint_path: Path,
        *,
        answer_client: Any | None = None,
        review_client: Any | None = None,
        review_model: str | None = None,
        chat_model: Any | None = None,
    ) -> None:
        self.repository = AgentRepository(store)
        self.tools = CareMemoryTools(store, self.repository)
        checkpoint_path = Path(checkpoint_path)
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        self._checkpoint_conn = sqlite3.connect(str(checkpoint_path), check_same_thread=False)
        self.checkpointer = SqliteSaver(self._checkpoint_conn)
        self.graph = build_care_coordinator_graph(
            self.tools,
            self.repository,
            checkpointer=self.checkpointer,
            answer_client=answer_client,
            review_client=review_client,
            review_model=review_model,
            chat_model=chat_model,
        )

    @staticmethod
    def _config(thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def start(self, request: AgentStartRequest) -> dict[str, Any]:
        run_id = str(uuid4())
        thread_id = request.thread_id or str(uuid4())
        state = {**request.model_dump(), "run_id": run_id, "thread_id": thread_id, "status": "running"}
        self.repository.create_run(state)
        try:
            self.graph.invoke(state, self._config(thread_id))
        except Exception as error:
            self.repository.update_run(run_id, "failed", error=str(error))
            raise
        return self.get(run_id)

    def stream(self, request: AgentStartRequest):
        run_id = str(uuid4())
        thread_id = request.thread_id or str(uuid4())
        state = {**request.model_dump(), "run_id": run_id, "thread_id": thread_id, "status": "running"}
        self.repository.create_run(state)
        yield {"event": "run_started", "run_id": run_id, "thread_id": thread_id}
        yield {"event": "planning", "run_id": run_id}
        try:
            for update in self.graph.stream(state, self._config(thread_id), stream_mode="updates"):
                if "bounded_tool_agent" in update:
                    for call in update["bounded_tool_agent"].get("new_tool_calls") or []:
                        yield {"event": "tool_call", "run_id": run_id, **call}
        except Exception as error:
            self.repository.update_run(run_id, "failed", error=str(error))
            yield {"event": "error", "run_id": run_id, "message": str(error)}
            return
        run = self.get(run_id)
        if run["status"] == "awaiting_approval":
            yield {"event": "awaiting_approval", "run": run}
            return
        answer_text = str(((run.get("result") or {}).get("answer") or {}).get("answer_text") or "")
        for index in range(0, len(answer_text), 48):
            yield {"event": "answer_delta", "run_id": run_id, "text": answer_text[index : index + 48]}
        yield {"event": "completed", "run": run}

    def resume(self, run_id: str, decision: ApprovalDecision) -> dict[str, Any]:
        run = self.repository.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        if run["status"] != "awaiting_approval":
            raise ValueError(f"run is not awaiting approval: {run['status']}")
        try:
            self.graph.invoke(Command(resume=decision.model_dump()), self._config(run["thread_id"]))
        except Exception as error:
            self.repository.update_run(run_id, "failed", error=str(error))
            raise
        return self.get(run_id)

    def get(self, run_id: str) -> dict[str, Any]:
        run = self.repository.get_run(run_id)
        if run is None:
            raise KeyError(run_id)
        return run

    def close(self) -> None:
        self._checkpoint_conn.close()
