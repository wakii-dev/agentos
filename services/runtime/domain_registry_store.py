"""Domain registry store (config-sot P1, §3A).

Dual backend — mirrors ``runtime/tenant_registry``:
  * Postgres-backed when ``AGENTOPS_DB_URL`` is a ``postgresql://`` URL
    (source of truth, multi-replica safe).
  * In-memory fallback for tests / dev, pre-seeded with the SAME canonical domains
    the migration seeds (so seed-present checks + governance fallbacks hold on
    either backend).

This store is the SoT for the flat ``domains`` catalog: each row carries a
``vertical`` column, owner/approver roles (cross-domain RBAC), status,
template_ids and the vertical-detection ``keywords``.

FAIL-SAFE: every read tolerates a DB error and falls back to the in-code seed
(``migrations.domains.seed_domains``). Governance code (vertical_detector,
cross_domain.rbac) reads through this store but keeps its own in-code fallback as
a second line of defence, so a missing/unreachable row never opens a gate.

``slug`` is validated (``^[a-z0-9_-]{2,40}$``) before any read/write; all SQL is
parameterised; JSONB written via ``Json()``; booleans bound as Python ``bool``.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

# Fields an admin may patch via update_domain (slug is the PK, never patched).
_UPDATABLE = (
    "name", "vertical", "owner_role", "default_approver_role",
    "status", "template_ids", "keywords",
)


class DomainError(Exception):
    """Base class for domain-registry errors."""


class DomainValidationError(DomainError):
    """Slug / field failed validation (route → 422)."""


class DomainConflictError(DomainError):
    """Create attempted on an existing slug (route → 409)."""


class DomainNotFoundError(DomainError):
    """Update / status on a missing slug (route → 404)."""


def normalize_slug(slug: str) -> str:
    norm = (slug or "").strip().lower()
    if not _SLUG_RE.fullmatch(norm):
        raise DomainValidationError(
            f"invalid slug {slug!r}: must match ^[a-z0-9_-]{{2,40}}$")
    return norm


def _validate_status(status: str) -> str:
    if status not in ("active", "inactive"):
        raise DomainValidationError(
            f"invalid status {status!r}: must be 'active' or 'inactive'")
    return status


def _seed_rows() -> list[dict[str, Any]]:
    """Canonical seed rows (from the migration's in-code constants), normalised to
    the store row shape with timestamps."""
    from .migrations.domains import seed_domains
    now = now_iso()
    rows: list[dict[str, Any]] = []
    for d in seed_domains():
        row = {
            "slug": d["slug"],
            "name": d["name"],
            "vertical": d["vertical"],
            "owner_role": d["owner_role"],
            "default_approver_role": d["default_approver_role"],
            "status": d["status"],
            "template_ids": list(d.get("template_ids") or []),
            "keywords": list(d.get("keywords") or []),
            "created_at": now,
            "updated_at": now,
        }
        rows.append(row)
    return rows


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryDomainStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        for row in _seed_rows():
            self._rows[row["slug"]] = row

    def list_domains(self, *, active_only: bool) -> list[dict[str, Any]]:
        with _lock:
            rows = [
                dict(r) for r in self._rows.values()
                if not active_only or r["status"] == "active"
            ]
        return sorted(rows, key=lambda r: r["slug"])

    def get(self, slug: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(slug)
            return dict(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        with _lock:
            if row["slug"] in self._rows:
                raise DomainConflictError(f"domain {row['slug']!r} already exists")
            self._rows[row["slug"]] = dict(row)

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(slug)
            if row is None:
                raise DomainNotFoundError(f"domain {slug!r} not found")
            row.update(fields)
            row["updated_at"] = now_iso()
            return dict(row)


class _PgDomainStore(PgConnMixin):
    def list_domains(self, *, active_only: bool) -> list[dict[str, Any]]:
        sql = "SELECT * FROM domains"
        params: tuple = ()
        if active_only:
            sql += " WHERE status = %s"
            params = ("active",)
        sql += " ORDER BY slug"
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, slug: str) -> dict[str, Any] | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM domains WHERE slug = %s", (slug,))
            row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO domains "
                    "(slug, name, vertical, owner_role, default_approver_role, "
                    " status, template_ids, keywords) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (slug) DO NOTHING",
                    (row["slug"], row["name"], row["vertical"], row["owner_role"],
                     row["default_approver_role"], row["status"],
                     Json(row["template_ids"]), Json(row["keywords"])),
                )
                inserted = cur.rowcount
            conn.commit()
        if inserted != 1:
            raise DomainConflictError(f"domain {row['slug']!r} already exists")

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        from psycopg.types.json import Json
        cols: list[str] = []
        params: list[Any] = []
        for col, val in fields.items():
            cols.append(f"{col} = %s")
            params.append(Json(val) if col in ("template_ids", "keywords") else val)
        params.append(slug)
        assignments = ", ".join(cols)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE domains SET {assignments}, updated_at = NOW() "
                    "WHERE slug = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise DomainNotFoundError(f"domain {slug!r} not found")
        return _serialize_pg_row(row)


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("created_at", "updated_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    # psycopg returns JSONB as already-parsed Python objects; ensure list type.
    for key in ("template_ids", "keywords"):
        if out.get(key) is None:
            out[key] = []
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgDomainStore | _InMemoryDomainStore | None = None


def _get_store() -> _PgDomainStore | _InMemoryDomainStore:
    global _store
    if _store is None:
        _store = select_backend(_PgDomainStore, _InMemoryDomainStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (tests). Re-seeds the in-memory backend and busts
    the domain-derived caches so a re-seeded store is read fresh."""
    global _store
    with _lock:
        _store = None
    _invalidate_domain_caches()


# ── Public API ───────────────────────────────────────────────────────────────

def _load_domains(active_only: bool) -> list[dict[str, Any]]:
    """Durable list of domains. FAIL-SAFE: on any DB error, fall back to the in-code
    seed (DomainError still propagates — it is a programmer/validation error, not a
    transient DB fault, and must not be cached)."""
    try:
        return _get_store().list_domains(active_only=active_only)
    except DomainError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        rows = _seed_rows()
        return sorted(
            (r for r in rows if not active_only or r["status"] == "active"),
            key=lambda r: r["slug"],
        )


def list_domains(active_only: bool = True) -> list[dict[str, Any]]:
    """List domains via the unified sot_cache ("domains"), degrading to a direct DB
    read when the cache is unavailable. FAIL-SAFE: on any DB error, the in-code seed.
    Admin domain writes invalidate this namespace immediately (no TTL wait)."""
    from .sot_cache import cached_get

    key = "active" if active_only else "all"
    return cached_get("domains", key, lambda: _load_domains(active_only))


def get_domain(slug: str) -> dict[str, Any] | None:
    """Fetch one domain by slug, or None. FAIL-SAFE: DB error → in-code seed."""
    norm = normalize_slug(slug)
    try:
        return _get_store().get(norm)
    except DomainError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe fallback to seed
        for r in _seed_rows():
            if r["slug"] == norm:
                return r
        return None


def get_domain_roles(slug: str) -> tuple[str, str] | None:
    """Return ``(owner_role, default_approver_role)`` for a domain, or None when
    the domain is unknown in BOTH the store and the in-code seed. Used by
    cross-domain RBAC; the caller treats None as "unknown domain → require the
    strict platform_admin fallback" (fail-safe — never widens access)."""
    row = get_domain(slug)
    if row is None:
        return None
    return row["owner_role"], row["default_approver_role"]


def get_keyword_map(active_only: bool = True) -> dict[str, list[str]]:
    """Return ``{vertical: [keywords...]}`` for verticals that carry detection
    keywords (drives detect_vertical). FAIL-SAFE via list_domains. A vertical's
    keywords are taken from the row whose ``slug == vertical`` (the canonical
    vertical row); pack rows contribute no keywords."""
    out: dict[str, list[str]] = {}
    for row in list_domains(active_only=active_only):
        kws = row.get("keywords") or []
        if kws and row["slug"] == row.get("vertical"):
            out[row["vertical"]] = list(kws)
    return out


def known_verticals(active_only: bool = True) -> set[str]:
    """Set of vertical slugs that carry keywords (detect_vertical's valid set —
    finance/hr/cskh; 'general' is the implicit fallback, excluded here to match
    the in-code ``_VERTICAL_KEYWORDS`` keys)."""
    return set(get_keyword_map(active_only=active_only).keys())


def create_domain(
    slug: str, name: str, vertical: str = "general",
    owner_role: str = "platform.admin",
    default_approver_role: str = "platform.admin",
    status: str = "active",
    template_ids: list[str] | None = None,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Create a domain. Raises DomainValidationError / DomainConflictError."""
    norm = normalize_slug(slug)
    nm = (name or "").strip()
    if not nm:
        raise DomainValidationError("name is required")
    row: dict[str, Any] = {
        "slug": norm,
        "name": nm,
        "vertical": (vertical or "general").strip().lower(),
        "owner_role": (owner_role or "platform.admin").strip(),
        "default_approver_role": (default_approver_role or "platform.admin").strip(),
        "status": _validate_status(status),
        "template_ids": list(template_ids or []),
        "keywords": list(keywords or []),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _get_store().insert(row)
    _invalidate_domain_caches()
    return row


def _invalidate_domain_caches() -> None:
    """Bust the domain-derived caches after a write (event-based, no TTL wait):
    the ``domains`` catalog cache + the ``verticals`` keyword-map cache (a domain's
    keywords feed detect_vertical). Best-effort — a cache fault never fails the
    write (which already committed)."""
    try:
        from .sot_cache import invalidate

        invalidate("domains")
        invalidate("verticals")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass


def update_domain(slug: str, **fields: Any) -> dict[str, Any]:
    """Patch a domain. Ignores unknown keys / None values. Raises
    DomainValidationError (bad slug/status/empty) or DomainNotFoundError."""
    norm = normalize_slug(slug)
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "status":
            updates[col] = _validate_status(val)
        elif col in ("template_ids", "keywords"):
            if not isinstance(val, list):
                raise DomainValidationError(f"{col} must be a list")
            updates[col] = list(val)
        elif col == "vertical":
            updates[col] = str(val).strip().lower()
        else:
            updates[col] = str(val).strip()
    if not updates:
        raise DomainValidationError("no updatable fields provided")
    with _lock:
        result = _get_store().update_fields(norm, updates)
    _invalidate_domain_caches()
    return result
