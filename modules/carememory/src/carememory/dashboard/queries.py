"""Read-only SQL helpers for the CareMemory dashboard."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

TABLE_ZH = {
    "meta": "处理进度",
    "residents": "长者名册",
    "intakes": "护工原文",
    "intake_mentions": "指认结果",
    "events": "原子事件",
    "daily_states": "日记忆",
    "daily_state_signals": "日记忆信号",
    "fact_clusters": "事实证据簇",
    "facts": "长期事实",
    "trend_clusters": "趋势证据簇",
    "trends": "趋势",
    "follow_ups": "跟进任务",
    "evidence_link": "证据链",
    "errors": "失败记录",
}

PAGE_SIZE = 80

COUNT_TABLES = [
    "residents",
    "intakes",
    "events",
    "daily_states",
    "fact_clusters",
    "facts",
    "trend_clusters",
    "trends",
    "follow_ups",
    "evidence_link",
    "errors",
]


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


def _rows(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [{key: row[key] for key in row.keys()} for row in rows]


def _parse_dates(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(x) for x in data]
    except (TypeError, json.JSONDecodeError):
        pass
    return []


def list_tables(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    names = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    out: list[tuple[str, int]] = []
    for name in names:
        count = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        out.append((name, count))
    preferred = [name for name in TABLE_ZH if name in {row[0] for row in out}]
    rest = [row for row in out if row[0] not in TABLE_ZH]
    by_name = dict(out)
    return [(name, by_name[name]) for name in preferred if name in by_name] + rest


def residents_brief(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT resident_id, full_name, form_of_address, room, bed
        FROM residents
        ORDER BY full_name
        """
    ).fetchall()
    return [
        {
            "resident_id": row["resident_id"],
            "full_name": row["full_name"],
            "form_of_address": row["form_of_address"],
            "label": row["form_of_address"] or row["full_name"],
            "room": row["room"],
            "bed": row["bed"],
        }
        for row in rows
    ]


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    counts: dict[str, int] = {}
    existing = {name for name, _ in list_tables(conn)}
    for name in COUNT_TABLES:
        if name in existing:
            counts[name] = conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
        else:
            counts[name] = 0

    meta = _row_dict(conn.execute("SELECT * FROM meta WHERE id = 1").fetchone()) if "meta" in existing else None

    events_by_day = _rows(
        conn.execute(
            """
            SELECT substr(occurred_at, 1, 10) AS day, COUNT(*) AS count
            FROM events
            GROUP BY day
            ORDER BY day
            """
        ).fetchall()
    )

    pending_facts = _rows(
        conn.execute(
            """
            SELECT f.memory_id, f.resident_id, r.full_name, r.form_of_address,
                   f.predicate, f.value, f.status, f.confidence, f.valid_from, f.cluster_id
            FROM facts f
            LEFT JOIN residents r ON r.resident_id = f.resident_id
            WHERE f.status = 'candidate'
            ORDER BY f.valid_from DESC
            LIMIT 12
            """
        ).fetchall()
    )
    for row in pending_facts:
        row["label"] = row.get("form_of_address") or row.get("full_name") or row["resident_id"][:8]

    open_follow_ups = _rows(
        conn.execute(
            """
            SELECT fu.follow_up_id, fu.resident_id, r.full_name, r.form_of_address,
                   fu.title, fu.priority, fu.status, fu.due_date
            FROM follow_ups fu
            LEFT JOIN residents r ON r.resident_id = fu.resident_id
            WHERE fu.status IN ('pending_review', 'open')
               OR (fu.closed_at IS NULL AND fu.status NOT IN ('done', 'dismissed', 'rejected'))
            ORDER BY CASE fu.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, fu.due_date
            LIMIT 12
            """
        ).fetchall()
    )
    for row in open_follow_ups:
        row["label"] = row.get("form_of_address") or row.get("full_name") or row["resident_id"][:8]

    return {
        "counts": counts,
        "meta": meta,
        "events_by_day": events_by_day,
        "pending_facts": pending_facts,
        "open_follow_ups": open_follow_ups,
        "residents": residents_brief(conn),
    }


