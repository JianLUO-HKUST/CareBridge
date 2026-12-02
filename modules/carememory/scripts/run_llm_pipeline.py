"""Run a checkpointable, LLM-first CareMemory snapshot."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig  # noqa: E402
from carememory.evaluation import evaluate_run  # noqa: E402
from carememory.excel_export import export_workbooks  # noqa: E402
from carememory.llm_pipeline import LLMPipeline  # noqa: E402
from carememory.pipeline import run_rule_comparison  # noqa: E402
from carememory.run_store import create_run_dir, finish_manifest, mark_stage, resolve_run_dir, start_manifest  # noqa: E402
from carememory.store import MemoryStore, default_db_path  # noqa: E402


parser = argparse.ArgumentParser(description="Run LLM candidate memories into a timestamped CareMemory snapshot")
parser.add_argument("stage", choices=["events", "facts", "reflect", "review", "all"], nargs="?", default="all")
parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "deepseek.local.toml"))
parser.add_argument("--run-id", help="Existing snapshot to continue")
parser.add_argument("--resume", action="store_true", help="Keep completed candidate rows in an existing snapshot")
parser.add_argument("--skip-rule", action="store_true", help="Do not refresh the deterministic comparison artifacts")
parser.add_argument("--db", default=str(default_db_path()), help="Live SQLite path; LLM memories are upserted here")
parser.add_argument("--no-sqlite", action="store_true", help="Do not write the live SQLite store (JSONL snapshot only)")
args = parser.parse_args()

derived = PROJECT_ROOT / "data" / "derived"
run_dir = resolve_run_dir(derived, args.run_id) if args.run_id else create_run_dir(derived)
manifest_path = run_dir / "run_manifest.json"
manifest = start_manifest(run_dir, pipeline="llm-memory", source_data="data/generated") if not manifest_path.exists() else json.loads(manifest_path.read_text(encoding="utf-8"))
config = DeepSeekConfig.load(Path(args.config))
client = DeepSeekChatClient(config)
store = None
if not args.no_sqlite:
    store = MemoryStore.connect(args.db)
    data_dir = PROJECT_ROOT / "data" / "generated"
    profiles = json.loads((data_dir / "profiles.json").read_text(encoding="utf-8"))
    store.replace_residents(profiles)
    existing = {row["observation_id"] for row in store.load_intakes()}
    for line in (data_dir / "observations.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        observation = json.loads(line)
        if observation["observation_id"] not in existing:
            store.upsert_intake(observation)
    store.commit()
stage_map = {"events": {"events"}, "facts": {"facts"}, "reflect": {"reflect"}, "review": {"review"}, "all": {"events", "facts", "reflect", "review"}}
try:
    if not args.skip_rule and not (run_dir / "rule_events.jsonl").exists():
        rule_paths = run_rule_comparison(PROJECT_ROOT / "data" / "generated", run_dir)
        mark_stage(run_dir, manifest, "rule_comparison", status="success", artifacts=len(rule_paths))
    paths = LLMPipeline(client, review_model=config.review_model, store=store).run(
        data_dir=PROJECT_ROOT / "data" / "generated",
        run_dir=run_dir,
        manifest=manifest,
        stages=stage_map[args.stage],
        resume=args.resume,
    )
    if args.stage == "all":
        paths["evaluation"] = evaluate_run(PROJECT_ROOT / "data" / "generated", run_dir)
        mark_stage(run_dir, manifest, "evaluation", status="success")
    finish_manifest(run_dir, manifest)
    if store is not None:
        store.upsert_meta({**manifest, "status": "success"})
        store.commit()
except Exception as error:
    finish_manifest(run_dir, manifest, status="failed", error=str(error))
    if store is not None:
        store.upsert_meta({**manifest, "status": "failed", "error": str(error)})
        store.commit()
    raise
if store is not None:
    paths["sqlite"] = Path(args.db)
    store.close()
try:
    export_workbooks(PROJECT_ROOT, "run", run_dir)
except Exception as error:
    print(f"excel export skipped/failed: {error}")
print(f"run_id: {run_dir.name}")
for label, path in paths.items():
    print(f"{label}: {path}")
