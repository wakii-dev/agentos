"""Repository for ``tasks`` + ``contributions`` (T2 — Phase 4B Work Inbox).

Owns every SELECT / INSERT / UPDATE / DELETE against the two tables. The
FastAPI route layer in ``services/api/app.py`` is a thin wrapper around these
functions — keeps SQL out of the request handlers and makes the repo
unit-testable against any Store-compatible connection (Postgres in prod /
SQLite in tests).

Soft-delete policy
------------------
``delete_task`` flips ``status`` to ``'cancelled'`` and sets
``completed_at``. Hard-delete is deliberately avoided so the contributions
audit trail (FK ``contributions.task_id``) is never orphaned.

ID strategy
-----------
- Postgres: UUID v4 generated server-side via ``gen_random_uuid()`` default.
- SQLite (tests): generated client-side via ``uuid.uuid4()`` and inserted as
  TEXT. Both dialects accept the same string representation.

UTC timestamps
--------------
Always returned as ISO-8601 strings. Postgres ``timestamptz`` rows are
serialised by ``_serialise_row``; SQLite already stores TEXT.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from services.time_utils import utc_now_iso as _now_iso


# Allowed statuses — mirrored in the DDL CHECK constraint.
_ALLOWED_STATUSES: frozenset[str] = frozenset({
    "pending", "claimed", "in_progress", "completed", "cancelled",
})

# Allowed roles for a contribution — mirrored in the DDL CHECK constraint.
_ALLOWED_ROLES: frozenset[str] = frozenset({
    "contributor", "reviewer", "accountable", "delegator",
})


_COLS = (
    "id",
    "parent_task_id",
    "title",
    "description",
    "status",
    "assigned_worker_id",
    "creator_role",
    "priority",
    "due_at",
    "payload",
    "created_at",
    "updated_at",
    "completed_at",
    "tenant_id",
)


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _serialise_row(row: Any) -> dict[str, Any]:
    """Convert a Store row (psycopg dict cursor) to a plain dict.

    Parses ``payload`` from TEXT → dict if stored as string. Serialises
    ``datetime`` → ISO string so the FastAPI response layer never has to
    think about it.
    """
    if hasattr(row, "keys"):
        d = {k: row[k] for k in row.keys()}
    else:
        d = dict(zip(_COLS, row))
    payload = d.get("payload")
    if isinstance(payload, str):
        try:
            d["payload"] = json.loads(payload) if payload else {}
        except (json.JSONDecodeError, TypeError):
            d["payload"] = {}
    elif payload is None:
        d["payload"] = {}
    # uuid / datetime → str (psycopg returns UUID / datetime objects).
    for k in ("id", "parent_task_id", "assigned_worker_id"):
        if d.get(k) is not None and not isinstance(d[k], str):
            d[k] = str(d[k])
    for k in ("due_at", "created_at", "updated_at", "completed_at"):
        v = d.get(k)
        if v is not None and not isinstance(v, str):
            d[k] = v.isoformat() if hasattr(v, "isoformat") else str(v)
    return d


# ── Create ───────────────────────────────────────────────────────────────────


def create_task(
    store: Any,
    *,
    title: str,
    description: str = "",
    creator_role: str = "",
    assigned_worker_id: str | None = None,
    parent_task_id: str | None = None,
    priority: int = 0,
    due_at: str | None = None,
    payload: dict[str, Any] | None = None,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Insert a new task row. Returns the freshly-fetched row as a dict.

    ``assigned_worker_id`` (when not None) MUST exist in ``workers.worker_id``
    or the FK constraint will raise. Callers should validate before invoking.
    ``tenant_id`` (JWT chain claim) stamps the owning tenant — the hard
    multi-tenant boundary. Routes MUST pass it; defaults None for back-compat.
    """
    if not title or not title.strip():
        raise ValueError("title must be a non-empty string")
    payload = payload or {}
    tid = _new_uuid()
    now = _now_iso()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO tasks "
            "(id, parent_task_id, title, description, status, "
            " assigned_worker_id, creator_role, priority, due_at, "
            " payload, created_at, updated_at, completed_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tid, parent_task_id, title, description, "pending",
                assigned_worker_id, creator_role, int(priority), due_at,
                store._json(payload), now, now, None,
                str(tenant_id) if tenant_id is not None else None,
            ),
        )
    # The follow-up SELECT is tenant-scoped so create returns the stamped row.
    return _require(get_task(store, tid, tenant_id=tenant_id), tid)


# ── Read ─────────────────────────────────────────────────────────────────────


def get_task(
    store: Any, task_id: str, tenant_id: str | None = None,
) -> dict[str, Any] | None:
    """Fetch one task by id. When ``tenant_id`` is supplied the lookup is
    tenant-scoped (``WHERE id = ? AND tenant_id = ?``) so a cross-tenant id (and
    any legacy NULL-tenant row) returns ``None`` → route 404, no existence leak."""
    sql = "SELECT * FROM tasks WHERE id = ?"
    params: list[Any] = [task_id]
    if tenant_id is not None:
        sql += " AND tenant_id = ?"
        params.append(str(tenant_id))
    with store._conn() as c:
        row = store._fetchone(c, sql, tuple(params))
    return _serialise_row(row) if row else None


