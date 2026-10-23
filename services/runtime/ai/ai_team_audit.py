"""AI Team Audit — runtime helpers.

DDL lives in services/runtime/migrations/ai_team_audit.py.
Re-exports apply_postgres for backward compat.

All events persisted to PostgreSQL ai_team_audit_events table.
"""
from __future__ import annotations

import importlib.util
import logging
import pathlib
from typing import Any
from uuid import uuid4

from psycopg.rows import dict_row, tuple_row
from psycopg.types.json import Json

from services.runtime.db_pool import direct_connect
from services.time_utils import utc_now_iso

logger = logging.getLogger("agentos.ai.ai_team_audit")

# Load DDL from migrations/ (not a Python package — use file-based import)
_migrations_path = pathlib.Path(__file__).resolve().parent.parent / "migrations" / "ai_team_audit.py"
_spec = importlib.util.spec_from_file_location("_ai_team_audit_ddl", _migrations_path)
_ddl_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ddl_mod)

POSTGRES_AI_TEAM_AUDIT = _ddl_mod.POSTGRES_AI_TEAM_AUDIT
apply_postgres = _ddl_mod.apply_postgres


def _get_dsn() -> str:
    from services.api.config import get_db_url
    return get_db_url()


def record_audit_event(
    *,
    tenant_id: str,
    session_id: str,
    user_id: str = "",
    action: str,
    phase: str = "",
    before_state: dict | None = None,
    after_state: dict | None = None,
    llm_request_id: str = "",
    token_usage: dict | None = None,
    db_conn: Any | None = None,
) -> str | None:
    """Record an audit event to PostgreSQL. Never raises — catches and logs errors.

    db_conn param kept for backward compat but ignored (always uses AGENTOS_DB_URL).
    Returns event ID on success, None on failure.
    """
    try:
        event_id = str(uuid4())
        now = utc_now_iso()

        with direct_connect(_get_dsn(), row_factory=tuple_row) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO ai_team_audit_events "
                    "(id, tenant_id, session_id, user_id, action, phase, before_state, after_state, llm_request_id, token_usage, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        event_id, tenant_id, session_id, user_id,
                        action, phase,
                        Json(before_state) if before_state else None,
                        Json(after_state) if after_state else None,
                        llm_request_id,
                        Json(token_usage) if token_usage else None,
                        now,
                    ),
                )
            conn.commit()
        return event_id
    except Exception as e:
        logger.warning("Failed to record audit event: %s", e)
        return None


def get_audit_events(tenant_id: str, session_id: str | None = None) -> list[dict]:
    """Query audit events from PostgreSQL."""
    try:
        with direct_connect(_get_dsn(), row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                if session_id:
                    cur.execute(
                        "SELECT * FROM ai_team_audit_events WHERE tenant_id = %s AND session_id = %s ORDER BY created_at",
                        (tenant_id, session_id),
                    )
                else:
                    cur.execute(
                        "SELECT * FROM ai_team_audit_events WHERE tenant_id = %s ORDER BY created_at",
                        (tenant_id,),
                    )
                return cur.fetchall()
    except Exception as e:
        logger.warning("Failed to query audit events: %s", e)
        return []


def _reset_audit_events() -> None:
    """Test helper — truncate audit events."""
    try:
        with direct_connect(_get_dsn(), row_factory=tuple_row) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM ai_team_audit_events")
            conn.commit()
    except Exception:
        pass
