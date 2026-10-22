"""Teach-session event log — the write side of ``GET /teach/{id}/events`` (spec
teach-recorded-workflow-e2e R-1 / R-16, D-13). Table: ``migrations/teach_session_events.py``.

Harness mapping (rules §0): **Orchestration** + **Observability**. Portal and Cowork
open the SAME teach session; every write still goes through its existing REST route
and the store behind it, and THIS module turns each committed write into one ordered
event both doors replay. It is not a second bus: the live wake-up rides the existing
``sse_bus`` (local + Redis fan-out); the event itself is a Postgres row, so a reconnect
resumes from ``Last-Event-ID = seq`` and a missed wake-up costs latency, never an event.

Ordering (race-safe, gapless): the next ``seq`` is taken by bumping the session row's
``last_event_seq`` (``_teams_session_locked.claim_event_seq``, an UPDATE … RETURNING)
inside the CALLER's transaction. It holds the session row lock until commit, so two
writers on one session serialise there (Read Committed re-reads the committed counter
after the wait) — no ``max(seq)+1`` race, no retry loop, and a rolled-back write gives
its number back. The ``(teach_session_id, seq)`` primary key backstops it (fail loud).

Contract (``contracts/openapi/agentos-core.yaml`` ``TeachSessionEvent``):
``{seq, kind, at, door, payload}``; ``kind`` ∈ :data:`KINDS`; ``door`` ∈ :data:`DOORS`
or ``None``. Payloads are redacted HERE before they are stored (identity masking on
the free-text fields — ids and enums, including those inside a ``card``, are left
alone: :func:`_is_identifier_key`).

Writers call :func:`append_in_tx` on their own connection, then :func:`publish` the
returned event AFTER commit. Retention: :func:`purge_expired` (30 days), run every
pass of the API's housekeeping reaper (``services/api/devices_gc.py``, sweep
``teach_events_purged``); ``python -m services.runtime.teach_events`` runs it once by hand.
"""
from __future__ import annotations

import argparse
import logging
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger("agentos.runtime.teach_events")

#: ``TeachSessionEventKind`` — a closed vocabulary on the wire (the DB column is open).
KINDS: frozenset[str] = frozenset({
    "chat_turn", "draft_patch", "recording.saved", "test_replay.started", "test_replay.done",
})
#: Where the write came from (``server`` = Tím / background work).
DOORS: tuple[str, ...] = ("portal", "cowork", "server")
#: Doors a CLIENT may claim (``X-AgentOS-Door``); ``server`` is never client-asserted.
CLIENT_DOORS: tuple[str, ...] = ("portal", "cowork")
RETENTION_DAYS = 30
#: Upper bound of one replay read; a reader loops until it has caught up.
REPLAY_PAGE = 500
#: Payload keys holding user/assistant free text — the only ones redacted.
_FREE_TEXT_KEYS = ("content", "card")

_DOOR: ContextVar[str | None] = ContextVar("agentos_teach_door", default=None)


class TeachEventError(ValueError):
    """An event that cannot be recorded (unknown kind / door). Never swallowed."""


def topic(session_id: str) -> str:
    """``sse_bus`` topic of one session's wake-ups (not the legacy ``teams:`` topic)."""
    return f"teach_events:{session_id}"


def set_door(door: str | None) -> None:
    """Remember the request's door for the writes it triggers (contextvar, per request)."""
    _DOOR.set(door if door in DOORS else None)


def current_door() -> str | None:
    return _DOOR.get()


def _redact(payload: dict[str, Any], tenant_id: str) -> dict[str, Any]:
    """Identity-mask the free-text fields (regex layer, deterministic, no NER).

    Fail-SAFE: if redaction itself raises, the text is DROPPED (empty) rather than
    stored raw — the event still tells the other door that something changed."""
    keys = [k for k in _FREE_TEXT_KEYS if payload.get(k) is not None]
    if not keys:
        return payload
    out = dict(payload)
    try:
        from services.runtime.ai.chat_turn_redaction import TurnRedaction
        from services.runtime.ai.redactor import RedactionPolicy

        red = TurnRedaction(RedactionPolicy(domain="teach", feature="session_events",
                                            mask_identity=True, use_presidio_ner=False),
                            tenant_id)
        for key in keys:
            out[key] = _redact_value(red, out[key])
    except Exception:  # noqa: BLE001 — never persist raw text on a redaction fault
        logger.warning("teach_events: redaction failed; dropping free text", exc_info=True)
        for key in keys:
            out[key] = "" if isinstance(out[key], str) else None
    return out


def _is_identifier_key(key: Any) -> bool:
    """A code-owned id / enum field of a card (``card``, ``*_id``, ``*_key``,
    ``*status``): never free text, and a masked id breaks the reader that looks it up
    (e.g. the run-result download by ``object_key`` — review NE-6)."""
    name = str(key)
    return name == "card" or name.endswith(("_id", "_key", "status"))


def _redact_value(red: Any, value: Any) -> Any:
    """Mask the free text inside ``value``; identifier fields of nested objects stay."""
    if isinstance(value, str):
        return red.redact_text(value)
    if isinstance(value, dict):
        return {k: v if _is_identifier_key(k) else _redact_value(red, v)
                for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(red, v) for v in value]
    return value


