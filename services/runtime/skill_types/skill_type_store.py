"""Worker-skill_type metadata store (sot-closeout A1, §5 — aggressive migrate).

Dual backend — mirrors ``runtime/domain_registry_store``:
  * Postgres-backed when ``AGENTOS_DB_URL`` is a ``postgresql://`` URL.
  * In-memory fallback for tests / dev, pre-seeded with the SAME metadata the
    migration seeds (materialised from the live ``skill_types`` registrations).

This is the SoT for the base skill_types' EDITABLE METADATA (display label,
delegation_level, default_tools, enabled). The skill_type SEMANTICS stay code: the
``config_schema`` that validates / renders a worker's config form, the input/output
schemas, and the ``DelegationLevel`` IntEnum are NEVER stored here.
``seed_and_load_registry`` overlays the DB metadata onto the code-registered types
at boot (DB = SoT for metadata; code = SoT for schemas / validation).

FAIL-SAFE: every read tolerates a DB error and falls back to the in-code seed.
Reads go through the unified ``sot_cache`` ("skill_types" namespace); writes
invalidate it after the commit. ``type_id`` validated; SQL parameterised; JSONB
via ``Json()``.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any

from .._store_base import now_iso, select_backend, PgConnMixin

logger = logging.getLogger("agentos.skill_types.skill_type")

_lock = threading.RLock()

_TYPE_ID_RE = re.compile(r"^[a-z0-9_]{2,64}$")

_UPDATABLE = ("label", "label_en", "delegation_level", "default_tools", "enabled")


class SkillTypeError(Exception):
    """Base class for skill_type-store errors."""


class SkillTypeValidationError(SkillTypeError):
    """Field failed validation (route → 422)."""


class SkillTypeNotFoundError(SkillTypeError):
    """Update on a type not present in the catalog (route → 404)."""


def normalize_type_id(type_id: str) -> str:
    norm = (type_id or "").strip()
    if not _TYPE_ID_RE.fullmatch(norm):
        raise SkillTypeValidationError(
            f"invalid type_id {type_id!r}: must match ^[a-z0-9_]{{2,64}}$")
    return norm


def _validate_delegation(level: int) -> int:
    try:
        lvl = int(level)
    except (TypeError, ValueError):
        raise SkillTypeValidationError(f"delegation_level {level!r} must be an int 0-5")
    if lvl < 0 or lvl > 5:
        raise SkillTypeValidationError(
            f"delegation_level {lvl} out of range: must be 0-5 (CASAN L0-L5)")
    return lvl


def _seed_rows() -> list[dict[str, Any]]:
    """Canonical seed rows from the live skill_types registrations."""
    from .skill_type_seed import skill_type_seed_rows
    now = now_iso()
    rows: list[dict[str, Any]] = []
    for a in skill_type_seed_rows():
        rows.append({
            "type_id": a["type_id"],
            "label": a["label"],
            # R-7 bilingual skill_type (Tổ/Team) label — fall back to the VN label.
            "label_en": a.get("label_en") or a["label"],
            "delegation_level": int(a["delegation_level"]),
            "default_tools": list(a["default_tools"]),
            "enabled": True,
            "updated_by": "seed",
            "created_at": now,
            "updated_at": now,
        })
    return rows


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemorySkillTypeStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}
        for row in _seed_rows():
            self._rows[row["type_id"]] = row

    def list_skill_types(self) -> list[dict[str, Any]]:
        with _lock:
            rows = [dict(r) for r in self._rows.values()]
        return sorted(rows, key=lambda r: r["type_id"])

    def get(self, type_id: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(type_id)
            return dict(row) if row else None

    def update_fields(self, type_id: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(type_id)
            if row is None:
                raise SkillTypeNotFoundError(f"skill_type {type_id!r} not in catalog")
            row.update(fields)
            row["updated_by"] = updated_by
            row["updated_at"] = now_iso()
            return dict(row)

    def upsert_type(self, row: dict[str, Any]) -> dict[str, Any]:
        with _lock:
            stored = dict(self._rows.get(row["type_id"]) or {})
            stored.update(row)
            stored.setdefault("created_at", now_iso())
            stored["updated_at"] = now_iso()
            self._rows[row["type_id"]] = stored
            return dict(stored)


class _PgSkillTypeStore(PgConnMixin):
    def list_skill_types(self) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM skill_types ORDER BY type_id")
            rows = cur.fetchall()
        return [_serialize_pg_row(r) for r in rows]

    def get(self, type_id: str) -> dict[str, Any] | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM skill_types WHERE type_id = %s", (type_id,))
            row = cur.fetchone()
        return _serialize_pg_row(row) if row else None

    def update_fields(self, type_id: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        from psycopg.types.json import Json
        cols: list[str] = []
        params: list[Any] = []
        for col, val in fields.items():
            cols.append(f"{col} = %s")
            params.append(Json(val) if col == "default_tools" else val)
        cols.append("updated_by = %s")
        params.append(updated_by)
        params.append(type_id)
        assignments = ", ".join(cols)
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE skill_types SET {assignments}, updated_at = NOW() "
                    "WHERE type_id = %s RETURNING *",
                    tuple(params),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise SkillTypeNotFoundError(f"skill_type {type_id!r} not in catalog")
        return _serialize_pg_row(row)

    def upsert_type(self, row: dict[str, Any]) -> dict[str, Any]:
        """Durably store a skill type (``origin='proposal'`` for an approved one).

        ``ON CONFLICT DO UPDATE`` so re-approving / re-seeding is idempotent, and so
        a restart finds the type in the table instead of losing it with the process
        (the v2 gap: approval only mutated an in-process dict).
        """
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO skill_types (type_id, tenant_id, spec_json, origin, "
                    "approved_by, approved_at, label, label_en, delegation_level, "
                    "default_tools, enabled, updated_by) "
                    "VALUES (%s,%s,%s,%s,%s,NOW(),%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (type_id) DO UPDATE SET "
                    "spec_json=EXCLUDED.spec_json, origin=EXCLUDED.origin, "
                    "approved_by=EXCLUDED.approved_by, approved_at=EXCLUDED.approved_at, "
                    "label=EXCLUDED.label, label_en=EXCLUDED.label_en, "
                    "delegation_level=EXCLUDED.delegation_level, "
                    "default_tools=EXCLUDED.default_tools, enabled=EXCLUDED.enabled, "
                    "updated_by=EXCLUDED.updated_by, updated_at=NOW() RETURNING *",
                    (row["type_id"], row.get("tenant_id"), Json(row.get("spec_json") or {}),
                     row.get("origin") or "proposal", row.get("approved_by"),
                     row.get("label") or "", row.get("label_en") or row.get("label") or "",
                     int(row.get("delegation_level") or 0),
                     Json(list(row.get("default_tools") or [])),
                     bool(row.get("enabled", True)),
                     row.get("updated_by") or row.get("approved_by") or "proposal"),
                )
                stored = cur.fetchone()
            conn.commit()
        return _serialize_pg_row(stored) if stored else dict(row)


def _serialize_pg_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("created_at", "updated_at", "approved_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    if out.get("default_tools") is None:
        out["default_tools"] = []
    # R-7: `label_en` may be absent (older DB without the column) or NULL — fall
    # back to the VN label so the bilingual field is never missing/empty.
    if not out.get("label_en"):
        out["label_en"] = out.get("label", "")
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgSkillTypeStore | _InMemorySkillTypeStore | None = None


def _get_store() -> _PgSkillTypeStore | _InMemorySkillTypeStore:
    global _store
    if _store is None:
        _store = select_backend(_PgSkillTypeStore, _InMemorySkillTypeStore)
    return _store


def reset_store() -> None:
    """Reset the store singleton (tests). Re-seeds the in-memory backend + busts cache."""
    global _store
    with _lock:
        _store = None
    _invalidate_caches()


# ── Public API ───────────────────────────────────────────────────────────────

def _load_skill_types() -> list[dict[str, Any]]:
    """Durable list of skill_type metadata. FAIL-SAFE: on any DB error → in-code seed."""
    try:
        return _get_store().list_skill_types()
    except SkillTypeError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        return sorted(_seed_rows(), key=lambda r: r["type_id"])


def list_skill_types() -> list[dict[str, Any]]:
    """List skill_type metadata via the unified sot_cache ("skill_types"). FAIL-SAFE →
    seed. Admin writes invalidate this namespace immediately (no TTL wait)."""
    from ..sot_cache import cached_get
    return cached_get("skill_types", "all", _load_skill_types)


def get_skill_type(type_id: str) -> dict[str, Any] | None:
    """Fetch one skill_type's metadata by type_id, or None. FAIL-SAFE → in-code seed."""
    norm = normalize_type_id(type_id)
    try:
        return _get_store().get(norm)
    except SkillTypeError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe fallback to seed
        for r in _seed_rows():
            if r["type_id"] == norm:
                return r
        return None


