"""G10 — Worker Type Proposal review queue.

Proposals flow: pending → approved/rejected. Approved types get registered.

Storage (authoring-loop R-B3, Phase-2): Postgres-backed when ``AGENTOS_DB_URL``
is a ``postgresql://`` URL (multi-replica safe, hard tenant-isolated), with an
in-memory fallback for tests/dev. The legacy JSON file
(``data/skill_type_proposals.json``) is gone — it was dev junk with no tenant.

The 4 public functions (``propose_type``/``list_proposals``/``approve_proposal``/
``reject_proposal``) keep their exact signatures and return-dict shape so
``team_composer`` + existing callers don't break; only the storage layer changed.
"""
from __future__ import annotations

import logging
import threading
import uuid
from typing import Any

from . import register_skill_type, DelegationLevel, EXECUTION_MODES, CATEGORIES
from .._store_base import now_iso, select_backend, PgConnMixin

logger = logging.getLogger(__name__)

# Guards the read-modify-write sequences in the public functions (in-process
# dedup + status transitions). Multi-replica correctness for the rare
# concurrent-approve race is bounded by the not-pending check re-read under lock.
_lock = threading.RLock()


def _validate_config_schema(schema: Any) -> None:
    """Basic shape check: must have 'type' and 'properties'."""
    if not isinstance(schema, dict):
        raise ValueError("suggested_config_schema must be a dict")
    if "type" not in schema:
        raise ValueError("suggested_config_schema missing 'type'")
    if "properties" not in schema:
        raise ValueError("suggested_config_schema missing 'properties'")


# ── Storage backends ─────────────────────────────────────────────────────────

class _InMemoryProposalsStore:
    """In-memory proposal store for tests/dev (no DB required)."""

    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []

    def insert(self, proposal: dict[str, Any]) -> None:
        self._rows.append(dict(proposal))

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        rows = self._rows if status is None else [r for r in self._rows if r["status"] == status]
        return [dict(r) for r in rows]

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        for r in self._rows:
            if r["id"] == proposal_id:
                return dict(r)
        return None

    def save(self, proposal: dict[str, Any]) -> None:
        for i, r in enumerate(self._rows):
            if r["id"] == proposal["id"]:
                self._rows[i] = dict(proposal)
                return
        self._rows.append(dict(proposal))

    def transition(self, proposal: dict[str, Any], *, expected_status: str) -> bool:
        """Atomically persist ``proposal`` only if the stored row is still in
        ``expected_status``. Returns True on success, False if another writer
        already moved it. Mirrors the conditional UPDATE the Postgres backend
        uses so both backends share the same not-pending contract."""
        for i, r in enumerate(self._rows):
            if r["id"] == proposal["id"]:
                if r["status"] != expected_status:
                    return False
                self._rows[i] = dict(proposal)
                return True
        return False


class _PgProposalsStore(PgConnMixin):
    """PostgreSQL-backed proposal store. Full dict in a JSONB ``data`` blob;
    ``tenant_id`` / ``status`` / ``proposed_id`` promoted to columns for
    indexed, tenant-scoped filtering."""

    def insert(self, proposal: dict[str, Any]) -> None:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO skill_type_proposals "
                    "(id, tenant_id, proposed_id, status, data) VALUES (%s, %s, %s, %s, %s)",
                    (proposal["id"], proposal.get("tenant_id", ""), proposal["proposed_id"],
                     proposal["status"], Json(proposal)),
                )
            conn.commit()

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT data FROM skill_type_proposals"
        params: tuple = ()
        if status is not None:
            sql += " WHERE status = %s"
            params = (status,)
        sql += " ORDER BY created_at"
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [r["data"] for r in rows]

    def get(self, proposal_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT data FROM skill_type_proposals WHERE id = %s", (proposal_id,))
                row = cur.fetchone()
        return row["data"] if row else None

    def save(self, proposal: dict[str, Any]) -> None:
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE skill_type_proposals SET status = %s, data = %s, updated_at = NOW() "
                    "WHERE id = %s",
                    (proposal["status"], Json(proposal), proposal["id"]),
                )
            conn.commit()

    def transition(self, proposal: dict[str, Any], *, expected_status: str) -> bool:
        """Atomically move a row out of ``expected_status``. The status guard is
        enforced by the DB (``WHERE id = %s AND status = %s``) so two replicas
        cannot both win the transition — mirrors ``store.decide_approval``. The
        in-process ``_lock`` only serialises within one worker; this is the
        cross-replica safety net (R-B3 — multi-replica safe)."""
        from psycopg.types.json import Json
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE skill_type_proposals SET status = %s, data = %s, updated_at = NOW() "
                    "WHERE id = %s AND status = %s",
                    (proposal["status"], Json(proposal), proposal["id"], expected_status),
                )
                changed = cur.rowcount
            conn.commit()
        return changed == 1


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgProposalsStore | _InMemoryProposalsStore | None = None


