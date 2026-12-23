"""Per-domain×feature redaction-policy store (config-sot P1, §3A).

⚠ PII-CRITICAL. Dual backend (Pg / in-memory), mirroring ``tenant_registry``. SoT
for the per-domain×feature ``RedactionPolicy`` (mask_identity, mask_sample_values,
preserve_deidentified_amounts, extra) that was hardcoded in
``ai.redactor.register_finance_policies`` + ``ai.redactor_hr.register_hr_policies``.

COMPLIANCE (program decision §147): redaction policies are admin full-editable via
the UI, but every edit is audited (route layer) AND versioned —
``update_policy`` appends the prior row to ``domain_redaction_policies_history``
and bumps ``version``.

FAIL-SAFE (the hard PII invariant): ``get_policy`` tolerates a DB error and falls
back to the in-code seed (``migrations.domains.seed_redaction``). The fallback is
the SAME policy as the seed — never WEAKER. A policy that is unknown in BOTH the
store and the seed returns ``None``; the caller (redactor) then keeps the in-code
``PolicyRegistry`` fail-closed behaviour (refuse to proceed), so an unknown surface
is never silently sent un-redacted.
"""
from __future__ import annotations

import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()

_UPDATABLE = (
    "mask_identity", "mask_sample_values", "preserve_deidentified_amounts", "extra",
)


class RedactionStoreError(Exception):
    """Base class for redaction-store errors."""


class RedactionValidationError(RedactionStoreError):
    """Field failed validation (route → 422)."""


class RedactionNotFoundError(RedactionStoreError):
    """Update on a (domain, feature) that has no policy (route → 404)."""


def _seed_rows() -> dict[tuple[str, str], dict[str, Any]]:
    from .migrations.domains import seed_redaction
    out: dict[tuple[str, str], dict[str, Any]] = {}
    now = now_iso()
    for r in seed_redaction():
        out[(r["domain"], r["feature"])] = {
            "domain": r["domain"],
            "feature": r["feature"],
            "mask_identity": bool(r["mask_identity"]),
            "mask_sample_values": bool(r["mask_sample_values"]),
            "preserve_deidentified_amounts": bool(r["preserve_deidentified_amounts"]),
            "extra": dict(r.get("extra") or {}),
            "version": 1,
            "updated_by": "seed",
            "updated_at": now,
        }
    return out


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryRedactionStore:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], dict[str, Any]] = _seed_rows()
        self._history: list[dict[str, Any]] = []

    def list_policies(self) -> list[dict[str, Any]]:
        with _lock:
            return sorted((dict(r) for r in self._rows.values()),
                          key=lambda r: (r["domain"], r["feature"]))

    def get(self, domain: str, feature: str) -> dict[str, Any] | None:
        with _lock:
            row = self._rows.get((domain, feature))
            return dict(row) if row else None

    def insert(self, row: dict[str, Any]) -> bool:
        """Seed-only insert; returns False (no-op) when the policy already exists."""
        with _lock:
            key = (row["domain"], row["feature"])
            if key in self._rows:
                return False
            self._rows[key] = dict(row)
            return True

    def update(self, domain: str, feature: str, fields: dict[str, Any],
               updated_by: str) -> dict[str, Any]:
        with _lock:
            row = self._rows.get((domain, feature))
            if row is None:
                raise RedactionNotFoundError(
                    f"redaction policy {domain!r}/{feature!r} not found")
            self._history.append(dict(row))
            row.update(fields)
            row["version"] = int(row["version"]) + 1
            row["updated_by"] = updated_by
            row["updated_at"] = now_iso()
            return dict(row)

    def list_history(self, domain: str, feature: str) -> list[dict[str, Any]]:
        with _lock:
            return sorted(
                (dict(h) for h in self._history
                 if h["domain"] == domain and h["feature"] == feature),
                key=lambda h: h["version"], reverse=True)


