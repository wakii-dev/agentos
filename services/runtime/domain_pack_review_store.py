"""Domain-pack review queue store (honest-gaps closeout R-D1).

Dual backend, mirroring ``runtime/agent_types/proposals.py``:
  - Postgres-backed when ``AGENTOPS_DB_URL`` is a ``postgresql://`` URL
    (multi-replica safe, survives pod restart, hard tenant-isolated).
  - In-memory fallback for tests / dev (no DB required).

The route layer (``services/api/routes_domain_pack_review.py``) owns auth +
tenant scoping and calls these functions; this module owns persistence only.
Every read/write is ``tenant_id``-scoped — a caller never sees or mutates a row
outside their tenant (the status-guarded transitions also keep approve/reject
multi-replica safe via the DB ``WHERE ... AND status = %s`` predicate).
"""
from __future__ import annotations

import threading
import uuid
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

# Guards the read-modify-write transitions in the in-memory backend (the Pg
# backend relies on the DB's status-guarded UPDATE for cross-replica safety).
_lock = threading.RLock()


def _new_id() -> str:
    return f"dpr_{uuid.uuid4().hex[:12]}"


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryReviewStore:
    """In-memory review store for tests/dev (no DB required)."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}

    def insert(self, row: dict[str, Any]) -> None:
        self._rows[row["id"]] = dict(row)

    def list_pending(self, tenant_id: str) -> list[dict[str, Any]]:
        rows = [
            dict(r) for r in self._rows.values()
            if r["tenant_id"] == tenant_id and r["status"] == "pending"
        ]
        return sorted(rows, key=lambda r: r["created_at"])

    def get(self, review_id: str, tenant_id: str) -> dict[str, Any] | None:
        row = self._rows.get(review_id)
        if row is None or row["tenant_id"] != tenant_id:
            return None
        return dict(row)

    def transition(self, review_id: str, tenant_id: str, *, status: str,
                   reviewed_by: str, reason: str) -> bool:
        """Move a row pending → ``status`` only if it is still pending AND in the
        caller's tenant. Returns True on success, False if another writer already
        moved it (mirrors the Pg status-guarded UPDATE)."""
        with _lock:
            row = self._rows.get(review_id)
            if row is None or row["tenant_id"] != tenant_id:
                return False
            if row["status"] != "pending":
                return False
            row["status"] = status
            row["reviewed_by"] = reviewed_by
            row["reason"] = reason
            row["reviewed_at"] = now_iso()
            return True


class _PgReviewStore(PgConnMixin):
    """PostgreSQL-backed review store. Columnar (``tenant_id``/``status`` promoted
    out of the JSONB ``pack_manifest`` blob) for indexed, tenant-scoped reads."""

    def insert(self, row: dict[str, Any]) -> None:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO domain_pack_review "
                    "(id, pack_name, pack_manifest, submitted_by, tenant_id, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (row["id"], row["pack_name"], Json(row["pack_manifest"]),
                     row["submitted_by"], row["tenant_id"], row["status"]),
                )
            conn.commit()

    def list_pending(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM domain_pack_review "
                    "WHERE tenant_id = %s AND status = 'pending' ORDER BY created_at",
                    (tenant_id,),
                )
                rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, review_id: str, tenant_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM domain_pack_review WHERE id = %s AND tenant_id = %s",
                    (review_id, tenant_id),
                )
                row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def transition(self, review_id: str, tenant_id: str, *, status: str,
                   reviewed_by: str, reason: str) -> bool:
        """Status-guarded UPDATE — two replicas cannot both win the
        pending→decided transition, and the tenant predicate keeps it isolated."""
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE domain_pack_review "
                    "SET status = %s, reviewed_by = %s, reason = %s, reviewed_at = NOW() "
                    "WHERE id = %s AND tenant_id = %s AND status = 'pending'",
                    (status, reviewed_by, reason, review_id, tenant_id),
                )
                changed = cur.rowcount
            conn.commit()
        return changed == 1


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalise a psycopg dict_row to the JSON-safe public shape (timestamps →
    ISO strings so the route returns the same shape from both backends)."""
    out = dict(row)
    for key in ("created_at", "reviewed_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgReviewStore | _InMemoryReviewStore | None = None


def _get_store() -> _PgReviewStore | _InMemoryReviewStore:
    global _store
    if _store is None:
        _store = select_backend(_PgReviewStore, _InMemoryReviewStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (for tests). Drops the singleton so the next call
    re-selects the backend from ``AGENTOPS_DB_URL``; the in-memory backend's rows
    are cleared as a side effect."""
    global _store
    with _lock:
        _store = None


# ── Public API ───────────────────────────────────────────────────────────────

def submit_review(pack_name: str, pack_manifest: dict, *, submitted_by: str,
                  tenant_id: str) -> dict[str, Any]:
    """Persist a new pending review item. ``tenant_id`` comes from the caller's
    verified identity (never the client body)."""
    row: dict[str, Any] = {
        "id": _new_id(),
        "pack_name": pack_name,
        "pack_manifest": pack_manifest,
        "submitted_by": submitted_by,
        "tenant_id": tenant_id,
        "status": "pending",
        "reviewed_by": "",
        "reason": "",
        "created_at": now_iso(),
        "reviewed_at": None,
    }
    _get_store().insert(row)
    return row


def list_pending(tenant_id: str) -> list[dict[str, Any]]:
    """List pending review items for one tenant (oldest first)."""
    return _get_store().list_pending(tenant_id)


def get_review(review_id: str, tenant_id: str) -> dict[str, Any] | None:
    """Fetch one review item within the caller's tenant (None if missing / cross-tenant)."""
    return _get_store().get(review_id, tenant_id)


def approve_review(review_id: str, tenant_id: str, *, reviewed_by: str) -> dict[str, Any]:
    """Approve a pending item. Raises ``KeyError`` if missing (in tenant scope),
    ``ValueError`` if not pending."""
    return _decide(review_id, tenant_id, status="approved", reviewed_by=reviewed_by, reason="")


def reject_review(review_id: str, tenant_id: str, *, reviewed_by: str,
                  reason: str) -> dict[str, Any]:
    """Reject a pending item with a reason. Raises ``KeyError`` if missing,
    ``ValueError`` if not pending."""
    return _decide(review_id, tenant_id, status="rejected", reviewed_by=reviewed_by, reason=reason)


def _decide(review_id: str, tenant_id: str, *, status: str, reviewed_by: str,
            reason: str) -> dict[str, Any]:
    with _lock:
        store = _get_store()
        existing = store.get(review_id, tenant_id)
        if existing is None:
            raise KeyError(f"review {review_id} not found")
        if existing["status"] != "pending":
            raise ValueError(f"review {review_id} is not pending (status={existing['status']})")
        if not store.transition(review_id, tenant_id, status=status,
                                 reviewed_by=reviewed_by, reason=reason):
            # Lost the race to a concurrent reviewer (another replica decided it).
            raise ValueError(f"review {review_id} is not pending (concurrent decision)")
        decided = store.get(review_id, tenant_id)
        if decided is None:  # pragma: no cover - row vanished mid-transition
            raise KeyError(f"review {review_id} not found")
        return decided
