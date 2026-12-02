"""User-friendly Chinese CLI for one-observation interactive CareMemory demos."""

from __future__ import annotations

import json
import shutil
import sqlite3
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, TextIO
from zoneinfo import ZoneInfo

from carememory.fact_cluster import facts_valid_as_of
from carememory.fact_review import confirm_fact, load_facts_and_clusters, pending_facts, reject_fact, supersede_fact
from carememory.ids import new_id, stable_id
from carememory.llm_pipeline import LLMPipeline
from carememory.mention_resolver import resolve_mentions_local
from carememory.run_store import read_json, read_jsonl, start_manifest, write_json, write_jsonl
from carememory.store import MemoryStore, age_years, copy_database, public_name

FORK_ARTIFACTS = (
    "llm_events.jsonl",
    "llm_facts.jsonl",
    "llm_fact_clusters.jsonl",
    "llm_trends.jsonl",
    "llm_trend_clusters.jsonl",
    "llm_follow_ups.json",
    "daily_states.jsonl",
    "llm_unresolved_mentions.jsonl",
    "run_manifest.json",
)

STATUS_ZH = {
    "candidate": "候选",
    "confirmed": "已确认",
    "contested": "争议",
    "rejected": "已驳回",
    "superseded": "已取代",
}


# ---------------------------------------------------------------------------
# CLI helpers
# ---------------------------------------------------------------------------

def print_banner(title: str, *, out: TextIO | None = None) -> None:
    stream = out or __import__("sys").stdout
    line = "-" * 56
    print(line, file=stream)
    print(title, file=stream)
    print(line, file=stream)


def print_step(index: int, total: int, message: str, *, out: TextIO | None = None) -> None:
    print(f"〔{index}/{total}〕{message}", file=out or __import__("sys").stdout)


def ask_choice(
    prompt: str,
    options: dict[str, str],
    *,
    allow_quit: bool = True,
    stdin: TextIO | None = None,
    out: TextIO | None = None,
) -> str | None:
    """Return selected key, or None if user quits."""
    stream_in = stdin or __import__("sys").stdin
    stream_out = out or __import__("sys").stdout
    while True:
        print(prompt, file=stream_out)
        for key, label in options.items():
            print(f"  [{key}] {label}", file=stream_out)
        if allow_quit:
            print("  [q] 退出", file=stream_out)
        raw = stream_in.readline()
        if not raw:
            return None
        choice = raw.strip().lower()
        if allow_quit and choice in {"q", "quit", "exit"}:
            return None
        if choice in options:
            return choice
        print("输入无效，请选择列表中的编号。", file=stream_out)


def ask_yes_no(prompt: str, *, default: bool = True, auto_yes: bool = False, stdin: TextIO | None = None, out: TextIO | None = None) -> bool:
    if auto_yes:
        return True
    stream_in = stdin or __import__("sys").stdin
    stream_out = out or __import__("sys").stdout
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        print(f"{prompt} {suffix} ", end="", file=stream_out, flush=True)
        raw = stream_in.readline()
        if not raw:
            return default
        text = raw.strip().lower()
        if not text:
            return default
        if text in {"y", "yes", "是"}:
            return True
        if text in {"n", "no", "否"}:
            return False
        print("请输入 y 或 n。", file=stream_out)


def ask_multiline(*, stdin: TextIO | None = None, out: TextIO | None = None) -> str | None:
    stream_in = stdin or __import__("sys").stdin
    stream_out = out or __import__("sys").stdout
    print("请输入观察笔记（可多行）。单独一行输入 END 结束；输入 demo 使用示例笔记。", file=stream_out)
    lines: list[str] = []
    blank_streak = 0
    while True:
        raw = stream_in.readline()
        if not raw:
            break
        text = raw.rstrip("\n")
        if text.strip().upper() == "END":
            break
        if text.strip().lower() == "demo" and not lines:
            return "demo"
        if not text.strip():
            blank_streak += 1
            if blank_streak >= 2 and lines:
                break
            lines.append("")
            continue
        blank_streak = 0
        lines.append(text)
    note = "\n".join(lines).strip()
    return note or None


