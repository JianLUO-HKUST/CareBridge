"""启动 CareMemory Web 演示（移动端 UI）。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.web_app import create_app  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="CareMemory Web 交互演示")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--run-id", help="基座快照 id；默认取最新成功 run")
    parser.add_argument("--as-of", help="默认观察日期 YYYY-MM-DD")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "deepseek.local.toml"))
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    app = create_app(
        project_root=PROJECT_ROOT,
        run_id=args.run_id,
        as_of=args.as_of,
        config_path=Path(args.config),
    )
    print(f"CareMemory Web Demo → http://{args.host}:{args.port}")
    print("首次打开页面时会 fork 基座快照，请稍候。")
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
