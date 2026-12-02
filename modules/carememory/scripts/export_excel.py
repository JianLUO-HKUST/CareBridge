"""Invoke the artifact-tool workbook builder after a generated or derived run."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess

PROJECT_ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description="Export CareMemory JSON artifacts to formatted Excel workbooks")
parser.add_argument("mode", choices=["generated", "run"])
parser.add_argument("directory", type=Path)
args = parser.parse_args()

node = os.environ.get("CAREMEMORY_NODE") or shutil.which("node")
if not node:
    raise SystemExit("Node is required for Excel export. Set CAREMEMORY_NODE to a Node executable, then run this command again.")
subprocess.run([node, str(PROJECT_ROOT / "scripts" / "build_workbooks.mjs"), args.mode, str(args.directory)], check=True)
