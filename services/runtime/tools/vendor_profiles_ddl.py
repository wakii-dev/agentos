"""DDL for vendor profiles of the external MCP gateway (spec mcp-external-gateway T-4, R-13).

Harness component (rules.md §0): **Tool** (a vendor is plugged in as DATA, read by the one
generic ``vendor-rest`` adapter) + **Governance** (versioned, append-only history = audit,
soft lifecycle ``active | retired``, no delete).

``vendor_profiles``
    One row per vendor ``server_key``; ``profile`` is the JSONB document validated by
    ``contracts/schemas/vendor-profile.schema.json`` (+ the semantic rules in
    ``vendor_profiles.py``). ``kind`` / ``server_key`` mirror the document (CHECK) so a
    query never has to trust one of the two alone. ``version`` grows on every change.

``vendor_profile_versions``
    Append-only history — one row per version (create / update / retire / restore) with
    the full document, its hash, the actor and the reason. A trigger refuses UPDATE and
    DELETE, so the audit trail cannot be rewritten through any code path.

Platform-level (no ``tenant_id``, no RLS): a vendor's API shape is the same for every
chain (same reasoning as ``mcp_endpoints``); the per-tenant parts are the credentials
(``mcp_credentials``, RLS) and the catalog rows (``mcp_servers``). Only the ``mcp.admin``
door and the seed write it. Idempotent (rules §5.3).
"""
from __future__ import annotations

TABLE_PROFILES = "vendor_profiles"
TABLE_PROFILE_VERSIONS = "vendor_profile_versions"

PROFILE_KINDS: tuple[str, ...] = ("vendor_rest", "vendor_mcp")
PROFILE_STATUSES: tuple[str, ...] = ("active", "retired")
PROFILE_SOURCES: tuple[str, ...] = ("admin", "seed")
VERSION_ACTIONS: tuple[str, ...] = ("create", "update", "retire", "restore")


def _in(values: tuple[str, ...]) -> str:
    """Code-controlled identifiers only (DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def statements() -> tuple[str, ...]:
    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_PROFILES} (
            server_key   TEXT PRIMARY KEY
                CONSTRAINT chk_vendor_profiles_server_key
                CHECK (server_key ~ '^[a-z0-9][a-z0-9-]{{0,62}}$'),
            kind         TEXT NOT NULL
                CONSTRAINT chk_vendor_profiles_kind CHECK (kind IN ({_in(PROFILE_KINDS)})),
            profile      JSONB NOT NULL,
            profile_hash TEXT NOT NULL,
            version      INTEGER NOT NULL DEFAULT 1
                CONSTRAINT chk_vendor_profiles_version CHECK (version >= 1),
            status       TEXT NOT NULL DEFAULT 'active'
                CONSTRAINT chk_vendor_profiles_status
                CHECK (status IN ({_in(PROFILE_STATUSES)})),
            source       TEXT NOT NULL DEFAULT 'admin'
                CONSTRAINT chk_vendor_profiles_source
                CHECK (source IN ({_in(PROFILE_SOURCES)})),
            updated_by   TEXT NOT NULL,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            retired_at   TIMESTAMPTZ,
            retired_by   TEXT,
            CONSTRAINT chk_vendor_profiles_doc
                CHECK (jsonb_typeof(profile) = 'object'
                       AND profile->>'server_key' = server_key
                       AND profile->>'kind' = kind),
            CONSTRAINT chk_vendor_profiles_retired
                CHECK ((status = 'retired') = (retired_at IS NOT NULL))
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_PROFILE_VERSIONS} (
            server_key   TEXT NOT NULL REFERENCES {TABLE_PROFILES}(server_key),
            version      INTEGER NOT NULL,
            action       TEXT NOT NULL
                CONSTRAINT chk_vendor_profile_versions_action
                CHECK (action IN ({_in(VERSION_ACTIONS)})),
            status       TEXT NOT NULL
                CONSTRAINT chk_vendor_profile_versions_status
                CHECK (status IN ({_in(PROFILE_STATUSES)})),
            profile      JSONB NOT NULL,
            profile_hash TEXT NOT NULL,
            actor        TEXT NOT NULL,
            reason       TEXT NOT NULL DEFAULT '',
            created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (server_key, version)
        )
        """,
        # Append-only audit trail + no hard delete of a profile (soft lifecycle only).
        """
        CREATE OR REPLACE FUNCTION vendor_profiles_append_only()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '% on % is not allowed (append-only / soft-delete)',
                TG_OP, TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
        END
        $$ LANGUAGE plpgsql
        """,
        f"DROP TRIGGER IF EXISTS trg_vendor_profile_versions_append_only "
        f"ON {TABLE_PROFILE_VERSIONS}",
        f"""
        CREATE TRIGGER trg_vendor_profile_versions_append_only
            BEFORE UPDATE OR DELETE ON {TABLE_PROFILE_VERSIONS}
            FOR EACH ROW EXECUTE FUNCTION vendor_profiles_append_only()
        """,
        f"DROP TRIGGER IF EXISTS trg_vendor_profiles_no_delete ON {TABLE_PROFILES}",
        f"""
        CREATE TRIGGER trg_vendor_profiles_no_delete
            BEFORE DELETE ON {TABLE_PROFILES}
            FOR EACH ROW EXECUTE FUNCTION vendor_profiles_append_only()
        """,
    )


__all__ = ["PROFILE_KINDS", "PROFILE_SOURCES", "PROFILE_STATUSES", "TABLE_PROFILES",
           "TABLE_PROFILE_VERSIONS", "VERSION_ACTIONS", "statements"]
