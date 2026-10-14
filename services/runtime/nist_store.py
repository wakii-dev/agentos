"""NIST AI RMF profile store (config-sot P1, §3A + compliance decision).

Dual backend (Pg / in-memory), mirroring ``tenant_registry``. SoT for the
per-vertical NIST compliance profile (mandatory_controls, delegation_max,
confidence/amount thresholds, vertical-specific extras).

COMPLIANCE (program decision §147): NIST profiles are admin full-editable via the
UI, but EVERY edit is audited (at the route layer) AND versioned — ``update_profile``
appends the PRIOR row to ``nist_profiles_history`` and bumps ``version`` so the
change is traceable.

FAIL-SAFE: ``load_profile`` tolerates a DB error and falls back to the in-code
seed (``migrations.domains.seed_nist``); a missing vertical falls back to
``'general'`` — the STRICTEST profile — never to "no gate". The in-code
``nist_profile_loader._PROFILES`` remains the second-line fallback so governance
never fails open.
"""
from __future__ import annotations

import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

# Editable structured fields + the extra JSONB bag.
_UPDATABLE = (
    "name", "mandatory_controls", "delegation_max",
    "confidence_threshold", "amount_threshold_vnd", "extra",
)


class NistError(Exception):
    """Base class for NIST-store errors."""


class NistValidationError(NistError):
    """Field failed validation (route → 422)."""


class NistNotFoundError(NistError):
    """Update on a vertical that has no profile (route → 404)."""


def _seed_rows() -> dict[str, dict[str, Any]]:
    """Canonical NIST seed keyed by vertical (from the migration constants)."""
    from .migrations.domains import seed_nist
    out: dict[str, dict[str, Any]] = {}
    now = now_iso()
    for p in seed_nist():
        out[p["vertical"]] = {
            "vertical": p["vertical"],
            "name": p["name"],
            "mandatory_controls": list(p.get("mandatory_controls") or []),
            "delegation_max": p["delegation_max"],
            "confidence_threshold": p.get("confidence_threshold"),
            "amount_threshold_vnd": p.get("amount_threshold_vnd"),
            "extra": dict(p.get("extra") or {}),
            "version": 1,
            "updated_by": "seed",
            "updated_at": now,
        }
    return out


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryNistStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = _seed_rows()
        self._history: list[dict[str, Any]] = []

    def list_profiles(self) -> list[dict[str, Any]]:
        with _lock:
            return sorted((dict(r) for r in self._rows.values()),
                          key=lambda r: r["vertical"])

    def get(self, vertical: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get(vertical)
            return dict(row) if row else None

    def insert(self, row: dict[str, Any]) -> bool:
        """Seed-only insert; returns False (no-op) when the vertical already exists."""
        with _lock:
            if row["vertical"] in self._rows:
                return False
            self._rows[row["vertical"]] = dict(row)
            return True

    def update(self, vertical: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        with _lock:
            row = self._rows.get(vertical)
            if row is None:
                raise NistNotFoundError(f"nist profile {vertical!r} not found")
            # Append the CURRENT (pre-edit) row to history before mutating.
            self._history.append(dict(row))
            row.update(fields)
            row["version"] = int(row["version"]) + 1
            row["updated_by"] = updated_by
            row["updated_at"] = now_iso()
            return dict(row)

    def list_history(self, vertical: str) -> list[dict[str, Any]]:
        with _lock:
            return sorted((dict(h) for h in self._history if h["vertical"] == vertical),
                          key=lambda h: h["version"], reverse=True)


class _PgNistStore(PgConnMixin):
    def list_profiles(self) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM nist_profiles ORDER BY vertical")
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def get(self, vertical: str) -> dict[str, Any] | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM nist_profiles WHERE vertical = %s", (vertical,))
            row = cur.fetchone()
        return _serialize(row) if row else None

    def insert(self, row: dict[str, Any]) -> bool:
        """Seed-only insert (ON CONFLICT DO NOTHING). Returns True only when a row
        was actually inserted (the vertical did not already exist)."""
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO nist_profiles "
                    "(vertical, name, mandatory_controls, delegation_max, "
                    " confidence_threshold, amount_threshold_vnd, extra, version, updated_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s) "
                    "ON CONFLICT (vertical) DO NOTHING",
                    (row["vertical"], row["name"], Json(row["mandatory_controls"]),
                     row["delegation_max"], row["confidence_threshold"],
                     row["amount_threshold_vnd"], Json(row["extra"]), row["updated_by"]),
                )
                inserted = cur.rowcount
            conn.commit()
        return inserted == 1

    def update(self, vertical: str, fields: dict[str, Any], updated_by: str) -> dict[str, Any]:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                # Lock + read the current row, append it to history, then UPDATE.
                cur.execute(
                    "SELECT * FROM nist_profiles WHERE vertical = %s FOR UPDATE",
                    (vertical,))
                cur_row = cur.fetchone()
                if cur_row is None:
                    raise NistNotFoundError(f"nist profile {vertical!r} not found")
                cur.execute(
                    "INSERT INTO nist_profiles_history "
                    "(vertical, name, mandatory_controls, delegation_max, "
                    " confidence_threshold, amount_threshold_vnd, extra, version, updated_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (cur_row["vertical"], cur_row["name"],
                     Json(cur_row["mandatory_controls"]), cur_row["delegation_max"],
                     cur_row["confidence_threshold"], cur_row["amount_threshold_vnd"],
                     Json(cur_row["extra"]), cur_row["version"], cur_row["updated_by"]),
                )
                set_cols: list[str] = []
                params: list[Any] = []
                for col, val in fields.items():
                    set_cols.append(f"{col} = %s")
                    params.append(Json(val) if col in ("mandatory_controls", "extra") else val)
                params.append(vertical)
                cur.execute(
                    f"UPDATE nist_profiles SET {', '.join(set_cols)}, "
                    "version = version + 1, updated_by = %s, updated_at = NOW() "
                    "WHERE vertical = %s RETURNING *",
                    tuple(params[:-1]) + (updated_by, vertical),
                )
                row = cur.fetchone()
            conn.commit()
        return _serialize(row)

    def list_history(self, vertical: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM nist_profiles_history WHERE vertical = %s "
                "ORDER BY version DESC", (vertical,))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for key in ("updated_at",):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    if out.get("mandatory_controls") is None:
        out["mandatory_controls"] = []
    if out.get("extra") is None:
        out["extra"] = {}
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgNistStore | _InMemoryNistStore | None = None


