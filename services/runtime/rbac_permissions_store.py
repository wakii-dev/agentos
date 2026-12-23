"""RBAC permission→roles matrix store (config-sot P4, §3D).

Dual backend (Pg / in-memory), mirroring ``nist_store`` / ``tenant_registry``.
SoT for the per-permission allowed-role set: the ~20 scattered endpoint role
tuples are now DB-overridable rows, while the role IDENTITIES stay in code
(``services.api.auth.VALID_ROLES``).

RESOLUTION (the hot path — checked per request):

  ``get_roles(permission_key)`` → **DB override → code default**.
  * A DB row → its ``roles`` (sanitised to ⊆ VALID_ROLES; never empty — an empty
    override falls back to the code default so a bad row can't lock everyone out).
  * No row / DB unavailable / read error → the in-code default tuple
    (``permissions.default_roles``). FAIL-SAFE DENY: the fallback is NEVER broader
    than the code default, so a DB miss can only ever grant the originally-intended
    role set — never more.
  Cached with a short TTL (it is on every gated request). On a DB error we return
  the CODE DEFAULT directly (we never cache a permissive value).

WRITE (``set_roles``) — admin only, at the route layer:
  * ``roles`` must be a non-empty SUBSET of VALID_ROLES (reject an unknown/typo
    role — a role that never matches could silently lock an endpoint out, and an
    unknown role must not be storable).
  * ADMIN-FLOOR permissions (``permissions.is_admin_floor``) MUST keep
    ``platform.admin`` — a write that would orphan admin access is refused (an
    admin can never lock all admins out).
  * Each write appends the prior row to ``rbac_permissions_history`` + bumps the
    version (audited at the route layer too).

``roles`` is JSONB stored via psycopg ``Json`` (a JSON array — no Python-bool type
mismatch class). reset_store / reset_cache clear state for tests.
"""
from __future__ import annotations

import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

# sot_cache namespace for the resolved-roles cache. "rbac" is a SECURITY namespace
# in sot_cache (shorter TTL backstop + never-cache-a-failed-load), and set_roles
# invalidates it on every successful write so an admin edit takes effect immediately
# on every replica (no TTL wait).
_CACHE_NAMESPACE = "rbac"


class RbacError(Exception):
    """Base class for RBAC-store errors."""


class RbacValidationError(RbacError):
    """A write failed validation (route → 422): unknown role, empty set, or an
    admin-floor permission that would orphan ``platform.admin``."""


class RbacNotFoundError(RbacError):
    """A write targeted a permission_key that is not in the registry (route → 404)."""


# ── Validation helpers (shared by both backends + the public API) ─────────────

def _valid_roles() -> frozenset[str]:
    from services.api.auth import VALID_ROLES
    return VALID_ROLES


def _open_to_all_roles() -> list[str]:
    """The dynamic role set of an open-to-all permission: the current VALID_ROLES
    MINUS the implicit (server-derived) roles — spec v3-identity-access-layer D-2.
    "Any app role" must never silently widen to every tenant member."""
    from services.api.auth import IMPLICIT_ROLES
    return sorted(_valid_roles() - IMPLICIT_ROLES)


def _implicit_on_admin_floor(permission_key: str, roles: Any) -> list[str]:
    """Implicit roles a role list would put on an ADMIN-CLASS permission. Admin
    access must trace to an explicitly assigned person (RAI L3+, OQ-4), never to a
    baseline every tenant member gets — the generic admin-floor rule, not a
    per-permission special case."""
    from services.api.auth import IMPLICIT_ROLES
    from services.api.auth.permissions import is_admin_floor
    if not is_admin_floor(permission_key):
        return []
    return sorted({r for r in roles if isinstance(r, str)} & IMPLICIT_ROLES)