def ask_date(prompt: str, default: str, *, stdin: TextIO | None = None, out: TextIO | None = None) -> str | None:
    stream_in = stdin or __import__("sys").stdin
    stream_out = out or __import__("sys").stdout
    while True:
        print(f"{prompt}（默认 {default}，回车采用）: ", end="", file=stream_out, flush=True)
        raw = stream_in.readline()
        if not raw:
            return None
        text = raw.strip() or default
        try:
            date.fromisoformat(text)
            return text
        except ValueError:
            print("日期格式不正确，请使用例如 2026-08-31。", file=stream_out)


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def create_interactive_run_dir(derived_root: Path, now: datetime | None = None) -> Path:
    derived_root.mkdir(parents=True, exist_ok=True)
    timestamp = (now or datetime.now(ZoneInfo("Asia/Shanghai"))).astimezone(ZoneInfo("Asia/Shanghai"))
    base = f"interactive_{timestamp.strftime('%m%d%H%M')}"
    candidate = derived_root / base
    suffix = 2
    while candidate.exists():
        candidate = derived_root / f"{base}_{suffix:02d}"
        suffix += 1
    candidate.mkdir()
    return candidate


def fork_run(base_dir: Path | None, derived_root: Path) -> Path:
    run_dir = create_interactive_run_dir(derived_root)
    source_name = base_dir.name if base_dir is not None else "live-sqlite"
    for name in FORK_ARTIFACTS:
        src = (base_dir / name) if base_dir is not None else None
        dst = run_dir / name
        if src is not None and src.exists():
            shutil.copy2(src, dst)
        elif name.endswith(".jsonl"):
            write_jsonl(dst, [])
        elif name == "llm_follow_ups.json":
            write_json(dst, [])
        elif name == "run_manifest.json":
            start_manifest(run_dir, pipeline="interactive-demo", source_data=f"fork:{source_name}")
    manifest = read_json(run_dir / "run_manifest.json", {}) or {}
    manifest["pipeline"] = "interactive-demo"
    manifest["forked_from"] = source_name
    manifest["status"] = "running"
    write_json(run_dir / "run_manifest.json", manifest)
    write_jsonl(run_dir / "interactive_observations.jsonl", [])
    return run_dir


def build_intake(note: str, as_of: str, *, observation_id: str | None = None) -> dict[str, Any]:
    return {
        "observation_id": observation_id or new_id(),
        "observed_at": f"{as_of}T16:30:00+08:00",
        "caregiver_id": stable_id("caregiver", "interactive"),
        "note": note.strip(),
        "source_kind": "shift_note",
        "interactive": True,
    }


def build_observation(resident: dict[str, Any] | None, note: str, as_of: str) -> dict[str, Any]:
    """Build an intake. resident is optional; identity is resolved from the note."""
    intake = build_intake(note, as_of)
    if resident:
        name = resident.get("form_of_address") or resident.get("display_name") or ""
        if name and name not in intake["note"]:
            intake["note"] = f"{name}：{intake['note']}"
    return intake


def sample_note_for(resident: dict[str, Any] | None = None) -> str:
    if resident is None:
        return "王奶奶今天精神尚可，上午参加了手工活动，进食情况正常；陈奶奶下午听戏并与熟悉住户聊天。"
    name = resident.get("form_of_address") or resident.get("display_name") or resident["resident_id"]
    prefs = "、".join(resident.get("preferences", [])[:2]) or "日常活动"
    return (
        f"{name}今天精神尚可，上午参与了与「{prefs}」相关的安排，"
        f"进食情况正常，下午与护工有简短交流，未报告明显不适。"
    )