def list_clusters(
    conn: sqlite3.Connection,
    *,
    kind: str = "fact",
    resident_id: str | None = None,
) -> list[dict[str, Any]]:
    kind = "trend" if kind == "trend" else "fact"
    if kind == "fact":
        sql = """
            SELECT c.*, r.full_name, r.form_of_address
            FROM fact_clusters c
            LEFT JOIN residents r ON r.resident_id = c.resident_id
        """
        params: list[str] = []
        if resident_id:
            sql += " WHERE c.resident_id = ?"
            params.append(resident_id)
        sql += " ORDER BY c.last_date DESC, c.support_count DESC"
        rows = _rows(conn.execute(sql, params).fetchall())
        for row in rows:
            row["kind"] = "fact"
            row["dates"] = _parse_dates(row.pop("dates_json", None))
            row["label"] = row.get("form_of_address") or row.get("full_name") or row["resident_id"][:8]
            row["title"] = f"{row.get('predicate') or ''} = {row.get('value') or ''}".strip(" =")
        return rows

    sql = """
        SELECT c.*, r.full_name, r.form_of_address
        FROM trend_clusters c
        LEFT JOIN residents r ON r.resident_id = c.resident_id
    """
    params = []
    if resident_id:
        sql += " WHERE c.resident_id = ?"
        params.append(resident_id)
    sql += " ORDER BY c.last_date DESC, c.support_count DESC"
    rows = _rows(conn.execute(sql, params).fetchall())
    for row in rows:
        row["kind"] = "trend"
        row["dates"] = _parse_dates(row.pop("dates_json", None))
        row["label"] = row.get("form_of_address") or row.get("full_name") or row["resident_id"][:8]
        row["title"] = f"{row.get('dimension') or ''} · {row.get('direction') or ''}".strip(" ·")
    return rows


def _link_ids(conn: sqlite3.Connection, src_kind: str, src_id: str, rel: str, dst_kind: str) -> list[str]:
    rows = conn.execute(
        """
        SELECT dst_id FROM evidence_link
        WHERE src_kind = ? AND src_id = ? AND rel = ? AND dst_kind = ?
        ORDER BY id
        """,
        (src_kind, src_id, rel, dst_kind),
    ).fetchall()
    return [row["dst_id"] for row in rows]


