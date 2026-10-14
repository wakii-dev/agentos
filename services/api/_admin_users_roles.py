"""Namespace-aware app-role read/write for the admin-users feature.

AgentOps app roles (``auth.VALID_ROLES``) live in DIFFERENT Keycloak namespaces
depending on how the realm is modelled:

  * dedicated realm (local ``ho-agentops``) → **REALM roles**.
  * shared realm (``ain-dev`` / ``ain-prod``) → **CLIENT roles on the audience
    client** (``agentops-api``). App roles are client-scoped there so they don't
    collide with other apps sharing the realm (see
    ``infra/keycloak/provision_ain_realm.py``).

This module resolves which namespace a role lives in **by where it is DEFINED**,
so the same code reads + writes correctly on BOTH realms with no per-env branch.
It mirrors the union-read philosophy of ``auth._extract_roles`` (realm ∪
``resource_access[audience]``) — the one place request-auth already reads roles
from — so the admin-users surface stops diverging from how the app actually sees
roles (the ``ain-*`` migration class of bug: TD-0010 / login role-extraction).

Resilience: when the audience client / its roles can't be resolved (the admin
service-account lacks ``view-clients``, or a dedicated-realm deployment), we fall
back to realm-only — preserving the ``ho-agentops`` behaviour rather than failing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from .auth import VALID_ROLES
from .config import KEYCLOAK_AUDIENCE


@dataclass(frozen=True)
class AppRoleNamespaces:
    """Where the audience client's app-roles live. ``client_uuid`` is None when the
    audience client (or its roles) can't be resolved → realm-only."""
    client_uuid: str | None
    client_role_names: frozenset[str] = field(default_factory=frozenset)


def resolve_namespaces(client) -> AppRoleNamespaces:
    """Resolve the audience client's uuid + the subset of its client roles that are
    AgentOps app roles. Fail-safe to realm-only (client_uuid=None) on any error."""
    try:
        cuid = client.get_client_uuid(KEYCLOAK_AUDIENCE)
        if not cuid:
            return AppRoleNamespaces(None)
        names = {r.get("name", "") for r in client.list_client_roles(cuid)}
        return AppRoleNamespaces(cuid, frozenset(n for n in names if n in VALID_ROLES))
    except (RuntimeError, httpx.HTTPError):
        return AppRoleNamespaces(None)


def read_app_roles(client, uid: str, ns: AppRoleNamespaces) -> list[str]:
    """Union of the user's realm + audience-client role names, ∩ VALID_ROLES."""
    names = {r.get("name", "") for r in client.get_user_realm_roles(uid)}
    if ns.client_uuid:
        names |= {r.get("name", "") for r in client.get_user_client_roles(uid, ns.client_uuid)}
    return sorted(n for n in names if n in VALID_ROLES)


def _reps(role_reps: list[dict]) -> list[dict]:
    return [{"id": r["id"], "name": r["name"]} for r in role_reps]


def apply_app_roles(client, uid: str, desired: list[str], ns: AppRoleNamespaces) -> None:
    """Reconcile the user's app-roles to ``desired``, writing each role in the
    namespace where it is DEFINED (client role on the audience client if present,
    else realm). Removes a role from whichever namespace currently holds it."""
    realm_now = {r.get("name", "") for r in client.get_user_realm_roles(uid)
                 if r.get("name") in VALID_ROLES}
    client_now: set[str] = set()
    if ns.client_uuid:
        client_now = {r.get("name", "") for r in client.get_user_client_roles(uid, ns.client_uuid)
                      if r.get("name") in VALID_ROLES}
    current = realm_now | client_now
    desired_set = set(desired)
    to_add = desired_set - current
    to_remove = current - desired_set

    add_client = [n for n in to_add if n in ns.client_role_names]
    add_realm = [n for n in to_add if n not in ns.client_role_names]
    rem_client = [n for n in to_remove if n in client_now]
    rem_realm = [n for n in to_remove if n in realm_now]

    if add_realm:
        client.add_realm_roles(uid, _reps([client.get_realm_role(n) for n in add_realm]))
    if add_client and ns.client_uuid:
        client.add_client_roles(uid, ns.client_uuid,
                                _reps([client.get_client_role(ns.client_uuid, n) for n in add_client]))
    if rem_realm:
        client.remove_realm_roles(uid, _reps([client.get_realm_role(n) for n in rem_realm]))
    if rem_client and ns.client_uuid:
        client.remove_client_roles(uid, ns.client_uuid,
                                   _reps([client.get_client_role(ns.client_uuid, n) for n in rem_client]))
