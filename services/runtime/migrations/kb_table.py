"""Migration: the TABLE knowledge layer — R-1 / T-5 of ``docs/specs/kb-harness-wave-3.html``.

What this creates, and why it is a third layer rather than more ``kb_fact``
-------------------------------------------------------------------------
``kb_fact`` is attribute→value, ONE dimension (D-19). The question this wave exists
to answer is ``rate(cấp, kỳ hạn, nhóm)`` — three dimensions, read out of an annex
grid in doc 227 — and modelling that as facts means either one fact per cell with the
coordinates buried in a string attribute, or a join the answer path cannot express.
So tables get their own pair:

* ``kb_table`` — one row per grid: its axes (``axes`` JSONB, the declared dimensions),
  what it measures (``measure`` / ``unit``), its lineage (``section_id`` → ``kb_section``
  → ``kb_document``, exactly the shape ``kb_fact`` uses), and its ``status``.
* ``kb_table_row`` — one row per exploded cell: ``keys`` (the coordinate), ``keys_folded``
  (the same coordinate accent-folded, so a lookup typed without diacritics matches),
  ``value_text`` **verbatim** — the verifier compares against THIS, never a
  re-rendered number — ``value_num`` when it parses, and ``evidence_span``.

``kb_fact`` is NOT touched: a one-dimension attribute stays a fact, a ≥2-dimension
grid becomes a table. No column is added to, or removed from, the fact layer.

Scope / tenant is the EXISTING path, widened by one value
--------------------------------------------------------
R-1 requires tenant and scope to work "y như ``kb_fact``", so this does NOT mint a
``kb_table_scope`` side table: applicability rows go in ``kb_applicability`` with
``subject_kind='table'``, and reads span the caller's visible tenant set via
:func:`knowledge.tenant_scope.visible_tenants` (see
``knowledge/table_verify.served_rows``). The only schema consequence is that
``kb_applicability.subject_kind``'s vocabulary has to admit ``table``. That CHECK was
created inline inside ``CREATE TABLE IF NOT EXISTS`` (auto-named
``kb_applicability_subject_kind_check``, verified on the live schema: ``CHECK
(subject_kind = ANY (ARRAY['document','faq','fact'])))``), which that statement can
never revisit and :func:`_check` can never widen — so it is REPLACED by a named
``kb_applicability_subject_kind_chk``, the same drop-then-add
:mod:`.kb_feedback_wave` uses on the three FAQ vocabularies. Being a replacement, this
module must be ``kb_applicability``'s FINAL writer; it is registered after the other
KB modules for that reason.

Status vocabulary, soft-delete, and who publishes
-------------------------------------------------
``candidate | published | quarantined | archived`` — :data:`TABLE_STATUSES` (ONE
vocabulary; v3 declares it here and ``knowledge.table_verify`` imports it).
``archived`` is the soft-delete — a table is never
hard-DELETEd (rules §5.3). ``kb_table_row`` DOES cascade on its table's delete,
because rows are DERIVED data that every re-ingest rebuilds wholesale; the unit that
is soft-deleted is the table.

OQ-5: a table that passes the gate is auto-published (there is no human edit
round-trip for a grid), so there is deliberately no ``published_by`` / ``published_at``
pair as ``kb_fact`` has — the publisher is the deterministic gate, and
``quarantine_reason`` is what a human acts on. Nothing serves from a non-``published``
row, and in this task nothing reaches ``published`` at all: the gate runs report-only
until the ``fill_empty`` flip lands (T-10) — see the ``table_verify`` module docstring.

Shape notes that outlive this file
----------------------------------
* Standalone-with-a-guard, like ``knowledge_policy_kb.apply_postgres``: the whole
  module needs ``kb_section`` + ``kb_applicability``, which only exist where the KB
  layer was installed (pgvector present). Absent ⇒ skip with a warning, never fail.
* :func:`schema_complete` is a LOCK-FREE catalog probe and :func:`apply_postgres`
  returns immediately when satisfied. Not an optimisation: ``migrations.apply`` runs on
  every ``Store()`` construction and re-issuing idempotent DDL still takes
  AccessExclusiveLock — the pattern that once stalled a live KB turn for
  ``lock_timeout``. The probe enumerates exactly what this module creates (tables,
  named CHECKs, indexes) and asserts the stale inline CHECK is GONE, so unlike a
  version stamp it cannot report "complete" for a database missing any of it.
* Idempotent throughout (``CREATE … IF NOT EXISTS`` / ``DROP CONSTRAINT IF EXISTS``
  before a catalog-guarded ADD / ``CREATE INDEX IF NOT EXISTS``), so it is safe on
  every boot and applying it twice changes nothing.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

# ── vocabulary (v3: owned HERE, spec ``kb-v2-port`` T-2) ──────────────────────
# v2 declared these in ``knowledge/table_verify.py`` (the gate that decides them) and
# this migration imported them. v3 ports ``table_verify`` later (T-7) and a migration
# must not import a module that does not exist yet, so the ONE vocabulary moves to the
# schema that enforces it; ``table_verify`` MUST import these names from here (values
# unchanged from v2), never re-spell them.

#: ``kb_table.status``. ``archived`` is the soft-delete (rules §5.3).
TABLE_STATUSES = ("candidate", "published", "quarantined", "archived")
#: ``kb_table.quarantine_reason`` — bounded machine reasons, ordered by how much each
#: tells an operator (admin worklist + Prometheus label, never free text).
QUARANTINE_REASONS = ("duplicate_run", "noise_token", "cell_not_in_source",
                      "measure_not_numeric")

#: ``kb_applicability.subject_kind`` after this wave. ``table`` is the ONLY addition;
#: the first three are what ``knowledge_policy_kb_tables`` created inline.
APPLICABILITY_SUBJECT_KINDS = ("document", "faq", "fact", "table")

#: The auto-named inline CHECK this module replaces. Named here (not inlined in the
#: DDL list) because :func:`schema_complete` must assert it is gone — a database that
#: still carries it rejects every ``subject_kind='table'`` row forever.
_STALE_APPLICABILITY_CHK = "kb_applicability_subject_kind_check"

#: Tables this module creates — also the :func:`schema_complete` probe list.
_EXPECTED_TABLES = ("kb_table", "kb_table_row")

#: Named CHECKs this module installs (the replacement included).
_EXPECTED_CONSTRAINTS = (
    "kb_applicability_subject_kind_chk", "kb_table_status_chk",
    "kb_table_quarantine_reason_chk", "kb_table_key_chk",
    "kb_table_row_value_text_chk",
)

#: Indexes this module installs, including the two from the spec DDL.
_EXPECTED_INDEXES = (
    "kb_table_row_keys_gin", "kb_table_tenant_key", "idx_kb_table_status",
    "idx_kb_table_section", "idx_kb_table_row_table",
)

#: The KB tables this module depends on. Absent ⇒ pgvector unavailable, the KB layer
#: was skipped, and so is this module.
_KB_TABLES = ("kb_section", "kb_applicability")

#: Tables that get the uniform per-tenant RLS policy, the same statement shape
#: ``knowledge_policy_kb_tables.RLS_TABLES`` applies to ``kb_fact``.
_RLS_TABLES = _EXPECTED_TABLES


# ── statement lists ──────────────────────────────────────────────────────────


def _applicability_ddl() -> list[str]:
    """Widen ``kb_applicability.subject_kind`` to admit ``table``.

    Drop-then-add, because the live constraint is the auto-named inline one. Guarded
    by the ``schema_complete`` gate above, so it runs once per database.
    """
    return [
        f"ALTER TABLE kb_applicability DROP CONSTRAINT IF EXISTS {_STALE_APPLICABILITY_CHK}",
        _check("kb_applicability", "kb_applicability_subject_kind_chk",
               f"subject_kind IN ({_in(APPLICABILITY_SUBJECT_KINDS)})"),
    ]


def _table_ddl() -> list[str]:
    """``kb_table`` + its vocabulary + the uniqueness and lookup indexes."""
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_table (
            id                BIGSERIAL PRIMARY KEY,
            tenant_id         TEXT NOT NULL,
            section_id        BIGINT REFERENCES kb_section(id),
            table_key         TEXT NOT NULL,
            title             TEXT NOT NULL,
            measure           TEXT,
            unit              TEXT,
            axes              JSONB NOT NULL DEFAULT '[]',
            row_count         INT NOT NULL DEFAULT 0,
            status            TEXT NOT NULL DEFAULT 'candidate',
            quarantine_reason TEXT,
            source_hash       TEXT NOT NULL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # ONE vocabulary (declared above, imported by table_verify) and
        # enforced by Postgres here, so no route or re-ingest path can write a status
        # the gate cannot produce.
        _check("kb_table", "kb_table_status_chk", f"status IN ({_in(TABLE_STATUSES)})"),
        # A reason is required exactly when the row is quarantined, and must be one of
        # the gate's rules — the pairing that makes the admin worklist answerable
        # ("why?" always has an answer) and keeps free text out of the column.
        _check("kb_table", "kb_table_quarantine_reason_chk",
               "(status = 'quarantined') = (quarantine_reason IS NOT NULL) AND "
               f"(quarantine_reason IS NULL OR quarantine_reason IN ({_in(QUARANTINE_REASONS)}))"),
        # ``table_key`` is folded DATA, never a use-case name (§3.2): lower-case,
        # accent-free, no spaces. Enforced so a Vietnamese title cannot be pasted in
        # and make the unique index case- and diacritic-sensitive.
        _check("kb_table", "kb_table_key_chk",
               "table_key ~ '^[a-z0-9]+([._-][a-z0-9]+)*$'"),
        # Spec §1.2: one table per (tenant, key, section). ``section_id`` is nullable,
        # so this is the NULL-safe form — a plain UNIQUE would let unlimited duplicate
        # rows accumulate for a table whose section pointer was degraded (R-23).
        "CREATE UNIQUE INDEX IF NOT EXISTS kb_table_tenant_key "
        "ON kb_table (tenant_id, table_key, COALESCE(section_id, 0))",
        # The HITL worklist ("what is quarantined for my tenant") and the serving read.
        "CREATE INDEX IF NOT EXISTS idx_kb_table_status ON kb_table (tenant_id, status)",
        # Re-ingest reads "every table of this document" through the section lineage.
        "CREATE INDEX IF NOT EXISTS idx_kb_table_section "
        "ON kb_table (section_id) WHERE section_id IS NOT NULL",
    ]


def _table_row_ddl() -> list[str]:
    """``kb_table_row`` + the coordinate index the row lookup needs."""
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_table_row (
            id            BIGSERIAL PRIMARY KEY,
            table_id      BIGINT NOT NULL REFERENCES kb_table(id) ON DELETE CASCADE,
            tenant_id     TEXT NOT NULL,
            keys          JSONB NOT NULL,
            keys_folded   JSONB NOT NULL,
            value_text    TEXT NOT NULL,
            value_num     NUMERIC,
            evidence_span TEXT NOT NULL,
            row_ord       INT NOT NULL
        )
        """,
        # A row with no value is not data, it is a parse artefact: the verifier
        # compares the answer against ``value_text``, so an empty one could only ever
        # ground nothing while still occupying a lookup hit.
        _check("kb_table_row", "kb_table_row_value_text_chk", "btrim(value_text) <> ''"),
        # Spec §1.2: the coordinate lookup. ``jsonb_path_ops`` is the narrower, faster
        # GIN opclass and is sufficient because every query is containment
        # (``keys_folded @> '{"cap":"4"}'``), never key-existence.
        "CREATE INDEX IF NOT EXISTS kb_table_row_keys_gin "
        "ON kb_table_row USING gin (keys_folded jsonb_path_ops)",
        # Replace-wholesale on re-ingest deletes by table_id, and the serving read
        # joins on it.
        "CREATE INDEX IF NOT EXISTS idx_kb_table_row_table "
        "ON kb_table_row (table_id, row_ord)",
    ]


