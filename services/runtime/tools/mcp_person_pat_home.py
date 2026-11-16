"""A person's credential from their HOME tenant on a run of another tenant — spec
cross-tenant-staff R-5 / R-6 / R-7 / R-11, ADR-0106 decisions 6–8.

Harness component (rules.md G0): **Security** (which credential a call may read: the
person's OWN PAT / bearer, from their home tenant, ONLY under a live lead grant) +
**Governance** (no grant ⇒ a final refusal naming the fix; never another person's
credential, never a service identity) + **Observability** (every cross-tenant use leaves a
``people.cross_tenant.used`` event + the metric, ``workers.cross_tenant_staff.record_use``).

``mcp_person_pat`` asks here only AFTER its own per-tenant read found nothing (AD-1: a PAT
in the run's tenant wins). The grant is read on every call (no cache, D-5); the directory is
consulted only where a wait would otherwise be parked (AD-5, :func:`park_refusal`).
"""
from __future__ import annotations

from typing import Any

from .mcp_client_hub import McpCallError


def _xts():
    from ..workers import cross_tenant_staff

    return cross_tenant_staff


def _final(message: str, reason: str = "not_permitted") -> McpCallError:
    from .mcp_person_pat import _final as final  # one definition of "no retry/no wait"

    return final(message, reason)


def home_pat(conn, policy: Any, *, person: str, system: str,
             consent: str | None) -> tuple[dict, Any] | None:
    """``(credential_row, grant)`` of ``person``'s own live PAT in their HOME tenant when
    they hold a live grant for the run's tenant; ``None`` when there is no grant row or no
    such PAT (the caller keeps its resolvable "register a PAT" wait). A REVOKED grant is a
    final refusal with the R-4 sentence (who revoked, when)."""
    xts = _xts()
    found = xts.access(conn, person_sub=person, target_tenant=policy.tenant_id)
    if found.state == "revoked" and found.grant is not None:
        xts.count("pat", "revoked")
        raise _final(xts.revoked_message(found.grant))
    cred = _granted_pat(conn, found, person=person, server_key=policy.server_key,
                        system=system, consent=consent)
    return (cred, found.grant) if cred is not None else None


def home_ready(conn, *, tenant_id: str, person: str, server_key: str, system: str,
               consent: str | None) -> bool:
    """Whether :func:`home_pat` would serve ``person`` on a run of ``tenant_id`` — a live
    grant + their own live HOME PAT (``mcp_person_pat.actor_can_comment``, OQ-9 #2156).
    Read-only: a revoked grant (the call's final refusal) is ``False``, nothing is counted
    or audited (no call is made)."""
    found = _xts().access(conn, person_sub=person, target_tenant=tenant_id)
    return _granted_pat(conn, found, person=person, server_key=server_key, system=system,
                        consent=consent) is not None


def _granted_pat(conn, found: Any, *, person: str, server_key: str, system: str,
                 consent: str | None) -> dict | None:
    """``person``'s live PAT in the home tenant of the ACTIVE grant ``found``, else ``None``."""
    from .mcp_person_pat import person_credential

    if not found.active:
        return None
    return person_credential(conn, tenant_id=found.grant.tenant_id, person=person,
                             server_key=server_key, system=system,
                             consent_text_version=consent)


def note_use(conn, policy: Any, *, grant: Any, kind: str, usage: dict[str, Any]) -> None:
    """R-8: one audit event + metric for a call made under ``grant``."""
    _xts().record_use(conn, grant=grant, kind=kind, run_id=usage.get("run_id") or None,
                      step_id=usage.get("usage_id") or None, server_key=policy.server_key,
                      tool_name=policy.tool_name)


def bearer_tenant(token: str | None) -> str | None:
    """The tenant a bearer was issued for — the UNVERIFIED payload read with the sign-in
    rule (``auth_claims._derive_chain``). A hint only (AD-4): the gateway verifies; a wrong
    reading can only lead to a refusal. ``None`` = not a readable JWT / no single chain."""
    from services.api.auth_claims import _derive_chain

    from .mcp_person_session import bearer_claims

    claims = bearer_claims(token)
    return _derive_chain(claims) if claims else None


def guard_session(conn, policy: Any, *, person: str, bearer: str | None,
                  usage: dict[str, Any], recorded: bool = False) -> None:
    """R-6: a bearer issued for ANOTHER tenant than the run's is presented only under a live
    grant for the run's tenant — checked on every call (D-5); otherwise a final refusal
    (R-4 / R-7). ``recorded`` = this call's use is already audited (a home PAT)."""
    home = bearer_tenant(bearer)
    if not home or home == policy.tenant_id:
        return
    xts = _xts()
    found = xts.access(conn, person_sub=person, target_tenant=policy.tenant_id)
    if not found.active:
        xts.count("session", "revoked" if found.state == "revoked" else "refused")
        raise _final(xts.denied_message(found, person=person, run_tenant=policy.tenant_id,
                                        home_tenant=home))
    if not recorded:
        note_use(conn, policy, grant=found.grant, kind="session", usage=usage)


def park_refusal(store: Any, *, person: str, tenant_id: str) -> McpCallError | None:
    """R-11: a wait is parked only for a person who CAN clear it. ``person``'s home tenant
    (THE directory) differs from the run's and they hold no live grant there ⇒ the final
    R-7 / R-4 error to raise instead of parking; else ``None`` (park as before). The
    directory not answering propagates (a deployment fault, never "no grant")."""
    xts = _xts()
    identity = xts.home_identity(person)
    if identity is None:
        return None  # not a directory user: the old wait (AD-12)
    _roles, home = identity
    if not home or home == tenant_id:
        return None
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        found = xts.access(conn, person_sub=person, target_tenant=tenant_id)
    if found.active:
        return None
    xts.count("wait", "revoked" if found.state == "revoked" else "refused")
    return _final(xts.denied_message(found, person=person, run_tenant=tenant_id,
                                     home_tenant=home))


__all__ = ["bearer_tenant", "guard_session", "home_pat", "home_ready", "note_use",
           "park_refusal"]