class _PgRedactionStore(PgConnMixin):
    def list_policies(self) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM domain_redaction_policies "
                        "ORDER BY domain, feature")
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def get(self, domain: str, feature: str) -> dict[str, Any] | None:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM domain_redaction_policies "
                "WHERE domain = %s AND feature = %s", (domain, feature))
            row = cur.fetchone()
        return _serialize(row) if row else None

    def insert(self, row: dict[str, Any]) -> bool:
        """Seed-only insert (ON CONFLICT DO NOTHING). Returns True only when a row
        was actually inserted (the policy did not already exist)."""
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO domain_redaction_policies "
                    "(domain, feature, mask_identity, mask_sample_values, "
                    " preserve_deidentified_amounts, extra, version, updated_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 1, %s) "
                    "ON CONFLICT (domain, feature) DO NOTHING",
                    (row["domain"], row["feature"], bool(row["mask_identity"]),
                     bool(row["mask_sample_values"]),
                     bool(row["preserve_deidentified_amounts"]),
                     Json(row["extra"]), row["updated_by"]),
                )
                inserted = cur.rowcount
            conn.commit()
        return inserted == 1

    def update(self, domain: str, feature: str, fields: dict[str, Any],
               updated_by: str) -> dict[str, Any]:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM domain_redaction_policies "
                    "WHERE domain = %s AND feature = %s FOR UPDATE",
                    (domain, feature))
                cur_row = cur.fetchone()
                if cur_row is None:
                    raise RedactionNotFoundError(
                        f"redaction policy {domain!r}/{feature!r} not found")
                cur.execute(
                    "INSERT INTO domain_redaction_policies_history "
                    "(domain, feature, mask_identity, mask_sample_values, "
                    " preserve_deidentified_amounts, extra, version, updated_by) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (cur_row["domain"], cur_row["feature"],
                     bool(cur_row["mask_identity"]), bool(cur_row["mask_sample_values"]),
                     bool(cur_row["preserve_deidentified_amounts"]),
                     Json(cur_row["extra"]), cur_row["version"], cur_row["updated_by"]),
                )
                set_cols: list[str] = []
                params: list[Any] = []
                for col, val in fields.items():
                    set_cols.append(f"{col} = %s")
                    params.append(Json(val) if col == "extra" else val)
                cur.execute(
                    f"UPDATE domain_redaction_policies SET {', '.join(set_cols)}, "
                    "version = version + 1, updated_by = %s, updated_at = NOW() "
                    "WHERE domain = %s AND feature = %s RETURNING *",
                    tuple(params) + (updated_by, domain, feature),
                )
                row = cur.fetchone()
            conn.commit()
        return _serialize(row)

    def list_history(self, domain: str, feature: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM domain_redaction_policies_history "
                "WHERE domain = %s AND feature = %s ORDER BY version DESC",
                (domain, feature))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out.pop("id", None)
    for key in ("updated_at",):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    for bcol in ("mask_identity", "mask_sample_values", "preserve_deidentified_amounts"):
        if bcol in out:
            out[bcol] = bool(out[bcol])
    if out.get("extra") is None:
        out["extra"] = {}
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgRedactionStore | _InMemoryRedactionStore | None = None


def _get_store() -> _PgRedactionStore | _InMemoryRedactionStore:
    global _store
    if _store is None:
        _store = select_backend(_PgRedactionStore, _InMemoryRedactionStore)
    return _store


def reset_store() -> None:
    global _store
    with _lock:
        _store = None
    try:
        from .sot_cache import invalidate

        invalidate("redaction")
    except Exception:  # noqa: BLE001 - best-effort cache bust on reset
        pass


# ── Public API ───────────────────────────────────────────────────────────────

def _load_policy(domain: str, feature: str) -> dict[str, Any] | None:
    """Durable read of the policy for (domain, feature) or None.

    FAIL-SAFE (PII): a DB error falls back to the in-code seed (SAME policy). An
    unknown (domain, feature) returns None in BOTH the store and the seed → the
    caller keeps the fail-CLOSED in-code registry behaviour (refuse to send raw)."""
    try:
        row = _get_store().get(domain, feature)
        if row is not None:
            return row
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        pass
    return _seed_rows().get((domain, feature))


