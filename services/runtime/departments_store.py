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
head-office tenant (``HO_TENANT`` = ``frt``; never the blank tenant — TD-1207, a blank
``tenant_id`` is rejected by a CHECK). The real organisation tree is T-1. Each row carries a ``domain`` (vertical) link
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
from .workers.ho_access import HO_TENANT

_lock = threading.RLock()

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

#: ``org_units`` is tenant-scoped; this platform-level catalog has no tenant in its
#: API, so the head office owns it (TD-1207 — '' is not a tenant). T-1 owns the
#: per-tenant organisation tree.
_PLATFORM_TENANT = HO_TENANT

#: The head office ALSO owns a real T-1 tree (``org_seed.ORG_TREE[HO_TENANT]``), whose
#: top-level nodes are all ``division`` (enforced by ``org_seed.validate_tree``) and
#: whose other nodes all have a parent. The catalog is therefore exactly the
#: head-office rows that are parentless and not a division — the seeded catalog
#: (``kind='department'``) and the v2 ``departments`` the ETL carries (``kind='unit'``).
_CATALOG_SQL = "tenant_id = %s AND parent_id IS NULL AND kind <> 'division'"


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
    """Postgres backend over the head-office catalog ``org_units`` rows (``_CATALOG_SQL``).

    Reads NEVER write. v3 used to materialise the in-code catalog lazily from
    inside ``list_departments``/``get``/``insert`` (``_ensure_seeded``, TD-0374):
    a WRITE hidden in a READ path, run once per process, needed only because
    nothing else created the rows.

    Now: the rows are seeded at boot by
    ``runtime/workers/org_seed.seed_platform_catalog`` (the ONE owner of
    organisation rows, called from ``workers/worker_seed.seed_and_load_registry``,
    which both the API and the Temporal worker run). A context that never boots
    that path (a store built directly in a test, a fresh DB) is handled WITHOUT a
    hidden write:

      * READS degrade to the in-code seed when the table has no platform rows
        (``_load_departments`` / ``get_department``) — the same fail-safe they
        already had for a DB error, extended to "not seeded yet".
      * WRITES materialise the catalog first (:meth:`_ensure_catalog`), because an
        admin edit must land on a real row and a duplicate must still conflict.
        A write path writing is not the smell TD-0374 was about.
    """

    def _ensure_catalog(self) -> None:
        """Materialise the platform catalog before a WRITE (idempotent).

        Delegates to the single seeder in ``org_seed`` — this module does not own
        a second copy of the catalog INSERT.
        """
        from .workers.org_seed import seed_platform_catalog

        seed_platform_catalog(_StoreAdapter(self))

    def list_departments(self, *, enabled_only: bool) -> list[dict[str, Any]]:
        sql = f"SELECT * FROM org_units WHERE {_CATALOG_SQL}"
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
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(f"SELECT * FROM org_units WHERE {_CATALOG_SQL} AND slug = %s",
                        (_PLATFORM_TENANT, slug))
            row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        self._ensure_catalog()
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
        self._ensure_catalog()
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
                    f"WHERE {_CATALOG_SQL} AND slug = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise DepartmentNotFoundError(f"department {slug!r} not found")
        return _serialize_pg_row(row)


class _StoreAdapter:
    """Expose this store's connection with the ``Store`` helper names ``org_seed``
    expects (``_conn`` / ``_exec``), so the seeder has ONE implementation instead
    of one per caller shape."""

    def __init__(self, backend: PgConnMixin) -> None:
        self._backend = backend

    def _conn(self):  # noqa: D401 - thin passthrough
        return self._backend._conn()

    def _exec(self, con: Any, sql: str, params: tuple = ()) -> Any:
        cur = con.cursor()
        cur.execute(sql.replace("?", "%s"), params)
        return cur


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
    _invalidate_caches()


# ── Public API ───────────────────────────────────────────────────────────────

def _load_departments(enabled_only: bool) -> list[dict[str, Any]]:
    """Durable list of org units. FAIL-SAFE: on a DB error OR a catalog that has
    not been seeded yet, fall back to the in-code seed (DepartmentError still
    propagates — it is a programmer/validation error, not a transient DB fault,
    and must not be cached).

    The platform rows are seeded at boot by
    ``runtime/workers/org_seed.seed_platform_catalog`` from the SAME in-code list
    used as the fallback here, so reads and writes can never drift. Reads never
    write (TD-0374): an empty table degrades to the in-code list instead of
    materialising rows from a read path.
    """
    try:
        rows = _get_store().list_departments(enabled_only=enabled_only)
        if rows:
            return rows
    except DepartmentError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        pass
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
    """Fetch one department by slug, or None.

    FAIL-SAFE: a DB error OR a row that is simply not seeded yet degrades to the
    in-code seed, so a fresh database still answers the dept→domain lookup the FE
    depends on. Reads never write (TD-0374).
    """
    norm = normalize_slug(slug)
    try:
        row = _get_store().get(norm)
        if row is not None:
            return row
    except DepartmentError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe fallback to seed
        pass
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