def _get_store() -> _PgProposalsStore | _InMemoryProposalsStore:
    global _store
    if _store is None:
        _store = select_backend(_PgProposalsStore, _InMemoryProposalsStore)
    return _store


# ── Public API (signatures unchanged) ────────────────────────────────────────

def propose_type(
    proposed_id: str,
    reason: str,
    suggested_config_schema: dict,
    proposed_by: str,
    tenant_id: str = "",
) -> dict[str, Any]:
    """Create a new type proposal. Raises ValueError on invalid schema or duplicate pending."""
    _validate_config_schema(suggested_config_schema)
    with _lock:
        store = _get_store()
        # Dedup: same proposed_id while pending.
        for p in store.list("pending"):
            if p["proposed_id"] == proposed_id:
                raise ValueError(
                    f"Proposal for '{proposed_id}' already pending (id={p['id']})"
                )
        proposal: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "proposed_id": proposed_id,
            "reason": reason,
            "suggested_config_schema": suggested_config_schema,
            "proposed_by": proposed_by,
            "tenant_id": tenant_id,
            "status": "pending",
            "created_at": now_iso(),
            "history": [
                {"action": "proposed", "by": proposed_by, "at": now_iso()}
            ],
        }
        store.insert(proposal)
    return proposal


def list_proposals(status: str | None = None) -> list[dict[str, Any]]:
    """List proposals, optionally filtered by status."""
    with _lock:
        return _get_store().list(status)


def approve_proposal(
    proposal_id: str, approved_by: str, *, register: bool = True
) -> dict[str, Any]:
    """Approve a proposal. If register=True, immediately register the type."""
    with _lock:
        store = _get_store()
        p = store.get(proposal_id)
        if p is None:
            raise KeyError(f"Proposal {proposal_id} not found")
        if p["status"] != "pending":
            raise ValueError(f"Proposal {proposal_id} is not pending (status={p['status']})")
        p["status"] = "approved"
        p["approved_by"] = approved_by
        p["approved_at"] = now_iso()
        p["history"].append(
            {"action": "approved", "by": approved_by, "at": now_iso()}
        )
        # Persist the transition FIRST (atomic, status-guarded). Only register
        # the type if we actually won the pending→approved transition — otherwise
        # a concurrent approver on another replica already did, and registering
        # again here would double-fire / clobber the registry entry.
        if not store.transition(p, expected_status="pending"):
            raise ValueError(
                f"Proposal {proposal_id} is not pending (concurrent decision)"
            )
        if register:
            # ``execution_mode`` + ``category`` are REQUIRED register_skill_type facets
            # (single source of truth). A proposal may carry suggested facets; absent
            # those, default conservatively — ``deterministic`` (the cautious cost/trust
            # choice: a new type bills nothing until proven to call an LLM) and the
            # generic ``transform`` processing stage. Validate against the enums so an
            # out-of-range suggestion falls back rather than raising at approval time.
            mode = p.get("suggested_execution_mode")
            if mode not in EXECUTION_MODES:
                mode = "deterministic"
            cat = p.get("suggested_category")
            if cat not in CATEGORIES:
                cat = "transform"
            registration = {
                "display_name": p["proposed_id"].replace("_", " ").title(),
                "description": p["reason"],
                "config_schema": p["suggested_config_schema"],
                "delegation_level": int(DelegationLevel.L1),
                "execution_mode": mode,
                "category": cat,
            }
            register_skill_type(
                p["proposed_id"],
                display_name=registration["display_name"],
                description=registration["description"],
                config_schema=registration["config_schema"],
                delegation_level=DelegationLevel.L1,
                execution_mode=mode,
                category=cat,
            )
            # T-31: and PERSIST it. ``register_skill_type`` alone only mutates an
            # in-process dict, so before this the approved type was lost on restart
            # and absent on every other replica. ``skill_types`` is the durable
            # result; ``seed_and_load_registry`` re-registers it at boot.
            from .skill_type_store import record_approved
            record_approved(p["proposed_id"], registration=registration,
                            approved_by=approved_by,
                            tenant_id=p.get("tenant_id") or None)
        return p


