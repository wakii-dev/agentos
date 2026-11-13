"""Tenant registry store (tenant-management-db-sot R-2).

Dual backend, mirroring ``runtime/domain_pack_review_store``:
  - Postgres-backed when ``AGENTOS_DB_URL`` is a ``postgresql://`` URL
    (multi-replica safe, survives pod restart, single source of truth).
  - In-memory fallback for tests / dev (no DB required) — pre-seeded with the
    same canonical tenants the migration seeds, so the seed-present assertions
    hold against either backend.

SECURITY MODEL (spec §4.1): this table is a *registry* — the source of truth for
which tenants EXIST and their admin metadata/status. It is NOT the security
boundary. Request→tenant binding stays the verified JWT ``chain`` claim via
``auth.tenant_of(p)``; the route layer owns auth, this module owns persistence.

``slug`` is normalised (lowercased) and validated (``^[a-z0-9_-]{2,40}$``) before
any read or write. Duplicate-create raises ``TenantConflictError`` (route → 409);
update/set_status on a missing slug raises ``TenantNotFoundError`` (route → 404).
All SQL is parameterised.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

# Guards the read-modify-write paths in the in-memory backend (the Pg backend
# relies on the DB's primary key + WHERE-guarded UPDATE for cross-replica safety).
_lock = threading.RLock()

_SLUG_RE = re.compile(r"^[a-z0-9_-]{2,40}$")

# Public columns returned to callers (route exposes a metadata-only subset).
# ``timezone`` (config-sot P3 / B5) is the per-tenant reporting/schedule TZ read
# by ``config.tenant_timezone`` — metadata, not a security boundary.
_FIELDS = ("slug", "display_name", "sub_label", "logo", "brand_color", "timezone", "status",
           "parent_slug")

# ``parent_slug`` (kb-v2-port R-19, ADR-0074) is the READ-side parent: a child reads the
# parent's published KB documents (``knowledge.tenant_scope.visible_tenants``). It is
# updated through :func:`update_tenant` like the metadata, but every write re-checks the
# WHOLE parent graph (exists, not self, acyclic, depth bound) under one lock — the DB
# CHECK only refuses self-parent, a longer cycle would silently truncate visibility.

# Fields an admin may update via update_tenant (status goes through set_status).
_UPDATABLE = ("display_name", "sub_label", "logo", "brand_color", "timezone")

# Default reporting/schedule timezone when a tenant row carries none (matches the
# DDL column default and config._DEFAULT_TIMEZONE).
_DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"

# Canonical seed — slugs match the JWT ``chain`` claim values in auth.py
# (``fptshop`` / ``long_chau``) plus the ``frt`` hub. Mirrors the Pg migration so
# the in-memory backend presents the same registry. Vietnamese labels are i18n
# display strings.
_SEED: tuple[dict[str, str], ...] = (
    {"slug": "frt", "display_name": "AgentOS", "sub_label": "FRT · Hội sở",
     "logo": "F", "brand_color": "", "timezone": _DEFAULT_TIMEZONE, "status": "active"},
    {"slug": "fptshop", "display_name": "AgentOS", "sub_label": "FRT · FPT Shop",
     "logo": "FS", "brand_color": "", "timezone": _DEFAULT_TIMEZONE, "status": "active",
     "parent_slug": "frt"},
    {"slug": "long_chau", "display_name": "AgentOS", "sub_label": "FRT · Long Châu",
     "logo": "LC", "brand_color": "", "timezone": _DEFAULT_TIMEZONE, "status": "active",
     "parent_slug": "frt"},
)


class TenantError(Exception):
    """Base class for tenant-registry errors."""


class TenantValidationError(TenantError):
    """Slug (or other input) failed validation (route → 422)."""


class TenantConflictError(TenantError):
    """Create attempted on an already-existing slug (route → 409)."""


class TenantNotFoundError(TenantError):
    """Update / set_status on a slug that does not exist (route → 404)."""


def normalize_slug(slug: str) -> str:
    """Lowercase + strip a slug and validate it. Raises ``TenantValidationError``
    on an empty or malformed slug (``^[a-z0-9_-]{2,40}$``)."""
    norm = (slug or "").strip().lower()
    if not _SLUG_RE.fullmatch(norm):
        raise TenantValidationError(
            f"invalid slug {slug!r}: must match ^[a-z0-9_-]{{2,40}}$")
    return norm


def _validate_status(status: str) -> str:
    if status not in ("active", "inactive"):
        raise TenantValidationError(
            f"invalid status {status!r}: must be 'active' or 'inactive'")
    return status


def _validate_timezone(tz: str) -> str:
    """Validate an IANA timezone name (e.g. ``Asia/Ho_Chi_Minh``). An empty value
    resets to the default; an unknown zone raises ``TenantValidationError``
    (route → 422) — a bad TZ must never silently break a tenant's reports."""
    if not tz:
        return _DEFAULT_TIMEZONE
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TenantValidationError(f"invalid timezone {tz!r}: {exc}") from exc
    return tz


