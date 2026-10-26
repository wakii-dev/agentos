"""DDL for the vendor OAuth "Kết nối" flow (spec mcp-external-gateway T-8, R-5/R-13).

Harness component (rules.md §0): **Security** (a single-use, short-lived, owner-bound
``state`` — the OAuth CSRF guard, RFC 6749 §10.12 — and a PKCE verifier that never sits
in plain text) + **Governance** (the consent the owner accepted at "Kết nối" travels with
the state to the credential row it creates).

``vendor_oauth_states``
    One row per started "Kết nối". The ``state`` itself is never stored, only its
    SHA-256 (``state_hash``): a database reader cannot complete someone else's flow.
    The PKCE ``code_verifier`` is in the vault (``verifier_ref``, TTL = the state TTL),
    never in this table. ``consumed_at`` makes the row single-use; ``expires_at`` bounds
    it (``vendor_oauth.STATE_TTL_S``). Rows are kept (no delete) as the audit of every
    attempt; ``outcome`` records how it ended.

Tenant RLS like ``mcp_credentials`` (``_tenant_rls``). Idempotent (rules §5.3). Order:
any position (no FK), registered after ``vendor_profiles``.
"""
from __future__ import annotations

TABLE_STATES = "vendor_oauth_states"
OUTCOMES: tuple[str, ...] = ("pending", "connected", "refused", "expired")


def _in(values: tuple[str, ...]) -> str:
    """Code-controlled identifiers only (DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def statements() -> tuple[str, ...]:
    from ..migrations._tenant_rls import tenant_rls_statements

    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_STATES} (
            state_hash           TEXT PRIMARY KEY
                CONSTRAINT chk_vendor_oauth_states_hash CHECK (state_hash ~ '^[0-9a-f]{{64}}$'),
            tenant_id            TEXT NOT NULL,
            owner_sub            TEXT NOT NULL
                CONSTRAINT chk_vendor_oauth_states_owner CHECK (length(btrim(owner_sub)) > 0),
            server_key           TEXT NOT NULL,
            environment          TEXT NOT NULL,
            redirect_uri         TEXT NOT NULL,
            pkce                 BOOLEAN NOT NULL,
            verifier_ref         TEXT,
            label                TEXT NOT NULL DEFAULT '',
            consent_text_version TEXT NOT NULL
                CONSTRAINT chk_vendor_oauth_states_consent
                CHECK (length(btrim(consent_text_version)) > 0),
            acting_tenant        TEXT,
            outcome              TEXT NOT NULL DEFAULT 'pending'
                CONSTRAINT chk_vendor_oauth_states_outcome
                CHECK (outcome IN ({_in(OUTCOMES)})),
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            expires_at           TIMESTAMPTZ NOT NULL,
            consumed_at          TIMESTAMPTZ,
            CONSTRAINT chk_vendor_oauth_states_pkce
                CHECK (pkce = (verifier_ref IS NOT NULL))
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_vendor_oauth_states_owner ON {TABLE_STATES} "
        "(tenant_id, owner_sub, created_at DESC)",
        *tenant_rls_statements(TABLE_STATES),
    )


__all__ = ["OUTCOMES", "TABLE_STATES", "statements"]