def reject_proposal(
    proposal_id: str, rejected_by: str, reason: str
) -> dict[str, Any]:
    """Reject a proposal with reason."""
    with _lock:
        store = _get_store()
        p = store.get(proposal_id)
        if p is None:
            raise KeyError(f"Proposal {proposal_id} not found")
        if p["status"] != "pending":
            raise ValueError(f"Proposal {proposal_id} is not pending (status={p['status']})")
        p["status"] = "rejected"
        p["rejected_by"] = rejected_by
        p["rejection_reason"] = reason
        p["rejected_at"] = now_iso()
        p["history"].append(
            {"action": "rejected", "by": rejected_by, "reason": reason, "at": now_iso()}
        )
        # Atomic, status-guarded transition (see approve_proposal). Losing the
        # race means another replica already decided this proposal.
        if not store.transition(p, expected_status="pending"):
            raise ValueError(
                f"Proposal {proposal_id} is not pending (concurrent decision)"
            )
        return p


def edit_proposal(
    proposal_id: str,
    by: str,
    *,
    reason: str | None = None,
    suggested_config_schema: dict | None = None,
) -> dict[str, Any]:
    """Owner-edit a still-pending proposal.

    Only ``reason`` and ``suggested_config_schema`` are editable; ``proposed_id``
    is immutable (it is the dedup key + the future skill_type id). Raises
    ``KeyError`` if the proposal does not exist, ``ValueError`` if it is no longer
    pending or the supplied schema is invalid. Appends an ``edited`` history entry
    listing the fields that changed.
    """
    if suggested_config_schema is not None:
        _validate_config_schema(suggested_config_schema)
    with _lock:
        store = _get_store()
        p = store.get(proposal_id)
        if p is None:
            raise KeyError(f"Proposal {proposal_id} not found")
        if p["status"] != "pending":
            raise ValueError(f"Proposal {proposal_id} is not pending (status={p['status']})")
        changed_fields: list[str] = []
        if reason is not None and reason != p.get("reason"):
            p["reason"] = reason
            changed_fields.append("reason")
        if suggested_config_schema is not None and suggested_config_schema != p.get("suggested_config_schema"):
            p["suggested_config_schema"] = suggested_config_schema
            changed_fields.append("suggested_config_schema")
        p["history"].append(
            {"action": "edited", "by": by, "at": now_iso(), "fields": changed_fields}
        )
        store.save(p)
        return p


def withdraw_proposal(proposal_id: str, by: str) -> dict[str, Any]:
    """Owner-withdraw a still-pending proposal.

    Moves ``pending → withdrawn`` via the same status-guarded transition the
    approve/reject paths use (cross-replica safety). A withdrawn ``proposed_id``
    is no longer pending, so the same id may be re-proposed (mirrors the
    after-reject-can-repropose pattern). Raises ``KeyError`` if missing,
    ``ValueError`` if not pending or lost the concurrent transition.
    """
    with _lock:
        store = _get_store()
        p = store.get(proposal_id)
        if p is None:
            raise KeyError(f"Proposal {proposal_id} not found")
        if p["status"] != "pending":
            raise ValueError(f"Proposal {proposal_id} is not pending (status={p['status']})")
        p["status"] = "withdrawn"
        p["withdrawn_by"] = by
        p["withdrawn_at"] = now_iso()
        p["history"].append(
            {"action": "withdrawn", "by": by, "at": now_iso()}
        )
        if not store.transition(p, expected_status="pending"):
            raise ValueError(
                f"Proposal {proposal_id} is not pending (concurrent decision)"
            )
        return p


def reset_store() -> None:
    """Reset store state (for testing). Drops the singleton so the next call
    re-selects backend from AGENTOS_DB_URL; for the in-memory backend this
    clears all rows."""
    global _store
    with _lock:
        _store = None
