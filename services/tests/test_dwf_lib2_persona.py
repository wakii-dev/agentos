"""Factory OQ-1b — persona names are unique PER TENANT (Stage 0B, slice B-lib2).

The global ``uq_workers_display_name_ci`` forced HO-shared instances onto suffixed
names ("An Phépfptshop"). Now ``uq_workers_tenant_display_name_ci (tenant_id,
LOWER(display_name)) WHERE display_name <> ''`` holds the rule, every writer that
pre-checks a name checks the same scope, and both tenants keep "An Phép".
Real PostgreSQL.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import worker_persona_per_tenant as mig
from services.runtime.workers import roster_store
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    OTHER_TENANT, TENANT, fetch, install_library, store, worker_pack_v2,
)

NAME = "An Phép"


def _indexes(store) -> dict[str, str]:
    rows = fetch(store, "SELECT indexname, indexdef FROM pg_indexes "
                        "WHERE tablename = 'workers' AND indexname LIKE 'uq_workers_%%'")
    return {r["indexname"]: r["indexdef"] for r in rows}


def _insert(store, worker_id: str, tenant: str, name: str) -> None:
    with store._conn() as conn:
        conn.execute("INSERT INTO workers (worker_id, tenant_id, display_name) "
                     "VALUES (%s, %s, %s)", (worker_id, tenant, name))
        conn.commit()


# ── migration ────────────────────────────────────────────────────────────────


def test_fresh_schema_has_only_the_per_tenant_index(store):
    idx = _indexes(store)
    assert mig.GLOBAL_INDEX not in idx
    assert "(tenant_id, lower((display_name)::text))" in idx[mig.PER_TENANT_INDEX]
    assert "WHERE ((display_name)::text <> ''::text)" in idx[mig.PER_TENANT_INDEX]


def test_migration_applies_twice(store):
    for _ in range(2):
        with store._conn() as conn:
            mig.apply_postgres(conn)
    idx = _indexes(store)
    assert mig.PER_TENANT_INDEX in idx and mig.GLOBAL_INDEX not in idx


def test_migration_converts_a_database_with_the_old_global_index(store):
    """The state every existing DB is in: the old index only, data it accepted."""
    with store._conn() as conn:
        conn.execute(f"DROP INDEX {mig.PER_TENANT_INDEX}")
        conn.execute(f"CREATE UNIQUE INDEX {mig.GLOBAL_INDEX} ON workers "
                     "(LOWER(display_name)) WHERE display_name != ''")
        conn.commit()
    _insert(store, "wk_lib2_old_a", TENANT, NAME)
    with pytest.raises(psycopg.errors.UniqueViolation):  # the old rule really was global
        _insert(store, "wk_lib2_old_b", OTHER_TENANT, NAME)
    with store._conn() as conn:
        mig.apply_postgres(conn)
        mig.apply_postgres(conn)
    idx = _indexes(store)
    assert set(idx) >= {mig.PER_TENANT_INDEX} and mig.GLOBAL_INDEX not in idx
    _insert(store, "wk_lib2_old_b", OTHER_TENANT, NAME)  # now allowed


# ── the index itself ─────────────────────────────────────────────────────────


def test_two_tenants_share_a_name_the_same_tenant_does_not(store):
    _insert(store, "wk_lib2_a", TENANT, NAME)
    _insert(store, "wk_lib2_b", OTHER_TENANT, NAME)
    with pytest.raises(psycopg.errors.UniqueViolation):
        _insert(store, "wk_lib2_c", TENANT, "an phép")  # case-insensitive, same tenant


def test_sentinel_rows_with_an_empty_name_stay_exempt(store):
    for i in range(3):
        _insert(store, f"wk_lib2_blank_{i}", TENANT, "")


# ── roster writers (pre-check = same scope as the index) ────────────────────


def test_roster_create_allows_another_tenants_name_and_refuses_its_own(store):
    a = roster_store.create_worker(store, tenant_id=TENANT, owner_sub="o-1", display_name=NAME)
    b = roster_store.create_worker(store, tenant_id=OTHER_TENANT, owner_sub="o-2",
                                   display_name=NAME)
    assert a != b
    with pytest.raises(roster_store.RosterConflictError):
        roster_store.create_worker(store, tenant_id=TENANT, owner_sub="o-3", display_name=NAME)


def test_roster_patch_scopes_the_conflict_to_the_workers_tenant(store):
    roster_store.create_worker(store, tenant_id=OTHER_TENANT, owner_sub="o-1", display_name=NAME)
    mine = roster_store.create_worker(store, tenant_id=TENANT, owner_sub="o-2",
                                      display_name="An Kế")
    roster_store.patch_worker(store, mine, {"display_name": NAME})  # other tenant's name: ok
    other = roster_store.create_worker(store, tenant_id=TENANT, owner_sub="o-3",
                                       display_name="An Sổ")
    with pytest.raises(roster_store.RosterConflictError):
        roster_store.patch_worker(store, other, {"display_name": NAME})
    roster_store.patch_worker(store, mine, {"display_name": NAME})  # renaming to itself: ok


# ── HO-shared pack: every instance keeps the canonical persona name ──────────


def test_shared_instances_keep_the_same_persona_name(store):
    tenants = (TENANT, OTHER_TENANT)
    install_library(store, tenants=tenants)
    pack = worker_pack_v2()
    pack.pop("tenant_id")
    pack["deployment"] = {"kind": "ho_shared", "tenants": list(tenants)}
    canonical = pack["worker"]["display_name"]
    seed_worker_pack(store, pack)
    seed_worker_pack(store, pack)  # re-run stays a no-op on the name
    rows = fetch(store, "SELECT tenant_id, display_name FROM workers "
                        "WHERE worker_id LIKE 'wk_dwf_lib_demo.%%' ORDER BY tenant_id")
    assert [(r["tenant_id"], r["display_name"]) for r in rows] == sorted(
        (t, canonical) for t in tenants)
