"""Domain-pack integration endpoints — tax-domain URLs + per-tenant overrides.

Carved VERBATIM out of ``config_infra`` by MR !394 Package 4P so the TLS/browser
config owner fits the mandatory 500-LOC gate before Package 4A adds the shared TLS
context policy. Nothing about behaviour changed: every accessor still reads
``os.environ`` at CALL time, the tenant_config read stays lazy-imported and
fail-safe, and every default is the same literal as before.

This module is part of the CONFIG HOME (it is on the ``os.environ`` allowlist in
``scripts/lint-guardrails.sh``, ``services/tests/test_sot_guard.py`` and
``services/tests/test_config_sot_p5_clean.py``). ``config_infra`` re-exports every
public name below, so both the pre-split import path
(``from services.api.config.infra import get_bi_url_for_tenant``) and the
``services.api.config`` surface keep working unchanged.
"""
from __future__ import annotations

import os

# ── Tax-domain endpoints (per-chain BI / CQT portal URLs; B7 audit) ──────────
# Domain-pack infra URLs. Centralized so the tax_reconciliation pack reads them
# through the config home instead of scattered module-level ``os.environ``.
# Defaults are the exact prior literals.


def get_bi_base_url(default: str = "https://bi.fptshop.com.vn") -> str:
    """BI portal base URL (``AGENTOS_BI_BASE_URL``)."""
    return os.environ.get("AGENTOS_BI_BASE_URL", default)


def get_bi_report_path(default: str = "/MIS/FAF/FAF001.aspx") -> str:
    """BI FAF report path (``AGENTOS_BI_REPORT_PATH``)."""
    return os.environ.get("AGENTOS_BI_REPORT_PATH", default)


def get_bi_export_timeout_ms(default: int = 3600000) -> int:
    """BI export wait ceiling in ms (``AGENTOS_BI_EXPORT_TIMEOUT_MS``)."""
    return int(os.environ.get("AGENTOS_BI_EXPORT_TIMEOUT_MS", str(default)))


def get_fptshop_bi_url(
    default: str = "https://bi.fptshop.com.vn/MIS/FAF/FAF001.aspx",
) -> str:
    """FPTShop BI report URL (``AGENTOS_FPTSHOP_BI_URL``)."""
    return os.environ.get("AGENTOS_FPTSHOP_BI_URL", default)


def get_longchau_bi_url(
    default: str = "https://bi.longchau.com.vn/MIS/FAF/FAF001.aspx",
) -> str:
    """Long Châu BI report URL (``AGENTOS_LONGCHAU_BI_URL``)."""
    return os.environ.get("AGENTOS_LONGCHAU_BI_URL", default)


def get_cqt_base_url(default: str = "https://hoadondientu.gdt.gov.vn") -> str:
    """Tax authority (CQT) portal base URL (``AGENTOS_CQT_BASE_URL``). NOTE: the
    chain configs historically defaulted with a trailing slash — they pass their
    own ``default`` so this accessor preserves each caller's exact prior literal."""
    return os.environ.get("AGENTOS_CQT_BASE_URL", default)


def get_einvoice_portal_origin(default: str = "https://einvoice-app.frt.vn") -> str:
    """E-invoice portal origin (``AGENTOS_EINVOICE_PORTAL_ORIGIN``)."""
    return os.environ.get("AGENTOS_EINVOICE_PORTAL_ORIGIN", default)


# ── Per-tenant integration URLs (sot-closeout A1, §3 Part A) ─────────────────
# Tenant_config-overridable wrappers over the env accessors above: a tenant may
# point a chain client at its own endpoint via ``integration.<name>_url`` (admin-
# tunable, no redeploy), defaulting to the env/code value. The tenant_config read
# is lazy-imported (keeps this module DB-free at import) and fail-safe — any error
# falls back to the env default, so a chain client always resolves a URL.


