"""KB chatbot kill switch — the ONE reader / writer of ``kb_chat_switch`` (R-40, D-18).

Spec ``kb-doc-faq-lifecycle`` v2 (B OQ-9) · harness component **Governance** (a policy
gate in front of the answer) + **Observability** (log, audit, metrics).

**One enforcement point.** :func:`answering_state` is read by the KB answer gateway
(``ai.kb_answer.run_kb_turn`` → ``ai.kb_answer_stages.kill_switch_gate``) as the FIRST
step of every turn — before the guard, the cache and both answer tiers. Every channel
that answers a KB question reaches that gateway (:data:`KB_ANSWER_CHANNELS`, pinned by
``services/tests/test_kb_chat_switch_channels.py``), so no channel carries a copy of
this check.

**Fail-closed.** No row, or a read that fails, is treated as OFF: the turn gets the
pause notice and ``agentos_kb_chat_switch_errors_total{reason}`` counts why. The state
is read from the DB on EVERY turn (one primary-key read, no cache), so a change takes
effect at once on every pod and turning it back on can never be delayed by a stale
cache.

**Writes.** Turn off (reason + explicit confirmation), turn on (optional note; manual
only — there is no timer), edit the notice + contact. Each write checks ``row_version``
(409 on a stale screen), bumps it, appends ONE ``kb_chat_switch_log`` row and ONE
``audit_events`` row, all in the caller's transaction (land or roll back together).
Permission (``kb.config``) is the route's job (``api/routes_kb_chat_switch``).
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
from dataclasses import dataclass
from typing import Any

from services.runtime.migrations._kb_vocab import (
    CHAT_SWITCH_LOG_MESSAGE,
    CHAT_SWITCH_OFF,
    CHAT_SWITCH_ON,
)
from services.runtime.migrations.kb_doc_faq_lifecycle import NOTE_MAX_CHARS
from services.runtime.migrations.kb_lifecycle_v2 import DEFAULT_PAUSE_MESSAGE

logger = logging.getLogger("agentos.runtime.knowledge.kb_chat_switch")

#: Reason (off) / note (on, message) cap — the DB CHECKs' own bound (``kb_lifecycle_v2``).
REASON_MAX_CHARS = NOTE_MAX_CHARS
#: Notice + contact caps. The DB sets none; these bound what one admin form may store.
MESSAGE_MAX_CHARS = 2000
CONTACT_MAX_CHARS = 500
#: ``GET /kb/chat-switch/log`` page size (api-contract §3: default 50, clamp to 200).
LOG_DEFAULT_LIMIT = 50
LOG_MAX_LIMIT = 200

#: ``audit_events.event_type`` per action (one row per write, same transaction).
AUDIT_EVENTS = {
    CHAT_SWITCH_OFF: "kb.chat_switch.off",
    CHAT_SWITCH_ON: "kb.chat_switch.on",
    CHAT_SWITCH_LOG_MESSAGE: "kb.chat_switch.message",
}

#: ``agentos_kb_chat_paused_turns_total{surface}`` — the channels that reach the KB
#: answer gateway. ``SURFACE_PORTAL`` is ``run_kb_turn``'s default.
SURFACE_PORTAL = "portal"
SURFACE_COWORK = "cowork"
SURFACE_EVAL = "eval"
SURFACES = (SURFACE_PORTAL, SURFACE_COWORK, SURFACE_EVAL)

#: Every module that hands a turn to the gateway, by surface. A module that calls
#: ``run_kb_turn`` without being listed here turns the channel contract test red.
#: Intent cards ride the Portal channel: ``api._intent_chat.portal_turn`` returns
#: ``None`` for a ``kb:*`` pick and ``routes_kb_chat`` then runs the cascade.
KB_ANSWER_CHANNELS: dict[str, str] = {
    SURFACE_PORTAL: "services.api.routes_kb_chat",
    SURFACE_COWORK: "services.runtime.ai.surface_cowork",
    SURFACE_EVAL: "services.runtime.ai.eval.kb_golden_synth",
}

#: ``agentos_kb_chat_switch_errors_total{reason}`` — why a turn was paused fail-closed.
ERROR_MISSING_ROW = "missing_row"
ERROR_READ_FAILED = "read_failed"

_COLUMNS = "tenant_id, state, message, contact, reason, changed_by, changed_at, row_version"


class InvalidSwitchInput(ValueError):
    """A refused write body (422 ``VALIDATION_ERROR``); ``field`` names the input."""

    def __init__(self, field: str, message_vi: str) -> None:
        super().__init__(message_vi)
        self.field = field


class SwitchConflict(Exception):
    """A write the current row forbids (409). ``code`` is the envelope's ``error``."""

    def __init__(self, code: str, message_vi: str, *, state: str = "") -> None:
        super().__init__(message_vi)
        self.code = code
        self.state = state


