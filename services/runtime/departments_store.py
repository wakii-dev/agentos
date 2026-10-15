"""Department catalog store (sot-closeout A1, §3 Part A).

Dual backend — mirrors ``runtime/domain_registry_store``:
  * Postgres-backed when ``AGENTOS_DB_URL`` is a ``postgresql://`` URL
    (source of truth, multi-replica safe).
  * In-memory fallback for tests / dev, pre-seeded with the SAME canonical
    departments the migration seeds.

This store is the SoT for the org-unit catalog the FE reads (TeamCreation dropdown +
Templates dept filter). v3 renamed the table ``departments`` → **``org_units``**
(naming-map ``tables``, SDD 2.3): it carries ``id`` ('ou_'+hex) as PK with
``UNIQUE (tenant_id, slug)``, plus every column this store already used
(``domain``/``domain_filters``/``icon``/``display_order``/``enabled``). This store is
the PLATFORM-level catalog and has no tenant in its API, so it reads/writes the
untagged platform tenant (``tenant_id = ''`` — the repo convention for "no tenant",
see the ``workers``/``sessions`` DDL notes). The real organisation tree is T-1. Each row carries a ``domain`` (vertical) link
column so the FE maps dept → domain from the DB instead of a hardcoded substring
map, plus ``domain_filters`` (the curated substring grouping) + ``icon`` /
``display_order`` for the UX.

FAIL-SAFE: every read tolerates a DB error and falls back to the in-code seed
(``migrations.sot_closeout.seed_departments``). Reads go through the unified
``sot_cache`` ("departments" namespace); writes invalidate it after the commit so
an admin change is visible immediately on every replica (no TTL wait).

``slug`` is validated (``^[a-z0-9_-]{2,40}$``) before any read/write; all SQL is
parameterised; JSONB written via ``Json()``.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

#: ``org_units`` is tenant-scoped; this platform-level catalog has no tenant in its
#: API, so it owns the untagged rows (the same '' convention the workers/sessions DDL
#: uses for "no tenant"). T-1 owns the per-tenant organisation tree.
_PLATFORM_TENANT = ""


def _new_org_unit_id() -> str:
    """``org_units.id`` is the PK ('ou_' + hex) — slug is only unique per tenant."""
    from uuid import uuid4

    return "ou_" + uuid4().hex[:12]

# Fields an admin may patch via update_department (slug is the PK, never patched).
_UPDATABLE = ("name", "domain", "domain_filters", "icon", "display_order", "enabled")


class DepartmentError(Exception):
    """Base class for department-store errors."""


class DepartmentValidationError(DepartmentError):
    """Slug / field failed validation (route → 422)."""


class DepartmentConflictError(DepartmentError):
    """Create attempted on an existing slug (route → 409)."""


class DepartmentNotFoundError(DepartmentError):
    """Update on a missing slug (route → 404)."""


def normalize_slug(slug: str) -> str:
    norm = (slug or "").strip().lower()
    if not _SLUG_RE.fullmatch(norm):
        raise DepartmentValidationError(
            f"invalid slug {slug!r}: must match ^[a-z0-9_-]{{2,40}}$")
    return norm


def _seed_rows() -> list[dict[str, Any]]:
    """Canonical seed rows (from the migration's in-code constants), normalised to
    the store row shape with timestamps + enabled flag."""
    from .migrations.sot_closeout import seed_departments
    now = now_iso()
    rows: list[dict[str, Any]] = []
    for d in seed_departments():
        rows.append({
            "slug": d["slug"],
            "name": d["name"],
            "domain": d["domain"],
            "domain_filters": list(d.get("domain_filters") or []),
            "icon": d.get("icon", ""),
            "display_order": int(d.get("display_order", 100)),
            "enabled": True,
            "created_at": now,
            "updated_at": now,
        })
    return rows


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryDepartmentStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        for row in _seed_rows():
            self._rows[row["slug"]] = row

    def list_departments(self, *, enabled_only: bool) -> list[dict[str, Any]]:
        with _lock:
            rows = [
                dict(r) for r in self._rows.values()
                if not enabled_only or r["enabled"]
            ]
        return sorted(rows, key=lambda r: (r["display_order"], r["slug"]))

    def get(self, slug: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(slug)
            return dict(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        with _lock:
            if row["slug"] in self._rows:
                raise DepartmentConflictError(
                    f"department {row['slug']!r} already exists")
            self._rows[row["slug"]] = dict(row)

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(slug)
            if row is None:
                raise DepartmentNotFoundError(f"department {slug!r} not found")
            row.update(fields)
            row["updated_at"] = now_iso()
            return dict(row)


class _PgDepartmentStore(PgConnMixin):
    #: Pre-T-1 bridge, set once per process after the platform rows are ensured.
    _seeded = False

    def _ensure_seeded(self) -> None:
        """Materialise the in-code platform catalog into ``org_units`` ONCE.

        v2's migration seeded the ``departments`` table, so the admin edit surface
        always had rows to edit. v3 deliberately does NOT seed ``org_units`` from a
        migration ("a migration that invents organisation data would fight the real
        seed" — ``migrations/agentos_core``); the real organisation tree is T-1. Without
        this, a fresh database leaves the catalog EMPTY: reads degrade to the in-code
        fail-safe but every admin write 404s, which is a silent half-working surface.
        Idempotent (``ON CONFLICT (tenant_id, slug) DO NOTHING``) and removable the
        moment T-1 seeds the tree.
        """
        if type(self)._seeded:
            return
        from psycopg.types.json import Json

        with self._conn() as conn:
            with conn.cursor() as cur:
                for row in _seed_rows():
                    cur.execute(
                        "INSERT INTO org_units "
                        "(id, tenant_id, slug, name, domain, domain_filters, icon, "
                        " display_order, enabled) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                        "ON CONFLICT (tenant_id, slug) DO NOTHING",
                        (_new_org_unit_id(), _PLATFORM_TENANT, row["slug"], row["name"],
                         row["domain"], Json(row["domain_filters"]), row["icon"],
                         row["display_order"], row["enabled"]),
                    )
            conn.commit()
        type(self)._seeded = True

    def list_departments(self, *, enabled_only: bool) -> list[dict[str, Any]]:
        self._ensure_seeded()
        sql = "SELECT * FROM org_units WHERE tenant_id = %s"
        params: tuple = (_PLATFORM_TENANT,)
        if enabled_only:
            sql += " AND enabled = %s"
            params = (_PLATFORM_TENANT, True)
        sql += " ORDER BY display_order, slug"
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, slug: str) -> dict[str, Any] | None:
        self._ensure_seeded()
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM org_units WHERE tenant_id = %s AND slug = %s",
                        (_PLATFORM_TENANT, slug))
            row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        self._ensure_seeded()
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO org_units "
                    "(id, tenant_id, slug, name, domain, domain_filters, icon, "
                    " display_order, enabled) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (tenant_id, slug) DO NOTHING",
                    (_new_org_unit_id(), _PLATFORM_TENANT,
                     row["slug"], row["name"], row["domain"],
                     Json(row["domain_filters"]), row["icon"],
                     row["display_order"], row["enabled"]),
                )
                inserted = cur.rowcount
            conn.commit()
        if inserted != 1:
            raise DepartmentConflictError(
                f"department {row['slug']!r} already exists")

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        self._ensure_seeded()
        from psycopg.types.json import Json
        cols: list[str] = []
        params: list[Any] = []
        for col, val in fields.items():
            cols.append(f"{col} = %s")
            params.append(Json(val) if col == "domain_filters" else val)
        params.append(_PLATFORM_TENANT)
        params.append(slug)
        assignments = ", ".join(cols)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE org_units SET {assignments}, updated_at = NOW() "
                    "WHERE tenant_id = %s AND slug = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise DepartmentNotFoundError(f"department {slug!r} not found")
        return _serialize_pg_row(row)


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("created_at", "updated_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    if out.get("domain_filters") is None:
        out["domain_filters"] = []
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgDepartmentStore | _InMemoryDepartmentStore | None = None


def _get_store() -> _PgDepartmentStore | _InMemoryDepartmentStore:
    global _store
    if _store is None:
        _store = select_backend(_PgDepartmentStore, _InMemoryDepartmentStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (tests). Re-seeds the in-memory backend and busts
    the departments cache so a re-seeded store is read fresh."""
    global _store
    with _lock:
        _store = None
        _PgDepartmentStore._seeded = False
    _invalidate_caches()


# ── Public API ───────────────────────────────────────────────────────────────

def _load_departments(enabled_only: bool) -> list[dict[str, Any]]:
    """Durable list of org units. FAIL-SAFE: on any DB error, fall back to the
    in-code seed (DepartmentError still propagates — it is a programmer/validation
    error, not a transient DB fault, and must not be cached).

    The platform rows themselves are materialised by
    ``_PgDepartmentStore._ensure_seeded`` (the pre-T-1 bridge), so reads and admin
    WRITES see the same catalog — a read-only fallback would have left every write
    404ing against an empty table.
    """
    try:
        return _get_store().list_departments(enabled_only=enabled_only)
    except DepartmentError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        rows = _seed_rows()
        return sorted(
            (r for r in rows if not enabled_only or r["enabled"]),
            key=lambda r: (r["display_order"], r["slug"]),
        )


def list_departments(enabled_only: bool = True) -> list[dict[str, Any]]:
    """List departments via the unified sot_cache ("departments"), degrading to a
    direct DB read when the cache is unavailable. FAIL-SAFE: on any DB error, the
    in-code seed. Admin writes invalidate this namespace immediately (no TTL wait)."""
    from .sot_cache import cached_get

    key = "enabled" if enabled_only else "all"
    return cached_get("departments", key, lambda: _load_departments(enabled_only))


def get_department(slug: str) -> dict[str, Any] | None:
    """Fetch one department by slug, or None. FAIL-SAFE: DB error → in-code seed."""
    norm = normalize_slug(slug)
    try:
        return _get_store().get(norm)
    except DepartmentError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe fallback to seed
        for r in _seed_rows():
            if r["slug"] == norm:
                return r
        return None


def domain_for(slug: str) -> str | None:
    """Return the governing ``domain`` (vertical) for a department, or None when the
    department is unknown. Used by the FE dept→domain mapping (DB-backed instead of
    the prior substring heuristic)."""
    row = get_department(slug)
    return row.get("domain") if row else None


def create_department(
    slug: str, name: str, domain: str = "general",
    domain_filters: list[str] | None = None,
    icon: str = "", display_order: int = 100, enabled: bool = True,
) -> dict[str, Any]:
    """Create a department. Raises DepartmentValidationError / DepartmentConflictError."""
    norm = normalize_slug(slug)
    nm = (name or "").strip()
    if not nm:
        raise DepartmentValidationError("name is required")
    row: dict[str, Any] = {
        "slug": norm,
        "name": nm,
        "domain": (domain or "general").strip().lower(),
        "domain_filters": [str(f).strip() for f in (domain_filters or []) if str(f).strip()],
        "icon": (icon or "").strip(),
        "display_order": int(display_order),
        "enabled": bool(enabled),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _get_store().insert(row)
    _invalidate_caches()
    return row


def update_department(slug: str, **fields: Any) -> dict[str, Any]:
    """Patch a department. Ignores unknown keys / None values. Raises
    DepartmentValidationError (bad slug/empty) or DepartmentNotFoundError."""
    norm = normalize_slug(slug)
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "domain_filters":
            if not isinstance(val, list):
                raise DepartmentValidationError("domain_filters must be a list")
            updates[col] = [str(f).strip() for f in val if str(f).strip()]
        elif col == "domain":
            updates[col] = str(val).strip().lower()
        elif col == "display_order":
            updates[col] = int(val)
        elif col == "enabled":
            updates[col] = bool(val)
        elif col == "name":
            nm = str(val).strip()
            if not nm:
                raise DepartmentValidationError("name must not be empty")
            updates[col] = nm
        else:
            updates[col] = str(val).strip()
    if not updates:
        raise DepartmentValidationError("no updatable fields provided")
    with _lock:
        result = _get_store().update_fields(norm, updates)
    _invalidate_caches()
    return result


def _invalidate_caches() -> None:
    """Bust the departments cache after a write (event-based, no TTL wait).
    Best-effort — a cache fault never fails the write (which already committed)."""
    try:
        from .sot_cache import invalidate
        invalidate("departments")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
