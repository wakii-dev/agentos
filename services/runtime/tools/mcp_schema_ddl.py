"""DDL for the MCP tool hub (T-16) — ONE source of the text.

Why the statements live here instead of ``services/runtime/migrations/``: the
wave-1 file boundaries give ``migrations/**`` to the integration stage only
(``docs/_handoff/v3-chang1-wave1-brief.md``). So this module owns the DDL TEXT
and the handoff carries the INTEGRATION REQUEST: add
``migrations/mcp_hub.py`` whose ``apply_postgres(conn)`` is

    from services.runtime.tools.mcp_schema_ddl import statements
    for sql in statements():
        cur.execute(sql)

so the migration and the tests apply the SAME text — no second schema path.
Shape copied from the sibling :mod:`services.runtime.intent.schema_ddl`, including
its choice to own its vocabulary tuples + NAMED check constraints locally rather
than editing ``migrations/_status_vocab.py`` (which this slice may not touch).

Properties the statements must keep (rules.md §5.3):
  * idempotent — every statement is ``IF NOT EXISTS``, so two passes are a no-op;
  * ``TIMESTAMPTZ`` for time, ``JSONB`` for flexible payloads;
  * soft lifecycle (``enabled`` / ``status``) instead of deletes;
  * explicit NAMED ``CONSTRAINT … CHECK`` (never a server-generated name), so a
    future vocabulary change is a visible, greppable edit;
  * no ``ALTER … RENAME`` / ``to_regclass`` guessing — the v3 DB is NEW.

THE FOUR TABLES
===============

``mcp_servers``
    The operator-provisioned registry of reachable MCP servers, keyed by a short
    ``server_key`` (``inside`` / ``ssc``). A workflow step references the KEY,
    never a URL (``docs/_handoff/v3-golden2-leave.md`` §2.8) — which is what makes
    the egress allow-list sound: ``base_url`` can only ever be a value an operator
    wrote here, so a hostile step cannot point the fetcher at a new host.

``mcp_server_tools``
    The per-tool snapshot: JSON Schemas (validated at call time, because MCP SDK
    v2 dropped automatic jsonschema validation), ``effects``, the tool's own
    ``delegation_level``, and its idempotency class. This is the PLATFORM-DEFAULT
    layer of the two-layer policy (see :mod:`services.runtime.tools.mcp_policy`).

``tool_invocations``
    The idempotency ledger AND the audit row, in that order of importance. The
    PRIMARY KEY *is* the idempotency key, so "insert before calling" is what makes
    a Temporal retry (or a double-click) collapse to one outbound call — the
    uniqueness is enforced by the database, not by a read-then-write race.

``user_manager_override``
    The last resort of the manager directory (``directory/manager_lookup.py``):
    an explicitly maintained "who approves for whom" row, used only when neither
    the token claim nor the HR system answers.
"""
from __future__ import annotations

TABLE_SERVERS = "mcp_servers"
TABLE_SERVER_TOOLS = "mcp_server_tools"
TABLE_INVOCATIONS = "tool_invocations"
TABLE_MANAGER_OVERRIDE = "user_manager_override"

#: How the hub obtains the credential it presents to the MCP server.
#: ``user`` = the requesting person's own token is passed through (so the upstream
#: system applies ITS authorisation to the real human — fact-fix #27 / R-8b, still
#: ``unverified`` pending the company SSO metadata, OQ-8); ``client_credentials``
#: = a service identity minted for the platform; ``skill_owner_secret`` = the workflow
#: owner's own credential (a PAT) bound to ONE skill usage (spec mcp-enabler R-6/R-7,
#: ``tools/mcp_credentials*``), sent in the headers named by ``credential_headers``.
#: ``runner_pat`` / ``approver_pat`` (spec mcp-aegis-jira-confluence R-11) = the PAT of the
#: PERSON acting at that step — the person the run acts for, or the approver of the step's
#: gating approval (``tools/mcp_person_pat``) — in the same ``credential_headers``.
#: ``item_actor_pat`` (spec ams-w1-03-monitor-pat-auto) = the PAT of the person named PER
#: for_each item (e.g. the ticket's Monitor, from ``for_each.actor_from``), used unattended,
#: so one auto run comments on many tickets each AS its own monitor (``tools/mcp_person_pat``).
#: ``item_actor_sso`` (spec ams-inc-03-1-aegis, ADR-0103) = that same per-item person's own
#: SSO bearer (their per-run vault slot), L0 reads only (``tools/mcp_item_actor_sso``).
TOKEN_STRATEGIES: tuple[str, ...] = ("user", "client_credentials", "skill_owner_secret",
                                     "runner_pat", "approver_pat", "item_actor_pat",
                                     "item_actor_sso", "approver_sso")

