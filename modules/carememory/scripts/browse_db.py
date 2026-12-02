"""只读浏览 CareMemory 活库数据看板。"""

from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.dashboard import create_app  # noqa: E402
from carememory.store import default_db_path  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="CareMemory 活库数据看板（只读）")
    parser.add_argument("--db", default=str(default_db_path()))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"未找到活库：{db_path}")
        print("请先运行 pipeline 或 interactive demo 生成 data/carememory.sqlite")
        return 1
    url = f"http://{args.host}:{args.port}"
    print(f"数据看板 → {url}")
    print(f"数据库   → {db_path}")
    if not args.no_open:
        webbrowser.open(url)
    create_app(db_path).run(host=args.host, port=args.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