def list_tasks(
    store: Any,
    *,
    status: str | None = None,
    assigned_worker_id: str | None = None,
    creator_role: str | None = None,
    page: int = 1,
    page_size: int = 20,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    """Return paginated task rows ordered by created_at DESC.

    Response shape::

        {
          "items": [TaskRead, ...],
          "page": 1,
          "page_size": 20,
          "total": 42,
          "filters_applied": {...},
        }
    """
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    offset = (page - 1) * page_size

    where: list[str] = []
    params: list[Any] = []
    if tenant_id is not None:
        # STRICT tenant scope (hard isolation): only this tenant's rows; legacy
        # NULL-tenant rows are hidden from every tenant by design.
        where.append("tenant_id = ?")
        params.append(str(tenant_id))
    if status is not None:
        where.append("status = ?")
        params.append(status)
    if assigned_worker_id is not None:
        where.append("assigned_worker_id = ?")
        params.append(assigned_worker_id)
    if creator_role is not None:
        where.append("creator_role = ?")
        params.append(creator_role)

    base_sql = "FROM tasks"
    if where:
        base_sql += " WHERE " + " AND ".join(where)

    with store._conn() as c:
        count_row = store._fetchone(
            c, f"SELECT COUNT(*) AS n {base_sql}", tuple(params),
        )
        if count_row is None:
            total = 0
        else:
            # psycopg dict cursor returns a dict; handle both key access styles.
            total = (
                count_row["n"] if hasattr(count_row, "keys")
                else count_row[0]
            )
        rows = store._fetchall(
            c,
            f"SELECT * {base_sql} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            tuple([*params, page_size, offset]),
        )
    items = [_serialise_row(r) for r in rows]
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": int(total),
        "filters_applied": {
            k: v for k, v in (
                ("status", status),
                ("assigned_worker_id", assigned_worker_id),
                ("creator_role", creator_role),
            ) if v is not None
        },
    }


# ── Update ───────────────────────────────────────────────────────────────────


