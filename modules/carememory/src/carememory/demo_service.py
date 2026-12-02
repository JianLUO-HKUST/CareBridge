"""Shared interactive demo session used by CLI and Web UI."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from carememory.fact_cluster import facts_valid_as_of
from carememory.portrait import build_portrait, portrait_preference_texts
from carememory.fact_review import (
    apply_confirm,
    apply_reject,
    apply_supersede_rows,
    find_by,
    pending_facts,
    save_facts_and_clusters,
)
from carememory.ids import new_id
from carememory.interactive_demo import (
    STATUS_ZH,
    build_observation,
    capture_memory_slice,
    default_as_of,
    format_diff_report,
    open_interactive_sandbox,
    sample_note_for,
)
from carememory.llm_pipeline import LLMPipeline
from carememory.mention_resolver import resolve_mentions_local
from carememory.run_store import read_json, read_jsonl, write_json, write_jsonl
from carememory.store import age_years, public_name

CATEGORY_ZH = {
    "activity": "活动",
    "health": "健康",
    "sleep": "睡眠",
    "social": "社交",
    "mood_signal": "情绪",
    "care_delivery": "照护执行",
    "context": "环境背景",
}

DIMENSION_ZH = {
    "activity": "活动参与",
    "health": "进食与健康相关行为",
    "sleep": "睡眠作息",
    "social": "社交互动",
    "mood": "情绪相关行为",
    "mood_signal": "情绪相关行为",
    "care_delivery": "照护记录",
}

# Internal polarity kept; UI never shows English or empty praise tags like「积极」.
POLARITY_UI_ZH = {
    "concerning": "需关注",
    "positive": "可维持观察",
    "context": "情境因素",
    "care_gap": "记录待核实",
}

SEVERITY_UI_ZH = {
    "low": "低关注",
    "medium": "中关注",
    "high": "高关注",
    "positive": "可维持现有安排",
}

# Backward-compatible alias used by older call sites.
POLARITY_ZH = POLARITY_UI_ZH

ACTIVE_TREND_STATUSES = {"candidate", "active", "improving", "stable"}


def _avatar_char(name: str) -> str:
    text = (name or "?").strip()
    return text[0] if text else "?"


def _time_label(iso_or_day: str) -> str:
    text = str(iso_or_day or "")
    if "T" in text:
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.strftime("%m-%d %H:%M")
        except ValueError:
            return text[:16].replace("T", " ")
    return text[:10]


def _day_label(day: str) -> str:
    text = str(day or "")[:10]
    try:
        dt = date.fromisoformat(text)
        return f"{dt.month}月{dt.day}日"
    except ValueError:
        return text


class InteractiveDemoSession:
    """One forked interactive run: intake → memory update → browse → ask."""

    def __init__(
        self,
        *,
        project_root: Path,
        pipeline: LLMPipeline,
        run_id: str | None = None,
        as_of: str | None = None,
        config_ok: bool = True,
        chat_model: Any | None = None,
        review_model: str | None = None,
        model_status: dict[str, Any] | None = None,
    ) -> None:
        self.project_root = Path(project_root)
        self.pipeline = pipeline
        self.config_ok = config_ok
        self.chat_model = chat_model
        self.review_model = review_model
        self.model_status = model_status or {
            "configured": config_ok,
            "reachable": config_ok,
            "authenticated": config_ok,
            "error": None if config_ok else "DeepSeek is unavailable",
        }
        self.data_dir = self.project_root / "data" / "generated"
        self.derived_root = self.project_root / "data" / "derived"
        profiles_path = self.data_dir / "profiles.json"
        file_profiles: list[dict[str, Any]] = []
        if profiles_path.exists():
            file_profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
        observations_path = self.data_dir / "observations.jsonl"
        self.generated_observations: list[dict[str, Any]] = read_jsonl(observations_path) if observations_path.exists() else []
        base_dir, run_dir, store, source = open_interactive_sandbox(
            project_root=self.project_root,
            derived_root=self.derived_root,
            run_id=run_id,
            file_profiles=file_profiles,
            generated_observations=self.generated_observations,
        )
        if store.count("residents") == 0:
            raise FileNotFoundError(
                "未找到活库居民或 profiles.json。请先运行：python scripts/generate_demo_data.py"
            )
        self.base_dir = base_dir or Path("live-sqlite")
        self.run_dir = run_dir
        self.store = store
        self.source = source
        self.pipeline.store = self.store
        self.as_of = as_of or default_as_of(self.run_dir, None, self.generated_observations, store=self.store)
        self.profiles = self.store.load_residents(as_of=self.as_of)
        self.profiles_by_id = {row["resident_id"]: row for row in self.profiles}
        self._memory_cache: dict[str, Any] | None = None
        self.last_turn: dict[str, Any] | None = None
        self._agent_runtime: Any | None = None

    def _memory(self) -> dict[str, Any]:
        if self._memory_cache is None:
            self._memory_cache = self.store.load_memory(as_of=self.as_of)
        return self._memory_cache

    def _invalidate_memory(self) -> None:
        self._memory_cache = None
        self.profiles = self.store.load_residents(as_of=self.as_of)
        self.profiles_by_id = {row["resident_id"]: row for row in self.profiles}

    def _care_agent(self):
        if self._agent_runtime is None:
            from carememory.agent import CareCoordinatorRuntime

            self._agent_runtime = CareCoordinatorRuntime(
                self.store,
                self.run_dir / "agent_checkpoints.sqlite",
                answer_client=self._answer_client() if self.config_ok else None,
                review_client=self._answer_client() if self.config_ok else None,
                review_model=self.review_model,
                chat_model=self.chat_model,
            )
        return self._agent_runtime

    def start_agent_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        from carememory.agent import AgentStartRequest

        request = AgentStartRequest.model_validate(
            {
                **payload,
                "as_of": str(payload.get("as_of") or self.as_of),
            }
        )
        if request.resident_id and request.resident_id not in self.profiles_by_id:
            raise KeyError(f"unknown resident: {request.resident_id}")
        result = self._care_agent().start(request)
        self._invalidate_memory()
        return result

    def stream_agent_run(self, payload: dict[str, Any]):
        from carememory.agent import AgentStartRequest

        request = AgentStartRequest.model_validate({**payload, "as_of": str(payload.get("as_of") or self.as_of)})
        if request.resident_id and request.resident_id not in self.profiles_by_id:
            raise KeyError(f"unknown resident: {request.resident_id}")
        yield from self._care_agent().stream(request)

    def get_agent_run(self, run_id: str) -> dict[str, Any]:
        return self._care_agent().get(run_id)

    def resume_agent_run(self, run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        from carememory.agent import ApprovalDecision

        result = self._care_agent().resume(run_id, ApprovalDecision.model_validate(payload))
        self._invalidate_memory()
        return result

    def _resident_label(self, resident_id: str | None) -> str:
        if not resident_id:
            return ""
        profile = self.profiles_by_id.get(resident_id) or {}
        return public_name(profile) or str(profile.get("form_of_address") or resident_id)

    # ------------------------------------------------------------------ summary
    def status(self) -> dict[str, Any]:
        return {
            "base_run_id": self.base_dir.name,
            "run_id": self.run_dir.name,
            "as_of": self.as_of,
            "config_ok": self.config_ok,
            "deepseek": self.model_status,
            "source": self.source,
            "event_count": self.store.count("events"),
            "resident_count": len(self.profiles),
            "pending_fact_count": self.pending_fact_count(),
            "work_record_count": len(self.list_work_records()),
        }

    # --------------------------------------------------------------- residents
    def list_residents(self, *, query: str = "", filter_key: str = "all") -> list[dict[str, Any]]:
        q = query.strip().lower()
        rows: list[dict[str, Any]] = []
        for profile in self.profiles:
            card = self._resident_card(profile)
            hay = f"{card['display_name']} {card.get('form_of_address', '')} {card.get('room_label', '')} {card.get('highlight', '')}".lower()
            if q and q not in hay:
                continue
            if filter_key == "focus" and not card.get("needs_focus"):
                continue
            if filter_key == "recent" and not card.get("updated_today"):
                continue
            rows.append(card)
        return rows

    def _resident_card(self, profile: dict[str, Any]) -> dict[str, Any]:
        rid = profile["resident_id"]
        memory = self._memory()
        trends = [
            row
            for row in memory["trends"]
            if row.get("resident_id") == rid and str(row.get("detected_on", "")) <= self.as_of
        ]
        trends = sorted(trends, key=lambda row: row.get("detected_on", ""), reverse=True)
        facts = facts_valid_as_of(
            memory["facts"],
            resident_id=rid,
            as_of=self.as_of,
            statuses={"confirmed"},
        )

        # Prefer activity / sleep / health trends for list pills (matches product mockup).
        preferred = next(
            (
                row
                for row in trends
                if str(row.get("dimension")) in {"activity", "sleep", "health"}
                and row.get("content")
            ),
            trends[0] if trends else None,
        )
        highlight = ""
        badge_kind = "info"
        needs_focus = False
        if preferred:
            highlight = str(preferred.get("content") or "").strip()
            dim = str(preferred.get("dimension") or "")
            direction = str(preferred.get("direction") or "")
            severity = str(preferred.get("severity") or "")
            if dim in {"sleep", "health"} or direction in {"down", "concerning"} or severity == "high":
                badge_kind = "health"
                needs_focus = direction in {"down", "concerning"} or severity == "high" or dim == "sleep"
            elif dim == "activity":
                badge_kind = "activity"
            else:
                badge_kind = "activity"
        elif facts:
            fact = facts[0]
            highlight = str(fact.get("content") or f"{fact.get('predicate')}：{fact.get('value')}")
            badge_kind = "info"
        else:
            prefs = profile.get("preferences") or []
            highlight = f"偏好：{'、'.join(prefs[:2])}" if prefs else (profile.get("mobility") or "状态平稳")
            badge_kind = "info"

        events = [
            row
            for row in memory["events"]
            if row.get("resident_id") == rid and str(row.get("occurred_at", ""))[:10] <= self.as_of
        ]
        latest_day = max((str(row.get("occurred_at", ""))[:10] for row in events), default="")
        room = profile.get("room")
        bed = profile.get("bed")
        room_label = f"{room}室" if room else "本楼层"
        if bed:
            room_label += f" · {bed}床"
        full_name = public_name(profile)
        form = profile.get("form_of_address") or profile.get("display_name") or ""
        return {
            "resident_id": rid,
            "display_name": full_name,
            "form_of_address": form,
            "age": age_years(profile.get("birth_date"), self.as_of) or profile.get("age"),
            "gender": profile.get("sex") or "",
            "birth_date": profile.get("birth_date"),
            "room_label": room_label,
            "avatar_char": _avatar_char(full_name or form or rid),
            "highlight": highlight,
            "badge_kind": badge_kind,
            "needs_focus": needs_focus,
            "ai_updated": bool(preferred or facts),
            "updated_at": _time_label(latest_day or self.as_of),
            "updated_today": latest_day == self.as_of,
        }

    def get_resident_detail(self, resident_id: str) -> dict[str, Any]:
        profile = self.profiles_by_id.get(resident_id)
        if not profile:
            raise KeyError(f"未知居民：{resident_id}")
        card = self._resident_card(profile)
        memory = self._memory()
        facts = facts_valid_as_of(
            memory["facts"],
            resident_id=resident_id,
            as_of=self.as_of,
            statuses={"confirmed", "candidate"},
        )
        portrait = build_portrait(profile, memory["facts"], as_of=self.as_of)
        events = [
            row
            for row in memory["events"]
            if row.get("resident_id") == resident_id and str(row.get("occurred_at", ""))[:10] <= self.as_of
        ]
        events_by_id = {row["memory_id"]: row for row in memory["events"]}
        states = [
            row
            for row in memory["daily_states"]
            if row.get("resident_id") == resident_id and str(row.get("date", "")) <= self.as_of
        ]
        states = sorted(states, key=lambda row: row.get("date", ""), reverse=True)
        tasks = [
            row
            for row in memory["follow_ups"]
            if row.get("resident_id") == resident_id
        ]
        tasks = sorted(tasks, key=lambda row: row.get("created_at", ""), reverse=True)[:10]

        life_days = []
        for state in states[:21]:
            day = str(state.get("date") or "")[:10]
            day_event_ids = state.get("event_ids") or []
            items = []
            for eid in day_event_ids:
                event = events_by_id.get(eid)
                if not event:
                    continue
                items.append(
                    {
                        "id": event.get("memory_id"),
                        "title": str(event.get("predicate") or CATEGORY_ZH.get(str(event.get("category")), "生活记录")),
                        "body": str(event.get("source_excerpt") or event.get("value") or ""),
                        "time_label": _time_label(str(event.get("occurred_at", ""))),
                        "category": event.get("category"),
                        "category_zh": CATEGORY_ZH.get(str(event.get("category")), str(event.get("category"))),
                    }
                )
            life_days.append(
                {
                    "date": day,
                    "date_label": _day_label(day),
                    "summary_text": state.get("summary_text")
                    or self._fallback_day_summary(items),
                    "signals": [
                        {
                            "dimension": sig.get("dimension"),
                            "dimension_zh": DIMENSION_ZH.get(str(sig.get("dimension")), str(sig.get("dimension"))),
                            "polarity": sig.get("polarity"),
                            "polarity_zh": POLARITY_UI_ZH.get(str(sig.get("polarity")), "需留意"),
                        }
                        for sig in (state.get("signals") or [])
                    ],
                    "items": items,
                }
            )
        # If no daily_states yet, fall back to event-day grouping.
        if not life_days and events:
            life_by_day: dict[str, list[dict[str, Any]]] = {}
            for row in sorted(events, key=lambda r: r.get("occurred_at", ""), reverse=True)[:30]:
                day = str(row.get("occurred_at", ""))[:10]
                if not day:
                    continue
                life_by_day.setdefault(day, []).append(
                    {
                        "id": row.get("memory_id"),
                        "title": str(row.get("predicate") or CATEGORY_ZH.get(str(row.get("category")), "生活记录")),
                        "body": str(row.get("source_excerpt") or row.get("value") or ""),
                        "time_label": _time_label(str(row.get("occurred_at", ""))),
                        "category": row.get("category"),
                        "category_zh": CATEGORY_ZH.get(str(row.get("category")), str(row.get("category"))),
                    }
                )
            life_days = [
                {
                    "date": day,
                    "date_label": _day_label(day),
                    "summary_text": self._fallback_day_summary(items),
                    "signals": [],
                    "items": items,
                }
                for day, items in sorted(life_by_day.items(), key=lambda pair: pair[0], reverse=True)
            ]
        life_records = [item for day in life_days for item in day["items"]]

        weekly_brief = self.build_weekly_behavior_brief(resident_id, self.as_of)
        insights = [
            {
                "id": row.get("memory_id"),
                "dimension": row.get("dimension"),
                "dimension_zh": DIMENSION_ZH.get(str(row.get("dimension")), str(row.get("dimension"))),
                "direction": row.get("direction"),
                "severity": row.get("severity"),
                "severity_zh": SEVERITY_UI_ZH.get(str(row.get("severity")), str(row.get("severity"))),
                "content": row.get("content"),
                "window_start": row.get("window_start"),
                "window_end": row.get("window_end"),
                "detected_on": row.get("detected_on"),
                "status": row.get("status"),
            }
            for row in weekly_brief.get("evidence_trends") or []
        ]

        signal_summary = []
        for state in states[:5]:
            signals = state.get("signals") or []
            if not signals:
                continue
            signal_summary.append(
                {
                    "date": state.get("date"),
                    "items": [
                        {
                            "dimension_zh": DIMENSION_ZH.get(str(item.get("dimension")), str(item.get("dimension"))),
                            "polarity_zh": POLARITY_UI_ZH.get(str(item.get("polarity")), str(item.get("polarity"))),
                        }
                        for item in signals
                    ],
                }
            )

        return {
            "profile": {
                **card,
                "mobility": profile.get("mobility"),
                "preferences": profile.get("preferences") or [],
                "usual": profile.get("usual") or {},
                "care_plan": profile.get("care_plan") or [],
            },
            "portrait": portrait,
            "facts": [
                {
                    "memory_id": row.get("memory_id"),
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "topic_key": row.get("topic_key"),
                    "fact_type": row.get("fact_type"),
                    "content": row.get("content") or f"{row.get('predicate')}：{row.get('value')}",
                    "status": row.get("status"),
                    "status_zh": STATUS_ZH.get(str(row.get("status")), str(row.get("status"))),
                    "confidence": row.get("confidence"),
                }
                for row in facts
            ],
            "life_records": life_records,
            "life_days": life_days,
            "insights": insights,
            "weekly_brief": weekly_brief,
            "signal_summary": signal_summary,
            "follow_ups": [
                {
                    "follow_up_id": row.get("follow_up_id"),
                    "title": row.get("title"),
                    "priority": row.get("priority"),
                    "suggested_action": row.get("suggested_action"),
                    "status": row.get("status"),
                    "created_at": _time_label(str(row.get("created_at", ""))),
                }
                for row in tasks
            ],
            "weekly_summary": weekly_brief.get("overview")
            or self._weekly_insight_summary(public_name(profile) or resident_id, insights, signal_summary),
        }

    @staticmethod
    def _fallback_day_summary(items: list[dict[str, Any]]) -> str:
        excerpts = [str(item.get("body") or "").strip() for item in items if str(item.get("body") or "").strip()]
        excerpts = excerpts[:3]
        if not excerpts:
            return "当日有记录条目，未见可摘录的活动描述。"
        if len(excerpts) == 1:
            return f"当日可观察情况：{excerpts[0]}。"
        return "当日可观察情况：" + "；".join(excerpts) + "。"

    def list_effective_trends(self, resident_id: str, as_of: str | None = None) -> list[dict[str, Any]]:
        day = date.fromisoformat((as_of or self.as_of)[:10])
        window_start = (day - timedelta(days=6)).isoformat()
        day_s = day.isoformat()
        rows: list[dict[str, Any]] = []
        for row in self._memory().get("trends") or []:
            if row.get("resident_id") != resident_id:
                continue
            if str(row.get("status") or "") not in ACTIVE_TREND_STATUSES:
                continue
            start = str(row.get("window_start") or "")[:10]
            end = str(row.get("window_end") or "")[:10]
            if not start or not end:
                continue
            if start > day_s or end < window_start:
                continue
            rows.append(row)
        severity_rank = {"high": 0, "medium": 1, "low": 2, "positive": 3}
        rows.sort(
            key=lambda row: (
                str(row.get("window_end") or ""),
                -severity_rank.get(str(row.get("severity")), 9),
                str(row.get("memory_id") or ""),
            ),
            reverse=True,
        )
        return rows

    def build_weekly_behavior_brief(self, resident_id: str, as_of: str | None = None) -> dict[str, Any]:
        """Assemble a therapist-style weekly brief from daily_states + effective trends."""
        day = date.fromisoformat((as_of or self.as_of)[:10])
        window_start = (day - timedelta(days=6)).isoformat()
        day_s = day.isoformat()
        name = self._resident_label(resident_id) or resident_id
        states = [
            row
            for row in self._memory().get("daily_states") or []
            if row.get("resident_id") == resident_id
            and window_start <= str(row.get("date") or "")[:10] <= day_s
        ]
        states = sorted(states, key=lambda row: row.get("date", ""))
        evidence = self.list_effective_trends(resident_id, day_s)
        evidence_payload = [
            {
                "memory_id": row.get("memory_id"),
                "dimension": row.get("dimension"),
                "dimension_zh": DIMENSION_ZH.get(str(row.get("dimension")), str(row.get("dimension"))),
                "direction": row.get("direction"),
                "severity": row.get("severity"),
                "severity_zh": SEVERITY_UI_ZH.get(str(row.get("severity")), str(row.get("severity"))),
                "content": row.get("content"),
                "window_start": row.get("window_start"),
                "window_end": row.get("window_end"),
                "status": row.get("status"),
            }
            for row in evidence
        ]

        by_dim: dict[str, list[dict[str, Any]]] = {}
        for state in states:
            for sig in state.get("signals") or []:
                dim = str(sig.get("dimension") or "")
                if not dim:
                    continue
                by_dim.setdefault(dim, []).append(
                    {
                        "date": state.get("date"),
                        "polarity": sig.get("polarity"),
                        "summary_text": state.get("summary_text"),
                    }
                )

        dimensions: list[dict[str, Any]] = []
        for dim, points in sorted(by_dim.items(), key=lambda pair: pair[0]):
            dates = sorted({str(p.get("date") or "")[:10] for p in points if p.get("date")})
            concerning_days = [p for p in points if p.get("polarity") == "concerning"]
            care_gap_days = [p for p in points if p.get("polarity") == "care_gap"]
            maintain_days = [p for p in points if p.get("polarity") == "positive"]
            related = [t for t in evidence_payload if t.get("dimension") == dim]
            dim_zh = DIMENSION_ZH.get(dim, dim)
            if related:
                narrative = str(related[0].get("content") or "").strip()
            elif concerning_days:
                narrative = (
                    f"近一周「{dim_zh}」在 {len({p['date'] for p in concerning_days})} 天出现需关注信号，"
                    f"建议在活动安排中加强观察与温和邀请。"
                )
            elif care_gap_days:
                narrative = f"近一周「{dim_zh}」相关记录存在待核实缺口，建议先核对班次记录完整性。"
            elif maintain_days:
                narrative = f"近一周「{dim_zh}」整体可维持现有活动安排，继续按常规观察参与情况。"
            else:
                narrative = f"近一周「{dim_zh}」暂无突出跨日变化，可继续按计划开展活动。"
            # Strip banned empty praise words if present in trend content.
            for banned in ("积极", "positive", "精神很好"):
                narrative = narrative.replace(banned, "可观察变化")
            dimensions.append(
                {
                    "dimension": dim,
                    "dimension_zh": dim_zh,
                    "narrative": narrative,
                    "signal_span": f"{dates[0]}～{dates[-1]}" if dates else None,
                    "day_count": len(dates),
                }
            )

        if evidence_payload:
            top = evidence_payload[0]
            overview = (
                f"截至 {day_s}，疗养观察显示 {name} 近一周在"
                f"「{top.get('dimension_zh')}」方面有可跟进变化"
                f"（证据窗口 {top.get('window_start')}～{top.get('window_end')}）。"
                f"建议结合活动参与与社交投入继续观察，避免过早下结论。"
            )
        elif dimensions:
            overview = (
                f"截至 {day_s}，{name} 近一周日记忆已形成 {len(dimensions)} 个维度的可观察信号；"
                f"暂无跨日巩固趋势，建议按维度维持常规活动观察。"
            )
        else:
            overview = (
                f"截至 {day_s}，{name} 近一周暂无明显可汇总的行为变化信号，"
                f"建议继续按常规活动安排观察与记录。"
            )
        for banned in ("积极", "positive", "精神很好"):
            overview = overview.replace(banned, "可观察变化")

        return {
            "as_of": day_s,
            "window_start": window_start,
            "window_end": day_s,
            "overview": overview,
            "dimensions": dimensions,
            "evidence_trends": evidence_payload,
        }

    @staticmethod
    def _weekly_insight_summary(name: str, insights: list[dict[str, Any]], signals: list[dict[str, Any]]) -> str:
        if insights:
            top = insights[0]
            return (
                f"{name}近一周疗养观察可见变化。"
                f"{top.get('dimension_zh')}："
                f"{str(top.get('content') or '')[:120]}"
            )
        if signals:
            bits = []
            for day in signals[:2]:
                for item in day.get("items") or []:
                    bits.append(f"{day.get('date')} {item.get('dimension_zh')}（{item.get('polarity_zh')}）")
            return f"{name}近日可观察信号：{'；'.join(bits[:4])}。"
        return f"{name}近一周暂无明显行为变化信号，建议继续按常规活动安排观察与记录。"

    # ------------------------------------------------------------ work records
    def list_work_records(self) -> list[dict[str, Any]]:
        intakes = self._memory()["intakes"]
        interactive = [row for row in intakes if row.get("interactive")]
        source = interactive if interactive else sorted(
            intakes,
            key=lambda row: row.get("observed_at", ""),
            reverse=True,
        )[:8]
        records = []
        for row in sorted(source, key=lambda item: item.get("observed_at", ""), reverse=True):
            records.append(self._work_record_summary(row, published=True))
        return records

    def get_work_record(self, observation_id: str) -> dict[str, Any]:
        row = next((item for item in self._memory()["intakes"] if item.get("observation_id") == observation_id), None)
        if not row:
            raise KeyError(f"未找到工作记录：{observation_id}")
        summary = self._work_record_summary(row, published=True)
        events = [
            event
            for event in self._memory()["events"]
            if observation_id in (event.get("source_observation_ids") or [])
        ]
        resident_ids = sorted({event.get("resident_id") for event in events if event.get("resident_id")})
        if not resident_ids:
            resident_ids = sorted({
                mention.get("resident_id")
                for mention in (row.get("mentions") or [])
                if mention.get("resident_id")
            })
        if not resident_ids and row.get("resident_id"):
            resident_ids = [row["resident_id"]]
        sections: list[dict[str, Any]] = []
        by_cat: dict[str, list[str]] = {}
        for event in events:
            cat = CATEGORY_ZH.get(str(event.get("category")), str(event.get("category")))
            text = str(event.get("source_excerpt") or f"{event.get('predicate')}={event.get('value')}")
            by_cat.setdefault(cat, []).append(text)
        for title, items in by_cat.items():
            sections.append({"title": title, "items": items})
        if not sections:
            sections.append({"title": "原始笔记", "items": [str(row.get("note") or "")]})

        related_residents = [
            {
                "resident_id": rid,
                "display_name": self._resident_label(rid) or rid,
            }
            for rid in resident_ids
        ]
        follow_ups = [
            task
            for task in self._memory()["follow_ups"]
            if task.get("resident_id") in resident_ids
        ][:6]
        return {
            **summary,
            "note": row.get("note"),
            "sections": sections,
            "events": [
                {
                    "memory_id": event.get("memory_id"),
                    "predicate": event.get("predicate"),
                    "value": event.get("value"),
                    "category_zh": CATEGORY_ZH.get(str(event.get("category")), str(event.get("category"))),
                    "excerpt": event.get("source_excerpt"),
                    "importance": event.get("importance"),
                    "confidence": event.get("confidence"),
                }
                for event in events
            ],
            "related_residents": related_residents,
            "follow_ups": [
                {
                    "title": task.get("title"),
                    "suggested_action": task.get("suggested_action"),
                    "priority": task.get("priority"),
                }
                for task in follow_ups
            ],
            "comments": [],
        }

    def _work_record_summary(self, row: dict[str, Any], *, published: bool) -> dict[str, Any]:
        note = str(row.get("note") or "").strip()
        events = [
            event
            for event in self._memory()["events"]
            if row.get("observation_id") in (event.get("source_observation_ids") or [])
        ]
        bullets = [str(event.get("source_excerpt") or event.get("predicate")) for event in events[:4]]
        if not bullets and note:
            bullets = [line.strip(" -•") for line in note.splitlines() if line.strip()][:3] or [note[:80]]
        names = sorted(
            {
                self._resident_label(event.get("resident_id")) or event.get("resident_id")
                for event in events
                if event.get("resident_id")
            }
        )
        if not names:
            names = sorted(
                {
                    self._resident_label(mention.get("resident_id")) or mention.get("resident_id")
                    for mention in (row.get("mentions") or [])
                    if mention.get("resident_id")
                }
            )
        if not names and row.get("resident_id"):
            names = [self._resident_label(row["resident_id"]) or row["resident_id"]]
        title = "交班工作记录"
        if names:
            title = f"{'、'.join(names[:2])}相关交班记录"
        return {
            "observation_id": row.get("observation_id"),
            "title": title,
            "time_label": _time_label(str(row.get("observed_at", ""))),
            "status": "已发布" if published else "草稿",
            "author": "张护工" if row.get("interactive") else "系统合成",
            "bullets": bullets,
            "resident_names": names,
            "preview": note[:100],
        }

    # --------------------------------------------------------------- intake
    def preview_mentions(self, note: str) -> dict[str, Any]:
        intake = build_observation(None, note, self.as_of)
        mentions, unresolved = resolve_mentions_local(intake, self.profiles)
        return {
            "mentions": [
                {
                    "resident_id": item["resident_id"],
                    "display_name": item.get("display_name") or self._resident_label(item["resident_id"]),
                    "excerpt": item.get("source_excerpt") or item.get("excerpt"),
                }
                for item in mentions
            ],
            "unresolved": unresolved,
            "sample_note": sample_note_for(None),
        }

    def _persist_intake(
        self,
        observation: dict[str, Any],
        mentions: list[dict[str, Any]],
        unresolved: list[dict[str, Any]],
    ) -> None:
        observation["interactive"] = True
        if mentions:
            self.store.upsert_intake(observation, resolve_status="resolved", unresolved_reason=None)
            self.store.replace_mentions(observation["observation_id"], mentions)
        else:
            reason = (unresolved[0].get("reason") if unresolved else None) or "no_roster_name_in_note"
            self.store.upsert_intake(observation, resolve_status="unresolved", unresolved_reason=reason)
            self.store.replace_mentions(observation["observation_id"], [])
        self.store.commit()
        observation["mentions"] = mentions
        interactive_path = self.run_dir / "interactive_observations.jsonl"
        write_jsonl(interactive_path, read_jsonl(interactive_path) + [observation])
        if unresolved and not mentions:
            unresolved_path = self.run_dir / "llm_unresolved_mentions.jsonl"
            write_jsonl(unresolved_path, read_jsonl(unresolved_path) + unresolved)
        self._invalidate_memory()

    def submit_note(self, note: str, *, as_of: str | None = None) -> dict[str, Any]:
        day = as_of or self.as_of
        if as_of:
            self.as_of = as_of
        observation = build_observation(None, note, day)
        existing_ids = {row["observation_id"] for row in self.store.load_intakes()}
        if observation["observation_id"] in existing_ids:
            observation["observation_id"] = new_id()

        mentions, unresolved = resolve_mentions_local(observation, self.profiles)
        self._persist_intake(observation, mentions, unresolved)

        if unresolved and not mentions:
            result = {
                "ok": False,
                "reason": "unresolved",
                "pipeline_ran": False,
                "message": "未能从笔记中指认名册中的长者，原文已保存，本轮不写入个人记忆。",
                "unresolved": unresolved,
                "observation": observation,
                "changes": [],
                "pending_facts": [],
                "draft": None,
                "work_record": self._work_record_summary(observation, published=True),
            }
            self.last_turn = result
            return result

        if not self.config_ok:
            result = {
                "ok": True,
                "pipeline_ran": False,
                "message": "原文已保存，DeepSeek 当前不可用，尚未抽取记忆",
                "observation": observation,
                "mentions": [
                    {"resident_id": item["resident_id"], "display_name": item.get("display_name") or item["resident_id"]}
                    for item in mentions
                ],
                "new_event_count": 0,
                "changes": [],
                "pending_facts": [],
                "draft": {
                    "status_text": "原文已保存，DeepSeek 当前不可用，尚未抽取记忆。",
                    "key_changes": [],
                    "completed": [line.strip() for line in note.splitlines() if line.strip()][:4] or [note[:120]],
                    "pending": ["DeepSeek 恢复可用后可抽取事件与趋势"],
                    "tips": [],
                    "residents": [
                        {
                            "resident_id": item["resident_id"],
                            "display_name": item.get("display_name") or item["resident_id"],
                        }
                        for item in mentions
                    ],
                },
                "work_record": self._work_record_summary(observation, published=True),
            }
            self.last_turn = result
            return result

        before_by_id = {
            item["resident_id"]: capture_memory_slice(self.run_dir, item["resident_id"], store=self.store)
            for item in mentions
        }
        observations = self.store.load_intakes()

        new_events = self.pipeline.extract_observation_events(observation, self.run_dir, profiles=self.profiles)
        self.pipeline.process_new_events(profiles=self.profiles, observations=observations, run_dir=self.run_dir)
        self.pipeline.reflect_for_day(
            resident=None,
            as_of=day,
            profiles=self.profiles,
            observations=observations,
            run_dir=self.run_dir,
            overwrite=True,
            resident_ids=[item["resident_id"] for item in mentions],
        )
        self._invalidate_memory()

        changes: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []
        pending_ids: set[str] = set()
        memory = self._memory()
        clusters_by_id = {row["cluster_id"]: row for row in memory.get("fact_clusters") or []}
        for mention in mentions:
            after = capture_memory_slice(self.run_dir, mention["resident_id"], store=self.store)
            before = before_by_id[mention["resident_id"]]
            report = format_diff_report(before, after)
            change = self._structured_diff(before, after, mention)
            change["report"] = report
            changes.append(change)
            for fid, fact in after["facts"].items():
                if fact.get("status") in {"candidate", "contested"} and (
                    fid not in before["facts"]
                    or before["facts"][fid].get("status") != fact.get("status")
                ):
                    pending_ids.add(fid)
                    cluster = clusters_by_id.get(fact.get("cluster_id") or "")
                    pending.append(
                        {
                            "memory_id": fid,
                            "resident_id": mention["resident_id"],
                            "display_name": mention.get("display_name") or mention["resident_id"],
                            "predicate": fact.get("predicate"),
                            "value": fact.get("value"),
                            "status": fact.get("status"),
                            "status_zh": STATUS_ZH.get(str(fact.get("status")), str(fact.get("status"))),
                            "confidence": fact.get("confidence"),
                            "supersedes": fact.get("supersedes"),
                            "cluster_span": (
                                f"{cluster.get('first_date')} ~ {cluster.get('last_date')}（{cluster.get('support_count')} 条）"
                                if cluster
                                else None
                            ),
                        }
                    )

        draft = self._build_handoff_draft(note, mentions, changes, new_events)
        result = {
            "ok": True,
            "pipeline_ran": True,
            "observation": observation,
            "mentions": [
                {"resident_id": item["resident_id"], "display_name": item.get("display_name") or item["resident_id"]}
                for item in mentions
            ],
            "new_event_count": len(new_events),
            "changes": changes,
            "pending_facts": pending,
            "draft": draft,
            "work_record": self._work_record_summary(observation, published=True),
        }
        self.last_turn = result
        return result

    @staticmethod
    def _structured_diff(before: dict[str, Any], after: dict[str, Any], mention: dict[str, Any]) -> dict[str, Any]:
        new_events = [after["events"][eid] for eid in sorted(set(after["events"]) - set(before["events"]))]
        new_facts = [after["facts"][fid] for fid in sorted(set(after["facts"]) - set(before["facts"]))]
        new_trends = [after["trends"][tid] for tid in sorted(set(after["trends"]) - set(before["trends"]))]
        new_tasks = [after["tasks"][tid] for tid in sorted(set(after["tasks"]) - set(before["tasks"]))]
        return {
            "resident_id": mention["resident_id"],
            "display_name": mention.get("display_name") or mention["resident_id"],
            "events": [
                {
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "category_zh": CATEGORY_ZH.get(str(row.get("category")), str(row.get("category"))),
                    "excerpt": row.get("source_excerpt"),
                    "importance": row.get("importance"),
                    "confidence": row.get("confidence"),
                }
                for row in new_events
            ],
            "facts": [
                {
                    "predicate": row.get("predicate"),
                    "value": row.get("value"),
                    "status_zh": STATUS_ZH.get(str(row.get("status")), str(row.get("status"))),
                    "confidence": row.get("confidence"),
                }
                for row in new_facts
            ],
            "trends": [
                {
                    "dimension_zh": DIMENSION_ZH.get(str(row.get("dimension")), str(row.get("dimension"))),
                    "direction": row.get("direction"),
                    "content": row.get("content"),
                }
                for row in new_trends
            ],
            "follow_ups": [{"title": row.get("title"), "priority": row.get("priority")} for row in new_tasks],
        }

    def _build_handoff_draft(
        self,
        note: str,
        mentions: list[dict[str, Any]],
        changes: list[dict[str, Any]],
        new_events: list[dict[str, Any]],
    ) -> dict[str, Any]:
        overall = "今日整体平稳，已根据护工笔记更新记忆。"
        key_changes: list[str] = []
        completed: list[str] = []
        pending_items: list[str] = []
        for change in changes:
            for event in change.get("events") or []:
                text = str(event.get("excerpt") or f"{event.get('predicate')}={event.get('value')}")
                completed.append(f"{change['display_name']}：{text}")
            for trend in change.get("trends") or []:
                key_changes.append(str(trend.get("content") or trend.get("dimension_zh")))
            for task in change.get("follow_ups") or []:
                pending_items.append(str(task.get("title") or ""))
        if not completed:
            completed = [line.strip() for line in note.splitlines() if line.strip()][:4] or [note[:120]]
        if not key_changes and new_events:
            key_changes = [str(row.get("source_excerpt") or row.get("predicate")) for row in new_events[:3]]
        tips = []
        for mention in mentions:
            detail = self.get_resident_detail(mention["resident_id"])
            prefs = portrait_preference_texts(detail.get("portrait") or {}) or (detail["profile"].get("preferences") or [])
            if prefs:
                tips.append(f"{mention.get('display_name')}偏好「{'、'.join(prefs[:2])}」，交接时可用温和语气提醒相关安排。")
        return {
            "status_text": overall,
            "key_changes": key_changes[:6],
            "completed": completed[:8],
            "pending": pending_items[:6] or ["继续按班次巡视并补充异常变化"],
            "tips": tips[:3],
            "residents": [
                {"resident_id": item["resident_id"], "display_name": item.get("display_name") or item["resident_id"]}
                for item in mentions
            ],
        }

    # --------------------------------------------------------------- facts
    def list_today_follow_ups(self, *, limit: int = 12) -> list[dict[str, Any]]:
        """Open follow-ups due today or in the last few days as of the demo day."""
        closed = {"done", "dismissed", "closed"}
        day = date.fromisoformat(self.as_of)
        earliest = (day - timedelta(days=3)).isoformat()
        day_s = day.isoformat()
        rows: list[dict[str, Any]] = []
        for task in self._memory().get("follow_ups") or []:
            if str(task.get("status") or "") in closed:
                continue
            due = str(task.get("due_date") or "")[:10]
            created = str(task.get("created_at") or "")[:10]
            anchor = due or created
            if not anchor or anchor > day_s or anchor < earliest:
                continue
            priority = str(task.get("priority") or "medium")
            rows.append(
                {
                    "follow_up_id": task.get("follow_up_id"),
                    "resident_id": task.get("resident_id"),
                    "display_name": self._resident_label(task.get("resident_id")) or task.get("resident_id"),
                    "title": task.get("title"),
                    "priority": priority,
                    "priority_zh": {"high": "高", "medium": "中", "low": "低"}.get(priority, priority),
                    "suggested_action": task.get("suggested_action"),
                    "question_to_confirm": task.get("question_to_confirm"),
                    "due_date": due or None,
                    "status": task.get("status"),
                }
            )
        priority_rank = {"high": 0, "medium": 1, "low": 2}
        rows.sort(
            key=lambda row: (
                0 if str(row.get("due_date") or "") == day_s else 1,
                priority_rank.get(str(row.get("priority")), 9),
                str(row.get("due_date") or "9999"),
                str(row.get("follow_up_id") or ""),
            )
        )
        return rows[:limit]

    def list_pending_facts(self, *, limit: int = 12) -> list[dict[str, Any]]:
        memory = self._memory()
        facts, clusters = memory["facts"], memory["fact_clusters"]
        pending = pending_facts(facts)
        pending = sorted(
            pending,
            key=lambda row: (str(row.get("valid_from") or ""), str(row.get("memory_id") or "")),
            reverse=True,
        )
        clusters_by_id = {row["cluster_id"]: row for row in clusters}
        rows = []
        for fact in pending[:limit]:
            cluster = clusters_by_id.get(fact.get("cluster_id") or "")
            rows.append(
                {
                    "memory_id": fact.get("memory_id"),
                    "resident_id": fact.get("resident_id"),
                    "display_name": self._resident_label(fact.get("resident_id")) or fact.get("resident_id"),
                    "predicate": fact.get("predicate"),
                    "value": fact.get("value"),
                    "status": fact.get("status"),
                    "status_zh": STATUS_ZH.get(str(fact.get("status")), str(fact.get("status"))),
                    "confidence": fact.get("confidence"),
                    "relation": fact.get("relation"),
                    "supersedes": fact.get("supersedes"),
                    "cluster_span": (
                        f"{cluster.get('first_date')} ~ {cluster.get('last_date')}（{cluster.get('support_count')} 条）"
                        if cluster
                        else None
                    ),
                }
            )
        return rows

    def pending_fact_count(self) -> int:
        return len(pending_facts(self._memory()["facts"]))

    def review_fact(self, memory_id: str, action: str) -> dict[str, Any]:
        facts = self.store.load_facts()
        clusters = self.store.load_fact_clusters()
        if action == "confirm":
            ok, message = apply_confirm(facts, clusters, memory_id)
        elif action == "reject":
            ok, message = apply_reject(facts, clusters, memory_id)
        elif action == "supersede":
            current = find_by(facts, "memory_id", memory_id)
            if not current or not current.get("supersedes"):
                return {"ok": False, "message": "该事实没有可取代的旧结论。"}
            ok, message = apply_supersede_rows(facts, clusters, current["supersedes"], memory_id)
        else:
            return {"ok": False, "message": f"未知操作：{action}"}
        if ok:
            self.store.replace_facts_and_clusters(facts, clusters)
            self.store.commit()
            save_facts_and_clusters(self.run_dir, facts, clusters)
            self._invalidate_memory()
        return {"ok": ok, "message": message}

    # ---------------------------------------------------------------- agent model
    def _answer_client(self) -> Any | None:
        events = getattr(self.pipeline, "events", None)
        return getattr(events, "client", None)

    def finish(self) -> dict[str, Any]:
        manifest = read_json(self.run_dir / "run_manifest.json", {}) or {}
        manifest["status"] = "success"
        manifest["finished_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
        write_json(self.run_dir / "run_manifest.json", manifest)
        if self._agent_runtime is not None:
            self._agent_runtime.close()
            self._agent_runtime = None
        return {"run_id": self.run_dir.name, "path": str(self.run_dir)}