def _integration_url(name: str, env_default: str, tenant_id: str | None) -> str:
    if not tenant_id:
        return env_default
    try:
        from services.api.config.tunables import integration_url
        return integration_url(name, env_default, tenant_id)
    except Exception:  # noqa: BLE001 - fail-safe: config read error → env default
        return env_default


def get_bi_url_for_tenant(tenant_id: str | None = None, default: str | None = None) -> str:
    """BI base URL, tenant_config-overridable (``integration.bi_url``)."""
    return _integration_url("bi", default if default is not None else get_bi_base_url(), tenant_id)


def get_fptshop_bi_url_for_tenant(tenant_id: str | None = None) -> str:
    """FPTShop BI report URL, tenant_config-overridable (``integration.fptshop_bi_url``)."""
    return _integration_url("fptshop_bi", get_fptshop_bi_url(), tenant_id)


def get_longchau_bi_url_for_tenant(tenant_id: str | None = None) -> str:
    """Long Châu BI report URL, tenant_config-overridable (``integration.longchau_bi_url``)."""
    return _integration_url("longchau_bi", get_longchau_bi_url(), tenant_id)


def get_cqt_base_url_for_tenant(
    tenant_id: str | None = None,
    default: str = "https://hoadondientu.gdt.gov.vn/",
) -> str:
    """CQT (tax authority) portal base URL, tenant_config-overridable
    (``integration.cqt_url``). The ``default`` mirrors each chain's prior literal."""
    return _integration_url("cqt", get_cqt_base_url(default=default), tenant_id)


def get_einvoice_portal_origin_for_tenant(tenant_id: str | None = None) -> str:
    """E-invoice portal origin, tenant_config-overridable (``integration.einvoice_portal_url``)."""
    return _integration_url("einvoice_portal", get_einvoice_portal_origin(), tenant_id)


# ── MCP gateway (spec mcp-enablement R-3 / R-11, ADR-0061) ───────────────────
# AgentOS knows ONE MCP endpoint: the agentgateway federated backend. No default
# URL on purpose — an unset gateway is a configuration error the hub reports
# (fail-loud), never a silent fall back to a per-server ``base_url``.

#: Wire paths the hub may use. ``legacy_http`` = the pre-gateway ``POST
#: {base_url}/tools/{tool}``; it exists ONLY for the migration window (R-3:
#: "bỏ POST /tools/{tool} sau khi chuyển xong") and is removed with it.
MCP_TRANSPORTS: tuple[str, ...] = ("gateway", "legacy_http")


def get_mcp_gateway_url() -> str:
    """The MCP gateway endpoint (``AGENTOS_MCP_GATEWAY_URL``), e.g.
    ``http://agentos-mcp-gateway.agentos.svc.cluster.local/mcp``. Empty = not set."""
    return os.environ.get("AGENTOS_MCP_GATEWAY_URL", "").strip()


def get_mcp_external_gateway_url() -> str:
    """The EXTERNAL MCP gateway endpoint (``AGENTOS_MCP_EXTERNAL_GATEWAY_URL``, spec
    mcp-external-gateway R-1/R-8), e.g. ``http://agentos-mcp-external-gateway.agentos-
    external.svc.cluster.local/mcp``. Empty = not set: a ``zone=external`` call then
    fails loud — never a fall back to the internal gateway."""
    return os.environ.get("AGENTOS_MCP_EXTERNAL_GATEWAY_URL", "").strip()


def get_mcp_aegis_base_url() -> str | None:
    """Base of the FRT AI gateway (aegis) for ``transport='aegis'`` servers
    (``AGENTOS_MCP_AEGIS_BASE_URL``, spec mcp-aegis-inside R-6), e.g.
    ``https://ci-aegis.frt.local``. The seed writes ``<base>/mcp/<server_key>``. Unset =
    the pack's own value (the kind mock). Trailing ``/`` stripped."""
    value = os.environ.get("AGENTOS_MCP_AEGIS_BASE_URL", "").strip().rstrip("/")
    return value or None


