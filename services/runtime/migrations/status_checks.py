"""Status CHECK constraints (Phase-3a schema hygiene), added SAFELY.

Adds a ``CHECK (status IN (...))`` constraint to each lifecycle table so the DB
rejects an out-of-vocabulary status at write time. The allowed set per table is
derived from the CODE that writes the column (not just from the values currently in
the DB), so every value the application can legitimately persist is permitted:

  * **runs.status** — from ``RunStatus`` (``services/runtime/executor.py``):
    ``pending, running, awaiting_approval, succeeded, failed, cancelled``.
    Written via ``store.set_run_status`` (executor / routes_runs / workflow /
    cross_domain). ``store.create_run`` inserts ``'running'``. All 6 covered.

  * **run_steps.status** — from the step lifecycle:
    ``running`` (``store.step_started``), ``succeeded`` / ``failed`` (``store.step_finished``
    via executor / worker / workflow), ``skipped`` (``executor.py`` guarded step).
    Set: ``running, succeeded, failed, skipped``.

  * **approvals.status** — from the approval flow:
    ``pending`` (``store.create_approval``), ``approved`` / ``rejected``
    (``store.decide_approval`` — which itself raises on anything else).
    Set: ``pending, approved, rejected``.

  * **agents.status** — from the agent registry + admin routes:
    ``active`` (default / ``registry.save_to_db``), ``disabled`` / ``deprecated``
    (admin lifecycle), ``archived`` (``DELETE /agents/{id}`` soft-delete,
    ``routes_agents.py``). NOTE: the legacy ``chk_agents_status`` (added in the base
    schema) allowed only ``active, disabled, deprecated`` — it does NOT include
    ``archived``, so it is a latent bug (the soft-delete would violate it once
    validated). This migration REPLACES that narrow constraint with the correct full
    set. Set: ``active, disabled, deprecated, archived``.

  * **ai_invocations.status** — from the LLM audit writer
    (``services/runtime/ai/llm_service.py`` → ``audit.record_ai_invocation``):
    ``success`` (completed call), ``failure`` (retries exhausted / non-retryable),
    ``circuit_open`` (breaker open). Set: ``success, failure, circuit_open``.

SAFETY (mirrors the guarded pattern of ``runs_workflow_fk.py``):
  * Each constraint is added ``NOT VALID`` first, so it does NOT scan/validate the
    existing rows at ``ADD`` time — a legacy row with an unexpected status can never
    break boot. A ``NOT VALID`` constraint STILL enforces every NEW write.
  * We then attempt ``VALIDATE CONSTRAINT`` in a guarded way (its own subtransaction
    via SAVEPOINT). If validation fails (an unexpected legacy value exists), we roll
    back JUST the validate, leave the constraint ``NOT VALID`` (still enforcing new
    writes), and log a warning with the offending status values so ops can clean up.
  * Idempotent: if the (correctly-named) constraint already exists we skip it.

Postgres-only — the SQLite ``TestStore`` builds its own schema and never runs these
functions; SQLite also cannot ``ALTER TABLE ... ADD CONSTRAINT``, so guarding here
keeps the test path untouched.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentops.runtime.migrations.status_checks")

# table → (constraint_name, allowed status values). Constraint names are unique to
# this migration so the idempotency check (skip-if-exists) is unambiguous; for
# ``agents`` we deliberately reuse the canonical ``chk_agents_status`` name after
# dropping the narrow legacy version (see _reconcile_agents below).
_STATUS_SETS: dict[str, tuple[str, tuple[str, ...]]] = {
    "runs": (
        "chk_runs_status",
        ("pending", "running", "awaiting_approval", "succeeded", "failed", "cancelled"),
    ),
    "run_steps": (
        "chk_run_steps_status",
        ("running", "succeeded", "failed", "skipped"),
    ),
    "approvals": (
        "chk_approvals_status",
        ("pending", "approved", "rejected"),
    ),
    "agents": (
        "chk_agents_status",
        ("active", "disabled", "deprecated", "archived"),
    ),
    "ai_invocations": (
        "chk_ai_invocations_status",
        ("success", "failure", "circuit_open"),
    ),
}

# Constraints whose ``status IN (...)`` set is INCOMPLETE vs the code and must be
# dropped + re-added (not skipped) so the widened set takes effect. ``agents`` ships
# a narrow ``chk_agents_status`` in the base schema that omits ``archived``.
_REPLACE_IF_NARROW: dict[str, str] = {
    "agents": "chk_agents_status",
}

_CONSTRAINT_EXISTS_SQL = """
    SELECT 1
      FROM information_schema.table_constraints
     WHERE constraint_name = %s
       AND table_name = %s
       AND constraint_type = 'CHECK'
