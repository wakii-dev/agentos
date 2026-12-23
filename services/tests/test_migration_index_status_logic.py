"""Logic tests for the v3 migration tree: ``index_hygiene`` + the status vocabulary.

What changed from v2 (why this file was rewritten, not renamed)
==============================================================
v2 had two *reconciliation* mechanisms whose whole job was repairing a dirty,
long-lived database, and T-33 deleted both because AgentOS v3 creates a fresh
database with the final names (``migrations/agentos_core`` docstring, R-2b):

* ``index_hygiene`` used to prove two differently-named single-column indexes on
  ``contributions`` were equivalent and then DROP or **RENAME** one. In v3 all
  three creators use the same canonical names, so ``IF NOT EXISTS`` makes the
  later ones no-ops — and the module must emit **no DROP and no RENAME at all**
  (that is the last SQL rename in the tree; the stage gate greps for 0).
* ``migrations/status_checks`` used to widen a CHECK ``NOT VALID`` after the fact.
  v3 declares every CHECK **inline and named**, rendered from
  ``migrations/_status_vocab`` — one vocabulary for the DDL and for application
  validation (B-P0-2). So the test that matters is no longer "did the widening
  branch run" but "**is the rendered DDL still equal to the vocabulary**", which
  goes red the moment the two sides drift.

Both halves below are pure-Python (a fake cursor / rendered DDL strings): no live
Postgres. The on-a-real-DB counterpart is ``test_migration_pg_integration.py``.
"""
from __future__ import annotations

from contextlib import contextmanager

from services.runtime.migrations import index_hygiene
from services.runtime.migrations._core_ddl_workforce import WORKERS
from services.runtime.migrations._status_vocab import (
    VOCAB,
    check_clause,
    constraint_name,
    tables,
    values,
)
from services.runtime.migrations.agentos_core import OWNED_TABLES, POSTGRES_AGENTOS_CORE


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

def _run_hygiene() -> FakeCursor:
    cur = FakeCursor([])
    index_hygiene.apply_postgres(FakeConn(cur))
    return cur


def test_index_hygiene_adds_the_two_missing_indexes():
    cur = _run_hygiene()
    assert _ran(cur, "idx_marketplace_revenue_ledger_tenant")
    assert _ran(cur, "idx_tenant_domains_domain")
    # Idempotent by construction — every statement guards itself.
    assert all("IF NOT EXISTS" in s for s in cur.executed)


def test_index_hygiene_emits_no_drop_and_no_rename():
    """Regression guard for the rename-free invariant (R-2b).

    The v2 duplicate-index reconciliation (DROP INDEX / ALTER INDEX ... RENAME TO)
    was removed because all three creators now use the canonical names. If anyone
    reintroduces a repair branch here, the stage gate that counts 0 SQL renames in
    ``services/runtime/migrations*`` would start failing — catch it here first.
    """
    cur = _run_hygiene()
    joined = " ".join(cur.executed).upper()
    assert "DROP INDEX" not in joined
    assert "RENAME TO" not in joined
    assert "ALTER INDEX" not in joined


def test_index_hygiene_commits_once():
    cur = FakeCursor([])
    conn = FakeConn(cur)
    index_hygiene.apply_postgres(conn)
    assert conn.commits == 1


# ────────────────────────── status vocabulary (B-P0-2) ──────────────────────

def test_every_vocab_column_renders_a_named_check_over_its_full_set():
    """``_status_vocab`` is the ONE list; ``check_clause`` is how the DDL spells it.

    Asserting the rendered fragment (rather than a hand-copied string per table)
    means a value added to the vocabulary cannot silently miss the DDL.
    """
    assert tables(), "vocabulary must not be empty"
    for table, columns in VOCAB.items():
        for column in columns:
            clause = check_clause(table, column)
            name = constraint_name(table, column)
            assert name.startswith("chk_"), f"{table}.{column}: unnamed/odd constraint {name}"
            assert clause.startswith(f"CONSTRAINT {name} CHECK ({column} IN (")
            allowed = values(table, column)
            assert allowed, f"{table}.{column}: empty value set"
            for value in allowed:
                assert f"'{value}'" in clause, f"{table}.{column}: {value!r} missing from CHECK"
            # Exactly the vocabulary — no extra literal smuggled into the clause.
            assert clause.count("'") == 2 * len(allowed)


def test_agentos_core_ddl_carries_the_vocab_check_for_every_owned_table():
    """The DDL↔vocabulary equality, in the direction that catches a forgotten CHECK."""
    ddl = " ".join(" ".join(s.split()) for s in POSTGRES_AGENTOS_CORE)
    checked = 0
    for table, columns in VOCAB.items():
        if table not in OWNED_TABLES:
            continue  # owned by base_schema / migrations_ai / phase4 — not this file
        for column in columns:
            assert check_clause(table, column) in ddl, (
                f"agentos_core DDL is missing the vocabulary CHECK for {table}.{column}"
            )
            checked += 1
    assert checked >= 10, f"expected the core DDL to carry many vocab CHECKs, saw {checked}"


def test_no_column_default_falls_outside_its_own_check_set():
    """The guard that caught SDD 2.3's ``workers.visibility`` default.

    SDD wrote ``DEFAULT 'shared'`` while the CHECK set was
    ``('personal','department','tenant','ho')`` — a table whose own default is
    rejected by its own constraint (every insert that omits the column fails).
    Scan the rendered DDL for ``<column> ... DEFAULT '<v>'`` and require ``v`` to
    be in the vocabulary for that column.
    """
    import re

    offenders: list[str] = []
    for table, columns in VOCAB.items():
        if table not in OWNED_TABLES:
            continue
        for column in columns:
            allowed = set(values(table, column))
            for stmt in POSTGRES_AGENTOS_CORE:
                flat = " ".join(stmt.split())
                if f"CREATE TABLE IF NOT EXISTS {table} " not in flat:
                    continue
                m = re.search(rf"\b{column}\s+TEXT[^,]*?DEFAULT\s+'([^']*)'", flat)
                if m and m.group(1) not in allowed:
                    offenders.append(
                        f"{table}.{column} DEFAULT '{m.group(1)}' not in {sorted(allowed)}"
                    )
    assert not offenders, "; ".join(offenders)


def test_workers_status_vocabulary_is_not_narrowed():
    """SDD 2.2 fact-fix #5 — the 4 v2 worker statuses are kept deliberately."""
    assert set(values("workers", "status")) == {
        "active", "disabled", "deprecated", "archived",
    }
    assert check_clause("workers", "status") in " ".join(" ".join(s.split()) for s in WORKERS)


def test_workers_has_no_archetype_column():  # naming-ignore: asserts the v2 column is ABSENT
    """OQ-22 / ADR-0058 §6: skill types come from ``job_roles.default_skill_types``."""
    workers_ddl = " ".join(" ".join(s.split()) for s in WORKERS)
    assert "archetype" not in workers_ddl  # naming-ignore: the v2 token is the assertion
