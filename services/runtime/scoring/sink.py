"""D6 (sink side) — persist ScoreRows to the generic ``qa_scores`` Postgres table.

A dual-backend sink mirroring the runtime store pattern (``_store_base``):
  * ``PgScoreSink`` — writes to ``qa_scores`` via the shared pooled connection with a
    PARAMETERISED, IDEMPOTENT upsert (``INSERT … ON CONFLICT (run_id, conversation_id)
    DO UPDATE``) so re-running a scoring run overwrites, never duplicates. ``per_step``
    is a JSONB column written via ``psycopg.types.json.Jsonb`` (no SQL string-building).
  * ``MemoryScoreSink`` — an in-process list backend for unit tests and the no-PG
    local E2E path (Postgres-only rule still holds for the real deploy; this is the
    test-mode fallback exactly like ``select_backend``).

``make_sink(cfg, *, dsn)`` picks the backend from the OutputConfig (``sink`` = ``pg``
| ``memory``); a ``pg`` sink with no Postgres DSN in TEST mode degrades to memory (so
pure-logic tests need no DB), and FAILS LOUD outside test mode.
"""
from __future__ import annotations

import logging
from typing import Any

from .report import OutputConfig, ScoreRow

logger = logging.getLogger("agentops.scoring.sink")

# Idempotency key for a score row: one canonical row per (run_id, conversation_id).
_CONFLICT_COLS = ("run_id", "conversation_id")
# Column write order — matches the qa_scores DDL (services/runtime/migrations/qa_scores.py).
_INSERT_COLS = (
    "run_id", "conversation_id", "rubric_id", "intent", "total", "max_total",
    "per_step", "critical_pct", "owner", "group_key", "model",
)


class ScoreSink:
    """Sink contract: ``write(rows) -> int`` (rows persisted) + ``read(run_id) -> list``."""

    def write(self, rows: list[ScoreRow]) -> int:  # pragma: no cover - interface
        raise NotImplementedError

    def read(self, run_id: str) -> list[dict[str, Any]]:  # pragma: no cover - interface
        raise NotImplementedError


class MemoryScoreSink(ScoreSink):
    """In-process sink (test / no-PG local E2E). Idempotent on (run_id, conversation_id)."""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], ScoreRow] = {}

    def write(self, rows: list[ScoreRow]) -> int:
        for r in rows:
            self._rows[(r.run_id, r.conversation_id)] = r
        return len(rows)

    def read(self, run_id: str) -> list[dict[str, Any]]:
        return [r.as_dict() for (rid, _cid), r in self._rows.items() if rid == run_id]

    def all_rows(self) -> list[ScoreRow]:
        return list(self._rows.values())


class PgScoreSink(ScoreSink):
    """Postgres sink → ``qa_scores`` via the shared pooled connection. Parameterised,
    idempotent upsert; ``per_step`` written as JSONB."""

    def __init__(self, dsn: str, table: str = "qa_scores") -> None:
        self._dsn = dsn
        # table name is a code/config constant (never user input); guard it anyway so a
        # future config-driven table can't inject SQL through the identifier.
        if not table.replace("_", "").isalnum():
            raise ValueError(f"invalid qa_scores table name {table!r}")
        self._table = table

    def write(self, rows: list[ScoreRow]) -> int:
        if not rows:
            return 0
        from psycopg.types.json import Jsonb

        from services.runtime.db_pool import pooled_connection

        cols = ", ".join(_INSERT_COLS)
        placeholders = ", ".join(["%s"] * len(_INSERT_COLS))
        updates = ", ".join(
            f"{c} = EXCLUDED.{c}" for c in _INSERT_COLS if c not in _CONFLICT_COLS
        )
        sql = (
            f"INSERT INTO {self._table} ({cols}) VALUES ({placeholders}) "
            f"ON CONFLICT ({', '.join(_CONFLICT_COLS)}) DO UPDATE SET {updates}"
        )
        with pooled_connection(self._dsn) as conn:
            with conn.cursor() as cur:
                for r in rows:
                    cur.execute(sql, (
                        r.run_id, r.conversation_id, r.rubric_id, r.intent,
                        r.total, r.max_total, Jsonb(r.per_step), r.critical_pct,
                        r.owner, r.group_key, r.model,
                    ))
        logger.info("qa_scores: wrote %d row(s) run_id=%s", len(rows), rows[0].run_id)
        return len(rows)

    def read(self, run_id: str) -> list[dict[str, Any]]:
        from services.runtime.db_pool import pooled_connection

        cols = ", ".join(("conversation_id", *[c for c in _INSERT_COLS if c != "conversation_id"], "created_at"))
        with pooled_connection(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {cols} FROM {self._table} WHERE run_id = %s ORDER BY conversation_id",
                    (run_id,),
                )
                return [dict(row) for row in cur.fetchall()]


def make_sink(cfg: OutputConfig, *, dsn: str | None = None) -> ScoreSink:
    """Build the sink from the OutputConfig. ``memory`` → in-process. ``pg`` → Postgres
    when a DSN resolves (``dsn`` arg → ``config.get_db_url()``); in TEST mode a missing
    Postgres DSN degrades to memory (mirrors ``_store_base.select_backend``), else it
    FAILS LOUD (no silent ephemeral write in production)."""
    cfg.validate()
    if cfg.sink == "memory":
        return MemoryScoreSink()

    resolved = dsn
    if not resolved:
        from services.api.config import get_db_url

        resolved = get_db_url()
    if resolved and resolved.startswith(("postgresql://", "postgres://")):
        return PgScoreSink(resolved, table=cfg.table)

    from services.api.config import is_test_mode

    if is_test_mode():
        logger.warning("qa_scores sink: no Postgres DSN in test mode — using in-memory sink")
        return MemoryScoreSink()
    raise RuntimeError(
        "qa_scores sink=pg requires a postgresql:// DSN (AGENTOPS_DB_URL) outside test "
        f"mode — refusing to silently use an ephemeral in-memory sink. Got: {resolved!r}"
    )


__all__ = ["ScoreSink", "MemoryScoreSink", "PgScoreSink", "make_sink"]