def _sanitise_override(permission_key: str, roles: Any) -> list[str] | None:
    """Project a stored override role list to a SAFE set for resolution.

    Returns the subset of ``roles`` that are in VALID_ROLES, de-duplicated and
    order-preserving. Returns ``None`` (→ caller falls back to code default) when
    the override is malformed / empty / has no valid role left — so a bad DB row
    can NEVER grant nothing-matches-everyone or an unknown role; it degrades to
    the originally-intended code default (fail-safe)."""
    if not isinstance(roles, (list, tuple)):
        return None
    valid = _valid_roles()
    # Defence in depth: a row written around the store (SQL by hand) can never put
    # an implicit role on an admin-class permission — it is dropped at resolution.
    banned = set(_implicit_on_admin_floor(permission_key, roles))
    out: list[str] = []
    for r in roles:
        if isinstance(r, str) and r in valid and r not in banned and r not in out:
            out.append(r)
    return out or None


def _validate_write(permission_key: str, roles: list[str]) -> list[str]:
    """Validate a SET write (admin). Raises RbacValidationError on any problem.

    * roles must be a non-empty list of strings, all ∈ VALID_ROLES (reject
      unknown/typo — never storable).
    * admin-floor permission MUST keep ``platform.admin`` (no orphaning admins)
      and MUST NOT carry an implicit role (``tenant.member``) — see
      :func:`_implicit_on_admin_floor`."""
    from services.api.auth.permissions import ADMIN_FLOOR_ROLE, is_admin_floor
    if not isinstance(roles, (list, tuple)) or not roles:
        raise RbacValidationError("roles must be a non-empty list")
    valid = _valid_roles()
    cleaned: list[str] = []
    for r in roles:
        if not isinstance(r, str):
            raise RbacValidationError(f"role must be a string, got {type(r).__name__}")
        if r not in valid:
            raise RbacValidationError(
                f"unknown role {r!r}; must be in VALID_ROLES ({sorted(valid)})")
        if r not in cleaned:
            cleaned.append(r)
    if is_admin_floor(permission_key) and ADMIN_FLOOR_ROLE not in cleaned:
        raise RbacValidationError(
            f"permission {permission_key!r} is admin-class; {ADMIN_FLOOR_ROLE!r} "
            "may not be removed (would orphan admin access)")
    implicit = _implicit_on_admin_floor(permission_key, cleaned)
    if implicit:
        raise RbacValidationError(
            f"permission {permission_key!r} is admin-class; implicit role(s) "
            f"{implicit} may not be granted on it (admin access must be assigned "
            "per person, not derived from tenant membership)")
    return cleaned


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryRbacStore:
    """In-memory backend. Seeded from the in-code permission registry so it mirrors
    the migration seed exactly (single source of seed)."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = self._seed_rows()
        self._history: list[dict[str, Any]] = []

    @staticmethod
    def _seed_rows() -> dict[str, dict[str, Any]]:
        from services.api.auth.permissions import PERMISSIONS
        now = now_iso()
        return {
            p.key: {
                "permission_key": p.key,
                "roles": list(p.default_roles),
                "label": p.label,
                "version": 1,
                "updated_by": "seed",
                "updated_at": now,
            }
            for p in PERMISSIONS.values()
        }

    def get(self, permission_key: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(permission_key)
            return dict(row) if row else None

    def list_all(self) -> list[dict[str, Any]]:
        with _lock:
            return sorted((dict(r) for r in self._rows.values()),
                          key=lambda r: r["permission_key"])

    def set(self, permission_key: str, roles: list[str], updated_by: str) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(permission_key)
            if row is not None:
                self._history.append({**row})
                version = int(row["version"]) + 1
                label = row["label"]
            else:
                version = 1
                from services.api.auth.permissions import PERMISSIONS
                label = PERMISSIONS[permission_key].label
            new_row = {
                "permission_key": permission_key,
                "roles": list(roles),
                "label": label,
                "version": version,
                "updated_by": updated_by,
                "updated_at": now_iso(),
            }
            self._rows[permission_key] = new_row
            return dict(new_row)

    def list_history(self, permission_key: str) -> list[dict[str, Any]]:
        with _lock:
            return sorted((dict(h) for h in self._history
                           if h["permission_key"] == permission_key),
                          key=lambda h: h["version"], reverse=True)


class _PgRbacStore(PgConnMixin):
    def get(self, permission_key: str) -> dict[str, Any] | None:
        # version is NOT a column on rbac_permissions — it is derived from the
        # history depth (every superseded version is archived to
        # rbac_permissions_history), mirroring set()'s own (history count + 1)
        # computation. Without this, get()/list_all() reported version=1 forever
        # on Postgres while set()'s response showed the real version (a PG-only
        # divergence from the in-memory backend, which stores version on the row).
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT r.*, "
                "(SELECT COUNT(*) FROM rbac_permissions_history h "
                " WHERE h.permission_key = r.permission_key) + 1 AS version "
                "FROM rbac_permissions r WHERE r.permission_key = %s",
                (permission_key,))
            row = cur.fetchone()
        return _serialize(row) if row else None

    def list_all(self) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT r.*, "
                "(SELECT COUNT(*) FROM rbac_permissions_history h "
                " WHERE h.permission_key = r.permission_key) + 1 AS version "
                "FROM rbac_permissions r ORDER BY r.permission_key")
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def set(self, permission_key: str, roles: list[str], updated_by: str) -> dict[str, Any]:
        from psycopg.types.json import Json
        from services.api.auth.permissions import PERMISSIONS
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM rbac_permissions WHERE permission_key = %s FOR UPDATE",
                    (permission_key,))
                cur_row = cur.fetchone()
                if cur_row is not None:
                    # Append the prior row to history, then UPDATE (version bump).
                    # The persisted version is the count of prior history rows + 1
                    # (history holds every superseded version).
                    cur.execute(
                        "SELECT COUNT(*) AS n FROM rbac_permissions_history "
                        "WHERE permission_key = %s", (permission_key,))
                    prior_version = int(cur.fetchone()["n"]) + 1
                    cur.execute(
                        "INSERT INTO rbac_permissions_history "
                        "(permission_key, roles, label, version, updated_by) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (cur_row["permission_key"], Json(_role_list(cur_row["roles"])),
                         cur_row["label"], prior_version, cur_row["updated_by"]),
                    )
                    new_version = prior_version + 1
                    cur.execute(
                        "UPDATE rbac_permissions "
                        "SET roles = %s, updated_by = %s, updated_at = NOW() "
                        "WHERE permission_key = %s RETURNING *",
                        (Json(list(roles)), updated_by, permission_key),
                    )
                    row = cur.fetchone()
                    row["version"] = new_version
                else:
                    label = PERMISSIONS[permission_key].label
                    cur.execute(
                        "INSERT INTO rbac_permissions "
                        "(permission_key, roles, label, updated_by) "
                        "VALUES (%s, %s, %s, %s) RETURNING *",
                        (permission_key, Json(list(roles)), label, updated_by),
                    )
                    row = cur.fetchone()
                    row["version"] = 1
            conn.commit()
        return _serialize(row)

    def list_history(self, permission_key: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM rbac_permissions_history WHERE permission_key = %s "
                "ORDER BY version DESC", (permission_key,))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]


def _role_list(roles: Any) -> list[str]:
    return list(roles) if isinstance(roles, (list, tuple)) else []


def _row_version(row: dict[str, Any]) -> int:
    v = row.get("version")
    return int(v) if isinstance(v, int) else 1


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    val = out.get("updated_at")
    if val is not None and not isinstance(val, str):
        out["updated_at"] = val.isoformat()
    if out.get("roles") is None:
        out["roles"] = []
    out["version"] = _row_version(out)
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgRbacStore | _InMemoryRbacStore | None = None


def _get_store() -> _PgRbacStore | _InMemoryRbacStore:
    global _store
    if _store is None:
        _store = select_backend(_PgRbacStore, _InMemoryRbacStore)
    return _store


def reset_store() -> None:
    """Drop the store singleton (tests; also re-reads AGENTOS_DB_URL)."""
    global _store
    with _lock:
        _store = None
    reset_cache()


# ── get_roles cache ──────────────────────────────────────────────────────────


def reset_cache() -> None:
    """Drop the resolved-roles cache. Delegates to the unified sot_cache invalidate
    (event-based) so an admin RBAC edit / test reset is visible immediately on every
    replica — not bound to a TTL."""
    from .sot_cache import invalidate

    invalidate(_CACHE_NAMESPACE)


# ── Public API ───────────────────────────────────────────────────────────────

def get_roles(permission_key: str) -> list[str]:
    """Resolve the allowed roles for a permission: **DB override → code default**.

    FAIL-SAFE DENY: a missing row / DB error / malformed override degrades to the
    in-code default tuple (``permissions.default_roles``) — never broader. The
    permission_key MUST exist in the registry (callers validate it at construction
    time); an unknown key raises KeyError.

    Cached via the unified sot_cache ("rbac" — a SECURITY namespace): the loader
    resolves DB-override → code-default and, on ANY DB error, returns the code
    default; because the loader never raises and never returns a broader-than-code
    set, the cache can only ever hold the strict, intended roles — never a
    permissive or stale-on-error value. A Redis outage degrades to a direct loader
    call (still fail-DENY).

    OPEN-TO-ALL short-circuit (spec rbac-open-to-all-drift, OQ-1 = Cách A): a
    permission marked ``open_to_all`` resolves DYNAMICALLY to the current
    ``VALID_ROLES`` (minus the implicit roles, D-2) and IGNORES the DB matrix row
    entirely. The seeded enumeration
    froze an old VALID_ROLES snapshot (``ON CONFLICT DO NOTHING`` never re-syncs),
    so a DB row that predates a new domain role would silently 403 that role on an
    "open to everyone" endpoint. Resolving from VALID_ROLES (process-static) kills
    that drift class and self-heals every env on deploy — no data migration. Not
    routed through the row cache; VALID_ROLES is import-constant so the cost is a
    cheap sorted() and there is nothing stale to cache."""
    from services.api.auth.permissions import default_roles, is_open_to_all
    if is_open_to_all(permission_key):  # dynamic: VALID_ROLES − IMPLICIT, ignore DB row
        return _open_to_all_roles()
    code_default = default_roles(permission_key)  # KeyError if unknown (by contract)

    def _load() -> list[str]:
        try:
            row = _get_store().get(permission_key)
            override = _sanitise_override(permission_key, row.get("roles")) if row else None
            return list(override) if override is not None else list(code_default)
        except Exception:  # noqa: BLE001 - fail-safe DENY: DB error → code default (never broader)
            return list(code_default)

    from .sot_cache import cached_get

    return list(cached_get(_CACHE_NAMESPACE, permission_key, _load))


def list_permissions() -> list[dict[str, Any]]:
    """List the matrix for the admin API: permission_key, current roles (override
    or default), default roles, label, source ('db' | 'default'), version,
    updated_by/at. FAIL-SAFE: a DB error falls back to the in-code defaults so the
    admin UI still renders the (read-only) code state."""
    from services.api.auth.permissions import PERMISSIONS
    by_key: dict[str, dict[str, Any]] = {}
    try:
        for row in _get_store().list_all():
            by_key[row["permission_key"]] = row
    except Exception:  # noqa: BLE001 - fail-safe: show code defaults when DB is down
        by_key = {}
    out: list[dict[str, Any]] = []
    for key, perm in PERMISSIONS.items():
        row = by_key.get(key)
        # Open-to-all: resolve dynamically to current VALID_ROLES, DB row ignored.
        # Report source="open_all" + open_to_all=true so the admin UI renders it as
        # "open to any role" (read-only) rather than an editable/overridable list.
        if perm.open_to_all:
            out.append({
                "permission_key": key,
                "label": perm.label,
                "roles": _open_to_all_roles(),
                "default_roles": list(perm.default_roles),
                "admin_floor": perm.admin_floor,
                "open_to_all": True,
                "source": "open_all",
                "version": (row or {}).get("version", 1),
                "updated_by": (row or {}).get("updated_by", "seed"),
                "updated_at": (row or {}).get("updated_at"),
            })
            continue
        override = _sanitise_override(key, row.get("roles")) if row else None
        default = list(perm.default_roles)
        if override is not None:
            roles = override
            # ``source`` distinguishes an admin override from an untouched seed row:
            # both backends pre-seed a row equal to the code default, so a row alone
            # is not an "override". Only a roles set that DIFFERS from the default
            # (a real admin edit) is reported as 'db'.
            source = "db" if override != default else "default"
        else:
            roles = default
            source = "default"
        out.append({
            "permission_key": key,
            "label": perm.label,
            "roles": roles,
            "default_roles": list(perm.default_roles),
            "admin_floor": perm.admin_floor,
            "open_to_all": False,
            "source": source,
            "version": (row or {}).get("version", 1),
            "updated_by": (row or {}).get("updated_by", "seed"),
            "updated_at": (row or {}).get("updated_at"),
        })
    return sorted(out, key=lambda r: r["permission_key"])


def set_roles(permission_key: str, roles: list[str], *, updated_by: str) -> dict[str, Any]:
    """Set the allowed roles for a permission (admin). Validates roles ⊆ VALID_ROLES
    (non-empty), enforces the admin-floor guard, appends history + bumps version,
    then busts the get_roles cache so the change takes effect immediately.

    Raises RbacNotFoundError (unknown permission_key), RbacValidationError (unknown
    role / empty / would orphan platform.admin)."""
    from services.api.auth.permissions import PERMISSIONS, is_open_to_all
    if permission_key not in PERMISSIONS:
        raise RbacNotFoundError(f"unknown permission {permission_key!r}")
    # OQ-1 = Cách A: open-to-all permissions resolve dynamically to VALID_ROLES and
    # the resolver ignores any DB row — so an admin write here would be a silent
    # no-op. Reject it explicitly (clear feedback) rather than persist a dead row.
    # Narrowing an open-to-all permission is a deliberate code change (flip
    # ``open_to_all`` off + set an explicit role set), not a runtime matrix edit.
    if is_open_to_all(permission_key):
        raise RbacValidationError(
            f"permission {permission_key!r} is open-to-all; its role set is dynamic "
            "(current VALID_ROLES) and not editable via the RBAC matrix")
    if not (updated_by or "").strip():
        raise RbacValidationError("updated_by is required (audit)")
    cleaned = _validate_write(permission_key, roles)
    with _lock:
        result = _get_store().set(permission_key, cleaned, updated_by.strip())
    # Invalidate AFTER the commit so the change is visible immediately on every
    # replica (event-based, no TTL wait). Whole-namespace bump (key=None) — NOT
    # per-key — because "rbac" is a SECURITY namespace: a version bump rotates the
    # shared keyspace so EVERY replica's L1 self-invalidates on its next read
    # (truly immediate cross-replica), whereas a per-key DEL would leave a sibling
    # replica's in-proc L1 copy of this permission live for up to _L1_TTL_SECONDS.
    # A permission tighten must take effect everywhere at once; RBAC writes are
    # admin-rare so the namespace-wide reload cost is negligible.
    from .sot_cache import invalidate

    invalidate(_CACHE_NAMESPACE)
    return _serialize(result)


def list_history(permission_key: str) -> list[dict[str, Any]]:
    """Version history for a permission (newest first). FAIL-SAFE → [] on DB error."""
    try:
        return _get_store().list_history(permission_key)
    except RbacError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: no history on DB error
        return []
