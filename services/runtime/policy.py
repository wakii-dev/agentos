"""Runtime policy checks for Session Vault and live browser actions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str


class SessionVaultPolicy:
    """Coarse role/action gate for human access to captured portal sessions.

    Role sets are resolved from the RBAC matrix (permission keys
    ``session_vault.<action>`` in :mod:`services.api.permissions` — DB-overridable,
    with the code-default tuple as the fail-safe fallback), NOT a hardcoded dict, so
    an admin can widen/narrow without a redeploy — identical to every other RBAC gate
    (config-sot P4). This is the SECONDARY gate: :meth:`SessionVault.get` enforces the
    PRIMARY controls (tenant match + ownership — a human only ever reads their OWN
    session unless ``platform.admin``). Service (worker-runtime) callers skip this gate
    entirely; their authority is the worker↔session binding.
    """

    # Vault action → RBAC permission key. An action with no mapping is denied
    # (fail-closed) — preserves the previous "unknown action" contract.
    ACTION_PERMISSION = {
        "read": "session_vault.read",
        "fetch_invoice": "session_vault.fetch_invoice",
        "test_run": "session_vault.test_run",
        "resubmit": "session_vault.resubmit",
    }

    def can_access(
        self,
        *,
        actor: str | None,
        roles: list[str] | None,
        task_id: str | None,
        action: str,
        key: str,
    ) -> PolicyDecision:
        if not actor:
            return PolicyDecision(False, "actor is required")
        if not task_id:
            return PolicyDecision(False, "task_id is required")
        perm_key = self.ACTION_PERMISSION.get(action)
        if not perm_key:
            return PolicyDecision(False, f"unknown action: {action}")
        # Resolve allowed roles from the matrix (DB override → code default). Lazy
        # import breaks the import cycle (rbac store → services.api.permissions).
        try:
            from services.runtime.rbac_permissions_store import get_roles
            allowed_roles = set(get_roles(perm_key))
        except Exception:  # noqa: BLE001 - fail-CLOSED: a coarse gate that cannot
            # evaluate must not implicitly allow (ownership is still enforced
            # downstream, but deny here rather than skip the gate).
            return PolicyDecision(False, f"policy unavailable for {action}")
        if not set(roles or []) & allowed_roles:
            return PolicyDecision(False, f"role not allowed for {action}")
        if not key:
            return PolicyDecision(False, "session key is required")
        return PolicyDecision(True, "allowed")


def principal_roles(principal: Any | None) -> list[str]:
    if principal is None:
        return []
    if isinstance(principal, dict):
        return list(principal.get("roles") or [])
    return list(getattr(principal, "roles", []) or [])
