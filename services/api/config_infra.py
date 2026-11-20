"""Infra env accessors — the single env home for deployment/secret config
(config-sot P5 / B7).

These centralize the ~30 scattered ``os.environ`` reads that used to live in
``app.py``, ``auth.py``, the runtime stores, the Temporal entrypoints and the S3
helpers. SECRETS STAY IN ENV — only the *read* is centralized here so the
guardrail "no ``os.environ`` outside the config home" holds while behavior is
identical to the prior scattered reads.

Every accessor reads ``os.environ`` at CALL time (not frozen at import) so a
deploy or a test ``monkeypatch.setenv`` is picked up exactly as before. The
defaults below mirror the previous inline defaults verbatim; where the prior
code distinguished "unset" from a default (e.g. the S3 endpoint gating local-FS
fallback), the accessor returns ``None`` to preserve that branch.

Re-exported from ``services.api.config`` so callers keep a single import surface
(``from services.api.config import get_temporal_host``).
"""
from __future__ import annotations

import os

# ── Temporal ─────────────────────────────────────────────────────────────────


def get_temporal_host(default: str | None = None) -> str | None:
    """Temporal frontend host (``AGENTOS_TEMPORAL_HOST``).

    Returns ``default`` (``None`` unless given) when unset — callers that gate on
    "is Temporal configured?" rely on the ``None`` sentinel, while the worker
    passes ``"localhost:7233"`` as its default.
    """
    return os.environ.get("AGENTOS_TEMPORAL_HOST", default)


def get_temporal_namespace(default: str = "default") -> str:
    """Temporal namespace (``AGENTOS_TEMPORAL_NAMESPACE``); defaults to ``default``."""
    return os.environ.get("AGENTOS_TEMPORAL_NAMESPACE", default)


def get_signal_reconciler_interval_seconds(default: int = 30) -> int:
    """Sweep interval (seconds) for the approval-signal reconciler loop
    (``AGENTOS_SIGNAL_RECONCILER_INTERVAL_SECONDS``).

    MR-L / P1-7: the background loop re-delivers terminal approvals whose durable
    ``approve`` signal failed (``signal_pending``). Defaults to 30s. A non-positive
    or unparseable value falls back to the default so the loop interval is always
    sane (never a 0/negative tight spin)."""
    raw = os.environ.get("AGENTOS_SIGNAL_RECONCILER_INTERVAL_SECONDS")
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return val if val > 0 else default


def get_require_temporal() -> bool:
    """Whether the durable workflow engine (Temporal) is REQUIRED for run
    submission / approval-signalling (``AGENTOS_REQUIRE_TEMPORAL``).

    Gating MR2 item B (fail-loud). Default **false** so local dev keeps the
    non-durable in-process executor fallback when Temporal is unconfigured or
    unreachable. Production env overlays MUST set
    ``AGENTOS_REQUIRE_TEMPORAL=true`` (MR3): with it true, a missing/unreachable
    Temporal client makes submission fail loud (503) instead of silently
    degrading to a non-durable, governance-divergent in-process run.

    Parsed as a bool: any of ``1/true/yes/on`` (case-insensitive) → True.
    """
    return os.environ.get("AGENTOS_REQUIRE_TEMPORAL", "").strip().lower() in (
        "1", "true", "yes", "on",
    )


# ── Database: migration DSN ──────────────────────────────────────────────────


def get_db_migrate_url(default: str = "") -> str:
    """DSN the gated migrate Job connects with (``AGENTOS_DB_MIGRATE_URL``), else the
    runtime ``AGENTOS_DB_URL`` (TD-0318).

    Migrations hold a SESSION advisory lock across several commits
    (``migrations.apply``), which a PgBouncer pool in TRANSACTION mode cannot honour: the
    lock lands on one server connection and the unlock/DDL on another. Pointing this at a
    DIRECT (non-pooler) PG endpoint lets the runtime DSN move behind PgBouncer while the
    migration keeps a real session. Unset/blank ⇒ the runtime DSN (today's behaviour).
    Read at call time; never logged (it carries credentials)."""
    from .config import get_db_url  # lazy: config re-exports this module (no import cycle)

    return (os.environ.get("AGENTOS_DB_MIGRATE_URL") or "").strip() or get_db_url(default)


