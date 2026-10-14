"""Tool-catalog metadata store (sot-closeout A1, §5 — aggressive migrate).

Dual backend — mirrors ``runtime/domain_registry_store``:
  * Postgres-backed when ``AGENTOPS_DB_URL`` is a ``postgresql://`` URL.
  * In-memory fallback for tests / dev, pre-seeded with the SAME metadata the
    migration seeds (materialised from the live ``builtin_tools`` registrations).

This is the SoT for the built-in MCP tools' EDITABLE METADATA (description,
risk_level, delegation_level, enabled). The tool HANDLERS stay code — they are the
Python callables bound by tool name in ``builtin_tools`` / the activity modules and
are NEVER stored here. ``seed_and_load_registry`` re-applies the DB metadata onto
the freshly-registered descriptors at boot (DB = SoT for metadata; code = SoT for
the handler + JSON schemas).

FAIL-SAFE: every read tolerates a DB error and falls back to the in-code seed.
Reads go through the unified ``sot_cache`` ("tools" namespace); writes invalidate
it after the commit. ``name`` is validated; all SQL is parameterised.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any

from .._store_base import now_iso, select_backend, PgConnMixin

logger = logging.getLogger("agentops.tools.catalog")

_lock = threading.RLock()

_NAME_RE = re.compile(r"^[a-z0-9_]{2,64}$")

_VALID_RISK = frozenset({"low", "medium", "high"})
_VALID_DELEGATION = frozenset({"L0", "L1", "L2", "L3", "L4", "L5"})

_UPDATABLE = ("description", "risk_level", "delegation_level", "enabled")


class ToolCatalogError(Exception):
    """Base class for tool-catalog errors."""


class ToolCatalogValidationError(ToolCatalogError):
    """Field failed validation (route → 422)."""


class ToolCatalogNotFoundError(ToolCatalogError):
    """Update on a tool not present in the catalog (route → 404)."""


def normalize_name(name: str) -> str:
    norm = (name or "").strip()
    if not _NAME_RE.fullmatch(norm):
        raise ToolCatalogValidationError(
            f"invalid tool name {name!r}: must match ^[a-z0-9_]{{2,64}}$")
    return norm


def _validate_risk(risk: str) -> str:
    if risk not in _VALID_RISK:
        raise ToolCatalogValidationError(
            f"invalid risk_level {risk!r}: must be one of {sorted(_VALID_RISK)}")
    return risk


def _validate_delegation(level: str) -> str:
    if level not in _VALID_DELEGATION:
        raise ToolCatalogValidationError(
            f"invalid delegation_level {level!r}: must be one of {sorted(_VALID_DELEGATION)}")
    return level


def _seed_rows() -> list[dict[str, Any]]:
    """Canonical seed rows from the live builtin-tool registrations."""
    from .tool_catalog_seed import tool_seed_rows
    now = now_iso()
    rows: list[dict[str, Any]] = []
    for t in tool_seed_rows():
        rows.append({
            "name": t["name"],
            "description": t["description"],
            "risk_level": t["risk_level"],
            "delegation_level": t["delegation_level"],
            "enabled": True,
            "updated_by": "seed",
            "created_at": now,
            "updated_at": now,
        })
    return rows


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryToolCatalogStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        for row in _seed_rows():
            self._rows[row["name"]] = row

    def list_tools(self) -> list[dict[str, Any]]:
        with _lock:
            rows = [dict(r) for r in self._rows.values()]
        return sorted(rows, key=lambda r: r["name"])

    def get(self, name: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(name)
            return dict(row) if row else None

    def update_fields(self, name: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(name)
            if row is None:
                raise ToolCatalogNotFoundError(f"tool {name!r} not in catalog")
            row.update(fields)
            row["updated_by"] = updated_by
            row["updated_at"] = now_iso()
            return dict(row)


class _PgToolCatalogStore(PgConnMixin):
    def list_tools(self) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM tool_catalog ORDER BY name")
            rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, name: str) -> dict[str, Any] | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM tool_catalog WHERE name = %s", (name,))
            row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def update_fields(self, name: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        cols: list[str] = []
        params: list[Any] = []
        for col, val in fields.items():
            cols.append(f"{col} = %s")
            params.append(val)
        cols.append("updated_by = %s")
        params.append(updated_by)
        params.append(name)
        assignments = ", ".join(cols)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE tool_catalog SET {assignments}, updated_at = NOW() "
                    "WHERE name = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise ToolCatalogNotFoundError(f"tool {name!r} not in catalog")
        return _serialize_pg_row(row)


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("created_at", "updated_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgToolCatalogStore | _InMemoryToolCatalogStore | None = None


def _get_store() -> _PgToolCatalogStore | _InMemoryToolCatalogStore:
    global _store
    if _store is None:
        _store = select_backend(_PgToolCatalogStore, _InMemoryToolCatalogStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (tests). Re-seeds the in-memory backend + busts cache."""
    global _store
    with _lock:
        _store = None
    _invalidate_caches()


