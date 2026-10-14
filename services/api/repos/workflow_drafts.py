"""Repository for `workflow_drafts` (T5 — Sprint 14 Workflow Builder).

Owns every SELECT / INSERT / UPDATE / DELETE against the table. The FastAPI
route layer in ``services/api/app.py`` is a thin wrapper around these
functions — keeps SQL out of the request handlers and makes the repo unit-
testable against any Store-compatible connection (Postgres in prod / SQLite
in tests).

The 3 new audit columns added by T5
(``owner_role`` / ``created_by`` / ``published_at``) are always populated by
this module — the route layer is forbidden from setting them directly.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo


_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

# Column list — single source of truth, used by SELECT + row-to-dict mapper.
_COLS = (
    "id",
    "owner",
    "name",
    "definition_json",
    "status",
    "created_at",
    "updated_at",
    "owner_role",
    "created_by",
    "published_at",
)
_COL_SQL = ", ".join(_COLS)


def _now_iso() -> str:
    return datetime.now(_TZ).isoformat()


def _new_id() -> str:
    return f"draft_{uuid4().hex[:12]}"


def _row_to_dict(row: Any, store: Any) -> dict[str, Any]:
    """Convert a Store row (psycopg dict cursor) to a plain dict.

    Parses ``definition_json`` from string → dict (Postgres returns jsonb
    already but TEXT fallback is kept for safety).
    """
    if hasattr(row, "keys"):
        d = {k: row[k] for k in row.keys()}
    else:
        d = dict(zip(_COLS, row))
    defn = d.get("definition_json")
    if isinstance(defn, str):
        try:
            d["definition_json"] = json.loads(defn)
        except (json.JSONDecodeError, TypeError):
            d["definition_json"] = {}
    elif defn is None:
        d["definition_json"] = {}
    return d


# ── Create ───────────────────────────────────────────────────────────────────


def create(
    store: Any,
    *,
    owner: str,
    name: str,
    definition: dict[str, Any],
    owner_role: str,
    created_by: str,
) -> dict[str, Any]:
    """Insert a new draft row. Returns the row as a dict."""
    did = _new_id()
    now = _now_iso()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflow_drafts "
            "(id, owner, name, definition_json, status, created_at, updated_at, owner_role, created_by, published_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (did, owner, name, store._json(definition), "draft", now, now, owner_role, created_by, None),
        )
    return {
        "id": did,
        "owner": owner,
        "name": name,
        "definition_json": definition,
        "status": "draft",
        "created_at": now,
        "updated_at": now,
        "owner_role": owner_role,
        "created_by": created_by,
        "published_at": None,
    }


# ── Read ─────────────────────────────────────────────────────────────────────


def get(store: Any, draft_id: str) -> dict[str, Any] | None:
    with store._conn() as c:
        row = store._fetchone(
            c, f"SELECT {_COL_SQL} FROM workflow_drafts WHERE id = ?", (draft_id,),
        )
    return _row_to_dict(row, store) if row else None


def list_paginated(
    store: Any,
    *,
    owner: str | None = None,
    template_id: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return drafts ordered by updated_at desc, paginated (default 20).

    Filters:
    - ``owner`` (preferred): exact match on the username that owns the draft.
    - ``template_id``: uses the jsonb ``->>`` accessor for PostgreSQL.
    """
    where: list[str] = []
    params: list[Any] = []
    if owner is not None:
        where.append("owner = ?")
        params.append(owner)
    if template_id is not None:
        where.append("definition_json->>'template_id' = ?")
        params.append(template_id)
    sql = f"SELECT {_COL_SQL} FROM workflow_drafts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
    params.extend([int(limit), int(offset)])
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    return [_row_to_dict(r, store) for r in rows]


# ── Update ───────────────────────────────────────────────────────────────────


def update(
    store: Any,
    draft_id: str,
    *,
    name: str | None = None,
    definition: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Update a draft. Returns the new row dict, or None if missing."""
    existing = get(store, draft_id)
    if existing is None:
        return None
    new_name = existing["name"] if name is None else name
    new_defn = existing["definition_json"] if definition is None else definition
    now = _now_iso()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE workflow_drafts SET name = ?, definition_json = ?, updated_at = ? WHERE id = ?",
            (new_name, store._json(new_defn), now, draft_id),
        )
    return get(store, draft_id)


def delete(store: Any, draft_id: str) -> bool:
    """Hard delete. Returns True iff a row was removed."""
    existing = get(store, draft_id)
    if existing is None:
        return False
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflow_drafts WHERE id = ?", (draft_id,))
    return True


def mark_published(store: Any, draft_id: str) -> dict[str, Any] | None:
    """Transition status draft → published and stamp ``published_at``."""
    now = _now_iso()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE workflow_drafts SET status = 'published', published_at = ?, updated_at = ? "
            "WHERE id = ?",
            (now, now, draft_id),
        )
    return get(store, draft_id)


__all__ = [
    "create",
    "get",
    "list_paginated",
    "update",
    "delete",
    "mark_published",
]