def get_ticket_browse_url() -> str:
    """Ticket page template with ``{key}`` (``AGENTOS_TICKET_BROWSE_URL``), for the link on
    an approval card. Unset = the card shows the key without a link."""
    return os.environ.get("AGENTOS_TICKET_BROWSE_URL", "").strip()


def get_mcp_http_internal_suffixes() -> tuple[str, ...]:
    """Extra host suffixes an MCP ``base_url`` may reach over plain ``http``
    (``AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES``, comma-separated, ADR-0097), e.g.
    ``.frt.local`` on CI where aegis is served over http. Empty (default) = only
    ``*.svc.cluster.local``. Each entry must start with ``.`` and name at least two
    labels (``.frt.local``, not ``.local``) — a malformed entry raises (fail loud)."""
    raw = os.environ.get("AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES", "")
    out: list[str] = []
    for item in raw.split(","):
        suffix = item.strip().lower().rstrip(".")
        if not suffix:
            continue
        labels = suffix.lstrip(".").split(".")
        if not suffix.startswith(".") or len(labels) < 2 or not all(labels):
            raise ValueError(
                f"AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES entry {item.strip()!r} must look like "
                "'.frt.local' (leading dot, at least two labels)")
        out.append(suffix)
    return tuple(out)


def get_mcp_ca_bundle() -> str:
    """CA bundle (PEM path) the MCP wire trusts for TLS (``AGENTOS_MCP_CA_BUNDLE``,
    spec mcp-aegis-inside R-10) — e.g. the internal CA behind ``ci-aegis.frt.local``,
    mounted from a Secret/ConfigMap. Empty = the system default trust store. There is
    no "skip verify" setting by design."""
    return os.environ.get("AGENTOS_MCP_CA_BUNDLE", "").strip()


def get_mcp_transport() -> str:
    """Which wire path the MCP hub uses (``AGENTOS_MCP_TRANSPORT``).

    Default ``legacy_http`` until every environment runs the gateway (migration
    switch). An unknown value raises — a typo must not silently pick a path."""
    value = os.environ.get("AGENTOS_MCP_TRANSPORT", "legacy_http").strip().lower()
    if value not in MCP_TRANSPORTS:
        raise ValueError(
            f"AGENTOS_MCP_TRANSPORT={value!r} is not one of {MCP_TRANSPORTS}")
    return value


#: FRT environments a company system can have (B 2026-10-25). Kind calls ``ci``.
PLATFORM_ENVIRONMENTS: tuple[str, ...] = ("ci", "uat", "prod")


def get_portal_public_url() -> str:
    """Public https origin of THIS deployment's Portal (``AGENTOS_PORTAL_PUBLIC_URL``, e.g.
    ``https://agentos.test:8443``) — the base of the vendor OAuth redirect URI registered
    at each vendor (spec mcp-external-gateway T-8). Empty = not set: the "Kết nối" flow
    then refuses (CONFIGURATION_REQUIRED), never guesses a host from the request."""
    return os.environ.get("AGENTOS_PORTAL_PUBLIC_URL", "").strip().rstrip("/")


def get_platform_environment() -> str:
    """Which FRT environment THIS deployment belongs to (``AGENTOS_PLATFORM_ENVIRONMENT``):
    ``ci`` | ``uat`` | ``prod``. It picks each MCP server's active row in the endpoint
    registry (``tools/mcp_endpoints``). Missing or unknown ⇒ raise — never a silent
    default (a missing setting defaulting to ``prod`` would point a test cluster at
    production systems). Kind overlay sets ``ci``."""
    value = os.environ.get("AGENTOS_PLATFORM_ENVIRONMENT", "").strip().lower()
    if value not in PLATFORM_ENVIRONMENTS:
        raise ValueError(
            "AGENTOS_PLATFORM_ENVIRONMENT must be one of "
            f"{PLATFORM_ENVIRONMENTS} (got {value!r}); set it in the deployment overlay")
    return value


