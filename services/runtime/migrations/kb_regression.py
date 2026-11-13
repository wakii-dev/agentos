"""Migration: the tenant's KB regression set + its replay runs (spec kb-learning-loop R-3).

**Why.** A real question Tím could not answer is the best test the platform will ever
get. The KB admin (``kb.admin``, OQ-1) marks a ``kb_unanswered`` row as a *case* with
what SHOULD happen (answer from document X / ask back / refuse correctly); a nightly job
replays every active case through the real chat door and records pass/fail per case,
so a fix that turns a red case green is recorded and a regression is seen the next
morning. Logic: :mod:`services.runtime.knowledge.kb_regression_store` (data) and
:mod:`services.runtime.knowledge.kb_regression_replay` (the run).

Shape notes that outlive this file:

* ``kb_regression_case.question_redacted`` holds the REDACTED question only (OQ-2): it is
  copied from ``kb_unanswered.question_redacted`` and passed through the turn redactor
  once more at mark time. It never leaves the tenant and never goes into the repo.
* ``status`` ∈ :data:`CASE_STATUSES` — ``retired`` is the soft delete (kept until the admin
  retires it, OQ-2); a source row can back at most ONE active case.
* ``source_group`` / ``category_id`` are SNAPSHOTS of the backlog row at mark time (cause
  group for "pass rate by group"; category for the department read scope), so a case
  keeps its group after the backlog row is resolved.
* One ``nightly`` run per ``(tenant, day)`` (partial unique index) — the daily job is
  idempotent; ``manual`` runs (Portal "chạy ngay") are not limited.
* ``kb_regression_result`` is one row per ``(run, case)``: verdict, tier, cited document
  ids, pass/fail and the deterministic reason. No answer text is stored.

Idempotent (``IF NOT EXISTS`` / catalog-guarded CHECKs + policies); :func:`schema_complete`
is a lock-free probe so the every-boot run is a no-op; self-skips without the KB layer
(no pgvector). RLS posture = ``kb_tenant_vocabulary``: ENABLE (not FORCE), a row belongs
to one tenant.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

CASES, RUNS, RESULTS = "kb_regression_case", "kb_regression_run", "kb_regression_result"
TABLES: tuple[str, ...] = (CASES, RUNS, RESULTS)
#: What the admin expects the chatbot to do with the question (R-3).
EXPECTED_KINDS: tuple[str, ...] = ("answer_from_document", "ask_back", "refuse_correctly")
CASE_STATUSES: tuple[str, ...] = ("active", "retired")
RUN_TRIGGERS: tuple[str, ...] = ("nightly", "manual")
RUN_STATUSES: tuple[str, ...] = ("queued", "running", "completed", "stopped", "failed")
RESULT_OUTCOMES: tuple[str, ...] = ("pass", "fail", "error")
_CHECKS: tuple[tuple[str, str, str], ...] = (
    (CASES, "kb_regression_case_kind_chk", f"expected_kind IN ({_in(EXPECTED_KINDS)})"),
    (CASES, "kb_regression_case_status_chk", f"status IN ({_in(CASE_STATUSES)})"),
    (RUNS, "kb_regression_run_trigger_chk", f"trigger IN ({_in(RUN_TRIGGERS)})"),
    (RUNS, "kb_regression_run_status_chk", f"status IN ({_in(RUN_STATUSES)})"),
    (RESULTS, "kb_regression_result_outcome_chk", f"outcome IN ({_in(RESULT_OUTCOMES)})"),
    (RESULTS, "kb_regression_result_kind_chk", f"expected_kind IN ({_in(EXPECTED_KINDS)})"),
)
_KB_BASE = "kb_document"


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _policy(table: str) -> str:
    return f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """


def _ddl() -> list[str]:
    stmts = [
        f"""
        CREATE TABLE IF NOT EXISTS {CASES} (
            id                   BIGSERIAL PRIMARY KEY,
            tenant_id            TEXT NOT NULL,
            question_redacted    TEXT NOT NULL,
            expected_kind        TEXT NOT NULL,
            expected_document_id BIGINT REFERENCES kb_document(id),
            source_unanswered_id BIGINT REFERENCES kb_unanswered(id) ON DELETE SET NULL,
            source_group         TEXT,
            category_id          BIGINT,
            status               TEXT NOT NULL DEFAULT 'active',
            created_by           TEXT NOT NULL,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            retired_by           TEXT,
            retired_at           TIMESTAMPTZ,
            CONSTRAINT kb_regression_case_question_chk CHECK (btrim(question_redacted) <> '')
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_regression_case_source ON {CASES} "
        f"(tenant_id, source_unanswered_id) "
        f"WHERE status = 'active' AND source_unanswered_id IS NOT NULL",
        f"CREATE INDEX IF NOT EXISTS idx_kb_regression_case_list ON {CASES} "
        f"(tenant_id, status, id DESC)",
        f"""
        CREATE TABLE IF NOT EXISTS {RUNS} (
            id            BIGSERIAL PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            trigger       TEXT NOT NULL,
            day           DATE,
            status        TEXT NOT NULL DEFAULT 'queued',
            case_cap      INTEGER NOT NULL,
            case_count    INTEGER NOT NULL DEFAULT 0,
            passed        INTEGER NOT NULL DEFAULT 0,
            failed        INTEGER NOT NULL DEFAULT 0,
            errored       INTEGER NOT NULL DEFAULT 0,
            stop_reason   TEXT,
            requested_by  TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            started_at    TIMESTAMPTZ,
            finished_at   TIMESTAMPTZ
        )
        """,
        f"CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_regression_run_nightly ON {RUNS} "
        f"(tenant_id, day) WHERE trigger = 'nightly'",
        f"CREATE INDEX IF NOT EXISTS idx_kb_regression_run_list ON {RUNS} (tenant_id, id DESC)",
        f"""
        CREATE TABLE IF NOT EXISTS {RESULTS} (
            id                 BIGSERIAL PRIMARY KEY,
            run_id             BIGINT NOT NULL REFERENCES {RUNS}(id),
            tenant_id          TEXT NOT NULL,
            case_id            BIGINT NOT NULL REFERENCES {CASES}(id),
            expected_kind      TEXT NOT NULL,
            outcome            TEXT NOT NULL,
            passed             BOOLEAN NOT NULL,
            verdict            TEXT,
            tier               TEXT,
            cited_document_ids BIGINT[] NOT NULL DEFAULT '{{}}',
            reason             TEXT NOT NULL,
            diagnosis_group    TEXT,
            latency_ms         INTEGER,
            created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (run_id, case_id)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_kb_regression_result_case ON {RESULTS} "
        f"(tenant_id, case_id, run_id DESC)",
    ]
    stmts += [_check(table, name, expr) for table, name, expr in _CHECKS]
    for table in TABLES:
        stmts += [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", _policy(table)]
    return stmts


def _present(conn: Any, regclass: str) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT to_regclass(%s) AS r", (f"public.{regclass}",))
        return cur.fetchone()["r"] is not None


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or the 3 tables + every CHECK + RLS policy exist."""
    if not _present(conn, _KB_BASE):
        return True
    if not all(_present(conn, t) for t in TABLES):
        return False
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM pg_constraint WHERE conname = ANY(%s)) "
            "     + (SELECT count(*) FROM pg_policies WHERE policyname = ANY(%s)) AS n",
            ([c[1] for c in _CHECKS], [f"{t}_tenant" for t in TABLES]))
        return int(cur.fetchone()["n"]) == len(_CHECKS) + len(TABLES)


def apply_postgres(conn: Any) -> None:
    """Create the regression case / run / result tables (+ CHECKs, indexes, RLS)."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_regression: tables ready (kb-learning-loop R-3)")


__all__ = ["CASE_STATUSES", "EXPECTED_KINDS", "RESULT_OUTCOMES", "RUN_STATUSES",
           "RUN_TRIGGERS", "TABLES", "apply_postgres", "schema_complete"]
