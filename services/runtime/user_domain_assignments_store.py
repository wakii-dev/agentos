"""User↔domain skill_type assignments store (role-parameterization P0, §D-3).

Dual backend (Pg / in-memory), mirroring ``tenant_domains_store``. A row says:
``username`` may act in ``domain_id`` at ``skill_type`` rank within ``tenant_id``.

SECURITY (spec R-10, hard invariants):
  * NOT the tenant boundary — the request tenant comes ONLY from the verified
    JWT ``chain`` claim; reads here are always (username, tenant)-scoped so a
    row can narrow but never widen the token's tenant.
  * FAIL-CLOSED: a read error returns ``[]`` (deny under the new model) — the
    OPPOSITE polarity of ``tenant_domains`` (whose absence means "open
    catalog"). An assignment grants capability, so its absence must deny.
  * ``skill_type`` is validated against the closed code vocabulary
    (``role_skill_types.ROLE_SKILL_TYPES``) — the DB CHECK is the backstop.

Every write audits via ``Store.audit`` at the route layer (P2 admin UI); this
module stays route-agnostic. Cached via ``sot_cache`` namespace
``user_domain_assignments`` with a (tenant, username)-scoped key; writes
invalidate the touched user immediately.
"""
from __future__ import annotations

import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

_CACHE_NS = "user_domain_assignments"


class AssignmentError(Exception):
    """Base class for assignment errors."""


class AssignmentValidationError(AssignmentError):
    """Field failed validation (route → 422)."""


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryAssignmentStore:
    def __init__(self) -> None:
        # keyed by (username, tenant_id, domain_id, skill_type)
        self._rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def list_for_user(self, username: str, tenant_id: str) -> list[dict[str, Any]]:
        with _lock:
            rows = [dict(r) for (u, t, _, _), r in self._rows.items()
                    if u == username and t == tenant_id]
        return sorted(rows, key=lambda r: (r["domain_id"], r["skill_type"]))

    def list_for_domain(self, tenant_id: str, domain_id: str) -> list[dict[str, Any]]:
        with _lock:
            rows = [dict(r) for (_, t, d, _), r in self._rows.items()
                    if t == tenant_id and d == domain_id]
        return sorted(rows, key=lambda r: (r["username"], r["skill_type"]))

    def upsert(self, username: str, tenant_id: str, domain_id: str,
               skill_type: str, *, created_by: str) -> dict[str, Any]:
        with _lock:
            key = (username, tenant_id, domain_id, skill_type)
            existing = self._rows.get(key)
            row = {
                "username": username,
                "tenant_id": tenant_id,
                "domain_id": domain_id,
                "skill_type": skill_type,
                "created_by": existing["created_by"] if existing else created_by,
                "created_at": existing["created_at"] if existing else now_iso(),
            }
            self._rows[key] = row
            return dict(row)

    def delete(self, username: str, tenant_id: str, domain_id: str,
               skill_type: str) -> bool:
        with _lock:
            return self._rows.pop((username, tenant_id, domain_id, skill_type),
                                  None) is not None


class _PgAssignmentStore(PgConnMixin):
    def list_for_user(self, username: str, tenant_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM user_domain_assignments "
                "WHERE username = %s AND tenant_id = %s "
                "ORDER BY domain_id, skill_type",
                (username, tenant_id))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def list_for_domain(self, tenant_id: str, domain_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM user_domain_assignments "
                "WHERE tenant_id = %s AND domain_id = %s "
                "ORDER BY username, skill_type",
                (tenant_id, domain_id))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def upsert(self, username: str, tenant_id: str, domain_id: str,
               skill_type: str, *, created_by: str) -> dict[str, Any]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO user_domain_assignments "
                    "(username, tenant_id, domain_id, skill_type, created_by) "
                    "VALUES (%s, %s, %s, %s, %s) "
                    "ON CONFLICT (username, tenant_id, domain_id, skill_type) "
                    "DO NOTHING "
                    "RETURNING *",
                    (username, tenant_id, domain_id, skill_type, created_by),
                )
                row = cur.fetchone()
                if row is None:  # conflict path — row already exists; read it back
                    cur.execute(
                        "SELECT * FROM user_domain_assignments "
                        "WHERE username = %s AND tenant_id = %s "
                        "AND domain_id = %s AND skill_type = %s",
                        (username, tenant_id, domain_id, skill_type))
                    row = cur.fetchone()
            conn.commit()
        return _serialize(row)

    def delete(self, username: str, tenant_id: str, domain_id: str,
               skill_type: str) -> bool:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM user_domain_assignments "
                    "WHERE username = %s AND tenant_id = %s "
                    "AND domain_id = %s AND skill_type = %s",
                    (username, tenant_id, domain_id, skill_type))
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    val = out.get("created_at")
    if val is not None and not isinstance(val, str):
        out["created_at"] = val.isoformat()
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgAssignmentStore | _InMemoryAssignmentStore | None = None


