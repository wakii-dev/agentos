"""Reads and writes for ``platform_feedback*`` (spec platform-feedback R-8…R-12).

Scope model
-----------
A report is visible to its **reporter** (same tenant AND same ``reporter_sub``)
and to **triage** (humans holding ``feedback.triage`` — the ONE cross-tenant read,
like the admin surfaces; service principals are refused in phase 1). Anyone else gets
:class:`FeedbackNotFound` — indistinguishable from a missing id.

Write order (R-8): validate → redact → object store (``attachments.put_all``) →
ONE DB transaction (report + ``created`` event + attachment rows) → audit +
metric. A 502 from the store leaves no row; objects written before a failure (a
later file's store write, the DB transaction, a report closed under a reply) are
counted orphans under the report's prefix (``attachments.record_orphans`` — logged,
not deleted in-request).

Serialization matches ``contracts/openapi/agentos-core.yaml`` (``Feedback`` ·
``FeedbackSummary`` (list rows) · ``FeedbackEvent`` · ``FeedbackAttachment`` · ``FeedbackDetail`` · ``FeedbackPage``),
all ``additionalProperties: false``.
"""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import uuid4

from . import (
    CATEGORIES, MAX_CONTEXT_BYTES, MAX_DESCRIPTION, MAX_REPLY,
    SEVERITIES, STATUSES, TRANSITIONS, FeedbackConflict, FeedbackNotFound,
    FeedbackValidationError, attachments, count, utf8_bytes,
)
from .redaction import redact_context, redact_text, validate_context_shape

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
_PATCH_TEXT_FIELDS = ("ai_category", "ai_summary", "jira_key")
#: Two events written in one transaction get distinct timestamps so the timeline
#: order (created_at, event_id) is the write order, not a random-id tie-break.
_TICK = timedelta(microseconds=1)


@dataclass(frozen=True)
class Viewer:
    """Who is asking: ``tenant_id`` may be ``None`` only for a triager (``is_triage``)."""

    sub: str
    tenant_id: str | None
    is_triage: bool = False


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


#: ``platform_feedback`` columns of a list row — contract ``FeedbackSummary`` =
#: ``Feedback`` without ``context`` (up to 64 KiB each; review pass 1 finding 9).
SUMMARY_COLUMNS = ("feedback_id", "code", "tenant_id", "reporter_sub", "category",
                   "severity", "status", "description", "ai_category", "ai_summary",
                   "jira_key", "created_at", "updated_at")


def serialize_summary(row: Any) -> dict:
    """A ``platform_feedback`` row → contract ``FeedbackSummary`` (exact key set)."""
    data = dict(row)
    return {col: (_iso(data[col]) if col in ("created_at", "updated_at") else data.get(col))
            for col in SUMMARY_COLUMNS}


def serialize(row: Any) -> dict:
    """A ``platform_feedback`` row → contract ``Feedback`` (summary + ``context``)."""
    data = dict(row)
    ctx = data.get("context")
    if isinstance(ctx, str):
        ctx = json.loads(ctx)
    return {**serialize_summary(data), "context": ctx if isinstance(ctx, dict) else {}}


def serialize_event(row: Any) -> dict:
    """Contract ``FeedbackEvent``. ``actor_sub`` is not exposed (team members stay
    "team AI" to the reporter)."""
    data = dict(row)
    return {
        "event_id": data["event_id"], "feedback_id": data["feedback_id"],
        "actor_kind": data["actor_kind"], "kind": data["kind"],
        "from_status": data.get("from_status"), "to_status": data.get("to_status"),
        "body": data.get("body"), "created_at": _iso(data["created_at"]),
    }


def serialize_attachment(row: Any) -> dict:
    """Contract ``FeedbackAttachment`` (no object key — downloads go through the API)."""
    data = dict(row)
    return {
        "attachment_id": data["attachment_id"], "feedback_id": data["feedback_id"],
        "event_id": data.get("event_id"), "kind": data["kind"],
        "file_name": data["file_name"], "content_type": data["content_type"],
        "size_bytes": int(data["size_bytes"]), "created_at": _iso(data["created_at"]),
    }


