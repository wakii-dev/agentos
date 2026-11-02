"""Marketplace store — WS 4.2 + SoT-migration B3.

Dual backend, mirroring ``services/runtime/domain_pack_review_store.py``:
  - PostgreSQL-backed when ``AGENTOS_DB_URL`` is a ``postgresql://`` URL
    (listings / installs / reviews survive pod restart; backs the tables created
    by ``services/runtime/migrations/marketplace.py``).
  - In-memory fallback for tests / dev (no DB required). The in-memory class
    keeps its ``_listings`` / ``_installs`` / ``_reviews`` dicts public because
    existing tests poke them directly.

Both backends expose the identical public interface the routes call
(``services/api/routes_marketplace.py``). All SQL is parameterised; reads/writes
that are tenant-scoped bind ``tenant_id`` rather than interpolating it.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from services.runtime._store_base import now_iso, select_backend, PgConnMixin

# DB-layer errors we tolerate (e.g. table absent pre-migration) — narrowed from a
# bare ``except Exception`` so genuine bugs still surface (code-health §4.1).
_db_error_types: list[type[BaseException]] = []
try:  # psycopg is a hard dependency in prod; import defensively for dev images.
    import psycopg as _psycopg

    _db_error_types.append(_psycopg.Error)
except ImportError:  # pragma: no cover
    pass
_DB_ERRORS: tuple[type[BaseException], ...] = tuple(_db_error_types)


# Columns surfaced by the public listing shape (drives both backends + Pg INSERT).
_LISTING_COLS = (
    "id", "publisher_id", "pack_id", "version", "name", "description",
    "vertical", "region_code", "pricing_model", "price", "status",
    "ratings_avg", "ratings_count", "install_count", "fpt_verified",
    "created_at", "updated_at",
)


def _listing_uuid(listing_id: str) -> str | None:
    """``marketplace_listing.id`` is a UUID column: an id that is not a UUID names no row.
    Binding it anyway raised ``InvalidTextRepresentation`` ⇒ a 500 for what is a plain
    "not found" (GitLab #1703). ``None`` = cannot exist."""
    import uuid

    try:
        return str(uuid.UUID(str(listing_id)))
    except (ValueError, AttributeError, TypeError):
        return None


class MarketplaceStore:
    """In-memory backend for tests / dev (no DB required)."""

    def __init__(self) -> None:
        self._listings: dict[str, dict[str, Any]] = {}
        self._installs: dict[str, dict[str, Any]] = {}
        self._reviews: dict[str, dict[str, Any]] = {}
        self._audit: list[dict[str, Any]] = []

    def create_listing(self, listing: dict[str, Any]) -> None:
        self._listings[listing["id"]] = listing

    def get_listing(self, listing_id: str) -> dict[str, Any] | None:
        return self._listings.get(listing_id)

    def list_listings(
        self, vertical: str | None = None, pricing_model: str | None = None,
        min_rating: float | None = None, search: str | None = None,
        status: str = "published", limit: int = 50, offset: int = 0,
    ) -> list[dict[str, Any]]:
        results = []
        for listing in self._listings.values():
            if status and listing.get("status") != status:
                continue
            if vertical and listing.get("vertical") != vertical:
                continue
            if pricing_model and listing.get("pricing_model") != pricing_model:
                continue
            if min_rating and listing.get("ratings_avg", 0) < min_rating:
                continue
            if search and search.lower() not in listing.get("name", "").lower():
                continue
            results.append(listing)
        return results[offset:offset + limit]

    def create_install(self, install: dict[str, Any]) -> None:
        self._installs[install["id"]] = install

    def get_install(self, tenant_id: str, listing_id: str) -> dict[str, Any] | None:
        for inst in self._installs.values():
            if inst["tenant_id"] == tenant_id and inst["listing_id"] == listing_id:
                return inst
        return None

    def list_all_installs(self) -> list[dict[str, Any]]:
        return list(self._installs.values())

    def list_tenant_installs(self, tenant_id: str) -> list[dict[str, Any]]:
        return [i for i in self._installs.values() if i["tenant_id"] == tenant_id]

    def increment_install_count(self, listing_id: str) -> None:
        if listing_id in self._listings:
            self._listings[listing_id]["install_count"] = self._listings[listing_id].get("install_count", 0) + 1

    def create_review(self, review: dict[str, Any]) -> None:
        self._reviews[review["id"]] = review

    def get_review(self, tenant_id: str, listing_id: str) -> dict[str, Any] | None:
        for r in self._reviews.values():
            if r["tenant_id"] == tenant_id and r["listing_id"] == listing_id:
                return r
        return None

    def get_reviews(self, listing_id: str) -> list[dict[str, Any]]:
        return [r for r in self._reviews.values() if r["listing_id"] == listing_id]

    def update_ratings(self, listing_id: str) -> None:
        reviews = self.get_reviews(listing_id)
        if not reviews:
            return
        avg = sum(r["rating"] for r in reviews) / len(reviews)
        if listing_id in self._listings:
            self._listings[listing_id]["ratings_avg"] = round(avg, 2)
            self._listings[listing_id]["ratings_count"] = len(reviews)

    def set_verified(self, listing_id: str, verified: bool, actor: str) -> None:
        if listing_id in self._listings:
            self._listings[listing_id]["fpt_verified"] = verified
            self._audit.append({"action": "verify" if verified else "revoke_verify", "listing_id": listing_id, "actor": actor, "timestamp": now_iso()})

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit)