# ── Public API ───────────────────────────────────────────────────────────────

def _load_tools() -> list[dict[str, Any]]:
    """Durable list of tool metadata. FAIL-SAFE: on any DB error → in-code seed."""
    try:
        return _get_store().list_tools()
    except ToolCatalogError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        return sorted(_seed_rows(), key=lambda r: r["name"])


def list_tools() -> list[dict[str, Any]]:
    """List tool metadata via the unified sot_cache ("tools"). FAIL-SAFE → seed.
    Admin writes invalidate this namespace immediately (no TTL wait)."""
    from ..sot_cache import cached_get
    return cached_get("tools", "all", _load_tools)


def get_tool(name: str) -> dict[str, Any] | None:
    """Fetch one tool's metadata by name, or None. FAIL-SAFE → in-code seed."""
    norm = normalize_name(name)
    try:
        return _get_store().get(norm)
    except ToolCatalogError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe fallback to seed
        for r in _seed_rows():
            if r["name"] == norm:
                return r
        return None


def update_tool(name: str, *, updated_by: str, **fields: Any) -> dict[str, Any]:
    """Patch a tool's METADATA (description/risk_level/delegation_level/enabled).
    The handler is NEVER editable here. Ignores unknown keys / None values."""
    norm = normalize_name(name)
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "risk_level":
            updates[col] = _validate_risk(str(val))
        elif col == "delegation_level":
            updates[col] = _validate_delegation(str(val))
        elif col == "enabled":
            updates[col] = bool(val)
        else:
            updates[col] = str(val)
    if not updates:
        raise ToolCatalogValidationError("no updatable fields provided")
    with _lock:
        result = _get_store().update_fields(norm, updates, updated_by)
    _invalidate_caches()
    return result


def _invalidate_caches() -> None:
    """Bust the tools cache after a write (event-based, no TTL wait). Best-effort."""
    try:
        from ..sot_cache import invalidate
        invalidate("tools")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass


# ── Seed-then-load: apply DB metadata onto the code-registered descriptors ────

def seed_and_load_registry(store, registry=None) -> None:
    """Boot entrypoint (mirrors agents.agent_seed): the HANDLERS + JSON schemas are
    registered by ``register_builtin_tools`` (code), then the EDITABLE METADATA
    (description/risk_level/delegation_level) is overlaid FROM the DB so an admin
    edit is live without a redeploy. DB = SoT for metadata; code = SoT for handler.

    The DB table is seeded by the migration's ON-CONFLICT-DO-NOTHING seed, so this
    only READS. On ANY DB error the code descriptors stand as-is (fail-safe — the
    catalog is never empty; the seeded metadata IS the code default)."""
    from .registry import ToolRegistry

    reg = registry or ToolRegistry.get_instance()
    try:
        rows = list_tools()
    except Exception as exc:  # noqa: BLE001 - fail-safe: keep code descriptors
        logger.warning("tool_catalog load failed (%s) — keeping code metadata", exc)
        return
    by_name = {r["name"]: r for r in rows}
    for name in list(reg._latest.keys()):  # noqa: SLF001 - boot-time overlay onto the registry
        meta = by_name.get(name)
        if meta is None:
            continue
        descriptor = reg.lookup(name)
        if descriptor is None:
            continue
        # Overlay only the editable metadata; handler + schemas stay as registered.
        descriptor.description = meta["description"]
        descriptor.risk_level = meta["risk_level"]
        descriptor.delegation_level = meta["delegation_level"]
    logger.info("tool_catalog metadata overlaid onto %d descriptors (DB = SoT)", len(by_name))
