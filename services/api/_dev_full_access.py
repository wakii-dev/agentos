"""TEMPORARY dev-only full cross-tenant access for the recording surface.

⚠️ REMOVE BEFORE PRODUCTION. This module is intentionally self-contained so cleanup
is trivial:
  1. Delete this file.
  2. `git grep dev_full_access` and revert each call site back to ``_vault_tenant(p)``
     (the per-recording sites just swap ``effective_recording_tenant(store, p, rid)``
     → ``_vault_tenant(p)``; the list sites drop the ``is_dev_full_access`` branch).
  3. Drop the ``dev_full_access_enabled`` Settings field + the ``dev.full_access``
     Keycloak role.

WHY IT EXISTS: during development/UAT, a support account (``admin.platform``) needs to
open / re-run any tenant's worker recordings to help users debug. The recording
endpoints scope strictly by ``tenant_of(p)`` (no admin cross-tenant bypass, unlike
teams/workflows/runs). Rather than entangle that bypass into ~15 query sites
permanently, we gate it on a DEDICATED, removable role.

SAFE BY DEFAULT FOR PROD (defence in depth — all three must hold to be active):
  * ``settings.dev_full_access_enabled`` defaults to False (env ``AGENTOS_DEV_FULL_ACCESS_ENABLED=1``
    turns it on — set ONLY on dev/UAT clusters), AND
  * the caller must carry the dedicated ``dev.full_access`` role (granted ONLY in the
    dev/UAT Keycloak realm), AND
  * it widens ONLY the recording surface (not teams/workflows/runs/vault listing).

So production stays locked even if this module is accidentally shipped: the flag is
off and the role is unassigned.
"""
from __future__ import annotations

from typing import Any

#: The dedicated, throwaway role. Grant it ONLY in dev/UAT Keycloak; never in prod.
DEV_FULL_ACCESS_ROLE = "dev.full_access"


def is_dev_full_access(p: Any) -> bool:
    """True only when the kill-switch is ON *and* the caller holds the dev role.

    Fail-closed: a missing flag, a missing roles attribute, or any import hiccup
    yields False (strict tenant isolation preserved)."""
    try:
        from .config import settings
        if not bool(getattr(settings, "dev_full_access_enabled", False)):
            return False
        roles = getattr(p, "roles", None) or []
        return DEV_FULL_ACCESS_ROLE in roles
    except Exception:
        return False


def effective_recording_tenant(store: Any, p: Any, recording_id: str) -> "str | None":
    """Tenant to scope a per-recording query by.

    * Normal callers → their own chain (``_vault_tenant`` strict isolation).
    * A dev-full-access caller → the recording's OWN ``tenant_id`` (looked up), so the
      existing ``WHERE ... AND tenant_id=%s`` queries AND the vault/session decrypt all
      run against the recording's real owning tenant (cross-tenant view + re-run work
      correctly, never with the wrong tenant's vault). Returns None if the recording
      does not exist → the caller turns that into its usual 404.
    """
    from .routes_recording import _vault_tenant
    if not is_dev_full_access(p):
        return _vault_tenant(p)
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT tenant_id FROM skill_recordings WHERE id=%s", (recording_id,))
    return row["tenant_id"] if row else None
