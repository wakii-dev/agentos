"""Logic tests for the Phase-3a migrations (index_hygiene + status_checks).

The migrations are Postgres-only (they use ``pg_class``/``pg_index``,
``information_schema``, ``ALTER TABLE ... ADD CONSTRAINT ... NOT VALID``, SAVEPOINTs
and ``<> ALL(%s)`` — none of which SQLite supports). A live Postgres is not assumed
in the unit-test venv, so these tests drive the migration functions with a FAKE
psycopg cursor that:

  * records every executed statement (so we can assert what DDL ran), and
  * answers the catalog/probe SELECTs from a scripted state (index columns,
    constraint existence, constraint definition, offending status values),

which lets us prove the BRANCHING logic exactly:

  index_hygiene
    - drops the ``_id`` duplicate only after verifying both are single-column
      equivalents on the same column;
    - leaves both when the shapes diverge (never drops a non-equivalent index);
    - renames the duplicate to the canonical name when the kept one is missing;
    - always (idempotently) creates the two missing tenant/domain indexes.

  status_checks
    - skips a constraint that already exists (idempotent);
    - adds NOT VALID then VALIDATEs when all rows conform;
    - on a VALIDATE failure, rolls back JUST the validate (SAVEPOINT) and leaves the
      constraint NOT VALID (still enforcing new writes) + reports offenders;
    - reconciles a too-narrow legacy ``chk_agents_status`` (drops + re-adds wide).

A separate Postgres-gated integration test (``test_migration_pg_integration.py``)
exercises the same migrations end-to-end against a real DB when one is configured.
"""
from __future__ import annotations

from contextlib import contextmanager

from services.runtime.migrations import index_hygiene, status_checks


class FakeCursor:
    """A scripted psycopg-like cursor. ``responses`` maps a matcher → row(s).

    Matching is by substring of the SQL (first match wins) so a test can script
    just the catalog probes it cares about; everything else returns []. Every
    executed SQL string is appended to ``executed`` for assertions.
    """

    def __init__(self, script):
        self._script = script
        self.executed: list[str] = []
        self._last_rows: list = []

    def execute(self, sql, params=None):
        self.executed.append(" ".join(sql.split()))  # normalize whitespace
        self._last_rows = []
        for matcher, rows in self._script:
            if matcher(sql, params):
                self._last_rows = rows(sql, params) if callable(rows) else list(rows)
                break

    def fetchone(self):
        return self._last_rows[0] if self._last_rows else None

    def fetchall(self):
        return list(self._last_rows)


class FakeConn:
    def __init__(self, cursor: FakeCursor):
        self._cursor = cursor
        self.commits = 0

    @contextmanager
    def cursor(self):
        yield self._cursor

    def commit(self):
        self.commits += 1


def _ran(cur: FakeCursor, needle: str) -> bool:
    return any(needle in s for s in cur.executed)


# ─────────────────────────────── index_hygiene ──────────────────────────────

def _index_cols_response(cols_by_index):
    """Build a matcher that returns the scripted columns for an _INDEX_COLUMNS_SQL
    probe (keyed by the index name passed as the bound param)."""
    def rows_for(sql, params):
        name = params[0] if params else None
        return [{"col": c} for c in cols_by_index.get(name, [])]
    return rows_for


def test_index_hygiene_drops_verified_duplicates():
    # Both names are single-column indexes on the expected column → drop the _id twin.
    cols = {
        "idx_contributions_agent": ["agent_id"],
        "idx_contributions_agent_id": ["agent_id"],
        "idx_contributions_run": ["run_id"],
        "idx_contributions_run_id": ["run_id"],
    }
    cur = FakeCursor([(lambda s, p: "pg_index" in s, _index_cols_response(cols))])
    index_hygiene.apply_postgres(FakeConn(cur))

    assert _ran(cur, "DROP INDEX IF EXISTS idx_contributions_agent_id")
    assert _ran(cur, "DROP INDEX IF EXISTS idx_contributions_run_id")
    # The canonical (kept) names are NEVER dropped.
    assert not _ran(cur, "DROP INDEX IF EXISTS idx_contributions_agent ")
    assert not _ran(cur, "DROP INDEX IF EXISTS idx_contributions_run ")
    # And the two missing indexes are always created (idempotent).
    assert _ran(cur, "idx_marketplace_revenue_ledger_tenant")
    assert _ran(cur, "idx_tenant_domains_domain")