def cluster_detail(conn: sqlite3.Connection, kind: str, cluster_id: str) -> dict[str, Any] | None:
    kind = "trend" if kind == "trend" else "fact"
    if kind == "fact":
        cluster = _row_dict(
            conn.execute(
                """
                SELECT c.*, r.full_name, r.form_of_address
                FROM fact_clusters c
                LEFT JOIN residents r ON r.resident_id = c.resident_id
                WHERE c.cluster_id = ?
                """,
                (cluster_id,),
            ).fetchone()
        )
        if not cluster:
            return None
        cluster["kind"] = "fact"
        cluster["dates"] = _parse_dates(cluster.pop("dates_json", None))
        cluster["label"] = cluster.get("form_of_address") or cluster.get("full_name") or cluster["resident_id"][:8]
        cluster["title"] = f"{cluster.get('predicate') or ''} = {cluster.get('value') or ''}".strip(" =")
        event_ids = _link_ids(conn, "fact_cluster", cluster_id, "member_event", "event")
        events = []
        if event_ids:
            placeholders = ",".join("?" * len(event_ids))
            events = _rows(
                conn.execute(
                    f"""
                    SELECT memory_id, resident_id, category, predicate, value, occurred_at,
                           source_excerpt, importance, confidence, polarity, status
                    FROM events WHERE memory_id IN ({placeholders})
                    ORDER BY occurred_at
                    """,
                    event_ids,
                ).fetchall()
            )
        conclusion = None
        if cluster.get("fact_id"):
            conclusion = _row_dict(
                conn.execute("SELECT * FROM facts WHERE memory_id = ?", (cluster["fact_id"],)).fetchone()
            )
        chain: list[dict[str, Any]] = []
        by_day: dict[str, list[dict[str, Any]]] = {}
        for ev in events:
            day = (ev.get("occurred_at") or "")[:10]
            by_day.setdefault(day, []).append(ev)
        for day in cluster["dates"] or sorted(by_day):
            chain.append({"date": day, "events": by_day.get(day, []), "states": []})
        absorbed_into = None
        if cluster.get("absorbed_into"):
            absorbed_into = _row_dict(
                conn.execute(
                    "SELECT cluster_id, predicate, value, status, role FROM fact_clusters WHERE cluster_id = ?",
                    (cluster["absorbed_into"],),
                ).fetchone()
            )
        return {
            "cluster": cluster,
            "chain": chain,
            "conclusion": conclusion,
            "absorbed_into": absorbed_into,
            "event_count": len(events),
        }

    cluster = _row_dict(
        conn.execute(
            """
            SELECT c.*, r.full_name, r.form_of_address
            FROM trend_clusters c
            LEFT JOIN residents r ON r.resident_id = c.resident_id
            WHERE c.cluster_id = ?
            """,
            (cluster_id,),
        ).fetchone()
    )
    if not cluster:
        return None
    cluster["kind"] = "trend"
    cluster["dates"] = _parse_dates(cluster.pop("dates_json", None))
    cluster["label"] = cluster.get("form_of_address") or cluster.get("full_name") or cluster["resident_id"][:8]
    cluster["title"] = f"{cluster.get('dimension') or ''} · {cluster.get('direction') or ''}".strip(" ·")
    state_ids = _link_ids(conn, "trend_cluster", cluster_id, "member_state", "daily_state")
    event_ids = _link_ids(conn, "trend_cluster", cluster_id, "member_event", "event")
    states = []
    if state_ids:
        placeholders = ",".join("?" * len(state_ids))
        states = _rows(
            conn.execute(
                f"""
                SELECT state_id, resident_id, date, summary_text
                FROM daily_states WHERE state_id IN ({placeholders})
                ORDER BY date
                """,
                state_ids,
            ).fetchall()
        )
        for state in states:
            sigs = _rows(
                conn.execute(
                    """
                    SELECT dimension, polarity FROM daily_state_signals
                    WHERE state_id = ? ORDER BY dimension
                    """,
                    (state["state_id"],),
                ).fetchall()
            )
            state["signals"] = sigs
    events = []
    if event_ids:
        placeholders = ",".join("?" * len(event_ids))
        events = _rows(
            conn.execute(
                f"""
                SELECT memory_id, occurred_at, category, predicate, value, source_excerpt, polarity
                FROM events WHERE memory_id IN ({placeholders})
                ORDER BY occurred_at
                """,
                event_ids,
            ).fetchall()
        )
    conclusion = None
    if cluster.get("trend_id"):
        conclusion = _row_dict(
            conn.execute("SELECT * FROM trends WHERE memory_id = ?", (cluster["trend_id"],)).fetchone()
        )
    by_day_events: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        day = (ev.get("occurred_at") or "")[:10]
        by_day_events.setdefault(day, []).append(ev)
    state_by_day = {s["date"]: s for s in states}
    chain = []
    for day in cluster["dates"] or sorted(set(state_by_day) | set(by_day_events)):
        chain.append(
            {
                "date": day,
                "events": by_day_events.get(day, []),
                "states": [state_by_day[day]] if day in state_by_day else [],
            }
        )
    return {
        "cluster": cluster,
        "chain": chain,
        "conclusion": conclusion,
        "absorbed_into": None,
        "event_count": len(events),
    }


