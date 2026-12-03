"""Bounded, auditable tools over the CareMemory store."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Iterable
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from carememory.agent.repository import AgentRepository
from carememory.embeddings import EmbeddingIndex, event_embed_text, fact_embed_text
from carememory.medical_safety import medical_safety_guard
from carememory.store import MemoryStore, public_name, roster_aliases


_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)


def _text_tokens(text: str) -> set[str]:
    compact = "".join(_TOKEN_RE.findall(str(text).lower()))
    tokens = set(_TOKEN_RE.findall(str(text).lower()))
    tokens.update(compact[index : index + 2] for index in range(max(0, len(compact) - 1)))
    return {token for token in tokens if token}


def _keyword_score(query: str, text: str) -> float:
    query_tokens = _text_tokens(query)
    if not query_tokens:
        return 0.0
    return round(len(query_tokens & _text_tokens(text)) / len(query_tokens), 4)


def _rrf(keyword_rank: int | None, vector_rank: int | None, *, constant: int = 60) -> float:
    score = 0.0
    if keyword_rank is not None:
        score += 1.0 / (constant + keyword_rank)
    if vector_rank is not None:
        score += 1.0 / (constant + vector_rank)
    return round(score, 6)


class CareMemoryTools:
    """The only data-access surface exposed to the coordinator."""

    def __init__(self, store: MemoryStore, repository: AgentRepository) -> None:
        self.store = store
        self.repository = repository

    def resolve_resident(self, query: str) -> dict[str, Any]:
        query = str(query or "").strip()
        matches: list[dict[str, str]] = []
        if query:
            for row in self.store.load_residents():
                aliases = roster_aliases(row)
                if any(query == alias or query in alias or alias in query for alias in aliases):
                    matches.append({"resident_id": row["resident_id"], "display_name": public_name(row), "match_reason": "alias_match"})
        return {"matches": matches, "resolved": len(matches) == 1, "clarification_needed": len(matches) != 1}

    def search_resident_events(
        self,
        resident_id: str,
        *,
        query: str,
        as_of: str,
        from_date: str | None = None,
        categories: Iterable[str] | None = None,
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        """Hard-filter first, then keyword/vector recall and RRF."""
        self._require_resident(resident_id)
        end = date.fromisoformat(as_of)
        start = date.fromisoformat(from_date) if from_date else end - timedelta(days=6)
        if start > end:
            raise ValueError("from_date must not be after as_of")
        allowed_categories = {str(item) for item in (categories or []) if item}
        candidates = [
            row
            for row in self.store.load_events()
            if row["resident_id"] == resident_id
            and start.isoformat() <= str(row.get("occurred_at", ""))[:10] <= as_of
            and (not allowed_categories or row.get("category") in allowed_categories)
        ]
        return self._rank_rows(candidates, query=query, kind="event", limit=min(50, max(1, int(limit))))

    def get_resident_facts(
        self,
        resident_id: str,
        *,
        as_of: str,
        query: str = "",
        statuses: Iterable[str] = ("confirmed",),
        limit: int = 12,
    ) -> list[dict[str, Any]]:
        self._require_resident(resident_id)
        allowed = set(statuses) & {"confirmed", "candidate", "contested", "superseded", "rejected"}
        allowed = allowed or {"confirmed"}
        candidates = [
            row
            for row in self.store.load_facts()
            if row["resident_id"] == resident_id
            and row.get("status") in allowed
            and str(row.get("valid_from") or "0000-01-01") <= as_of
            and (not row.get("valid_to") or str(row["valid_to"]) > as_of)
        ]
        return self._rank_rows(candidates, query=query, kind="fact", limit=min(30, max(1, int(limit))))

    def get_resident_trends(self, resident_id: str, *, as_of: str, query: str = "", limit: int = 8) -> list[dict[str, Any]]:
        self._require_resident(resident_id)
        candidates = [
            row
            for row in self.store.load_trends()
            if row["resident_id"] == resident_id
            and str(row.get("detected_on") or "0000-01-01") <= as_of
            and row.get("status") not in {"rejected", "superseded"}
        ]
        return self._rank_rows(candidates, query=query, kind="trend", limit=min(20, max(1, int(limit))))

    def search_resident_daily_states(
        self,
        resident_id: str,
        *,
        as_of: str,
        from_date: str | None = None,
        query: str = "",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Retrieve daily_states + signals within [from_date, as_of] as grounded evidence items."""
        self._require_resident(resident_id)
        end = date.fromisoformat(as_of)
        start = date.fromisoformat(from_date) if from_date else end - timedelta(days=13)
        if start > end:
            raise ValueError("from_date must not be after as_of")
        candidates: list[dict[str, Any]] = []
        for row in self.store.load_daily_states():
            day = str(row.get("date") or "")[:10]
            if row["resident_id"] != resident_id or not (start.isoformat() <= day <= as_of):
                continue
            signals = row.get("signals") or []
            sig_text = "、".join(
                f"{s.get('dimension')}({s.get('polarity')})"
                for s in signals
                if isinstance(s, dict) and s.get("dimension")
            )
            summary = str(row.get("summary_text") or "").strip()
            if not summary and not sig_text:
                continue
            content = f"[{day} 日小结] {summary}" if summary else f"[{day} 日状态信号] {sig_text}"
            if summary and sig_text:
                content = f"{content}（信号：{sig_text}）"
            candidates.append({
                **row,
                "memory_id": row["state_id"],
                "occurred_at": day,
                "status": "confirmed",
                "content": content,
                "source_excerpt": summary or sig_text,
            })
        return self._rank_rows(candidates, query=query, kind="daily_state", limit=min(20, max(1, int(limit))))

    def get_open_followups(self, *, as_of: str, resident_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        if resident_id:
            self._require_resident(resident_id)
        rows = [
            row
            for row in self.store.load_follow_ups()
            if (not resident_id or row["resident_id"] == resident_id)
            and str(row.get("created_at") or "9999-12-31")[:10] <= as_of
            and row.get("status") not in {"done", "dismissed", "closed"}
        ]
        rows.sort(key=lambda row: (str(row.get("due_date") or "9999-12-31"), str(row.get("follow_up_id") or "")))
        return [self._evidence_item(row, "follow_up", {}) for row in rows[: min(50, max(1, int(limit)))]]

    def get_evidence_chain(self, evidence_id: str) -> dict[str, Any]:
        memory = self.store.load_memory()
        collections = {"event": memory["events"], "fact": memory["facts"], "trend": memory["trends"], "follow_up": memory["follow_ups"]}
        for kind, rows in collections.items():
            for row in rows:
                if (row.get("memory_id") or row.get("follow_up_id")) == evidence_id:
                    return self._evidence_item(row, kind, {})
        raise KeyError(f"unknown evidence: {evidence_id}")

    def get_resident_timeline(self, resident_id: str, as_of: str) -> dict[str, Any]:
        self._require_resident(resident_id)
        profile = next(row for row in self.store.load_residents(as_of=as_of) if row["resident_id"] == resident_id)
        events = self.search_resident_events(
            resident_id,
            query="",
            as_of=as_of,
            from_date=(date.fromisoformat(as_of) - timedelta(days=13)).isoformat(),
            limit=12,
        )
        return {
            "resident": {"resident_id": resident_id, "display_name": public_name(profile)},
            "as_of": as_of,
            "events": events,
            "states": [row for row in self.store.load_daily_states() if row["resident_id"] == resident_id and row["date"] <= as_of][-7:],
            "trends": self.get_resident_trends(resident_id, as_of=as_of),
            "facts": self.get_resident_facts(resident_id, as_of=as_of, statuses=("confirmed", "candidate", "contested")),
            "follow_ups": self.get_open_followups(as_of=as_of, resident_id=resident_id),
        }

    def build_evidence_capsule(self, timeline: dict[str, Any]) -> dict[str, Any]:
        events, trends = timeline["events"], timeline["trends"]
        state_dates = [row["date"] for row in timeline["states"]]
        evidence = [
            {
                "memory_id": row["evidence_id"],
                "date": str(row.get("occurred_at") or "")[:10],
                "excerpt": row.get("source_excerpt") or row.get("content"),
                "polarity": row.get("polarity"),
            }
            for row in events[:8]
        ]
        return {
            "trigger": (trends[0].get("content") if trends else "近期记录需要交班关注"),
            "window": {"start": min(state_dates) if state_dates else None, "end": max(state_dates) if state_dates else timeline["as_of"]},
            "trend_ids": [row["evidence_id"] for row in trends[:3]],
            "evidence": evidence,
            "counter_evidence": [row for row in evidence if row.get("polarity") == "positive"],
            "confidence": "medium" if evidence else "low",
            "next_step": "human_approval" if evidence or trends else "observe_only",
        }

    def generate_shift_handoff(self, timeline: dict[str, Any], capsule: dict[str, Any]) -> dict[str, Any]:
        name = timeline["resident"]["display_name"]
        changes = [row.get("content") for row in timeline["trends"][:3] if row.get("content")]
        records = [f"{str(row.get('occurred_at') or '')[:10]}：{row.get('source_excerpt') or row.get('content')}" for row in timeline["events"][:5]]
        open_tasks = [row.get("content") for row in timeline["follow_ups"][:5] if row.get("content")]
        return {
            "title": f"{name}交班摘要",
            "summary": changes[0] if changes else (records[0] if records else "本观察窗暂无新增异常证据。"),
            "changes": changes,
            "records": records,
            "open_tasks": open_tasks,
            "questions": ["下一班是否出现同类变化？", "已安排的跟进是否留下结果记录？"],
            "evidence_capsule": capsule,
        }

    def propose_follow_up(self, timeline: dict[str, Any], capsule: dict[str, Any]) -> dict[str, Any]:
        name = timeline["resident"]["display_name"]
        trigger_ids = capsule["trend_ids"] or [row["evidence_id"] for row in timeline["events"][:3]]
        proposal = {
            "resident_id": timeline["resident"]["resident_id"],
            "title": f"核实{name}近期变化",
            "priority": "medium",
            "question_to_confirm": "下一班是否仍出现相同变化，并已记录可观察结果？",
            "suggested_action": "班次内继续观察并补充结果记录；如情况持续，转交照护负责人评估。",
            "due_date": (date.fromisoformat(timeline["as_of"]) + timedelta(days=1)).isoformat(),
            "trigger_memory_ids": trigger_ids,
        }
        safety = medical_safety_guard.check(proposal, mode="write")
        if not safety.allowed:
            raise ValueError(f"unsafe write proposal: {', '.join(safety.violations)}")
        return proposal

    def create_care_task(self, run_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        safety = medical_safety_guard.check(proposal, mode="write")
        if not safety.allowed:
            raise ValueError(f"unsafe write blocked: {', '.join(safety.violations)}")
        idempotency_key = f"create-follow-up:{run_id}"
        existing = self.repository.get_tool_result(run_id, idempotency_key)
        if existing is not None:
            return existing
        follow_up_id = str(uuid5(NAMESPACE_URL, idempotency_key))
        task = {
            **proposal,
            "follow_up_id": follow_up_id,
            "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
            "status": "open",
            "review_status": "approved",
        }
        self.store.upsert_follow_up(task)
        result = {"created": True, "follow_up_id": follow_up_id, "task": task}
        self.repository.record_tool_call(run_id, "create_care_task", idempotency_key, proposal, result)
        return result

    def verify_task(self, follow_up_id: str) -> dict[str, Any]:
        task = next((row for row in self.store.load_follow_ups() if row["follow_up_id"] == follow_up_id), None)
        return {"verified": bool(task and task.get("status") == "open" and task.get("review_status") == "approved"), "follow_up": task}

    def _require_resident(self, resident_id: str) -> None:
        if not any(row["resident_id"] == resident_id for row in self.store.load_residents()):
            raise KeyError(f"unknown resident: {resident_id}")

    def _rank_rows(self, rows: list[dict[str, Any]], *, query: str, kind: str, limit: int) -> list[dict[str, Any]]:
        if not rows:
            return []
        text_by_id: dict[str, str] = {}
        vector_index = EmbeddingIndex()
        for row in rows:
            item_id = str(row.get("memory_id") or row.get("follow_up_id"))
            if kind == "event":
                text = event_embed_text(row)
            elif kind == "fact":
                text = fact_embed_text(row)
            else:
                text = " | ".join(str(row.get(key) or "") for key in ("content", "dimension", "direction", "status"))
            text_by_id[item_id] = text
            vector_index.upsert(item_id=item_id, resident_id=str(row["resident_id"]), kind=kind, text=text)

        if not query.strip():
            ordered = sorted(
                rows,
                key=lambda row: (str(row.get("occurred_at") or row.get("detected_on") or row.get("valid_from") or ""), str(row.get("memory_id") or "")),
                reverse=True,
            )
            return [self._evidence_item(row, kind, {"keyword_score": 0.0, "vector_score": 0.0, "fusion_score": 0.0}) for row in ordered[:limit]]

        keyword = sorted(((item_id, _keyword_score(query, text)) for item_id, text in text_by_id.items()), key=lambda item: (-item[1], item[0]))
        keyword = [item for item in keyword if item[1] > 0]
        vector = vector_index.top_k(query_text=query, resident_id=str(rows[0]["resident_id"]), kind=kind, k=len(rows), min_score=0.0)
        keyword_rank = {item_id: index for index, (item_id, _) in enumerate(keyword, 1)}
        vector_rank = {item["item_id"]: index for index, item in enumerate(vector, 1)}
        keyword_scores = dict(keyword)
        vector_scores = {item["item_id"]: item["score"] for item in vector}
        ranked = []
        for row in rows:
            item_id = str(row.get("memory_id") or row.get("follow_up_id"))
            fusion = _rrf(keyword_rank.get(item_id), vector_rank.get(item_id))
            ranked.append((fusion, str(row.get("occurred_at") or row.get("detected_on") or row.get("valid_from") or ""), item_id, row))
        ranked.sort(key=lambda item: item[2])
        ranked.sort(key=lambda item: item[1], reverse=True)
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [
            self._evidence_item(
                row,
                kind,
                {"keyword_score": keyword_scores.get(item_id, 0.0), "vector_score": vector_scores.get(item_id, 0.0), "fusion_score": fusion},
            )
            for fusion, _, item_id, row in ranked[:limit]
        ]

    def _evidence_item(self, row: dict[str, Any], kind: str, retrieval: dict[str, Any]) -> dict[str, Any]:
        evidence_id = str(row.get("memory_id") or row.get("follow_up_id") or row.get("state_id") or "")
        source_ids = list(row.get("source_observation_ids") or [])
        linked_ids = list(row.get("evidence_memory_ids") or row.get("evidence_event_ids") or row.get("trigger_memory_ids") or [])
        linked_ids.extend(item for item in (row.get("evidence_state_ids") or []) if item not in linked_ids)
        content = (
            row.get("content")
            or row.get("title")
            or (row.get("source_excerpt") if kind == "event" else None)
            or f"{row.get('predicate', '')} {row.get('value', '')}".strip()
        )
        return {
            **row,
            "evidence_id": evidence_id,
            "kind": kind,
            "occurred_at": row.get("occurred_at") or row.get("detected_on") or row.get("valid_from") or row.get("created_at"),
            "content": content,
            "source_excerpt": row.get("source_excerpt") or content,
            "source_ids": source_ids,
            "evidence_links": linked_ids,
            "retrieval": retrieval,
        }