"""

# The constraint's defining expression (to detect a too-narrow legacy CHECK).
_CONSTRAINT_DEF_SQL = """
    SELECT pg_get_constraintdef(c.oid) AS def
      FROM pg_constraint c
      JOIN pg_class t ON t.oid = c.conrelid
     WHERE c.conname = %s
       AND t.relname = %s
       AND c.contype = 'c'
"""

# Distinct status values present in the table that are NOT in the allowed set —
# the offenders that would make VALIDATE fail. Allowed set is bound as an array.
_OFFENDERS_SQL_TMPL = (
    "SELECT DISTINCT status FROM {table} "
    "WHERE status IS NOT NULL AND status <> ALL(%s)"
)


def _constraint_exists(cur, constraint_name: str, table: str) -> bool:
    cur.execute(_CONSTRAINT_EXISTS_SQL, (constraint_name, table))
    return cur.fetchone() is not None


def _constraint_def(cur, constraint_name: str, table: str) -> str | None:
    cur.execute(_CONSTRAINT_DEF_SQL, (constraint_name, table))
    row = cur.fetchone()
    if row is None:
        return None
    return row["def"] if hasattr(row, "keys") else row[0]


def _drop_narrow_constraint_if_present(cur, table: str, constraint_name: str,
                                       allowed: tuple[str, ...]) -> None:
    """If ``table`` carries a CHECK ``constraint_name`` whose IN-list is missing any
    value in ``allowed``, DROP it so the correct, wider constraint can be re-added.
    A constraint whose definition already lists every allowed value is left alone
    (handled as idempotent by the caller)."""
    definition = _constraint_def(cur, constraint_name, table)
    if definition is None:
        return
    # The legacy CHECK is too narrow if any allowed value is absent from its text.
    # pg_get_constraintdef renders the IN-list as e.g.
    #   CHECK ((status = ANY (ARRAY['active'::text, 'disabled'::text, ...])))
    missing = [v for v in allowed if f"'{v}'" not in definition]
    if missing:
        cur.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {constraint_name}")
        logger.info("status_checks: dropped narrow %s on %s (missing %s); re-adding "
                    "with full set", constraint_name, table, missing)


def _add_check_not_valid(cur, table: str, constraint_name: str,
                         allowed: tuple[str, ...]) -> None:
    """ADD the CHECK as NOT VALID (enforces new writes; never scans legacy rows)."""
    in_list = ", ".join("'" + v + "'" for v in allowed)  # static, code-controlled
    cur.execute(
        f"ALTER TABLE {table} ADD CONSTRAINT {constraint_name} "
        f"CHECK (status IN ({in_list})) NOT VALID"
    )


def _try_validate(cur, table: str, constraint_name: str,
                  allowed: tuple[str, ...]) -> None:
    """Attempt VALIDATE CONSTRAINT inside a SAVEPOINT. On failure (unexpected legacy
    value) roll back JUST the validate, leave the constraint NOT VALID, and log the
    offending values. Never raises out — boot must not break."""
    cur.execute("SAVEPOINT status_check_validate")
    try:
        cur.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {constraint_name}")
        cur.execute("RELEASE SAVEPOINT status_check_validate")
        logger.info("status_checks: %s on %s VALIDATED (all rows conform)",
                    constraint_name, table)
    except Exception as exc:  # noqa: BLE001 - validate may fail on legacy rows → keep NOT VALID
        cur.execute("ROLLBACK TO SAVEPOINT status_check_validate")
        cur.execute("RELEASE SAVEPOINT status_check_validate")
        offenders = _offending_values(cur, table, allowed)
        logger.warning(
            "status_checks: %s on %s left NOT VALID — VALIDATE failed (%s). "
            "Offending legacy status value(s): %s. New writes are still enforced; "
            "clean up these rows then re-run boot to VALIDATE.",
            constraint_name, table, exc, offenders or "unknown",
        )


def _offending_values(cur, table: str, allowed: tuple[str, ...]) -> list[str]:
    """Distinct status values present in ``table`` outside the allowed set (best
    effort — returns [] if the diagnostic query itself fails)."""
    cur.execute("SAVEPOINT status_check_offenders")
    try:
        cur.execute(_OFFENDERS_SQL_TMPL.format(table=table), (list(allowed),))
        rows = cur.fetchall()
        cur.execute("RELEASE SAVEPOINT status_check_offenders")
        return [(r["status"] if hasattr(r, "keys") else r[0]) for r in rows]
    except Exception as exc:  # noqa: BLE001 - diagnostic only; never break the migration
        cur.execute("ROLLBACK TO SAVEPOINT status_check_offenders")
        cur.execute("RELEASE SAVEPOINT status_check_offenders")
        logger.debug("status_checks: offender query failed for %s: %s", table, exc)
        return []


def _apply_one(cur, table: str, constraint_name: str, allowed: tuple[str, ...]) -> None:
    """Reconcile + ADD NOT VALID + guarded VALIDATE for ONE table. Wrapped by the
    caller in a per-table SAVEPOINT so an unexpected DDL failure on this table can
    never poison the others (or abort boot)."""
    # Reconcile a known-narrow legacy constraint (e.g. agents) so the widened set
    # replaces it rather than colliding on the name.
    if table in _REPLACE_IF_NARROW:
        _drop_narrow_constraint_if_present(cur, table, _REPLACE_IF_NARROW[table], allowed)

    # Idempotent fast path: the correct constraint is already present.
    if _constraint_exists(cur, constraint_name, table):
        logger.debug("status_checks: %s already present on %s; skipping",
                     constraint_name, table)
        return

    _add_check_not_valid(cur, table, constraint_name, allowed)
    _try_validate(cur, table, constraint_name, allowed)


def apply_postgres(conn) -> None:
    """Add the status CHECK constraints. Idempotent + safe on a dirty/live DB.

    Order per table: reconcile (drop a too-narrow legacy CHECK) → skip if the
    correct constraint already exists → ADD NOT VALID → guarded VALIDATE.

    Each table is processed inside its OWN SAVEPOINT, so an unexpected DDL failure
    on one table (e.g. a name collision the exists-check could not see, a lock
    timeout) rolls back JUST that table's work and the migration continues with the
    rest — boot is never broken and the other constraints still apply.
    """
    with conn.cursor() as cur:
        for table, (constraint_name, allowed) in _STATUS_SETS.items():
            cur.execute("SAVEPOINT status_check_table")
            try:
                _apply_one(cur, table, constraint_name, allowed)
                cur.execute("RELEASE SAVEPOINT status_check_table")
            except Exception as exc:  # noqa: BLE001 - one table's failure must not abort the migration/boot
                cur.execute("ROLLBACK TO SAVEPOINT status_check_table")
                cur.execute("RELEASE SAVEPOINT status_check_table")
                logger.warning(
                    "status_checks: skipped %s on %s — unexpected DDL error (%s). "
                    "Other status constraints still applied; re-run boot after "
                    "investigating.", constraint_name, table, exc,
                )

    conn.commit()