def test_index_hygiene_skips_when_duplicate_absent():
    # The _id duplicates do not exist → nothing to drop; still add the new indexes.
    cols = {"idx_contributions_agent": ["agent_id"], "idx_contributions_run": ["run_id"]}
    cur = FakeCursor([(lambda s, p: "pg_index" in s, _index_cols_response(cols))])
    index_hygiene.apply_postgres(FakeConn(cur))
    assert not _ran(cur, "DROP INDEX")
    assert _ran(cur, "idx_marketplace_revenue_ledger_tenant")
    assert _ran(cur, "idx_tenant_domains_domain")


def test_index_hygiene_does_not_drop_on_shape_mismatch():
    # The _id index became a COMPOSITE (agent_id, run_id) — NOT equivalent → keep both.
    cols = {
        "idx_contributions_agent": ["agent_id"],
        "idx_contributions_agent_id": ["agent_id", "run_id"],  # diverged!
        "idx_contributions_run": ["run_id"],
        "idx_contributions_run_id": ["run_id"],
    }
    cur = FakeCursor([(lambda s, p: "pg_index" in s, _index_cols_response(cols))])
    index_hygiene.apply_postgres(FakeConn(cur))
    # The diverged agent_id duplicate is NOT dropped; the matching run_id one is.
    assert not _ran(cur, "DROP INDEX IF EXISTS idx_contributions_agent_id")
    assert _ran(cur, "DROP INDEX IF EXISTS idx_contributions_run_id")


def test_index_hygiene_renames_when_canonical_missing():
    # The kept (canonical) index is missing but the _id duplicate exists → rename it.
    cols = {
        "idx_contributions_agent": [],                 # canonical missing
        "idx_contributions_agent_id": ["agent_id"],    # duplicate present
        "idx_contributions_run": ["run_id"],
        "idx_contributions_run_id": ["run_id"],
    }
    cur = FakeCursor([(lambda s, p: "pg_index" in s, _index_cols_response(cols))])
    index_hygiene.apply_postgres(FakeConn(cur))
    assert _ran(cur, "ALTER INDEX IF EXISTS idx_contributions_agent_id RENAME TO idx_contributions_agent")
    # The other pair (both present, equivalent) is dropped normally.
    assert _ran(cur, "DROP INDEX IF EXISTS idx_contributions_run_id")


# ─────────────────────────────── status_checks ──────────────────────────────

class _ScriptedCursor(FakeCursor):
    """A FakeCursor whose execute() consults a single callable script and may raise
    (to simulate a VALIDATE failure inside the SAVEPOINT)."""

    def __init__(self, script_fn):
        super().__init__(script=[])
        self._fn = script_fn

    def execute(self, sql, params=None):
        self.executed.append(" ".join(sql.split()))
        self._last_rows = self._fn(sql, params) or []


def _run_status(*, existing=(), defs=None, offenders=None, validate_fails=(),
                add_fails=()):
    defs = defs or {}
    offenders = offenders or {}

    def fn(sql, params):
        if "information_schema.table_constraints" in sql:
            name = params[0] if params else None
            return [{"x": 1}] if name in existing else []
        if "pg_get_constraintdef" in sql:
            name = params[0] if params else None
            return [{"def": defs[name]}] if name in defs else []
        if "<> ALL" in sql:
            for tbl, bad in offenders.items():
                if f"FROM {tbl} " in sql:
                    return [{"status": b} for b in bad]
            return []
        if "ADD CONSTRAINT" in sql:
            # Simulate an unexpected DDL failure on a specific table's ADD (e.g. a
            # name collision the exists-check could not see) → the per-table
            # SAVEPOINT must isolate it from the other tables.
            for tbl in add_fails:
                if f"ALTER TABLE {tbl} " in sql:
                    raise RuntimeError(f"add failed on {tbl}")
        if "VALIDATE CONSTRAINT" in sql:
            for tbl in validate_fails:
                if f"ALTER TABLE {tbl} " in sql:
                    raise RuntimeError(f"validate failed on {tbl}")
        return []

    cur = _ScriptedCursor(fn)
    conn = FakeConn(cur)
    status_checks.apply_postgres(conn)
    cur.conn = conn  # expose for commit assertions
    return cur


