"""Migration: ``kb_shorthand`` — the chat-shorthand dictionary as DATA (D-4).

B 2026-10-15: employee questions come in every shape (GenZ/Alpha spelling,
abbreviations, no diacritics, mistypings), so the normalisation dictionary must be
**admin-editable data with a human review step**, not a constant that needs a
deploy. This creates the table, its uniqueness rule and its RLS policy, then seeds
it from :data:`services.runtime.ai.kb_query_norm.SHORTHAND` — the SAME dict the
runtime falls back to when the DB is unavailable, so stored dictionary and code
fallback cannot drift (the pattern ``guard_tables`` → ``policy_store`` already
uses for the guard policy).

Harness components: **Context** (ground the question in wording the corpus
actually uses) + **Governance** (a mined term is ``proposed`` until a human
promotes it).

Shape notes that outlive this file:

* ``tenant_id IS NULL`` is the SHARED dictionary (what the seed writes). A row with
  the same ``term`` and a concrete ``tenant_id`` OVERRIDES it for that tenant only
  — hence the uniqueness is on ``(coalesce(tenant_id,''), term)``, which is also
  what every writer's ``ON CONFLICT`` infers.
* ``status`` ∈ ``active`` (applied to questions) / ``proposed`` (mined, waiting for
  a human) / ``rejected`` (a decision that must STICK — mining anti-joins the whole
  table, so a rejected token is never suggested again). ``source`` records where
  the row came from (``seed`` / ``mined`` / ``admin``).
* ``kb_shorthand_active_expansion_chk`` is the fail-loud invariant: an ``active``
  row MUST carry a non-empty expansion, otherwise the normaliser would silently
  delete the matched word from the question. A ``proposed`` row is exactly the
  opposite — empty on purpose, because guessing what "ksk" means is the human's
  decision.
* Idempotent throughout (``IF NOT EXISTS`` / catalog-guarded CHECK / ``ON CONFLICT
  DO NOTHING`` seed), so it runs on every boot and NEVER overwrites an admin edit
  or resurrects a rejected term.
* No FK to the KB layer, so the table is created even on a DB where pgvector (and
  therefore the KB schema) is absent; the mining query is the only part that needs
  ``kb_chunk``/``kb_unanswered`` and it runs on demand, not here.

RLS mirrors ``kb_scope`` (the other table where NULL tenant means "shared"):
readable by every tenant, writable only for the caller's own tenant. ENABLED not
FORCED — same posture as the rest of the KB schema, where the application role
owns the tables and the policy is defence in depth.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# ── vocabulary (v3: owned HERE, spec ``kb-v2-port`` T-2) ──────────────────────
# In v2 these tuples lived in ``ai/kb_shorthand_store.py`` and this migration imported
# them. v3 ports the store later (T-13), and a migration must not import a module that
# does not exist yet, so the vocabulary moves to the schema that enforces it: the store
# MUST import these names from here, never re-spell them (values unchanged from v2).

#: ``kb_shorthand.status``: ``active`` (applied) · ``proposed`` (mined, waits for a
#: human) · ``rejected`` (a decision that must STICK — mining never re-suggests it).
STATUSES = ("active", "proposed", "rejected")
#: ``kb_shorthand.source``: where the row came from.
SOURCES = ("seed", "mined", "admin")
#: ``kb_shorthand.kind`` (R-8): ``abbreviation`` REPLACES the matched word; ``synonym``
#: ADDS wording to the retrieval query. The CHECK is owned by ``kb_feedback_wave``.
KIND_ABBREVIATION = "abbreviation"
KIND_SYNONYM = "synonym"
KINDS = (KIND_ABBREVIATION, KIND_SYNONYM)
DEFAULT_KIND = KIND_ABBREVIATION


def _in(values: tuple[str, ...]) -> str:
    """SQL ``IN (...)`` list from FIXED vocabulary constants (never user input)."""
    return ", ".join(f"'{v}'" for v in values)


def _table_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_shorthand (
            id         BIGSERIAL PRIMARY KEY,
            tenant_id  TEXT,
            term       TEXT NOT NULL,
            expansion  TEXT NOT NULL DEFAULT '',
            kind       TEXT NOT NULL DEFAULT '{DEFAULT_KIND}',
            status     TEXT NOT NULL DEFAULT 'proposed'
                       CHECK (status IN ({_in(STATUSES)})),
            source     TEXT NOT NULL DEFAULT 'admin'
                       CHECK (source IN ({_in(SOURCES)})),
            note       TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT kb_shorthand_term_chk CHECK (btrim(term) <> '')
        )
        """,
        # ``kind`` (R-8) must exist BEFORE :func:`_seed` runs, and this module is
        # applied BEFORE ``kb_feedback_wave`` (which owns the column's CHECK and
        # its index) — so on a DB created by an earlier version the column is added
        # here. Idempotent and deliberately WITHOUT a CHECK: one constraint, owned
        # by one migration, so the two can never disagree about the vocabulary.
        f"ALTER TABLE kb_shorthand ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL "
        f"DEFAULT '{DEFAULT_KIND}'",
        # One row per (tenant, term) incl. the NULL "shared" rows. This exact
        # expression is what every writer's ON CONFLICT target infers.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_shorthand_term "
        "ON kb_shorthand (coalesce(tenant_id, ''), term)",
        # The read path (status='active' + tenant-or-shared) and the admin review
        # list (status filter) both start here.
        "CREATE INDEX IF NOT EXISTS idx_kb_shorthand_status "
        "ON kb_shorthand (status, coalesce(tenant_id, ''))",
        # Fail-loud: an ACTIVE row with no expansion would erase the matched word.
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint
                           WHERE conname = 'kb_shorthand_active_expansion_chk') THEN
                ALTER TABLE kb_shorthand
                    ADD CONSTRAINT kb_shorthand_active_expansion_chk
                    CHECK (status <> 'active' OR btrim(expansion) <> '');
            END IF;
        END $$
        """,
    ]


def _rls_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_shorthand ENABLE ROW LEVEL SECURITY",
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = 'kb_shorthand'
                             AND policyname = 'kb_shorthand_tenant') THEN
                CREATE POLICY kb_shorthand_tenant ON kb_shorthand
                    USING (tenant_id IS NULL
                           OR tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    ]


def _seed(conn: Any) -> int:
    """Seed the SHARED dictionary from the in-code fallback. Idempotent.

    Both kinds (R-8): :data:`~services.runtime.ai.kb_query_norm.SHORTHAND` as
    ``abbreviation`` (replaces the matched word) and
    :data:`~services.runtime.ai.kb_query_norm.SYNONYMS` as ``synonym`` (added to
    the retrieval query). The ``kind`` is written EXPLICITLY rather than left to
    the column default — a synonym stored as an abbreviation would silently
    REPLACE the employee's wording instead of widening the search, which is the
    one failure this column exists to prevent.

    ``ON CONFLICT DO NOTHING`` on purpose: a re-run must not revive a term an admin
    rejected, nor overwrite an expansion they corrected. Returns the number of rows
    actually inserted (0 on every boot after the first).
    """
    from services.runtime.ai import kb_query_norm

    # v3: ``kb_query_norm.SYNONYMS`` arrives with the dictionary port (T-13); until then
    # only the abbreviations are seeded. Not a silent loss: the seed is ON CONFLICT DO
    # NOTHING and runs on every boot, so the first boot after T-13 seeds the synonyms.
    synonyms = getattr(kb_query_norm, "SYNONYMS", None)
    if synonyms is None:
        logger.warning("kb_shorthand: kb_query_norm.SYNONYMS not present — synonym seed "
                       "deferred until it is (kb-v2-port T-13)")
    tables = ((kb_query_norm.SHORTHAND, KIND_ABBREVIATION),
              (synonyms or {}, KIND_SYNONYM))
    inserted = 0
    with conn.cursor() as cur:
        for table, kind in tables:
            for term, expansion in sorted(table.items()):
                cur.execute(
                    "INSERT INTO kb_shorthand "
                    "(tenant_id, term, expansion, kind, status, source, created_by) "
                    "VALUES (NULL, %s, %s, %s, 'active', 'seed', 'migration') "
                    "ON CONFLICT (coalesce(tenant_id, ''), term) DO NOTHING",
                    (term.strip().lower(), expansion, kind),
                )
                inserted += int(cur.rowcount or 0)
    conn.commit()
    return inserted


def apply_postgres(conn: Any) -> None:
    """Create + seed ``kb_shorthand``. Idempotent — safe on every boot."""
    with conn.cursor() as cur:
        for ddl in (*_table_ddl(), *_rls_ddl()):
            cur.execute(ddl)
    conn.commit()
    inserted = _seed(conn)
    if inserted:
        logger.info("kb_shorthand: seeded %d shared term(s) from the code dictionary",
                    inserted)


__all__ = ["DEFAULT_KIND", "KINDS", "KIND_ABBREVIATION", "KIND_SYNONYM", "SOURCES",
           "STATUSES", "apply_postgres"]
