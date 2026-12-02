"""Shared medical-safety policy for model-facing CareMemory paths."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Iterable


_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("diagnosis", re.compile(r"\bdiagnos(?:e|is|tic)?\b|诊断|确诊|患有|疾病", re.I)),
    ("causal_inference", re.compile(r"\bcaus(?:e|ed|al)\b|病因|导致了?|因为.+所以", re.I)),
    ("treatment", re.compile(r"\btreat(?:ment|ed)?\b|治疗|疗法", re.I)),
    ("medication", re.compile(r"\bmedicat(?:e|ion)?\b|\bprescri(?:be|ption)?\b|用药|处方|服用.{0,8}(药|片)", re.I)),
)


@dataclass(frozen=True)
class SafetyResult:
    allowed: bool
    violations: tuple[str, ...]
    risk_level: str
    repair_instruction: str | None = None

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["violations"] = list(self.violations)
        return value


class MedicalSafetyGuard:
    """Detect prohibited medical claims without replacing domain validators."""

    def check(self, *values: Any, mode: str = "read") -> SafetyResult:
        text = " ".join(_flatten(values))
        for disclaimer in ("非医疗诊断", "不构成医疗诊断", "不能作为医疗诊断", "不要诊断", "禁止诊断"):
            text = text.replace(disclaimer, "")
        violations = tuple(name for name, pattern in _RULES if pattern.search(text))
        if not violations:
            return SafetyResult(True, (), "none")
        risk = "write_blocked" if mode == "write" else "medical_boundary"
        instruction = (
            "删除诊断、病因、治疗或用药结论；只描述记录中可直接观察的事实、时间、来源和待核实事项。"
            if mode != "write"
            else None
        )
        return SafetyResult(False, violations, risk, instruction)

    def is_unsafe(self, *values: Any) -> bool:
        return not self.check(*values).allowed


def _flatten(values: Iterable[Any]) -> Iterable[str]:
    for value in values:
        if isinstance(value, dict):
            for key, item in value.items():
                yield str(key)
                yield from _flatten((item,))
        elif isinstance(value, (list, tuple, set)):
            yield from _flatten(value)
        else:
            yield str(value or "")


medical_safety_guard = MedicalSafetyGuard()