def append_in_tx(conn: Any, *, session_id: str, kind: str, payload: dict[str, Any],
                 door: str | None = None, tenant_id: str | None = None,
                 missing_ok: bool = False) -> dict[str, Any] | None:
    """Append one event on ``conn`` (the caller's open transaction) → the event.

    ``tenant_id`` (when known) is part of the lock predicate, so a write can never
    land in another tenant's log. A session that does not exist (or is not in that
    tenant) raises ``KeyError`` — unless ``missing_ok``, for writers whose rows are
    not tied to a live session (then there is no stream anyone could read: ``None``).
    The caller commits, then calls :func:`publish`.
    """
    from psycopg.rows import dict_row
    from psycopg.types.json import Json

    if kind not in KINDS:
        raise TeachEventError(f"unknown teach event kind {kind!r}")
    if door is not None and door not in DOORS:
        raise TeachEventError(f"unknown teach event door {door!r}")
    from services.api._teams_session_locked import claim_event_seq

    claimed = claim_event_seq(conn, session_id, tenant_id)
    if claimed is None:
        if missing_ok:
            return None
        raise KeyError(f"teach session {session_id} not found")
    tenant, seq = claimed
    with conn.cursor(row_factory=dict_row) as cur:
        stored = _redact(dict(payload), tenant)
        cur.execute(
            "INSERT INTO teach_session_events (tenant_id, teach_session_id, seq, kind, door, "
            "payload) VALUES (%s, %s, %s, %s, %s, %s) RETURNING created_at",
            (tenant, session_id, seq, kind, door, Json(stored)))
        created_at = cur.fetchone()["created_at"]
    return {"seq": seq, "kind": kind, "at": _iso(created_at), "door": door,
            "payload": stored, "tenant_id": tenant, "session_id": session_id}


def publish(event: dict[str, Any] | None) -> None:
    """Wake every subscriber of the session (after commit). Best-effort by design:
    the event is already durable, so a lost wake-up only delays it until the
    reader's next poll — it is logged, never raised into the write path."""
    if not event:
        return
    try:
        from services.api.sse_bus import sse_bus

        sse_bus.publish_sync(topic(event["session_id"]), event["kind"],
                             {"seq": event["seq"]}, tenant=event.get("tenant_id"))
    except Exception:  # noqa: BLE001 — durable row exists; the reader polls
        logger.warning("teach_events: wake-up publish failed (session=%s seq=%s)",
                       event.get("session_id"), event.get("seq"), exc_info=True)


def append(dsn: str, *, session_id: str, kind: str, payload: dict[str, Any],
           door: str | None = None, tenant_id: str | None = None) -> dict[str, Any] | None:
    """Standalone writer (own transaction): append, commit, publish → the event."""
    from services.runtime.db_pool import pooled_connection

    with pooled_connection(dsn) as conn:
        event = append_in_tx(conn, session_id=session_id, kind=kind, payload=payload,
                             door=door, tenant_id=tenant_id)
        conn.commit()
    publish(event)
    return event


def list_since(dsn: str, *, session_id: str, tenant_id: str, after_seq: int,
               limit: int = REPLAY_PAGE) -> list[dict[str, Any]]:
    """Events of one session with ``seq > after_seq``, ascending (tenant-scoped)."""
    from services.runtime.db_pool import pooled_connection

    with pooled_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT seq, kind, door, payload, created_at FROM teach_session_events "
                "WHERE teach_session_id = %s AND tenant_id = %s AND seq > %s "
                "ORDER BY seq LIMIT %s", (session_id, tenant_id, int(after_seq), int(limit)))
            rows = cur.fetchall()
    return [{"seq": int(r["seq"]), "kind": r["kind"], "at": _iso(r["created_at"]),
             "door": r["door"], "payload": r["payload"] or {}} for r in rows]


def purge_expired(conn: Any, *, now: datetime | None = None,
                  retention_days: int = RETENTION_DAYS) -> int:
    """Delete events older than the retention window (every tenant) → rows deleted.
    ``last_event_seq`` is untouched, so a purged ``seq`` is never handed out again."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM teach_session_events WHERE created_at < %s", (cutoff,))
        deleted = int(cur.rowcount or 0)
    conn.commit()
    return deleted


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def main(argv: list[str] | None = None) -> int:
    """CLI / cron entrypoint for the 30-day retention sweep."""
    parser = argparse.ArgumentParser(description="Purge teach_session_events past retention.")
    parser.add_argument("--days", type=int, default=RETENTION_DAYS)
    args = parser.parse_args(argv)
    from services.api.config import get_db_url
    from services.runtime.db_pool import pooled_connection

    with pooled_connection(get_db_url()) as conn:
        deleted = purge_expired(conn, retention_days=args.days)
    logger.info("teach_session_events purge done: %d rows (retention=%dd)", deleted, args.days)
    return 0


__all__ = [
    "CLIENT_DOORS", "DOORS", "KINDS", "RETENTION_DAYS", "TeachEventError", "append",
    "append_in_tx", "current_door", "list_since", "publish", "purge_expired",
    "set_door", "topic",
]

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