def default_as_of(
    run_dir: Path,
    resident_id: str | None,
    generated_observations: list[dict[str, Any]],
    *,
    store: MemoryStore | None = None,
) -> str:
    dates: list[str] = []
    if store is not None:
        for row in store.load_events():
            if resident_id is None or row.get("resident_id") == resident_id:
                dates.append(str(row.get("occurred_at", ""))[:10])
        for row in store.load_intakes():
            dates.append(str(row.get("observed_at", ""))[:10])
    else:
        for row in read_jsonl(run_dir / "llm_events.jsonl"):
            if resident_id is None or row.get("resident_id") == resident_id:
                dates.append(str(row.get("occurred_at", ""))[:10])
        for row in read_jsonl(run_dir / "interactive_observations.jsonl"):
            dates.append(str(row.get("observed_at", ""))[:10])
    for row in generated_observations:
        dates.append(str(row.get("observed_at", ""))[:10])
    valid = [item for item in dates if item]
    if not valid:
        return date.today().isoformat()
    latest = max(valid)
    return (date.fromisoformat(latest) + timedelta(days=1)).isoformat()


def capture_memory_slice(run_dir: Path, resident_id: str, *, store: MemoryStore | None = None) -> dict[str, Any]:
    if store is not None:
        memory = store.load_memory()
        facts = [row for row in memory["facts"] if row.get("resident_id") == resident_id]
        events = [row for row in memory["events"] if row.get("resident_id") == resident_id]
        trends = [row for row in memory["trends"] if row.get("resident_id") == resident_id]
        tasks = [row for row in memory["follow_ups"] if row.get("resident_id") == resident_id]
    else:
        facts = [row for row in read_jsonl(run_dir / "llm_facts.jsonl") if row.get("resident_id") == resident_id]
        events = [row for row in read_jsonl(run_dir / "llm_events.jsonl") if row.get("resident_id") == resident_id]
        trends = [row for row in read_jsonl(run_dir / "llm_trends.jsonl") if row.get("resident_id") == resident_id]
        tasks_path = run_dir / "llm_follow_ups.json"
        tasks = json.loads(tasks_path.read_text(encoding="utf-8")) if tasks_path.exists() else []
        tasks = [row for row in tasks if row.get("resident_id") == resident_id]
    return {
        "events": {row["memory_id"]: deepcopy(row) for row in events},
        "facts": {row["memory_id"]: deepcopy(row) for row in facts},
        "trends": {row["memory_id"]: deepcopy(row) for row in trends},
        "tasks": {row.get("follow_up_id"): deepcopy(row) for row in tasks if row.get("follow_up_id")},
    }