class StaleVersion(Exception):
    """The row changed since the caller read it (409 ``STALE_VERSION``). Carries the
    same attributes as ``faq_lifecycle_store.StaleVersion`` so the one HTTP shaper
    (``api._kb_faq_http.stale_version``) answers both."""

    def __init__(self, *, expected: int, current: int, edited_by: str | None,
                 updated_at: Any) -> None:
        super().__init__(f"kb_chat_switch: row_version {expected} is stale (now {current})")
        self.expected = expected
        self.current = current
        self.edited_by = edited_by
        self.updated_at = updated_at


class InvalidLogCursor(ValueError):
    """A log cursor this server did not mint (400, never a silent page 1)."""


@dataclass(frozen=True)
class SwitchState:
    """One tenant's switch. ``seeded=False`` = no row: reported as OFF (fail-closed)
    with ``row_version=0`` — the version a first write must send."""

    tenant_id: str
    state: str
    message: str
    contact: str
    reason: str | None
    changed_by: str | None
    changed_at: Any
    row_version: int
    seeded: bool = True

    @property
    def answering(self) -> bool:
        return self.seeded and self.state == CHAT_SWITCH_ON

    def as_dict(self) -> dict[str, Any]:
        stamp = self.changed_at
        return {
            "state": self.state, "message": self.message,  # no tenant_id on the wire (R-21)
            "contact": self.contact, "reason": self.reason, "changed_by": self.changed_by,
            "changed_at": stamp.isoformat() if hasattr(stamp, "isoformat") else stamp,
            "row_version": self.row_version, "seeded": self.seeded,
        }


def _unseeded(tenant_id: str) -> SwitchState:
    return SwitchState(tenant_id=tenant_id, state=CHAT_SWITCH_OFF,
                       message=DEFAULT_PAUSE_MESSAGE, contact="", reason=None,
                       changed_by=None, changed_at=None, row_version=0, seeded=False)


def _from_row(row: Any) -> SwitchState:
    return SwitchState(
        tenant_id=str(row["tenant_id"]), state=str(row["state"]),
        message=str(row["message"]), contact=str(row["contact"] or ""),
        reason=row["reason"], changed_by=row["changed_by"], changed_at=row["changed_at"],
        row_version=int(row["row_version"]))


def _metrics() -> Any:
    from services.runtime.ai import metrics as ai_metrics

    return ai_metrics


def _observe(state: SwitchState) -> None:
    _metrics().KB_CHAT_SWITCH_STATE.labels(tenant=state.tenant_id).set(
        1 if state.answering else 0)


# ── reads ────────────────────────────────────────────────────────────────────


def read_state(conn: Any, tenant_id: str, *, for_update: bool = False) -> SwitchState:
    """The tenant's switch as stored; no row ⇒ the fail-closed OFF view. Raises on a
    DB error (the admin routes surface it); the answer path uses
    :func:`answering_state`."""
    if not tenant_id:
        raise ValueError("kb_chat_switch: tenant_id is required")
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_COLUMNS} FROM kb_chat_switch WHERE tenant_id = %s"
                    + (" FOR UPDATE" if for_update else ""), (tenant_id,))
        row = cur.fetchone()
    return _from_row(row) if row else _unseeded(tenant_id)


def answering_state(conn: Any, tenant_id: str) -> SwitchState:
    """The gateway's read: NEVER raises, fails CLOSED.

    A failed read rolls the connection back (the cascade must not inherit an aborted
    transaction) and is reported as OFF with the default notice. Either fail-closed
    reason is counted, so a paused chatbot nobody turned off is visible on a dashboard.
    """
    try:
        state = read_state(conn, tenant_id)
    except Exception as exc:  # noqa: BLE001 — fail CLOSED, metered + logged (D-18)
        _metrics().KB_CHAT_SWITCH_ERRORS.labels(reason=ERROR_READ_FAILED).inc()
        logger.error("kb chat switch for tenant %s unreadable — answering paused: %s",
                     tenant_id, exc)
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb chat switch: rollback after failed read failed", exc_info=True)
        state = _unseeded(tenant_id or "")
    else:
        if not state.seeded:
            _metrics().KB_CHAT_SWITCH_ERRORS.labels(reason=ERROR_MISSING_ROW).inc()
            logger.error("kb chat switch: no row for tenant %s — answering paused", tenant_id)
    _observe(state)
    return state


