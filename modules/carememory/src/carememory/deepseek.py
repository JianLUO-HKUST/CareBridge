"""Small DeepSeek client with JSON-mode and safe retry defaults."""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


class DeepSeekError(RuntimeError):
    """Raised when DeepSeek cannot return a valid, usable response."""


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-v4-flash"
    review_model: str = "deepseek-v4-pro"
    timeout_seconds: int = 120
    max_tokens: int = 1800
    trust_env: bool = False

    @classmethod
    def load(cls, config_path: Path | None = None) -> "DeepSeekConfig":
        values: dict[str, Any] = {}
        if config_path and config_path.exists():
            with config_path.open("rb") as handle:
                values = tomllib.load(handle).get("deepseek", {})
        api_key = os.environ.get("DEEPSEEK_API_KEY", values.get("api_key", "")).strip()
        if not api_key:
            location = str(config_path) if config_path else "DEEPSEEK_API_KEY"
            raise DeepSeekError(f"DeepSeek API key is missing. Configure {location} or DEEPSEEK_API_KEY.")
        return cls(
            api_key=api_key,
            base_url=os.environ.get("DEEPSEEK_BASE_URL", values.get("base_url", "https://api.deepseek.com")).rstrip("/"),
            model=os.environ.get("DEEPSEEK_MODEL", values.get("model", "deepseek-v4-flash")),
            review_model=os.environ.get("DEEPSEEK_REVIEW_MODEL", values.get("review_model", "deepseek-v4-pro")),
            timeout_seconds=int(os.environ.get("DEEPSEEK_TIMEOUT_SECONDS", values.get("timeout_seconds", 120))),
            max_tokens=int(os.environ.get("DEEPSEEK_MAX_TOKENS", values.get("max_tokens", 1800))),
            trust_env=_as_bool(os.environ.get("DEEPSEEK_TRUST_ENV", values.get("trust_env", False))),
        )


class DeepSeekChatClient:
    def __init__(self, config: DeepSeekConfig) -> None:
        self.config = config
        self._opener = build_opener() if config.trust_env else build_opener(ProxyHandler({}))

    def probe(self) -> dict[str, Any]:
        """Check whether the configured API is reachable and the key is accepted."""
        request = Request(
            f"{self.config.base_url}/models",
            headers={"Authorization": f"Bearer {self.config.api_key}"},
            method="GET",
        )
        try:
            with self._opener.open(request, timeout=min(10, self.config.timeout_seconds)) as response:
                response.read(1)
                return {"configured": True, "reachable": True, "authenticated": True, "error": None}
        except HTTPError as error:
            return {
                "configured": True,
                "reachable": True,
                "authenticated": False,
                "error": f"HTTP {error.code}",
            }
        except (TimeoutError, URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            return {"configured": True, "reachable": False, "authenticated": False, "error": str(reason)}

    def complete_json(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        model: str | None = None,
        thinking: bool = False,
    ) -> dict[str, Any]:
        """Return one JSON object, with exactly one concise recovery attempt."""
        attempts = [
            messages,
            messages + [{"role": "user", "content": "Previous output was incomplete. Return one compact, complete valid JSON object only; no Markdown."}],
        ]
        failures: list[str] = []
        for index, attempt in enumerate(attempts, start=1):
            try:
                body = self._request(attempt, max_tokens=max_tokens or self.config.max_tokens, model=model, thinking=thinking)
            except DeepSeekError as error:
                failures.append(f"attempt {index}: {error}")
                continue
            choice = body.get("choices", [{}])[0]
            content = choice.get("message", {}).get("content")
            finish_reason = choice.get("finish_reason", "unknown")
            if not isinstance(content, str) or not content.strip():
                failures.append(f"attempt {index}: empty content ({finish_reason})")
                continue
            try:
                return _parse_json_object(content)
            except json.JSONDecodeError as error:
                failures.append(f"attempt {index}: invalid JSON ({finish_reason}, {error.msg})")
        raise DeepSeekError("DeepSeek JSON Output failed: " + "; ".join(failures))

    def stream_json_tokens(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        model: str | None = None,
        thinking: bool = False,
    ) -> Iterator[str]:
        """Yield content token strings from a JSON-mode streaming completion."""
        payload = {
            "model": model or self.config.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "enabled" if thinking else "disabled"},
            "stream": True,
            "max_tokens": max(800, max_tokens or self.config.max_tokens),
            "temperature": 0.1,
        }
        request = Request(
            f"{self.config.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key}",
                "Accept": "text/event-stream",
            },
            method="POST",
        )
        try:
            with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                yield from _iter_sse_content_deltas(response)
        except TimeoutError as error:
            raise DeepSeekError(
                f"DeepSeek API timed out after {self.config.timeout_seconds}s during stream. "
                "Increase timeout_seconds in config or DEEPSEEK_TIMEOUT_SECONDS."
            ) from error
        except HTTPError as error:
            raise DeepSeekError(f"DeepSeek API HTTP {error.code}: {error.read().decode('utf-8', errors='replace')}") from error
        except URLError as error:
            raise DeepSeekError(f"Unable to connect to DeepSeek API: {error.reason}") from error

    def _request(self, messages: list[dict[str, str]], *, max_tokens: int, model: str | None, thinking: bool = False) -> dict[str, Any]:
        payload = {
            "model": model or self.config.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "enabled" if thinking else "disabled"},
            "stream": False,
            "max_tokens": max(800, max_tokens),
            "temperature": 0.1,
        }
        request = Request(
            f"{self.config.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.config.api_key}"},
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(1, 3):
            try:
                with self._opener.open(request, timeout=self.config.timeout_seconds) as response:
                    return json.loads(response.read().decode("utf-8"))
            except TimeoutError as error:
                last_error = error
                if attempt == 1:
                    continue
                raise DeepSeekError(
                    f"DeepSeek API timed out after {self.config.timeout_seconds}s "
                    f"(retried once). Increase timeout_seconds in config or DEEPSEEK_TIMEOUT_SECONDS."
                ) from error
            except HTTPError as error:
                raise DeepSeekError(f"DeepSeek API HTTP {error.code}: {error.read().decode('utf-8', errors='replace')}") from error
            except URLError as error:
                raise DeepSeekError(f"Unable to connect to DeepSeek API: {error.reason}") from error
        raise DeepSeekError(f"DeepSeek API request failed: {last_error}")


def _iter_sse_content_deltas(response: Any) -> Iterator[str]:
    while True:
        raw = response.readline()
        if not raw:
            break
        line = raw.decode("utf-8", errors="replace").strip()
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError:
            continue
        choices = chunk.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        if isinstance(content, str) and content:
            yield content


def _parse_json_object(content: str) -> dict[str, Any]:
    stripped = content.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        stripped = stripped.split("\n", 1)[1].rsplit("\n", 1)[0].strip()
    parsed = json.loads(stripped)
    if not isinstance(parsed, dict):
        raise json.JSONDecodeError("JSON output must be an object", stripped, 0)
    return parsed


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}
