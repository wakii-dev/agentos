"""Migration: FAQ soft-delete vocabulary for ``docs/specs/kb-harness-wave-4.html``.

**T-13 (R-32) — the ONLY change this file owns.** B Q15: deleting an FAQ is a
SOFT-delete that keeps the audit trail — never a hard ``DELETE`` and never a new
column. The solution opens no new surface: it adds **one status** and **one gate
verdict** to vocabularies that already exist, so the existing writer
(:func:`services.runtime.knowledge.faq_lifecycle.delete_faq` via
``faq_store.log_gate``) and the existing list filter carry it with no second path.

**Why a NEW ``deleted`` status and not the existing ``archived`` (R-32 vs R-29).**

``archived`` is a *document-lifecycle consequence*: when a source document leaves
service, ``faq_lifecycle.sync_for_document`` retracts its FAQ, and when the document
is restored ``restore_for_document`` puts them back. A human deleting ONE FAQ is a
different act with the opposite reversibility rule — ``faq_lifecycle``'s own contract
is *"human decisions are never undone"* (``:357-358``). If a deleted FAQ shared the
``archived`` state (or any state the restore path walks), an archive→restore cycle of
its source document would silently resurrect a row a person deliberately removed. So
``deleted`` is deliberately a state **no restore path touches** — ``restore_for_document``
selects ``status = 'retracted'`` only, and ``delete_faq`` adds an explicit guard on top.

**What is widened, and why only CHECKs (0 new columns, R-32).**

* ``kb_faq.status`` / ``kb_faq_revision.status`` — must admit ``deleted`` so the status
  flip and its ``add_revision`` snapshot are legal. ``kb_faq_revision`` mirrors
  ``f.status`` verbatim (``faq_store.add_revision``), so a narrower revision CHECK would
  reject the history row of a deleted FAQ — both move together, as R-6 learned.
* ``kb_gate_log.decision`` — must admit the ``deleted`` verdict so the single journal
  writer can record *who* deleted *which* row *when* (the whole point of soft-delete:
  the audit survives). In v2 last (re)written by ``kb_governance_wave4``; in v3 written
  once by ``kb_feedback_wave`` (below).

The ``deleted`` status is NOT added to ``DERIVED_STATUSES`` / ``FAQ_STATUSES`` (those
feed ``kb_fact`` and the admin list vocabulary too); it is a FAQ-only terminal state,
so the widened vocabulary is assembled (in ``_kb_vocab``) from those constants plus
``'deleted'``.
This is the full DB-side footprint — the admin-list default exclusion and the
``FAQ_STATUSES`` filter-validation live in modules outside this slice's file-set and
are flagged for the orchestrator in the T-13 handoff.

**v3 port (spec ``kb-v2-port`` T-2 / R-26 — one final writer per widened CHECK).**
v2 DROPped and re-ADDed the three CHECKs here. In v3 their ONE writer,
``kb_feedback_wave``, writes them with the final vocabularies
(``_kb_vocab.FAQ_STATUSES_WITH_DELETE`` / ``GATE_DECISIONS_WITH_DELETE``), so this module
writes NO DDL: it keeps its constants (v2 import surface: ``faq_delete`` / ``faq_gate``
read ``STATUS_DELETED``) and VERIFIES on every boot, lock-free, that all three live
CHECKs admit ``deleted``, failing LOUD otherwise.
"""
from __future__ import annotations

import logging
from typing import Any

from ._kb_vocab import (
    DECISION_DELETED,
    FAQ_STATUSES_WITH_DELETE,
    GATE_DECISIONS_WITH_DELETE,
    STATUS_DELETED,
    constraint_admits,
)

logger = logging.getLogger(__name__)

# ``STATUS_DELETED`` / ``DECISION_DELETED`` (R-32: a human removed ONE FAQ, keeping its
# audit trail; deliberately absent from every ``faq_lifecycle`` restore query) and the
# widened ``FAQ_STATUSES_WITH_DELETE`` / ``GATE_DECISIONS_WITH_DELETE`` live in
# ``_kb_vocab`` and are re-exported here.

#: ``(constraint, token)`` this wave depends on (all written by kb_feedback_wave).
_REQUIRED: tuple[tuple[str, str], ...] = (
    ("kb_faq_status_chk", STATUS_DELETED),
    ("kb_faq_revision_status_chk", STATUS_DELETED),
    ("kb_gate_log_decision_chk", DECISION_DELETED),
)

#: Tables this migration depends on. Absent ⇒ the KB layer was never created on this
#: database (no pgvector) ⇒ nothing to verify, as in waves 2/3/4.
_TABLES: tuple[str, ...] = ("kb_faq", "kb_faq_revision", "kb_gate_log")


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


def _missing(conn: Any) -> list[str]:
    """``constraint:token`` pairs the live CHECKs do NOT admit (by DEFINITION)."""
    return [f"{name}:{token}" for name, token in _REQUIRED
            if constraint_admits(conn, name, (token,))]


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Complete when either the KB layer is absent (nothing to do) or all three live
    CHECKs already admit ``deleted``.
    """
    if not _tables_present(conn):
        return True
    return not _missing(conn)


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
    """Verify the FAQ soft-delete vocabulary is admitted. Lock-free; writes nothing.

    Raises ``RuntimeError`` (fail-loud) when the KB layer is present but a CHECK owned
    by ``kb_feedback_wave`` does not admit ``deleted`` — a soft-delete would then fail
    at write time, or worse be tempted into a hard DELETE.
    """
    if _schema_complete_safe(conn):
        return
    raise RuntimeError(
        f"kb_faq_delete_wave4: CHECKs do not admit the soft-delete vocabulary "
        f"{_missing(conn)} — their one writer is kb_feedback_wave "
        "(_kb_vocab.FINAL_CHECKS) (R-32)")


__all__ = [
    "DECISION_DELETED", "FAQ_STATUSES_WITH_DELETE", "GATE_DECISIONS_WITH_DELETE",
    "STATUS_DELETED", "apply_postgres", "schema_complete",
]