def graph_for_resident(
    conn: sqlite3.Connection,
    resident_id: str,
    *,
    event_limit: int = 50,
) -> dict[str, Any]:
    """Build a simple resident → event / fact graph (no daily_state / cluster nodes)."""
    resident = _row_dict(
        conn.execute(
            "SELECT resident_id, full_name, form_of_address, room, bed FROM residents WHERE resident_id = ?",
            (resident_id,),
        ).fetchone()
    )
    if not resident:
        return {"nodes": [], "edges": [], "resident": None}

    label = resident.get("form_of_address") or resident["full_name"]
    nodes: dict[str, dict[str, Any]] = {
        f"resident:{resident_id}": {
            "id": f"resident:{resident_id}",
            "kind": "resident",
            "label": label,
            "title": resident["full_name"],
            "data": resident,
        }
    }
    edges: list[dict[str, Any]] = []
    edge_keys: set[str] = set()

    def add_edge(*, from_id: str, to_id: str, rel: str, label: str = "") -> None:
        key = f"{from_id}|{rel}|{to_id}"
        if key in edge_keys:
            return
        edge_keys.add(key)
        edges.append(
            {
                "id": key,
                "from": from_id,
                "to": to_id,
                "rel": rel,
                "label": label,
            }
        )

    facts = _rows(
        conn.execute(
            """
            SELECT memory_id, predicate, value, fact_type, status, confidence,
                   valid_from, valid_to, cluster_id, support_count
            FROM facts WHERE resident_id = ?
            ORDER BY
              CASE status WHEN 'confirmed' THEN 0 WHEN 'candidate' THEN 1 ELSE 2 END,
              valid_from DESC
            LIMIT 40
            """,
            (resident_id,),
        ).fetchall()
    )
    fact_ids = {f["memory_id"] for f in facts}
    for fact in facts:
        nid = f"fact:{fact['memory_id']}"
        nodes[nid] = {
            "id": nid,
            "kind": "fact",
            "label": f"{fact.get('predicate') or ''}={fact.get('value') or ''}"[:32],
            "title": f"{fact.get('status')} · {fact.get('predicate')} = {fact.get('value')}",
            "data": fact,
        }
        add_edge(from_id=f"resident:{resident_id}", to_id=nid, rel="has_fact", label="")

    # Evidence events cited by these facts (prefer showing linked evidence)
    evidence_event_ids: set[str] = set()
    if fact_ids:
        placeholders = ",".join("?" * len(fact_ids))
        for row in conn.execute(
            f"""
            SELECT src_id, dst_id FROM evidence_link
            WHERE src_kind = 'fact' AND rel = 'evidence_event' AND dst_kind = 'event'
              AND src_id IN ({placeholders})
            """,
            list(fact_ids),
        ).fetchall():
            evidence_event_ids.add(row["dst_id"])

    # Also pull recent/high-importance events for the resident (fill out the graph)
    recent_events = _rows(
        conn.execute(
            """
            SELECT memory_id, category, predicate, value, occurred_at, source_excerpt,
                   importance, confidence, polarity, status
            FROM events
            WHERE resident_id = ?
            ORDER BY COALESCE(importance, 0) DESC, occurred_at DESC
            LIMIT ?
            """,
            (resident_id, event_limit),
        ).fetchall()
    )
    wanted_ids = set(evidence_event_ids) | {ev["memory_id"] for ev in recent_events}

    events_by_id: dict[str, dict[str, Any]] = {ev["memory_id"]: ev for ev in recent_events}
    missing = [eid for eid in evidence_event_ids if eid not in events_by_id]
    if missing:
        placeholders = ",".join("?" * len(missing))
        for ev in _rows(
            conn.execute(
                f"""
                SELECT memory_id, category, predicate, value, occurred_at, source_excerpt,
                       importance, confidence, polarity, status
                FROM events WHERE memory_id IN ({placeholders})
                """,
                missing,
            ).fetchall()
        ):
            events_by_id[ev["memory_id"]] = ev

    for eid in wanted_ids:
        ev = events_by_id.get(eid)
        if not ev:
            continue
        nid = f"event:{ev['memory_id']}"
        short = (ev.get("predicate") or ev.get("source_excerpt") or "event")[:28]
        nodes[nid] = {
            "id": nid,
            "kind": "event",
            "label": short,
            "title": f"{ev.get('occurred_at', '')[:10]} · {ev.get('source_excerpt') or ''}",
            "data": ev,
        }
        add_edge(from_id=f"resident:{resident_id}", to_id=nid, rel="has_event", label="")

    # fact → evidence_event → event
    if fact_ids:
        placeholders = ",".join("?" * len(fact_ids))
        for row in conn.execute(
            f"""
            SELECT src_id, dst_id FROM evidence_link
            WHERE src_kind = 'fact' AND rel = 'evidence_event' AND dst_kind = 'event'
              AND src_id IN ({placeholders})
            """,
            list(fact_ids),
        ).fetchall():
            src = f"fact:{row['src_id']}"
            dst = f"event:{row['dst_id']}"
            if src in nodes and dst in nodes:
                add_edge(from_id=src, to_id=dst, rel="evidence", label="证据")

    return {
        "resident": {**resident, "label": label},
        "nodes": list(nodes.values()),
        "edges": edges,
    }