def _get_store() -> _PgAssignmentStore | _InMemoryAssignmentStore:
    global _store
    if _store is None:
        _store = select_backend(_PgAssignmentStore, _InMemoryAssignmentStore)
    return _store


def reset_store() -> None:
    global _store
    with _lock:
        _store = None
    try:
        from .sot_cache import invalidate

        invalidate(_CACHE_NS)
    except Exception:  # noqa: BLE001 - best-effort cache bust on reset
        pass


def _cache_key(tenant_id: str, username: str) -> str:
    return f"{tenant_id}\x1f{username}"


def _invalidate_user(tenant_id: str, username: str) -> None:
    try:
        from .sot_cache import invalidate

        invalidate(_CACHE_NS, _cache_key(tenant_id, username))
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass


# ── Public API ───────────────────────────────────────────────────────────────

def _validate(username: str, tenant_id: str, domain_id: str | None = None,
              skill_type: str | None = None) -> tuple[str, str, str, str]:
    uname = (username or "").strip()
    tid = (tenant_id or "").strip()
    did = (domain_id or "").strip().lower() if domain_id is not None else ""
    arch = (skill_type or "").strip().lower() if skill_type is not None else ""
    if not uname:
        raise AssignmentValidationError("username is required")
    if not tid:
        raise AssignmentValidationError("tenant_id is required")
    if domain_id is not None and not did:
        raise AssignmentValidationError("domain_id is required")
    if skill_type is not None:
        from services.runtime._engine_stub import EngineRemovedClass
        ROLE_SKILL_TYPES = EngineRemovedClass

        if arch not in ROLE_SKILL_TYPES:
            raise AssignmentValidationError(
                f"skill_type must be one of {sorted(ROLE_SKILL_TYPES)}, got {arch!r}")
    return uname, tid, did, arch


def list_for_user(username: str, tenant_id: str) -> list[dict[str, Any]]:
    """All assignment rows for (username, tenant). FAIL-CLOSED: empty on any
    error — an assignment GRANTS capability, so unreadable means none. Cached
    per (tenant, user); writes invalidate immediately."""
    uname = (username or "").strip()
    tid = (tenant_id or "").strip()
    if not uname or not tid:
        return []

    def _loader() -> list[dict[str, Any]]:
        try:
            return _get_store().list_for_user(uname, tid)
        except Exception:  # noqa: BLE001 - fail-closed: unreadable grants = no grants
            return []

    try:
        from .sot_cache import cached_get

        return cached_get(_CACHE_NS, _cache_key(tid, uname), _loader)
    except Exception:  # noqa: BLE001 - cache unavailable → direct (still fail-closed)
        return _loader()


def assigned_pairs(username: str, tenant_id: str) -> set[tuple[str, str]]:
    """The (domain_id, skill_type) pairs assigned to a user — evaluator hot path."""
    return {(r["domain_id"], r["skill_type"]) for r in list_for_user(username, tenant_id)}


def list_for_domain(tenant_id: str, domain_id: str) -> list[dict[str, Any]]:
    """Admin listing: every assignment in a domain (per tenant). Fail-closed."""
    tid = (tenant_id or "").strip()
    did = (domain_id or "").strip().lower()
    if not tid or not did:
        return []
    try:
        return _get_store().list_for_domain(tid, did)
    except Exception:  # noqa: BLE001 - fail-closed listing
        return []


def add_assignment(username: str, tenant_id: str, domain_id: str, skill_type: str,
                   *, created_by: str) -> dict[str, Any]:
    """Grant (domain, skill_type) to a user within a tenant. Idempotent upsert."""
    uname, tid, did, arch = _validate(username, tenant_id, domain_id, skill_type)
    with _lock:
        row = _get_store().upsert(uname, tid, did, arch,
                                  created_by=(created_by or "").strip() or "system")
    _invalidate_user(tid, uname)
    return row


def remove_assignment(username: str, tenant_id: str, domain_id: str,
                      skill_type: str) -> bool:
    """Revoke one (domain, skill_type) grant. Returns whether a row was removed.
    Cache invalidation makes revocation live immediately on every replica."""
    uname, tid, did, arch = _validate(username, tenant_id, domain_id, skill_type)
    with _lock:
        removed = _get_store().delete(uname, tid, did, arch)
    _invalidate_user(tid, uname)
    return removed
