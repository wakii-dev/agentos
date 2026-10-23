"""Chat-transcript store for the AI-native teams/new chat (T-1.3a).

Backs spec ``teams-new-ai-native-redesign`` R-02 (3-tier conversation memory,
tier 1: durable transcript) — one append-only row per chat turn in the
``team_chat_messages`` table (migration
``services/runtime/migrations/team_chat_messages.py``).

Production: PostgreSQL via psycopg (same connection pattern as
``teams_session_store``). Testing: in-memory fallback when ``AGENTOS_DB_URL``
is not a postgresql:// URL.

Every read is tenant-scoped — a cross-tenant lookup returns nothing, never
another tenant's transcript. ``analysis_snapshot`` is stored only on turns that
changed the analysis; ``get_snapshot`` backs the per-turn undo endpoint.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any
from uuid import uuid4

from services.time_utils import utc_now_iso

logger = logging.getLogger("agentos.api.teams_chat_store")

VALID_ROLES = ("user", "assistant", "tool")

# Hard ceiling on a single list page — the chat route asks for 50 (contract);
# the cap only guards against accidental unbounded reads.
_MAX_LIST_LIMIT = 200


def _is_postgres_url(url: str) -> bool:
    return bool(url) and url.startswith(("postgresql://", "postgres://"))


def _new_message_id() -> str:
    return f"tcm_{uuid4().hex[:12]}"


def _validate_append_args(session_id: str, tenant_id: str, role: str) -> None:
    """Uniform fail-fast validation for both backends (the Postgres CHECK would
    also reject a bad role, but as a driver error — raise ValueError instead so
    callers see one error shape regardless of backend)."""
    if not session_id:
        raise ValueError("session_id is required")
    if not tenant_id:
        raise ValueError("tenant_id is required")
    if role not in VALID_ROLES:
        raise ValueError(f"role must be one of {VALID_ROLES}, got {role!r}")


def _clamp_limit(limit: int) -> int:
    return max(1, min(int(limit), _MAX_LIST_LIMIT))


def _as_json_value(value: Any) -> Any:
    """Normalize a JSONB column value across backends: psycopg dict_row returns
    parsed dict/list; the sqlite Pg-like adapter returns the raw TEXT."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _as_ts_value(value: Any) -> Any:
    """Normalize ts: psycopg returns datetime → ISO string; the sqlite adapter
    and the in-memory backend already store ISO strings."""
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _public_message(row: dict[str, Any]) -> dict[str, Any]:
    """Project a backend row to the public message shape (lean: no
    analysis_snapshot payload — ``has_snapshot`` flags undo-able turns and
    ``get_snapshot`` fetches the blob on demand)."""
    return {
        "id": row["id"],
        "turn_id": row.get("turn_id"),
        "role": row["role"],
        "content": row.get("content"),
        "phase": row.get("phase"),
        "tool_calls": _as_json_value(row.get("tool_calls")),
        "has_snapshot": bool(row.get("has_snapshot")),
        "ts": _as_ts_value(row.get("ts")),
    }


