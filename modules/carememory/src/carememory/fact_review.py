"""Pure Fact human-review operations shared by CLI tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from carememory.fact_cluster import apply_supersede
from carememory.run_store import read_jsonl, write_jsonl


def load_facts_and_clusters(run_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return read_jsonl(run_dir / "llm_facts.jsonl"), read_jsonl(run_dir / "llm_fact_clusters.jsonl")


def save_facts_and_clusters(run_dir: Path, facts: list[dict[str, Any]], clusters: list[dict[str, Any]]) -> None:
    write_jsonl(run_dir / "llm_facts.jsonl", facts)
    write_jsonl(run_dir / "llm_fact_clusters.jsonl", clusters)


def find_by(rows: list[dict[str, Any]], key: str, value: str) -> dict[str, Any] | None:
    for row in rows:
        if row.get(key) == value:
            return row
    return None


def apply_confirm(facts: list[dict[str, Any]], clusters: list[dict[str, Any]], fact_id: str) -> tuple[bool, str]:
    fact = find_by(facts, "memory_id", fact_id)
    if not fact:
        return False, f"未找到 Fact：{fact_id}"
    if fact.get("status") not in {"candidate", "contested"}:
        return False, f"当前状态不可确认：{fact.get('status')}"
    fact["status"] = "confirmed"
    fact["valid_to"] = None
    cluster = find_by(clusters, "cluster_id", fact.get("cluster_id") or "")
    if cluster:
        cluster["fact_id"] = fact["memory_id"]
        cluster["role"] = "current"
        cluster["status"] = "active"
    return True, f"已确认：{fact_id}"


def apply_reject(facts: list[dict[str, Any]], clusters: list[dict[str, Any]], fact_id: str) -> tuple[bool, str]:
    fact = find_by(facts, "memory_id", fact_id)
    if not fact:
        return False, f"未找到 Fact：{fact_id}"
    fact["status"] = "rejected"
    cluster = find_by(clusters, "cluster_id", fact.get("cluster_id") or "")
    if cluster and cluster.get("fact_id") == fact_id:
        cluster["fact_id"] = None
        cluster["role"] = "none"
    return True, f"已驳回：{fact_id}"


def apply_supersede_rows(
    facts: list[dict[str, Any]],
    clusters: list[dict[str, Any]],
    old_fact_id: str,
    new_fact_id: str,
) -> tuple[bool, str]:
    old_fact = find_by(facts, "memory_id", old_fact_id)
    new_fact = find_by(facts, "memory_id", new_fact_id)
    if not old_fact or not new_fact:
        return False, "旧 Fact 或新 Fact 不存在。"
    old_cluster = find_by(clusters, "cluster_id", old_fact.get("cluster_id") or "")
    new_cluster = find_by(clusters, "cluster_id", new_fact.get("cluster_id") or "")
    valid_to = new_fact.get("valid_from") or (new_cluster.get("first_date") if new_cluster else None)
    if not valid_to:
        return False, "无法确定旧结论截止日期 valid_to。"
    apply_supersede(old_fact, new_fact, old_cluster, new_cluster, valid_to=str(valid_to))
    return True, f"已取代：{old_fact_id} → {new_fact_id}（旧结论 valid_to={valid_to}）"


def confirm_fact(run_dir: Path, fact_id: str) -> tuple[bool, str]:
    facts, clusters = load_facts_and_clusters(run_dir)
    ok, message = apply_confirm(facts, clusters, fact_id)
    if ok:
        save_facts_and_clusters(run_dir, facts, clusters)
    return ok, message


def reject_fact(run_dir: Path, fact_id: str) -> tuple[bool, str]:
    facts, clusters = load_facts_and_clusters(run_dir)
    ok, message = apply_reject(facts, clusters, fact_id)
    if ok:
        save_facts_and_clusters(run_dir, facts, clusters)
    return ok, message


def supersede_fact(run_dir: Path, old_fact_id: str, new_fact_id: str) -> tuple[bool, str]:
    facts, clusters = load_facts_and_clusters(run_dir)
    ok, message = apply_supersede_rows(facts, clusters, old_fact_id, new_fact_id)
    if ok:
        save_facts_and_clusters(run_dir, facts, clusters)
    return ok, message


def pending_facts(facts: list[dict[str, Any]], *, memory_ids: set[str] | None = None) -> list[dict[str, Any]]:
    rows = [row for row in facts if row.get("status") in {"candidate", "contested"}]
    if memory_ids is not None:
        rows = [row for row in rows if row["memory_id"] in memory_ids]
    return rows
