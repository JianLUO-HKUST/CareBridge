"""Create one timestamped deterministic comparison snapshot."""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.pipeline import run_rule_comparison  # noqa: E402
from carememory.excel_export import export_workbooks  # noqa: E402
from carememory.run_store import create_run_dir, finish_manifest, mark_stage, start_manifest  # noqa: E402

if __name__ == "__main__":
    run_dir = create_run_dir(PROJECT_ROOT / "data" / "derived")
    manifest = start_manifest(run_dir, pipeline="rule-comparison", source_data="data/generated")
    try:
        paths = run_rule_comparison(PROJECT_ROOT / "data" / "generated", run_dir)
        mark_stage(run_dir, manifest, "rule_comparison", status="success", artifacts=len(paths))
        finish_manifest(run_dir, manifest)
    except Exception as error:
        finish_manifest(run_dir, manifest, status="failed", error=str(error))
        raise
    export_workbooks(PROJECT_ROOT, "run", run_dir)
    for label, path in paths.items():
        print(f"{label}: {path}")
