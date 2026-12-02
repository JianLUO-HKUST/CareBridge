"""Run one question through the unified CareCoordinator."""

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.agent import AgentStartRequest, CareCoordinatorRuntime  # noqa: E402
from carememory.store import MemoryStore, default_db_path  # noqa: E402


parser = argparse.ArgumentParser(description="CareMemory CareCoordinator query")
parser.add_argument("question")
parser.add_argument("--as-of", default="2026-08-30")
parser.add_argument("--resident-id")
parser.add_argument("--db", default=str(default_db_path()))
parser.add_argument("--json", action="store_true")
args = parser.parse_args()

store = MemoryStore.connect(Path(args.db))
runtime = CareCoordinatorRuntime(store, Path(args.db).with_name("agent_checkpoints.sqlite"))
try:
    run = runtime.start(
        AgentStartRequest(input=args.question, operation="answer", resident_id=args.resident_id, as_of=args.as_of)
    )
    if args.json:
        print(json.dumps(run, ensure_ascii=False, indent=2))
    else:
        print((((run.get("result") or {}).get("answer") or {}).get("answer_text") or ""))
finally:
    runtime.close()
    store.close()