def live_db_ready(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            row = conn.execute("SELECT COUNT(*) FROM residents").fetchone()
            return bool(row and row[0] > 0)
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def seed_store_from_jsonl(
    store: MemoryStore,
    run_dir: Path,
    profiles: list[dict[str, Any]],
    intakes: list[dict[str, Any]] | None = None,
) -> None:
    if profiles:
        store.replace_residents(profiles)
    if intakes:
        prepared = []
        for row in intakes:
            item = dict(row)
            item.setdefault("synthetic", True)
            prepared.append(item)
        store.replace_intakes(prepared)
    known_residents = {row["resident_id"] for row in store.load_residents()}
    for event in read_jsonl(run_dir / "llm_events.jsonl"):
        if event.get("resident_id") not in known_residents:
            continue
        store.upsert_event(event)
    states = read_jsonl(run_dir / "daily_states.jsonl")
    if states:
        store.replace_daily_states(states)
    facts = read_jsonl(run_dir / "llm_facts.jsonl")
    clusters = read_jsonl(run_dir / "llm_fact_clusters.jsonl")
    if facts or clusters:
        store.replace_facts_and_clusters(facts, clusters)
    trends = read_jsonl(run_dir / "llm_trends.jsonl")
    trend_clusters = read_jsonl(run_dir / "llm_trend_clusters.jsonl")
    if trends or trend_clusters:
        store.replace_trends_and_clusters(trends, trend_clusters)
    tasks = read_json(run_dir / "llm_follow_ups.json", []) or []
    if tasks:
        store.replace_follow_ups(tasks)
    store.commit()


def open_interactive_sandbox(
    *,
    project_root: Path,
    derived_root: Path,
    run_id: str | None = None,
    file_profiles: list[dict[str, Any]],
    generated_observations: list[dict[str, Any]],
) -> tuple[Path | None, Path, MemoryStore, str]:
    """Fork a demo sandbox. Prefer the live sqlite; fall back to JSONL snapshots."""
    live_path = Path(project_root) / "data" / "carememory.sqlite"
    source = "sqlite" if live_db_ready(live_path) else "jsonl"
    if run_id:
        base_dir: Path | None = _resolve_base_run(derived_root, run_id)
    elif source == "sqlite":
        try:
            base_dir = _resolve_base_run(derived_root, None)
        except FileNotFoundError:
            base_dir = None
    else:
        base_dir = _resolve_base_run(derived_root, None)

    run_dir = fork_run(base_dir, derived_root)
    sandbox = run_dir / "carememory.sqlite"
    if live_db_ready(live_path):
        copy_database(live_path, sandbox)
        store = MemoryStore.connect(sandbox)
        store.export_jsonl(run_dir)
        return base_dir, run_dir, store, "sqlite"

    store = MemoryStore.connect(sandbox)
    seed_store_from_jsonl(store, run_dir, file_profiles, generated_observations)
    return base_dir, run_dir, store, "jsonl"


def format_diff_report(before: dict[str, Any], after: dict[str, Any]) -> str:
    lines: list[str] = []
    new_event_ids = sorted(set(after["events"]) - set(before["events"]))
    lines.append("【新增事件】")
    if not new_event_ids:
        lines.append("  本轮无新增事件。")
    else:
        for eid in new_event_ids:
            event = after["events"][eid]
            lines.append(
                f"  - {event.get('predicate')} = {event.get('value')} "
                f"（{event.get('category')}，关注度 {event.get('importance')}，置信度 {event.get('confidence')}）"
            )
            excerpt = str(event.get("source_excerpt") or "")
            if excerpt:
                lines.append(f"    摘录：{excerpt[:80]}")

    lines.append("【事实变化】")
    fact_changes = False
    new_fact_ids = sorted(set(after["facts"]) - set(before["facts"]))
    for fid in new_fact_ids:
        fact = after["facts"][fid]
        fact_changes = True
        status = STATUS_ZH.get(str(fact.get("status")), str(fact.get("status")))
        lines.append(
            f"  - 新增：{fact.get('predicate')} = {fact.get('value')} "
            f"（{status}，关系 {fact.get('relation')}，置信度 {fact.get('confidence')}）"
        )
        if fact.get("supersedes"):
            lines.append(f"    拟取代旧结论：{fact['supersedes']}")
    for fid in sorted(set(before["facts"]) & set(after["facts"])):
        old, new = before["facts"][fid], after["facts"][fid]
        changed_fields = []
        for key in ("status", "support_count", "confidence", "relation", "value"):
            if old.get(key) != new.get(key):
                changed_fields.append(f"{key}: {old.get(key)} → {new.get(key)}")
        if changed_fields:
            fact_changes = True
            status = STATUS_ZH.get(str(new.get("status")), str(new.get("status")))
            lines.append(f"  - 更新：{new.get('predicate')} = {new.get('value')}（{status}）")
            for item in changed_fields:
                lines.append(f"    {item}")
    if not fact_changes:
        lines.append("  本轮无变化（常见：证据尚未够格，或仅同向加强未达展示阈值）。")

    lines.append("【趋势变化】")
    new_trend_ids = sorted(set(after["trends"]) - set(before["trends"]))
    changed_trends = False
    for tid in new_trend_ids:
        trend = after["trends"][tid]
        changed_trends = True
        lines.append(
            f"  - 新增：{trend.get('dimension')} / {trend.get('direction')} "
            f"（置信度 {trend.get('confidence')}）"
        )
        content = str(trend.get("content") or "")
        if content:
            lines.append(f"    {content[:120]}")
    for tid in sorted(set(before["trends"]) & set(after["trends"])):
        old, new = before["trends"][tid], after["trends"][tid]
        if old.get("content") != new.get("content") or old.get("direction") != new.get("direction"):
            changed_trends = True
            lines.append(f"  - 更新：{new.get('dimension')} / {new.get('direction')}")
            lines.append(f"    {str(new.get('content') or '')[:120]}")
    # Also surface trends that replaced same-day entries (ids differ but detected_on same)
    before_by_day = {(row.get("detected_on"), row.get("dimension")): row for row in before["trends"].values()}
    for trend in after["trends"].values():
        key = (trend.get("detected_on"), trend.get("dimension"))
        prior = before_by_day.get(key)
        if prior and prior["memory_id"] not in after["trends"] and trend["memory_id"] not in before["trends"]:
            changed_trends = True
            lines.append(f"  - 当日重写：{trend.get('dimension')} / {trend.get('direction')}")
            lines.append(f"    {str(trend.get('content') or '')[:120]}")
    if not changed_trends:
        lines.append("  本轮无趋势变化。")

    lines.append("【跟进任务】")
    new_task_ids = sorted(set(after["tasks"]) - set(before["tasks"]))
    if not new_task_ids:
        lines.append("  本轮无新增跟进任务。")
    else:
        for tid in new_task_ids:
            task = after["tasks"][tid]
            lines.append(
                f"  - {task.get('title')}（优先级 {task.get('priority')}，"
                f"复核 {task.get('review_status')}）"
            )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Session UI pieces
# ---------------------------------------------------------------------------

def show_resident_picker(profiles: list[dict[str, Any]], *, out: TextIO | None = None) -> None:
    stream = out or __import__("sys").stdout
    print_banner("居民简画像", out=stream)
    for index, resident in enumerate(profiles, start=1):
        prefs = "/".join(resident.get("preferences", [])[:3]) or "（无）"
        print(
            f"[{index}] {public_name(resident)}（{resident.get('form_of_address') or resident.get('display_name') or ''}） · {age_years(resident.get('birth_date')) or resident.get('age') or '?'}岁 · 偏好：{prefs}",
            file=stream,
        )
        usual = resident.get("usual") or {}
        if usual:
            print(f"     常态：{usual.get('activity') or resident.get('mobility', '')}", file=stream)
        else:
            print(f"     行动：{resident.get('mobility', '')}", file=stream)
        plans = "、".join(item.get("name", "") for item in resident.get("care_plan", [])[:3])
        if plans:
            print(f"     护理计划：{plans}", file=stream)
        print(file=stream)


def show_resident_memory_brief(run_dir: Path, resident: dict[str, Any], *, as_of: str, out: TextIO | None = None) -> None:
    stream = out or __import__("sys").stdout
    name = public_name(resident) or resident["resident_id"]
    print_banner(f"{name} · 记忆摘要（只读）", out=stream)
    facts = facts_valid_as_of(
        read_jsonl(run_dir / "llm_facts.jsonl"),
        resident_id=resident["resident_id"],
        as_of=as_of,
        statuses={"confirmed"},
    )
    print("已确认事实（最多 3 条）：", file=stream)
    if not facts:
        print("  （暂无）", file=stream)
    for row in facts[:3]:
        print(f"  - {row.get('predicate')} = {row.get('value')}", file=stream)
    trends = [
        row
        for row in read_jsonl(run_dir / "llm_trends.jsonl")
        if row.get("resident_id") == resident["resident_id"] and row.get("detected_on", "") <= as_of
    ]
    trends = sorted(trends, key=lambda row: row.get("detected_on", ""), reverse=True)[:2]
    print("近期趋势（最多 2 条）：", file=stream)
    if not trends:
        print("  （暂无）", file=stream)
    for row in trends:
        print(f"  - [{row.get('detected_on')}] {row.get('dimension')}/{row.get('direction')}: {str(row.get('content') or '')[:80]}", file=stream)
    print(
        "\n提示：单条笔记常见结果是新增事件；长期事实需多日证据（不同日期≥2、跨度≥3天），"
        "本轮未必产生新 Fact。",
        file=stream,
    )
    print(file=stream)


def guided_fact_review(
    run_dir: Path,
    pending_ids: set[str],
    *,
    stdin: TextIO | None = None,
    out: TextIO | None = None,
) -> None:
    stream_out = out or __import__("sys").stdout
    facts, clusters = load_facts_and_clusters(run_dir)
    pending = pending_facts(facts, memory_ids=pending_ids)
    if not pending:
        print("没有需要本轮审核的 Fact。", file=stream_out)
        return
    clusters_by_id = {row["cluster_id"]: row for row in clusters}
    print_banner(f"人工审核 · 待处理 {len(pending)} 条", out=stream_out)
    for fact in pending:
        facts, clusters = load_facts_and_clusters(run_dir)
        current = next((row for row in facts if row["memory_id"] == fact["memory_id"]), None)
        if not current or current.get("status") not in {"candidate", "contested"}:
            continue
        cluster = clusters_by_id.get(current.get("cluster_id") or "")
        print(f"主题：{current.get('predicate')} = {current.get('value')}", file=stream_out)
        print(
            f"状态：{STATUS_ZH.get(str(current.get('status')), current.get('status'))} | "
            f"关系：{current.get('relation')} | 置信度：{current.get('confidence')}",
            file=stream_out,
        )
        if cluster:
            print(f"证据跨度：{cluster.get('first_date')} ~ {cluster.get('last_date')}（{cluster.get('support_count')} 条）", file=stream_out)
        if current.get("supersedes"):
            old = next((row for row in facts if row["memory_id"] == current["supersedes"]), None)
            if old:
                print(f"拟取代旧结论：{old.get('predicate')} = {old.get('value')}", file=stream_out)
        options = {
            "1": "确认写入画像",
            "2": "驳回",
            "4": "跳过稍后处理",
            "0": "结束审核",
        }
        if current.get("supersedes"):
            options = {
                "1": "确认写入画像（不自动取代旧结论）",
                "2": "驳回",
                "3": "用这条取代旧结论",
                "4": "跳过稍后处理",
                "0": "结束审核",
            }
        choice = ask_choice("请选择操作：", options, allow_quit=False, stdin=stdin, out=stream_out)
        if choice is None or choice == "0":
            print("已结束审核。", file=stream_out)
            return
        if choice == "4":
            print("已跳过。", file=stream_out)
            continue
        if choice == "1":
            ok, message = confirm_fact(run_dir, current["memory_id"])
            print(message, file=stream_out)
        elif choice == "2":
            ok, message = reject_fact(run_dir, current["memory_id"])
            print(message, file=stream_out)
        elif choice == "3" and current.get("supersedes"):
            ok, message = supersede_fact(run_dir, current["supersedes"], current["memory_id"])
            print(message, file=stream_out)
        print(file=stream_out)


def _resolve_base_run(derived_root: Path, run_id: str | None) -> Path:
    """Prefer a snapshot that already has llm_events.jsonl (interactive needs it)."""
    if run_id:
        candidate = derived_root / run_id
        if not candidate.is_dir():
            raise FileNotFoundError(
                f"未找到快照：{run_id}\n请先运行：python scripts/run_llm_pipeline.py events"
            )
        if not (candidate / "llm_events.jsonl").exists():
            raise FileNotFoundError(
                f"基座快照 {run_id} 缺少 llm_events.jsonl。\n"
                "请先运行：python scripts/run_llm_pipeline.py events\n"
                "或指定已有事件的快照，例如：python scripts/demo_interactive.py --run-id 08022254"
            )
        return candidate

    if not derived_root.exists():
        raise FileNotFoundError(
            f"未找到 derived 目录：{derived_root}\n请先运行：python scripts/run_llm_pipeline.py all"
        )

    candidates = sorted(path for path in derived_root.iterdir() if path.is_dir())
    with_events = [path for path in candidates if (path / "llm_events.jsonl").exists()]
    if not with_events:
        raise FileNotFoundError(
            "没有包含 llm_events.jsonl 的快照（规则对照快照不能直接用于交互演示）。\n"
            "请先运行：python scripts/run_llm_pipeline.py events\n"
            "若已有中断的 LLM 跑次，可续跑：python scripts/run_llm_pipeline.py all --run-id <id> --resume"
        )

    # Prefer successful manifests, then newest with events.
    successful = [
        path
        for path in with_events
        if (read_json(path / "run_manifest.json", {}) or {}).get("status") == "success"
    ]
    return successful[-1] if successful else with_events[-1]


def _merge_observations(generated: list[dict[str, Any]], run_dir: Path) -> list[dict[str, Any]]:
    interactive = read_jsonl(run_dir / "interactive_observations.jsonl")
    by_id = {row["observation_id"]: row for row in generated}
    for row in interactive:
        by_id[row["observation_id"]] = row
    return sorted(by_id.values(), key=lambda row: row["observed_at"])


def run_one_turn(
    *,
    pipeline: LLMPipeline,
    profiles: list[dict[str, Any]],
    generated_observations: list[dict[str, Any]],
    run_dir: Path,
    resident: dict[str, Any] | None,
    note: str,
    as_of: str,
    out: TextIO | None = None,
) -> set[str]:
    """Run event→fact→reflect for one intake. Returns new pending fact ids."""
    stream = out or __import__("sys").stdout
    observation = build_observation(resident, note, as_of)
    existing_ids = {row["observation_id"] for row in _merge_observations(generated_observations, run_dir)}
    if observation["observation_id"] in existing_ids:
        observation["observation_id"] = new_id()

    mentions, unresolved = resolve_mentions_local(observation, profiles)
    if unresolved and not mentions:
        print("  未能从笔记中指认名册中的长者，本轮不写入个人记忆。", file=stream)
        print(f"  原因：{unresolved[0].get('reason')}", file=stream)
        interactive_path = run_dir / "interactive_observations.jsonl"
        write_jsonl(interactive_path, read_jsonl(interactive_path) + [observation])
        unresolved_path = run_dir / "llm_unresolved_mentions.jsonl"
        write_jsonl(unresolved_path, read_jsonl(unresolved_path) + unresolved)
        return set()

    names = "、".join(item.get("display_name") or item["resident_id"] for item in mentions)
    print(f"  指认：{names}", file=stream)

    before_by_id = {item["resident_id"]: capture_memory_slice(run_dir, item["resident_id"]) for item in mentions}
    interactive_path = run_dir / "interactive_observations.jsonl"
    write_jsonl(interactive_path, read_jsonl(interactive_path) + [observation])
    observations = _merge_observations(generated_observations, run_dir)

    print_step(1, 4, "抽取事件…", out=stream)
    new_events = pipeline.extract_observation_events(observation, run_dir, profiles=profiles)
    print(f"  完成：新增 {len(new_events)} 条事件。", file=stream)

    print_step(2, 4, "更新长期事实…", out=stream)
    pipeline.process_new_events(profiles=profiles, observations=observations, run_dir=run_dir)
    print("  完成。", file=stream)

    print_step(3, 4, "更新日记忆、趋势与跟进…", out=stream)
    pipeline.reflect_for_day(
        resident=None,
        as_of=as_of,
        profiles=profiles,
        observations=observations,
        run_dir=run_dir,
        overwrite=True,
        resident_ids=[item["resident_id"] for item in mentions],
    )
    print("  完成。", file=stream)

    print_step(4, 4, "整理变更…", out=stream)
    print(file=stream)
    pending: set[str] = set()
    for mention in mentions:
        after = capture_memory_slice(run_dir, mention["resident_id"])
        before = before_by_id[mention["resident_id"]]
        print_banner(f"本轮变更 · {mention.get('display_name') or mention['resident_id']}", out=stream)
        print(format_diff_report(before, after), file=stream)
        print(file=stream)
        for fid, fact in after["facts"].items():
            if fact.get("status") in {"candidate", "contested"} and fid not in before["facts"]:
                pending.add(fid)
            elif fid in before["facts"] and before["facts"][fid].get("status") != fact.get("status") and fact.get("status") in {"candidate", "contested"}:
                pending.add(fid)
    return pending


def run_session(
    *,
    project_root: Path,
    pipeline: LLMPipeline,
    config_ok: bool = True,
    run_id: str | None = None,
    as_of_arg: str | None = None,
    auto_yes: bool = False,
    stdin: TextIO | None = None,
    out: TextIO | None = None,
) -> int:
    stream = out or __import__("sys").stdout
    data_dir = project_root / "data" / "generated"
    derived_root = project_root / "data" / "derived"
    profiles_path = data_dir / "profiles.json"
    file_profiles = json.loads(profiles_path.read_text(encoding="utf-8")) if profiles_path.exists() else []
    generated_observations = read_jsonl(data_dir / "observations.jsonl") if (data_dir / "observations.jsonl").exists() else []
    if not config_ok:
        print("DeepSeek 配置不可用。请配置 config/deepseek.local.toml 或 DEEPSEEK_API_KEY。", file=stream)
        return 1

    try:
        base_dir, run_dir, store, _source = open_interactive_sandbox(
            project_root=project_root,
            derived_root=derived_root,
            run_id=run_id,
            file_profiles=file_profiles,
            generated_observations=generated_observations,
        )
    except FileNotFoundError as error:
        print(str(error), file=stream)
        return 1
    if store.count("residents") == 0:
        print("未找到活库居民或 profiles.json。请先运行：python scripts/generate_demo_data.py", file=stream)
        return 1
    profiles = store.load_residents()
    pipeline.store = store
    sandbox = run_dir / "carememory.sqlite"

    print_banner("CareMemory 交互演示", out=stream)
    print("将复制基座快照后写入演示副本。请直接粘贴护工笔记，不必先点选长者。", file=stream)
    print(f"基座 run_id ：{base_dir.name if base_dir else 'live-sqlite'}", file=stream)
    print(f"演示 run_id ：{run_dir.name}", file=stream)
    print(f"副本路径    ：{run_dir}", file=stream)
    print(file=stream)
    show_resident_picker(profiles, out=stream)

    while True:
        default_day = as_of_arg or default_as_of(run_dir, None, generated_observations, store=store)
        note = ask_multiline(stdin=stdin, out=stream)
        if note is None:
            print("未录入笔记。", file=stream)
        else:
            if note == "demo":
                note = sample_note_for(None)
                print(f"已填入示例笔记：\n{note}\n", file=stream)
            print("----- 将提交的笔记 -----", file=stream)
            print(note, file=stream)
            print("------------------------", file=stream)
            if ask_yes_no("确认提交？", default=True, auto_yes=auto_yes, stdin=stdin, out=stream):
                as_of = ask_date("观察日期", default_day, stdin=stdin, out=stream)
                if as_of is None:
                    break
                try:
                    pending_ids = run_one_turn(
                        pipeline=pipeline,
                        profiles=profiles,
                        generated_observations=generated_observations,
                        run_dir=run_dir,
                        resident=None,
                        note=note,
                        as_of=as_of,
                        out=stream,
                    )
                except Exception as error:
                    print(f"本轮失败：{error}", file=stream)
                    pending_ids = set()
                if pending_ids and ask_yes_no("检测到待审 Fact，是否现在审核？", default=True, auto_yes=auto_yes, stdin=stdin, out=stream):
                    guided_fact_review(run_dir, pending_ids, stdin=stdin, out=stream)
                    facts, clusters = load_facts_and_clusters(run_dir)
                    store.replace_facts_and_clusters(facts, clusters)
                    store.commit()

        next_choice = ask_choice(
            "下一步：",
            {"1": "继续录入笔记", "2": "查看某位长者记忆摘要", "3": "结束并显示 run_id 路径"},
            allow_quit=False,
            stdin=stdin,
            out=stream,
        )
        if next_choice == "1":
            as_of_arg = None
            continue
        if next_choice == "2":
            options = {
                str(i): public_name(profiles[i - 1]) or profiles[i - 1]["resident_id"]
                for i in range(1, len(profiles) + 1)
            }
            choice = ask_choice("请选择居民：", options, stdin=stdin, out=stream)
            if choice is not None:
                person = profiles[int(choice) - 1]
                day = as_of_arg or default_as_of(run_dir, person["resident_id"], generated_observations)
                show_resident_memory_brief(run_dir, person, as_of=day, out=stream)
            continue
        break

    manifest = read_json(run_dir / "run_manifest.json", {}) or {}
    manifest["status"] = "success"
    manifest["finished_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    write_json(run_dir / "run_manifest.json", manifest)
    print_banner("演示结束", out=stream)
    print(f"演示快照已保存：{run_dir}", file=stream)
    print(f"run_id：{run_dir.name}", file=stream)
    print(f"SQLite 副本：{sandbox}", file=stream)
    store.close()
    return 0