def check_parent_graph(parents: dict[str, str | None], slug: str,
                       parent: str | None) -> None:
    """Refuse a ``parent_slug`` that would break the read-side parent graph.

    ``parents`` maps EVERY tenant slug to its current parent. The proposed edge
    ``slug → parent`` is applied to a copy, then the whole graph is walked: the parent
    must exist and not be ``slug`` itself, no chain may loop, and no chain may be
    longer than ``knowledge.tenant_scope.MAX_DEPTH`` (the visibility walk stops there,
    so a deeper ancestor would silently disappear). Raises ``TenantValidationError``."""
    from .knowledge.tenant_scope import MAX_DEPTH

    if parent is None:
        return
    if parent == slug:
        raise TenantValidationError(f"tenant {slug!r} cannot be its own parent")
    if parent not in parents:
        raise TenantValidationError(f"parent tenant {parent!r} does not exist")
    graph = dict(parents)
    graph[slug] = parent
    for start in graph:
        seen: list[str] = []
        node: str | None = start
        while node is not None:
            if node in seen:
                loop = " → ".join([*seen[seen.index(node):], node])
                raise TenantValidationError(f"parent cycle: {loop}")
            seen.append(node)
            node = graph.get(node)
        if len(seen) - 1 > MAX_DEPTH:
            raise TenantValidationError(
                f"parent chain from {start!r} is {len(seen) - 1} levels deep "
                f"(max {MAX_DEPTH})")


def _normalize_parent(value: Any) -> str | None:
    """``""``/blank ⇒ ``None`` (no parent); otherwise a validated slug."""
    text = str(value).strip()
    return normalize_slug(text) if text else None


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryTenantStore:
    """In-memory tenant store for tests/dev (no DB required), pre-seeded with the
    canonical tenants so seed-present checks pass on the in-memory backend too."""

    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        now = now_iso()
        for seed in _SEED:
            row = dict(seed)
            row["created_at"] = now
            row["updated_at"] = now
            self._rows[row["slug"]] = row

    def list_tenants(self, *, active_only: bool) -> list[dict[str, Any]]:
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
                raise TenantConflictError(f"tenant {row['slug']!r} already exists")
            self._rows[row["slug"]] = dict(row)

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(slug)
            if row is None:
                raise TenantNotFoundError(f"tenant {slug!r} not found")
            if "parent_slug" in fields:
                check_parent_graph({s: r.get("parent_slug") for s, r in self._rows.items()},
                                   slug, fields["parent_slug"])
            row.update(fields)
            row["updated_at"] = now_iso()
            return dict(row)


