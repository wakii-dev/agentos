"""#1618 — monthly partition creation of ``domain.period_dataset_records`` is race-safe.

Split from ``test_dataset_persist.py`` (file-size budget). PG-only: the race is a real
PostgreSQL catalog race, so it runs against two real connections.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from services.runtime.activities.dataset_persist import _ensure_month_partition


@pytest.fixture()
def partition_parent(pg_store):
    """The partitioned parent table (idempotent — the migrated template already has it)."""
    from services.runtime.migrations.domain_period_dataset import POSTGRES_DDL
    with pg_store._conn() as c:
        with c.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS domain")
            for ddl in POSTGRES_DDL:
                cur.execute(ddl)
        c.commit()
    return pg_store


def test_concurrent_first_writers_of_a_new_month_both_create_the_partition(partition_parent):
    """#1618: two runs writing the first rows of a NEW month at once must both succeed.

    Both creators enter ``_ensure_month_partition`` together and the first holds its
    transaction open after the DDL, so the second's ``IF NOT EXISTS`` check runs while
    the first table is still uncommitted. Without the per-partition advisory lock the
    second fails with DuplicateTable/UniqueViolation (42P07/23505) once the first commits."""
    store = partition_parent
    month = date(2099, 1, 1)  # far future → never pre-created by the template/other tests
    name = "period_dataset_records_2099_01"
    rendezvous = threading.Barrier(2)
    errors: list[BaseException] = []

    def create(hold_seconds: float) -> None:
        try:
            with store._conn() as connection:
                rendezvous.wait(timeout=10)
                _ensure_month_partition(store, connection, month)
                threading.Event().wait(hold_seconds)  # keep the tx (and its DDL) open
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(exc)

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for future in (pool.submit(create, 0.8), pool.submit(create, 0.8)):
                future.result(timeout=30)
        assert errors == []
        with store._conn() as connection:
            row = store._fetchone(
                connection, "SELECT to_regclass(?) IS NOT NULL AS ok", (f"domain.{name}",),
            )
        assert row["ok"] is True
    finally:
        with store._conn() as connection:
            store._exec(connection, f"DROP TABLE IF EXISTS domain.{name}")
