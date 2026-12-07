"""Auto-link an existing, unlinked Keycloak user to the FRT Identity IdP (spec
kb-chat-mobile-embed §5.3a, B 2026-11-28 OQ-3).

Runs ONLY after Keycloak refused a subject token that ``embed_sso.verify_sso_token``
already accepted. A Keycloak V1 external exchange imports a NEW user, or reuses a user
already linked to that IdP ``sub`` — but refuses a user that exists (portal password
account, created by an admin) and is not linked. This module links it, under strict
conditions, so the exchange can be retried once:

* the user is found by EXACT username = ``account_name`` lowercased (the IdP username
  mapper), never by email;
* it is enabled, has NO link to this IdP yet (a link with another ``sub`` is a real
  conflict — never overwritten), and its email equals the token's (case-insensitive;
  no email on the user ⇒ no link). Any miss ⇒ 403 ``account_conflict``, NO write.

Writes go through the ONE realm-admin client (``KeycloakAdminClient``); any admin-API
failure ⇒ 503 (``directory_errors``), no step skipped. The tenant group is ensured
BEFORE the link: an IdP group mapper may not give it (#2605), and a link without the group
would leave the user tenant-less (R-3); doing it first means a failed link leaves nothing
that a retry trips over. ``ensure_tenant_group`` does the same for a user Keycloak
exchanged without the group (a new import, or a user whose group was removed).
"""
from __future__ import annotations

import logging

from services.runtime.keycloak_client import (
    DirectoryUnavailableError,
    KeycloakConflictError,
    directory_errors,
    get_keycloak_admin_client,
)

from .embed_sso import EmbedSessionError, VerifiedSso, misconfigured

logger = logging.getLogger("agentos.api.embed_sso_link")


def _conflict(reason: str, sso: VerifiedSso) -> EmbedSessionError:
    logger.warning("embed sso auto-link refused: %s client_id=%s tenantid=%s sub=%s",
                   reason, sso.client_id, sso.tenant.tenantid, sso.sub_digest)
    return EmbedSessionError(403, "account_conflict")


def _unavailable(exc: Exception, sso: VerifiedSso) -> EmbedSessionError:
    logger.error("embed sso auto-link: keycloak admin API unavailable (%s) tenantid=%s sub=%s",
                 type(exc).__name__, sso.tenant.tenantid, sso.sub_digest)
    return EmbedSessionError(503, "embed_misconfigured")


def _already_linked_to_this_sub(admin, uid: str, sso: VerifiedSso) -> bool:
    links = admin.get_federated_identities(uid)
    return any(link.get("identityProvider") == sso.tenant.idp_alias
               and link.get("userId") == sso.sub for link in links)


def _ensure_group(admin, uid: str, sso: VerifiedSso,
                  tenant_groups: frozenset[str] = frozenset()) -> list[str]:
    """Put ``uid`` in EXACTLY the tenant group of ``sso``: add it (no-op when a member) and
    remove every OTHER configured tenant group (``tenant_groups`` = all groups of
    ``AGENTOS_EMBED_SSO_TENANTS``; no other group is touched). Same rule as the portal
    IdPs' ``chain-*`` mappers (FORCE): the latest sign-in decides the tenant — without it
    a person who signs in to the portal as one tenant and opens the embed as another
    holds two tenant groups and every API call is refused (#2614). Returns the removed
    group paths."""
    group = admin.get_group_by_path(sso.tenant.group)
    if not group or not group.get("id"):
        logger.error("embed sso: tenant group %s missing on the realm (tenantid=%s)",
                     sso.tenant.group, sso.tenant.tenantid)
        raise misconfigured()
    memberships = admin.get_user_groups(uid)
    if not any(g.get("id") == group["id"] for g in memberships):
        admin.add_user_to_group(uid, group["id"])
    removed: list[str] = []
    for g in memberships:
        path = g.get("path")
        if path in tenant_groups and path != sso.tenant.group and g.get("id"):
            admin.remove_user_from_group(uid, g["id"])
            removed.append(path)
    if removed:
        logger.info("embed sso: other tenant group(s) removed %s (now %s) tenantid=%s sub=%s",
                    removed, sso.tenant.group, sso.tenant.tenantid, sso.sub_digest)
    return removed