def notice(state: SwitchState) -> dict[str, str]:
    """What a paused channel shows: the editable notice and the contact (D-18)."""
    return {"state": state.state, "message": state.message, "contact": state.contact}


def record_paused(surface: str) -> None:
    """Count one turn the switch stopped, by channel (bounded label)."""
    label = surface if surface in SURFACES else "other"
    _metrics().KB_CHAT_PAUSED_TURNS.labels(surface=label).inc()


# ── writes ───────────────────────────────────────────────────────────────────


def seed_tenant(conn: Any, tenant_id: str) -> bool:
    """One ``on`` row for a NEW tenant (the migration's seed, for a tenant created after
    boot). Never resets an existing row. Caller commits — call it in the transaction
    that creates the tenant."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_chat_switch (tenant_id, state, message) "
                    "VALUES (%s, %s, %s) ON CONFLICT (tenant_id) DO NOTHING",
                    (tenant_id, CHAT_SWITCH_ON, DEFAULT_PAUSE_MESSAGE))
        return bool(cur.rowcount)


def _text(value: Any, field: str, *, cap: int, required: bool) -> str:
    text = " ".join(str(value or "").split()) if field != "message" \
        else str(value or "").strip()
    if required and not text:
        raise InvalidSwitchInput(field, "bắt buộc, không được để trống")
    if len(text) > cap:
        raise InvalidSwitchInput(field, f"tối đa {cap} ký tự")
    return text


def _check_version(current: SwitchState, expected: int) -> None:
    if int(expected) != current.row_version:
        raise StaleVersion(expected=int(expected), current=current.row_version,
                           edited_by=current.changed_by, updated_at=current.changed_at)


def _journal(cur: Any, tenant_id: str, action: str, actor: str, *,
             reason: str | None = None, note: str | None = None,
             payload: dict[str, Any] | None = None) -> None:
    """The log row + the audit row of one write, in the caller's transaction."""
    from psycopg.types.json import Jsonb

    cur.execute("INSERT INTO kb_chat_switch_log (tenant_id, action, actor, reason, note) "
                "VALUES (%s, %s, %s, %s, %s)", (tenant_id, action, actor, reason, note))
    cur.execute("INSERT INTO audit_events (run_id, actor, event_type, payload_json, "
                "created_at, tenant_id) VALUES (NULL, %s, %s, %s, NOW(), %s)",
                (actor, AUDIT_EVENTS[action], Jsonb(payload or {}), tenant_id))


def _store(cur: Any, tenant_id: str, *, state: str, message: str, contact: str,
           reason: str | None, actor: str, seeded: bool) -> None:
    if seeded:
        cur.execute(
            "UPDATE kb_chat_switch SET state = %s, message = %s, contact = %s, reason = %s, "
            "changed_by = %s, changed_at = NOW(), row_version = row_version + 1 "
            "WHERE tenant_id = %s", (state, message, contact, reason, actor, tenant_id))
    else:  # a tenant created after boot that was never seeded: the first write creates it
        cur.execute(
            "INSERT INTO kb_chat_switch (tenant_id, state, message, contact, reason, "
            "changed_by) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (tenant_id) DO NOTHING",
            (tenant_id, state, message, contact, reason, actor))
        if cur.rowcount == 0:   # a concurrent first write won (FOR UPDATE locks no row)
            raise StaleVersion(expected=0, current=1, edited_by=None, updated_at=None)


def _write(conn: Any, tenant_id: str, actor: str, row_version: int, change: Any) -> dict:
    actor = _text(actor, "actor", cap=200, required=True)
    current = read_state(conn, tenant_id, for_update=True)
    _check_version(current, row_version)
    with conn.cursor() as cur:
        change(cur, current, actor)
    conn.commit()
    state = read_state(conn, tenant_id)
    _observe(state)
    return state.as_dict()


def turn_off(conn: Any, tenant_id: str, *, actor: str, reason: str, confirm: bool,
             row_version: int) -> dict[str, Any]:
    """OFF with a reason and an explicit confirmation (R-40). Commits."""
    if confirm is not True:
        raise InvalidSwitchInput("confirm", "phải xác nhận trước khi tắt chatbot")
    text = _text(reason, "reason", cap=REASON_MAX_CHARS, required=True)

    def change(cur: Any, current: SwitchState, who: str) -> None:
        if current.seeded and current.state == CHAT_SWITCH_OFF:
            raise SwitchConflict("INVALID_TRANSITION", "Chatbot đang tắt rồi.",
                                 state=current.state)
        _store(cur, tenant_id, state=CHAT_SWITCH_OFF, message=current.message,
               contact=current.contact, reason=text, actor=who, seeded=current.seeded)
        _journal(cur, tenant_id, CHAT_SWITCH_OFF, who, reason=text,
                 payload={"reason": text, "row_version": current.row_version})

    return _write(conn, tenant_id, actor, row_version, change)


