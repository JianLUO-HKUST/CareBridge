"""Local text fingerprints for near-synonym recall (not a Fact judge)."""

from __future__ import annotations

import math
import re
from typing import Any, Iterable

_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)


def event_embed_text(event: dict[str, Any]) -> str:
    parts = [
        str(event.get("category") or ""),
        str(event.get("predicate") or ""),
        str(event.get("value") or ""),
        str(event.get("source_excerpt") or ""),
    ]
    return " | ".join(p for p in parts if p.strip())


def fact_embed_text(fact: dict[str, Any]) -> str:
    parts = [
        str(fact.get("fact_type") or ""),
        str(fact.get("topic_key") or ""),
        str(fact.get("predicate") or ""),
        str(fact.get("value") or ""),
    ]
    return " | ".join(p for p in parts if p.strip())


class HashingEmbedder:
    """Deterministic char/token hashing embedder (offline, no API)."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        cleaned = " ".join(_TOKEN_RE.findall(str(text).lower()))
        if not cleaned:
            return vec
        # Unigrams + character bigrams for Chinese near-synonyms.
        tokens = cleaned.split()
        for token in tokens:
            self._add(vec, f"t:{token}", 1.0)
            chars = list(token)
            for i, ch in enumerate(chars):
                self._add(vec, f"c:{ch}", 0.6)
                if i + 1 < len(chars):
                    self._add(vec, f"b:{chars[i]}{chars[i + 1]}", 1.2)
        return _l2_normalize(vec)

    def _add(self, vec: list[float], key: str, weight: float) -> None:
        idx = hash(key) % self.dim
        vec[idx] += weight


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b)))


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0:
        return vec
    return [v / norm for v in vec]


class EmbeddingIndex:
    """Per-resident nearest-neighbor index over precomputed vectors."""

    def __init__(self, embedder: HashingEmbedder | None = None) -> None:
        self.embedder = embedder or HashingEmbedder()
        self._items: dict[str, dict[str, Any]] = {}

    def upsert(self, *, item_id: str, resident_id: str, kind: str, text: str, meta: dict[str, Any] | None = None) -> None:
        self._items[item_id] = {
            "item_id": item_id,
            "resident_id": str(resident_id),
            "kind": kind,
            "text": text,
            "vector": self.embedder.embed(text),
            "meta": meta or {},
        }

    def upsert_event(self, event: dict[str, Any]) -> None:
        self.upsert(
            item_id=str(event["memory_id"]),
            resident_id=str(event["resident_id"]),
            kind="event",
            text=event_embed_text(event),
            meta={"occurred_at": event.get("occurred_at")},
        )

    def upsert_fact(self, fact: dict[str, Any]) -> None:
        self.upsert(
            item_id=str(fact["memory_id"]),
            resident_id=str(fact["resident_id"]),
            kind="fact",
            text=fact_embed_text(fact),
            meta={"status": fact.get("status"), "topic_key": fact.get("topic_key")},
        )

    def top_k(
        self,
        *,
        query_text: str,
        resident_id: str,
        kind: str | None = None,
        k: int = 8,
        min_score: float = 0.35,
        exclude_ids: Iterable[str] | None = None,
    ) -> list[dict[str, Any]]:
        excluded = {str(x) for x in (exclude_ids or [])}
        query = self.embedder.embed(query_text)
        scored: list[tuple[float, dict[str, Any]]] = []
        for item in self._items.values():
            if item["resident_id"] != str(resident_id):
                continue
            if kind and item["kind"] != kind:
                continue
            if item["item_id"] in excluded:
                continue
            score = cosine(query, item["vector"])
            if score >= min_score:
                scored.append((score, item))
        scored.sort(key=lambda row: (-row[0], row[1]["item_id"]))
        out = []
        for score, item in scored[:k]:
            out.append({**item, "score": round(score, 4)})
        return out
