"""TD-1207 — every writer stamps a tenant; '' is never a tenant, and never "visible to all".

Writers (``tenant_stamp``): the boot seed (``migrations_run.seed_bootstrap_workers`` +
its capability links), the in-process registry (``WorkerRegistry.save_to_db``), the
sentinels (``__governance__`` SQL seed, ``__unattributed__``), the head-office
department catalog (``org_seed``), the canonical audit writer (``Store.audit``) and
the run-step writer (``Store.step_started``). Readers: the roster no longer treats a
blank tenant as visible to every tenant; the department catalog reads the head office.

Each test is RED when its fix is reverted: a writer that drops ``tenant_id`` hits the
NOT NULL / ``CHECK (tenant_id <> '')`` the migration added (or lands in the wrong
tenant, which the explicit tenant assertions catch).

PG-only (``pg_store`` = a clone of the fully-migrated template).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.workers.ho_access import HO_TENANT

BLANK_TABLES = ("workers", "org_units", "worker_capabilities", "workflow_versions",
                "workflow_schedules", "run_steps", "audit_events")


def _blank_counts(store) -> dict[str, int]:
    with store._conn() as c:
        return {t: int(dict(store._fetchone(
            c, f"SELECT COUNT(*) AS n FROM {t} WHERE tenant_id = ''"))["n"])
            for t in BLANK_TABLES}


def _tenant_of(store, table: str, where: str, params: tuple) -> str:
    with store._conn() as c:
        row = store._fetchone(c, f"SELECT tenant_id FROM {table} WHERE {where}", params)
    assert row is not None, f"no {table} row for {params}"
    return dict(row)["tenant_id"]


def _seed_run(store, chain: str | None, wf_id: str) -> str:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))
    inputs = {"chain": chain} if chain else {}
    return store.create_run(workflow_id=wf_id, workflow_version="1.0.0", inputs=inputs,
                            workspace="/tmp/td1207", initiator="finance.lead")


# ── The head office is the platform owner ────────────────────────────────────

def test_head_office_constant_is_frt():
    from services.runtime import tenant_stamp
    from services.runtime.workers import org_seed

    assert HO_TENANT == "frt"
    assert tenant_stamp.HO_TENANT is HO_TENANT and org_seed.HO_TENANT is HO_TENANT


# ── Boot writers ─────────────────────────────────────────────────────────────

def test_boot_seed_writes_no_blank_tenant(pg_store):
    """The boot path (bootstrap roster + capability links + org tree + catalog +
    persona homing) leaves ZERO '' rows. RED when ``_WORKER_UPSERT_PG`` /
    ``_LINK_UPSERT_PG`` / ``seed_platform_catalog`` drop the tenant again."""
    from services.runtime.migrations_run import seed_bootstrap_workers
    from services.runtime.workers import org_seed

    with psycopg.connect(pg_store.dsn) as conn:
        assert seed_bootstrap_workers(conn) > 0
        seed_bootstrap_workers(conn)  # idempotent re-boot
    org_seed.seed_organisation(pg_store)
    org_seed.assign_bootstrap_personas(pg_store)

    assert _blank_counts(pg_store) == dict.fromkeys(BLANK_TABLES, 0)
    # A persona that was re-homed to its chain keeps that home on the next boot …
    with psycopg.connect(pg_store.dsn) as conn:
        seed_bootstrap_workers(conn)
    assert _tenant_of(pg_store, "workers", "worker_id = %s",
                      ("report_writer_v1",)) == "fptshop"
    # … and its capability links follow the WORKER's tenant at insert time.
    with pg_store._conn() as c:
        rows = [dict(r) for r in pg_store._fetchall(
            c, "SELECT DISTINCT c.tenant_id FROM worker_capabilities c")]
    assert rows and all(r["tenant_id"] for r in rows)


def test_registry_save_to_db_stamps_the_head_office(pg_store):
    """The in-process registry writer (same shape as the boot seed)."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.registry import WorkerRegistry

    reg = WorkerRegistry()
    register_finance_workers(reg)
    reg.set_store(pg_store)
    reg.save_to_db()
    wid = reg.list_all()[0].worker_id
    assert _tenant_of(pg_store, "workers", "worker_id = %s", (wid,)) == HO_TENANT
    assert _tenant_of(pg_store, "worker_capabilities", "worker_id = %s LIMIT 1",
                      (wid,)) == HO_TENANT


