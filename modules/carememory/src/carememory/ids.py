"""UUID identifiers: physical row ids live in SQLite; business keys are UUIDs."""

from __future__ import annotations

import uuid

NS = uuid.uuid5(uuid.NAMESPACE_DNS, "carememory.redbird")


def new_id() -> str:
    """Random business UUID for newly created rows."""
    return str(uuid.uuid4())


def stable_id(*parts: str) -> str:
    """Deterministic UUID for fixtures, demo data, and idempotent cluster keys."""
    return str(uuid.uuid5(NS, "/".join(str(part) for part in parts)))


def daily_state_biz_id(resident_id: str, day: str) -> str:
    return stable_id("daily-state", resident_id, str(day)[:10])


def intake_biz_id(*parts: str) -> str:
    return stable_id("intake", *parts)