def _rls_ddl() -> list[str]:
    """Per-tenant RLS, the same uniform policy shape ``kb_fact`` carries.

    Not a second authorisation layer: the read path already filters by the caller's
    visible tenant set in SQL. This is the floor under it — a query that forgets the
    predicate returns nothing instead of another tenant's rate table.
    """
    ddl: list[str] = []
    for table in _RLS_TABLES:
        ddl += [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """]
    return ddl


# ── gate + entry point ───────────────────────────────────────────────────────


def _kb_base_present(conn: Any) -> bool:
    """Are the KB tables this module depends on there at all?"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
            "WHERE to_regclass('public.' || t.name) IS NOT NULL",
            (list(_KB_TABLES),),
        )
        row = cur.fetchone()
    found = int(row["n"] if isinstance(row, dict) else row[0])
    return found == len(_KB_TABLES)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact — it enumerates every table, named CHECK and index the module
    produces AND asserts the stale inline ``kb_applicability`` CHECK is gone, so it
    cannot report "complete" for a database that would still reject a
    ``subject_kind='table'`` row.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM unnest(%(tables)s::text[]) t(name)"
            "   WHERE to_regclass('public.' || t.name) IS NOT NULL) AS tables,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE contype = 'c' AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM pg_constraint WHERE conname = %(stale)s) AS stale,"
            " (SELECT count(*) FROM pg_indexes"
            "   WHERE schemaname = 'public' AND indexname = ANY(%(idx)s)) AS idx",
            {"tables": list(_EXPECTED_TABLES), "cons": list(_EXPECTED_CONSTRAINTS),
             "stale": _STALE_APPLICABILITY_CHK, "idx": list(_EXPECTED_INDEXES)},
        )
        row = cur.fetchone()
    get = (lambda k, i: row[k]) if isinstance(row, dict) else (lambda k, i: row[i])
    return (get("tables", 0) == len(_EXPECTED_TABLES)
            and get("cons", 1) == len(_EXPECTED_CONSTRAINTS)
            and get("stale", 2) == 0
            and get("idx", 3) == len(_EXPECTED_INDEXES))


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` that reads "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply the ``kb_table`` layer. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    if not _kb_base_present(conn):
        logger.warning(
            "kb_table: %s missing (pgvector unavailable, KB layer skipped) — "
            "kb_table/kb_table_row not created", ", ".join(_KB_TABLES))
        return
    with conn.cursor() as cur:
        for ddl in (*_applicability_ddl(), *_table_ddl(), *_table_row_ddl(),
                    *_rls_ddl()):
            cur.execute(ddl)
    conn.commit()


__all__ = [
    "APPLICABILITY_SUBJECT_KINDS", "QUARANTINE_REASONS", "TABLE_STATUSES",
    "apply_postgres", "schema_complete"]
