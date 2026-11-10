"""DDL for owner credentials bound per skill usage (spec mcp-enabler R-6/R-7, T-4/T-5).

Harness component (rules.md §0): **Security** (the PAT lives only in the vault) +
**Governance** (a credential reaches a tool call only through ONE binding row per skill
usage) + **Observability** (the ledger records requester, acting_as, credential and skill).

The DDL TEXT lives here and ``migrations/mcp_credentials.py`` executes it, the same
split as ``mcp_schema_ddl`` ↔ ``migrations/mcp_hub`` (one schema path for the
migration and the tests).

THE TABLES
==========

``mcp_credentials``
    One owner-registered credential (a PAT) for one server. The VALUE is never here:
    ``vault_ref`` is the ``api_credentials`` key (Fernet at rest in ``sessions``).
    ``consent_at`` + ``consent_text_version`` are NOT NULL — consent is a precondition
    of the row, not an optional field. ``expires_at`` is NOT NULL (a PAT with no end
    date is how a one-off delegation becomes ambient authority); the ceiling lives in
    ``mcp_credentials.MAX_CREDENTIAL_DAYS``. ``rotation_reminded_at`` lets the expiry
    job remind the owner once.

``skill_credential_bindings``
    Which credential ONE skill usage (``usage_id`` = the step id inside the workflow
    definition, stable across versions) presents to ONE server. PRIMARY KEY
    ``(tenant_id, workflow_id, usage_id, server_key)`` — so a usage has exactly one
    answer, and usage A can never be resolved through usage B's row even when both
    use the same shared skill definition. ``owner_sub`` is the worker owner AT BIND
    TIME; ``worker_id`` is the worker the vault key is bound to.

``mcp_usage_strategies``
    AD-S5-1: the ``token_strategy`` the usages of one server inside one workflow
    present (``(tenant_id, workflow_id, server_key)``), declared by the pack that ships
    the workflow. Two packs may declare different strategies for the same server of one
    tenant; each workflow keeps its own. No row ⇒ the server's default.

Owner change: an ``AFTER UPDATE OF owner_sub`` trigger on ``workers`` revokes every
active binding of that worker, whatever code path changed the owner (the run-time
resolver also re-checks the owner, defence in depth).

Idempotent (rules §5.3): ``IF NOT EXISTS``, ``CREATE OR REPLACE`` + ``DROP TRIGGER IF
EXISTS``, and DROP/ADD for the one widened CHECK. Order: AFTER ``mcp_hub`` (owns
``tool_invocations`` and ``mcp_servers``), ``worker_service_grants`` (adds
``identity_kind``) and ``agentos_core`` (owns ``workers``).
"""
from __future__ import annotations

TABLE_CREDENTIALS = "mcp_credentials"
TABLE_BINDINGS = "skill_credential_bindings"
#: AD-S5-1 (OQ-E4-1): the token strategy a workflow's usages of one server use. The
#: ``mcp_servers.token_strategy`` column is only the DEFAULT for a usage with no row.
TABLE_USAGE_STRATEGIES = "mcp_usage_strategies"

CREDENTIAL_STATUSES: tuple[str, ...] = ("active", "expired", "revoked")
BINDING_STATUSES: tuple[str, ...] = ("active", "revoked")

#: ``tool_invocations.identity_kind`` after this migration: ``owner`` = the call ran
#: under the workflow owner's credential bound to this skill usage.
IDENTITY_KINDS: tuple[str, ...] = ("user", "service", "owner")

#: ``pat`` = an owner-pasted PAT (mcp-enabler); ``vendor_oauth`` = a vendor OAuth token pair
#: minted by "Kết nối" (spec mcp-external-gateway R-5/R-13), access + refresh in vault
#: scope ``mcp-ext``.
CREDENTIAL_KINDS: tuple[str, ...] = ("pat", "vendor_oauth")
#: The vendor account a ``vendor_oauth`` credential acts for (one row per account).
ACCOUNT_KINDS: tuple[str, ...] = ("page", "ig_account", "waba_phone", "oa", "shop",
                                  "ad_account")
#: ``account_ref`` = the VENDOR's opaque id of that account — never a name/phone/email.
ACCOUNT_REF_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"

#: Machine actor recorded when the owner-change trigger revokes a binding.
OWNER_CHANGE_ACTOR = "system:owner_change"


