"""Standing approvals ("Tự duyệt các lần sau") for form submits on a machine (spec
mcp-enablement R-13; B 2026-10-21 TD-0676). Split out of ``write_approvals_store``
for the size budget (rules §6.2); the store re-exports every public name here.

Harness mapping (rules §0): **Governance** — a standing approval is a person's
consent given once and honoured later, so it must stop being honoured the moment
the consent no longer holds:

* the workflow / its recording / the recording's read-write classification changed
  (``workflow_fingerprint`` mismatch → ``invalidated``, ``workflow_changed``);
* its creator no longer passes ``devices.link`` with the roles stored when it was
  given (``created_by_roles``; NULL ⇒ not permitted) → ``invalidated``,
  ``permission_lost``. The check itself is the API's ONE evaluator
  (``authz_evaluator.authorize``), injected by the caller as ``creator_permitted`` —
  the runtime does not import the API layer;
* the owner revoked it (``revoked``) or a newer one replaced it (``replaced``).

A standing approval is NOT bound to filled values: every run still stores its own
summary (``edge_write_confirmations``).
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from . import jobs as jobs_module
from .ids import mint_standing_id
from .write_approvals import _STANDING_COLUMNS, _standing_rows

logger = logging.getLogger("agentos.runtime.devices.write_approvals")

#: The tenant flag (``admin_flags.FEATURE_FLAGS``) an admin turns off to stop every
#: standing approval of the tenant from being honoured (or created).
FLAG_STANDING = "devices.standing_approval_enabled"

#: ``end_reason`` of a standing approval the fingerprint no longer matches / that a
#: newer one replaced / whose creator lost ``devices.link`` (TD-0676).
END_WORKFLOW_CHANGED = "workflow_changed"
END_REPLACED = "replaced"
END_PERMISSION_LOST = "permission_lost"

SYSTEM_ACTOR = "system:write_approvals"
MIN_REVOKE_REASON = 5

#: ``creator_permitted(standing_row) -> bool`` — does the creator still hold
#: ``devices.link``? Supplied by the API (``_devices_internal``).
CreatorCheck = Callable[[dict], bool]


class WriteApprovalError(jobs_module.DeviceJobError):
    """A refused confirmation operation. ``reason`` ∈ {invalid, forbidden,
    not_found, conflict} — the categories ``_devices_shapes.STATUS_BY_REASON`` maps."""


def standing_enabled(store: Any, tenant_id: str) -> bool:
    """The tenant's ``devices.standing_approval_enabled``: the per-tenant override
    when set, else the flag's default (ON) — the same resolution
    ``routes_admin_flags._resolve_flag`` reports."""
    from ..admin_flags import get_flag, parse_bool
    from ..tenant_config_store import get_value

    raw = get_value(store, tenant_id, FLAG_STANDING)
    if raw is not None:
        return parse_bool(raw)
    flag = get_flag(FLAG_STANDING)
    if flag is None:  # pragma: no cover - registry and this module ship together
        raise RuntimeError(f"tenant flag {FLAG_STANDING!r} is not registered")
    return bool(flag.default_resolver())


def audit(store: Any, connection: Any, *, actor: str, event_type: str, tenant_id: str,
          run_id: str | None, payload: dict) -> None:
    """One audit row in the caller's transaction (same row shape as
    ``api._devices_shapes.audit``; the runtime cannot import the API layer)."""
    store._exec(  # noqa: SLF001 — runtime store boundary
        connection,
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
        "tenant_id) VALUES (?,?,?,?,?,?)",
        (run_id, actor, event_type, store._json(payload), store._now(), tenant_id))


def active_standing(store: Any, connection: Any, *, tenant_id: str, workflow_id: str,
                    step_id: str, user_sub: str, device_id: str) -> dict | None:
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_STANDING_COLUMNS}, s.created_by_roles FROM edge_standing_approvals s "
        "WHERE s.tenant_id = ? AND s.workflow_id = ? AND s.step_id = ? AND s.user_sub = ? "
        "AND s.device_id = ? AND s.status = 'active' FOR UPDATE",
        (tenant_id, workflow_id, step_id, user_sub, device_id))
    return dict(record) if record is not None else None


def end_standing(store: Any, connection: Any, standing: dict, *, status: str,
                 ended_by: str, end_reason: str, event_type: str) -> None:
    store._exec(  # noqa: SLF001
        connection,
        "UPDATE edge_standing_approvals SET status = ?, ended_by = ?, ended_at = NOW(), "
        "end_reason = ? WHERE standing_id = ? AND status = 'active'",
        (status, ended_by, end_reason, standing["standing_id"]))
    audit(store, connection, actor=ended_by if ":" in ended_by else f"user:{ended_by}",
          event_type=event_type, tenant_id=standing["tenant_id"], run_id=None,
          payload={"standing_id": standing["standing_id"],
                   "workflow_id": standing["workflow_id"], "step_id": standing["step_id"],
                   "device_id": standing["device_id"], "user_sub": standing["user_sub"],
                   "end_reason": end_reason})


def _creator_still_permitted(standing: dict, creator_permitted: CreatorCheck) -> bool:
    """Fail-closed: NULL stored roles, a False verdict or ANY error ⇒ not permitted."""
    if standing.get("created_by_roles") is None:
        return False
    try:
        return creator_permitted(standing) is True
    except Exception:  # noqa: BLE001 — fail-closed: an unanswerable check asks a person
        logger.warning("standing approval %s: creator permission check failed",
                       standing.get("standing_id"), exc_info=True)
        return False


def usable_standing(store: Any, connection: Any, standing: dict | None, *,
                    fingerprint: str, creator_permitted: CreatorCheck) -> dict | None:
    """The active standing approval if it may still answer, else ``None`` — ending
    it (``invalidated``, audited) when the workflow changed or its creator lost
    ``devices.link``. The tenant flag is checked by the caller (an off flag keeps
    the row, just does not use it)."""
    if standing is None:
        return None
    reason = None
    if standing["workflow_fingerprint"] != fingerprint:
        reason = END_WORKFLOW_CHANGED
    elif not _creator_still_permitted(standing, creator_permitted):
        reason = END_PERMISSION_LOST
    if reason is None:
        return standing
    end_standing(store, connection, standing, status="invalidated", ended_by=SYSTEM_ACTOR,
                 end_reason=reason, event_type="edge.write.standing_invalidated")
    return None


def create_standing(store: Any, connection: Any, *, row: dict, principal_sub: str,
                    principal_roles: list[str] | None) -> str:
    """A new active standing approval from confirmation ``row``, replacing any active
    one for the same key. Stores the creator's roles (TD-0676)."""
    previous = active_standing(
        store, connection, tenant_id=row["tenant_id"], workflow_id=str(row["workflow_id"]),
        step_id=row["step_id"], user_sub=row["user_sub"], device_id=row["device_id"])
    if previous is not None:
        end_standing(store, connection, previous, status="invalidated",
                     ended_by=principal_sub, end_reason=END_REPLACED,
                     event_type="edge.write.standing_invalidated")
    standing_id = mint_standing_id()
    roles = None if principal_roles is None else [str(r) for r in principal_roles]
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO edge_standing_approvals (standing_id, tenant_id, workflow_id, step_id, "
        "user_sub, device_id, workflow_fingerprint, status, created_from, created_by, "
        "created_by_roles) VALUES (?,?,?,?,?,?,?, 'active', ?, ?, ?)",
        (standing_id, row["tenant_id"], row["workflow_id"], row["step_id"], row["user_sub"],
         row["device_id"], row["workflow_fingerprint"], row["confirmation_id"], principal_sub,
         None if roles is None else store._json(roles)))
    audit(store, connection, actor=f"user:{principal_sub}",
          event_type="edge.write.standing_created", tenant_id=row["tenant_id"],
          run_id=row["run_id"],
          payload={"standing_id": standing_id, "confirmation_id": row["confirmation_id"],
                   "workflow_id": row["workflow_id"], "step_id": row["step_id"],
                   "device_id": row["device_id"]})
    return standing_id


