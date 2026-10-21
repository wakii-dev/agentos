"""Migration: ONE idempotent schema change set for ``docs/specs/kb-harness-wave-4.html``.

**ONE file, ONE owner per stage** — the governance-schema half of wave 4 lands here so
no slice adds a second migration (spec §Tasks, §2 "one owner per file"). **T-4
(stage 1)** the document-lifecycle journal — the only change this file owns today:
``kb_gate_log.decision`` is widened to admit the verbs a *document* lifecycle produces,
so :func:`services.runtime.knowledge.faq_store.log_gate` (the ONE journal writer) can
record ``subject_kind='document'`` rows for create / edit / archive / restore /
supersede / re-ingest / OCR-approve / category-change (R-22, Q28's eight verbs).

**Why only the ``decision`` CHECK, and NOTHING else (R-22).**

* ``kb_gate_log.subject_kind`` already admits ``'document'`` — ``knowledge_policy_kb``
  widened it to :data:`~.knowledge_policy_kb.GATE_SUBJECT_KINDS` = ``('faq', 'fact',
  'document')`` (v7), and ``routes_kb_ocr`` already writes one such row. So the subject
  vocabulary needs no touch.
* **No new column on ``kb_document``.** The spec forbids ``created_by`` /
  ``updated_by`` columns there: they would become a SECOND source of truth for "who
  touched this document", contradicting R-12's one-journal rule and the append-only
  ``kb_gate_log`` that already answers *which step, which role, which person, when*.
  The actor rides on the existing ``kb_gate_log.actor`` / ``actor_role`` columns.
* The only vocabulary that is too NARROW for a document lifecycle is
  ``kb_gate_log.decision``: today it is :data:`~.kb_quality_wave2.WAVE2_GATE_DECISIONS`
  (the FAQ-oriented set). A document being first released (``created``) or re-run
  through ingest (``reingested``) or having its category changed (``recategorized``)
  has no FAQ verb that fits, and forcing one would be a lie in the metric label
  ``agentos_kb_gate_decision_total{decision}``. Three new verbs are added; the other
  five document actions reuse verbs that already mean exactly the right thing
  (``superseded``, ``retracted``, ``restored``, ``published``, ``rejected``).

**Vocabulary is DATA, mapped in ONE place.** The verb→``(decision, reason_code)`` map
lives in :data:`services.runtime.knowledge.doc_lifecycle_journal.DOC_LIFECYCLE_GATE`
(the T-4 owner module, mirroring ``doc_ingest.OCR_REVIEW_GATE``). This migration owns
the ``decision`` half of that map (:data:`DOC_LIFECYCLE_DECISIONS`) and
:func:`apply_postgres` fails loud if the live CHECK is narrower than it.

**v3 port (spec ``kb-v2-port`` T-2 / R-26 — one final writer per widened CHECK).**
v2 DROPped and re-ADDed ``kb_gate_log_decision_chk`` here. In v3 its ONE writer,
``kb_feedback_wave``, writes the final vocabulary (``_kb_vocab.GATE_DECISIONS_WITH_DELETE``,
which includes :data:`DOC_LIFECYCLE_DECISIONS`), so this module writes NO DDL: it keeps
its constants (``WAVE4_GATE_DECISIONS`` — v2 import surface) and VERIFIES on every boot,
lock-free, that the live CHECK admits the three verbs, failing LOUD otherwise — a
narrowed CHECK would make ``faq_store.log_gate`` raise on the first document event.
"""
from __future__ import annotations

import logging
from typing import Any

from ._kb_vocab import DOC_LIFECYCLE_DECISIONS, WAVE4_GATE_DECISIONS, constraint_admits

logger = logging.getLogger(__name__)

# ``DOC_LIFECYCLE_DECISIONS`` (R-22, Q28): ``created`` — a document first reaching
# ``ready``; ``reingested`` — re-run through ingest; ``recategorized`` — its
# ``category_id`` changed (re-scopes approval chain + owner contact, R-13/R-14). The
# other five Q28 verbs reuse existing decisions (archive→``retracted``,
# restore→``restored``, supersede→``superseded``, OCR approve/reject →
# ``published``/``rejected``); see ``doc_lifecycle_journal.DOC_LIFECYCLE_GATE``.
# ``WAVE4_GATE_DECISIONS`` = wave-2 decisions + these three. Both live in ``_kb_vocab``.

#: The named CHECK whose vocabulary this wave depends on (written by kb_feedback_wave).
_DECISION_CHECK = "kb_gate_log_decision_chk"

#: Tables this migration depends on. Absent ⇒ the KB layer was never created on this
#: database (no pgvector) ⇒ nothing to verify, as in waves 2/3.
_TABLES: tuple[str, ...] = ("kb_gate_log",)


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _tables_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL",
                    (list(_TABLES),))
        return int(cur.fetchone()["n"]) == len(_TABLES)


def _check_admits_new_verbs(conn: Any) -> bool:
    """Does the live ``kb_gate_log_decision_chk`` admit every new verb? (by DEFINITION)"""
    return not constraint_admits(conn, _DECISION_CHECK, DOC_LIFECYCLE_DECISIONS)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact. Complete when either the KB layer is absent (nothing to do)
    or the live ``decision`` CHECK already admits every verb in
    :data:`DOC_LIFECYCLE_DECISIONS`.
    """
    if not _tables_present(conn):
        return True   # nothing to do on a database without the KB layer
    return _check_admits_new_verbs(conn)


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
    """Verify the document-lifecycle verbs are admitted. Lock-free; writes nothing.

    Raises ``RuntimeError`` (fail-loud, never a silent journal loss) when the KB layer
    is present but the single writer's CHECK does not admit them.
    """
    if _schema_complete_safe(conn):
        return
    missing = constraint_admits(conn, _DECISION_CHECK, DOC_LIFECYCLE_DECISIONS)
    raise RuntimeError(
        f"kb_governance_wave4: {_DECISION_CHECK} does not admit {missing} — its one "
        "writer is kb_feedback_wave (_kb_vocab.FINAL_CHECKS); a narrower definition "
        "would make faq_store.log_gate reject document-lifecycle events (R-22)")


__all__ = ["DOC_LIFECYCLE_DECISIONS", "WAVE4_GATE_DECISIONS", "apply_postgres",
           "schema_complete"]