@pytest.mark.parametrize("worker_id", ["__governance__", "__unattributed__"])
def test_sentinel_workers_belong_to_the_head_office(pg_store, worker_id):
    """Pins the SQL literal in ``phase4c_policy_extend.sql`` to ``HO_TENANT`` too."""
    assert _tenant_of(pg_store, "workers", "worker_id = %s", (worker_id,)) == HO_TENANT


def test_platform_catalog_is_the_head_offices_and_excludes_its_tree(pg_store):
    """The FE catalog = the head office's parentless non-division rows: the seeded
    catalog yes, the head office's own T-1 tree (``group-*``) no."""
    from services.runtime.departments_store import _PgDepartmentStore
    from services.runtime.migrations.sot_closeout import seed_departments
    from services.runtime.workers import org_seed

    org_seed.seed_organisation(pg_store)
    store = _PgDepartmentStore(pg_store.dsn)
    slugs = {r["slug"] for r in store.list_departments(enabled_only=False)}
    assert slugs == {d["slug"] for d in seed_departments()}
    assert store.get("group-finance") is None
    assert store.get(next(iter(slugs))) is not None


# ── Run / audit writers ──────────────────────────────────────────────────────

def test_audit_takes_explicit_then_run_then_head_office(pg_store):
    run_id = _seed_run(pg_store, "long_chau", "wf_td1207_audit")
    pg_store.audit(event_type="td1207.explicit", tenant_id="fptshop", run_id=run_id)
    pg_store.audit(event_type="td1207.from_run", run_id=run_id)
    pg_store.audit(event_type="td1207.system")
    q = "event_type = %s ORDER BY id DESC LIMIT 1"
    assert _tenant_of(pg_store, "audit_events", q, ("td1207.explicit",)) == "fptshop"
    assert _tenant_of(pg_store, "audit_events", q, ("td1207.from_run",)) == "long_chau"
    assert _tenant_of(pg_store, "audit_events", q, ("td1207.system",)) == HO_TENANT


def test_run_step_inherits_the_run_tenant_else_head_office(pg_store):
    chained = _seed_run(pg_store, "fptshop", "wf_td1207_step_a")
    legacy = _seed_run(pg_store, None, "wf_td1207_step_b")  # a run with no chain
    pg_store.step_started(chained, "s1", "worker")
    pg_store.step_started(legacy, "s1", "worker")
    q = "run_id = %s AND step_id = 's1'"
    assert _tenant_of(pg_store, "run_steps", q, (chained,)) == "fptshop"
    assert _tenant_of(pg_store, "run_steps", q, (legacy,)) == HO_TENANT


def test_a_writer_that_omits_the_tenant_fails_loud(pg_store):
    """The generic guard: no DEFAULT any more, so forgetting the column is an error,
    and an explicit '' is rejected by the CHECK."""
    with pytest.raises(psycopg.errors.NotNullViolation):
        with pg_store._conn() as c:
            pg_store._exec(c, "INSERT INTO workers (worker_id) VALUES ('td1207_nodefault')")
    with pytest.raises(psycopg.errors.CheckViolation):
        with pg_store._conn() as c:
            pg_store._exec(c, "INSERT INTO workers (worker_id, tenant_id) "
                           "VALUES ('td1207_blank', '')")


def test_roster_create_worker_requires_a_tenant(pg_store):
    from services.runtime.workers import roster_store

    with pytest.raises(roster_store.RosterValidationError, match="TD-1207"):
        roster_store.create_worker(pg_store, tenant_id="", owner_sub="u1",
                                   display_name="An Không Tenant")


# ── Reader: a blank tenant is NOT visible to every tenant ─────────────────────

def test_roster_never_shows_a_blank_tenant_row_cross_tenant(pg_store):
    """RED when ``roster_store._scope_sql`` regains ``OR w.tenant_id = ''``. The CHECK
    is lifted inside the test to plant the legacy row the reader must ignore."""
    from services.runtime.workers import roster_store

    with pg_store._conn() as c:
        pg_store._exec(c, "ALTER TABLE workers DROP CONSTRAINT chk_workers_tenant_not_blank")
        pg_store._exec(c, "INSERT INTO workers (worker_id, tenant_id, display_name, "
                       "visibility, status) VALUES ('wk_td1207legacy', '', "
                       "'An Mồ Côi', 'tenant', 'active')")
    for tenant in ("fptshop", "long_chau", HO_TENANT):
        rows, _cursor, _more = roster_store.list_workers(
            pg_store, tenants=(tenant,), viewer_sub="u1", limit=200)
        assert "wk_td1207legacy" not in {r["worker_id"] for r in rows}, tenant
        assert roster_store.get_worker(
            pg_store, "wk_td1207legacy", tenants=(tenant,), viewer_sub="u1") is None
