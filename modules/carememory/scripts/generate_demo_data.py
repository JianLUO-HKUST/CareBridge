"""Generate CareMemory's deterministic synthetic demo data."""

from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.demo_data import generate_observations, write_demo_data  # noqa: E402
from carememory.excel_export import export_workbooks  # noqa: E402
from carememory.store import default_db_path  # noqa: E402


if __name__ == "__main__":
    paths = write_demo_data(PROJECT_ROOT / "data" / "generated", sqlite_path=default_db_path())
    export_workbooks(PROJECT_ROOT, "generated", PROJECT_ROOT / "data" / "generated")
    print(f"Generated {len(generate_observations())} observations.")
    for label, path in paths.items():
        print(f"{label}: {path}")
