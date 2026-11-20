"""Runtime-pure dataset-read workflow detection and scheduled authorization."""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

AUTHORIZATION_GRANTS_KEY = "_authorization_grants"
RAW_DATASET_READ_PERMISSION = "datasets.raw_read"
RAW_DATASET_GRANT_ISSUER = "agentos.authorization_boundary"
RAW_DATASET_GRANT_VERSION = 1
_RAW_DATASET_GRANT_FIELDS = frozenset({
    "version", "issuer", "permission", "actor", "role", "tenant_id",
})


def strip_authorization_grants(value: Any) -> Any:
    """Remove server-owned authorization metadata from an untrusted definition."""
    if isinstance(value, dict):
        return {
            key: strip_authorization_grants(item)
            for key, item in value.items()
            if key != AUTHORIZATION_GRANTS_KEY
        }
    if isinstance(value, list):
        return [strip_authorization_grants(item) for item in value]
    if isinstance(value, tuple):
        return tuple(strip_authorization_grants(item) for item in value)
    return value


def parse_workflow_definition(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def requires_raw_dataset_read(value: Any) -> bool:
    if isinstance(value, dict):
        if value.get("activity") == "dataset_read":
            return True
        data = value.get("data")
        if isinstance(data, dict) and data.get("_activity") == "dataset_read":
            return True
        if any(value.get(k) == "dataset_source" for k in
               ("skill_type", "skill_type", "step_type", "stepType")):
            return True
        return any(requires_raw_dataset_read(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(requires_raw_dataset_read(v) for v in value)
    return False


def _current_identity(username: str) -> tuple[set[str], str] | None:
    """``(roles, tenant)`` of ``username`` now; ``None`` when the directory holds no such
    enabled user. Raises ``DirectoryUnavailableError`` when it cannot answer.

    ``roles`` = realm roles ∪ the AgentOS app roles on the audience client — the SAME
    places sign-in reads (``auth_claims._extract_roles``: ``realm_access`` +
    ``resource_access[<audience>]``), through the one app-role reader
    (``api._admin_users_roles``). Realm-only missed client roles of the shared ain-*
    realm, so a person holding ``agentos-api``/``ams.approver`` was refused (#1974).

    ``tenant`` = the LOGIN rule (``auth_claims._derive_chain`` for a human): membership of
    exactly one ``/chains/<t>`` group, read through ``_admin_users_chain.chain_of_groups``;
    zero or ≥ 2 ⇒ ``""``. The ``chain`` attribute is not a tenant source (#2070)."""
    from services.api._admin_users_chain import chain_of_groups
    from services.api._admin_users_roles import read_app_roles, resolve_namespaces
    from services.runtime.keycloak_client import (
        directory_errors, find_enabled_user, get_keycloak_admin_client)
    user = find_enabled_user(username)
    if user is None or not user.get("id"):
        return None
    with directory_errors():
        client = get_keycloak_admin_client()
        realm_roles = client.get_user_realm_roles(user["id"])
        app_roles = read_app_roles(client, user["id"], resolve_namespaces(client))
        tenant = chain_of_groups(client.get_user_groups(user["id"]))
    roles = {str(r.get("name")) for r in realm_roles if r.get("name")} | set(app_roles)
    return roles, tenant


def scheduled_actor_has_raw_dataset_access(*, grant: Any, tenant_id: str | None) -> bool:
    """Validate the server stamp, then re-resolve its actor on every firing.

    A directory that cannot answer (``DirectoryUnavailableError``: admin client not
    configured / Keycloak not reachable) is RAISED, not turned into a deny — the
    firing then fails as a deployment fault instead of "lacks authorization"."""
    from services.runtime.keycloak_client import DirectoryUnavailableError
    if not isinstance(grant, dict) or frozenset(grant) != _RAW_DATASET_GRANT_FIELDS:
        return False
    if (grant.get("version") != RAW_DATASET_GRANT_VERSION
            or grant.get("issuer") != RAW_DATASET_GRANT_ISSUER
            or grant.get("permission") != RAW_DATASET_READ_PERMISSION
            or grant.get("tenant_id") != tenant_id):
        return False
    actor = grant.get("actor")
    if not actor or not tenant_id:
        return False
    try:
        current = _current_identity(actor)
        if current is None:
            return False
        roles, current_tenant = current
        if current_tenant != tenant_id:
            return False
        from services.runtime.rbac_permissions_store import get_roles
        role = grant.get("role")
        return bool(role in roles and role in get_roles(RAW_DATASET_READ_PERMISSION))
    except DirectoryUnavailableError:
        logger.error("scheduled_actor_has_raw_dataset_access: user directory unavailable "
                     "for actor=%r tenant=%r", actor, tenant_id)
        raise
    except Exception:
        # Fail-closed (deny) on any infra error, but never silently: an unlogged deny
        # blinds ops to Keycloak / RBAC-store outages during scheduled firings.
        logger.warning(
            "scheduled_actor_has_raw_dataset_access: fail-closed deny for actor=%r "
            "tenant=%r due to resolution error",
            grant.get("actor") if isinstance(grant, dict) else None,
            tenant_id,
            exc_info=True,
        )
        return False
