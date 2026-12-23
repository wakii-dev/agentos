"""Deployment-environment vocabulary and the security decisions built on it.

Carved VERBATIM out of ``services.api.config_infra`` (2026-10-20, overnight debt
burn-down S2-5) so the TLS/browser config owner keeps the headroom
``test_config_owner_split_4p::TestSizeGate`` demands for Package 4A. Pure data and pure
functions: this module reads NO environment variable itself — when no environment is
passed, ``classify_environment`` asks ``config_infra.get_deploy_environment`` (the one
reader of ``AGENTOS_ENVIRONMENT``) at CALL time.

Re-exported from ``config_infra`` (and from there by ``config``) so every existing import
path keeps resolving to the SAME objects.
"""
from __future__ import annotations


# ── Deployment-environment vocabulary (ONE list, owned here) ──────────────────
# A 2026-07-27 audit found two independent vocabularies for the same variable: the dev-auth
# fail-safe blocked ("production", "staging") while the browser TLS policy treated
# ("production", "prod") as production. Measured consequence: AGENTOS_ENVIRONMENT=prod
# refused the TLS bypass (right) and left DEV_AUTH enabled (wrong). Nothing was exposed in
# production because all nine Helm values files say "production" — but a typo or a new
# environment name was one edit away from re-opening it. TD-0126 / TD-0110.
#
# Consumers must classify through the helpers below, never with their own tuple.
PRODUCTION_ENVIRONMENTS: tuple[str, ...] = ("production", "prod")
STAGING_ENVIRONMENTS: tuple[str, ...] = ("staging", "stage", "uat", "preprod", "pre-prod")
CI_ENVIRONMENTS: tuple[str, ...] = ("ci",)
#: Environments where the browser TLS-cert bypass (``AGENTOS_BROWSER_IGNORE_HTTPS_ERRORS``)
#: may be honoured — an EXACT allowlist, NON-PROD only. ``ci`` (throwaway) + ``uat`` (added
#: 2026-08-17, KhoiPD: the platform is internal / VPN-only → low MITM risk, and this avoids
#: the ~6-month CA-rotation operational risk of trusting the proxy CA). ``production`` is
#: DELIBERATELY absent — a prod bypass stays refused in code and is a separate decision.
TLS_BYPASS_ENVIRONMENTS: tuple[str, ...] = CI_ENVIRONMENTS + ("uat",)
#: The ONLY names that may enable developer authentication. This is an ALLOWLIST on purpose:
#: the previous blocklist enabled dev auth for every name it did not recognise, so a typo
#: ("producton"), a new tier ("staging-2") or the CI environment silently qualified.
DEVELOPMENT_ENVIRONMENTS: tuple[str, ...] = ("development", "dev", "local", "test")


def classify_environment(environment: str | None = None) -> str:
    """Classify the deployment environment as one of the known tiers, or ``unknown``.

    ``unknown`` is a first-class answer, not an error: every security decision below treats
    it as "not trusted" rather than guessing a tier.
    """
    if environment is None:
        # Lazy: ``config_infra`` re-exports this module, and the ONE env read for the
        # variable (``get_deploy_environment``) stays in the config home (no cycle).
        from services.api.config.infra import get_deploy_environment

        environment = get_deploy_environment()
    value = environment.strip().lower()
    if value in PRODUCTION_ENVIRONMENTS:
        return "production"
    if value in STAGING_ENVIRONMENTS:
        return "staging"
    if value in CI_ENVIRONMENTS:
        return "ci"
    if value in DEVELOPMENT_ENVIRONMENTS:
        return "development"
    return "unknown"


def is_production_environment(environment: str | None = None) -> bool:
    return classify_environment(environment) == "production"


def is_ci_environment(environment: str | None = None) -> bool:
    return classify_environment(environment) == "ci"


def dev_auth_allowed(environment: str | None = None) -> bool:
    """True only where developer authentication may be enabled at all.

    Allowlist semantics: development tiers only. Production, staging, CI (the CI cluster is
    production-like and holds real secrets) and any unrecognised name all refuse, so a
    forgotten or mistyped ``AGENTOS_ENVIRONMENT`` fails SAFE instead of open.

    Note: an UNSET variable reads as ``development`` because that is
    ``get_deploy_environment``'s documented default, so local development keeps working
    exactly as before. Deployed environments all set the variable explicitly.
    """
    return classify_environment(environment) == "development"


def resolve_dev_auth(requested: bool, environment: str | None = None) -> bool:
    """The dev-auth decision as a pure function: may ``requested`` stand in this environment?

    Extracted so the rule can be tested WITHOUT re-importing ``config.py`` (2026-07-27: the
    first version of that test deleted ``services.api.config*`` from ``sys.modules`` and
    re-imported it, which handed later tests in the same process a different module object —
    three unrelated suites failed because singletons and patched attributes pointed at the
    stale instance). A decision worth guarding is worth naming.

    Only ever turns dev auth OFF; it can never enable it.
    """
    return bool(requested) and dev_auth_allowed(environment)


#: FastAPI's schema + viewer routes. Swagger UI / ReDoc / ``openapi.json`` are a full map of
#: every route (``/internal/*`` included), so production serves none of them (#2327 H-4).
API_DOCS_OFF: dict[str, None] = {"docs_url": None, "redoc_url": None, "openapi_url": None}


def api_docs_kwargs(environment: str | None = None) -> dict[str, None]:
    """``FastAPI(...)`` keyword arguments for the docs routes in this environment.

    Production ⇒ :data:`API_DOCS_OFF` (the routes do not exist: 404); every other tier ⇒ ``{}``
    (FastAPI's defaults). The public route also refuses the paths on the edge
    (``infra/helm/agentos-public-route``), so a misclassified environment still does not
    publish the schema through the public host.
    """
    return dict(API_DOCS_OFF) if is_production_environment(environment) else {}
