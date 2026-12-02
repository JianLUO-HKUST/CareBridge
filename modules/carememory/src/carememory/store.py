"""SQLite store for CareMemory's live memory database."""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).resolve().parent / "sql" / "schema.sql"
SCHEMA_VERSION = 7


def default_db_path() -> Path:
    """Live database: carememory/data/carememory.sqlite."""
    return Path(__file__).resolve().parents[2] / "data" / "carememory.sqlite"


def age_years(birth_date: str | None, as_of: str = "2026-08-30") -> int | None:
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(str(birth_date)[:10])
        on = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return None
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def roster_aliases(row: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for key in ("full_name", "form_of_address", "display_name"):
        value = str(row.get(key) or "").strip()
        if value and value not in names:
            names.append(value)
    return names


def public_name(row: dict[str, Any]) -> str:
    return str(row.get("full_name") or row.get("form_of_address") or row.get("display_name") or row.get("resident_id") or "")


def _json_dump(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _json_load(text: Any, default: Any) -> Any:
    if not text:
        return default
    if isinstance(text, (list, dict)):
        return text
    return json.loads(str(text))


def _bool_int(value: Any) -> int:
    return 1 if value in {True, 1, "1", "true"} else 0


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data.pop("id", None)
    return data


def copy_database(src: Path, dst: Path) -> Path:
    """Checkpoint WAL then copy the sqlite file for a sandbox."""
    src = Path(src)
    dst = Path(dst)
    if not src.exists():
        raise FileNotFoundError(src)
    conn = sqlite3.connect(str(src))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


class MemoryStore:
    """Thin sqlite3 wrapper: upsert entities and reassemble existing dicts."""

    def __init__(self, conn: sqlite3.Connection, path: Path | None = None) -> None:
        self.conn = conn
        self.path = path
        self._lock = threading.Lock()

    @classmethod
    def connect(cls, path: Path | str | None = None) -> MemoryStore:
        db_path = Path(path) if path else default_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        store = cls(conn, db_path)
        store.init_schema()
        return store

    def init_schema(self) -> None:
        with self._lock:
            self.conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            columns = {row[1] for row in self.conn.execute("PRAGMA table_info(daily_states)").fetchall()}
            if "summary_text" not in columns:
                self.conn.execute("ALTER TABLE daily_states ADD COLUMN summary_text TEXT")
            fact_columns = {row[1] for row in self.conn.execute("PRAGMA table_info(facts)").fetchall()}
            if "topic_key" not in fact_columns:
                self.conn.execute("ALTER TABLE facts ADD COLUMN topic_key TEXT")
            run_sql_row = self.conn.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'agent_runs'"
            ).fetchone()
            run_sql = str(run_sql_row[0] if run_sql_row else "")
            run_columns = {row[1] for row in self.conn.execute("PRAGMA table_info(agent_runs)").fetchall()}
            if "thread_id TEXT NOT NULL UNIQUE" in run_sql or "objective" in run_columns:
                input_column = "objective" if "objective" in run_columns else "input_text"
                operation_column = "requested_action" if "requested_action" in run_columns else "operation"
                self.conn.executescript(
                    f"""
                    PRAGMA foreign_keys = OFF;
                    CREATE TABLE agent_runs_v7 (
                      run_id TEXT PRIMARY KEY,
                      thread_id TEXT NOT NULL,
                      resident_id TEXT,
                      input_text TEXT NOT NULL,
                      operation TEXT NOT NULL,
                      status TEXT NOT NULL,
                      created_by TEXT,
                      created_at TEXT NOT NULL,
                      updated_at TEXT NOT NULL,
                      finished_at TEXT,
                      result_json TEXT,
                      error TEXT,
                      FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
                    );
                    INSERT INTO agent_runs_v7 (
                      run_id, thread_id, resident_id, input_text, operation, status,
                      created_by, created_at, updated_at, finished_at, result_json, error
                    )
                    SELECT run_id, thread_id, resident_id, {input_column}, {operation_column}, status,
                           created_by, created_at, updated_at, finished_at, result_json, error
                    FROM agent_runs;
                    DROP TABLE agent_runs;
                    ALTER TABLE agent_runs_v7 RENAME TO agent_runs;
                    CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs(status, updated_at);
                    CREATE INDEX IF NOT EXISTS idx_agent_runs_thread ON agent_runs(thread_id, created_at);
                    PRAGMA foreign_keys = ON;
                    """
                )
            if version < SCHEMA_VERSION:
                self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.conn.commit()

    def _dst_kind_for_biz_id(self, biz_id: str) -> str:
        for table, column, kind in (
            ("trends", "memory_id", "trend"),
            ("facts", "memory_id", "fact"),
            ("daily_states", "state_id", "daily_state"),
            ("events", "memory_id", "event"),
        ):
            if self.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (biz_id,)).fetchone():
                return kind
        return "event"

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def commit(self) -> None:
        with self._lock:
            self.conn.commit()

    def execute(self, sql: str, params: tuple[Any, ...] | dict[str, Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, params)

    def count(self, table: str) -> int:
        allowed = {
            "residents",
            "intakes",
            "events",
            "daily_states",
            "facts",
            "trends",
            "follow_ups",
            "fact_clusters",
            "trend_clusters",
        }
        if table not in allowed:
            raise ValueError(f"unsupported table: {table}")
        row = self.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
        return int(row["n"] if row else 0)

    def upsert_meta(self, payload: dict[str, Any]) -> None:
        stages = payload.get("stages_json", payload.get("stages"))
        self.execute(
            """
            INSERT INTO meta (id, pipeline, source_data, status, started_at, finished_at, stages_json, error)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              pipeline=excluded.pipeline,
              source_data=excluded.source_data,
              status=excluded.status,
              started_at=excluded.started_at,
              finished_at=excluded.finished_at,
              stages_json=excluded.stages_json,
              error=excluded.error
            """,
            (
                payload.get("pipeline"),
                payload.get("source_data"),
                payload.get("status"),
                payload.get("started_at"),
                payload.get("finished_at"),
                _json_dump(stages) if not isinstance(stages, str) else stages,
                payload.get("error"),
            ),
        )

    def load_meta(self) -> dict[str, Any] | None:
        row = self.execute("SELECT * FROM meta WHERE id = 1").fetchone()
        if row is None:
            return None
        data = _row_dict(row)
        data["stages"] = _json_load(data.pop("stages_json"), {})
        return data

    def upsert_resident(self, profile: dict[str, Any]) -> None:
        full_name = str(profile.get("full_name") or profile.get("display_name") or profile["resident_id"])
        form = profile.get("form_of_address") or profile.get("display_name")
        birth = profile.get("birth_date")
        if not birth:
            age = profile.get("age")
            birth = f"{2026 - int(age)}-01-01" if age not in {None, ""} else None
        if not birth:
            raise ValueError(f"resident {profile.get('resident_id')} missing birth_date")
        self.execute(
            """
            INSERT INTO residents (
              resident_id, full_name, sex, birth_date, admission_date, room, bed,
              form_of_address, mobility, preferences_json, usual_json, care_plan_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(resident_id) DO UPDATE SET
              full_name=excluded.full_name,
              sex=excluded.sex,
              birth_date=excluded.birth_date,
              admission_date=excluded.admission_date,
              room=excluded.room,
              bed=excluded.bed,
              form_of_address=excluded.form_of_address,
              mobility=excluded.mobility,
              preferences_json=excluded.preferences_json,
              usual_json=excluded.usual_json,
              care_plan_json=excluded.care_plan_json
            """,
            (
                profile["resident_id"],
                full_name,
                profile.get("sex") or profile.get("gender"),
                str(birth)[:10],
                profile.get("admission_date"),
                profile.get("room"),
                str(profile["bed"]) if profile.get("bed") is not None else None,
                form,
                profile.get("mobility"),
                _json_dump(profile.get("preferences") or []),
                _json_dump(profile.get("usual") or {}),
                _json_dump(profile.get("care_plan") or []),
            ),
        )

    def replace_residents(self, profiles: list[dict[str, Any]]) -> None:
        keep = {row["resident_id"] for row in profiles}
        for row in self.execute("SELECT resident_id FROM residents").fetchall():
            if row["resident_id"] not in keep:
                self.execute("DELETE FROM residents WHERE resident_id = ?", (row["resident_id"],))
        for row in profiles:
            self.upsert_resident(row)

    def _resident_dict(self, row: sqlite3.Row, *, as_of: str = "2026-08-30") -> dict[str, Any]:
        data = _row_dict(row)
        profile = {
            "resident_id": data["resident_id"],
            "full_name": data["full_name"],
            "sex": data["sex"],
            "birth_date": data["birth_date"],
            "admission_date": data["admission_date"],
            "room": data["room"],
            "bed": data["bed"],
            "form_of_address": data["form_of_address"],
            "mobility": data["mobility"],
            "preferences": _json_load(data["preferences_json"], []),
            "usual": _json_load(data["usual_json"], {}),
            "care_plan": _json_load(data["care_plan_json"], []),
        }
        profile["display_name"] = profile["form_of_address"] or profile["full_name"]
        profile["age"] = age_years(profile["birth_date"], as_of)
        return profile

    def load_residents(self, *, as_of: str = "2026-08-30") -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM residents ORDER BY resident_id").fetchall()
        return [self._resident_dict(row, as_of=as_of) for row in rows]

    def upsert_intake(
        self,
        intake: dict[str, Any],
        *,
        resolve_status: str | None = None,
        unresolved_reason: str | None = None,
    ) -> None:
        status = resolve_status or intake.get("resolve_status") or "pending"
        reason = unresolved_reason if unresolved_reason is not None else intake.get("unresolved_reason")
        self.execute(
            """
            INSERT INTO intakes (
              observation_id, observed_at, caregiver_id, note, synthetic, interactive, resolve_status, unresolved_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(observation_id) DO UPDATE SET
              observed_at=excluded.observed_at,
              caregiver_id=excluded.caregiver_id,
              note=excluded.note,
              synthetic=excluded.synthetic,
              interactive=excluded.interactive,
              resolve_status=excluded.resolve_status,
              unresolved_reason=excluded.unresolved_reason
            """,
            (
                intake["observation_id"],
                intake["observed_at"],
                intake.get("caregiver_id"),
                intake["note"],
                _bool_int(intake.get("synthetic")),
                _bool_int(intake.get("interactive")),
                status,
                reason,
            ),
        )

    def replace_mentions(self, observation_id: str, mentions: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM intake_mentions WHERE observation_id = ?", (observation_id,))
        for mention in mentions:
            self.execute(
                """
                INSERT INTO intake_mentions (
                  observation_id, resident_id, display_name, source_excerpt, note_slice, confidence
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    observation_id,
                    mention["resident_id"],
                    mention.get("display_name"),
                    mention.get("source_excerpt"),
                    mention.get("note_slice"),
                    mention.get("confidence"),
                ),
            )

    def replace_intakes(self, intakes: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM intake_mentions")
        self.execute("DELETE FROM intakes")
        for row in intakes:
            self.upsert_intake(row, resolve_status=row.get("resolve_status") or "pending")

    def load_intakes(self) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM intakes ORDER BY observed_at, observation_id").fetchall()
        mentions = self.execute("SELECT * FROM intake_mentions").fetchall()
        by_obs: dict[str, list[dict[str, Any]]] = {}
        for mention in mentions:
            by_obs.setdefault(mention["observation_id"], []).append(_row_dict(mention))
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["synthetic"] = bool(item["synthetic"])
            item["interactive"] = bool(item["interactive"])
            item["mentions"] = by_obs.get(item["observation_id"], [])
            out.append(item)
        return out

    def load_unresolved_mentions(self) -> list[dict[str, Any]]:
        rows = self.execute(
            "SELECT observation_id, observed_at, note, unresolved_reason AS reason FROM intakes WHERE resolve_status = 'unresolved'"
        ).fetchall()
        return [_row_dict(row) for row in rows]

    def replace_links(self, src_kind: str, src_id: str, rel: str, dst_kind: str, dst_ids: list[str] | None) -> None:
        self.execute(
            "DELETE FROM evidence_link WHERE src_kind = ? AND src_id = ? AND rel = ? AND dst_kind = ?",
            (src_kind, src_id, rel, dst_kind),
        )
        for dst_id in dst_ids or []:
            if not dst_id:
                continue
            self.execute(
                "INSERT OR IGNORE INTO evidence_link (src_kind, src_id, rel, dst_kind, dst_id) VALUES (?, ?, ?, ?, ?)",
                (src_kind, src_id, rel, dst_kind, str(dst_id)),
            )

    def link_ids(self, src_kind: str, src_id: str, rel: str, dst_kind: str) -> list[str]:
        rows = self.execute(
            "SELECT dst_id FROM evidence_link WHERE src_kind = ? AND src_id = ? AND rel = ? AND dst_kind = ? ORDER BY dst_id",
            (src_kind, src_id, rel, dst_kind),
        ).fetchall()
        return [row["dst_id"] for row in rows]

    def _all_links(self, src_kind: str, rel: str, dst_kind: str) -> dict[str, list[str]]:
        rows = self.execute(
            "SELECT src_id, dst_id FROM evidence_link WHERE src_kind = ? AND rel = ? AND dst_kind = ? ORDER BY src_id, dst_id",
            (src_kind, rel, dst_kind),
        ).fetchall()
        grouped: dict[str, list[str]] = {}
        for row in rows:
            grouped.setdefault(row["src_id"], []).append(row["dst_id"])
        return grouped

    def upsert_event(self, event: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO events (
              memory_id, resident_id, category, predicate, value, occurred_at,
              source_excerpt, importance, confidence, polarity, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(memory_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              category=excluded.category,
              predicate=excluded.predicate,
              value=excluded.value,
              occurred_at=excluded.occurred_at,
              source_excerpt=excluded.source_excerpt,
              importance=excluded.importance,
              confidence=excluded.confidence,
              polarity=excluded.polarity,
              status=excluded.status
            """,
            (
                event["memory_id"],
                event["resident_id"],
                event.get("category") or "context",
                event.get("predicate") or "",
                event.get("value") or "",
                event["occurred_at"],
                event.get("source_excerpt") or "",
                event.get("importance"),
                event.get("confidence"),
                event.get("polarity"),
                event.get("status") or "active",
            ),
        )
        self.replace_links("event", event["memory_id"], "source", "intake", event.get("source_observation_ids") or [])

    def load_events(self) -> list[dict[str, Any]]:
        sources = self._all_links("event", "source", "intake")
        rows = self.execute("SELECT * FROM events ORDER BY occurred_at, memory_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["kind"] = "event"
            item["source_observation_ids"] = sources.get(item["memory_id"], [])
            out.append(item)
        return out

    def upsert_daily_state(self, state: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO daily_states (state_id, resident_id, date, summary_text) VALUES (?, ?, ?, ?)
            ON CONFLICT(state_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              date=excluded.date,
              summary_text=excluded.summary_text
            """,
            (state["state_id"], state["resident_id"], state["date"], state.get("summary_text")),
        )
        self.execute("DELETE FROM daily_state_signals WHERE state_id = ?", (state["state_id"],))
        for signal in state.get("signals") or []:
            polarity = signal.get("polarity")
            if polarity in {None, "neutral"}:
                continue
            self.execute(
                """
                INSERT OR REPLACE INTO daily_state_signals (state_id, dimension, polarity)
                VALUES (?, ?, ?)
                """,
                (state["state_id"], signal.get("dimension"), polarity),
            )
        self.replace_links("daily_state", state["state_id"], "member_event", "event", state.get("event_ids") or [])
        self.replace_links("daily_state", state["state_id"], "member_intake", "intake", state.get("observation_ids") or [])

    def replace_daily_states(self, states: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM daily_state_signals")
        self.execute("DELETE FROM evidence_link WHERE src_kind = 'daily_state'")
        self.execute("DELETE FROM daily_states")
        for state in states:
            self.upsert_daily_state(state)

    def load_daily_states(self) -> list[dict[str, Any]]:
        events = self._all_links("daily_state", "member_event", "event")
        intakes = self._all_links("daily_state", "member_intake", "intake")
        signal_rows = self.execute("SELECT * FROM daily_state_signals ORDER BY state_id, dimension, polarity").fetchall()
        signals_by: dict[str, list[dict[str, Any]]] = {}
        events_by_id = {row["memory_id"]: _row_dict(row) for row in self.execute("SELECT memory_id, polarity FROM events").fetchall()}
        for row in signal_rows:
            state_id = row["state_id"]
            event_ids = [
                eid
                for eid in events.get(state_id, [])
                if str((events_by_id.get(eid) or {}).get("polarity") or "") == row["polarity"]
            ]
            signals_by.setdefault(state_id, []).append(
                {"dimension": row["dimension"], "polarity": row["polarity"], "event_ids": event_ids}
            )
        rows = self.execute("SELECT * FROM daily_states ORDER BY date, resident_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["event_ids"] = events.get(item["state_id"], [])
            item["observation_ids"] = intakes.get(item["state_id"], [])
            item["signals"] = signals_by.get(item["state_id"], [])
            out.append(item)
        return out

    def upsert_fact_cluster(self, cluster: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO fact_clusters (
              cluster_id, resident_id, category, predicate, value, normalized_predicate, normalized_value,
              first_date, last_date, dates_json, support_count, status, role, fact_id, absorbed_into, llm_generated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cluster_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              category=excluded.category,
              predicate=excluded.predicate,
              value=excluded.value,
              normalized_predicate=excluded.normalized_predicate,
              normalized_value=excluded.normalized_value,
              first_date=excluded.first_date,
              last_date=excluded.last_date,
              dates_json=excluded.dates_json,
              support_count=excluded.support_count,
              status=excluded.status,
              role=excluded.role,
              fact_id=excluded.fact_id,
              absorbed_into=excluded.absorbed_into,
              llm_generated=excluded.llm_generated
            """,
            (
                cluster["cluster_id"],
                cluster["resident_id"],
                cluster.get("category"),
                cluster.get("predicate") or "",
                cluster.get("value") or "",
                cluster.get("normalized_predicate"),
                cluster.get("normalized_value"),
                cluster.get("first_date"),
                cluster.get("last_date"),
                _json_dump(cluster.get("dates") or []),
                int(cluster.get("support_count") or 0),
                cluster.get("status") or "active",
                cluster.get("role") or "none",
                cluster.get("fact_id"),
                cluster.get("absorbed_into"),
                _bool_int(cluster.get("llm_generated")),
            ),
        )
        self.replace_links("fact_cluster", cluster["cluster_id"], "member_event", "event", cluster.get("event_ids") or [])
        self.replace_links("fact_cluster", cluster["cluster_id"], "member_intake", "intake", cluster.get("observation_ids") or [])

    def load_fact_clusters(self) -> list[dict[str, Any]]:
        events = self._all_links("fact_cluster", "member_event", "event")
        intakes = self._all_links("fact_cluster", "member_intake", "intake")
        rows = self.execute("SELECT * FROM fact_clusters ORDER BY cluster_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["dates"] = _json_load(item.pop("dates_json"), [])
            item["event_ids"] = events.get(item["cluster_id"], [])
            item["observation_ids"] = intakes.get(item["cluster_id"], [])
            item["llm_generated"] = bool(item["llm_generated"])
            out.append(item)
        return out

    def upsert_fact(self, fact: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO facts (
              memory_id, resident_id, predicate, value, fact_type, valid_from, valid_to,
              support_count, confidence, relation, status, as_of, cluster_id, topic_key, supersedes, review_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(memory_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              predicate=excluded.predicate,
              value=excluded.value,
              fact_type=excluded.fact_type,
              valid_from=excluded.valid_from,
              valid_to=excluded.valid_to,
              support_count=excluded.support_count,
              confidence=excluded.confidence,
              relation=excluded.relation,
              status=excluded.status,
              as_of=excluded.as_of,
              cluster_id=excluded.cluster_id,
              topic_key=excluded.topic_key,
              supersedes=excluded.supersedes,
              review_status=excluded.review_status
            """,
            (
                fact["memory_id"],
                fact["resident_id"],
                fact.get("predicate") or "",
                fact.get("value") or "",
                fact.get("fact_type") or "baseline_context",
                fact.get("valid_from") or "",
                fact.get("valid_to"),
                fact.get("support_count"),
                fact.get("confidence"),
                fact.get("relation"),
                fact.get("status") or "candidate",
                fact.get("as_of"),
                fact.get("cluster_id"),
                fact.get("topic_key") or fact.get("predicate") or "",
                fact.get("supersedes"),
                fact.get("review_status"),
            ),
        )
        self.replace_links("fact", fact["memory_id"], "evidence_event", "event", fact.get("evidence_event_ids") or [])
        self.replace_links("fact", fact["memory_id"], "source", "intake", fact.get("evidence_observation_ids") or [])

    def replace_facts_and_clusters(self, facts: list[dict[str, Any]], clusters: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM evidence_link WHERE src_kind IN ('fact', 'fact_cluster')")
        self.execute("DELETE FROM facts")
        self.execute("DELETE FROM fact_clusters")
        for cluster in clusters:
            self.upsert_fact_cluster(cluster)
        for fact in facts:
            self.upsert_fact(fact)

    def load_facts(self) -> list[dict[str, Any]]:
        events = self._all_links("fact", "evidence_event", "event")
        intakes = self._all_links("fact", "source", "intake")
        rows = self.execute("SELECT * FROM facts ORDER BY as_of, memory_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["kind"] = "fact"
            item["subject"] = item["resident_id"]
            item["evidence_event_ids"] = events.get(item["memory_id"], [])
            item["evidence_observation_ids"] = intakes.get(item["memory_id"], [])
            out.append(item)
        return out

    def upsert_trend_cluster(self, cluster: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO trend_clusters (
              cluster_id, resident_id, dimension, direction, first_date, last_date, dates_json,
              support_count, status, role, trend_id, llm_generated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cluster_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              dimension=excluded.dimension,
              direction=excluded.direction,
              first_date=excluded.first_date,
              last_date=excluded.last_date,
              dates_json=excluded.dates_json,
              support_count=excluded.support_count,
              status=excluded.status,
              role=excluded.role,
              trend_id=excluded.trend_id,
              llm_generated=excluded.llm_generated
            """,
            (
                cluster["cluster_id"],
                cluster["resident_id"],
                cluster.get("dimension") or "",
                cluster.get("direction") or "",
                cluster.get("first_date"),
                cluster.get("last_date"),
                _json_dump(cluster.get("dates") or []),
                int(cluster.get("support_count") or 0),
                cluster.get("status") or "active",
                cluster.get("role") or "none",
                cluster.get("trend_id"),
                _bool_int(cluster.get("llm_generated")),
            ),
        )
        self.replace_links("trend_cluster", cluster["cluster_id"], "member_state", "daily_state", cluster.get("state_ids") or [])
        self.replace_links("trend_cluster", cluster["cluster_id"], "member_event", "event", cluster.get("event_ids") or [])

    def load_trend_clusters(self) -> list[dict[str, Any]]:
        states = self._all_links("trend_cluster", "member_state", "daily_state")
        events = self._all_links("trend_cluster", "member_event", "event")
        rows = self.execute("SELECT * FROM trend_clusters ORDER BY cluster_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["dates"] = _json_load(item.pop("dates_json"), [])
            item["state_ids"] = states.get(item["cluster_id"], [])
            item["event_ids"] = events.get(item["cluster_id"], [])
            item["llm_generated"] = bool(item["llm_generated"])
            out.append(item)
        return out

    def upsert_trend(self, trend: dict[str, Any]) -> None:
        content = trend.get("content") or trend.get("explanation")
        self.execute(
            """
            INSERT INTO trends (
              memory_id, resident_id, dimension, direction, window_start, window_end, detected_on,
              severity, status, content, confidence, algorithm_version, review_status, cluster_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(memory_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              dimension=excluded.dimension,
              direction=excluded.direction,
              window_start=excluded.window_start,
              window_end=excluded.window_end,
              detected_on=excluded.detected_on,
              severity=excluded.severity,
              status=excluded.status,
              content=excluded.content,
              confidence=excluded.confidence,
              algorithm_version=excluded.algorithm_version,
              review_status=excluded.review_status,
              cluster_id=excluded.cluster_id
            """,
            (
                trend["memory_id"],
                trend["resident_id"],
                trend.get("dimension") or "",
                trend.get("direction") or "",
                trend.get("window_start") or "",
                trend.get("window_end") or "",
                trend.get("detected_on") or "",
                trend.get("severity"),
                trend.get("status") or "candidate",
                content,
                trend.get("confidence"),
                trend.get("algorithm_version"),
                trend.get("review_status"),
                trend.get("cluster_id"),
            ),
        )
        event_ids = trend.get("evidence_event_ids") or trend.get("evidence_memory_ids") or []
        self.replace_links("trend", trend["memory_id"], "evidence_event", "event", event_ids)
        self.replace_links("trend", trend["memory_id"], "evidence_state", "daily_state", trend.get("evidence_state_ids") or [])

    def replace_trends_and_clusters(self, trends: list[dict[str, Any]], clusters: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM evidence_link WHERE src_kind IN ('trend', 'trend_cluster')")
        self.execute("DELETE FROM trends")
        self.execute("DELETE FROM trend_clusters")
        for cluster in clusters:
            self.upsert_trend_cluster(cluster)
        for trend in trends:
            self.upsert_trend(trend)

    def load_trends(self) -> list[dict[str, Any]]:
        events = self._all_links("trend", "evidence_event", "event")
        states = self._all_links("trend", "evidence_state", "daily_state")
        rows = self.execute("SELECT * FROM trends ORDER BY detected_on, memory_id").fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["kind"] = "trend"
            item["evidence_memory_ids"] = events.get(item["memory_id"], [])
            item["evidence_event_ids"] = events.get(item["memory_id"], [])
            item["evidence_state_ids"] = states.get(item["memory_id"], [])
            out.append(item)
        return out

    def upsert_follow_up(self, task: dict[str, Any]) -> None:
        self.execute(
            """
            INSERT INTO follow_ups (
              follow_up_id, resident_id, title, priority, question_to_confirm, suggested_action,
              due_date, created_at, closed_at, status, review_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(follow_up_id) DO UPDATE SET
              resident_id=excluded.resident_id,
              title=excluded.title,
              priority=excluded.priority,
              question_to_confirm=excluded.question_to_confirm,
              suggested_action=excluded.suggested_action,
              due_date=excluded.due_date,
              created_at=excluded.created_at,
              closed_at=excluded.closed_at,
              status=excluded.status,
              review_status=excluded.review_status
            """,
            (
                task["follow_up_id"],
                task["resident_id"],
                task.get("title") or "",
                task.get("priority") or "low",
                task.get("question_to_confirm"),
                task.get("suggested_action"),
                task.get("due_date"),
                task.get("created_at") or "",
                task.get("closed_at"),
                task.get("status") or "pending_review",
                task.get("review_status"),
            ),
        )
        trigger_ids = task.get("trigger_memory_ids") or []
        self.execute(
            "DELETE FROM evidence_link WHERE src_kind = 'follow_up' AND src_id = ? AND rel = 'trigger'",
            (task["follow_up_id"],),
        )
        for memory_id in trigger_ids:
            self.execute(
                "INSERT OR IGNORE INTO evidence_link (src_kind, src_id, rel, dst_kind, dst_id) VALUES (?, ?, 'trigger', ?, ?)",
                ("follow_up", task["follow_up_id"], self._dst_kind_for_biz_id(str(memory_id)), str(memory_id)),
            )

    def replace_follow_ups(self, tasks: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM evidence_link WHERE src_kind = 'follow_up'")
        self.execute("DELETE FROM follow_ups")
        for task in tasks:
            self.upsert_follow_up(task)

    def load_follow_ups(self) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM follow_ups ORDER BY created_at, follow_up_id").fetchall()
        links = self.execute(
            "SELECT src_id, dst_id FROM evidence_link WHERE src_kind = 'follow_up' AND rel = 'trigger' ORDER BY src_id, dst_id"
        ).fetchall()
        triggers: dict[str, list[str]] = {}
        for row in links:
            triggers.setdefault(row["src_id"], []).append(row["dst_id"])
        out: list[dict[str, Any]] = []
        for row in rows:
            item = _row_dict(row)
            item["trigger_memory_ids"] = triggers.get(item["follow_up_id"], [])
            out.append(item)
        return out

    def replace_errors(self, stage: str, errors: list[dict[str, Any]]) -> None:
        self.execute("DELETE FROM errors WHERE stage = ?", (stage,))
        for index, payload in enumerate(errors, start=1):
            self.execute(
                "INSERT INTO errors (stage, seq, payload_json) VALUES (?, ?, ?)",
                (stage, index, _json_dump(payload) or "{}"),
            )

    def load_errors(self, stage: str | None = None) -> list[dict[str, Any]]:
        if stage:
            rows = self.execute("SELECT * FROM errors WHERE stage = ? ORDER BY seq", (stage,)).fetchall()
        else:
            rows = self.execute("SELECT * FROM errors ORDER BY stage, seq").fetchall()
        return [{"stage": row["stage"], "seq": row["seq"], **_json_load(row["payload_json"], {})} for row in rows]

    def load_memory(self, *, as_of: str = "2026-08-30") -> dict[str, Any]:
        return {
            "profiles": self.load_residents(as_of=as_of),
            "intakes": self.load_intakes(),
            "events": self.load_events(),
            "daily_states": self.load_daily_states(),
            "facts": self.load_facts(),
            "fact_clusters": self.load_fact_clusters(),
            "trends": self.load_trends(),
            "trend_clusters": self.load_trend_clusters(),
            "follow_ups": self.load_follow_ups(),
            "unresolved_mentions": self.load_unresolved_mentions(),
            "meta": self.load_meta(),
        }

    def export_jsonl(self, run_dir: Path) -> dict[str, Path]:
        from carememory.run_store import export_jsonl as dump

        memory = self.load_memory()
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        return dump(
            run_dir,
            {
                "llm_events.jsonl": memory["events"],
                "daily_states.jsonl": memory["daily_states"],
                "llm_facts.jsonl": memory["facts"],
                "llm_fact_clusters.jsonl": memory["fact_clusters"],
                "llm_trends.jsonl": memory["trends"],
                "llm_trend_clusters.jsonl": memory["trend_clusters"],
                "llm_follow_ups.json": memory["follow_ups"],
                "llm_unresolved_mentions.jsonl": memory["unresolved_mentions"],
            },
        )