def revoke_standing(store: Any, connection: Any, *, tenant_id: str, standing_id: str,
                    actor_sub: str, owner_sub: str | None, reason: str) -> dict:
    """Soft-revoke. ``owner_sub`` set ⇒ only that person's own row (someone else's
    is a 404, as for machines); None ⇒ any row in the tenant (devices.manage)."""
    text = (reason or "").strip()
    if len(text) < MIN_REVOKE_REASON:
        raise WriteApprovalError(f"Lý do thu hồi cần ít nhất {MIN_REVOKE_REASON} ký tự.")
    record = store._fetchone(  # noqa: SLF001
        connection,
        f"SELECT {_STANDING_COLUMNS} FROM edge_standing_approvals s "
        "WHERE s.standing_id = ? AND s.tenant_id = ? FOR UPDATE", (standing_id, tenant_id))
    row = dict(record) if record is not None else None
    if row is None or (owner_sub is not None and row["user_sub"] != owner_sub):
        raise WriteApprovalError("Không tìm thấy duyệt thường trực.", reason="not_found")
    if row["status"] != "active":
        raise WriteApprovalError("Duyệt thường trực này không còn hiệu lực.",
                                 reason="conflict")
    end_standing(store, connection, row, status="revoked", ended_by=actor_sub,
                 end_reason=text[:500], event_type="edge.write.standing_revoked")
    return _standing_rows(store, connection, ["s.standing_id = ?"], [standing_id])[0]


__all__ = [
    "END_PERMISSION_LOST",
    "END_REPLACED",
    "END_WORKFLOW_CHANGED",
    "FLAG_STANDING",
    "MIN_REVOKE_REASON",
    "CreatorCheck",
    "WriteApprovalError",
    "active_standing",
    "audit",
    "create_standing",
    "end_standing",
    "revoke_standing",
    "standing_enabled",
    "usable_standing",
]
