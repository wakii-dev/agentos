"""AgentOS core DDL — part 3/3: linked machines, edge jobs, device policy (ch.5).

Statement list only; order + entrypoint live in ``agentos_core.py``.

All five tables are NEW in v3 (nothing in v2 to carry). PostgreSQL is the source of
truth for every piece of this state; Redis only ever holds a hot lease/outbox copy
(R-11), and the revocation denylist is a PG table with Redis as cache.

Two decisions are encoded in the CHECK sets and must not be "helpfully" widened:

* ``edge_jobs.kind`` has **no ``'op'``** (B 2026-10-14 §3). There is no op
  interpreter on a user's machine; deterministic operations run in the cluster. A
  future ``'op'`` value would silently re-open that design.
* ``edge_jobs.status`` includes ``degraded`` and ``resolved`` so a job that fell
  back off the machine is a first-class, resolvable state rather than a swallowed
  failure.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

EDGE: list[str] = [
    # ── Linked machines ──────────────────────────────────────────────────────
    f"""
    CREATE TABLE IF NOT EXISTS edge_devices (
        device_id      TEXT PRIMARY KEY,                      -- 'dev_' + 16 hex, server-minted
        tenant_id      TEXT NOT NULL,
        user_sub       TEXT NOT NULL,                         -- owner: preferred_username (Principal.username), not the sub UUID
        display_name   TEXT NOT NULL DEFAULT '',
        pubkey_ed25519 TEXT NOT NULL,                         -- base64url raw 32 bytes (the MACHINE's key)
        pubkey_fp      TEXT NOT NULL UNIQUE,                  -- sha256(pubkey) hex — binds the credential
        os_info        JSONB NOT NULL DEFAULT '{{}}'::jsonb,  -- {{os, ver, arch, app_version, ext_version}}
        capabilities   JSONB NOT NULL DEFAULT '[]'::jsonb,    -- APPROVED: ["replay_web","file.read",…]
        status         TEXT NOT NULL DEFAULT 'pending'
                       {_chk('edge_devices', 'status')},
        credential_kid TEXT,                                  -- kid of the credential in force
        last_seen_at   TIMESTAMPTZ,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        revoked_at     TIMESTAMPTZ,
        revoked_by     TEXT,
        revoke_reason  TEXT,
        seq_out        BIGINT NOT NULL DEFAULT 0,             -- highest server->device frame seq issued
        seq_in         BIGINT NOT NULL DEFAULT 0              -- highest device->server frame seq accepted
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_edge_devices_tenant_user_status "
    "ON edge_devices(tenant_id, user_sub, status)",
    # ── Pairing: a 10-minute, single-use bootstrap token ─────────────────────
    f"""
    CREATE TABLE IF NOT EXISTS edge_pairings (
        pairing_id     TEXT PRIMARY KEY,
        tenant_id      TEXT NOT NULL,
        user_sub       TEXT NOT NULL,
        token_hash     TEXT NOT NULL UNIQUE,                  -- sha256(token); the plaintext only ever lives in the deep link
        requested_caps JSONB NOT NULL DEFAULT '[]'::jsonb,
        status         TEXT NOT NULL DEFAULT 'issued'
                       {_chk('edge_pairings', 'status')},
        expires_at     TIMESTAMPTZ NOT NULL,
        consumed_at    TIMESTAMPTZ,
        device_id      TEXT REFERENCES edge_devices(device_id),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_edge_pairings_user_status "
    "ON edge_pairings(tenant_id, user_sub, status)",
    # ── One machine step of one run ──────────────────────────────────────────
    f"""
    CREATE TABLE IF NOT EXISTS edge_jobs (
        job_id      TEXT PRIMARY KEY,                         -- 'ej_' + 16 hex
        tenant_id   TEXT NOT NULL,
        run_id      TEXT NOT NULL REFERENCES runs(run_id),
        step_id     TEXT NOT NULL,
        device_id   TEXT REFERENCES edge_devices(device_id),  -- NULL until the gateway picks a machine
        user_scope  TEXT,                                     -- placement.user_scope (sub) when no device is pinned
        kind        TEXT NOT NULL {_chk('edge_jobs', 'kind')},
        payload     JSONB NOT NULL,                           -- resolved input — NEVER a plaintext secret
        status      TEXT NOT NULL DEFAULT 'queued'
                    {_chk('edge_jobs', 'status')},
        seq_last    BIGINT NOT NULL DEFAULT 0,                -- BIGINT (fact-fix #39): the sequence never wraps
        lease_id    TEXT,
        lease_pod   TEXT,
        result_ref  JSONB,                                    -- {{object_key, sha256, bytes}} on object storage
        error       TEXT,
        degrade_reason TEXT,
        timeout_at  TIMESTAMPTZ NOT NULL,
        signaled_at TIMESTAMPTZ,                              -- gateway signalled the workflow (reconciler scans NULL)
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        started_at  TIMESTAMPTZ,
        finished_at TIMESTAMPTZ,
        dispatch_seq BIGINT,                                  -- server->device frame seq it was sent under
        acked_at    TIMESTAMPTZ,                              -- host durably took the job frame
        CONSTRAINT uq_edge_jobs_run_step UNIQUE (run_id, step_id)
    )
    """,
    # ── Per-device frame sequence (handoff device-real-machine-mac §4, D-6) ──
    # The server->device `seq` is per MACHINE and owned by the core, so a
    # reconnect continues the numbering instead of restarting at 0 (the host
    # drops anything at or below its high-water mark). Additive + idempotent for
    # databases created before these columns were part of the CREATE above.
    "ALTER TABLE edge_devices ADD COLUMN IF NOT EXISTS seq_out BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE edge_devices ADD COLUMN IF NOT EXISTS seq_in BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE edge_jobs ADD COLUMN IF NOT EXISTS dispatch_seq BIGINT",
    "ALTER TABLE edge_jobs ADD COLUMN IF NOT EXISTS acked_at TIMESTAMPTZ",
    # Resume scan: this machine's delivered-but-unacknowledged jobs, in seq order.
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_device_dispatch_seq "
    "ON edge_jobs(device_id, dispatch_seq) WHERE acked_at IS NULL",
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_tenant_status ON edge_jobs(tenant_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_device_status ON edge_jobs(device_id, status)",
    # Reconciler scan: finished jobs whose signal never landed.
    "CREATE INDEX IF NOT EXISTS idx_edge_jobs_unsignaled "
    "ON edge_jobs(finished_at) WHERE signaled_at IS NULL",
    # ── Revocation: PG is the source of truth, Redis is the hot cache ───────
    """
    CREATE TABLE IF NOT EXISTS edge_device_denylist (
        credential_kid TEXT PRIMARY KEY,
        device_id      TEXT NOT NULL REFERENCES edge_devices(device_id),
        reason         TEXT NOT NULL DEFAULT '',
        denied_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        expires_at     TIMESTAMPTZ NOT NULL                   -- = credential exp; the row is inert afterwards
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_edge_denylist_expires ON edge_device_denylist(expires_at)",
    # ── Signed policy pack (ONE schema: contracts/schemas/policy-pack.schema.json)
    # The ``policy`` document is validated against that schema on write (fail-loud);
    # the server signs it and the Rust host verifies. There is no second shape.
    f"""
    CREATE TABLE IF NOT EXISTS edge_policy_packs (
        pack_id     TEXT PRIMARY KEY,
        tenant_id   TEXT NOT NULL,
        scope_kind  TEXT NOT NULL {_chk('edge_policy_packs', 'scope_kind')},
        scope_ref   TEXT NOT NULL,                            -- tenant_id | user_sub | device_id
        version     INTEGER NOT NULL,
        policy      JSONB NOT NULL,
        signature   TEXT NOT NULL,                            -- Ed25519 (EdDSA), base64url
        signing_kid TEXT NOT NULL,
        status      TEXT NOT NULL DEFAULT 'active'
                    {_chk('edge_policy_packs', 'status')},
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        created_by  TEXT NOT NULL DEFAULT '',
        CONSTRAINT uq_edge_policy_packs_scope_version
            UNIQUE (tenant_id, scope_kind, scope_ref, version)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_edge_policy_packs_scope "
    "ON edge_policy_packs(tenant_id, scope_kind, scope_ref, status)",
]

__all__ = ["EDGE"]
