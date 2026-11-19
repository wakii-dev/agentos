"""The auto-approval log — "Nhật ký tự duyệt" on ``/admin/auto-approval-log`` (spec
approval-policy-admin R-10).

Two read-only feeds, newest first, filterable by flow / tenant / date range (UTC days),
cursor-paginated (``(at, id)``, never an offset — api-contract §3):

* ``changes`` — every mode the admin set (each ``approval_step_policies`` row is one
  ``set``, with the previous mode of the same step), the run-time flags (``needs_review``
  / ``needs_attention`` at ``status_at``) and the old per-person rules the #2285 migration
  retired (audit ``approval.auto_rule.retired``; ``flow_key`` = the old instance id).
* ``decisions`` — every approval decided ``system:auto``: run, step, on behalf of whom
  and the source (payload ``_auto_approve_mode``; absent ⇒ ``legacy_rule``, the
  pre-#2285 per-person rules).

All SQL parameterised; the filters are static fragments.
"""
from __future__ import annotations

import base64
import binascii
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .approval_auto_rules import AUTO_DECIDER, ON_BEHALF_KEY
from .approval_step_policy import AUTO_MODE_KEY
from .migrations.approval_step_policies import RETIRE_EVENT, TABLE

KINDS = ("changes", "decisions")
DEFAULT_LIMIT, MAX_LIMIT = 50, 200
LEGACY = "legacy_rule"

_CHANGES = f"""
WITH ev AS (
  SELECT 'p:' || p.id AS eid, p.set_at AS at, p.tenant_id, p.flow_key, p.step_id,
         p.set_by AS actor_sub, 'set'::text AS event, p.mode, p.fallback,
         LAG(p.mode) OVER (PARTITION BY p.tenant_id, p.flow_key, p.step_id
                           ORDER BY p.set_at, p.id) AS previous_mode,
         NULL::text AS reason
    FROM {TABLE} p
  UNION ALL
  SELECT 's:' || p.id, p.status_at, p.tenant_id, p.flow_key, p.step_id, 'system'::text,
         p.status, p.mode, p.fallback, p.mode, p.status_reason
    FROM {TABLE} p
   WHERE p.status_at IS NOT NULL AND p.status IN ('needs_review', 'needs_attention')
  UNION ALL
  SELECT 'a:' || e.id, e.created_at, e.tenant_id, e.payload_json ->> 'workflow_id',
         e.payload_json ->> 'step_id', e.actor, 'retired'::text, NULL::text, NULL::text,
         'auto'::text, NULL::text
    FROM audit_events e WHERE e.event_type = %s
)
SELECT eid, at, tenant_id, flow_key, step_id, actor_sub, event, mode, fallback,
       previous_mode, reason
  FROM ev WHERE TRUE"""

_DECISIONS = f"""
WITH ev AS (
  SELECT a.approval_id AS eid, a.decided_at AS at, r.tenant_id,
         COALESCE(NULLIF(w.definition_json -> '_pack_ref' ->> 'workflow_id', ''), r.workflow_id)
             AS flow_key,
         r.workflow_id, r.run_id, a.step_id, a.approval_id,
         a.payload_json ->> '{ON_BEHALF_KEY}' AS on_behalf_of,
         COALESCE(a.payload_json ->> '{AUTO_MODE_KEY}', '{LEGACY}') AS source
    FROM approvals a
    JOIN runs r ON r.run_id = a.run_id
    LEFT JOIN workflows w ON w.id = r.workflow_id
   WHERE a.decided_by = %s AND a.status = 'approved' AND a.decided_at IS NOT NULL
)
SELECT eid, at, tenant_id, flow_key, workflow_id, run_id, step_id, approval_id,
       on_behalf_of, source
  FROM ev WHERE TRUE"""


class LogQueryError(ValueError):
    """A filter or cursor the log cannot read; ``field`` names it."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


def encode_cursor(at: datetime, eid: str) -> str:
    raw = json.dumps({"at": at.isoformat(), "id": eid}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        return datetime.fromisoformat(str(data["at"])), str(data["id"])
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeError) as exc:
        raise LogQueryError("cursor", "unreadable cursor") from exc


def _like_prefix(flow_key: str) -> str:
    escaped = flow_key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return escaped + ".%"


def _filters(*, flow_key: str | None, tenant_id: str | None, date_from: date | None,
             date_to: date | None, cursor: str | None,
             instance_prefix: bool) -> tuple[str, list]:
    sql, params = "", []
    if flow_key:
        if instance_prefix:  # a retired rule names its instance ``<flow>.<tenant>``
            sql += " AND (flow_key = %s OR flow_key LIKE %s ESCAPE '\\')"
            params += [flow_key, _like_prefix(flow_key)]
        else:
            sql += " AND flow_key = %s"
            params.append(flow_key)
    if tenant_id:
        sql += " AND tenant_id = %s"
        params.append(tenant_id)
    if date_from:
        sql += " AND at >= %s"
        params.append(datetime.combine(date_from, datetime.min.time(), tzinfo=timezone.utc))
    if date_to:
        sql += " AND at < %s"
        params.append(datetime.combine(date_to + timedelta(days=1), datetime.min.time(),
                                       tzinfo=timezone.utc))
    if cursor:
        at, eid = decode_cursor(cursor)
        sql += " AND (at, eid) < (%s, %s)"
        params += [at, eid]
    return sql + " ORDER BY at DESC, eid DESC LIMIT %s", params


def _stamp(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _change(row: dict) -> dict:
    return {"at": _stamp(row["at"]), "tenant_id": row["tenant_id"], "flow_key": row["flow_key"],
            "step_id": row["step_id"], "by": row["actor_sub"], "event": row["event"],
            "mode": row["mode"], "fallback": row["fallback"],
            "previous_mode": row["previous_mode"], "reason": row["reason"]}


def _decision(row: dict) -> dict:
    return {k: _stamp(row[k]) for k in ("at", "tenant_id", "flow_key", "workflow_id",
                                         "run_id", "step_id", "approval_id", "on_behalf_of",
                                         "source")}


def read_log(store: Any, *, kind: str, flow_key: str | None = None,
             tenant_id: str | None = None, date_from: date | None = None,
             date_to: date | None = None, cursor: str | None = None,
             limit: int = DEFAULT_LIMIT) -> dict:
    """``{items, next_cursor, has_more}`` of ``kind`` (``changes`` | ``decisions``)."""
    if kind not in KINDS:
        raise LogQueryError("kind", f"kind must be one of {KINDS}")
    if date_from and date_to and date_from > date_to:
        raise LogQueryError("date_from", "date_from is after date_to")
    limit = max(1, min(int(limit), MAX_LIMIT))
    changes = kind == "changes"
    where, params = _filters(flow_key=flow_key, tenant_id=tenant_id, date_from=date_from,
                             date_to=date_to, cursor=cursor, instance_prefix=changes)
    base, first = (_CHANGES, RETIRE_EVENT) if changes else (_DECISIONS, AUTO_DECIDER)
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        with conn.cursor() as cur:
            cur.execute(base + where, (first, *params, limit + 1))
            rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > limit
    rows = rows[:limit]
    shape = _change if changes else _decision
    nxt = encode_cursor(rows[-1]["at"], str(rows[-1]["eid"])) if has_more and rows else None
    return {"items": [shape(r) for r in rows], "next_cursor": nxt, "has_more": has_more}


__all__ = ["DEFAULT_LIMIT", "KINDS", "LEGACY", "LogQueryError", "MAX_LIMIT", "decode_cursor",
           "encode_cursor", "read_log"]
