from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from carememory.deepseek import DeepSeekConfig


class DeepSeekConfigTests(unittest.TestCase):
    def test_environment_proxy_is_ignored_by_default(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            config_path = Path(tmp) / "deepseek.toml"
            config_path.write_text('[deepseek]\napi_key = "test-key"\n', encoding="utf-8")
            with patch.dict(os.environ, {"HTTPS_PROXY": "http://127.0.0.1:9"}, clear=False):
                config = DeepSeekConfig.load(config_path)
            self.assertFalse(config.trust_env)

    def test_trust_env_can_be_enabled_explicitly(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            config_path = Path(tmp) / "deepseek.toml"
            config_path.write_text('[deepseek]\napi_key = "test-key"\ntrust_env = true\n', encoding="utf-8")
            config = DeepSeekConfig.load(config_path)
            self.assertTrue(config.trust_env)


if __name__ == "__main__":
    unittest.main()