def update_skill_type(type_id: str, *, updated_by: str, **fields: Any) -> dict[str, Any]:
    """Patch a skill_type's METADATA (label/delegation_level/default_tools/enabled).
    The config_schema / validation semantics are NEVER editable here. Ignores
    unknown keys / None values."""
    norm = normalize_type_id(type_id)
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "delegation_level":
            updates[col] = _validate_delegation(val)
        elif col == "default_tools":
            if not isinstance(val, list):
                raise SkillTypeValidationError("default_tools must be a list")
            updates[col] = [str(t).strip() for t in val if str(t).strip()]
        elif col == "enabled":
            updates[col] = bool(val)
        else:
            updates[col] = str(val).strip()
    if not updates:
        raise SkillTypeValidationError("no updatable fields provided")
    with _lock:
        result = _get_store().update_fields(norm, updates, updated_by)
    _invalidate_caches()
    return result


def record_approved(type_id: str, *, registration: dict[str, Any], approved_by: str,
                    tenant_id: str | None = None) -> dict[str, Any]:
    """Persist an APPROVED skill type so it survives a restart (T-31).

    The v2 gap this closes: approving a proposal only called
    ``register_skill_type`` — a mutation of an in-process dict — so the type
    vanished on restart and differed between replicas. The durable row
    (``origin='proposal'``) is the result; the proposal queue is only the inbox.
    ``registration`` is the full ``register_skill_type`` kwargs set, stored in
    ``spec_json`` so :func:`seed_and_load_registry` can re-register it verbatim.

    FAIL-SAFE on a DB that has not been migrated yet: logged as a warning and the
    in-process registration still stands (the approval itself already committed).
    Any other error propagates — a silent "approved but never stored" is exactly
    the bug being fixed.
    """
    norm = normalize_type_id(type_id)
    row = {
        "type_id": norm,
        "tenant_id": tenant_id or None,
        "spec_json": dict(registration or {}),
        "origin": "proposal",
        "approved_by": approved_by,
        "label": str(registration.get("display_name") or norm),
        "label_en": str(registration.get("display_name_en")
                        or registration.get("display_name") or norm),
        "delegation_level": int(registration.get("delegation_level") or 0),
        "default_tools": list(registration.get("default_tools") or []),
        "enabled": True,
        "updated_by": approved_by,
    }
    try:
        with _lock:
            stored = _get_store().upsert_type(row)
    except Exception as exc:  # noqa: BLE001 — classified below, never swallowed blind
        if _is_missing_table(exc):
            logger.warning(
                "skill_types table absent — approved type %r is registered in this "
                "process only until the migration runs", norm)
            return row
        raise
    _invalidate_caches()
    return stored