class _PgMarketplaceStore(PgConnMixin):
    """PostgreSQL-backed marketplace store. Persists to the tables created by
    ``services/runtime/migrations/marketplace.py`` (idempotent migration wired
    into the boot runner). Same public interface as :class:`MarketplaceStore`."""

    # ── Listings ─────────────────────────────────────────────────────────────
    def create_listing(self, listing: dict[str, Any]) -> None:
        cols = ", ".join(_LISTING_COLS)
        placeholders = ", ".join(["%s"] * len(_LISTING_COLS))
        vals = tuple(listing.get(c) for c in _LISTING_COLS)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO marketplace_listing ({cols}) VALUES ({placeholders})",
                    vals,
                )
            conn.commit()

    def get_listing(self, listing_id: str) -> dict[str, Any] | None:
        key = _listing_uuid(listing_id)
        if key is None:
            return None  # not a UUID ⇒ no such row (never a type error → 500)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM marketplace_listing WHERE id = %s", (key,)
                )
                row = cur.fetchone()
        return _serialize(row) if row else None

    def list_listings(
        self, vertical: str | None = None, pricing_model: str | None = None,
        min_rating: float | None = None, search: str | None = None,
        status: str = "published", limit: int = 50, offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = %s")
            params.append(status)
        if vertical:
            clauses.append("vertical = %s")
            params.append(vertical)
        if pricing_model:
            clauses.append("pricing_model = %s")
            params.append(pricing_model)
        if min_rating:
            clauses.append("ratings_avg >= %s")
            params.append(min_rating)
        if search:
            clauses.append("LOWER(name) LIKE %s")
            params.append(f"%{search.lower()}%")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.extend([limit, offset])
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT * FROM marketplace_listing{where} "
                    "ORDER BY created_at DESC LIMIT %s OFFSET %s",
                    tuple(params),
                )
                rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def increment_install_count(self, listing_id: str) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE marketplace_listing SET install_count = install_count + 1, "
                    "updated_at = now() WHERE id = %s",
                    (listing_id,),
                )
            conn.commit()

    def update_ratings(self, listing_id: str) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                # Correlated subqueries reference the target table by name (no
                # alias) so the statement is valid on both Postgres and the
                # SQLite test adapter.
                cur.execute(
                    "UPDATE marketplace_listing SET "
                    "ratings_avg = COALESCE((SELECT ROUND(AVG(rating), 2) "
                    "  FROM marketplace_review "
                    "  WHERE listing_id = marketplace_listing.id), 0), "
                    "ratings_count = (SELECT COUNT(*) FROM marketplace_review "
                    "  WHERE listing_id = marketplace_listing.id), updated_at = now() "
                    "WHERE id = %s",
                    (listing_id,),
                )
            conn.commit()

    def set_verified(self, listing_id: str, verified: bool, actor: str) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE marketplace_listing SET fpt_verified = %s, updated_at = now() "
                    "WHERE id = %s",
                    (verified, listing_id),
                )
            conn.commit()

    # ── Installs ─────────────────────────────────────────────────────────────
    def create_install(self, install: dict[str, Any]) -> None:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO marketplace_install "
                    "(id, tenant_id, listing_id, version, installed_at, "
                    "config_overrides, auto_update) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (install["id"], install["tenant_id"], install["listing_id"],
                     install.get("version", ""), install.get("installed_at") or now_iso(),
                     Json(install.get("config_overrides", {})),
                     install.get("auto_update", True)),
                )
            conn.commit()

    def get_install(self, tenant_id: str, listing_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM marketplace_install "
                    "WHERE tenant_id = %s AND listing_id = %s",
                    (tenant_id, listing_id),
                )
                row = cur.fetchone()
        return _serialize(row) if row else None

    def list_all_installs(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM marketplace_install")
                rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def list_tenant_installs(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM marketplace_install WHERE tenant_id = %s",
                    (tenant_id,),
                )
                rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    # ── Reviews ──────────────────────────────────────────────────────────────
    def create_review(self, review: dict[str, Any]) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO marketplace_review "
                    "(id, listing_id, tenant_id, rating, comment, created_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    (review["id"], review["listing_id"], review["tenant_id"],
                     review["rating"], review.get("comment", ""),
                     review.get("created_at") or now_iso()),
                )
            conn.commit()

    def get_review(self, tenant_id: str, listing_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM marketplace_review "
                    "WHERE tenant_id = %s AND listing_id = %s",
                    (tenant_id, listing_id),
                )
                row = cur.fetchone()
        return _serialize(row) if row else None

    def get_reviews(self, listing_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM marketplace_review WHERE listing_id = %s "
                    "ORDER BY created_at",
                    (listing_id,),
                )
                rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    @property
    def audit_log(self) -> list[dict[str, Any]]:
        # Verify actions are not persisted to a dedicated audit table in WS 4.2;
        # the platform audit_events table records them via the route layer. The
        # in-memory backend keeps a local list for tests only.
        return []


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    """Normalise a psycopg dict_row to the JSON-safe public shape (UUID → str,
    timestamps → ISO strings, NUMERIC → float) so both backends return the same
    shape to the route layer."""
    import uuid as _uuid
    from decimal import Decimal

    out = dict(row)
    for key, val in list(out.items()):
        if isinstance(val, _uuid.UUID):
            out[key] = str(val)
        elif isinstance(val, datetime):
            out[key] = val.isoformat()
        elif isinstance(val, Decimal):
            out[key] = float(val)
    return out


_store: MarketplaceStore | _PgMarketplaceStore | None = None


def get_store() -> MarketplaceStore | _PgMarketplaceStore:
    global _store
    if _store is None:
        _store = select_backend(_PgMarketplaceStore, MarketplaceStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (for tests). Drops the singleton so the next call
    re-selects the backend from ``AGENTOS_DB_URL``."""
    global _store
    _store = None
