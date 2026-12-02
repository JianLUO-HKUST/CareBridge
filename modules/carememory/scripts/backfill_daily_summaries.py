"""Backfill daily_states.summary_text from linked events (rule-based)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.pipeline import summarize_day_events  # noqa: E402
from carememory.store import MemoryStore, default_db_path  # noqa: E402


def backfill(db_path: Path, *, only_missing: bool = True) -> int:
    store = MemoryStore.connect(db_path)
    try:
        events_by_id = {row["memory_id"]: row for row in store.load_events()}
        states = store.load_daily_states()
        updated = 0
        for state in states:
            if only_missing and str(state.get("summary_text") or "").strip():
                continue
            day_events = [events_by_id[eid] for eid in (state.get("event_ids") or []) if eid in events_by_id]
            summary = summarize_day_events(day_events)
            state["summary_text"] = summary
            store.upsert_daily_state(state)
            updated += 1
        store.commit()
        return updated
    finally:
        store.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="回填 daily_states.summary_text")
    parser.add_argument("--db", type=Path, default=None, help="sqlite 路径，默认活库")
    parser.add_argument("--all", action="store_true", help="覆盖已有 summary_text")
    args = parser.parse_args()
    db_path = args.db or default_db_path()
    if not db_path.exists():
        print(f"数据库不存在：{db_path}")
        return 1
    n = backfill(db_path, only_missing=not args.all)
    print(f"已回填 {n} 条日总结 → {db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