def get_policy(domain: str, feature: str) -> dict[str, Any] | None:
    """Return the stored policy for (domain, feature) via the unified sot_cache
    ("redaction" — a SECURITY namespace: shorter TTL backstop + never-cache-a-
    failed-load). Degrades to a direct DB read when the cache is unavailable; on a
    DB error falls back to the SAME in-code seed policy (never weaker). An unknown
    (domain, feature) returns None → the caller keeps the fail-CLOSED behaviour.
    Admin redaction edits invalidate this namespace immediately (no TTL wait)."""
    from .sot_cache import cached_get

    return cached_get("redaction", f"{domain}\x1f{feature}",
                      lambda: _load_policy(domain, feature))


def list_policies() -> list[dict[str, Any]]:
    """List all stored redaction policies. FAIL-SAFE → seed."""
    try:
        return _get_store().list_policies()
    except RedactionStoreError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe
        return sorted(_seed_rows().values(), key=lambda r: (r["domain"], r["feature"]))


def update_policy(domain: str, feature: str, *, updated_by: str,
                  **fields: Any) -> dict[str, Any]:
    """Edit a redaction policy (admin). Appends prior row to history + bumps
    version. Raises RedactionValidationError / RedactionNotFoundError."""
    updates: dict[str, Any] = {}
    for col in _UPDATABLE:
        val = fields.get(col)
        if val is None:
            continue
        if col == "extra":
            if not isinstance(val, dict):
                raise RedactionValidationError("extra must be an object")
            updates[col] = dict(val)
        else:
            if not isinstance(val, bool):
                raise RedactionValidationError(f"{col} must be a boolean")
            updates[col] = bool(val)
    if not updates:
        raise RedactionValidationError("no updatable fields provided")
    if not (updated_by or "").strip():
        raise RedactionValidationError("updated_by is required (compliance audit)")
    with _lock:
        result = _get_store().update(domain, feature, updates, updated_by.strip())
    # Invalidate AFTER the commit so the new PII policy is live immediately on every
    # replica (security-sensitive; no TTL wait). Best-effort.
    try:
        from .sot_cache import invalidate

        invalidate("redaction")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
    return result


def create_policy(domain: str, feature: str, *, updated_by: str,
                  **fields: Any) -> dict[str, Any] | None:
    """Seed a redaction policy for a NEW (domain, feature) (domain-pack onboarding).

    ⚠ PII-CRITICAL + seed-only + idempotent: if a policy already exists for
    (domain, feature) this is a NO-OP and returns the existing row (NEVER clobbers
    an admin-tightened policy). Boolean fields default fail-SAFE (mask_identity=True,
    de-identified amounts NOT preserved) when omitted. Returns the created (or
    pre-existing) row."""
    dom = (domain or "").strip().lower()
    feat = (feature or "").strip()
    if not dom:
        raise RedactionValidationError("domain is required")
    if not feat:
        raise RedactionValidationError("feature is required")
    if not (updated_by or "").strip():
        raise RedactionValidationError("updated_by is required (compliance audit)")
    # Seed-only: never clobber an existing policy.
    existing = get_policy(dom, feat)
    if existing is not None:
        return existing
    extra = fields.get("extra")
    if extra is not None and not isinstance(extra, dict):
        raise RedactionValidationError("extra must be an object")

    def _flag(key: str, default: bool) -> bool:
        val = fields.get(key)
        if val is None:
            return default
        if not isinstance(val, bool):
            raise RedactionValidationError(f"{key} must be a boolean")
        return bool(val)

    row = {
        "domain": dom,
        "feature": feat,
        # Fail-SAFE defaults: identity always masked unless explicitly relaxed.
        "mask_identity": _flag("mask_identity", True),
        "mask_sample_values": _flag("mask_sample_values", False),
        "preserve_deidentified_amounts": _flag("preserve_deidentified_amounts", False),
        "extra": dict(extra or {}),
        "version": 1,
        "updated_by": updated_by.strip(),
        "updated_at": now_iso(),
    }
    with _lock:
        inserted = _get_store().insert(row)
    try:
        from .sot_cache import invalidate

        invalidate("redaction")
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
    if not inserted:
        return get_policy(dom, feat)
    return get_policy(dom, feat)


def list_history(domain: str, feature: str) -> list[dict[str, Any]]:
    """Version history for a policy (newest first)."""
    try:
        return _get_store().list_history(domain, feature)
    except RedactionStoreError:
        raise
    except Exception:  # noqa: BLE001 - fail-safe
        return []
