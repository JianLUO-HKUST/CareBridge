"""Best-effort bridge from pipeline scripts to the artifact-tool Excel builder."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess


def export_workbooks(project_root: Path, mode: str, directory: Path) -> bool:
    """Export workbooks when a Node runtime is available; JSON remains durable if not."""
    node = os.environ.get("CAREMEMORY_NODE") or shutil.which("node")
    if not node:
        print("Excel pending: set CAREMEMORY_NODE, then run scripts/export_excel.py.")
        return False
    subprocess.run([node, str(project_root / "scripts" / "build_workbooks.mjs"), mode, str(directory)], check=True)
    return True
