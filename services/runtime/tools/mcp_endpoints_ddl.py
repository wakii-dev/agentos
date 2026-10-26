"""DDL for the MCP endpoint registry per FRT environment (B decision 2026-10-25).

Harness component (rules.md §0): **Tool** (where each registered system lives) +
**Security** (no URL from a pack; every URL passes the R-12 guard) + **Governance**
(status planned → ready → verified, audit).

``mcp_endpoints`` — one row per ``(server_key, environment)``, ``environment`` ∈
``ci | uat | prod``. ``base_url`` is the COMPANY SYSTEM's endpoint in that environment
(what the server port / gateway target dials upstream), NOT the in-cluster MCP endpoint
AgentOS dials (``mcp_servers.base_url`` / ``AGENTOS_MCP_GATEWAY_URL``, unchanged).

A system without an environment of its own borrows another one's URL: ``cross_env_of``
names that environment, and then the row's own ``base_url`` is empty (CHECK) — the
registry states explicitly which URL each environment uses instead of copying it.

Platform-level (no ``tenant_id``, no RLS): a company system has one address per
environment whatever the chain; RSA etc. are already separate ``server_key`` s. Only the
``mcp.admin`` door and the importer write it. Soft state only (``status``), no delete.

Idempotent (rules §5.3): ``IF NOT EXISTS`` everywhere; named CHECKs inline.
"""
from __future__ import annotations

from .mcp_schema_ddl import ZONES

TABLE_ENDPOINTS = "mcp_endpoints"

ENVIRONMENTS: tuple[str, ...] = ("ci", "uat", "prod")
#: How the system authenticates the call (OQ-1 checklist "Xác thực"); ``""`` = not yet known.
AUTH_METHODS: tuple[str, ...] = ("pat", "sso_passthrough", "service_account",
                                 "client_credentials", "none")
STATUSES: tuple[str, ...] = ("planned", "ready", "verified")


def _in(values: tuple[str, ...]) -> str:
    """Code-controlled identifiers only (DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def statements() -> tuple[str, ...]:
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_ENDPOINTS} (
            server_key         TEXT NOT NULL,
            environment        TEXT NOT NULL
                CONSTRAINT chk_mcp_endpoints_environment
                CHECK (environment IN ({_in(ENVIRONMENTS)})),
            base_url           TEXT NOT NULL DEFAULT '',
            auth_method        TEXT NOT NULL DEFAULT ''
                CONSTRAINT chk_mcp_endpoints_auth
                CHECK (auth_method IN ('', {_in(AUTH_METHODS)})),
            credential_headers JSONB NOT NULL DEFAULT '[]'::jsonb,
            gateway_target     TEXT NOT NULL DEFAULT '',
            test_account       TEXT NOT NULL DEFAULT '',
            rate_limit         TEXT NOT NULL DEFAULT '',
            notes              TEXT NOT NULL DEFAULT '',
            cross_env_of       TEXT
                CONSTRAINT chk_mcp_endpoints_cross_env
                CHECK (cross_env_of IS NULL OR (cross_env_of IN ({_in(ENVIRONMENTS)})
                       AND cross_env_of <> environment)),
            status             TEXT NOT NULL DEFAULT 'planned'
                CONSTRAINT chk_mcp_endpoints_status CHECK (status IN ({_in(STATUSES)})),
            source             TEXT NOT NULL DEFAULT 'admin'
                CONSTRAINT chk_mcp_endpoints_source CHECK (source IN ('admin', 'import')),
            verified_at        TIMESTAMPTZ,
            verified_by        TEXT,
            updated_by         TEXT NOT NULL,
            created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (server_key, environment),
            -- A borrowed environment carries no URL of its own (one place per URL).
            CONSTRAINT chk_mcp_endpoints_cross_no_url
                CHECK (cross_env_of IS NULL OR base_url = ''),
            -- ready/verified means "AgentOS knows where to call": a URL or a borrow.
            CONSTRAINT chk_mcp_endpoints_ready_has_target
                CHECK (status = 'planned' OR base_url <> '' OR cross_env_of IS NOT NULL),
            CONSTRAINT chk_mcp_endpoints_verified_by
                CHECK (status <> 'verified' OR verified_at IS NOT NULL),
            CONSTRAINT chk_mcp_endpoints_headers_array
                CHECK (jsonb_typeof(credential_headers) = 'array')
        )
        """,
        # ── mcp-external-gateway T-4 (R-2/R-11): zone + egress allow-list ────────
        # ``allowed_hosts`` = the exact FQDNs the egress proxy may CONNECT to for this
        # (server, environment); the render step unions them per environment. An
        # external row never borrows another environment (ci must not use the prod
        # app) and always names ≥1 host. DROP IF EXISTS + ADD keeps every pass a no-op.
        f"""
        ALTER TABLE {TABLE_ENDPOINTS}
            ADD COLUMN IF NOT EXISTS zone TEXT NOT NULL DEFAULT 'internal'
                CONSTRAINT chk_mcp_endpoints_zone CHECK (zone IN ({_in(ZONES)})),
            ADD COLUMN IF NOT EXISTS allowed_hosts JSONB NOT NULL DEFAULT '[]'::jsonb
        """,
        f"ALTER TABLE {TABLE_ENDPOINTS} DROP CONSTRAINT IF EXISTS "
        "chk_mcp_endpoints_hosts_array",
        f"""
        ALTER TABLE {TABLE_ENDPOINTS} ADD CONSTRAINT chk_mcp_endpoints_hosts_array
            CHECK (jsonb_typeof(allowed_hosts) = 'array')
        """,
        f"ALTER TABLE {TABLE_ENDPOINTS} DROP CONSTRAINT IF EXISTS "
        "chk_mcp_endpoints_external_no_cross_env",
        f"""
        ALTER TABLE {TABLE_ENDPOINTS} ADD CONSTRAINT chk_mcp_endpoints_external_no_cross_env
            CHECK (zone <> 'external' OR cross_env_of IS NULL)
        """,
        f"ALTER TABLE {TABLE_ENDPOINTS} DROP CONSTRAINT IF EXISTS "
        "chk_mcp_endpoints_external_hosts",
        f"""
        ALTER TABLE {TABLE_ENDPOINTS} ADD CONSTRAINT chk_mcp_endpoints_external_hosts
            CHECK (CASE WHEN zone = 'external'
                        THEN jsonb_typeof(allowed_hosts) = 'array'
                             AND jsonb_array_length(allowed_hosts) >= 1
                        ELSE allowed_hosts = '[]'::jsonb END)
        """,
    )


__all__ = ["AUTH_METHODS", "ENVIRONMENTS", "STATUSES", "TABLE_ENDPOINTS", "ZONES", "statements"]