def encode_cursor(row: dict) -> str:
    """Opaque keyset cursor over ``(created_at, feedback_id)``."""
    raw = f"{_iso(row['created_at'])}|{row['feedback_id']}"
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[str, str]:
    """Inverse of :func:`encode_cursor`; any malformed value is ONE 422."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        created_at, feedback_id = raw.rsplit("|", 1)
    except Exception as exc:  # noqa: BLE001 — every malformed cursor is the same 422
        raise FeedbackValidationError("cursor không hợp lệ") from exc
    return created_at, feedback_id


# ── Validation ───────────────────────────────────────────────────────────────

def _require_enum(field: str, value: str | None, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise FeedbackValidationError(f"{field} không hợp lệ: {value!r} (cho phép: {allowed})")
    return value


def _require_text(field: str, value: str | None, limit: int) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise FeedbackValidationError(f"{field} không được để trống")
    if len(cleaned) > limit:
        raise FeedbackValidationError(f"{field} dài quá {limit} ký tự")
    if "\x00" in cleaned:
        raise FeedbackValidationError(f"{field} chứa ký tự không hợp lệ")
    return cleaned


def validate_context(context: Any) -> dict:
    """JSON object ≤ 64 KiB, valid UTF-8, no NUL, and exactly the client schema
    (:func:`~.redaction.validate_context_shape`) — anything else is a 422.

    Size is measured on COMPACT JSON (``separators=(",", ":")``) — the same bytes the
    browser's ``JSON.stringify`` sends and ``_feedback_forms.parse_context`` measures,
    so a context the client trimmed to the cap is never re-measured larger (review
    pass 4, finding 1). A lone surrogate is a 422, not a 500 (finding 2)."""
    if context is None:
        return {}
    if not isinstance(context, dict):
        raise FeedbackValidationError("context phải là một đối tượng JSON")
    encoded = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    if len(utf8_bytes(encoded, "context")) > MAX_CONTEXT_BYTES:
        raise FeedbackValidationError(f"context vượt quá {MAX_CONTEXT_BYTES} byte")
    if "\\u0000" in encoded:
        raise FeedbackValidationError("context chứa ký tự không hợp lệ")
    validate_context_shape(context)
    return context


def _insert_attachments(store, c, tenant_id: str, feedback_id: str, event_id: str,
                        files: list, keys: dict[str, str], now) -> None:
    for item in files:
        store._exec(
            c,
            "INSERT INTO platform_feedback_attachments (attachment_id, feedback_id, "
            "event_id, tenant_id, kind, object_key, file_name, content_type, size_bytes, "
            "sha256, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (item.attachment_id, feedback_id, event_id, tenant_id, item.kind,
             keys[item.attachment_id], item.file_name, item.content_type, item.size,
             item.sha256, now))


def _insert_event(store, c, row: dict, *, actor_sub: str, actor_kind: str, kind: str,
                  now, from_status: str | None = None, to_status: str | None = None,
                  body: str | None = None) -> str:
    event_id = f"fbe_{uuid4().hex[:16]}"
    store._exec(
        c,
        "INSERT INTO platform_feedback_events (event_id, feedback_id, tenant_id, actor_sub, "
        "actor_kind, kind, from_status, to_status, body, created_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (event_id, row["feedback_id"], row["tenant_id"], actor_sub, actor_kind, kind,
         from_status, to_status, body, now))
    return event_id


def _ensure_open(row: dict, *, reopening: bool = False) -> None:
    """THE closed rule for every reply door (``add_reply``, ``PATCH {reply}``): a
    ``closed`` report takes no reply unless the same request reopens it."""
    if row["status"] == "closed" and not reopening:
        raise FeedbackConflict("báo cáo đã đóng — không trả lời thêm được")


# ── Create ───────────────────────────────────────────────────────────────────

def create(store, tenant_id: str, *, reporter_sub: str, category: str, severity: str,
           description: str, context: Any = None,
           files: list[attachments.IncomingFile] | None = None) -> dict:
    """Record one report (R-8) → contract ``Feedback`` with its ``FB-xxxx`` code."""
    category = _require_enum("category", category, CATEGORIES)
    severity = _require_enum("severity", severity, SEVERITIES)
    description = _require_text("description", description, MAX_DESCRIPTION)
    context = validate_context(context)
    prepared = attachments.prepare(files or [])
    description = redact_text(description)
    context = redact_context(context)
    feedback_id = f"fb_{uuid4().hex[:16]}"
    keys = attachments.put_all(tenant_id, feedback_id, prepared)
    now = store._now()
    row = {"feedback_id": feedback_id, "tenant_id": tenant_id}
    try:
        with store._conn() as c:
            seq = store._fetchone(c, "SELECT nextval('platform_feedback_code_seq') AS n")
            code = f"FB-{int(dict(seq)['n']):04d}"
            store._exec(
                c,
                "INSERT INTO platform_feedback (feedback_id, code, tenant_id, reporter_sub, "
                "category, severity, status, description, context, created_at, updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (feedback_id, code, tenant_id, reporter_sub, category, severity,
                 "received", description, store._json(context), now, now))
            event_id = _insert_event(store, c, row, actor_sub=reporter_sub,
                                     actor_kind="reporter", kind="created", now=now,
                                     to_status="received")
            _insert_attachments(store, c, tenant_id, feedback_id, event_id, prepared,
                                keys, now)
    except Exception:
        attachments.record_orphans(feedback_id, keys, "DB write failed")
        raise
    store.audit(event_type="feedback.created", actor=reporter_sub, tenant_id=tenant_id,
                payload={"feedback_id": feedback_id, "code": code, "category": category,
                         "severity": severity, "attachment_count": len(prepared)})
    count("agentos_feedback_submitted_total", "Feedback reports submitted",
          category=category, severity=severity)
    return serialize(_load(store, feedback_id, None))


# ── Read ─────────────────────────────────────────────────────────────────────

def _load(store, feedback_id: str, viewer: Viewer | None, *, c=None,
          for_update: bool = False) -> dict:
    """The raw row the viewer may see (``viewer=None`` = internal read)."""
    sql, params = "SELECT * FROM platform_feedback WHERE feedback_id = %s", [feedback_id]
    if viewer is not None and not viewer.is_triage:
        if not viewer.tenant_id:
            raise FeedbackNotFound(f"Không tìm thấy báo cáo {feedback_id}")
        sql += " AND tenant_id = %s AND reporter_sub = %s"
        params += [viewer.tenant_id, viewer.sub]
    if for_update:
        sql += " FOR UPDATE"
    if c is None:
        with store._conn() as conn:
            row = store._fetchone(conn, sql, tuple(params))
    else:
        row = store._fetchone(c, sql, tuple(params))
    if not row:
        raise FeedbackNotFound(f"Không tìm thấy báo cáo {feedback_id}")
    return dict(row)


def detail(store, feedback_id: str, viewer: Viewer) -> dict:
    """Contract ``FeedbackDetail``: the report + its timeline + active attachments + the
    count of attachments the retention sweep expired (R-16)."""
    row = _load(store, feedback_id, viewer)
    with store._conn() as c:
        events = store._fetchall(
            c, "SELECT * FROM platform_feedback_events WHERE feedback_id = %s "
               "ORDER BY created_at, event_id", (feedback_id,))
        files = store._fetchall(
            c, "SELECT * FROM platform_feedback_attachments WHERE feedback_id = %s "
               "AND status = 'active' ORDER BY created_at, attachment_id", (feedback_id,))
        expired = store._fetchone(
            c, "SELECT count(*) AS n FROM platform_feedback_attachments "
               "WHERE feedback_id = %s AND status = 'expired'", (feedback_id,))
    return {"feedback": serialize(row), "events": [serialize_event(e) for e in events],
            "attachments": [serialize_attachment(a) for a in files],
            "expired_attachments": int(dict(expired)["n"]) if expired else 0}


def _page(store, where: str, params: list, cursor: str | None, limit: int
          ) -> tuple[list[dict], str | None, bool]:
    limit = max(1, min(int(limit), MAX_LIMIT))
    if cursor:
        created_at, last_id = decode_cursor(cursor)
        where += " AND (created_at, feedback_id) < (%s::timestamptz, %s)"
        params = [*params, created_at, last_id]
    with store._conn() as c:
        rows = store._fetchall(
            c, f"SELECT {', '.join(SUMMARY_COLUMNS)} FROM platform_feedback WHERE {where} "
               "ORDER BY created_at DESC, feedback_id DESC LIMIT %s",
            tuple([*params, limit + 1]))
    page = [dict(r) for r in rows]
    has_more = len(page) > limit
    page = page[:limit]
    next_cursor = encode_cursor(page[-1]) if has_more and page else None
    return [serialize_summary(r) for r in page], next_cursor, has_more


def list_mine(store, tenant_id: str, reporter_sub: str, *, cursor: str | None = None,
              limit: int = DEFAULT_LIMIT) -> tuple[list[dict], str | None, bool]:
    """The caller's own reports, newest first (contract ``FeedbackPage`` of
    ``FeedbackSummary`` — no ``context``)."""
    return _page(store, "tenant_id = %s AND reporter_sub = %s", [tenant_id, reporter_sub],
                 cursor, limit)


def list_triage(store, *, status: str | None = None, category: str | None = None,
                tenant_id: str | None = None, cursor: str | None = None,
                limit: int = DEFAULT_LIMIT) -> tuple[list[dict], str | None, bool]:
    """Every tenant's reports for the AI team, optionally filtered (summaries)."""
    where, params = "TRUE", []
    if status is not None:
        where += " AND status = %s"
        params.append(_require_enum("status", status, STATUSES))
    if category is not None:
        where += " AND category = %s"
        params.append(_require_enum("category", category, CATEGORIES))
    if tenant_id:
        where += " AND tenant_id = %s"
        params.append(tenant_id)
    return _page(store, where, params, cursor, limit)