def _is_missing_table(exc: BaseException) -> bool:
    """True only for "relation does not exist" (a database that is not migrated yet).

    Narrow on purpose: every other DB error (constraint, permission, connection)
    must surface, so "the type was approved but not stored" cannot pass silently.
    """
    try:
        import psycopg
    except Exception:  # noqa: BLE001 — psycopg absent ⇒ cannot be this error
        return False
    return isinstance(exc, psycopg.errors.UndefinedTable)


def _invalidate_caches() -> None:
    """Bust the skill_types cache after a write (event-based). Best-effort."""
    try:
        from ..sot_cache import invalidate
        invalidate("skill_types")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass


# ── Seed-then-load: overlay DB metadata onto the code-registered skill_types ───

def seed_and_load_registry() -> None:
    """Boot entrypoint (mirrors workers.worker_seed): the base skill_types (with their
    config_schema / input-output schemas / DelegationLevel semantics) are registered
    in code at ``skill_types`` import; this overlays the EDITABLE METADATA (label,
    delegation_level, default_tools) FROM the DB so an admin edit is live without a
    redeploy. DB = SoT for metadata; code = SoT for validation semantics.

    On ANY DB error the code registrations stand as-is (fail-safe — the registry is
    never empty; the seeded metadata IS the code default)."""
    from . import DelegationLevel, _SKILL_TYPES  # noqa: PLC0415

    try:
        rows = list_skill_types()
    except Exception as exc:  # noqa: BLE001 - fail-safe: keep code registrations
        logger.warning("skill_types load failed (%s) — keeping code metadata", exc)
        return
    by_id = {r["type_id"]: r for r in rows}
    overlaid = 0
    restored = 0
    with _lock:
        for type_id, meta in by_id.items():
            entry = _SKILL_TYPES.get(type_id)
            if entry is None:
                # A DURABLE row the code does not register — an APPROVED PROPOSAL
                # (T-31). v2 lost these on restart because approval only mutated the
                # in-process dict; re-registering them here is what makes the
                # approval survive a restart and be identical on every replica.
                if _register_persisted(type_id, meta):
                    restored += 1
                continue
            entry["display_name"] = meta["label"] or entry["display_name"]
            # R-7: overlay the editable EN (Tổ/Team) label onto the live registry.
            entry["display_name_en"] = (
                meta.get("label_en") or entry.get("display_name_en")
                or meta["label"] or entry["display_name"])
            entry["delegation_level"] = DelegationLevel(int(meta["delegation_level"]))
            entry["default_tools"] = list(meta["default_tools"])
            overlaid += 1
    logger.info("skill_types metadata overlaid onto %d types (DB = SoT); "
                "%d approved type(s) restored from the catalog", overlaid, restored)


