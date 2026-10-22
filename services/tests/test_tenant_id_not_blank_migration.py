"""Migration ``tenant_id_not_blank`` (TD-1207 + TD-1208) — backfill, re-home, enforce.

The template DB is already migrated, so each test first puts the clone back into the
PRE-migration shape (constraint dropped, ``DEFAULT ''`` restored — exactly what v3 CI
had), plants the bad rows CI carries, then runs the migration TWICE (idempotency)
and asserts:

* every '' row took its PARENT's tenant when the parent has one, else the head office;
* every ``'ho'`` row moved to ``frt``; a colliding org unit / job role is soft-retired,
  never deleted;
* the default is gone and ``CHECK (tenant_id <> '')`` rejects a new '' row.

RED when the migration is reverted / not registered: the planted rows stay '' / 'ho'
and the post-migration '' insert succeeds.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import tenant_id_not_blank as mig
from services.runtime.workers.ho_access import HO_TENANT


def _legacy_shape(conn) -> None:
    """Undo the enforcement so the clone looks like a pre-TD-1207 database."""
    with conn.cursor() as cur:
        for table in mig.TABLES:
            cur.execute(f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "
                        f"{mig.constraint_name(table)}")
            cur.execute(f"ALTER TABLE {table} ALTER COLUMN tenant_id SET DEFAULT ''")
    conn.commit()


def _one(conn, sql: str, params: tuple = ()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return row[0] if row else None


def _exec(conn, sql: str, params: tuple = ()) -> None:
    with conn.cursor() as cur:
        cur.execute(sql, params)


@pytest.fixture
def legacy(pg_store):
    with psycopg.connect(pg_store.dsn) as conn:
        _legacy_shape(conn)
        yield conn


def _plant_blank_rows(conn) -> None:
    """One '' row per table, children with and without a tenant-bearing parent."""
    ex = lambda sql, p=(): _exec(conn, sql, p)  # noqa: E731 — local shorthand
    ex("INSERT INTO workflows (id, name, tenant_id) VALUES ('wf_lc', 'x', 'long_chau'), "
       "('wf_none', 'y', NULL)")
    ex("INSERT INTO runs (run_id, workflow_id, workflow_version, status, started_at, "
       "inputs_json, workspace, tenant_id) VALUES "
       "('run_fpt', 'wf_lc', '1', 'running', NOW(), '{}', '/tmp', 'fptshop'), "
       "('run_blank', 'wf_none', '1', 'running', NOW(), '{}', '/tmp', '')")
    ex("INSERT INTO org_units (id, tenant_id, slug, name) VALUES "
       "('ou_lc1', 'long_chau', 'td1207-lc', 'LC'), ('ou_blank1', '', 'td1207-cat', 'Cat')")
    ex("INSERT INTO workers (worker_id) VALUES ('wk_blank_plain')")  # DEFAULT '' fires
    ex("INSERT INTO workers (worker_id, org_unit_id) VALUES ('wk_blank_unit', 'ou_lc1')")
    ex("INSERT INTO capabilities (name) VALUES ('td1207_cap') ON CONFLICT DO NOTHING")
    ex("INSERT INTO worker_capabilities (worker_id, capability) VALUES "
       "('wk_blank_unit', 'td1207_cap'), ('wk_blank_plain', 'td1207_cap')")
    ex("INSERT INTO workflow_versions (id, workflow_id, version, definition_json) VALUES "
       "('wfv_lc', 'wf_lc', '9.0.0', '{}'), ('wfv_none', 'wf_none', '9.0.0', '{}')")
    ex("INSERT INTO workflow_schedules (id, workflow_id, cron_expression) VALUES "
       "('wfs_lc', 'wf_lc', ''), ('wfs_none', 'wf_none', '')")
    ex("INSERT INTO run_steps (run_id, step_id, step_type, status) VALUES "
       "('run_fpt', 's1', 'worker', 'running'), ('run_blank', 's1', 'worker', 'running')")
    ex("INSERT INTO audit_events (run_id, event_type, payload_json, created_at) VALUES "
       "('run_fpt', 'td1207.run', '{}', NOW()), (NULL, 'td1207.system', '{}', NOW())")
    conn.commit()


def _apply_twice(conn) -> None:
    mig.apply_postgres(conn)
    second = mig.apply_postgres(conn)
    assert not any(second.values()), f"second pass changed rows: {second}"


def test_blank_rows_are_backfilled_from_their_parent_else_head_office(legacy):
    conn = legacy
    _plant_blank_rows(conn)
    _apply_twice(conn)
    t = lambda sql, *p: _one(conn, sql, p)  # noqa: E731
    assert t("SELECT tenant_id FROM workers WHERE worker_id = 'wk_blank_unit'") == "long_chau"
    assert t("SELECT tenant_id FROM workers WHERE worker_id = 'wk_blank_plain'") == HO_TENANT
    assert t("SELECT tenant_id FROM org_units WHERE id = 'ou_blank1'") == HO_TENANT
    assert t("SELECT tenant_id FROM worker_capabilities WHERE worker_id = "
             "'wk_blank_unit'") == "long_chau"
    assert t("SELECT tenant_id FROM worker_capabilities WHERE worker_id = "
             "'wk_blank_plain'") == HO_TENANT
    assert t("SELECT tenant_id FROM workflow_versions WHERE id = 'wfv_lc'") == "long_chau"
    assert t("SELECT tenant_id FROM workflow_versions WHERE id = 'wfv_none'") == HO_TENANT
    assert t("SELECT tenant_id FROM workflow_schedules WHERE id = 'wfs_lc'") == "long_chau"
    assert t("SELECT tenant_id FROM workflow_schedules WHERE id = 'wfs_none'") == HO_TENANT
    assert t("SELECT tenant_id FROM run_steps WHERE run_id = 'run_fpt'") == "fptshop"
    assert t("SELECT tenant_id FROM run_steps WHERE run_id = 'run_blank'") == HO_TENANT
    assert t("SELECT tenant_id FROM audit_events WHERE event_type = 'td1207.run'") == "fptshop"
    assert t("SELECT tenant_id FROM audit_events WHERE event_type = "
             "'td1207.system'") == HO_TENANT
    for table in mig.TABLES:
        assert t(f"SELECT COUNT(*) FROM {table} WHERE tenant_id = ''") == 0, table


def test_enforcement_rejects_new_blank_rows_and_drops_the_default(legacy):
    conn = legacy
    _apply_twice(conn)
    for table in mig.TABLES:
        default = _one(conn, "SELECT column_default FROM information_schema.columns "
                       "WHERE table_name = %s AND column_name = 'tenant_id'", (table,))
        assert default is None, f"{table}.tenant_id still has DEFAULT {default}"
        assert _one(conn, "SELECT convalidated FROM pg_constraint WHERE conname = %s",
                    (mig.constraint_name(table),)) is True, table
    with pytest.raises(psycopg.errors.CheckViolation):
        _exec(conn, "INSERT INTO workers (worker_id, tenant_id) VALUES ('wk_new', '')")
    conn.rollback()
    with pytest.raises(psycopg.errors.NotNullViolation):
        _exec(conn, "INSERT INTO workers (worker_id) VALUES ('wk_new2')")
    conn.rollback()


def test_ho_rows_are_rehomed_to_frt_and_collisions_soft_retired(legacy):
    """TD-1208 — no ``ho`` tenant survives; nothing is deleted."""
    conn = legacy
    ex = lambda sql: _exec(conn, sql)  # noqa: E731
    # A 'ho' tree like the old org_seed wrote, one slug already present under frt.
    ex("INSERT INTO org_units (id, tenant_id, slug, name, kind) VALUES "
       "('ou_ho_board', 'ho', 'group-board', 'HĐQT', 'division'), "
       "('ou_ho_taken', 'ho', 'td1208-taken', 'Old', 'department'), "
       "('ou_frt_taken', 'frt', 'td1208-taken', 'New', 'department')")
    ex("INSERT INTO job_roles (id, tenant_id, org_unit_id, name) VALUES "
       "('jr_ho_1', 'ho', 'ou_ho_board', 'Thư ký TD1208'), "
       "('jr_ho_2', 'ho', NULL, 'Trùng TD1208'), ('jr_frt_2', 'frt', NULL, 'Trùng TD1208')")
    ex("INSERT INTO workers (worker_id, tenant_id, org_unit_id) VALUES "
       "('wk_ho', 'ho', 'ou_ho_board')")
    conn.commit()
    before = _one(conn, "SELECT COUNT(*) FROM org_units")
    _apply_twice(conn)

    for table in (*mig.TABLES, "job_roles"):
        assert _one(conn, f"SELECT COUNT(*) FROM {table} WHERE tenant_id = 'ho'") == 0, table
    assert _one(conn, "SELECT COUNT(*) FROM org_units") == before  # soft, no DELETE
    assert _one(conn, "SELECT tenant_id FROM org_units WHERE id = 'ou_ho_board'") == "frt"
    assert _one(conn, "SELECT tenant_id FROM workers WHERE worker_id = 'wk_ho'") == "frt"
    retired = _one(conn, "SELECT row_to_json(o)::text FROM org_units o "
                   "WHERE id = 'ou_ho_taken'")
    assert '"tenant_id":"frt"' in retired and '"enabled":false' in retired
    assert '"slug":"retired-ou-ho-taken"' in retired
    assert _one(conn, "SELECT slug FROM org_units WHERE id = 'ou_frt_taken'") == "td1208-taken"
    assert _one(conn, "SELECT name FROM job_roles WHERE id = 'jr_ho_2'") == \
        "Trùng TD1208 [retired jr_ho_2]"
    assert _one(conn, "SELECT tenant_id FROM job_roles WHERE id = 'jr_ho_1'") == "frt"


def test_migration_is_registered_in_the_registry():
    """RED when the step is dropped from ``_apply_all`` (the template would then never
    enforce, and a fresh cluster would keep minting '')."""
    import inspect

    from services.runtime import migrations

    assert "_apply_tenant_id_not_blank_postgres(conn)" in inspect.getsource(
        migrations._apply_all)