def attachment_row(store, feedback_id: str, attachment_id: str, viewer: Viewer) -> dict:
    """The active attachment row (with ``object_key``) the viewer may download."""
    _load(store, feedback_id, viewer)
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT * FROM platform_feedback_attachments WHERE attachment_id = %s "
               "AND feedback_id = %s AND status = 'active'", (attachment_id, feedback_id))
    if not row:
        raise FeedbackNotFound(f"Không tìm thấy tệp đính kèm {attachment_id}")
    return dict(row)


# ── Write: reply, triage patch ───────────────────────────────────────────────

def _status_change(store, c, row: dict, to_status: str, *, actor_sub: str,
                   actor_kind: str, now) -> None:
    store._exec(c, "UPDATE platform_feedback SET status = %s, updated_at = %s "
                   "WHERE feedback_id = %s", (to_status, now, row["feedback_id"]))
    _insert_event(store, c, row, actor_sub=actor_sub, actor_kind=actor_kind,
                  kind="status_changed", now=now, from_status=row["status"],
                  to_status=to_status)


def _audit_status(store, row: dict, to_status: str, actor_sub: str, actor_kind: str) -> None:
    store.audit(event_type="feedback.status_changed", actor=actor_sub,
                tenant_id=row["tenant_id"],
                payload={"feedback_id": row["feedback_id"], "from_status": row["status"],
                         "to_status": to_status, "actor_kind": actor_kind})
    count("agentos_feedback_status_changes_total", "Feedback status transitions",
          to=to_status)