def update_task(
    store: Any,
    task_id: str,
    *,
    title: str | None = None,
    description: str | None = None,
    status: str | None = None,
    assigned_worker_id: str | None = None,
    priority: int | None = None,
    due_at: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """PATCH-style update. Only the supplied fields are touched.

    ``None`` means "do not change". To explicitly clear ``due_at`` /
    ``assigned_worker_id``, callers must use the dedicated wrappers (not
    supported through this generic patch — keeps the API simple for the v1
    Inbox).
    """
    existing = get_task(store, task_id)
    if existing is None:
        return None
    sets: list[str] = []
    params: list[Any] = []
    if title is not None:
        sets.append("title = ?")
        params.append(title)
    if description is not None:
        sets.append("description = ?")
        params.append(description)
    if status is not None:
        if status not in _ALLOWED_STATUSES:
            raise ValueError(
                f"status '{status}' not in {sorted(_ALLOWED_STATUSES)}"
            )
        sets.append("status = ?")
        params.append(status)
        # When status flips to completed and completed_at not yet set, stamp it.
        if status == "completed" and existing.get("completed_at") is None:
            sets.append("completed_at = ?")
            params.append(_now_iso())
    if assigned_worker_id is not None:
        sets.append("assigned_worker_id = ?")
        params.append(assigned_worker_id)
    if priority is not None:
        sets.append("priority = ?")
        params.append(int(priority))
    if due_at is not None:
        sets.append("due_at = ?")
        params.append(due_at)
    if payload is not None:
        sets.append("payload = ?")
        params.append(store._json(payload))

    if not sets:
        return existing  # nothing to do — return current

    # Always bump updated_at (Postgres has a trigger; SQLite doesn't).
    sets.append("updated_at = ?")
    params.append(_now_iso())
    params.append(task_id)

    with store._conn() as c:
        store._exec(
            c,
            f"UPDATE tasks SET {', '.join(sets)} WHERE id = ?",
            tuple(params),
        )
    return get_task(store, task_id)


# ── Claim ────────────────────────────────────────────────────────────────────


def claim_task(
    store: Any, task_id: str, worker_id: str,
) -> dict[str, Any] | None:
    """Atomically transition ``pending → claimed`` for one worker.

    Returns the post-claim row on success, ``None`` if the task does not
    exist. Raises :class:`ValueError` if the task is already claimed or in a
    non-claimable status.
    """
    existing = get_task(store, task_id)
    if existing is None:
        return None
    if existing["status"] != "pending":
        raise ValueError(
            f"task {task_id} is in status '{existing['status']}', cannot claim"
        )
    if existing.get("assigned_worker_id") and existing["assigned_worker_id"] != worker_id:
        raise ValueError(
            f"task {task_id} is already assigned to "
            f"'{existing['assigned_worker_id']}'"
        )
    now = _now_iso()
    with store._conn() as c:
        # Atomic guard: WHERE status='pending' AND (assigned IS NULL OR =?).
        # Returns rowcount=0 if someone else won the race.
        cur = store._exec(
            c,
            "UPDATE tasks SET status = ?, assigned_worker_id = ?, updated_at = ? "
            "WHERE id = ? AND status = 'pending' "
            "AND (assigned_worker_id IS NULL OR assigned_worker_id = ?)",
            ("claimed", worker_id, now, task_id, worker_id),
        )
        if cur.rowcount == 0:
            raise ValueError(
                f"task {task_id} was claimed by another worker concurrently"
            )
    return get_task(store, task_id)


# ── Complete ─────────────────────────────────────────────────────────────────


def complete_task(
    store: Any,
    task_id: str,
    *,
    worker_id: str,
    role: str = "contributor",
    action: str = "complete",
    evidence_uri: str | None = None,
    contribution_payload: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Mark a task ``completed`` AND insert a row into ``contributions``.

    Returns the post-complete row on success, ``None`` if the task is missing.
    Both writes happen inside a single ``store._conn()`` block so they share
    the autocommit boundary (and either both land or both roll back if any
    raises). ``role`` must be in the closed set; ``action`` is free-form text.
    """
    if role not in _ALLOWED_ROLES:
        raise ValueError(f"role '{role}' not in {sorted(_ALLOWED_ROLES)}")
    existing = get_task(store, task_id)
    if existing is None:
        return None
    if existing["status"] in ("completed", "cancelled"):
        raise ValueError(
            f"task {task_id} is already in terminal status '{existing['status']}'"
        )
    now = _now_iso()
    payload = contribution_payload or {}
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE tasks SET status = ?, completed_at = ?, updated_at = ? "
            "WHERE id = ?",
            ("completed", now, now, task_id),
        )
        # Phase-2a: stamp tenant_id from the owning task. This contribution has
        # no run_id (it is task-scoped), so the run-via backfill can never resolve
        # it — stamp it directly here from the task's tenant.
        store._exec(
            c,
            "INSERT INTO contributions "
            "(run_id, step_id, invocation_id, task_id, worker_id, role, "
            " action, evidence_uri, payload, decided_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                None, None, None, task_id, worker_id, role,
                action, evidence_uri, store._json(payload), now,
                existing.get("tenant_id"),
            ),
        )
    return get_task(store, task_id)


# ── Delete (soft) ────────────────────────────────────────────────────────────


def delete_task(store: Any, task_id: str) -> bool:
    """Soft-delete: flip ``status`` to ``'cancelled'``, stamp ``completed_at``.

    Returns ``True`` iff a row transitioned. Already-cancelled / already-
    completed rows return ``False`` (idempotent — second cancel is no-op).
    """
    existing = get_task(store, task_id)
    if existing is None or existing["status"] in ("cancelled", "completed"):
        return False
    now = _now_iso()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE tasks SET status = 'cancelled', completed_at = ?, "
            "updated_at = ? WHERE id = ?",
            (now, now, task_id),
        )
    return True


# ── Contributions read helper ────────────────────────────────────────────────


def list_contributions_for_task(
    store: Any, task_id: str,
) -> list[dict[str, Any]]:
    """List contribution rows for a given task, ordered by decided_at ASC."""
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT id, run_id, step_id, invocation_id, task_id, worker_id, "
            "       role, action, evidence_uri, payload, decided_at "
            "FROM contributions WHERE task_id = ? "
            "ORDER BY decided_at ASC, id ASC",
            (task_id,),
        )
    out: list[dict[str, Any]] = []
    for r in rows:
        if hasattr(r, "keys"):
            d = {k: r[k] for k in r.keys()}
        else:
            d = dict(r)
        pl = d.get("payload")
        if isinstance(pl, str):
            try:
                d["payload"] = json.loads(pl) if pl else {}
            except (json.JSONDecodeError, TypeError):
                d["payload"] = {}
        elif pl is None:
            d["payload"] = {}
        for k in ("task_id", "worker_id"):
            if d.get(k) is not None and not isinstance(d[k], str):
                d[k] = str(d[k])
        v = d.get("decided_at")
        if v is not None and not isinstance(v, str) and hasattr(v, "isoformat"):
            d["decided_at"] = v.isoformat()
        out.append(d)
    return out


# ── Internal helper ──────────────────────────────────────────────────────────


def _require(row: Optional[dict[str, Any]], task_id: str) -> dict[str, Any]:
    if row is None:
        raise RuntimeError(
            f"tasks repo invariant violated: task {task_id} just-inserted but "
            "follow-up SELECT returned no row"
        )
    return row


__all__ = [
    "create_task",
    "get_task",
    "list_tasks",
    "update_task",
    "claim_task",
    "complete_task",
    "delete_task",
    "list_contributions_for_task",
]
