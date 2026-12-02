"""Checkpointable LLM-first CareMemory pipeline.

All LLM outputs are candidates. This module owns orchestration only; validators
in :mod:`carememory.llm_memory` decide what can enter each snapshot.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from carememory.fact_cluster import (
    empty_cluster as empty_fact_cluster,
    facts_valid_as_of,
    reinforce_fact_with_events,
    window_dates_eligible,
)
from carememory.fact_retrieve import build_event_fact_index, retrieve_for_window
from carememory.ids import daily_state_biz_id, new_id
from carememory.llm_extractor import DeepSeekEventExtractor, JsonCompleter
from carememory.llm_memory import CandidateReviewAgent, FactConsolidationAgent, FollowUpPlanningAgent, TrendReflectionAgent
from carememory.mention_resolver import MentionResolver, bind_resident
from carememory.pipeline import build_daily_states
from carememory.run_store import mark_stage, read_jsonl, write_json, write_jsonl
from carememory.store import MemoryStore
from carememory.trend_cluster import (
    ROLE_CURRENT,
    active_trend_for_slot,
    add_state_to_cluster,
    cluster_key,
    day_direction,
    drop_state_from_clusters,
    empty_cluster as empty_trend_cluster,
    event_ids_for_direction,
    is_cluster_eligible as trend_cluster_eligible,
    local_reinforce_trend,
    make_cluster_id as make_trend_cluster_id,
    mark_improving,
    mark_resolved,
    recompute_cluster_dates,
)

__all__ = [
    "LLMPipeline",
    "empty_fact_cluster",
    "empty_trend_cluster",
]

FIRST_WINDOW_MAX_DAYS = 12
MAX_MATERIAL_EVENTS = 28
WINDOW_STATE_FILE = "llm_fact_window_state.json"


def _load_inputs(data_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    profiles = json.loads((data_dir / "profiles.json").read_text(encoding="utf-8"))
    observations = read_jsonl(data_dir / "observations.jsonl")
    return profiles, sorted(observations, key=lambda row: row["observed_at"])


def _as_of_rows(rows: Iterable[dict[str, Any]], resident_id: str, as_of: str, date_field: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["resident_id"] == resident_id and str(row[date_field])[:10] <= as_of]


class LLMPipeline:
    def __init__(self, client: JsonCompleter, *, review_model: str | None = None, store: MemoryStore | None = None) -> None:
        self.events = DeepSeekEventExtractor(client)
        self.facts = FactConsolidationAgent(client)
        self.trends = TrendReflectionAgent(client)
        self.follow_ups = FollowUpPlanningAgent(client)
        self.reviewer = CandidateReviewAgent(client, review_model)
        self.store = store

    def _sync_intake(self, observation: dict[str, Any], mentions: list[dict[str, Any]], misses: list[dict[str, Any]]) -> None:
        if self.store is None:
            return
        if mentions:
            self.store.upsert_intake(observation, resolve_status="resolved", unresolved_reason=None)
            self.store.replace_mentions(observation["observation_id"], mentions)
        else:
            reason = (misses[0].get("reason") if misses else None) or "no_roster_name_in_note"
            self.store.upsert_intake(observation, resolve_status="unresolved", unresolved_reason=reason)
            self.store.replace_mentions(observation["observation_id"], [])
        self.store.commit()

    def _sync_events(self, events: list[dict[str, Any]], errors: list[dict[str, Any]] | None = None) -> None:
        if self.store is None:
            return
        for event in events:
            self.store.upsert_event(event)
        if errors is not None:
            self.store.replace_errors("event", errors)
        self.store.commit()

    def _sync_facts(self, facts: list[dict[str, Any]], clusters: dict[str, dict[str, Any]], errors: list[dict[str, Any]] | None = None) -> None:
        if self.store is None:
            return
        self.store.replace_facts_and_clusters(facts, list(clusters.values()))
        if errors is not None:
            self.store.replace_errors("fact", errors)
        self.store.commit()

    def _sync_reflect(
        self,
        states: list[dict[str, Any]],
        trends: list[dict[str, Any]],
        clusters: dict[str, dict[str, Any]],
        tasks: list[dict[str, Any]],
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        if self.store is None:
            return
        self.store.replace_daily_states(states)
        self.store.replace_trends_and_clusters(trends, list(clusters.values()))
        self.store.replace_follow_ups(tasks)
        if errors is not None:
            self.store.replace_errors("reflect", errors)
        self.store.commit()

    def _sync_meta(self, manifest: dict[str, Any]) -> None:
        if self.store is None:
            return
        self.store.upsert_meta(manifest)
        self.store.commit()

    def run(self, *, data_dir: Path, run_dir: Path, manifest: dict[str, Any], stages: set[str], resume: bool = False) -> dict[str, Path]:
        profiles, observations = _load_inputs(data_dir)
        paths: dict[str, Path] = {}
        if "events" in stages:
            paths["llm_events"] = self.run_events(observations, profiles, run_dir, manifest, resume)
        event_path = run_dir / "llm_events.jsonl"
        events = read_jsonl(event_path)
        if not event_path.exists() and (stages - {"events"}):
            raise RuntimeError("events stage must run successfully before facts, reflect, review")
        if "facts" in stages:
            fact_paths = self.run_facts(profiles, observations, events, run_dir, manifest, resume)
            paths.update(fact_paths)
        facts = read_jsonl(run_dir / "llm_facts.jsonl")
        if "reflect" in stages:
            paths.update(self.run_reflect(profiles, observations, events, facts, run_dir, manifest, resume))
        if "review" in stages:
            paths["llm_follow_ups"] = self.run_review(run_dir, manifest)
        return paths

    def _assign_event_ids(self, new_events: list[dict[str, Any]], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
        used = {row["memory_id"] for row in existing}
        for event in new_events:
            biz_id = event.get("memory_id") or new_id()
            while biz_id in used:
                biz_id = new_id()
            event["memory_id"] = biz_id
            used.add(biz_id)
        return new_events

    def run_events(
        self,
        observations: list[dict[str, Any]],
        profiles: list[dict[str, Any]],
        run_dir: Path,
        manifest: dict[str, Any],
        resume: bool,
    ) -> Path:
        path = run_dir / "llm_events.jsonl"
        unresolved_path = run_dir / "llm_unresolved_mentions.jsonl"
        existing = read_jsonl(path) if resume else []
        unresolved = read_jsonl(unresolved_path) if resume else []
        completed = {source for event in existing for source in event.get("source_observation_ids", [])}
        completed.update(row.get("observation_id") for row in unresolved)
        rows = existing[:]
        errors: list[dict[str, Any]] = []
        resolver = MentionResolver(self.events.client)
        for observation in observations:
            if observation["observation_id"] in completed:
                continue
            try:
                mentions, misses = resolver.resolve(observation, profiles)
                unresolved.extend(misses)
                new_events: list[dict[str, Any]] = []
                for mention in mentions:
                    new_events.extend(self.events.extract(bind_resident(observation, mention)))
                assigned = self._assign_event_ids(new_events, rows)
                rows.extend(assigned)
                self._sync_intake(observation, mentions, misses)
                self._sync_events(assigned)
            except Exception as error:
                errors.append({"observation_id": observation["observation_id"], "error": str(error)})
            write_jsonl(path, rows)
            write_jsonl(unresolved_path, unresolved)
        write_jsonl(run_dir / "llm_event_errors.jsonl", errors)
        self._sync_events(rows, errors)
        mark_stage(run_dir, manifest, "events", status="success", count=len(rows), rejected_calls=len(errors), unresolved_count=len(unresolved))
        self._sync_meta(manifest)
        return path

    def extract_observation_events(
        self,
        observation: dict[str, Any],
        run_dir: Path,
        *,
        profiles: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Resolve an intake and append per-resident events to the run snapshot."""
        path = run_dir / "llm_events.jsonl"
        existing = self.store.load_events() if self.store is not None else read_jsonl(path)
        resolver = MentionResolver(self.events.client)
        mentions, misses = resolver.resolve(observation, profiles or [])
        if misses:
            unresolved_path = run_dir / "llm_unresolved_mentions.jsonl"
            write_jsonl(unresolved_path, read_jsonl(unresolved_path) + misses)
        new_events: list[dict[str, Any]] = []
        for mention in mentions:
            new_events.extend(self.events.extract(bind_resident(observation, mention)))
        new_events = self._assign_event_ids(new_events, existing)
        write_jsonl(path, existing + new_events)
        self._sync_intake(observation, mentions, misses)
        self._sync_events(new_events)
        return new_events

    def _process_one_fact_event(
        self,
        event: dict[str, Any],
        *,
        profiles_by_id: dict[str, dict[str, Any]],
        observations_by_id: dict[str, dict[str, Any]],
        events_by_id: dict[str, dict[str, Any]],
        clusters: dict[str, dict[str, Any]],
        facts: list[dict[str, Any]],
    ) -> tuple[int, list[dict[str, Any]]]:
        """Deprecated literal-cluster path; kept only for API compatibility."""
        return 0, []

    def _load_fact_window_state(self, run_dir: Path) -> dict[str, str]:
        path = run_dir / WINDOW_STATE_FILE
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(k): str(v)[:10] for k, v in raw.items() if v}

    def _save_fact_window_state(self, run_dir: Path, state: dict[str, str]) -> None:
        write_json(run_dir / WINDOW_STATE_FILE, state)

    def _window_events_for_resident(
        self,
        events: list[dict[str, Any]],
        *,
        resident_id: str,
        last_as_of: str | None,
        as_of: str,
    ) -> list[dict[str, Any]]:
        rows = [
            row
            for row in events
            if row.get("resident_id") == resident_id and str(row.get("occurred_at", ""))[:10] <= as_of
        ]
        if last_as_of:
            rows = [row for row in rows if str(row.get("occurred_at", ""))[:10] > last_as_of]
        else:
            # First consolidation: cap lookback window.
            from datetime import date, timedelta

            try:
                end = date.fromisoformat(as_of)
                start = (end - timedelta(days=FIRST_WINDOW_MAX_DAYS - 1)).isoformat()
                rows = [row for row in rows if str(row.get("occurred_at", ""))[:10] >= start]
            except ValueError:
                pass
        return sorted(rows, key=lambda row: (row["occurred_at"], row["memory_id"]))

    def _apply_consolidation_candidates(
        self,
        candidates: list[dict[str, Any]],
        *,
        facts: list[dict[str, Any]],
        events_by_id: dict[str, dict[str, Any]],
    ) -> None:
        facts_by_id = {row["memory_id"]: row for row in facts}
        for cand in candidates:
            relation = cand.get("relation")
            if relation == "reinforces":
                target = facts_by_id.get(str(cand.get("target_fact_id") or ""))
                if not target:
                    continue
                evs = [events_by_id[eid] for eid in cand.get("evidence_event_ids") or [] if eid in events_by_id]
                reinforce_fact_with_events(target, evs)
                continue
            if relation == "contradicts":
                target = facts_by_id.get(str(cand.get("target_fact_id") or cand.get("supersedes") or ""))
                if target:
                    target["status"] = "contested"
                cand["status"] = "contested"
                cand["relation"] = "contradicts"
                facts.append(cand)
                facts_by_id[cand["memory_id"]] = cand
                continue
            if relation == "supersedes":
                target_id = str(cand.get("target_fact_id") or cand.get("supersedes") or "")
                cand["status"] = "candidate"
                cand["supersedes"] = target_id
                cand["relation"] = "supersedes"
                facts.append(cand)
                facts_by_id[cand["memory_id"]] = cand
                continue
            # new
            cand["status"] = "candidate"
            cand["relation"] = "new"
            facts.append(cand)
            facts_by_id[cand["memory_id"]] = cand

    def _consolidate_resident_window(
        self,
        *,
        resident: dict[str, Any],
        as_of: str,
        window_events: list[dict[str, Any]],
        events_by_id: dict[str, dict[str, Any]],
        observations_by_id: dict[str, dict[str, Any]],
        facts: list[dict[str, Any]],
        index,
    ) -> tuple[int, list[dict[str, Any]]]:
        llm_calls = 0
        errors: list[dict[str, Any]] = []
        material_events, related_facts = retrieve_for_window(
            index=index,
            resident_id=resident["resident_id"],
            window_events=window_events,
            events_by_id=events_by_id,
            facts=facts,
        )
        # Cap prompt size: keep all window seeds, then fill with retrieved neighbors.
        if len(material_events) > MAX_MATERIAL_EVENTS:
            window_ids = {row["memory_id"] for row in window_events}
            seeds = [row for row in material_events if row["memory_id"] in window_ids]
            extras = [row for row in material_events if row["memory_id"] not in window_ids]
            # Prefer recent + higher importance extras.
            extras.sort(
                key=lambda row: (
                    float(row.get("importance") or 0.0),
                    str(row.get("occurred_at") or ""),
                ),
                reverse=True,
            )
            budget = max(0, MAX_MATERIAL_EVENTS - len(seeds))
            material_events = sorted(
                seeds + extras[:budget],
                key=lambda row: (row.get("occurred_at", ""), row.get("memory_id", "")),
            )
        material_dates = [row["occurred_at"][:10] for row in material_events]
        if not window_dates_eligible(material_dates) and not window_dates_eligible(
            [row["occurred_at"][:10] for row in window_events]
        ):
            return llm_calls, errors
        try:
            candidates = self.facts.consolidate_window(
                resident=resident,
                as_of=as_of,
                material_events=material_events or window_events,
                related_facts=related_facts,
                observations_by_id=observations_by_id,
                existing_facts=facts,
            )
            llm_calls += 1
            self._apply_consolidation_candidates(candidates, facts=facts, events_by_id=events_by_id)
        except Exception as error:
            errors.append({"resident_id": resident["resident_id"], "as_of": as_of, "error": str(error)})
        return llm_calls, errors

    def run_facts(self, profiles: list[dict[str, Any]], observations: list[dict[str, Any]], events: list[dict[str, Any]], run_dir: Path, manifest: dict[str, Any], resume: bool) -> dict[str, Path]:
        """Per-resident semantic window consolidation with similarity recall."""
        fact_path = run_dir / "llm_facts.jsonl"
        cluster_path = run_dir / "llm_fact_clusters.jsonl"
        profiles_by_id = {row["resident_id"]: row for row in profiles}
        observations_by_id = {row["observation_id"]: row for row in observations}
        events_by_id = {row["memory_id"]: row for row in events}
        ordered_events = sorted(events, key=lambda row: (row["occurred_at"], row["memory_id"]))

        if resume and self.store is not None:
            facts = self.store.load_facts()
            clusters = {row["cluster_id"]: row for row in self.store.load_fact_clusters()}
        else:
            facts = read_jsonl(fact_path) if resume else []
            clusters = {}
            if resume:
                for row in read_jsonl(cluster_path):
                    clusters[row["cluster_id"]] = row

        window_state = self._load_fact_window_state(run_dir) if resume else {}
        index = build_event_fact_index(ordered_events, facts)
        llm_calls = 0
        errors: list[dict[str, Any]] = []

        # Determine as_of per resident from latest event.
        latest_by_resident: dict[str, str] = {}
        for event in ordered_events:
            rid = event["resident_id"]
            day = event["occurred_at"][:10]
            if rid not in latest_by_resident or day > latest_by_resident[rid]:
                latest_by_resident[rid] = day

        for resident_id, as_of in sorted(latest_by_resident.items()):
            resident = profiles_by_id.get(resident_id)
            if resident is None:
                continue
            last_as_of = window_state.get(resident_id)
            if last_as_of and last_as_of >= as_of:
                continue
            window_events = self._window_events_for_resident(
                ordered_events, resident_id=resident_id, last_as_of=last_as_of, as_of=as_of
            )
            if not window_events:
                window_state[resident_id] = as_of
                continue
            window_dates = [row["occurred_at"][:10] for row in window_events]
            # Soft gate: need enough calendar span in window before paying for LLM;
            # recall may still expand material pack inside consolidate.
            if not window_dates_eligible(window_dates):
                # Keep waiting; do not advance checkpoint past incomplete window.
                continue
            calls, batch_errors = self._consolidate_resident_window(
                resident=resident,
                as_of=as_of,
                window_events=window_events,
                events_by_id=events_by_id,
                observations_by_id=observations_by_id,
                facts=facts,
                index=index,
            )
            llm_calls += calls
            errors.extend(batch_errors)
            # Advance checkpoint even on empty LLM result to avoid empty-loop hammering.
            if not batch_errors:
                window_state[resident_id] = as_of
            # Refresh index with any new facts.
            index = build_event_fact_index(ordered_events, facts)
            write_jsonl(fact_path, facts)
            write_jsonl(cluster_path, list(clusters.values()))
            self._save_fact_window_state(run_dir, window_state)
            self._sync_facts(facts, clusters)

        write_jsonl(fact_path, facts)
        write_jsonl(cluster_path, list(clusters.values()))
        write_jsonl(run_dir / "llm_fact_errors.jsonl", errors)
        self._save_fact_window_state(run_dir, window_state)
        self._sync_facts(facts, clusters, errors)
        mark_stage(
            run_dir,
            manifest,
            "facts",
            status="success",
            count=len(facts),
            candidate_count=sum(row.get("status") == "candidate" for row in facts),
            cluster_count=len(clusters),
            llm_calls=llm_calls,
            rejected_calls=len(errors),
            mode="semantic_window",
        )
        self._sync_meta(manifest)
        return {"llm_facts": fact_path, "llm_fact_clusters": cluster_path}

    def process_new_events(
        self,
        *,
        profiles: list[dict[str, Any]],
        observations: list[dict[str, Any]],
        run_dir: Path,
        manifest: dict[str, Any] | None = None,
    ) -> dict[str, Path]:
        """Resume fact formation for events not yet in any cluster (interactive path)."""
        events = self.store.load_events() if self.store is not None else read_jsonl(run_dir / "llm_events.jsonl")
        return self.run_facts(profiles, observations, events, run_dir, manifest or {"stages": {}}, resume=True)

    def _ingest_daily_state(
        self,
        state: dict[str, Any],
        *,
        resident: dict[str, Any],
        facts: list[dict[str, Any]],
        events_by_id: dict[str, dict[str, Any]],
        states_by_id: dict[str, dict[str, Any]],
        clusters: dict[str, dict[str, Any]],
        trends: list[dict[str, Any]],
        allow_llm: bool,
    ) -> tuple[int, list[dict[str, Any]], bool]:
        """Fold one daily_state into trend clusters. Returns (llm_calls, new_trends, care_gap)."""
        llm_calls = 0
        new_trends: list[dict[str, Any]] = []
        as_of = state["date"]
        resident_id = state["resident_id"]
        care_gap = any(row.get("polarity") == "care_gap" for row in state.get("signals") or [])
        dimensions = {row.get("dimension") for row in state.get("signals") or []}
        for trend in trends:
            if trend.get("resident_id") == resident_id and trend.get("status") in {"candidate", "active", "improving", "stable", "contested"}:
                dimensions.add(trend.get("dimension"))
        self.trends._trend_seq = max(self.trends._trend_seq, len(trends))
        for dimension in sorted(dim for dim in dimensions if dim):
            direction = day_direction(state, dimension)
            if direction is None:
                continue
            key = cluster_key(resident_id, dimension, direction)
            cluster_id = make_trend_cluster_id(key)
            cluster = clusters.get(cluster_id)
            if cluster is None:
                cluster = empty_trend_cluster(key)
                clusters[cluster_id] = cluster
            add_state_to_cluster(cluster, state, event_ids_for_direction(state, dimension, direction))
            recompute_cluster_dates(cluster, states_by_id)
            slot_trend = active_trend_for_slot(trends, resident_id, dimension)
            if slot_trend and slot_trend.get("direction") == direction:
                local_reinforce_trend(slot_trend, cluster, state)
                continue
            if slot_trend and slot_trend.get("direction") != direction:
                mark_improving(slot_trend, state)
                if trend_cluster_eligible(cluster):
                    mark_resolved(slot_trend, state)
                continue
            if allow_llm and trend_cluster_eligible(cluster) and slot_trend is None and not cluster.get("llm_generated"):
                window_states = [states_by_id[sid] for sid in cluster["state_ids"] if sid in states_by_id]
                window_events = [events_by_id[eid] for eid in cluster["event_ids"] if eid in events_by_id]
                confirmed = facts_valid_as_of(facts, resident_id=resident_id, as_of=as_of, statuses={"confirmed"})
                trend = self.trends.generate_from_cluster(
                    resident=resident,
                    as_of=as_of,
                    cluster=cluster,
                    window_states=window_states,
                    window_events=window_events,
                    facts=confirmed,
                    slot_trend=None,
                )
                llm_calls += 1
                cluster["llm_generated"] = True
                if trend:
                    cluster["trend_id"] = trend["memory_id"]
                    cluster["role"] = ROLE_CURRENT
                    trend["cluster_id"] = cluster["cluster_id"]
                    if trend.get("status") == "candidate":
                        trend["status"] = "active"
                    trends.append(trend)
                    new_trends.append(trend)
        return llm_calls, new_trends, care_gap

    def run_reflect(self, profiles: list[dict[str, Any]], observations: list[dict[str, Any]], events: list[dict[str, Any]], facts: list[dict[str, Any]], run_dir: Path, manifest: dict[str, Any], resume: bool) -> dict[str, Path]:
        state_path = run_dir / "daily_states.jsonl"
        states = build_daily_states(observations, profiles, events)
        write_jsonl(state_path, states)
        trend_path = run_dir / "llm_trends.jsonl"
        cluster_path = run_dir / "llm_trend_clusters.jsonl"
        task_path = run_dir / "llm_follow_ups.json"
        trends = read_jsonl(trend_path) if resume else []
        clusters: dict[str, dict[str, Any]] = {}
        if resume:
            for row in read_jsonl(cluster_path):
                clusters[row["cluster_id"]] = row
        tasks = json.loads(task_path.read_text(encoding="utf-8")) if resume and task_path.exists() else []
        ingested = {state_id for cluster in clusters.values() for state_id in cluster.get("state_ids", [])}
        done_tasks = {(row["resident_id"], row["created_at"][:10]) for row in tasks}
        errors: list[dict[str, Any]] = []
        profiles_by_id = {row["resident_id"]: row for row in profiles}
        events_by_id = {row["memory_id"]: row for row in events}
        states_by_id = {row["state_id"]: row for row in states}
        llm_calls = 0
        for state in sorted(states, key=lambda row: (row["date"], row["resident_id"])):
            if state["state_id"] in ingested:
                continue
            resident = profiles_by_id.get(state["resident_id"])
            if resident is None:
                continue
            as_of = state["date"]
            try:
                calls, new_trends, care_gap = self._ingest_daily_state(
                    state,
                    resident=resident,
                    facts=facts,
                    events_by_id=events_by_id,
                    states_by_id=states_by_id,
                    clusters=clusters,
                    trends=trends,
                    allow_llm=True,
                )
                llm_calls += calls
                write_jsonl(trend_path, trends)
                write_jsonl(cluster_path, list(clusters.values()))
                ingested.add(state["state_id"])
                if (state["resident_id"], as_of) not in done_tasks and (new_trends or care_gap):
                    scoped_events = _as_of_rows(events, state["resident_id"], as_of, "occurred_at")
                    confirmed = facts_valid_as_of(facts, resident_id=state["resident_id"], as_of=as_of, statuses={"confirmed"})
                    active = [row for row in trends if row["resident_id"] == state["resident_id"] and row["detected_on"] <= as_of and row["status"] in {"active", "improving", "stable"}]
                    open_tasks = [row for row in tasks if row["resident_id"] == state["resident_id"] and row["status"] == "pending_review"]
                    tasks.extend(self.follow_ups.generate(resident=resident, as_of=as_of, trends=active, facts=confirmed, events=scoped_events, open_tasks=open_tasks))
                    write_json(task_path, tasks)
                    done_tasks.add((state["resident_id"], as_of))
            except Exception as error:
                errors.append({"resident_id": state["resident_id"], "as_of": as_of, "stage": "reflect", "error": str(error)})
                write_jsonl(trend_path, trends)
                write_jsonl(cluster_path, list(clusters.values()))
                write_jsonl(run_dir / "llm_reflect_errors.jsonl", errors)
                raise
        write_jsonl(run_dir / "llm_reflect_errors.jsonl", errors)
        self._sync_reflect(states, trends, clusters, tasks, errors)
        mark_stage(run_dir, manifest, "reflect", status="success", state_count=len(states), trend_count=len(trends), follow_up_count=len(tasks), llm_calls=llm_calls)
        self._sync_meta(manifest)
        return {"daily_states": state_path, "llm_trends": trend_path, "llm_follow_ups": task_path, "llm_trend_clusters": cluster_path}

    def reflect_for_day(
        self,
        *,
        resident: dict[str, Any] | None = None,
        as_of: str,
        profiles: list[dict[str, Any]],
        observations: list[dict[str, Any]],
        run_dir: Path,
        overwrite: bool = True,
        resident_ids: list[str] | None = None,
    ) -> dict[str, Path]:
        """Rebuild states and ingest daily_states for one or more residents on as_of."""
        events = self.store.load_events() if self.store is not None else read_jsonl(run_dir / "llm_events.jsonl")
        facts = self.store.load_facts() if self.store is not None else read_jsonl(run_dir / "llm_facts.jsonl")
        state_path = run_dir / "daily_states.jsonl"
        states = build_daily_states(observations, profiles, events)
        write_jsonl(state_path, states)

        trend_path, cluster_path, task_path = run_dir / "llm_trends.jsonl", run_dir / "llm_trend_clusters.jsonl", run_dir / "llm_follow_ups.json"
        if self.store is not None:
            trends = self.store.load_trends()
            clusters = {row["cluster_id"]: row for row in self.store.load_trend_clusters()}
            tasks = self.store.load_follow_ups()
        else:
            trends = read_jsonl(trend_path)
            clusters = {row["cluster_id"]: row for row in read_jsonl(cluster_path)}
            tasks = json.loads(task_path.read_text(encoding="utf-8")) if task_path.exists() else []
        targets = resident_ids or ([resident["resident_id"]] if resident else [])
        events_by_id = {row["memory_id"]: row for row in events}
        states_by_id = {row["state_id"]: row for row in states}
        profiles_by_id = {row["resident_id"]: row for row in profiles}

        if overwrite:
            for resident_id in targets:
                today_id = daily_state_biz_id(resident_id, as_of)
                drop_state_from_clusters(clusters, today_id)
                for cluster in clusters.values():
                    recompute_cluster_dates(cluster, states_by_id)
                trends = [row for row in trends if not (row["resident_id"] == resident_id and row["detected_on"] == as_of)]
                tasks = [row for row in tasks if not (row["resident_id"] == resident_id and str(row.get("created_at", ""))[:10] == as_of)]

        new_tasks: list[dict[str, Any]] = []
        for resident_id in targets:
            person = profiles_by_id.get(resident_id)
            if person is None:
                continue
            ordered = [row for row in states if row["resident_id"] == resident_id and row["date"] <= as_of]
            ordered.sort(key=lambda row: row["date"])
            clustered_ids = {sid for cluster in clusters.values() for sid in cluster.get("state_ids", [])}
            for state in ordered:
                if state["state_id"] in clustered_ids and state["date"] != as_of:
                    continue
                allow_llm = state["date"] == as_of
                _calls, new_trends, care_gap = self._ingest_daily_state(
                    state,
                    resident=person,
                    facts=facts,
                    events_by_id=events_by_id,
                    states_by_id=states_by_id,
                    clusters=clusters,
                    trends=trends,
                    allow_llm=allow_llm,
                )
                if allow_llm and (new_trends or care_gap):
                    scoped_events = _as_of_rows(events, resident_id, as_of, "occurred_at")
                    confirmed = facts_valid_as_of(facts, resident_id=resident_id, as_of=as_of, statuses={"confirmed"})
                    active = [row for row in trends if row["resident_id"] == resident_id and row["detected_on"] <= as_of and row["status"] in {"active", "improving", "stable"}]
                    open_tasks = [row for row in tasks if row["resident_id"] == resident_id and row["status"] == "pending_review"]
                    created = self.follow_ups.generate(resident=person, as_of=as_of, trends=active, facts=confirmed, events=scoped_events, open_tasks=open_tasks)
                    tasks.extend(created)
                    new_tasks.extend(created)

        write_jsonl(trend_path, trends)
        write_jsonl(cluster_path, list(clusters.values()))
        write_json(task_path, tasks)

        trends_by_id = {row["memory_id"]: row for row in trends}
        reviewed: list[dict[str, Any]] = []
        new_ids = {row["follow_up_id"] for row in new_tasks}
        for task in tasks:
            if task.get("follow_up_id") in new_ids and task.get("priority") in {"medium", "high"} and task.get("review_status") == "pending":
                evidence = [events_by_id.get(key) or trends_by_id.get(key) for key in task.get("trigger_memory_ids", [])]
                reviewed.append(self.reviewer.review(task, evidence=[row for row in evidence if row]))
            else:
                reviewed.append(task)
        write_json(task_path, reviewed)
        self._sync_reflect(states, trends, clusters, reviewed)
        return {"daily_states": state_path, "llm_trends": trend_path, "llm_follow_ups": task_path}

    def run_review(self, run_dir: Path, manifest: dict[str, Any]) -> Path:
        path = run_dir / "llm_follow_ups.json"
        tasks = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        events = {row["memory_id"]: row for row in read_jsonl(run_dir / "llm_events.jsonl")}
        trends = {row["memory_id"]: row for row in read_jsonl(run_dir / "llm_trends.jsonl")}
        reviewed: list[dict[str, Any]] = []
        for task in tasks:
            if task.get("priority") in {"medium", "high"} and task.get("review_status") == "pending":
                evidence = [events.get(key) or trends.get(key) for key in task.get("trigger_memory_ids", [])]
                reviewed.append(self.reviewer.review(task, evidence=[row for row in evidence if row]))
            else:
                reviewed.append(task)
        write_json(path, reviewed)
        if self.store is not None:
            self.store.replace_follow_ups(reviewed)
            self.store.commit()
        mark_stage(run_dir, manifest, "review", status="success", reviewed_count=sum(row.get("review_status") in {"approved", "rejected"} for row in reviewed))
        self._sync_meta(manifest)
        return path
