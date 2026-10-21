"""Check that an identity-provider alias exists on the realm (spec v3-sso-login R-8).

An admin may only save an alias the realm actually brokers; otherwise the login button
would send users to a Keycloak "not found" page. The check is a PUBLIC call — no admin
credential: the realm's broker endpoint ``{realm}/broker/<alias>/endpoint``.

Keycloak looks the provider up BEFORE it reads the callback parameters, so (verified
2026-10-21 on the local kind realm and on ``ain-dev``):

* unknown alias  → ``404 {"error": "Identity Provider [<alias>] not found."}``
* known alias    → ``400`` (dummy ``state``/``code`` rejected by the provider)

Dummy ``state``/``code`` are sent on purpose: without them the shared CI edge answered a
known alias with a ``502``, indistinguishable from an outage.

Not used: the ``KeycloakAdminClient`` (``agentos-admin`` holds ``view-users`` /
``manage-users`` only, not ``view-identity-providers``).

Outcome: ``None`` (exists) · :class:`IdpAliasNotOnRealm` (404) ·
:class:`IdpVerifyUnavailable` (5xx / transport error — fail loud, never "assume yes").
"""
from __future__ import annotations

import logging
import time

import httpx

from .config import settings
from .config_infra import get_keycloak_internal_url

logger = logging.getLogger("agentos.api.sso_idp_verify")

_TIMEOUT_S = 5.0


class IdpAliasNotOnRealm(LookupError):
    """The realm answered that no identity provider has this alias."""


class IdpVerifyUnavailable(RuntimeError):
    """The realm could not be asked (unreachable / server error)."""


def verify_alias_on_realm(alias: str) -> None:
    """Raise unless ``alias`` is an identity provider of the configured realm.
    ``alias`` must already match ``config_infra.IDP_ALIAS_PATTERN`` (URL-safe)."""
    from services.infra.metrics import EXTERNAL_CALLS, EXTERNAL_LATENCY

    realm_base = get_keycloak_internal_url(default=settings.keycloak_issuer).rstrip("/")
    url = f"{realm_base}/broker/{alias}/endpoint"
    t0 = time.perf_counter()
    try:
        resp = httpx.get(url, params={"state": "probe", "code": "probe"},
                         timeout=_TIMEOUT_S, follow_redirects=False)
    except httpx.HTTPError as exc:
        EXTERNAL_LATENCY.labels("keycloak", "idp_verify").observe(time.perf_counter() - t0)
        EXTERNAL_CALLS.labels("keycloak", "idp_verify", "error").inc()
        logger.warning("idp verify: keycloak unreachable: %s: %s", type(exc).__name__, exc)
        raise IdpVerifyUnavailable("keycloak unreachable") from exc
    EXTERNAL_LATENCY.labels("keycloak", "idp_verify").observe(time.perf_counter() - t0)
    if resp.status_code >= 500:
        EXTERNAL_CALLS.labels("keycloak", "idp_verify", "error").inc()
        logger.warning("idp verify: keycloak answered %s for alias %s", resp.status_code, alias)
        raise IdpVerifyUnavailable(f"keycloak answered {resp.status_code}")
    EXTERNAL_CALLS.labels("keycloak", "idp_verify", "ok").inc()
    if resp.status_code == 404:
        raise IdpAliasNotOnRealm(alias)