def ensure_tenant_group(sso: VerifiedSso, user_id: str,
                        tenant_groups: frozenset[str] = frozenset()) -> list[str]:
    """Give the Keycloak user an exchange was just issued for (``user_id`` = the token's
    ``sub``) the tenant group of the VERIFIED SSO token (#2605). The IdP's group mapper
    is not relied on — it gives nothing when the SSO userinfo lacks ``tenantid`` — so the
    tenant comes from AgentOS's own signature-checked ``tenantid``, the same source that
    picked the IdP; the other configured tenant groups are removed (``_ensure_group``,
    #2614). Admin-API failure ⇒ 503, missing group ⇒ 503 (never a tenant-less session).
    Returns the removed group paths."""
    try:
        with directory_errors():
            removed = _ensure_group(get_keycloak_admin_client(), user_id, sso, tenant_groups)
    except DirectoryUnavailableError as exc:
        raise _unavailable(exc, sso) from None
    logger.info("embed sso: tenant group ensured group=%s tenantid=%s sub=%s",
                sso.tenant.group, sso.tenant.tenantid, sso.sub_digest)
    return removed


def auto_link(sso: VerifiedSso, tenant_groups: frozenset[str] = frozenset()) -> str:
    """Link the user matching ``sso`` to ``sso.tenant.idp_alias`` and ensure its tenant
    group. Returns the linked Keycloak username.

    Raises ``EmbedSessionError``: 403 ``account_conflict`` (a condition failed, nothing
    written); 503 ``embed_misconfigured`` (no such user — Keycloak refused for another
    reason — the tenant group is missing, or the admin API failed)."""
    try:
        with directory_errors():
            admin = get_keycloak_admin_client()
            users = admin.find_users_by_username(sso.username)
            if not users:
                logger.error("embed sso: keycloak refused the exchange and no user matches "
                             "to link (tenantid=%s sub=%s) — check the IdP exchange setup",
                             sso.tenant.tenantid, sso.sub_digest)
                raise misconfigured()
            user = users[0]
            uid = str(user.get("id") or "")
            if not uid:
                raise misconfigured()
            if not user.get("enabled", False):
                raise _conflict("user disabled", sso)
            links = [link for link in admin.get_federated_identities(uid)
                     if link.get("identityProvider") == sso.tenant.idp_alias]
            if any(link.get("userId") == sso.sub for link in links):
                # Already linked to THIS sub, yet Keycloak refused: not an account conflict.
                logger.error("embed sso: keycloak refused a user already linked to this sub "
                             "(tenantid=%s sub=%s) — check the IdP exchange setup",
                             sso.tenant.tenantid, sso.sub_digest)
                raise misconfigured()
            if links:
                raise _conflict("user already linked to this identity provider", sso)
            user_email = str(user.get("email") or "").strip().casefold()
            if not user_email or user_email != sso.email.casefold():
                raise _conflict("email mismatch or missing", sso)
            _ensure_group(admin, uid, sso, tenant_groups)
            try:
                admin.link_federated_identity(uid, sso.tenant.idp_alias, sso.sub, sso.sub)
            except KeycloakConflictError:
                # A concurrent request of the same person may have linked it first.
                if not _already_linked_to_this_sub(admin, uid, sso):
                    raise _conflict("link appeared concurrently with another sub", sso) from None
    except DirectoryUnavailableError as exc:
        raise _unavailable(exc, sso) from None
    logger.info("embed sso auto-linked: idp_alias=%s client_id=%s tenantid=%s sub=%s",
                sso.tenant.idp_alias, sso.client_id, sso.tenant.tenantid, sso.sub_digest)
    return str(user.get("username") or sso.username)
