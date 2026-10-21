"""Tenant-group writer for the admin-users feature (spec v3-sso-login R-1, TD-0628).

A HUMAN token's tenant comes ONLY from membership of exactly one ``/chains/<tenant>``
group (``auth_claims._derive_chain``). So every write that sets a user's tenant must put
the user in exactly that group and take them out of every ``/chains/*`` group that
confers ANOTHER tenant. Same-tenant sub-groups (``/chains/<tenant>/…``) resolve to the
same tenant on the token side, so they are left alone; non-chain groups (other apps on a
shared realm) are never touched.

The ``chain`` user attribute is still written by the caller for compatibility, but it is
not a tenant source. The target group must already exist (realm provisioning owns it,
``infra/keycloak/``): a missing group raises ``ChainGroupMissingError`` BEFORE any write —
we never auto-create a tenant boundary from an admin form.

ONE code path for both the create route and the backfill
(``scripts/backfill_chain_groups.py``).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

CHAIN_GROUP_PREFIX = "/chains/"


class ChainGroupMissingError(RuntimeError):
    """The realm has no ``/chains/<tenant>`` group for the requested tenant."""

    def __init__(self, chain: str) -> None:
        super().__init__(f"realm has no group {CHAIN_GROUP_PREFIX}{chain}")
        self.chain = chain


def tenant_of_path(path: str) -> str:
    """Tenant a group path confers — same rule as ``auth_claims._chain_groups``
    (first segment after ``/chains/``); ``""`` when the path is not a chain group."""
    if not isinstance(path, str) or not path.startswith(CHAIN_GROUP_PREFIX):
        return ""
    return path[len(CHAIN_GROUP_PREFIX):].strip("/").split("/")[0]


def chain_of_groups(groups: list[dict]) -> str:
    """The user's tenant from direct groups: exactly one tenant → it; else ``""``."""
    tenants = {t for t in (tenant_of_path(g.get("path") or "") for g in groups) if t}
    return next(iter(tenants)) if len(tenants) == 1 else ""


def resolve_chain_group(client, chain: str) -> dict:
    """The ``/chains/<chain>`` GroupRep. Fail loud when the realm lacks it."""
    group = client.get_group_by_path(f"{CHAIN_GROUP_PREFIX}{chain}")
    if not group or not group.get("id"):
        raise ChainGroupMissingError(chain)
    return group


def sync_chain_group(client, uid: str, chain: str, target: dict | None = None) -> bool:
    """Make ``/chains/<chain>`` the user's only tenant group. Resolves the target first
    (no write when it is missing). Returns True when a membership changed."""
    target = target or resolve_chain_group(client, chain)
    changed = False
    current = client.get_user_groups(uid)
    for group in current:
        other = tenant_of_path(group.get("path") or "")
        if other and other != chain:
            client.remove_user_from_group(uid, group["id"])
            changed = True
    if not any(g.get("id") == target["id"] for g in current):
        client.add_user_to_group(uid, target["id"])
        changed = True
    return changed


def _attr_chain(user: dict) -> list[str]:
    vals = (user.get("attributes") or {}).get("chain") or []
    if isinstance(vals, str):
        vals = [vals]
    return [str(v).strip() for v in vals if str(v).strip()]


@dataclass
class BackfillReport:
    fixed: list[str]
    ok: list[str]
    skipped: list[str]   # no / ambiguous chain attribute → nothing to derive from
    failed: list[str]    # missing target group or Keycloak error


def backfill_chain_groups(client, *, apply: bool, log: Callable[[str], None],
                          page: int = 200) -> BackfillReport:
    """Every user whose single ``chain`` attribute is not their (only) chain-group tenant
    is reconciled through ``sync_chain_group``. Idempotent; ``apply=False`` only reports."""
    rep = BackfillReport([], [], [], [])
    targets: dict[str, dict | None] = {}
    first = 0
    while True:
        users = client.list_users(first=first, max=page)
        for user in users:
            name, uid = user.get("username", ""), user.get("id", "")
            chains = _attr_chain(user)
            if len(chains) != 1:
                rep.skipped.append(name)
                continue
            chain = chains[0]
            groups = client.get_user_groups(uid)
            paths = [g.get("path") or "" for g in groups]
            if chain_of_groups(groups) == chain and all(
                    tenant_of_path(p) in ("", chain) for p in paths):
                rep.ok.append(name)
                continue
            if chain not in targets:
                try:
                    targets[chain] = resolve_chain_group(client, chain)
                except ChainGroupMissingError:
                    targets[chain] = None
            if targets[chain] is None:
                log(f"  FAIL  {name}: realm has no group {CHAIN_GROUP_PREFIX}{chain}")
                rep.failed.append(name)
                continue
            if apply:
                sync_chain_group(client, uid, chain, targets[chain])
            log(f"  {'fix ' if apply else 'dry '}  {name}: {sorted(p for p in paths if tenant_of_path(p))}"
                f" → {CHAIN_GROUP_PREFIX}{chain}")
            rep.fixed.append(name)
        if len(users) < page:
            return rep
        first += page
