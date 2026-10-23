"""Migration: ``kb_approval_stage.sod_mode`` admits ``no_self_edit`` (spec
``kb-faq-admin-restore`` T-7 / R-9, OQ-1 = (b)).

**Why.** The "four-eyes" rule (``approval_chain.assert_four_eyes``: whoever wrote or
last rewrote an FAQ may not pass it forward) was added in v3 as CODE that held for
every step and every role. v2 never had it, and it blocked HR's own chain: the person
at a ``can_edit`` step who corrects a question and sends it on got 403. B decided
(OQ-1 (b)) that the rule is a property of the STEP — DATA in ``sod_mode``, default
``off`` (= v2), switched on per step from the Portal "Chuỗi duyệt" tab, every change
audited (``audit_events`` ``kb.approval_stage.write``). This module widens the
vocabulary so the switch exists.

**Vocabulary owner.** :data:`SOD_MODES` here is the FULL vocabulary the CHECK admits
and the one :mod:`knowledge.approval_chain` / the API validate against;
``kb_governance_wave3`` keeps its original two values and still installs the CHECK on a
fresh database by NAME (``IF NOT EXISTS``), which this step then replaces ONCE with the
widened list. Wave 3 reads the constraint by name, so it never re-narrows it.

Shape follows ``kb_retire_status``: a lock-free :func:`schema_complete` catalog probe
(``migrations.apply`` runs on every ``Store()`` construction and an ``ALTER TABLE``
takes AccessExclusiveLock even when it changes nothing), DROP + ADD in ONE transaction
so no instant exists without the CHECK, idempotent, self-skip when the table is absent.
Existing rows hold only ``off`` / ``no_prev_actor`` — a subset — so the re-ADD's
validation cannot fail on legacy data.
"""
from __future__ import annotations

import logging
from typing import Any

from .kb_governance_wave3 import SOD_MODES as _WAVE3_SOD_MODES
from .knowledge_policy_kb import _in

logger = logging.getLogger(__name__)

#: Whoever authored or last edited the FAQ's content (``kb_faq.edited_by``) may not
#: give this step's forward verdict. Opt-in per step; ``off`` stays the default.
SOD_NO_SELF_EDIT = "no_self_edit"
#: What ``kb_approval_stage_sod_mode_chk`` admits after this step.
SOD_MODES: tuple[str, ...] = (*_WAVE3_SOD_MODES, SOD_NO_SELF_EDIT)

_TABLE = "kb_approval_stage"
_CHECK = "kb_approval_stage_sod_mode_chk"


def _cursor(conn: Any):
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _ddl() -> list[str]:
    return [
        f"ALTER TABLE {_TABLE} DROP CONSTRAINT IF EXISTS {_CHECK}",
        f"ALTER TABLE {_TABLE} ADD CONSTRAINT {_CHECK} "
        f"CHECK (sod_mode IN ({_in(SOD_MODES)}))",
    ]


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: table absent, or the named CHECK exists and admits EVERY mode."""
    with _cursor(conn) as cur:
        cur.execute(f"SELECT to_regclass('public.{_TABLE}') IS NOT NULL AS present")
        if not cur.fetchone()["present"]:
            return True
        cur.execute("SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint "
                    "WHERE conname = %s AND contype = 'c'", (_CHECK,))
        row = cur.fetchone()
    if row is None:
        return False
    definition = str(row["def"])
    return all(f"'{mode}'" in definition for mode in SOD_MODES)


def apply_postgres(conn: Any) -> None:
    """Widen the ``sod_mode`` CHECK to :data:`SOD_MODES`. Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_sod_self_edit: kb_approval_stage.sod_mode admits %s (R-9)",
                ", ".join(SOD_MODES))


__all__ = ["SOD_MODES", "SOD_NO_SELF_EDIT", "apply_postgres", "schema_complete"]
