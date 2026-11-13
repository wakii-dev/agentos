"""Việc của tôi — the caller's runs + teach sessions in ONE keyset list
(spec cowork-chat-sessions R-7, contract H1 §4 ``GET /cowork/my-work``).

Harness mapping (rules §0): **Observability** (one place a person sees what is running for
them, what waits for them, what finished or failed) + **Security** (owner-scoped).

Scoping is the SAME as the two lists it merges, so the tab cannot show more than they do:

* runs — ``Store.list_runs(tenant_id=…, initiator=…)`` (``GET /runs`` for a non-admin):
  the tenant's runs (+ legacy un-stamped ones) STARTED BY the caller, plus unattended runs
  (scheduler/system/trial) of workflows the caller owns (``run_owner``). Admins are NOT
  widened here — "my work" is always the caller's own (like ``/teach?mine=1``);
* teach sessions — ``TeamsSessionStore.list_by_owner`` (``GET /teach?mine=1``):
  ``team_sessions`` of the tenant whose ``data->>'owner'`` is the caller — read through
  the owner's own relation ``teams_session_store.OWNER_SESSIONS_RELATION`` (#1607).

``status`` is the BUCKET the FE filters on (``running | needs_me | done | failed``), from
the tables below — a closed mapping, so a new raw status lands in a known bucket only
when someone adds it here.

**Title rule** (never a raw id — R-4/R-7), first that applies:

1. run → ``workflows.name``; teach → the name of the workflow the session activated
   (``workflows.activated_by_session``, non-archived — the same rule ``/teach`` uses),
   else the session's own ``data->>'name'``;
2. a candidate that LOOKS LIKE AN ID (:func:`looks_like_id`: no space and an
   ``xx_<token with a digit>`` / hex / uuid shape) is rejected like an empty one;
3. fallback, derived from the row's own data: ``"Việc đã chạy lúc 18:55 ngày 25/10"`` /
   ``"Phiên dạy việc lúc 09:10 ngày 24/10"`` (start time in the tenant's time zone).
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from services.api.teams_session_store import OWNER_SESSIONS_RELATION

#: ``runs.status`` → bucket (``_status_vocab`` ``runs.status``; ``degraded`` = finished on
#: a machine with a degradation, i.e. done).
RUN_BUCKETS: dict[str, tuple[str, ...]] = {
    "running": ("pending", "running"),
    "needs_me": ("awaiting_approval", "awaiting_login"),
    "done": ("succeeded", "partially_failed", "degraded"),
    "failed": ("failed", "cancelled"),
}
#: ``team_sessions.data->>'status'`` → bucket. A session still being taught waits for
#: its owner (needs_me); an activated / later deactivated one is done.
TEACH_BUCKETS: dict[str, tuple[str, ...]] = {
    "running": (),
    "needs_me": ("draft", "analyzed", "proposed"),
    "done": ("activated", "deactivated"),
    "failed": ("failed",),
}
FILTERS: tuple[str, ...] = tuple(RUN_BUCKETS)
MAX_PAGE_LIMIT = 200

_ID_LIKE = re.compile(
    r"^(?:[a-z]{1,12}_)+(?=[0-9a-z-]*\d)[0-9a-z-]{4,}$"   # wf_eph_1a2b3, run_d97bb0, ts_3f…
    r"|^[0-9a-f]{8,}$"                                     # bare hex
    r"|^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",  # uuid
    re.IGNORECASE)


def looks_like_id(value: Any) -> bool:
    text = str(value or "").strip()
    return bool(text) and " " not in text and bool(_ID_LIKE.match(text))


def _bucket_case(column: str, buckets: dict[str, tuple[str, ...]], default: str) -> str:
    """SQL ``CASE`` from a code-owned table (values are code identifiers, never input)."""
    arms = " ".join(f"WHEN {column} IN ({', '.join(repr(v) for v in values)}) THEN '{name}'"
                    for name, values in buckets.items() if values)
    return f"CASE {arms} ELSE '{default}' END"


_SQL = f"""
WITH items AS (
    SELECT 'run' AS kind, r.run_id AS id, r.started_at, r.finished_at,
           {_bucket_case('r.status', RUN_BUCKETS, 'running')} AS status,
           w.name AS name
      FROM runs r LEFT JOIN workflows w ON w.id = r.workflow_id
     WHERE (r.tenant_id = %(tenant)s OR r.tenant_id IS NULL OR r.tenant_id = '')
       AND (r.initiator = %(owner)s
            OR (COALESCE(TRIM(r.initiator), '') = ANY(%(idle)s)
                AND COALESCE(NULLIF(w.owner_sub, ''), w.created_by) = %(owner)s))
    UNION ALL
    SELECT 'teach', s.id, COALESCE(s.created_at, s.updated_at, NOW()),
           CASE WHEN COALESCE(s.status, 'draft') IN
                     ({', '.join(repr(v) for v in TEACH_BUCKETS['done'] + TEACH_BUCKETS['failed'])})
                THEN s.updated_at END,
           {_bucket_case("COALESCE(s.status, 'draft')", TEACH_BUCKETS, 'needs_me')},
           COALESCE((SELECT w.name FROM workflows w WHERE w.activated_by_session = s.id
                      AND w.status <> 'archived' ORDER BY w.id LIMIT 1),
                    s.name)
      FROM ({OWNER_SESSIONS_RELATION}) s
)
SELECT kind, id, started_at, finished_at, status, name, kind || ':' || id AS sort_key
  FROM items
 WHERE (%(filter)s::text IS NULL OR status = %(filter)s::text)
   AND (%(after_ts)s::timestamptz IS NULL
        OR (started_at, kind || ':' || id) < (%(after_ts)s::timestamptz, %(after_id)s::text))
 ORDER BY started_at DESC, sort_key DESC
 LIMIT %(limit)s
