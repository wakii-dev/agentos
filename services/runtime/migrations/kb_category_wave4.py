"""Migration: the schema R-30 (AI-suggested category) still needs — ``kb-harness-wave-4``.

**ONE file, ONE owner (T-11, stage 2).** The owner columns R-30 fills
(``kb_category.owner_contact`` / ``owner_department_slug``) were already created by
``kb_governance_wave3`` (T-16 / R-14), so R-30 adds NO column there — the TD-0560 gap
was a missing *route/UI door*, not a missing column (ADR-0079 Decision 5). What is
genuinely new in R-30 is the **suggestion loop**: an LLM proposes a category at ingest,
a human accepts / edits / rejects it, and nothing the model produced is auto-applied
(ADR-0079 Decision 4). The ONE thing that needs persistence for that loop is the
**outcome of each human decision**, so the counter ADR-0079 §Verification / RR-3 calls
for — ``{accepted, edited, rejected}`` — is real data, not a guess: if ``edited`` +
``rejected`` dominate, the suggestion is hurting rather than helping, and that must be
observable.

**Why a tiny append-only table and not a column on ``kb_document``.** The decision is an
EVENT (one per human review of one suggestion), not a property of the document — a
document can be re-suggested after a re-ingest, and the earlier verdict still matters
for the counter. A column would keep only the last verdict and could not answer "how
often does the reviewer override the model". The table is deliberately minimal: tenant,
the slug the model suggested, the slug the human chose (NULL ⇒ rejected outright), the
verdict, actor and time. No document FK — a suggestion can be reviewed at upload time,
before ``document_id`` exists (ADR-0079 Decision 8 / OQ-5 async) — so the row records
WHAT was decided, which is what the counter reads, not which row it was filed against.

**Verdict vocabulary is DATA, in ONE place** (:data:`SUGGESTION_VERDICTS`), restated as
a CHECK so a bad verdict is a 422 in the store, not a 500 from the constraint — the same
posture as every ``*_STATUSES`` tuple in ``kb_feedback_wave``. The counter lane reads
the verdict column; the metric label
``agentos_kb_category_suggestion_total{verdict}`` is bounded by this closed set.

Shape follows ``kb_governance_wave4`` / ``kb_feedback_wave``: :func:`schema_complete` is
a LOCK-FREE catalog probe and :func:`apply_postgres` returns at once when it holds
(``migrations.apply`` runs on EVERY ``Store()`` construction, and a re-issued
``CREATE TABLE`` / ``ALTER`` takes locks even when it changes nothing). Idempotent, safe
on every boot, applies cleanly a second time; self-skips on a database with no KB layer
(no pgvector), exactly as waves 2/3/4 do. RLS mirrors ``kb_category`` — a row is the
caller's own tenant's, writes are confined to it.

**Registration** (this slice does NOT edit ``migrations/__init__.py`` — §2 one owner per
file; the orchestrator adds the line, handoff carries it):
``from .kb_category_wave4 import apply_postgres as _apply_kb_category_wave4_postgres``
then ``_apply_kb_category_wave4_postgres(conn)`` AFTER ``_apply_kb_governance_wave3``
(it references ``kb_category``, created by ``kb_feedback_wave`` and extended by wave 3).
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

#: ``kb_category_suggestion.verdict`` vocabulary (R-30 HITL outcome). Machine keys in
#: English; the Vietnamese labels belong to the FE copy, never to the data. ``accepted``
#: = the human took the model's slug unchanged; ``edited`` = kept a suggestion but chose
#: a DIFFERENT slug; ``rejected`` = filed nothing / cleared it. ``edited`` and
#: ``rejected`` together are the signal the suggestion is not helping (ADR-0079 RR-3).
SUGGESTION_VERDICTS: tuple[str, ...] = ("accepted", "edited", "rejected")

#: Objects this migration creates — also the :func:`schema_complete` probe set.
_TABLE = "kb_category_suggestion"

#: The KB table whose absence means pgvector was never set up ⇒ self-skip (waves 2/3/4).
_KB_BASE = "kb_category"


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _suggestion_ddl() -> list[str]:
    """``kb_category_suggestion`` + verdict CHECK + the counter's read index + RLS.

    ``suggested_slug`` is what the model proposed (always present — the row only
    exists because a suggestion was made); ``chosen_slug`` is what the human filed,
    NULL on ``rejected``. Neither is an FK to ``kb_category``: a suggested slug may be
    one the tenant has since archived, and the counter must still count it. Both are
    restated-validated in the store, not here, so a bad slug is a 422.
    """
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {_TABLE} (
            id             BIGSERIAL PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            document_id    BIGINT,
            suggested_slug TEXT NOT NULL,
            chosen_slug    TEXT,
            verdict        TEXT NOT NULL,
            actor          TEXT NOT NULL,
            model          TEXT,
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        _check(_TABLE, "kb_category_suggestion_verdict_chk",
               f"verdict IN ({_in(SUGGESTION_VERDICTS)})"),
        # A rejection files no slug; everything else must name the chosen one. This is
        # what keeps {accepted, edited} and {rejected} from blurring in the counter.
        _check(_TABLE, "kb_category_suggestion_chosen_chk",
               "(verdict = 'rejected' AND chosen_slug IS NULL) "
               "OR (verdict <> 'rejected' AND chosen_slug IS NOT NULL)"),
        # The counter reads (tenant, verdict); recency for the per-document audit view.
        f"CREATE INDEX IF NOT EXISTS idx_kb_category_suggestion_verdict "
        f"ON {_TABLE} (tenant_id, verdict)",
        f"CREATE INDEX IF NOT EXISTS idx_kb_category_suggestion_doc "
        f"ON {_TABLE} (document_id, created_at DESC) WHERE document_id IS NOT NULL",
    ]


def _rls_ddl() -> list[str]:
    """Same posture as ``kb_category``: a row belongs to one tenant, writes confined."""
    return [
        f"ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY",
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{_TABLE}'
                             AND policyname = 'kb_category_suggestion_tenant') THEN
                CREATE POLICY kb_category_suggestion_tenant ON {_TABLE}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    ]


def _kb_base_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{_KB_BASE}",))
        return cur.fetchone()["r"] is not None


def _check_present(conn: Any) -> bool:
    """Is the table there with BOTH named CHECKs already? (read-only, by name)."""
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{_TABLE}",))
        if cur.fetchone()["r"] is None:
            return False
        cur.execute(
            "SELECT count(*) AS n FROM pg_constraint WHERE contype = 'c' "
            "AND conname = ANY(%s)",
            (["kb_category_suggestion_verdict_chk",
              "kb_category_suggestion_chosen_chk"],))
        return int(cur.fetchone()["n"]) == 2


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact. Complete when the KB layer is absent (nothing to do) or the
    suggestion table exists with both CHECKs.
    """
    if not _kb_base_present(conn):
        return True   # nothing to do on a database without the KB layer
    return _check_present(conn)


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` reading "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply the ``kb-harness-wave-4`` category-suggestion schema. Idempotent."""
    if _schema_complete_safe(conn):
        return
    if not _kb_base_present(conn):
        logger.warning("kb_category_wave4: kb_category missing (pgvector unavailable) "
                       "— category-suggestion counter skipped")
        return
    with conn.cursor() as cur:
        for ddl in (*_suggestion_ddl(), *_rls_ddl()):
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_category_wave4: kb_category_suggestion counter ready (R-30 HITL)")


__all__ = ["SUGGESTION_VERDICTS", "apply_postgres", "schema_complete"]
