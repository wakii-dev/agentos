"""Who holds a KB level in a department, when there is NO token to read (ADR-0097).

Notification recipients ("Cấp 2 của phòng ban X", ``kb_notify``) are resolved at delivery
time by the worker / daily job, without a request. AgentOS keeps no membership table, so
the answer comes from the identity directory — the Keycloak Admin REST API through the ONE
admin client (``keycloak_client.get_keycloak_admin_client``: token cache, bounded retry
with jitter, ``agentos_external_calls_total`` / latency metrics) — applying the SAME claim
contract the request path applies (:mod:`kb_claims`):

* members of group ``/kb/<department>/<author|lead>``;
* plus, for a user with NO ``kb/*`` group, the holders of the level role (``kb.lead`` /
  legacy ``hr.lead``; realm role or client role of the API audience) whose ``departments``
  user attribute (the attribute the SSO ``departments`` claim is mapped from) lists the
  department;
* only ENABLED users that sit in the tenant's ``/chains/<tenant>`` group (one realm serves
  every tenant — a lead of another chain must never receive this tenant's documents).

Limits (documented in ``docs/integrations/kb-authorization-claims.md``): roles granted
through a composite role or a role-mapped group are not listed by Keycloak's
``/roles/{r}/users``; such holders still act (their token carries the role) but are not
notified — grant the level by group for notifications.

Fail-loud: any directory fault raises ``keycloak_client.DirectoryUnavailableError``; the
caller records it (``kb_notify``: the outbox row ends ``failed`` with reason
``directory_unavailable``) — it is never read as "nobody holds the level".
"""
from __future__ import annotations

import logging
from typing import Any

from .kb_claims import KbClaims, group_path, resolve

logger = logging.getLogger(__name__)

#: The Keycloak user attribute the ``departments`` claim is mapped from (realm template
#: mapper ``departments``: ``user.attribute = departments``).
DEPARTMENTS_ATTRIBUTE = "departments"
_CHAINS_PREFIX = "/chains/"


def _roles_for(level: str) -> tuple[str, ...]:
    from services.runtime.migrations.kb_doc_faq_lifecycle_data import LEGACY_ROLE_EQUIVALENTS

    return (level, *sorted(r for r, lv in LEGACY_ROLE_EQUIVALENTS.items() if lv == level))


def _attr_values(user: dict[str, Any], name: str) -> list[str]:
    raw = (user.get("attributes") or {}).get(name) or []
    values = raw if isinstance(raw, list) else [raw]
    out: list[str] = []
    for value in values:   # a single value may itself be "a,b" (string-typed mapper)
        out += [p.strip() for p in str(value).replace(";", ",").split(",") if p.strip()]
    return out


def level_holders(tenant_id: str, department: str, level: str, *,
                  client: Any = None) -> list[str]:
    """Usernames holding ``level`` (``kb.author`` / ``kb.lead``) in ``department`` for
    ``tenant_id``, sorted case-blind. Raises ``DirectoryUnavailableError``."""
    from services.runtime.keycloak_client import directory_errors, get_keycloak_admin_client

    with directory_errors():
        kc = client or get_keycloak_admin_client()
        candidates: dict[str, tuple[dict[str, Any], set[str]]] = {}
        group = kc.get_group_by_path(group_path(department, level))
        if group is not None:
            for user in kc.list_members(f"/groups/{group['id']}/members",
                                        "admin_group_members"):
                candidates.setdefault(user["id"], (user, set()))
        role_paths = [f"/roles/{role}/users" for role in _roles_for(level)]
        from services.api.config import KEYCLOAK_AUDIENCE

        audience = kc.get_client_uuid(KEYCLOAK_AUDIENCE)
        if audience:
            role_paths += [f"/clients/{audience}/roles/{role}/users"
                           for role in _roles_for(level)]
        for path in role_paths:
            role = path.rsplit("/", 2)[-2]
            for user in kc.list_members(path, "admin_role_users"):
                candidates.setdefault(user["id"], (user, set()))[1].add(role)
        names: dict[str, str] = {}
        for uid, (brief, roles) in candidates.items():
            user = kc.get_user(uid)
            if not user.get("enabled", False):
                continue
            paths = [str(g.get("path") or "") for g in kc.get_user_groups(uid)]
            if f"{_CHAINS_PREFIX}{tenant_id}" not in paths:
                continue
            claims = KbClaims(roles, groups=paths,
                              departments=_attr_values(user, DEPARTMENTS_ATTRIBUTE))
            if level in resolve(claims).levels_for(department):
                name = str(user.get("username") or brief.get("username") or "").strip()
                if name:
                    names.setdefault(name.lower(), name)
    logger.info("kb directory: %d holder(s) of %s in %s (tenant %s)", len(names), level,
                department, tenant_id)
    return sorted(names.values(), key=str.lower)


__all__ = ["DEPARTMENTS_ATTRIBUTE", "level_holders"]