def add_reply(store, feedback_id: str, viewer: Viewer, *, body: str,
              files: list[attachments.IncomingFile] | None = None) -> dict:
    """A reply (+ optional files). The reporter answering ``need_info`` moves the
    report back to ``triaging`` (a ``system`` event). Closed ⇒ 409."""
    body = _require_text("body", body, MAX_REPLY)
    row = _load(store, feedback_id, viewer)
    _ensure_open(row)
    is_reporter = row["reporter_sub"] == viewer.sub and row["tenant_id"] == viewer.tenant_id
    actor_kind = "reporter" if is_reporter else "team"
    prepared = attachments.prepare(files or [])
    body = redact_text(body)
    keys = attachments.put_all(row["tenant_id"], feedback_id, prepared)
    now = store._now()
    try:
        with store._conn() as c:
            row = _load(store, feedback_id, viewer, c=c, for_update=True)
            _ensure_open(row)
            event_id = _insert_event(store, c, row, actor_sub=viewer.sub,
                                     actor_kind=actor_kind, kind="reply", now=now, body=body)
            _insert_attachments(store, c, row["tenant_id"], feedback_id, event_id,
                                prepared, keys, now)
            reopened = actor_kind == "reporter" and row["status"] == "need_info"
            if reopened:
                # +1 µs: the system move FOLLOWS the reply on the timeline (stable order).
                _status_change(store, c, row, "triaging", actor_sub="system",
                               actor_kind="system", now=now + _TICK)
            else:
                store._exec(c, "UPDATE platform_feedback SET updated_at = %s "
                               "WHERE feedback_id = %s", (now, feedback_id))
            event = store._fetchone(
                c, "SELECT * FROM platform_feedback_events WHERE event_id = %s", (event_id,))
    except FeedbackConflict:
        # Closed between the pre-check and the locked re-read: not a DB failure.
        attachments.record_orphans(feedback_id, keys, "report closed before the reply was saved")
        raise
    except Exception:
        attachments.record_orphans(feedback_id, keys, "DB write failed")
        raise
    store.audit(event_type="feedback.replied", actor=viewer.sub, tenant_id=row["tenant_id"],
                payload={"feedback_id": feedback_id, "actor_kind": actor_kind,
                         "attachment_count": len(prepared)})
    if reopened:
        _audit_status(store, row, "triaging", "system", "system")
    return serialize_event(event)