def _in_list(values: tuple[str, ...]) -> str:
    """Code-owned identifiers only (DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def statements() -> tuple[str, ...]:
    """Every statement, in dependency order. Static text, no config."""
    # Lazy: importing the migrations package at module load would cycle back here
    # through ``migrations/__init__`` → ``migrations.mcp_credentials``.
    from ..migrations._tenant_rls import tenant_rls_statements
    from .mcp_schema_ddl import TOKEN_STRATEGIES

    return (
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_CREDENTIALS} (
            id                   TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            owner_sub            TEXT NOT NULL
                CONSTRAINT chk_mcp_credentials_owner CHECK (length(btrim(owner_sub)) > 0),
            server_key           TEXT NOT NULL,
            vault_ref            TEXT NOT NULL,
            label                TEXT NOT NULL DEFAULT '',
            status               TEXT NOT NULL DEFAULT 'active'
                CONSTRAINT chk_mcp_credentials_status
                CHECK (status IN ({_in_list(CREDENTIAL_STATUSES)})),
            expires_at           TIMESTAMPTZ NOT NULL,
            consent_at           TIMESTAMPTZ NOT NULL,
            consent_text_version TEXT NOT NULL
                CONSTRAINT chk_mcp_credentials_consent
                CHECK (length(btrim(consent_text_version)) > 0),
            rotation_reminded_at TIMESTAMPTZ,
            created_by           TEXT NOT NULL,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            revoked_at           TIMESTAMPTZ,
            revoked_by           TEXT,
            CONSTRAINT uq_mcp_credentials_tenant_id UNIQUE (tenant_id, id)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_mcp_credentials_owner ON "
        f"{TABLE_CREDENTIALS} (tenant_id, owner_sub, server_key)",
        f"CREATE INDEX IF NOT EXISTS idx_mcp_credentials_expiry ON "
        f"{TABLE_CREDENTIALS} (expires_at) WHERE status = 'active'",
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_BINDINGS} (
            tenant_id     TEXT NOT NULL,
            workflow_id   TEXT NOT NULL REFERENCES workflows(id),
            usage_id      TEXT NOT NULL,
            server_key    TEXT NOT NULL,
            credential_id TEXT NOT NULL,
            worker_id     TEXT NOT NULL REFERENCES workers(worker_id),
            owner_sub     TEXT NOT NULL,
            skill_id      TEXT,
            skill_version TEXT,
            status        TEXT NOT NULL DEFAULT 'active'
                CONSTRAINT chk_skill_credential_bindings_status
                CHECK (status IN ({_in_list(BINDING_STATUSES)})),
            bound_by      TEXT NOT NULL,
            bound_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            revoked_at    TIMESTAMPTZ,
            revoked_by    TEXT,
            revoke_reason TEXT,
            PRIMARY KEY (tenant_id, workflow_id, usage_id, server_key),
            -- The credential must belong to the SAME tenant as the binding: the
            -- composite FK carries the tenant instead of trusting two columns to agree.
            CONSTRAINT fk_skill_credential_bindings_credential
                FOREIGN KEY (tenant_id, credential_id)
                REFERENCES {TABLE_CREDENTIALS} (tenant_id, id)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_skill_credential_bindings_credential ON "
        f"{TABLE_BINDINGS} (tenant_id, credential_id)",
        f"CREATE INDEX IF NOT EXISTS idx_skill_credential_bindings_worker ON "
        f"{TABLE_BINDINGS} (worker_id) WHERE status = 'active'",
        *tenant_rls_statements(TABLE_CREDENTIALS),
        *tenant_rls_statements(TABLE_BINDINGS),
        # ── owner change ⇒ every active binding of that worker is revoked ────────
        f"""
        CREATE OR REPLACE FUNCTION skill_credential_bindings_owner_change()
        RETURNS trigger AS $$
        BEGIN
            IF NEW.owner_sub IS DISTINCT FROM OLD.owner_sub THEN
                UPDATE {TABLE_BINDINGS}
                   SET status = 'revoked', revoked_at = NOW(),
                       revoked_by = '{OWNER_CHANGE_ACTOR}', revoke_reason = 'owner_changed'
                 WHERE worker_id = NEW.worker_id AND status = 'active';
            END IF;
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """,
        "DROP TRIGGER IF EXISTS trg_workers_owner_change_bindings ON workers",
        """
        CREATE TRIGGER trg_workers_owner_change_bindings
            AFTER UPDATE OF owner_sub ON workers
            FOR EACH ROW EXECUTE FUNCTION skill_credential_bindings_owner_change()
        """,
        # ── audit columns on the ledger (T-5) ────────────────────────────────────
        # requester = tool_invocations.principal_sub (unchanged); acting_as =
        # identity_sub; these two say WHICH credential and WHICH shared skill.
        "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS credential_id TEXT",
        "ALTER TABLE tool_invocations ADD COLUMN IF NOT EXISTS skill_id TEXT",
        # Widen the O-6 identity CHECK (owned by worker_service_grants, whose guarded
        # ADD is then a duplicate_object no-op on every later pass).
        "ALTER TABLE tool_invocations DROP CONSTRAINT IF EXISTS "
        "chk_tool_invocations_identity_kind",
        f"""
        ALTER TABLE tool_invocations ADD CONSTRAINT chk_tool_invocations_identity_kind
            CHECK (identity_kind IS NULL OR identity_kind IN ({_in_list(IDENTITY_KINDS)}))
        """,
        # ── mcp-external-gateway T-4: vendor OAuth credentials (R-5) ────────────
        # Reuses bindings / owner / consent / revoke / readiness unchanged; the token
        # VALUES stay in the vault (``vault_ref`` = access, ``refresh_vault_ref``).
        f"""
        ALTER TABLE {TABLE_CREDENTIALS}
            ADD COLUMN IF NOT EXISTS credential_kind TEXT NOT NULL DEFAULT 'pat'
                CONSTRAINT chk_mcp_credentials_kind
                CHECK (credential_kind IN ({_in_list(CREDENTIAL_KINDS)})),
            ADD COLUMN IF NOT EXISTS account_kind TEXT
                CONSTRAINT chk_mcp_credentials_account_kind
                CHECK (account_kind IS NULL OR account_kind IN ({_in_list(ACCOUNT_KINDS)})),
            ADD COLUMN IF NOT EXISTS account_ref TEXT NOT NULL DEFAULT '',
            ADD COLUMN IF NOT EXISTS refresh_vault_ref TEXT,
            ADD COLUMN IF NOT EXISTS scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
            ADD COLUMN IF NOT EXISTS refresh_expires_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_refreshed_at TIMESTAMPTZ
        """,
        f"ALTER TABLE {TABLE_CREDENTIALS} DROP CONSTRAINT IF EXISTS "
        "chk_mcp_credentials_vendor_shape",
        # A PAT carries no vendor-account fields; a vendor token always names the
        # account it acts for, by the vendor's opaque id (no PII), and a scope array.
        f"""
        ALTER TABLE {TABLE_CREDENTIALS} ADD CONSTRAINT chk_mcp_credentials_vendor_shape
            CHECK (jsonb_typeof(scopes) = 'array' AND CASE
                WHEN credential_kind = 'pat' THEN account_kind IS NULL AND account_ref = ''
                     AND refresh_vault_ref IS NULL AND refresh_expires_at IS NULL
                ELSE account_kind IS NOT NULL AND account_ref ~ '{ACCOUNT_REF_PATTERN}' END)
        """,
        f"CREATE INDEX IF NOT EXISTS idx_mcp_credentials_refresh ON "
        f"{TABLE_CREDENTIALS} (expires_at) "
        "WHERE status = 'active' AND credential_kind = 'vendor_oauth'",
        # ── AD-S5-1: token strategy per skill usage (OQ-E4-1) ────────────────────
        # One row = "every usage of ``server_key`` inside ``workflow_id`` presents this
        # strategy". Written by the pack that ships the workflow; a usage without a row
        # reads the server default (``mcp_servers.token_strategy``), so every row that
        # existed before this table keeps its behaviour (no backfill needed).
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_USAGE_STRATEGIES} (
            tenant_id      TEXT NOT NULL,
            workflow_id    TEXT NOT NULL REFERENCES workflows(id),
            server_key     TEXT NOT NULL,
            token_strategy TEXT NOT NULL
                CONSTRAINT chk_mcp_usage_strategies_token_strategy
                CHECK (token_strategy IN ({_in_list(TOKEN_STRATEGIES)})),
            source         TEXT NOT NULL DEFAULT '',
            updated_by     TEXT NOT NULL,
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (tenant_id, workflow_id, server_key)
        )
        """,
        # Widen the strategy CHECK on an EXISTING table (spec mcp-aegis-jira-confluence
        # R-11 adds runner_pat / approver_pat); the inline CHECK above only shapes a fresh one.
        f"ALTER TABLE {TABLE_USAGE_STRATEGIES} DROP CONSTRAINT IF EXISTS "
        "chk_mcp_usage_strategies_token_strategy",
        f"ALTER TABLE {TABLE_USAGE_STRATEGIES} ADD CONSTRAINT "
        "chk_mcp_usage_strategies_token_strategy "
        f"CHECK (token_strategy IN ({_in_list(TOKEN_STRATEGIES)}))",
        f"CREATE INDEX IF NOT EXISTS idx_mcp_usage_strategies_server ON "
        f"{TABLE_USAGE_STRATEGIES} (tenant_id, server_key, token_strategy)",
        # spec cross-tenant-person-pat R-2: the rows ONE registration wrote, one per tenant
        # the person ticked, share a group id (NULL = an ordinary single-tenant row).
        f"ALTER TABLE {TABLE_CREDENTIALS} ADD COLUMN IF NOT EXISTS group_id TEXT",
        f"CREATE INDEX IF NOT EXISTS idx_mcp_credentials_group ON "
        f"{TABLE_CREDENTIALS} (group_id) WHERE group_id IS NOT NULL",
        *tenant_rls_statements(TABLE_USAGE_STRATEGIES),
    )


def apply_to(conn) -> None:
    """Execute :func:`statements` and commit. Idempotent."""
    with conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    conn.commit()


__all__ = [
    "ACCOUNT_KINDS",
    "ACCOUNT_REF_PATTERN",
    "BINDING_STATUSES",
    "CREDENTIAL_KINDS",
    "CREDENTIAL_STATUSES",
    "IDENTITY_KINDS",
    "OWNER_CHANGE_ACTOR",
    "TABLE_BINDINGS",
    "TABLE_CREDENTIALS",
    "TABLE_USAGE_STRATEGIES",
    "apply_to",
    "statements",
]