# ── Keycloak identity-provider brokers (SSO seed; spec v3-sso-login R-2/R-8) ──
# Moved VERBATIM from ``config_infra`` (TD-1333) so that owner keeps its 400-LOC
# headroom for Package 4A; ``config_infra`` re-exports both names.

#: Shape of a Keycloak identity-provider alias. It travels in ``kc_idp_hint`` and in the
#: ``/broker/<alias>/…`` path, so it is pinned to URL-safe characters (spec v3-sso-login R-8).
IDP_ALIAS_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"

_IDP_SEED_REQUIRED = ("alias", "label")
#: ``key`` is accepted (and dropped) so the v2 value of the same env var still parses.
_IDP_SEED_ALLOWED = frozenset(_IDP_SEED_REQUIRED + ("key",))


def get_keycloak_idp_aliases() -> list[dict[str, str]]:
    """Seed list of SSO identity providers (``AGENTOS_KEYCLOAK_IDP_ALIASES``,
    spec v3-sso-login R-2/R-8): a JSON list of ``{"alias", "label"}`` objects, e.g.
    ``[{"alias": "frt-identity", "label": "FPTShop"},
    {"alias": "frt-identity-lc", "label": "Long Châu"}]`` (the v2 shape with an extra
    ``key`` field is accepted; ``key`` is ignored).

    SEED ONLY: the platform store (``runtime.sso_provider_store``) serves this list until
    an admin saves the first change; after that the DB row is the source of truth.

    Unset/blank ⇒ ``[]``. Invalid JSON, a non-list, an entry that is not an object of
    non-empty strings ``alias`` + ``label`` (+ optional ``key``), an alias outside
    :data:`IDP_ALIAS_PATTERN` or a duplicate alias ⇒ ``ValueError`` — fail loud:
    ``routes_auth`` calls this at import, so the API refuses to boot."""
    import json
    import re

    raw = os.environ.get("AGENTOS_KEYCLOAK_IDP_ALIASES", "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"AGENTOS_KEYCLOAK_IDP_ALIASES is not valid JSON: {exc}") from None
    if not isinstance(data, list):
        raise ValueError("AGENTOS_KEYCLOAK_IDP_ALIASES must be a JSON list")
    out: list[dict[str, str]] = []
    for i, entry in enumerate(data):
        if (not isinstance(entry, dict) or not set(entry) <= _IDP_SEED_ALLOWED
                or not all(isinstance(entry.get(f), str) and entry[f].strip()
                           for f in _IDP_SEED_REQUIRED)):
            raise ValueError(f"AGENTOS_KEYCLOAK_IDP_ALIASES[{i}] must be an object with "
                             "non-empty string fields alias, label (optional key)")
        alias = entry["alias"].strip()
        if not re.match(IDP_ALIAS_PATTERN, alias):
            raise ValueError(f"AGENTOS_KEYCLOAK_IDP_ALIASES[{i}].alias {alias!r} does not "
                             f"match {IDP_ALIAS_PATTERN}")
        out.append({"alias": alias, "label": entry["label"].strip()})
    aliases = [p["alias"] for p in out]
    if len(aliases) != len(set(aliases)):
        raise ValueError("AGENTOS_KEYCLOAK_IDP_ALIASES has a duplicate alias")
    return out


def get_approval_ticket_domains() -> tuple[str, ...]:
    """Workflow ``definition.domain`` values whose approval cards get the shared ticket info
    (``AGENTOS_APPROVAL_TICKET_DOMAINS``, comma-separated, default ``ams``; spec
    ams-approval-card-ticket-info AD-2). Compared case-insensitively; empty = none."""
    raw = os.environ.get("AGENTOS_APPROVAL_TICKET_DOMAINS", "ams")
    return tuple(d for d in (p.strip().lower() for p in raw.split(",")) if d)


#: Placeholders an approval title template may use (spec ams-workflow-name-prefix R-9, D-12).
APPROVAL_TITLE_PLACEHOLDERS: tuple[str, ...] = ("ticket_key", "workflow_name")
_APPROVAL_TITLE_DEFAULT = {"ams": "[{ticket_key}] - {workflow_name}"}


def get_approval_title_templates() -> dict[str, str]:
    """Approval-card title template per workflow ``definition.domain``
    (``AGENTOS_APPROVAL_TITLE_TEMPLATES``, a JSON object ``{domain: template}``, default AMS
    ``[{ticket_key}] - {workflow_name}``; spec ams-workflow-name-prefix R-9, D-12). A domain
    without a template keeps the R-8 title. Bad JSON, a non-object, a non-string template or a
    placeholder outside :data:`APPROVAL_TITLE_PLACEHOLDERS` raises ``ValueError``."""
    import json
    import re

    raw = os.environ.get("AGENTOS_APPROVAL_TITLE_TEMPLATES", "").strip()
    if not raw:
        return dict(_APPROVAL_TITLE_DEFAULT)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ValueError("AGENTOS_APPROVAL_TITLE_TEMPLATES is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("AGENTOS_APPROVAL_TITLE_TEMPLATES must be a JSON object")
    out: dict[str, str] = {}
    for domain, template in data.items():
        if not isinstance(template, str) or not template.strip():
            raise ValueError(f"AGENTOS_APPROVAL_TITLE_TEMPLATES[{domain!r}] must be a string")
        unknown = set(re.findall(r"\{([^{}]*)\}", template)) - set(APPROVAL_TITLE_PLACEHOLDERS)
        if unknown:
            raise ValueError(f"AGENTOS_APPROVAL_TITLE_TEMPLATES[{domain!r}] has unknown "
                             f"placeholder(s) {sorted(unknown)}")
        out[str(domain).strip().lower()] = template
    return out


def get_approval_ticket_read_enabled() -> bool:
    """Kill-switch for the fresh Jira read behind an approval card
    (``AGENTOS_APPROVAL_TICKET_READ``, default on; ``0``/``false``/``off``/``no`` = off).
    Sources 1-3 and 5 of ``approval_ticket.enrich_card`` keep working when off."""
    raw = os.environ.get("AGENTOS_APPROVAL_TICKET_READ", "1").strip().lower()
    return raw not in {"0", "false", "off", "no"}


# ── M365 (Outlook mail + calendar) connector (spec m365-connector R-9) ───────
# The connector (services/runtime/m365_connector/) reads these through its factory; no
# runtime module reads os.environ for them (code-health: no scattered config).

#: Per-request timeout for a Microsoft Graph call.
M365_TIMEOUT_S_DEFAULT = 30
#: Attempts per READ request (writes that are unsafe to repeat are never retried).
M365_RETRY_ATTEMPTS_DEFAULT = 3
#: Byte cap for one Graph response (a page of messages / events).
M365_MAX_RESPONSE_BYTES_DEFAULT = 4 * 1024 * 1024


def m365_live(*, tenant_id: str | None = None) -> bool:
    """Whether the M365 connector factory returns the REAL Microsoft Graph adapter
    (``AGENTOS_M365_LIVE``) instead of the deterministic MOCK. DEFAULT OFF — fail-closed.

    While OFF every mail/calendar call hits a sandbox mailbox (no network, no token).
    Turning it ON also requires a ``TokenProvider``; the factory raises a configuration
    error rather than silently falling back to the mock.

    Resolution order (same as ``social_publish_live``): per-tenant ``tenant_config``
    override (``m365.live``) → env ``AGENTOS_M365_LIVE`` → default ``False``. Any DB /
    import error in the tenant lookup falls through to env/default — a live-action flag
    must never flip ON because the config table is briefly unreachable."""
    from services.api.config.flag_overrides import _tenant_flag_override

    if tenant_id:
        override = _tenant_flag_override("m365.live", tenant_id)
        if override is not None:
            return override
    env = os.environ.get("AGENTOS_M365_LIVE")
    if env is not None:
        return env.lower() == "true"
    return False


def m365_live_source() -> str:
    """``"env"`` when ``AGENTOS_M365_LIVE`` is set, else ``"default"`` (FE source badge)."""
    return "env" if os.environ.get("AGENTOS_M365_LIVE") is not None else "default"


def _m365_positive_int(name: str, default: int, *, minimum: int = 1) -> int:
    from services.api.config.flags_extra import _positive_int

    return _positive_int(name, default, minimum=minimum)


def m365_timeout_s() -> int:
    """Graph request timeout in seconds (``AGENTOS_M365_TIMEOUT_S``, default 30, min 1)."""
    return _m365_positive_int("AGENTOS_M365_TIMEOUT_S", M365_TIMEOUT_S_DEFAULT)


def m365_retry_attempts() -> int:
    """Attempts per read request (``AGENTOS_M365_RETRY_ATTEMPTS``, default 3, min 1)."""
    return _m365_positive_int("AGENTOS_M365_RETRY_ATTEMPTS", M365_RETRY_ATTEMPTS_DEFAULT)


def m365_max_response_bytes() -> int:
    """Byte cap for one Graph response (``AGENTOS_M365_MAX_RESPONSE_BYTES``)."""
    return _m365_positive_int("AGENTOS_M365_MAX_RESPONSE_BYTES",
                              M365_MAX_RESPONSE_BYTES_DEFAULT, minimum=1024)


# ── Keycloak / item-actor OIDC (moved verbatim from config_infra, #2445) ─────


def get_keycloak_internal_url(default: str = "") -> str:
    """Internal (cluster-DNS) Keycloak base URL for server-to-server calls
    (``AGENTOS_KEYCLOAK_INTERNAL_URL``). Separate from the issuer claim string;
    callers pass their own ``default`` (the API login passes the issuer; the
    runtime keycloak client passes the realm URL) — both read the SAME env var,
    only the fallback differs, matching the prior scattered reads.
    """
    return os.environ.get("AGENTOS_KEYCLOAK_INTERNAL_URL", default)


#: Local realm ``agentos`` ships this public ROPC client (``agentos-realm.template.json``).
_DEFAULT_KEYCLOAK_ROPC_CLIENT = "agentos-web"


def get_keycloak_ropc_client_id() -> str:
    """Keycloak client the CORE ``/auth/login`` + ``/auth/refresh`` grants run through
    (``AGENTOS_KEYCLOAK_ROPC_CLIENT_ID``; default ``agentos-web`` = the local realm).

    Config, not a constant (fix/v3-login-single-client): the CI realm ``ain-dev`` has no
    ``agentos-web``, and a hard-coded id there turned every login into Keycloak
    ``invalid_client``. The web Portal no longer uses this path — the BFF runs the
    password grant with its own OIDC client — so only non-BFF callers (seed/e2e
    scripts, k6, Cowork dev login, golden runners) depend on it. Login and refresh
    read the SAME value: a refresh token is bound to the client that issued it.
    """
    return (os.environ.get("AGENTOS_KEYCLOAK_ROPC_CLIENT_ID") or "").strip() \
        or _DEFAULT_KEYCLOAK_ROPC_CLIENT


def get_keycloak_client_secret(chain: str) -> str:
    """Per-chain runtime service-account client secret
    (``AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>``). SECRET — stays in env; the var
    name is chain-scoped (FPTShop/Long Châu have separate clients). Empty when
    unset (the token mint then fails closed)."""
    return os.environ.get(f"AGENTOS_KEYCLOAK_CLIENT_SECRET_{chain.upper()}", "")


def get_keycloak_admin_client_secret() -> str | None:
    """Confidential service-account secret for the realm-admin Keycloak client
    (``AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET``). SECRET — stays in env; only the
    read is centralized. Used by ``KeycloakAdminClient`` (client ``agentos-admin``)
    to mint a client-credentials token with realm-management ``view-users`` +
    ``manage-users`` scope for the Admin Users feature. ``None`` when unset so the
    admin client fails LOUD (RuntimeError → 503) instead of attempting an
    unauthenticated call. The secret is NEVER logged."""
    return os.environ.get("AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET")


def get_embed_sso_env() -> dict[str, str]:
    """Raw ``AGENTOS_EMBED_*`` values (spec kb-chat-mobile-embed §4.2), blank when unset;
    parsed + validated by ``embed_sso.load_embed_config``. Holds a SECRET — never log."""
    return {k: (os.environ.get(f"AGENTOS_EMBED_{k}") or "").strip() for k in (
        "SSO_ISSUER", "SSO_JWKS_URL", "SSO_CLIENT_IDS", "SSO_TENANTS",
        "KEYCLOAK_CLIENT_ID", "KEYCLOAK_CLIENT_SECRET")}


#: The BFF's own OIDC client id in the local lane (``infra/helm/agentos-bff/values-local.yaml``).
_DEFAULT_ITEM_ACTOR_OIDC_CLIENT = "agentos-bff"


def get_item_actor_oidc_client_id() -> str:
    """OIDC client the worker refreshes an ``item_actor_sso`` person's token through
    (``AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID``, #2207). A refresh token only works with the
    client that issued it, so this is the BFF's client id (per environment, set in the
    worker chart's ``env`` map). Empty/unset ⇒ ``agentos-bff``, the BFF's default client
    (local lane). Refresh stays off until the secret is also set."""
    return ((os.environ.get("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_ID") or "").strip()
            or _DEFAULT_ITEM_ACTOR_OIDC_CLIENT)


def get_item_actor_oidc_client_secret() -> str:
    """Secret of :func:`get_item_actor_oidc_client_id` (``AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET``,
    from Secret ``agentos-bff-secret``). SECRET — stays in env, NEVER logged. Empty when unset."""
    return (os.environ.get("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET") or "").strip()


# ── Log Center shipping (spec agentos-log-center-shipping, #1865) ────────────


def _bounded_env(name: str, default: float, lo: float, hi: float) -> float:
    """A numeric env in ``[lo, hi]``; unset / unparseable / out of range ⇒ ``default``."""
    try:
        value = float(os.environ.get(name, "").strip())
    except ValueError:
        return default
    return value if lo <= value <= hi else default


def get_log_center_settings() -> dict[str, object]:
    """Log Center (Elasticsearch) shipping settings — OFF unless
    ``AGENTOS_LOG_CENTER_ENABLED=true``.

    ``url`` (``AGENTOS_LOG_CENTER_URL``) is the base URL (the shipper posts to
    ``<url>/_bulk``); ``auth`` (``AGENTOS_LOG_CENTER_AUTH``) is the FULL ``Authorization``
    header value and comes from the pod Secret — never log it. ``index`` (``…_INDEX``) may
    carry ``{yyyy.MM.dd}``; empty ⇒ the shipper derives ``logs-agentos-<service>-…``.
    Batch size 1–5000 (default 200), flush interval 0.1–60 s (default 2)."""
    return {
        "enabled": os.environ.get("AGENTOS_LOG_CENTER_ENABLED", "").strip().lower() == "true",
        "url": os.environ.get("AGENTOS_LOG_CENTER_URL", "").strip(),
        "index": os.environ.get("AGENTOS_LOG_CENTER_INDEX", "").strip(),
        "auth": os.environ.get("AGENTOS_LOG_CENTER_AUTH", "").strip(),
        "batch_size": int(_bounded_env("AGENTOS_LOG_CENTER_BATCH_SIZE", 200, 1, 5000)),
        "flush_seconds": _bounded_env("AGENTOS_LOG_CENTER_FLUSH_SECONDS", 2.0, 0.1, 60.0),
    }
