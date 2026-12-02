"""Run-scoped artifact storage for reproducible CareMemory experiments."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


def write_json(path: Path, value: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def read_json(path: Path, default: Any = None) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def create_run_dir(derived_root: Path, now: datetime | None = None) -> Path:
    """Create an Asia/Shanghai timestamp snapshot, adding ``_02`` on collisions."""
    derived_root.mkdir(parents=True, exist_ok=True)
    timestamp = (now or datetime.now(ZoneInfo("Asia/Shanghai"))).astimezone(ZoneInfo("Asia/Shanghai"))
    base = timestamp.strftime("%m%d%H%M")
    candidate = derived_root / base
    suffix = 2
    while candidate.exists():
        candidate = derived_root / f"{base}_{suffix:02d}"
        suffix += 1
    candidate.mkdir()
    return candidate


def resolve_run_dir(derived_root: Path, run_id: str | None = None) -> Path:
    """Return the requested run, otherwise the newest successful snapshot."""
    if run_id:
        candidate = derived_root / run_id
        if not candidate.is_dir():
            raise FileNotFoundError(f"Run not found: {candidate}")
        return candidate
    candidates = sorted(path for path in derived_root.iterdir() if path.is_dir()) if derived_root.exists() else []
    successful = [path for path in candidates if (read_json(path / "run_manifest.json", {}) or {}).get("status") == "success"]
    if successful:
        return successful[-1]
    if candidates:
        return candidates[-1]
    raise FileNotFoundError(f"No derived runs found in {derived_root}")


def export_jsonl(run_dir: Path, rows_by_name: dict[str, list[dict[str, Any]] | dict[str, Any]]) -> dict[str, Path]:
    """Optional JSONL/JSON dump from assembled memory dicts."""
    paths: dict[str, Path] = {}
    for name, payload in rows_by_name.items():
        path = run_dir / name
        if name.endswith(".json"):
            paths[name] = write_json(path, payload)
        else:
            paths[name] = write_jsonl(path, list(payload) if isinstance(payload, list) else [])
    return paths


def start_manifest(run_dir: Path, *, pipeline: str, source_data: str) -> dict[str, Any]:
    manifest = {
        "run_id": run_dir.name,
        "pipeline": pipeline,
        "source_data": source_data,
        "started_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "status": "running",
        "stages": {},
    }
    write_json(run_dir / "run_manifest.json", manifest)
    return manifest


def mark_stage(run_dir: Path, manifest: dict[str, Any], stage: str, *, status: str, **details: Any) -> None:
    manifest["stages"][stage] = {"status": status, **details, "updated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()}
    write_json(run_dir / "run_manifest.json", manifest)


def finish_manifest(run_dir: Path, manifest: dict[str, Any], *, status: str = "success", error: str | None = None) -> None:
    manifest["status"] = status
    manifest["finished_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    if error:
        manifest["error"] = error
    write_json(run_dir / "run_manifest.json", manifest)