def patch(store, feedback_id: str, *, actor_sub: str, changes: dict) -> dict:
    """Triage: status move (AD-5) + public reply + phase-2 placeholders → ``Feedback``.

    ``changes`` holds only the keys the caller SENT (``None`` clears an ``ai_*`` /
    ``jira_key`` value; ``status`` / ``reply`` may not be null)."""
    if not changes:
        raise FeedbackValidationError("không có trường nào để cập nhật")
    status = changes.get("status")
    if "status" in changes:
        _require_enum("status", status, STATUSES)
    reply = None
    if "reply" in changes:
        reply = redact_text(_require_text("reply", changes["reply"], MAX_REPLY))
    now = store._now()
    with store._conn() as c:
        row = _load(store, feedback_id, None, c=c, for_update=True)
        moved = status is not None and status != row["status"]
        if moved and status not in TRANSITIONS.get(row["status"], ()):
            raise FeedbackConflict(
                f"không chuyển được {row['status']} → {status}; "
                f"bước hợp lệ: {TRANSITIONS.get(row['status'], ())}")
        if reply is not None:
            _ensure_open(row, reopening=moved)
        sets, params = ["updated_at = %s"], [now]
        for field in _PATCH_TEXT_FIELDS:
            if field in changes:
                value = changes[field]
                sets.append(f"{field} = %s")
                params.append(value.strip() or None if isinstance(value, str) else None)
        store._exec(c, f"UPDATE platform_feedback SET {', '.join(sets)} "
                       "WHERE feedback_id = %s", tuple([*params, feedback_id]))
        if moved:
            _status_change(store, c, row, status, actor_sub=actor_sub, actor_kind="team",
                           now=now)
        if reply is not None:
            _insert_event(store, c, row, actor_sub=actor_sub, actor_kind="team",
                          kind="reply", now=now + _TICK, body=reply)
    if moved:
        _audit_status(store, row, status, actor_sub, "team")
    if reply is not None:
        store.audit(event_type="feedback.replied", actor=actor_sub,
                    tenant_id=row["tenant_id"],
                    payload={"feedback_id": feedback_id, "actor_kind": "team",
                             "attachment_count": 0})
    return serialize(_load(store, feedback_id, None))


__all__ = [
    "DEFAULT_LIMIT", "MAX_LIMIT", "Viewer", "add_reply", "attachment_row", "create",
    "SUMMARY_COLUMNS", "decode_cursor", "detail", "encode_cursor", "list_mine",
    "list_triage", "patch", "serialize", "serialize_attachment", "serialize_event",
    "serialize_summary", "validate_context",
]