# ── Keycloak (server-to-server internal URL) ─────────────────────────────────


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
    from Secret ``agentos-bff-secret``). SECRET — stays in env, NEVER logged. Empty when
    unset."""
    return (os.environ.get("AGENTOS_ITEM_ACTOR_OIDC_CLIENT_SECRET") or "").strip()


# ── HTTP / CORS / API base ───────────────────────────────────────────────────


def get_cors_allowed_origins() -> list[str]:
    """Allowed CORS origins (``AGENTOS_CORS_ALLOWED_ORIGINS``, comma-separated).

    Returns the parsed, stripped, non-empty list. Default mirrors the prior
    inline literal (local Vite + CRA dev servers).
    """
    raw = os.environ.get(
        "AGENTOS_CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://localhost:5173",
    )
    return [o.strip() for o in raw.split(",") if o.strip()]


def get_api_base(default: str = "http://localhost:8000") -> str:
    """Internal API base URL used by the browser worker callbacks
    (``AGENTOS_API_BASE``)."""
    return os.environ.get("AGENTOS_API_BASE", default)


def get_api_internal_url(
    default: str = "http://agentos-api.ho-agentos.svc.cluster.local:8000",
) -> str:
    """Cluster-internal API URL the runtime uses to read bound sessions
    (``AGENTOS_API_INTERNAL_URL``). Trailing slash stripped by the caller."""
    return os.environ.get("AGENTOS_API_INTERNAL_URL", default)


# ── OpenTelemetry ────────────────────────────────────────────────────────────


def get_otel_endpoint(default: str = "") -> str:
    """OTLP exporter endpoint (``OTEL_EXPORTER_OTLP_ENDPOINT``); empty → OTel off."""
    return os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", default)


def get_otel_service_name(default: str = "ho-agentos-api") -> str:
    """OTel ``service.name`` resource attribute (``OTEL_SERVICE_NAME``)."""
    return os.environ.get("OTEL_SERVICE_NAME", default)


# ── Browser worker (mode / secrets / proxy) ──────────────────────────────────


def get_browser_mode(default: str = "mock") -> str:
    """Browser worker mode (``AGENTOS_BROWSER_MODE``): 'mock' (default) | 'live'.
    Returned lower-cased to match the prior ``.lower()`` call site."""
    return os.environ.get("AGENTOS_BROWSER_MODE", default).lower()


def get_browser_proxy() -> str | None:
    """Optional proxy server for the browser session (``BROWSER_PROXY``); ``None``
    when unset so the caller skips the proxy launch arg."""
    return os.environ.get("BROWSER_PROXY")


def get_browser_worker_token(default: str = "") -> str:
    """Shared secret for internal browser-worker → API callbacks
    (``BROWSER_WORKER_INTERNAL_TOKEN``). SECRET — stays in env; only the read is
    centralized. Empty default means "not configured" (auth rejects)."""
    return os.environ.get("BROWSER_WORKER_INTERNAL_TOKEN", default)


def get_edge_internal_token(default: str = "") -> str:
    """Shared secret the Edge Gateway presents on ``/internal/edge/*``
    (``AGENTOS_EDGE_INTERNAL_TOKEN`` — the SAME variable the gateway reads,
    ``services/edge-gateway/src/config.rs``). SECRET — stays in env. Deliberately NOT
    the browser-worker token (TD-0521): a leaked browser-worker secret must not open the
    device channel's core API. Empty default = "not configured" (auth rejects)."""
    return os.environ.get("AGENTOS_EDGE_INTERNAL_TOKEN", default)


def get_bff_internal_token(default: str = "") -> str:
    """Shared secret the BFF presents on ``/internal/bff/*`` (``AGENTOS_BFF_INTERNAL_TOKEN``
    — the SAME variable the BFF reads; the api chart takes it from Secret
    ``agentos-bff-secret`` so the two sides cannot drift). SECRET — stays in env. Its own
    door (TD-0521 pattern): neither the edge nor the browser-worker secret opens it.
    Empty default = "not configured" (auth rejects, the BFF then refuses logins)."""
    return os.environ.get("AGENTOS_BFF_INTERNAL_TOKEN", default)


def get_trust_proxy_hops() -> int | None:
    """Trusted reverse-proxy hops in front of the api (``AGENTOS_TRUST_PROXY_HOPS``, spec
    prod-istio-routing T-3). Same rule as the BFF's ``AGENTOS_BFF_TRUST_PROXY_HOPS``: with
    N hops the client IP is the N-th ``X-Forwarded-For`` entry from the RIGHT, so an Envoy
    edge that APPENDS to a client-supplied XFF cannot be spoofed. ``None`` (unset) = legacy
    leftmost-entry rule (ingress-nginx overwrote XFF). Malformed ⇒ ``ValueError`` (fail
    loud: a silently-wrong hop count is a spoofable audit IP)."""
    raw = (os.environ.get("AGENTOS_TRUST_PROXY_HOPS") or "").strip()
    if not raw:
        return None
    if not raw.isdigit() or len(raw) > 2:
        raise ValueError("AGENTOS_TRUST_PROXY_HOPS must be an integer 0..99")
    return int(raw)


def get_deploy_environment(default: str = "development") -> str:
    """The deployment environment this process believes it is running in, normalised.

    ``AGENTOS_ENVIRONMENT`` — trimmed and lower-cased so ``" CI "`` and ``"ci"`` agree.
    Default ``development``: an UNSET environment is deliberately NOT trusted, because the
    TLS policy (Package 4A) only honours a certificate bypass where the environment says
    ``ci`` explicitly. Anything else — production, staging, development, a typo, an empty
    string — refuses the bypass.

    Deliberately a direct read rather than ``Settings.environment``: ``config.py`` imports
    THIS module, so importing settings here would be a cycle. Same variable, same default,
    read at CALL time like every other accessor.
    """
    return os.environ.get("AGENTOS_ENVIRONMENT", default).strip().lower()


# The environment VOCABULARY (production/staging/ci/development tuples) and the decisions
# built on it (classify_environment, dev_auth_allowed, resolve_dev_auth, …) live in
# ``config_environments`` and are re-exported at the bottom of this module.


def get_worker_metrics_port() -> int:
    """Port for the WORKER's Prometheus endpoint, or 0 to expose nothing (TD-0128).

    Only the API process serves ``/metrics``, yet five of the seven ``apply_tls_opts`` call
    sites — and every session probe the replay path performs — run inside the Temporal
    worker. A 2026-07-27 audit found that a TLS bypass honoured in a worker therefore
    incremented a counter nobody could scrape, leaving a WARNING log as the only signal and
    defeating the metric's stated alerting purpose.

    Default 0 = DISABLED, deliberately: this opens an HTTP listener, and a listener that
    appears without an operator asking for it is not something a security-relevant change
    should do. When set, the endpoint is UNAUTHENTICATED — that is the Prometheus scrape
    convention, and it is why it must stay bound inside the cluster (a NetworkPolicy or a
    pod-local scrape target), never behind a public ingress. The exported series carry only
    bounded labels (lane, reason, phase, status) — no session key, URL, token or payload.

    ``AGENTOS_WORKER_METRICS_PORT`` — an integer; anything unparseable or out of range reads
    as 0 so a typo cannot open a port on a guess. ASCII digits ONLY: reviewed 2026-07-27,
    ``str.isdigit()`` alone accepts other Unicode digit forms, so ``"９１００"`` (fullwidth)
    silently opened port 9100 and ``"²"`` (superscript — ``isdigit()`` true, ``int()``
    invalid) raised out of this accessor and killed worker startup.
    """
    raw = os.environ.get("AGENTOS_WORKER_METRICS_PORT", "").strip()
    if not (raw.isascii() and raw.isdigit()):
        return 0
    port = int(raw)
    return port if 1 <= port <= 65535 else 0


def get_browser_ignore_https_errors() -> bool:
    """Bridge flag (TD-0055): make every Playwright browser context skip TLS cert
    validation — ON **only** where a corporate TLS-inspecting proxy (FPT) re-signs
    HTTPS with an internal CA Chromium doesn't trust, causing ERR_CERT_AUTHORITY_INVALID.

    ``AGENTOS_BROWSER_IGNORE_HTTPS_ERRORS`` — default **False = fail-safe** (full cert
    validation), so prod / local keep MITM protection. Set ``true`` ONLY on the CI
    cluster (via env.ci) until the DURABLE fix — trusting the FPT CA in the browser
    images (TD-0054) — lands; then flip back to ``false`` and delete this bridge.
    Do NOT enable in production."""
    return os.environ.get("AGENTOS_BROWSER_IGNORE_HTTPS_ERRORS", "").strip().lower() == "true"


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


# ── S3 / MinIO (endpoint/bucket gating; client creds live in Settings) ───────
# NOTE: the S3 *client* (services/infra/s3_client.py) reads creds + endpoint from
# the ``Settings`` object. These accessors exist only for the call sites that
# branch on "is S3 configured?" — they must return ``None`` when the endpoint is
# unset (NOT the Settings default) to preserve the local-FS fallback branch.


def get_s3_endpoint() -> str | None:
    """S3/MinIO endpoint (``AGENTOS_S3_ENDPOINT``); ``None`` when unset so callers
    fall back to local filesystem. Mirrors the prior gating read exactly."""
    return os.environ.get("AGENTOS_S3_ENDPOINT")


def get_s3_bucket(default: str = "agentos-artifacts") -> str:
    """S3 bucket for artifacts (``AGENTOS_S3_BUCKET``)."""
    return os.environ.get("AGENTOS_S3_BUCKET", default)


def get_s3_bucket_if_set() -> str | None:
    """The S3 bucket ONLY when ``AGENTOS_S3_BUCKET`` is explicitly set; ``None``
    otherwise. Used by the artifact-upload gate that requires BOTH endpoint and
    bucket to be configured (mirrors the prior ``os.environ.get`` presence check —
    distinct from ``get_s3_bucket`` which always returns the default)."""
    return os.environ.get("AGENTOS_S3_BUCKET")


S3_ADDRESSING_STYLES: tuple[str, ...] = ("auto", "virtual", "path")


def get_s3_region() -> str:
    """Signing region for EVERY S3 client (``AGENTOS_S3_REGION``, default ``us-east-1``
    — what MinIO and the dev stores accept). FPT Cloud S3 sets its own region."""
    return os.environ.get("AGENTOS_S3_REGION", "").strip() or "us-east-1"


def get_s3_addressing_style() -> str | None:
    """``AGENTOS_S3_ADDRESSING_STYLE`` (auto|virtual|path), or ``None`` when unset so each
    client keeps its own default (internal: botocore's; presign: path). Fail loud on typos."""
    raw = os.environ.get("AGENTOS_S3_ADDRESSING_STYLE", "").strip().lower()
    if raw and raw not in S3_ADDRESSING_STYLES:
        raise ValueError(f"AGENTOS_S3_ADDRESSING_STYLE must be one of {S3_ADDRESSING_STYLES}")
    return raw or None


def assert_no_dev_s3_fallback(environment: str, *, endpoint: str | None,
                              access_key: str | None, secret_key: str | None) -> None:
    """R-2 boot guard: a production process may not run on the dev S3 fallbacks
    (``config_fallback.DEV_S3_ENDPOINT`` / ``DEV_S3_ACCESS_KEY`` / ``DEV_S3_SECRET_KEY``).
    Raises naming the KEY, never its value. Non-production tiers pass untouched (dev keeps
    its defaults)."""
    from .config_fallback import DEV_S3_ACCESS_KEY, DEV_S3_ENDPOINT, DEV_S3_SECRET_KEY

    if not is_production_environment(environment):
        return
    bad = [key for key, value, dev in (("AGENTOS_S3_ENDPOINT", endpoint, DEV_S3_ENDPOINT),
                                       ("AGENTOS_S3_ACCESS_KEY", access_key, DEV_S3_ACCESS_KEY),
                                       ("AGENTOS_S3_SECRET_KEY", secret_key, DEV_S3_SECRET_KEY))
           if not (value or "").strip() or value == dev]
    if bad:
        raise RuntimeError(f"refusing to boot in production: {', '.join(bad)} unset or still "
                           "the dev fallback — set the real value (ExternalSecret)")


# ── Vault (session secrets envelope key) ─────────────────────────────────────


def get_vault_key() -> str | None:
    """Session-vault envelope encryption key (``AGENTOPS_VAULT_KEY``). SECRET —
    stays in env; ``None`` when unset (the vault then raises on Pg construction)."""
    return os.environ.get("AGENTOPS_VAULT_KEY")


# ── Dataframe backend (perf) ─────────────────────────────────────────────────


def get_df_backend(default: str = "pandas") -> str:
    """Dataframe engine selector (``AGENTOS_DF_BACKEND``): 'pandas' | 'polars'."""
    return os.environ.get("AGENTOS_DF_BACKEND", default)


def get_df_dual_write() -> bool:
    """Whether the perf dual-write shadow path is on (``AGENTOS_DF_DUAL_WRITE=1``)."""
    return os.environ.get("AGENTOS_DF_DUAL_WRITE", "0") == "1"


# ── Re-exports: the two owners carved out by MR !394 Package 4P ───────────────
# ``config_llm`` (LLM/model routing + image ingestion) and ``config_integrations``
# (tax-domain endpoints + per-tenant integration URLs) were moved VERBATIM out of
# this module so the TLS/browser config owner fits the mandatory 500-LOC gate
# before Package 4A adds the shared TLS context policy. They are re-exported here
# so EVERY pre-split import path keeps working: sixteen modules and tests import
# these names from ``services.api.config_infra``, and ``services.api.config``
# re-exports them again for the single config surface.
# Tests must monkeypatch a getter on its defining module below, not on this
# compatibility facade: replacing a re-export binding is invisible to code that
# resolves the original owner (TD-0109). Enforced generically by
# services/tests/_reexport_guard.py (shared with the services.time_utils clock),
# exercised via test_config_owner_split_4p.
# A getter added to a carved owner LATER is re-exported too (same pinned contract).
from .config_integrations import (  # noqa: E402,F401  (re-export — pre-split import path)
    IDP_ALIAS_PATTERN,
    get_bi_base_url,
    get_bi_export_timeout_ms,
    get_bi_report_path,
    get_bi_url_for_tenant,
    get_cqt_base_url,
    get_cqt_base_url_for_tenant,
    get_einvoice_portal_origin,
    get_einvoice_portal_origin_for_tenant,
    get_fptshop_bi_url,
    get_fptshop_bi_url_for_tenant,
    get_keycloak_idp_aliases,
    get_longchau_bi_url,
    get_longchau_bi_url_for_tenant,
    get_mcp_aegis_base_url, get_mcp_ca_bundle, get_mcp_external_gateway_url,
    get_mcp_gateway_url,
    get_mcp_http_internal_suffixes, get_mcp_transport,
    get_platform_environment, get_portal_public_url,
)
from .config_environments import (  # noqa: E402,F401  (re-export — pre-split import path)
    CI_ENVIRONMENTS,
    DEVELOPMENT_ENVIRONMENTS,
    PRODUCTION_ENVIRONMENTS,
    STAGING_ENVIRONMENTS,
    TLS_BYPASS_ENVIRONMENTS,
    classify_environment,
    dev_auth_allowed,
    is_ci_environment,
    is_production_environment,
    resolve_dev_auth,
)
from .config_llm import (  # noqa: E402,F401  (re-export — pre-split import path)
    endpoint_is_internal, tier_is_self_hosted,
    get_decision_tier_config,
    get_image_fetch_timeout_s,
    get_image_host_allowlist,
    get_image_max_bytes,
    get_llm_extra_body,
    get_llm_model,
    get_llm_tier_config,
    get_scoring_max_images,
    get_scoring_vision_enabled,
)