def turn_on(conn: Any, tenant_id: str, *, actor: str, note: str | None,
            row_version: int) -> dict[str, Any]:
    """Back ON — manual only, optional note (R-40). Commits."""
    text = _text(note, "note", cap=REASON_MAX_CHARS, required=False) or None

    def change(cur: Any, current: SwitchState, who: str) -> None:
        if current.answering:
            raise SwitchConflict("INVALID_TRANSITION", "Chatbot đang hoạt động rồi.",
                                 state=current.state)
        _store(cur, tenant_id, state=CHAT_SWITCH_ON, message=current.message,
               contact=current.contact, reason=None, actor=who, seeded=current.seeded)
        _journal(cur, tenant_id, CHAT_SWITCH_ON, who, note=text,
                 payload={"note": text, "row_version": current.row_version})

    return _write(conn, tenant_id, actor, row_version, change)


def update_message(conn: Any, tenant_id: str, *, actor: str, message: str, contact: str,
                   row_version: int) -> dict[str, Any]:
    """Edit the notice (required, non-blank) and the contact. Leaves the state as is;
    an unseeded tenant stays OFF (refused: the switch must be set once first). Commits."""
    body = _text(message, "message", cap=MESSAGE_MAX_CHARS, required=True)
    who_to_call = _text(contact, "contact", cap=CONTACT_MAX_CHARS, required=False)

    def change(cur: Any, current: SwitchState, who: str) -> None:
        if not current.seeded:
            raise SwitchConflict("SWITCH_NOT_INITIALISED",
                                 "Đơn vị chưa có công tắc chatbot — hãy Bật hoặc Tắt một "
                                 "lần trước khi sửa thông báo.", state=current.state)
        _store(cur, tenant_id, state=current.state, message=body, contact=who_to_call,
               reason=current.reason, actor=who, seeded=True)
        _journal(cur, tenant_id, CHAT_SWITCH_LOG_MESSAGE, who,
                 payload={"message": body, "contact": who_to_call,
                          "row_version": current.row_version})

    return _write(conn, tenant_id, actor, row_version, change)


# ── log ──────────────────────────────────────────────────────────────────────


def _encode(last_id: int) -> str:
    raw = json.dumps([int(last_id)], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        (last_id,) = json.loads(raw)
        if not isinstance(last_id, int) or isinstance(last_id, bool) or last_id < 1:
            raise InvalidLogCursor("cursor payload has the wrong shape")
    except InvalidLogCursor:
        raise
    except (ValueError, TypeError, binascii.Error) as exc:
        raise InvalidLogCursor("malformed cursor") from exc
    return last_id


def list_log(conn: Any, tenant_id: str, *, limit: int = LOG_DEFAULT_LIMIT,
             cursor: str | None = None) -> dict[str, Any]:
    """One page of the journal, newest first: ``{entries, next_cursor, has_more}``.
    ``limit`` is clamped; a foreign cursor raises :class:`InvalidLogCursor`."""
    size = max(1, min(int(limit or LOG_DEFAULT_LIMIT), LOG_MAX_LIMIT))
    before = _decode(cursor) if cursor else None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, action, actor, created_at, reason, note FROM kb_chat_switch_log "
            "WHERE tenant_id = %s AND (%s::bigint IS NULL OR id < %s) "
            "ORDER BY id DESC LIMIT %s", (tenant_id, before, before, size + 1))
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > size
    rows = rows[:size]
    for row in rows:
        stamp = row.get("created_at")
        row["created_at"] = stamp.isoformat() if hasattr(stamp, "isoformat") else stamp
    return {"entries": rows, "has_more": has_more,
            "next_cursor": _encode(rows[-1]["id"]) if has_more and rows else None}


__all__ = [
    "AUDIT_EVENTS", "CONTACT_MAX_CHARS", "ERROR_MISSING_ROW", "ERROR_READ_FAILED",
    "KB_ANSWER_CHANNELS", "LOG_DEFAULT_LIMIT", "LOG_MAX_LIMIT", "MESSAGE_MAX_CHARS",
    "REASON_MAX_CHARS", "SURFACES", "SURFACE_COWORK", "SURFACE_EVAL", "SURFACE_PORTAL",
    "InvalidLogCursor", "InvalidSwitchInput", "StaleVersion", "SwitchConflict", "SwitchState",
    "answering_state", "list_log", "notice", "read_state", "record_paused",
    "seed_tenant", "turn_off", "turn_on", "update_message",
]
