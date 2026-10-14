"""Drop the vestigial ``agents.type_id`` column.

``agents.type_id`` (added in ``migrations_phase3`` as ``TEXT DEFAULT 'action'``)
was never a behaviour selector: it always shadowed ``agents.kind`` — both default
to ``'action'`` and both held the same archetype string. The archetype/``kind``
is the schema key (``_VALID_KINDS`` in ``routes_agents_admin`` is built from the
archetype registry, and config-schema validation now keys off ``kind``), so no
code branch ever read ``type_id`` to select anything. ``agents.kind`` is the SoT
and is kept UNTOUCHED (it holds the archetype and has client back-compat).

Idempotent: ``DROP COLUMN IF EXISTS`` so re-runs (and DBs created after the
column was already gone) are no-ops. Mirrors the additive ADD-COLUMN migration
style (``run_steps_io_log`` etc.); the inverse direction here is a drop.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE agents DROP COLUMN IF EXISTS type_id;
    EXCEPTION WHEN undefined_column THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
