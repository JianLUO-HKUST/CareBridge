"""中文 CLI：人工确认 / 驳回 / 取代 Fact 候选。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.fact_review import (  # noqa: E402
    confirm_fact,
    load_facts_and_clusters,
    pending_facts,
    reject_fact,
    supersede_fact,
)
from carememory.run_store import resolve_run_dir  # noqa: E402
from carememory.store import MemoryStore, default_db_path  # noqa: E402


def _sync_live_store(run_dir: Path) -> None:
    """Keep live sqlite aligned with JSONL after CLI review."""
    facts, clusters = load_facts_and_clusters(run_dir)
    store = MemoryStore.connect(default_db_path())
    try:
        store.replace_facts_and_clusters(facts, clusters)
        store.commit()
    finally:
        store.close()


def cmd_list(run_dir: Path) -> int:
    facts, clusters = load_facts_and_clusters(run_dir)
    pending = pending_facts(facts)
    if not pending:
        print("没有待审的 Fact 候选。")
        return 0
    clusters_by_id = {row["cluster_id"]: row for row in clusters}
    print(f"待审 Fact 共 {len(pending)} 条（run={run_dir.name}）\n")
    for row in pending:
        cluster = clusters_by_id.get(row.get("cluster_id") or "")
        print(f"- id: {row['memory_id']}")
        print(f"  居民: {row['resident_id']}")
        print(f"  主题: {row.get('topic_key') or row.get('predicate')} = {row.get('value')}")
        print(f"  类型: {row.get('fact_type')} | 关系: {row.get('relation')} | 状态: {row.get('status')}")
        print(f"  证据数: {row.get('support_count')} | 置信度: {row.get('confidence')}")
        print(f"  生效: {row.get('valid_from')} → {row.get('valid_to')}")
        if row.get("supersedes"):
            print(f"  拟取代: {row['supersedes']}")
        if cluster:
            print(f"  证据簇: {cluster['cluster_id']}（{cluster.get('first_date')} ~ {cluster.get('last_date')}）")
        print(f"  事件证据: {', '.join(row.get('evidence_event_ids', []))}")
        print()
    return 0


def cmd_confirm(run_dir: Path, fact_id: str) -> int:
    ok, message = confirm_fact(run_dir, fact_id)
    print(message)
    if ok:
        _sync_live_store(run_dir)
        print("已同步活库画像数据。")
    return 0 if ok else 1


def cmd_reject(run_dir: Path, fact_id: str) -> int:
    ok, message = reject_fact(run_dir, fact_id)
    print(message)
    if ok:
        _sync_live_store(run_dir)
    return 0 if ok else 1


def cmd_supersede(run_dir: Path, old_fact_id: str, new_fact_id: str) -> int:
    ok, message = supersede_fact(run_dir, old_fact_id, new_fact_id)
    print(message)
    if ok:
        _sync_live_store(run_dir)
        print("已同步活库画像数据。")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="CareMemory Fact 人工审核（中文）")
    parser.add_argument("--run-id", help="快照 id；默认取最新成功 run")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="列出待审候选")
    p_confirm = sub.add_parser("confirm", help="确认一条候选")
    p_confirm.add_argument("fact_id")
    p_reject = sub.add_parser("reject", help="驳回一条候选")
    p_reject.add_argument("fact_id")
    p_super = sub.add_parser("supersede", help="用新结论取代旧结论并归档")
    p_super.add_argument("old_fact_id")
    p_super.add_argument("new_fact_id")

    args = parser.parse_args()
    run_dir = resolve_run_dir(PROJECT_ROOT / "data" / "derived", args.run_id)
    if args.command == "list":
        return cmd_list(run_dir)
    if args.command == "confirm":
        return cmd_confirm(run_dir, args.fact_id)
    if args.command == "reject":
        return cmd_reject(run_dir, args.fact_id)
    if args.command == "supersede":
        return cmd_supersede(run_dir, args.old_fact_id, args.new_fact_id)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