"""


def _fallback_title(kind: str, started_at: Any, tz: ZoneInfo) -> str:
    stem = "Việc đã chạy" if kind == "run" else "Phiên dạy việc"
    if not isinstance(started_at, datetime):
        return stem
    local = started_at.astimezone(tz)
    return f"{stem} lúc {local:%H:%M} ngày {local:%d/%m}"


def display_title(kind: str, name: Any, started_at: Any, tz: ZoneInfo) -> str:
    """The title rule of the module docstring."""
    candidate = " ".join(str(name or "").split())
    if candidate and not looks_like_id(candidate):
        return candidate
    return _fallback_title(kind, started_at, tz)


def list_page(conn: Any, *, tenant_id: str, owner_id: str, tz_name: str = "UTC",
              filter_: str | None = None, limit: int = 50,
              cursor: str | None = None) -> dict[str, Any]:
    """One page of the caller's work, newest start first.

    ``filter_`` ∈ :data:`FILTERS` (the route validated it). Cursor = the KB sidebar codec
    (``kb_conversation_page``) over ``(started_at, kind:id)``; a foreign cursor raises
    ``InvalidCursor``."""
    from services.runtime import cowork_conversation_store as conversations
    from services.runtime.ai.kb_conversation_page import decode_cursor, encode_cursor
    from services.runtime.run_owner import NON_PERSON_INITIATORS

    page = max(1, min(int(limit), MAX_PAGE_LIMIT))
    after = decode_cursor(cursor) if cursor else None
    with conn.cursor() as cur:
        cur.execute(_SQL, {
            "tenant": tenant_id, "owner": owner_id, "idle": sorted(NON_PERSON_INITIATORS),
            "filter": filter_, "after_ts": after[0] if after else None,
            "after_id": after[1] if after else None, "limit": page + 1})
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > page
    rows = rows[:page]
    tz = ZoneInfo(tz_name or "UTC")
    links = {kind: conversations.conversations_of(
        conn, tenant_id=tenant_id, owner_id=owner_id, kind=kind,
        ref_ids=[r["id"] for r in rows if r["kind"] == kind]) for kind in ("run", "teach")}
    items = [{"kind": r["kind"], "id": r["id"],
              "title": display_title(r["kind"], r["name"], r["started_at"], tz),
              "status": r["status"], "started_at": r["started_at"],
              "finished_at": r["finished_at"],
              "conversation_id": links[r["kind"]].get(r["id"])} for r in rows]
    next_cursor = (encode_cursor(rows[-1]["started_at"], rows[-1]["sort_key"])
                   if has_more and rows else None)
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


__all__ = ["FILTERS", "RUN_BUCKETS", "TEACH_BUCKETS", "display_title", "list_page",
           "looks_like_id"]