#: ``mcp_servers.credential_system`` (R-12): servers that name the same system share ONE
#: personal connection (a slug, e.g. ``jira``). NULL = the credential serves its own server.
CREDENTIAL_SYSTEM_PATTERN = r"^[a-z0-9][a-z0-9-]{0,62}$"

#: CASAN delegation levels, as TEXT — the same representation ``tool_catalog``
#: already stores (``_VALID_DELEGATION`` in ``tool_catalog_store``), so one
#: vocabulary spans both catalogues.
DELEGATION_LEVELS: tuple[str, ...] = ("L0", "L1", "L2", "L3", "L4", "L5")

#: Does the tool change state upstream? Drives the gate (``write`` ⇒ confirmation
#: + approval ancestry) and whether an idempotency key is mandatory.
TOOL_EFFECTS: tuple[str, ...] = ("read", "write")

#: ``run_step`` = the key is ``sha256(run_id, step_id)``, so the same step of the
#: same run can only ever produce ONE upstream call. ``none`` is permitted ONLY
#: for ``effects='read'`` tools (enforced by a table CHECK, not by convention).
IDEMPOTENCY_CLASSES: tuple[str, ...] = ("run_step", "none")

#: ``running`` is written BEFORE the outbound call; it is the row that makes a
#: concurrent duplicate lose the PK race. ``failed`` keeps a resolvable record of
#: a refusal/timeout instead of deleting the row (which would re-open the window).
INVOCATION_STATUSES: tuple[str, ...] = ("running", "succeeded", "failed")

#: Who put a server/tool row there (spec mcp-enablement R-2). ``seed`` = a worker
#: pack; ``gateway`` = a catalog refresh from the gateway's ``tools/list``. A refresh
#: only ever disables rows IT created, never a seeded one.
ROW_SOURCES: tuple[str, ...] = ("seed", "gateway")

#: Where the EFFECTIVE read/write label came from. ``annotation`` = MCP
#: ``readOnlyHint``; ``default`` = no annotation ⇒ WRITE (fail-safe: an OpenAPI-
#: generated tool carries none, S0); ``admin`` = an override with a reason.
LABEL_SOURCES: tuple[str, ...] = ("seed", "annotation", "default", "admin")

#: Per-server wire path override (spec mcp-aegis-inside R-1). ``NULL`` = follow
#: ``AGENTOS_MCP_TRANSPORT`` as before; ``aegis`` = MCP ``tools/call`` straight to the
#: server's own ``base_url`` (the FRT AI gateway), unprefixed tool name.
SERVER_TRANSPORTS: tuple[str, ...] = ("aegis",)

#: Where a ``ManagerRef`` came from — recorded so an approval can always answer
#: "why was THIS person asked?" (§2.7).
MANAGER_SOURCES: tuple[str, ...] = ("keycloak", "hrm", "user_override")

#: Which gateway a server is reached through (spec mcp-external-gateway R-8): ``internal``
#: = ``agentos-mcp-gateway`` (company systems); ``external`` = ``agentos-mcp-external-
#: gateway`` (vendor SaaS, ns ``agentos-external``). Set by deploy/catalog sync, never by
#: the Portal. Shared with ``mcp_endpoints.zone`` (one vocabulary).
ZONES: tuple[str, ...] = ("internal", "external")


def _in_list(values: tuple[str, ...]) -> str:
    """SQL value list. Values are code-controlled identifiers from this module —
    never user input — so literal interpolation is safe here (and unavoidable:
    DDL cannot be parameterised)."""
    return ", ".join("'" + v + "'" for v in values)


def _chk(table: str, column: str, values: tuple[str, ...]) -> str:
    """Inline ``CREATE TABLE`` fragment: a NAMED CHECK over the full value set."""
    return (
        f"CONSTRAINT chk_{table}_{column} "
        f"CHECK ({column} IN ({_in_list(values)}))"
    )