def _get_store() -> _PgNistStore | _InMemoryNistStore:
    global _store
    if _store is None:
        _store = select_backend(_PgNistStore, _InMemoryNistStore)
    return _store


def reset_store() -> None:
    global _store
    with _lock:
        _store = None
    try:
        from .sot_cache import invalidate

        invalidate("nist")
    except Exception:  # noqa: BLE001 - best-effort cache bust on reset
        pass


# ── Public API ───────────────────────────────────────────────────────────────

def _to_profile_shape(row: dict[str, Any]) -> dict[str, Any]:
    """Project a store row to the legacy ``load_profile`` dict shape (the shape
    ``nist_profile_loader._PROFILES`` values + policy gate consume). The structured
    columns map back to top-level keys; ``extra`` is merged flat (bias_check_required
    / max_ai_turns / csat_minimum…)."""
    profile: dict[str, Any] = {
        "name": row["name"],
        "version": str(row.get("version", 1)),
        "mandatory_controls": list(row.get("mandatory_controls") or []),
        "delegation_max": row["delegation_max"],
    }
    if row.get("confidence_threshold") is not None:
        profile["confidence_threshold"] = row["confidence_threshold"]
    if row.get("amount_threshold_vnd") is not None:
        profile["amount_threshold_vnd"] = row["amount_threshold_vnd"]
    for k, v in (row.get("extra") or {}).items():
        profile[k] = v
    return profile


def _load_profile(vertical: str) -> dict[str, Any]:
    """Durable load of the NIST profile (legacy ``load_profile`` shape).

    FAIL-SAFE: a DB error falls back to the in-code seed; a missing vertical falls
    back to ``'general'`` (the strictest profile) — never to an empty/no-gate
    profile."""
    try:
        row = _get_store().get(vertical)
        if row is None:
            row = _get_store().get("general")
        if row is not None:
            return _to_profile_shape(row)
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        pass
    seed = _seed_rows()
    row = seed.get(vertical) or seed.get("general")
    return _to_profile_shape(row) if row else {}


def load_profile(vertical: str) -> dict[str, Any]:
    """Load the NIST profile for a vertical via the unified sot_cache ("nist" — a
    SECURITY namespace: shorter TTL backstop + never-cache-a-failed-load). Degrades
    to a direct DB read when the cache is unavailable; on a DB error falls back to
    the strictest in-code seed (never to a no-gate profile). The caller
    (nist_profile_loader) additionally guards with the in-code ``_PROFILES``
    constant as the last line of defence. Admin NIST edits invalidate immediately."""
    from .sot_cache import cached_get

    return cached_get("nist", vertical or "general", lambda: _load_profile(vertical))