class InMemoryTeamsChatStore:
    """In-memory chat store for tests (no DB required). Mirrors the Postgres
    backend's behavior exactly so routes are backend-agnostic."""

    def __init__(self) -> None:
        self._messages: list[dict[str, Any]] = []
        self._seq = 0

    def append_message(
        self,
        session_id: str,
        tenant_id: str,
        role: str,
        content: str,
        phase: str | None,
        turn_id: str | None,
        tool_calls: list[dict[str, Any]] | None = None,
        analysis_snapshot: dict[str, Any] | None = None,
    ) -> str:
        _validate_append_args(session_id, tenant_id, role)
        self._seq += 1
        message_id = _new_message_id()
        self._messages.append({
            "id": message_id,
            "session_id": session_id,
            "tenant_id": tenant_id,
            "turn_id": turn_id,
            "role": role,
            "content": content,
            "phase": phase,
            "tool_calls": tool_calls,
            "analysis_snapshot": analysis_snapshot,
            "ts": utc_now_iso(),
            # Monotonic insertion order — the in-memory ts can tie at clock
            # resolution; _seq keeps ordering deterministic (private field).
            "_seq": self._seq,
        })
        return message_id

    def list_messages(self, session_id: str, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """The ``limit`` MOST RECENT messages of the session, returned in
        ascending ts order (oldest of the window first — ready to render).
        Tenant-scoped: a cross-tenant session_id yields []."""
        limit = _clamp_limit(limit)
        matched = [
            m for m in self._messages
            if m["session_id"] == session_id and m["tenant_id"] == tenant_id
        ]
        matched.sort(key=lambda m: m["_seq"])
        window = matched[-limit:]
        return [
            _public_message({**m, "has_snapshot": m.get("analysis_snapshot") is not None})
            for m in window
        ]

    def get_snapshot(self, session_id: str, tenant_id: str, turn_id: str) -> dict[str, Any] | None:
        """The analysis snapshot recorded on ``turn_id`` (latest row of that
        turn carrying one), or None. Tenant-scoped."""
        if not turn_id:
            return None
        candidates = [
            m for m in self._messages
            if m["session_id"] == session_id
            and m["tenant_id"] == tenant_id
            and m["turn_id"] == turn_id
            and m.get("analysis_snapshot") is not None
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda m: m["_seq"])["analysis_snapshot"]

    def _reset(self) -> None:
        self._messages.clear()
        self._seq = 0


def _chat_turn_event(conn: Any, session_id: str, tenant_id: str, role: str, content: str,
                     phase: str | None, turn_id: str,
                     tool_calls: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Spec teach-recorded-workflow-e2e D-13 (T-6): the transcript row and its
    ``chat_turn`` event commit together, so the other door replays every turn — with
    the chat card the row carries (``tool_calls[i].card``, e.g. ``run_result``), so the
    other door draws it live, not only on reload. ``tool`` rows are internal (not a
    ``TeachChatTurnPayload`` role). A row for a session that has no ``team_sessions``
    row has no stream to feed (``None``)."""
    if role not in ("user", "assistant"):
        return None
    from services.runtime import teach_events

    door = "server" if role == "assistant" else teach_events.current_door()
    payload = {"turn_id": turn_id, "role": role, "content": content, "phase": phase}
    cards = [c["card"] for c in (tool_calls or [])
             if isinstance(c, dict) and isinstance(c.get("card"), dict)]
    if cards:
        payload["card"] = cards[-1]
    return teach_events.append_in_tx(
        conn, session_id=session_id, kind="chat_turn", tenant_id=tenant_id, door=door,
        payload=payload, missing_ok=True)


class TeamsChatStore:
    """PostgreSQL-backed chat store (table ``team_chat_messages``)."""

    def __init__(self, db_url: str | None = None) -> None:
        if not db_url:
            from services.api.config import get_db_url
            db_url = get_db_url()
        self._dsn = db_url

    def _conn(self):
        """Scoped connection via the canonical pool (TD-0274); dict rows, commit on exit."""
        from services.runtime.db_pool import pooled_connection
        return pooled_connection(self._dsn)

    def append_message(
        self,
        session_id: str,
        tenant_id: str,
        role: str,
        content: str,
        phase: str | None,
        turn_id: str | None,
        tool_calls: list[dict[str, Any]] | None = None,
        analysis_snapshot: dict[str, Any] | None = None,
    ) -> str:
        from psycopg.types.json import Json
        _validate_append_args(session_id, tenant_id, role)
        message_id = _new_message_id()
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO team_chat_messages "
                    "(id, session_id, tenant_id, turn_id, role, content, phase, "
                    " tool_calls, analysis_snapshot, ts) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now())",
                    (
                        message_id,
                        session_id,
                        tenant_id,
                        turn_id,
                        role,
                        content,
                        phase,
                        Json(tool_calls) if tool_calls is not None else None,
                        Json(analysis_snapshot) if analysis_snapshot is not None else None,
                    ),
                )
            event = _chat_turn_event(conn, session_id, tenant_id, role, content, phase,
                                     turn_id or message_id, tool_calls)
            conn.commit()
        from services.runtime import teach_events

        teach_events.publish(event)
        return message_id

    def list_messages(self, session_id: str, tenant_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """The ``limit`` MOST RECENT messages of the session in ascending ts
        order. Window = ORDER BY ts DESC LIMIT n, then reversed (id is the
        deterministic tiebreak for same-timestamp rows). Tenant predicate on
        the query itself — cross-tenant reads return []."""
        limit = _clamp_limit(limit)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, turn_id, role, content, phase, tool_calls, "
                    "       (analysis_snapshot IS NOT NULL) AS has_snapshot, ts "
                    "FROM team_chat_messages "
                    "WHERE session_id = %s AND tenant_id = %s "
                    "ORDER BY ts DESC, id DESC LIMIT %s",
                    (session_id, tenant_id, limit),
                )
                rows = cur.fetchall()
        rows.reverse()
        return [_public_message(r) for r in rows]

    def get_snapshot(self, session_id: str, tenant_id: str, turn_id: str) -> dict[str, Any] | None:
        """The analysis snapshot recorded on ``turn_id``, or None. Tenant-scoped."""
        if not turn_id:
            return None
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT analysis_snapshot FROM team_chat_messages "
                    "WHERE session_id = %s AND tenant_id = %s AND turn_id = %s "
                    "AND analysis_snapshot IS NOT NULL "
                    "ORDER BY ts DESC, id DESC LIMIT 1",
                    (session_id, tenant_id, turn_id),
                )
                row = cur.fetchone()
        if row is None:
            return None
        return _as_json_value(row["analysis_snapshot"])

    def _reset(self) -> None:
        """Test helper — clear all messages."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM team_chat_messages")
            conn.commit()


# Module singleton — resolved lazily like teams_session_store.
_store: TeamsChatStore | InMemoryTeamsChatStore | None = None


def get_teams_chat_store() -> TeamsChatStore | InMemoryTeamsChatStore:
    global _store
    if _store is None:
        from services.api.config import get_db_url
        db_url = get_db_url()
        if _is_postgres_url(db_url):
            _store = TeamsChatStore(db_url)
        else:
            _store = InMemoryTeamsChatStore()
    return _store


def reset_store() -> None:
    """Test helper — drop the singleton (re-resolved fresh on next use)."""
    global _store
    _store = None