class _PgTenantStore(PgConnMixin):
    """PostgreSQL-backed tenant registry. Source of truth shared across replicas."""

    def list_tenants(self, *, active_only: bool) -> list[dict[str, Any]]:
        sql = "SELECT * FROM tenants"
        params: tuple = ()
        if active_only:
            sql += " WHERE status = %s"
            params = ("active",)
        sql += " ORDER BY slug"
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, slug: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM tenants WHERE slug = %s", (slug,))
                row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def insert(self, row: dict[str, Any]) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                # ON CONFLICT DO NOTHING → rowcount 0 means the slug already
                # existed; surface as a conflict (route → 409).
                cur.execute(
                    "INSERT INTO tenants "
                    "(slug, display_name, sub_label, logo, brand_color, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (slug) DO NOTHING",
                    (row["slug"], row["display_name"], row["sub_label"],
                     row["logo"], row["brand_color"], row["status"]),
                )
                inserted = cur.rowcount
            if inserted == 1:
                # KB chat kill switch row (spec kb-doc-faq-lifecycle T-15): a tenant
                # with no row is read as paused, so seed it "on" in the same txn.
                from .knowledge.kb_chat_switch import seed_tenant
                seed_tenant(conn, row["slug"])
            conn.commit()
        if inserted != 1:
            raise TenantConflictError(f"tenant {row['slug']!r} already exists")

    def update_fields(self, slug: str, fields: dict[str, Any]) -> dict[str, Any]:
        # Parameterised SET clause built only from the whitelisted column names
        # (_UPDATABLE / 'status'); values are bound, never interpolated.
        assignments = ", ".join(f"{col} = %s" for col in fields)
        params = list(fields.values())
        params.append(slug)
        with self._conn() as conn:
            with conn.cursor() as cur:
                if "parent_slug" in fields:
                    # Serialise parent edits across replicas, then check the whole graph
                    # in the SAME transaction as the UPDATE (two concurrent "a→b" and
                    # "b→a" saves cannot both pass).
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                                ("tenants.parent_slug",))
                    cur.execute("SELECT slug, parent_slug FROM tenants")
                    graph = {r["slug"]: r["parent_slug"] for r in cur.fetchall()}
                    if slug in graph:
                        check_parent_graph(graph, slug, fields["parent_slug"])
                cur.execute(
                    f"UPDATE tenants SET {assignments}, updated_at = NOW() "
                    "WHERE slug = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise TenantNotFoundError(f"tenant {slug!r} not found")
        return _serialize_pg_row(row)


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalise a psycopg dict_row to a JSON-safe shape (timestamps → ISO
    strings) so the route returns an identical shape from both backends."""
    out = dict(row)
    for key in ("created_at", "updated_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgTenantStore | _InMemoryTenantStore | None = None


def _get_store() -> _PgTenantStore | _InMemoryTenantStore:
    global _store
    if _store is None:
        _store = select_backend(_PgTenantStore, _InMemoryTenantStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (for tests). Drops the singleton so the next call
    re-selects the backend from ``AGENTOS_DB_URL``; the in-memory backend is
    re-seeded with the canonical tenants as a side effect."""
    global _store
    with _lock:
        _store = None


# ── Public API ───────────────────────────────────────────────────────────────

def _public(row: dict[str, Any]) -> dict[str, Any]:
    """Project a row to the metadata-only public shape (safe to expose).

    ``timezone`` defaults to ``_DEFAULT_TIMEZONE`` when a row carries none (e.g. a
    pre-migration Pg row, or an empty value) so consumers always get a valid TZ.
    """
    out = {k: row.get(k, "") for k in _FIELDS}
    if not out.get("timezone"):
        out["timezone"] = _DEFAULT_TIMEZONE
    return out


def list_tenants(active_only: bool = True) -> list[dict[str, Any]]:
    """List tenants (metadata only). ``active_only`` (default) hides inactive
    tenants — used by the public switcher list; admins pass ``False`` for all."""
    return [_public(r) for r in _get_store().list_tenants(active_only=active_only)]


def get_tenant(slug: str) -> dict[str, Any] | None:
    """Fetch one tenant by slug (metadata only), or ``None`` if missing.
    Raises ``TenantValidationError`` on a malformed slug."""
    norm = normalize_slug(slug)
    row = _get_store().get(norm)
    return _public(row) if row else None


def create_tenant(slug: str, display_name: str, sub_label: str = "",
                  logo: str = "", brand_color: str = "") -> dict[str, Any]:
    """Create a new tenant (status defaults to ``active``). Raises
    ``TenantValidationError`` on a bad slug / empty display_name and
    ``TenantConflictError`` on a duplicate slug."""
    norm = normalize_slug(slug)
    name = (display_name or "").strip()
    if not name:
        raise TenantValidationError("display_name is required")
    row: dict[str, Any] = {
        "slug": norm,
        "display_name": name,
        "sub_label": (sub_label or "").strip(),
        "logo": (logo or "").strip(),
        "brand_color": (brand_color or "").strip(),
        "status": "active",
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    _get_store().insert(row)
    return _public(row)


def update_tenant(slug: str, **fields: Any) -> dict[str, Any]:
    """Patch a tenant's metadata (any of display_name/sub_label/logo/brand_color,
    ``parent_slug`` — ``""`` clears it — and optionally ``status``). Ignores unknown
    keys and ``None`` values. A ``parent_slug`` is checked by
    :func:`check_parent_graph` inside the backend's write lock. Raises
    ``TenantValidationError`` (bad slug/status/empty patch) or
    ``TenantNotFoundError`` (missing slug)."""
    norm = normalize_slug(slug)
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is not None:
            sval = str(val).strip()
            if col == "timezone":
                sval = _validate_timezone(sval)
            updates[col] = sval
    if fields.get("parent_slug") is not None:
        updates["parent_slug"] = _normalize_parent(fields["parent_slug"])
    status = fields.get("status")
    if status is not None:
        updates["status"] = _validate_status(status)
    if not updates:
        raise TenantValidationError("no updatable fields provided")
    with _lock:
        row = _get_store().update_fields(norm, updates)
    return _public(row)


def set_status(slug: str, status: str) -> dict[str, Any]:
    """Enable/disable a tenant (``active`` | ``inactive``). Raises
    ``TenantValidationError`` (bad slug/status) or ``TenantNotFoundError``."""
    norm = normalize_slug(slug)
    valid = _validate_status(status)
    with _lock:
        row = _get_store().update_fields(norm, {"status": valid})
    return _public(row)
