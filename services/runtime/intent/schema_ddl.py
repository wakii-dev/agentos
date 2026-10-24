"""DDL for the Intent Gateway tables (SDD ch.3.3) — ONE source of the text.

Why the statements live here instead of ``services/runtime/migrations/``: the
wave-1 file boundaries gave ``migrations/**`` to the `schema` slice only
(``docs/_handoff/v3-chang1-wave1-brief.md``). So this module owns the DDL TEXT
and the handoff carries INTEGRATION REQUEST IR-1: add
``migrations/intent_gateway.py`` whose ``apply_postgres(conn)`` is

    from services.runtime.intent.schema_ddl import statements
    for sql in statements(get_embedding_dim()):
        cur.execute(sql)

so the migration and the tests apply the SAME text — no second schema path.

Properties the statements must keep (rules.md §5.3):
  * idempotent — every statement is ``IF NOT EXISTS``, so two passes are a no-op;
  * ``TIMESTAMPTZ`` for time, ``JSONB`` for flexible payloads;
  * soft lifecycle (``intent_event.confirmed`` tri-state) instead of deletes;
  * no ``ALTER … RENAME`` / ``to_regclass`` guessing — the v3 DB is NEW (ch.2),
    the v2 ``kb_intent_example`` rows arrive by ETL, not by a rename.
"""
from __future__ import annotations

#: HNSW build parameters, same as the KB layer (``knowledge_policy_kb_tables``)
#: so recall/latency behave identically across the two vector tables.
_HNSW = "WITH (m = 16, ef_construction = 64)"

TABLE_EXAMPLE = "intent_example"
TABLE_EVENT = "intent_event"

#: ``intent_event.decision`` vocabulary (SDD 3.3). ``missing`` is NOT an error —
#: it is "plan compiled, inputs still needed", which is the elicitation path.
EVENT_DECISIONS: tuple[str, ...] = (
    "route", "clarify", "fallback", "blocked", "missing",
)

#: ``intent_example.origin`` vocabulary. ``confirmed`` = learned from a turn the
#: user confirmed; always owner-scoped (SDD 3.6, B-P1-30). ``curated`` = reviewed on
#: the Portal curate screen; ``card`` = from an approved capability card
#: (capability-registry-orchestrator R-3 — opened 2026-10-24, factory slice A-lib).
EXAMPLE_ORIGINS: tuple[str, ...] = ("seed", "generated", "confirmed", "curated", "card")


def _origin_check_upgrade(origins: str) -> str:
    """Re-create ``chk_intent_example_origin`` when it misses an origin.

    ``CREATE TABLE IF NOT EXISTS`` never changes the CHECK of an existing table, so a
    widened :data:`EXAMPLE_ORIGINS` needs this catalog-guarded step: it only DROPs +
    ADDs when the live definition lacks one of the values (two passes ⇒ the second
    is a no-op, and a fresh table already has the full set).
    """
    has_all = " AND ".join(
        f"pg_get_constraintdef(c.oid) LIKE '%''{o}''%'" for o in EXAMPLE_ORIGINS)
    return f"""
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint c
                 WHERE c.conname = 'chk_intent_example_origin'
                   AND c.conrelid = '{TABLE_EXAMPLE}'::regclass AND {has_all}) THEN
                ALTER TABLE {TABLE_EXAMPLE} DROP CONSTRAINT IF EXISTS chk_intent_example_origin;
                ALTER TABLE {TABLE_EXAMPLE} ADD CONSTRAINT chk_intent_example_origin
                    CHECK (origin IN ({origins}));
            END IF;
        END $$
        """


def statements(dim: int) -> tuple[str, ...]:
    """Every DDL statement for the gateway, in dependency order.

    ``dim`` is the embedding dimension (``config_flags.get_embedding_dim()``);
    passing it in keeps this module free of config reads and lets a re-embed to a
    different model be a migration argument rather than an edit here.
    """
    if int(dim) <= 0:
        raise ValueError(f"embedding dim must be positive, got {dim!r}")
    origins = ",".join(f"'{o}'" for o in EXAMPLE_ORIGINS)
    decisions = ",".join(f"'{d}'" for d in EVENT_DECISIONS)
    return (
        "CREATE EXTENSION IF NOT EXISTS vector",
        # ── intent_example: the kNN corpus. Open labels, owner-scoped rows ────
        # `owner_sub IS NULL` = tenant-wide (seeded / promoted); a non-null value
        # means the example only ever helps THAT person, which is what makes
        # "learn from a confirmed turn" safe (SDD 3.6: a single confirmation is a
        # weak signal; promotion to tenant-wide is a periodic job with re-eval).
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_EXAMPLE} (
            id            BIGSERIAL PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            label         TEXT NOT NULL,
            text          TEXT NOT NULL,
            origin        TEXT NOT NULL DEFAULT 'seed'
                CONSTRAINT chk_intent_example_origin CHECK (origin IN ({origins})),
            owner_sub     TEXT,
            source_ref    TEXT,
            confirmed_by  TEXT,
            embedding     vector({int(dim)}),
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # COALESCE in the key so two rows with the same text differ by OWNER:
        # a plain UNIQUE(tenant,label,text) would treat NULL owners as distinct
        # and let the same tenant-wide example be inserted twice.
        _origin_check_upgrade(origins),
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_intent_example ON {TABLE_EXAMPLE} "
        "(tenant_id, COALESCE(owner_sub, ''), label, text)",
        f"CREATE INDEX IF NOT EXISTS idx_intent_example_embedding ON "
        f"{TABLE_EXAMPLE} USING hnsw (embedding vector_cosine_ops) {_HNSW}",
        f"CREATE INDEX IF NOT EXISTS idx_intent_example_label ON "
        f"{TABLE_EXAMPLE} (tenant_id, label)",
        # ── intent_event: every gateway decision (audit + learning + eval) ────
        f"""
        CREATE TABLE IF NOT EXISTS {TABLE_EVENT} (
            id              BIGSERIAL PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            principal_sub   TEXT NOT NULL,
            surface         TEXT NOT NULL,
            turn_id         TEXT NOT NULL,
            text_redacted   TEXT NOT NULL,
            t0_top          JSONB NOT NULL DEFAULT '[]',
            t1              JSONB,
            decision        TEXT NOT NULL
                CONSTRAINT chk_intent_event_decision CHECK (decision IN ({decisions})),
            kind            TEXT,
            target          TEXT,
            plan_hash       TEXT,
            confirmed       BOOLEAN,
            confirmed_label TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_intent_event_tenant_time ON "
        f"{TABLE_EVENT} (tenant_id, created_at DESC)",
        f"CREATE INDEX IF NOT EXISTS idx_intent_event_turn ON "
        f"{TABLE_EVENT} (tenant_id, turn_id)",
    )


def apply_to(conn, dim: int) -> None:
    """Execute :func:`statements` on ``conn`` (used by tests and the eval runner
    until IR-1 lands the migration). Idempotent, so calling it twice is safe."""
    with conn.cursor() as cur:
        for sql in statements(dim):
            cur.execute(sql)
    conn.commit()


__all__ = [
    "EVENT_DECISIONS", "EXAMPLE_ORIGINS", "TABLE_EVENT", "TABLE_EXAMPLE",
    "apply_to", "statements",
]
