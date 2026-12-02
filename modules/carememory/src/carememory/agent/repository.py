"""SQLite-backed audit repository for agent runs and approvals."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from carememory.store import MemoryStore


def _now() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _load(value: Any, default: Any) -> Any:
    return json.loads(value) if value else default


class AgentRepository:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def create_run(self, payload: dict[str, Any]) -> None:
        now = _now()
        self.store.execute(
            """
            INSERT INTO agent_runs (
              run_id, thread_id, resident_id, input_text, operation,
              status, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'running', ?, ?, ?)
            """,
            (
                payload["run_id"],
                payload["thread_id"],
                payload.get("resident_id"),
                payload["input"],
                payload["operation"],
                payload.get("created_by"),
                now,
                now,
            ),
        )
        self.store.commit()

    def update_run(
        self,
        run_id: str,
        status: str,
        *,
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        finished_at = _now() if status in {"completed", "rejected", "failed"} else None
        self.store.execute(
            """
            UPDATE agent_runs
            SET status = ?, updated_at = ?, finished_at = COALESCE(?, finished_at),
                result_json = COALESCE(?, result_json), error = ?
            WHERE run_id = ?
            """,
            (status, _now(), finished_at, _dump(result) if result is not None else None, error, run_id),
        )
        self.store.commit()

    def update_run_resident(self, run_id: str, resident_id: str) -> None:
        self.store.execute(
            "UPDATE agent_runs SET resident_id = ?, updated_at = ? WHERE run_id = ?",
            (resident_id, _now(), run_id),
        )
        self.store.commit()

    def record_step(
        self,
        run_id: str,
        node_name: str,
        *,
        input_data: dict[str, Any] | None = None,
        output_data: dict[str, Any] | None = None,
        status: str = "completed",
        error: str | None = None,
    ) -> None:
        now = _now()
        self.store.execute(
            """
            INSERT INTO agent_steps (
              step_id, run_id, node_name, status, input_json, output_json,
              error, created_at, finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                run_id,
                node_name,
                status,
                _dump(input_data) if input_data is not None else None,
                _dump(output_data) if output_data is not None else None,
                error,
                now,
                now if status != "running" else None,
            ),
        )
        self.store.commit()

    def get_tool_result(self, run_id: str, idempotency_key: str) -> dict[str, Any] | None:
        row = self.store.execute(
            "SELECT output_json FROM tool_calls WHERE run_id = ? AND idempotency_key = ? AND status = 'completed'",
            (run_id, idempotency_key),
        ).fetchone()
        return _load(row["output_json"], {}) if row else None

    def record_tool_call(
        self,
        run_id: str,
        tool_name: str,
        idempotency_key: str,
        input_data: dict[str, Any],
        output_data: dict[str, Any],
    ) -> None:
        now = _now()
        self.store.execute(
            """
            INSERT INTO tool_calls (
              tool_call_id, run_id, tool_name, idempotency_key, status,
              input_json, output_json, started_at, finished_at
            ) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?)
            ON CONFLICT(run_id, idempotency_key) DO UPDATE SET
              status = 'completed', output_json = excluded.output_json,
              error = NULL, finished_at = excluded.finished_at
            """,
            (str(uuid4()), run_id, tool_name, idempotency_key, _dump(input_data), _dump(output_data), now, now),
        )
        self.store.commit()

    def request_approval(self, run_id: str, approval_id: str, action: dict[str, Any]) -> None:
        self.store.execute(
            """
            INSERT INTO approval_requests (
              approval_id, run_id, risk_level, action_json, status, requested_at
            ) VALUES (?, ?, 'write', ?, 'pending', ?)
            ON CONFLICT(run_id) DO UPDATE SET
              action_json = excluded.action_json,
              status = CASE WHEN approval_requests.status = 'pending' THEN 'pending' ELSE approval_requests.status END
            """,
            (approval_id, run_id, _dump(action), _now()),
        )
        self.store.commit()

    def resolve_approval(self, run_id: str, decision: dict[str, Any]) -> None:
        self.store.execute(
            """
            UPDATE approval_requests
            SET status = ?, decided_at = ?, decided_by = ?, decision_note = ?
            WHERE run_id = ?
            """,
            (
                "approved" if decision.get("approved") else "rejected",
                _now(),
                decision.get("decided_by"),
                decision.get("note"),
                run_id,
            ),
        )
        self.store.commit()

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.store.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["input"] = result.pop("input_text")
        result["result"] = _load(result.pop("result_json"), None)
        approval = self.store.execute("SELECT * FROM approval_requests WHERE run_id = ?", (run_id,)).fetchone()
        if approval:
            approval_data = dict(approval)
            approval_data["action"] = _load(approval_data.pop("action_json"), {})
            result["approval"] = approval_data
        else:
            result["approval"] = None
        steps = self.store.execute(
            "SELECT node_name, status, output_json, error, created_at, finished_at FROM agent_steps WHERE run_id = ? ORDER BY created_at, rowid",
            (run_id,),
        ).fetchall()
        result["steps"] = [
            {
                **{key: row[key] for key in ("node_name", "status", "error", "created_at", "finished_at")},
                "output": _load(row["output_json"], None),
            }
            for row in steps
        ]
        return result