def _register_persisted(type_id: str, meta: dict[str, Any]) -> bool:
    """Re-register one persisted (proposal-approved) type into the live registry.

    Returns True when the type was registered. Per-row fail-safe: a malformed
    ``spec_json`` logs and is skipped, so one bad row can never empty the registry
    or crash the boot — the same posture as the overlay around it.
    """
    from . import register_skill_type  # noqa: PLC0415 — avoid an import cycle at module load

    spec = meta.get("spec_json")
    if isinstance(spec, str):
        import json
        try:
            spec = json.loads(spec)
        except (json.JSONDecodeError, TypeError):
            spec = None
    if not isinstance(spec, dict) or not spec.get("config_schema"):
        logger.warning("persisted skill_type %r has no usable spec_json — skipped",
                       type_id)
        return False
    try:
        register_skill_type(
            type_id,
            display_name=str(spec.get("display_name") or meta.get("label") or type_id),
            description=str(spec.get("description") or ""),
            config_schema=spec.get("config_schema") or {},
            execution_mode=str(spec.get("execution_mode") or "deterministic"),
            category=str(spec.get("category") or "transform"),
            input_schema=spec.get("input_schema"),
            output_schema=spec.get("output_schema"),
            delegation_level=_delegation(meta.get("delegation_level"),
                                         spec.get("delegation_level")),
            default_tools=list(meta.get("default_tools")
                               or spec.get("default_tools") or []),
        )
    except Exception as exc:  # noqa: BLE001 — one bad row must not break the registry
        logger.warning("persisted skill_type %r could not be registered: %s",
                       type_id, exc)
        return False
    return True


def _delegation(*candidates: Any):
    """First usable delegation level among ``candidates`` → ``DelegationLevel``."""
    from . import DelegationLevel  # noqa: PLC0415 — same cycle guard as above

    for value in candidates:
        if value is None:
            continue
        try:
            return DelegationLevel(_validate_delegation(value))
        except (SkillTypeValidationError, ValueError):
            continue
    return DelegationLevel(0)