def signals_series(
    conn: sqlite3.Connection,
    *,
    resident_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    where = ["1=1"]
    params: list[str] = []
    if resident_id:
        where.append("ds.resident_id = ?")
        params.append(resident_id)
    if date_from:
        where.append("ds.date >= ?")
        params.append(date_from)
    if date_to:
        where.append("ds.date <= ?")
        params.append(date_to)
    clause = " AND ".join(where)

    daily = _rows(
        conn.execute(
            f"""
            SELECT ds.date,
                   COUNT(sig.id) AS signal_count,
                   SUM(CASE WHEN sig.polarity = 'concerning' THEN 1 ELSE 0 END) AS concerning,
                   SUM(CASE WHEN sig.polarity = 'positive' THEN 1 ELSE 0 END) AS positive,
                   SUM(CASE WHEN sig.polarity = 'care_gap' THEN 1 ELSE 0 END) AS care_gap,
                   SUM(CASE WHEN sig.polarity = 'context' THEN 1 ELSE 0 END) AS context
            FROM daily_states ds
            LEFT JOIN daily_state_signals sig ON sig.state_id = ds.state_id
            WHERE {clause}
            GROUP BY ds.date
            ORDER BY ds.date
            """,
            params,
        ).fetchall()
    )

    by_dimension = _rows(
        conn.execute(
            f"""
            SELECT ds.date, sig.dimension, sig.polarity, COUNT(*) AS count
            FROM daily_states ds
            JOIN daily_state_signals sig ON sig.state_id = ds.state_id
            WHERE {clause}
            GROUP BY ds.date, sig.dimension, sig.polarity
            ORDER BY ds.date, sig.dimension
            """,
            params,
        ).fetchall()
    )

    days = _rows(
        conn.execute(
            f"""
            SELECT ds.state_id, ds.date, ds.summary_text, ds.resident_id,
                   r.full_name, r.form_of_address
            FROM daily_states ds
            LEFT JOIN residents r ON r.resident_id = ds.resident_id
            WHERE {clause}
            ORDER BY ds.date DESC
            LIMIT 60
            """,
            params,
        ).fetchall()
    )
    for day in days:
        day["label"] = day.get("form_of_address") or day.get("full_name") or day["resident_id"][:8]
        day["signals"] = _rows(
            conn.execute(
                """
                SELECT dimension, polarity FROM daily_state_signals
                WHERE state_id = ? ORDER BY dimension
                """,
                (day["state_id"],),
            ).fetchall()
        )

    return {
        "series": daily,
        "by_dimension": by_dimension,
        "days": days,
        "residents": residents_brief(conn),
    }


def table_page(
    conn: sqlite3.Connection,
    table: str,
    *,
    q: str = "",
    page: int = 1,
) -> dict[str, Any]:
    allowed = {name for name, _ in list_tables(conn)}
    if table not in allowed:
        raise KeyError(table)
    page = max(page, 1)
    offset = (page - 1) * PAGE_SIZE
    columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]
    params: list[str] = []
    where = ""
    if q:
        likes = " OR ".join([f'CAST("{col}" AS TEXT) LIKE ?' for col in columns])
        where = f" WHERE {likes}"
        params = [f"%{q}%"] * len(columns)
    total = conn.execute(f'SELECT COUNT(*) FROM "{table}"{where}', params).fetchone()[0]
    data = conn.execute(
        f'SELECT * FROM "{table}"{where} LIMIT {PAGE_SIZE} OFFSET {offset}',
        params,
    ).fetchall()
    return {
        "table": table,
        "label": TABLE_ZH.get(table, table),
        "columns": columns,
        "rows": _rows(data),
        "total": total,
        "page": page,
        "page_size": PAGE_SIZE,
        "q": q,
    }