def statements() -> tuple[str, ...]:
    """Every DDL statement for the MCP hub, in dependency order.

    Takes no arguments on purpose: unlike the intent gateway there is no embedding
    dimension (or any other config) in this schema, so the text is fully static and
    a caller cannot accidentally apply two different shapes.
    """
    return (
        # ── mcp_servers: the operator-provisioned egress allow-list ──────────
        # ``allow_tools`` is the TENANT layer of the policy: NULL = "operator did
        # not narrow this server" (inherit the tool catalogue as-is), a JSON array
        # = the only tools this tenant may call, and ``[]`` = deny-all. It is a
        # column rather than a 5th table because the row is already tenant-scoped,
        # so the override has exactly one natural home and needs no resolution
        # join (cf. guard_policy, which needs a table only because its scope is
        # (tenant × surface)).
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_SERVERS} (
            id             TEXT PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            server_key     TEXT NOT NULL,
            display_name   TEXT NOT NULL DEFAULT '',
            base_url       TEXT NOT NULL,
            token_strategy TEXT NOT NULL DEFAULT 'user'
                {_chk(TABLE_SERVERS, 'token_strategy', TOKEN_STRATEGIES)},
            delegation_level TEXT NOT NULL DEFAULT 'L3'
                {_chk(TABLE_SERVERS, 'delegation_level', DELEGATION_LEVELS)},
            allow_tools    JSONB,
            timeout_s      INTEGER NOT NULL DEFAULT 30
                CONSTRAINT chk_mcp_servers_timeout CHECK (timeout_s BETWEEN 1 AND 300),
            enabled        BOOLEAN NOT NULL DEFAULT TRUE,
            updated_by     TEXT NOT NULL DEFAULT 'seed',
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # The UNIQUE is also the FK target for mcp_server_tools, so a tool row can
        # never reference a server of a DIFFERENT tenant (the composite key carries
        # the tenant, instead of trusting two independent tenant columns to agree).
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_mcp_servers_key ON "
        f"{TABLE_SERVERS} (tenant_id, server_key)",
        # ── mcp_server_tools: schemas + per-tool policy (platform layer) ─────
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_SERVER_TOOLS} (
            id             TEXT PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            server_key     TEXT NOT NULL,
            tool_name      TEXT NOT NULL,
            description    TEXT NOT NULL DEFAULT '',
            input_schema   JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            output_schema  JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            effects        TEXT NOT NULL DEFAULT 'read'
                {_chk(TABLE_SERVER_TOOLS, 'effects', TOOL_EFFECTS)},
            delegation_level TEXT NOT NULL DEFAULT 'L3'
                {_chk(TABLE_SERVER_TOOLS, 'delegation_level', DELEGATION_LEVELS)},
            idempotency    TEXT NOT NULL DEFAULT 'run_step'
                {_chk(TABLE_SERVER_TOOLS, 'idempotency', IDEMPOTENCY_CLASSES)},
            enabled        BOOLEAN NOT NULL DEFAULT TRUE,
            schema_hash    TEXT NOT NULL DEFAULT '',
            updated_by     TEXT NOT NULL DEFAULT 'seed',
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            -- A write tool may NOT opt out of idempotency. Without this the
            -- "insert before calling" ledger would be bypassable per-row by
            -- data alone, i.e. one seed typo could let a retry file two tickets.
            CONSTRAINT chk_mcp_server_tools_write_idempotent
                CHECK (effects = 'read' OR idempotency = 'run_step'),
            CONSTRAINT fk_mcp_server_tools_server
                FOREIGN KEY (tenant_id, server_key)
                REFERENCES {TABLE_SERVERS} (tenant_id, server_key) ON DELETE CASCADE
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_mcp_server_tools_name ON "
        f"{TABLE_SERVER_TOOLS} (tenant_id, server_key, tool_name)",
        # ── tool_invocations: idempotency ledger first, audit row second ─────
        # The PK is the idempotency key, so "UPSERT before the call" is enforced by
        # the database. ``run_id`` deliberately carries NO foreign key to ``runs``:
        # a tool call is also legitimate outside a run (a dry-run/trial), and an FK
        # here would make the ledger unusable for exactly the paths that most need
        # a duplicate-suppression guarantee.
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_INVOCATIONS} (
            idempotency_key   TEXT PRIMARY KEY,
            tenant_id         TEXT NOT NULL,
            run_id            TEXT,
            step_id           TEXT,
            server_key        TEXT NOT NULL,
            tool_name         TEXT NOT NULL,
            status            TEXT NOT NULL DEFAULT 'running'
                {_chk(TABLE_INVOCATIONS, 'status', INVOCATION_STATUSES)},
            attempts          INTEGER NOT NULL DEFAULT 1,
            request_redacted  JSONB,
            response_redacted JSONB,
            error_reason      TEXT,
            latency_ms        INTEGER,
            principal_sub     TEXT,
            started_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at       TIMESTAMPTZ
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_tool_invocations_run ON "
        f"{TABLE_INVOCATIONS} (tenant_id, run_id)",
        f"CREATE INDEX IF NOT EXISTS idx_tool_invocations_tool_time ON "
        f"{TABLE_INVOCATIONS} (tenant_id, server_key, tool_name, started_at DESC)",
        # ── user_manager_override: the manager directory's last resort ───────
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_MANAGER_OVERRIDE} (
            id                   TEXT PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            user_username        TEXT NOT NULL,
            manager_username     TEXT NOT NULL,
            manager_email        TEXT,
            manager_display_name TEXT,
            enabled              BOOLEAN NOT NULL DEFAULT TRUE,
            updated_by           TEXT NOT NULL DEFAULT 'seed',
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            -- Self-approval is not an approval. Rejected in the schema so no
            -- caller can grant it by writing a row.
            CONSTRAINT chk_user_manager_override_not_self
                CHECK (manager_username <> user_username)
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_user_manager_override_user ON "
        f"{TABLE_MANAGER_OVERRIDE} (tenant_id, user_username)",
        # ── R-2 catalog refresh + admin override (spec mcp-enablement) ───────
        # ``effects`` / ``delegation_level`` stay the EFFECTIVE values every reader
        # already enforces (mcp_policy, mcp_gate); these columns record where they
        # came from so a refresh can recompute them without clobbering an override.
        # ADD COLUMN IF NOT EXISTS skips the column (and its named CHECK) on a
        # second pass, so the statements stay idempotent.
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'seed'
                {_chk(TABLE_SERVERS, 'source', ROW_SOURCES)}
        """,
        f"""
        ALTER TABLE {TABLE_SERVER_TOOLS}
            ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'seed'
                {_chk(TABLE_SERVER_TOOLS, 'source', ROW_SOURCES)},
            ADD COLUMN IF NOT EXISTS label_source TEXT NOT NULL DEFAULT 'seed'
                {_chk(TABLE_SERVER_TOOLS, 'label_source', LABEL_SOURCES)},
            ADD COLUMN IF NOT EXISTS annotations JSONB,
            ADD COLUMN IF NOT EXISTS upstream_effects TEXT
                CONSTRAINT chk_mcp_server_tools_upstream_effects
                CHECK (upstream_effects IS NULL OR upstream_effects IN ({_in_list(TOOL_EFFECTS)})),
            ADD COLUMN IF NOT EXISTS override_effects TEXT
                CONSTRAINT chk_mcp_server_tools_override_effects
                CHECK (override_effects IS NULL OR override_effects IN ({_in_list(TOOL_EFFECTS)})),
            ADD COLUMN IF NOT EXISTS override_delegation_level TEXT
                CONSTRAINT chk_mcp_server_tools_override_level
                CHECK (override_delegation_level IS NULL
                       OR override_delegation_level IN ({_in_list(DELEGATION_LEVELS)})),
            ADD COLUMN IF NOT EXISTS override_reason TEXT,
            ADD COLUMN IF NOT EXISTS override_by TEXT,
            ADD COLUMN IF NOT EXISTS override_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ
        """,
        # ── mcp-enabler T-4: owner credential per skill usage ────────────────
        # Widen the token_strategy CHECK on an EXISTING table (the inline CHECK above
        # only shapes a fresh one). DROP IF EXISTS + ADD over the full vocabulary is a
        # no-op in effect on every later pass.
        f"ALTER TABLE {TABLE_SERVERS} DROP CONSTRAINT IF EXISTS "
        f"chk_{TABLE_SERVERS}_token_strategy",
        f"ALTER TABLE {TABLE_SERVERS} ADD {_chk(TABLE_SERVERS, 'token_strategy', TOKEN_STRATEGIES)}",
        # ``{"<Header-Name>": "secret"}`` — the ONLY headers the hub may fill from a
        # bound credential (allow-list; the server port names them in catalog.json).
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS credential_headers JSONB NOT NULL DEFAULT '{{}}'::jsonb
        """,
        # ── mcp-external-gateway T-4: which gateway serves the server ────────
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS zone TEXT NOT NULL DEFAULT 'internal'
                {_chk(TABLE_SERVERS, 'zone', ZONES)}
        """,
        # ── per-server transport (spec mcp-aegis-inside R-1) ─────────────────
        # NULL keeps every existing row on the global switch. Same idempotency as
        # above: on a second pass the column exists, so its named CHECK is skipped.
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS transport TEXT
                CONSTRAINT chk_mcp_servers_transport
                CHECK (transport IS NULL OR transport IN ({_in_list(SERVER_TRANSPORTS)}))
        """,
        # ── mail-worker AD-8: per-server opt-in for the reserved tenant argument ──
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS tenant_via_args BOOLEAN NOT NULL DEFAULT FALSE
        """,
        # ── one personal connection per system (spec mcp-aegis-jira-confluence R-12) ──
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS credential_system TEXT
                CONSTRAINT chk_mcp_servers_credential_system
                CHECK (credential_system IS NULL
                       OR credential_system ~ '{CREDENTIAL_SYSTEM_PATTERN}')
        """,
        # ── who may be offered / run this server's tools (kb-chat-intent-access R-11) ──
        # NULL = open to everyone who may chat (the behaviour before the column). A list
        # = only a holder of at least one of these roles (or an admin); the ONE rule is
        # ``mcp_access.tool_allowed``. Values are validated against ``auth.VALID_ROLES``
        # at the admin door, not here: the vocabulary lives in code, not in a CHECK.
        f"""
        ALTER TABLE {TABLE_SERVERS}
            ADD COLUMN IF NOT EXISTS allowed_roles TEXT[]
        """,
        # ── mcp-external-gateway T-13 B4: a transport override is internal-only ──
        # ``transport='aegis'`` dials ``base_url`` with the INTERNAL admin bearer; on an
        # external-zone row that would hand it to a vendor-zone URL. Added NOT VALID (new
        # and updated rows are refused at once), then VALIDATEd; a legacy violating row
        # leaves it NOT VALID with a WARNING naming it (degrade-to-resolvable, same guard
        # shape as ``migrations/_fk.Fk.ensure``). Idempotent: the second pass is a no-op.
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint
                           WHERE conname = 'chk_{TABLE_SERVERS}_zone_transport'
                             AND conrelid = '{TABLE_SERVERS}'::regclass) THEN
                ALTER TABLE {TABLE_SERVERS} ADD CONSTRAINT chk_{TABLE_SERVERS}_zone_transport
                    CHECK (zone = 'internal' OR transport IS NULL) NOT VALID;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_constraint
                       WHERE conname = 'chk_{TABLE_SERVERS}_zone_transport'
                         AND conrelid = '{TABLE_SERVERS}'::regclass
                         AND NOT convalidated) THEN
                BEGIN
                    ALTER TABLE {TABLE_SERVERS} VALIDATE CONSTRAINT
                        chk_{TABLE_SERVERS}_zone_transport;
                EXCEPTION WHEN check_violation THEN
                    RAISE WARNING 'chk_{TABLE_SERVERS}_zone_transport stays NOT VALID: an '
                        'external-zone server row carries a transport — clear it; the next '
                        'migrate validates it';
                END;
            END IF;
        END $$
        """,
        # ── Guard Plane catalog pin (patch 0007) ──────────────────────────────
        # Nullable, no backfill, read only in catalog enforce; schema_hash keeps
        # its legacy meaning for capability cards.
        f"ALTER TABLE {TABLE_SERVER_TOOLS} ADD COLUMN IF NOT EXISTS guard_plane_pin TEXT",
        # Raw MCP _meta, the sixth hashed field; nullable, no backfill, read only
        # in catalog enforce. Kept whole so a change in any _meta key needs approval.
        f"ALTER TABLE {TABLE_SERVER_TOOLS} ADD COLUMN IF NOT EXISTS guard_plane_meta JSONB",
    )


def apply_to(conn) -> None:
    """Execute :func:`statements` on ``conn`` (used by the tests and the seed CLI
    until the migration INTEGRATION REQUEST lands). Idempotent, so calling it
    twice is safe — which is exactly what the migrate-twice gate asserts."""
    with conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    conn.commit()


__all__ = [
    "CREDENTIAL_SYSTEM_PATTERN",
    "DELEGATION_LEVELS",
    "IDEMPOTENCY_CLASSES",
    "INVOCATION_STATUSES",
    "LABEL_SOURCES",
    "MANAGER_SOURCES",
    "ROW_SOURCES",
    "SERVER_TRANSPORTS",
    "TABLE_INVOCATIONS",
    "TABLE_MANAGER_OVERRIDE",
    "TABLE_SERVERS",
    "TABLE_SERVER_TOOLS",
    "TOKEN_STRATEGIES",
    "TOOL_EFFECTS",
    "ZONES",
    "apply_to",
    "statements",
]
