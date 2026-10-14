"""Add ``run_steps.inputs_json`` + ``run_steps.log_json`` — the cohesive per-step
input/output/trace record.

A step's RESOLVED inputs (the ``${ref}`` values pulled from the run blackboard —
i.e. the upstream agents' outputs that were handed to this agent) and a per-
operation execution trace existed only TRANSIENTLY at run time and were never
persisted: ``step_finished`` wrote only ``outputs_json``. So the run-detail
per-agent view showed ``output_ref`` but ``input_ref=null`` and an empty Log tab —
even though every agent's input is, by construction, a prior agent's output.

These two nullable columns let ``step_finished`` record inputs + outputs + the op
trace in ONE row, so a ``run_steps`` row is the COMPLETE per-step record:
resolve-inputs ← upstream → run → write {inputs, outputs, log} together.

Stored as JSONB, nullable for back-compat: legacy rows written before this
migration have ``inputs_json IS NULL`` / ``log_json IS NULL`` → the API surfaces no
``input_ref``/``log`` for them (the existing "no input" empty state). Mirrors the
MR-D ``agent_invocations.output_json`` additive-column pattern.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE run_steps ADD COLUMN IF NOT EXISTS inputs_json JSONB;
        ALTER TABLE run_steps ADD COLUMN IF NOT EXISTS log_json JSONB;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
