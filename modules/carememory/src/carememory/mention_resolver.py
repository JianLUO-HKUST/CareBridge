"""Resolve who a free-text care note is about, without requiring resident_id at intake."""

from __future__ import annotations

import json
import re
from typing import Any

from carememory.llm_extractor import JsonCompleter

_SENTENCE_SPLIT = re.compile(r"[；。\n]+")


def roster_entries(profiles: list[dict[str, Any]]) -> list[dict[str, str]]:
    from carememory.store import roster_aliases

    rows: list[dict[str, str]] = []
    for row in profiles:
        aliases = roster_aliases(row)
        display = aliases[0] if aliases else str(row["resident_id"])
        rows.append(
            {
                "resident_id": str(row["resident_id"]),
                "display_name": display,
                "full_name": str(row.get("full_name") or ""),
                "form_of_address": str(row.get("form_of_address") or ""),
            }
        )
    return rows


def _match_names_for(row: dict[str, Any]) -> list[str]:
    from carememory.store import roster_aliases

    names = roster_aliases(row)
    return sorted(names, key=len, reverse=True)


def match_display_names(note: str, profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic roster match: full_name or form_of_address as a contiguous substring."""
    hits: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in profiles:
        resident_id = str(row["resident_id"])
        if resident_id in seen:
            continue
        for name in _match_names_for(row):
            if not name or name not in note:
                continue
            excerpt = _excerpt_for_name(note, name)
            if excerpt is None:
                continue
            seen.add(resident_id)
            hits.append(
                {
                    "resident_id": resident_id,
                    "display_name": name,
                    "source_excerpt": excerpt,
                    "confidence": 0.95,
                }
            )
            break
    unique = len(hits) == 1
    for hit in hits:
        hit["note_slice"] = _slice_for_name(note, hit["display_name"], unique=unique)
    return hits


def _excerpt_for_name(note: str, name: str) -> str | None:
    if name not in note:
        return None
    start = note.index(name)
    end = min(len(note), start + max(len(name), 12))
    return note[start:end]


def _slice_for_name(note: str, name: str, *, unique: bool) -> str:
    if unique:
        return note
    parts = [part.strip() for part in _SENTENCE_SPLIT.split(note) if part.strip()]
    hits = [part for part in parts if name in part]
    return "；".join(hits) if hits else note


def unresolved_record(intake: dict[str, Any], reason: str) -> dict[str, Any]:
    return {
        "observation_id": intake.get("observation_id"),
        "observed_at": intake.get("observed_at"),
        "note": intake.get("note"),
        "reason": reason,
    }


def resolve_mentions_local(
    intake: dict[str, Any],
    profiles: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    note = str(intake.get("note") or "")
    hits = match_display_names(note, profiles)
    if hits:
        return hits, []
    return [], [unresolved_record(intake, "no_roster_name_in_note")]


def bind_resident(intake: dict[str, Any], mention: dict[str, Any]) -> dict[str, Any]:
    """Attach a resolved resident to a copy of the intake for event extraction."""
    bound = dict(intake)
    bound["resident_id"] = mention["resident_id"]
    bound["note"] = mention.get("note_slice") or intake.get("note")
    bound["source_note"] = intake.get("note")
    bound["mention_excerpt"] = mention.get("source_excerpt")
    return bound


class MentionResolver:
    """LLM mention proposals, accepted only when locally grounded in the roster and note."""

    def __init__(self, client: JsonCompleter | None = None) -> None:
        self.client = client

    def resolve(
        self,
        intake: dict[str, Any],
        profiles: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        local_hits, local_unresolved = resolve_mentions_local(intake, profiles)
        if local_hits:
            return local_hits, []
        if self.client is None:
            return [], local_unresolved
        try:
            llm_hits = self._propose(intake, profiles)
        except Exception:
            return [], local_unresolved
        accepted: list[dict[str, Any]] = []
        roster = {row["resident_id"]: row for row in roster_entries(profiles)}
        note = str(intake.get("note") or "")
        seen: set[str] = set()
        for item in llm_hits:
            resident_id = str(item.get("resident_id") or "")
            excerpt = str(item.get("source_excerpt") or "").strip()
            if resident_id not in roster or resident_id in seen:
                continue
            if not excerpt or excerpt not in note:
                continue
            name = roster[resident_id]["display_name"]
            aliases = [item for item in (roster[resident_id].get("full_name"), roster[resident_id].get("form_of_address"), name) if item]
            if not any(alias in excerpt or alias in note for alias in aliases):
                continue
            matched = next((alias for alias in aliases if alias in excerpt or alias in note), name)
            seen.add(resident_id)
            accepted.append(
                {
                    "resident_id": resident_id,
                    "display_name": matched,
                    "source_excerpt": excerpt,
                    "confidence": item.get("confidence", 0.6),
                    "note_slice": _slice_for_name(note, matched, unique=False),
                }
            )
        if accepted:
            unique = len(accepted) == 1
            if unique:
                accepted[0]["note_slice"] = note
            return accepted, []
        return [], [unresolved_record(intake, "unresolved_or_ambiguous")]

    def _propose(self, intake: dict[str, Any], profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert self.client is not None
        prompt = {
            "任务": "指出这段护理笔记分别在说名册中的哪些人。不确定就不要猜。",
            "note": intake.get("note"),
            "roster": roster_entries(profiles),
            "说明": "名册含真实姓名 full_name 与院内称呼 form_of_address，命中任一即可。",
            "schema": {
                "mentions": [
                    {
                        "resident_id": "必须来自名册",
                        "source_excerpt": "note 中的连续原文",
                        "confidence": 0.0,
                    }
                ]
            },
        }
        raw = self.client.complete_json(
            [
                {
                    "role": "system",
                    "content": "只返回 JSON。提及必须能用原文摘录对齐名册真实姓名或院内称呼。对不上则 mentions 为空。不要猜测「她/他」的身份。",
                },
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
            max_tokens=800,
        )
        rows = raw.get("mentions")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
