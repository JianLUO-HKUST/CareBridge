"""交互演示：选居民 → 录入一条 observation → 查看 Event/Fact/Trend 变化 → 向导式人审。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from carememory.deepseek import DeepSeekChatClient, DeepSeekConfig  # noqa: E402
from carememory.interactive_demo import run_session  # noqa: E402
from carememory.llm_pipeline import LLMPipeline  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="CareMemory 交互 Observation 演示（中文 CLI）")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config" / "deepseek.local.toml"))
    parser.add_argument("--run-id", help="基座快照 id；默认取最新成功 run")
    parser.add_argument("--as-of", help="默认观察日期 YYYY-MM-DD；可在交互中再改")
    parser.add_argument("--yes", action="store_true", help="跳过确认类提问，便于录屏演示")
    args = parser.parse_args()

    config_ok = True
    client: DeepSeekChatClient | None = None
    review_model: str | None = None
    try:
        config = DeepSeekConfig.load(Path(args.config))
        client = DeepSeekChatClient(config)
        review_model = config.review_model
    except Exception as error:
        config_ok = False
        print(f"无法加载 DeepSeek 配置：{error}", file=sys.stderr)

    pipeline = LLMPipeline(client or _UnavailableClient(), review_model=review_model)
    return run_session(
        project_root=PROJECT_ROOT,
        pipeline=pipeline,
        config_ok=config_ok and client is not None,
        run_id=args.run_id,
        as_of_arg=args.as_of,
        auto_yes=args.yes,
    )


class _UnavailableClient:
    def complete_json(self, messages, *, max_tokens=None, model=None):
        raise RuntimeError("DeepSeek 客户端不可用")


if __name__ == "__main__":
    raise SystemExit(main())