def test_status_adds_not_valid_then_validates_clean():
    # Nothing exists, no offenders → every table gets ADD ... NOT VALID + VALIDATE.
    cur = _run_status()
    for tbl, (cname, _allowed) in status_checks._STATUS_SETS.items():
        assert _ran(cur, f"ADD CONSTRAINT {cname}")
        assert _ran(cur, "NOT VALID")
        assert _ran(cur, f"ALTER TABLE {tbl} VALIDATE CONSTRAINT {cname}")


def test_status_includes_full_allowed_set_per_table():
    cur = _run_status()
    joined = " ".join(cur.executed)
    # runs: all 6 RunStatus values present in the CHECK.
    for v in ("pending", "running", "awaiting_approval", "succeeded", "failed", "cancelled"):
        assert f"'{v}'" in joined
    # run_steps: skipped is included.
    assert "'skipped'" in joined
    # agents: archived is included (the legacy-narrow fix).
    assert "'archived'" in joined
    # ai_invocations: circuit_open is included.
    assert "'circuit_open'" in joined


def test_status_skips_existing_constraint():
    # runs constraint already present → no ADD/VALIDATE for runs; others still run.
    cur = _run_status(existing=("chk_runs_status",))
    assert not _ran(cur, "ADD CONSTRAINT chk_runs_status")
    assert _ran(cur, "ADD CONSTRAINT chk_run_steps_status")


def test_status_validate_failure_leaves_not_valid_and_reports_offenders():
    # approvals has a legacy bad row → VALIDATE raises → SAVEPOINT rollback, the
    # constraint stays (NOT VALID), and the offender query runs to report it.
    cur = _run_status(validate_fails=("approvals",),
                      offenders={"approvals": ["weird_status"]})
    assert _ran(cur, "ADD CONSTRAINT chk_approvals_status")
    assert _ran(cur, "SAVEPOINT status_check_validate")
    assert _ran(cur, "ROLLBACK TO SAVEPOINT status_check_validate")
    # The offender diagnostic was queried.
    assert any("<> ALL" in s and "FROM approvals " in s for s in cur.executed)


def test_status_reconciles_narrow_agents_constraint():
    # Legacy chk_agents_status WITHOUT 'archived' → must be dropped + re-added wide.
    narrow_def = ("CHECK ((status = ANY (ARRAY['active'::text, 'disabled'::text, "
                  "'deprecated'::text])))")
    cur = _run_status(defs={"chk_agents_status": narrow_def})
    assert _ran(cur, "DROP CONSTRAINT IF EXISTS chk_agents_status")
    assert _ran(cur, "ADD CONSTRAINT chk_agents_status")
    # Re-added with the full set including archived.
    joined = " ".join(cur.executed)
    assert "'archived'" in joined


def test_status_keeps_agents_constraint_when_already_wide():
    # A chk_agents_status that ALREADY lists archived must NOT be dropped, and since
    # it exists, the ADD is skipped (idempotent).
    wide_def = ("CHECK ((status = ANY (ARRAY['active'::text, 'disabled'::text, "
                "'deprecated'::text, 'archived'::text])))")
    cur = _run_status(existing=("chk_agents_status",), defs={"chk_agents_status": wide_def})
    assert not _ran(cur, "DROP CONSTRAINT IF EXISTS chk_agents_status")
    assert not _ran(cur, "ADD CONSTRAINT chk_agents_status")


def test_status_per_table_savepoint_isolates_add_failure():
    """An unexpected DDL failure on ONE table's ADD must NOT abort the migration:
    the per-table SAVEPOINT rolls back just that table and the others still apply.
    (Boot-safety: the migration commits at the end regardless.)"""
    # Make the FIRST table (runs) fail its ADD; every later table must still ADD.
    cur = _run_status(add_fails=("runs",))
    # runs failed → its per-table savepoint was rolled back...
    assert _ran(cur, "ROLLBACK TO SAVEPOINT status_check_table")
    # ...but every OTHER table's constraint was still added + validated.
    for tbl, (cname, _allowed) in status_checks._STATUS_SETS.items():
        if tbl == "runs":
            continue
        assert _ran(cur, f"ADD CONSTRAINT {cname}"), f"{cname} should still be added"
        assert _ran(cur, f"ALTER TABLE {tbl} VALIDATE CONSTRAINT {cname}")
    # The migration still committed (boot did not break).
    assert cur.conn.commits == 1
