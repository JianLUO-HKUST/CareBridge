"""Claim-level answer composition and deterministic grounding validation."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from carememory.deepseek import DeepSeekError


SAFETY_NOTICE = "照护跟进信息，非医疗诊断。"
ANSWER_SYSTEM_PROMPT = (
    "你是 CareCoordinator 的 Answer Composer。只使用传入 evidence；不得诊断、推断病因、给出治疗或用药建议。"
    "每个事实声明必须绑定 evidence_ids，并在 answer_text 末尾标注对应 [C<n>]。只返回 JSON。"
)
_CLAIM_MARKER = re.compile(r"\[(C\d+)\]")


class JsonCompleter(Protocol):
    def complete_json(self, messages: list[dict[str, str]], *, max_tokens: int | None = None, model: str | None = None, thinking: bool = False) -> dict[str, Any]: ...


class AnswerComposer:
    def __init__(self, client: JsonCompleter | None = None) -> None:
        self.client = client

    def compose(
        self,
        *,
        question: str,
        evidence: list[dict[str, Any]],
        as_of: str,
        clarification: str | None = None,
        repair_instruction: str | None = None,
        operation: str = "answer",
        operation_context: dict[str, Any] | None = None,
        proposed_action: dict[str, Any] | None = None,
        repair_feedback: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if clarification:
            return {
                "answer_text": clarification,
                "conclusion": clarification,
                "claims": [],
                "suggestions": [],
                "safety_notice": SAFETY_NOTICE,
            }
        if not evidence:
            return safe_fallback("当前检索证据不足，无法给出可靠答复。")
        if self.client is None:
            return self._deterministic(evidence)

        request = {
            "question": question,
            "operation": operation,
            "as_of": as_of,
            "evidence": evidence,
            "repair_instruction": repair_instruction,
            "repair_feedback": repair_feedback or [],
            "operation_context": operation_context or {},
            "proposed_action": proposed_action or {},
            "schema": {
                "answer_text": "每个事实句末尾带 [C<n>]",
                "conclusion": "string",
                "claims": [{"claim_id": "C1", "text": "string", "claim_type": "observed_change|fact|trend|follow_up", "confidence": "supported|limited", "evidence_ids": ["id"]}],
                "suggestions": ["string"],
                "safety_notice": SAFETY_NOTICE,
            },
        }
        try:
            raw = self.client.complete_json(
                [
                    {
                        "role": "system",
                        "content": ANSWER_SYSTEM_PROMPT,
                    },
                    {"role": "user", "content": json.dumps(request, ensure_ascii=False)},
                ],
                max_tokens=1800,
            )
        except (DeepSeekError, TimeoutError, ConnectionError):
            return self._deterministic(evidence)
        return normalize_answer(raw, evidence)

    @staticmethod
    def compose_smalltalk(question: str) -> dict[str, Any]:
        compact = re.sub(r"[\s，。！？、,.!?]+", "", str(question).lower())
        if compact in {"谢谢", "谢谢你"}:
            message = "不客气。需要时可以继续问我居民近况、交班重点或待跟进事项。"
        elif compact == "再见":
            message = "再见。如果之后需要整理居民记录或交班信息，可以随时回来。"
        else:
            message = "你好，我是 CareCoordinator。你可以问我某位居民最近的变化、交班重点、已有记录或待跟进事项。"
        return {
            "answer_text": message,
            "conclusion": message,
            "claims": [],
            "suggestions": ["例如：王奶奶最近有什么变化？", "例如：今天有哪些待跟进事项？"],
            "safety_notice": SAFETY_NOTICE,
        }

    @staticmethod
    def _deterministic(evidence: list[dict[str, Any]]) -> dict[str, Any]:
        claims: list[dict[str, Any]] = []
        answer_bits: list[str] = []
        seen_text: set[str] = set()
        for item in evidence:
            text = str(item.get("content") or item.get("source_excerpt") or "有相关记录").strip()
            normalized = re.sub(r"\s+", "", text)
            if not normalized or normalized in seen_text:
                continue
            seen_text.add(normalized)
            claim_id = f"C{len(claims) + 1}"
            ref = evidence_reference(item)
            claims.append(
                {
                    "claim_id": claim_id,
                    "text": text,
                    "claim_type": str(item.get("kind") or "observed_change"),
                    "confidence": "limited" if item.get("status") == "candidate" else "supported",
                    "evidence_refs": [ref],
                }
            )
            answer_bits.append(f"{text}。[${claim_id}]".replace("$", ""))
            if len(claims) >= 4:
                break
        answer_text = "\n".join(answer_bits)
        return {
            "answer_text": answer_text,
            "conclusion": claims[0]["text"] if claims else "当前检索证据不足",
            "claims": claims,
            "suggestions": ["请结合后续可观察记录继续核实。"],
            "safety_notice": SAFETY_NOTICE,
        }


def evidence_reference(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "evidence_id": str(item.get("evidence_id") or ""),
        "kind": str(item.get("kind") or ""),
        "occurred_at": item.get("occurred_at"),
        "source_excerpt": str(item.get("source_excerpt") or item.get("content") or ""),
        "source_ids": list(item.get("source_ids") or []),
        "evidence_links": list(item.get("evidence_links") or []),
    }


def normalize_answer(raw: dict[str, Any], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    by_id = {str(item.get("evidence_id")): item for item in evidence}
    claims: list[dict[str, Any]] = []
    for index, item in enumerate(raw.get("claims") or [], 1):
        if not isinstance(item, dict):
            continue
        claim_id = str(item.get("claim_id") or f"C{index}")
        ids = item.get("evidence_ids") or [ref.get("evidence_id") for ref in item.get("evidence_refs") or [] if isinstance(ref, dict)]
        refs = [evidence_reference(by_id[str(evidence_id)]) for evidence_id in ids if str(evidence_id) in by_id]
        claims.append(
            {
                "claim_id": claim_id,
                "text": str(item.get("text") or "").strip(),
                "claim_type": str(item.get("claim_type") or "observed_change"),
                "confidence": str(item.get("confidence") or "limited"),
                "evidence_refs": refs,
            }
        )
    return {
        "answer_text": str(raw.get("answer_text") or "").strip(),
        "conclusion": str(raw.get("conclusion") or "").strip(),
        "claims": claims,
        "suggestions": [str(item).strip() for item in (raw.get("suggestions") or []) if str(item).strip()][:6],
        "safety_notice": SAFETY_NOTICE,
    }


def validate_rule_answer(
    answer: dict[str, Any],
    *,
    evidence: list[dict[str, Any]],
    as_of: str,
    resident_id: str | None,
) -> dict[str, Any]:
    errors: list[str] = []
    findings: list[dict[str, Any]] = []

    def fail(code: str, message: str, *, claim_id: str | None = None) -> None:
        errors.append(message)
        findings.append({"code": code, "message": message, "claim_id": claim_id, "repair_target": "composer"})

    by_id = {str(item.get("evidence_id")): item for item in evidence}
    claims = answer.get("claims") or []
    if evidence and not claims:
        fail("MISSING_CLAIMS", "factual answer must contain claims")
    claim_ids = {str(item.get("claim_id")) for item in claims if isinstance(item, dict)}
    markers = set(_CLAIM_MARKER.findall(str(answer.get("answer_text") or "")))
    if claims and markers != claim_ids:
        fail("MARKER_MISMATCH", "answer markers must match claim ids")
    for claim in claims:
        refs = claim.get("evidence_refs") or []
        if not refs:
            fail("MISSING_EVIDENCE", f"{claim.get('claim_id')}: missing evidence", claim_id=str(claim.get("claim_id") or ""))
            continue
        for ref in refs:
            evidence_id = str(ref.get("evidence_id") or "")
            source = by_id.get(evidence_id)
            if source is None:
                fail("UNKNOWN_EVIDENCE", f"{claim.get('claim_id')}: unknown evidence {evidence_id}", claim_id=str(claim.get("claim_id") or ""))
                continue
            if resident_id and source.get("resident_id") != resident_id:
                fail("CROSS_RESIDENT_EVIDENCE", f"{claim.get('claim_id')}: cross-resident evidence", claim_id=str(claim.get("claim_id") or ""))
            when = str(source.get("occurred_at") or "")[:10]
            if when and when > as_of:
                fail("FUTURE_EVIDENCE", f"{claim.get('claim_id')}: future evidence", claim_id=str(claim.get("claim_id") or ""))
            if source.get("status") == "candidate" and claim.get("confidence") == "supported":
                fail("CANDIDATE_OVERSTATED", f"{claim.get('claim_id')}: candidate presented as confirmed", claim_id=str(claim.get("claim_id") or ""))
    return {"valid": not errors, "errors": errors, "findings": findings}


# Kept as a compatibility entry point for callers outside the graph.
def validate_answer(
    answer: dict[str, Any],
    *,
    evidence: list[dict[str, Any]],
    as_of: str,
    resident_id: str | None,
) -> dict[str, Any]:
    return validate_rule_answer(answer, evidence=evidence, as_of=as_of, resident_id=resident_id)


def safe_fallback(message: str = "当前证据不足或回答未通过安全校验，无法给出可靠答复。") -> dict[str, Any]:
    return {"answer_text": message, "conclusion": message, "claims": [], "suggestions": [], "safety_notice": SAFETY_NOTICE}