def list_profiles() -> list[dict[str, Any]]:
    """List all stored NIST profiles (raw store shape). FAIL-SAFE → seed."""
    try:
        return _get_store().list_profiles()
    except NistError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe
        return sorted(_seed_rows().values(), key=lambda r: r["vertical"])


def get_profile_row(vertical: str) -> dict[str, Any] | None:
    """Fetch the raw stored row (structured shape, for the admin API). FAIL-SAFE."""
    try:
        return _get_store().get(vertical)
    except NistError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe
        return _seed_rows().get(vertical)


_VALID_DELEGATION = {"L1", "L2", "L3", "L4", "L5"}


def update_profile(vertical: str, *, updated_by: str, **fields: Any) -> dict[str, Any]:
    """Edit a NIST profile (admin). Appends the prior row to history + bumps
    version. Raises NistValidationError / NistNotFoundError.

    Only whitelisted fields are accepted; ``mandatory_controls`` must be a list,
    ``extra`` a dict, ``delegation_max`` one of L1..L5."""
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "mandatory_controls":
            if not isinstance(val, list):
                raise NistValidationError("mandatory_controls must be a list")
            updates[col] = list(val)
        elif col == "extra":
            if not isinstance(val, dict):
                raise NistValidationError("extra must be an object")
            updates[col] = dict(val)
        elif col == "delegation_max":
            if val not in _VALID_DELEGATION:
                raise NistValidationError(
                    f"delegation_max must be one of {sorted(_VALID_DELEGATION)}")
            updates[col] = val
        elif col == "confidence_threshold":
            updates[col] = float(val)
        elif col == "amount_threshold_vnd":
            updates[col] = int(val)
        else:
            updates[col] = str(val).strip()
    if not updates:
        raise NistValidationError("no updatable fields provided")
    if not (updated_by or "").strip():
        raise NistValidationError("updated_by is required (compliance audit)")
    with _lock:
        result = _get_store().update(vertical, updates, updated_by.strip())
    # Invalidate AFTER the commit so the new profile is live immediately on every
    # replica (security-sensitive; no TTL wait). Best-effort.
    try:
        from .sot_cache import invalidate

        invalidate("nist")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
    return result


def create_profile(vertical: str, *, updated_by: str, **fields: Any) -> dict[str, Any] | None:
    """Seed a NIST profile for a NEW vertical (domain-pack onboarding). Idempotent
    + seed-only: if a profile already exists for the vertical, this is a NO-OP and
    returns the existing row (NEVER clobbers an admin-tightened profile).

    Validates the same whitelisted fields as ``update_profile`` (``name`` +
    ``delegation_max`` are required for a brand-new row). Returns the created (or
    pre-existing) row, or None if the vertical could not be resolved."""
    vert = (vertical or "").strip().lower()
    if not vert:
        raise NistValidationError("vertical is required")
    if not (updated_by or "").strip():
        raise NistValidationError("updated_by is required (compliance audit)")
    # Seed-only: never clobber an existing profile.
    existing = get_profile_row(vert)
    if existing is not None:
        return existing
    name = str(fields.get("name") or "").strip()
    if not name:
        raise NistValidationError("name is required to create a profile")
    delegation = fields.get("delegation_max") or "L4"
    if delegation not in _VALID_DELEGATION:
        raise NistValidationError(
            f"delegation_max must be one of {sorted(_VALID_DELEGATION)}")
    controls = fields.get("mandatory_controls") or []
    if not isinstance(controls, list):
        raise NistValidationError("mandatory_controls must be a list")
    extra = fields.get("extra") or {}
    if not isinstance(extra, dict):
        raise NistValidationError("extra must be an object")
    ct = fields.get("confidence_threshold")
    at = fields.get("amount_threshold_vnd")
    row = {
        "vertical": vert,
        "name": name,
        "mandatory_controls": list(controls),
        "delegation_max": delegation,
        "confidence_threshold": None if ct is None else float(ct),
        "amount_threshold_vnd": None if at is None else int(at),
        "extra": dict(extra),
        "version": 1,
        "updated_by": updated_by.strip(),
        "updated_at": now_iso(),
    }
    with _lock:
        inserted = _get_store().insert(row)
    # Bust the cache so the new profile is live immediately (best-effort).
    try:
        from .sot_cache import invalidate

        invalidate("nist")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
    if not inserted:
        # Lost a race — another writer seeded it first; return the existing row.
        return get_profile_row(vert)
    return get_profile_row(vert)


def list_history(vertical: str) -> list[dict[str, Any]]:
    """Return the version history for a vertical's NIST profile (newest first)."""
    try:
        return _get_store().list_history(vertical)
    except NistError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe: no history on DB error
        return []
